import pytest
from pydantic import SecretStr, ValidationError
from pydantic_ai import exceptions
from pydantic_ai.models.function import FunctionModel

from agent import providers
from agent.providers import ModelChoice, explain_error, make_model

KEY = SecretStr("not-a-real-key")
ALL = [
    (dict(provider="google", model="gemini-3.8-flash"), KEY, "GoogleModel"),
    (dict(provider="anthropic", model="claude-opus-5-6"), KEY, "AnthropicModel"),
    (dict(provider="openai", model="gpt-5"), KEY, "OpenAIResponsesModel"),
    (dict(provider="compatible", model="qwen", endpoint="http://ollama:11434/v1"), None, "OpenAIChatModel"),
    (dict(provider="bedrock", model="anthropic.claude-opus-5-6", region="eu-central-1"), None, "BedrockConverseModel"),
    (dict(provider="bedrock", model="amazon.nova-pro-v1:0", region="eu-central-1"), KEY, "BedrockConverseModel"),
    (dict(provider="vertex", model="claude-opus-5-6", region="global", project="p"), None, "AnthropicModel"),
    (dict(provider="foundry", model="mine", endpoint="https://x.services.ai.azure.com/anthropic/", claude=True), KEY,
     "AnthropicModel"),
    (dict(provider="foundry", model="claude-opus-5-6", endpoint="https://x.services.ai.azure.com/anthropic/"), None,
     "AnthropicModel"),
    (dict(provider="foundry", model="gpt-5", endpoint="https://x.openai.azure.com"), KEY, "OpenAIChatModel"),
    (dict(provider="foundry", model="gpt-5", endpoint="https://x.openai.azure.com"), None, "OpenAIChatModel"),
]


@pytest.mark.parametrize("choice,key,kind", ALL)
def test_every_provider_can_be_built(choice, key, kind):
    assert type(make_model(ModelChoice(**choice), key)).__name__ == kind


def test_gemini_on_vertex(monkeypatch):
    import google.auth
    from google.auth.credentials import AnonymousCredentials

    monkeypatch.setattr(google.auth, "default", lambda *a, **k: (AnonymousCredentials(), "p"))
    model = make_model(ModelChoice(provider="vertex", model="gemini-3.8-flash", region="global", project="p"), None)
    assert type(model).__name__ == "GoogleModel"


@pytest.mark.parametrize("bad", [
    dict(provider="bedrock", model="m"), dict(provider="vertex", model="m", region="r"),
    dict(provider="compatible", model="m"), dict(provider="google", model="m", endpoint="https://evil.example"),
    dict(provider="compatible", model="m", endpoint="file:///etc/passwd"),
])
def test_incomplete_choices_are_refused(bad):
    with pytest.raises(ValidationError):
        ModelChoice(**bad)


async def test_connection_test(monkeypatch):
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart

    choice = ModelChoice(provider="google", model="m")

    def good(messages, info):
        for part in messages[-1].parts:
            if isinstance(part, ToolReturnPart):
                return ModelResponse(parts=[TextPart(str(part.content))])
        return ModelResponse(parts=[ToolCallPart("read_code", {})])

    def ignores_tools(messages, info):
        return ModelResponse(parts=[TextPart("123")])

    def broken(messages, info):
        raise exceptions.ModelHTTPError(401, "m", {"error": "bad key sk-secret"})

    for function, expected in [(good, None), (ignores_tools, "did not use tools"), (broken, "")]:
        monkeypatch.setattr(providers, "make_model", lambda *_, f=function: FunctionModel(f))
        problem = await providers.test_connection(choice, KEY)
        assert problem is None if expected is None else expected in problem
        assert "sk-secret" not in (problem or "")
    monkeypatch.undo()
    assert "needs an API key" in await providers.test_connection(choice, None)


def test_unknown_errors_stay_private(caplog):
    text = explain_error(RuntimeError("password=hunter2"))
    assert "hunter2" not in text + caplog.text
