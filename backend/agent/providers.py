"""Connecting to the customer's own AI model."""
from __future__ import annotations

import asyncio
import logging
import secrets
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from pydantic_ai import Agent, exceptions
from pydantic_ai.models import Model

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


def _entra():
    from azure.identity import DefaultAzureCredential, get_bearer_token_provider

    return DefaultAzureCredential(), get_bearer_token_provider


def make_model(c: ModelChoice, secret: SecretStr | None) -> Model:
    """Bedrock, Vertex and Foundry use the machine's own cloud identity when there is no key."""
    key = secret.get_secret_value() if secret else None
    if c.provider in NEEDS_KEY and not key:
        raise ValueError("This provider needs an API key.")
    if c.provider == "google":
        from pydantic_ai.models.google import GoogleModel
        from pydantic_ai.providers.google import GoogleProvider

        return GoogleModel(c.model, provider=GoogleProvider(api_key=key))
    if c.provider == "openai":
        from pydantic_ai.models.openai import OpenAIResponsesModel
        from pydantic_ai.providers.openai import OpenAIProvider

        return OpenAIResponsesModel(c.model, provider=OpenAIProvider(
            base_url="https://api.openai.com/v1", api_key=key))
    if c.provider == "compatible":
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider

        return OpenAIChatModel(c.model, provider=OpenAIProvider(base_url=c.endpoint, api_key=key or "none"))
    if c.provider == "bedrock":
        from pydantic_ai.models.bedrock import BedrockConverseModel
        from pydantic_ai.providers.bedrock import BedrockProvider

        extra = {"api_key": key} if key else {}
        return BedrockConverseModel(c.model, provider=BedrockProvider(region_name=c.region, **extra))
    if c.provider == "vertex" and not c.is_claude:
        from pydantic_ai.models.google import GoogleModel
        from pydantic_ai.providers.google_cloud import GoogleCloudProvider

        return GoogleModel(c.model, provider=GoogleCloudProvider(project=c.project, location=c.region))
    if c.provider == "foundry" and not c.is_claude:
        from openai import AsyncAzureOpenAI
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.azure import AzureProvider

        auth = {"api_key": key}
        if not key:
            credential, provider = _entra()
            auth = {"azure_ad_token_provider": provider(credential, "https://cognitiveservices.azure.com/.default")}
        client = AsyncAzureOpenAI(azure_endpoint=c.endpoint, api_version="2024-10-21", **auth)
        return OpenAIChatModel(c.model, provider=AzureProvider(openai_client=client))

    import anthropic
    from pydantic_ai.models.anthropic import AnthropicModel
    from pydantic_ai.providers.anthropic import AnthropicProvider

    if c.provider == "anthropic":
        return AnthropicModel(c.model, provider=AnthropicProvider(api_key=key, base_url="https://api.anthropic.com"))
    if c.provider == "vertex":
        client = anthropic.AsyncAnthropicVertex(project_id=c.project, region=c.region)
    elif key:
        client = anthropic.AsyncAnthropicFoundry(base_url=c.endpoint, api_key=key)
    else:
        credential, provider = _entra()
        client = anthropic.AsyncAnthropicFoundry(
            base_url=c.endpoint, azure_ad_token_provider=provider(credential, "https://ai.azure.com/.default"))
    return AnthropicModel(c.model, provider=AnthropicProvider(anthropic_client=client))


MESSAGES = [  # first match wins
    (exceptions.ModelAuthenticationError, "The AI provider did not accept the key or sign-in."),
    (exceptions.ModelNotFoundError, "The AI provider does not offer this model to your account."),
    (exceptions.ModelQuotaExceededError, "The account with the AI provider has no credit or quota left."),
    (exceptions.ModelRateLimitError, "The AI provider is limiting requests. Try again in a minute."),
    (exceptions.ModelContextWindowExceededError, "This conversation is too long for the model. Start a new one."),
    (exceptions.ModelConnectionError, "The AI provider could not be reached."),
    (exceptions.ModelUnavailableError, "The AI provider is overloaded. Try again in a minute."),
    (exceptions.ModelServerError, "The AI provider had an internal error. Try again in a minute."),
    (exceptions.ModelRequestRejectedError, "The AI provider rejected the request. The model may not support tools."),
    (exceptions.ContentFilterError, "The AI model declined to answer this."),
    (exceptions.UsageLimitExceeded, "This took too many steps. Try a smaller question."),
    (TimeoutError, "The AI model took too long to answer."),
]


def explain_error(error: Exception) -> str:
    """A safe message. Provider errors can contain keys and data, so their text is never passed on or logged."""
    log.warning("AI model call failed: %s (status %s)", type(error).__name__, getattr(error, "status_code", "-"))
    return next((text for kind, text in MESSAGES if isinstance(error, kind)), "The AI model could not be used.")


async def test_connection(choice: ModelChoice, secret: SecretStr | None) -> str | None:
    """None when the model answers and can use tools, otherwise what is wrong."""
    code = str(secrets.randbelow(900_000) + 100_000)

    async def attempt() -> str | None:
        agent = Agent(make_model(choice, secret))

        @agent.tool_plain
        def read_code() -> str:
            """Return the test code."""
            return code

        result = await agent.run("Call read_code, then reply with the code only.")
        return None if code in result.output else "The model answered but did not use tools, which the assistant needs."

    try:
        return await asyncio.wait_for(attempt(), 45)
    except ValueError as error:
        return "This provider needs an API key." if "API key" in str(error) else explain_error(error)
    except Exception as error:  # noqa: BLE001 - cleaned before it is shown
        return explain_error(error)
