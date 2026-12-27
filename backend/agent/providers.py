"""Connecting to the customer's own AI model."""
from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import structlog
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

# Genkit logs the text of provider errors, which can hold keys and customer data. It must be silenced before it is loaded.
structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.CRITICAL))

from genkit import ErrorReason, Failure, Genkit

log = logging.getLogger(__name__)

Provider = Literal["google", "anthropic", "openai", "bedrock", "vertex", "foundry", "compatible"]
NEEDS_KEY = {"google", "anthropic", "openai"}
DEFAULTS = {"google": "gemini-3.8-flash", "anthropic": "claude-opus-5-6"}  # when only a key is given


class ModelChoice(BaseModel):
    """Everything about the model except its key."""
    model_config = ConfigDict(extra="forbid")
    provider: Provider
    model: str = Field(min_length=1, max_length=200, description="Model or deployment name")
    endpoint: str | None = Field(default=None, pattern=r"^https?://", description="Foundry or compatible servers")
    region: str | None = Field(default=None, description="Bedrock and Vertex")
    project: str | None = Field(default=None, description="Vertex")
    claude: bool | None = Field(default=None, description="Vertex and Foundry: is this a Claude model? "
                                                          "Judged by name when left out")

    @model_validator(mode="after")
    def _complete(self):
        needed = {"bedrock": ["region"], "vertex": ["region", "project"], "foundry": ["endpoint"],
                  "compatible": ["endpoint"]}.get(self.provider, [])
        if missing := [n for n in needed if not getattr(self, n)]:
            raise ValueError(f"{self.provider} also needs: {', '.join(missing)}")
        if self.endpoint and "endpoint" not in needed:
            raise ValueError(f"{self.provider} has a fixed address; remove the endpoint")
        return self

    @property
    def is_claude(self) -> bool:
        return "claude" in self.model.lower() if self.claude is None else self.claude


@dataclass(frozen=True)
class AiModel:
    """A model Genkit can call: its name there and the plugin that reaches it."""
    name: str
    plugin: Any = None
    prepare: Callable[[Genkit], object] | None = None  # registers a scripted model in tests

    @property
    def label(self) -> str:
        """The name people know the model by."""
        return self.name.split("/", 1)[-1]

    def start(self) -> Genkit:
        """A Genkit of its own for each request, so that keys of different workspaces never meet."""
        ai = Genkit(plugins=[self.plugin] if self.plugin else [])
        if self.prepare:
            self.prepare(ai)
        return ai


def _entra(scope: str) -> Callable[[], str]:
    from azure.identity import DefaultAzureCredential, get_bearer_token_provider

    return get_bearer_token_provider(DefaultAzureCredential(), scope)


def _aws_session(key: str, region: str):
    """Signs in to Bedrock with an API key instead of the machine's identity."""
    import boto3
    from botocore.config import Config
    from botocore.session import Session
    from botocore.tokens import FrozenAuthToken

    class WithKey(Session):
        def get_auth_token(self, **_):
            return FrozenAuthToken(key)

        def get_credentials(self):
            return None

    session = WithKey()
    session.set_default_client_config(Config(signature_version="bearer"))
    return boto3.Session(botocore_session=session, region_name=region)


def _claude_on_foundry(c: ModelChoice, key: str | None):
    import httpx
    from genkit_anthropic import Anthropic

    if key:
        return Anthropic(api_key=key, base_url=c.endpoint)
    token = _entra("https://ai.azure.com/.default")

    async def sign(request: httpx.Request) -> None:
        request.headers.pop("x-api-key", None)
        request.headers["Authorization"] = f"Bearer {await asyncio.to_thread(token)}"

    return Anthropic(api_key="signed-by-entra", base_url=c.endpoint, client_options={
        "http_client": httpx.AsyncClient(event_hooks={"request": [sign]}, timeout=600)})


