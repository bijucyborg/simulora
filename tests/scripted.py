"""A Genkit model that plays a script, so that nothing is sent to an AI provider."""
from genkit import Message, ModelResponse, Part
from genkit.testing import define_scripted_model

from agent.providers import AiModel


def say(text):
    return ModelResponse(message=Message(role="model", content=[Part.from_text(text)]))


def use(tool, given):
    return ModelResponse(message=Message(role="model", content=[Part.from_tool_request(name=tool, input=given, ref="1")]))


def scripted(play) -> AiModel:
    """`play` gets each request and returns the response."""
    return AiModel("script", prepare=lambda ai: define_scripted_model(ai, name="script", response_cb=play))
