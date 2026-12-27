import pytest
from pydantic import SecretStr, ValidationError
from scripted import say, scripted, use

from agent import providers
from agent.providers import ModelChoice, explain_error, make_model

KEY = SecretStr("not-a-real-key")
ALL = [
    (dict(provider="google", model="gemini-3.8-flash"), KEY, "googleai/gemini-3.8-flash"),
    (dict(provider="anthropic", model="claude-opus-5-6"), KEY, "anthropic/claude-opus-5-6"),
    (dict(provider="openai", model="gpt-5"), KEY, "openai/gpt-5"),
    (dict(provider="compatible", model="qwen", endpoint="http://ollama:11434/v1"), None, "own/qwen"),
    (dict(provider="bedrock", model="anthropic.claude-opus-5-6", region="eu-central-1"), None, "bedrock/anthropic.claude-opus-5-6"),
    (dict(provider="bedrock", model="amazon.nova-pro-v1:0", region="eu-central-1"), KEY, "bedrock/amazon.nova-pro-v1:0"),
    (dict(provider="vertex", model="claude-opus-5-6", region="global", project="p"), None, "anthropic/claude-opus-5-6"),
    (dict(provider="foundry", model="mine", endpoint="https://x.services.ai.azure.com/anthropic/", claude=True), KEY,
     "anthropic/mine"),
    (dict(provider="foundry", model="claude-opus-5-6", endpoint="https://x.services.ai.azure.com/anthropic/"), None,
     "anthropic/claude-opus-5-6"),
    (dict(provider="foundry", model="gpt-5", endpoint="https://x.openai.azure.com"), KEY, "foundry/gpt-5"),
    (dict(provider="foundry", model="gpt-5", endpoint="https://x.openai.azure.com"), None, "foundry/gpt-5"),
]


@pytest.mark.parametrize("choice,key,name", ALL)
async def test_every_provider_can_be_built(choice, key, name):
    model = make_model(ModelChoice(**choice), key)
    assert model.name == name and await model.start()._registry.resolve_model(name)


async def test_bedrock_signs_with_the_key_and_foundry_with_a_fresh_token(monkeypatch):
    session = providers._aws_session("the-key", "eu-central-1")
    signed = session.client("bedrock-runtime")._request_signer
    assert signed.signature_version == "bearer" and signed._auth_token.token == "the-key"

    monkeypatch.setattr(providers, "_entra", lambda scope: lambda: f"token for {scope}")
    plugin = make_model(ModelChoice(provider="foundry", model="gpt-5", endpoint="https://x.openai.azure.com"), None).plugin
    assert await plugin._server._options["api_key"]() == "token for https://cognitiveservices.azure.com/.default"


def test_gemini_on_vertex(monkeypatch):
    import google.auth
    from google.auth.credentials import AnonymousCredentials

    monkeypatch.setattr(google.auth, "default", lambda *a, **k: (AnonymousCredentials(), "p"))
    model = make_model(ModelChoice(provider="vertex", model="gemini-3.8-flash", region="global", project="p"), None)
    assert model.name == "vertexai/gemini-3.8-flash"


@pytest.mark.parametrize("bad", [
    dict(provider="bedrock", model="m"), dict(provider="vertex", model="m", region="r"),
    dict(provider="compatible", model="m"), dict(provider="google", model="m", endpoint="https://evil.example"),
    dict(provider="compatible", model="m", endpoint="file:///etc/passwd"),
])
def test_incomplete_choices_are_refused(bad):
    with pytest.raises(ValidationError):
        ModelChoice(**bad)


async def test_connection_test(monkeypatch):
    choice = ModelChoice(provider="google", model="m")

    def good(request):
        for part in request.messages[-1].content:
            if part.tool_response:
                return say(str(part.tool_response.output))
        return use("read_code", {})

    def ignores_tools(request):
        return say("123")

    def broken(request):
        raise RuntimeError("bad key sk-secret")

    for function, expected in [(good, None), (ignores_tools, "did not use tools"), (broken, "")]:
        monkeypatch.setattr(providers, "make_model", lambda *_, f=function: scripted(f))
        problem = await providers.test_connection(choice, KEY)
        assert problem is None if expected is None else expected in problem
        assert "sk-secret" not in (problem or "")
    monkeypatch.undo()
    assert "needs an API key" in await providers.test_connection(choice, None)


def test_unknown_errors_stay_private(caplog):
    text = explain_error(RuntimeError("password=hunter2"))
    assert "hunter2" not in text + caplog.text