def make_model(c: ModelChoice, secret: SecretStr | None) -> AiModel:
    """Bedrock, Vertex and Foundry use the machine's own cloud identity when there is no key."""
    key = secret.get_secret_value() if secret else None
    if c.provider in NEEDS_KEY and not key:
        raise ValueError("This provider needs an API key.")
    if c.provider == "google":
        from genkit_google_genai import GoogleAI

        return AiModel(f"googleai/{c.model}", GoogleAI(api_key=key))
    if c.provider == "openai":
        from genkit_openai import OpenAI

        return AiModel(f"openai/{c.model}", OpenAI(api_key=key, base_url="https://api.openai.com/v1"))
    if c.provider == "anthropic":
        from genkit_anthropic import Anthropic

        return AiModel(f"anthropic/{c.model}", Anthropic(api_key=key, base_url="https://api.anthropic.com"))
    if c.provider == "compatible":
        from genkit_openai import OpenAICompatible

        return AiModel(f"own/{c.model}", OpenAICompatible(name="own", base_url=c.endpoint, api_key=key))
    if c.provider == "bedrock":
        from genkit_amazon_bedrock import Bedrock

        return AiModel(f"bedrock/{c.model}", Bedrock(region=c.region, session=_aws_session(key, c.region) if key else None))
    if c.provider == "vertex" and c.is_claude:
        from genkit_anthropic import Anthropic, GoogleCloud

        return AiModel(f"anthropic/{c.model}", Anthropic(backend=GoogleCloud(project=c.project, location=c.region)))
    if c.provider == "vertex":
        from genkit_google_genai import VertexAI

        return AiModel(f"vertexai/{c.model}", VertexAI(project=c.project, location=c.region))
    if c.is_claude:
        return AiModel(f"anthropic/{c.model}", _claude_on_foundry(c, key))

    from genkit_openai import OpenAICompatible

    base = c.endpoint.rstrip("/")
    if not key:
        token = _entra("https://cognitiveservices.azure.com/.default")

    async def fresh() -> str:
        return await asyncio.to_thread(token)

    return AiModel(f"foundry/{c.model}", OpenAICompatible(
        name="foundry", base_url=base if base.endswith("/v1") else f"{base}/openai/v1", api_key=key or fresh))


REASONS = {
    ErrorReason.MAX_TURNS_EXCEEDED: "This took too many steps. Try a smaller question.",
    ErrorReason.INVALID_CREDENTIALS: "The AI provider did not accept the key or sign-in.",
    ErrorReason.MODEL_NOT_FOUND: "The AI provider does not offer this model to your account.",
    ErrorReason.TOOL_NOT_FOUND: "The AI model made a mistake. Please try again.",
    ErrorReason.TOOL_FAILED: "Something went wrong. Please try again.",
}
STATUSES = {
    "UNAUTHENTICATED": REASONS[ErrorReason.INVALID_CREDENTIALS],
    "PERMISSION_DENIED": REASONS[ErrorReason.INVALID_CREDENTIALS],
    "NOT_FOUND": REASONS[ErrorReason.MODEL_NOT_FOUND],
    "RESOURCE_EXHAUSTED": "The AI provider is limiting requests, or the account has no quota left. Try again in a minute.",
    "UNAVAILABLE": "The AI provider could not be reached or is overloaded. Try again in a minute.",
    "DEADLINE_EXCEEDED": "The AI model took too long to answer.",
    "INVALID_ARGUMENT": "The AI provider rejected the request. The model may not support tools, or the conversation is too long.",
}


def explain_error(error: Failure | Exception) -> str:
    """A safe message. Provider errors can contain keys and data, so their text is never passed on or logged."""
    if isinstance(error, TimeoutError):
        return STATUSES["DEADLINE_EXCEEDED"]
    status, reason = getattr(error, "status", "-"), getattr(error, "reason", None)
    log.warning("AI model call failed: %s (status %s, reason %s)", type(error).__name__, status, reason or "-")
    return REASONS.get(reason) or STATUSES.get(status) or "The AI model could not be used."


async def test_connection(choice: ModelChoice, secret: SecretStr | None) -> str | None:
    """None when the model answers and can use tools, otherwise what is wrong."""
    code = str(secrets.randbelow(900_000) + 100_000)

    async def attempt() -> str | None:
        model = make_model(choice, secret)
        ai = model.start()

        @ai.tool()
        async def read_code() -> str:
            """Return the test code."""
            return code

        result = await ai.generate(model=model.name, prompt="Call read_code, then reply with the code only.", tools=[read_code],
                                   max_turns=3)
        if result.error:
            return explain_error(result.error)
        return None if code in result.text else "The model answered but did not use tools, which the assistant needs."

    try:
        return await asyncio.wait_for(attempt(), 45)
    except ValueError as error:
        return "This provider needs an API key." if "API key" in str(error) else explain_error(error)
    except Exception as error:  # noqa: BLE001 - cleaned before it is shown
        return explain_error(error)
