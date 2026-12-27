"""Chat and model settings."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from contextlib import suppress

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, SecretStr
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.usage import UsageLimits
from sqlalchemy import select, update

from agent.assistant import Deps, agent
from agent.providers import DEFAULTS, ModelChoice, explain_error, make_model, test_connection

from .config import Settings
from .models import DEFAULT_TENANT, Conversation, ModelSettings, SavedScenario
from .secrets import SecretError, decrypt, encrypt

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
TURN_SECONDS = 900


class ModelInput(BaseModel):
    choice: ModelChoice
    key: SecretStr | None = Field(default=None, description="Leave out to keep the stored key")


class UserMessage(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)


def _environment_model(settings: Settings) -> tuple[ModelChoice, SecretStr] | None:
    for provider, key in (("google", settings.gemini_api_key), ("anthropic", settings.anthropic_api_key)):
        if key.get_secret_value():
            return ModelChoice(provider=provider, model=DEFAULTS[provider]), key
    return None


def _environment_key(settings: Settings, provider: str) -> SecretStr | None:
    key = {"google": settings.gemini_api_key, "anthropic": settings.anthropic_api_key,
           "openai": settings.openai_api_key}.get(provider)
    return key if key and key.get_secret_value() else None


async def current_model(sessions, settings: Settings) -> tuple[ModelChoice, SecretStr | None] | None:
    """The saved choice, otherwise whatever key is in the environment."""
    async with sessions() as session:
        saved = await session.get(ModelSettings, DEFAULT_TENANT)
    if saved is None:
        return _environment_model(settings)
    choice = ModelChoice.model_validate(saved.choice)
    key = decrypt(settings, saved.secret) if saved.secret else _environment_key(settings, choice.provider)
    return choice, key


async def _key_for(body: ModelInput, sessions, settings: Settings) -> tuple[SecretStr | None, bool]:
    """The key to use and whether it is a stored one. A stored key is never sent to a new provider or address."""
    if body.key and body.key.get_secret_value():
        return body.key, False
    async with sessions() as session:
        saved = await session.get(ModelSettings, DEFAULT_TENANT)
    if saved and saved.secret:
        old = ModelChoice.model_validate(saved.choice)
        if (old.provider, old.endpoint) == (body.choice.provider, body.choice.endpoint):
            return decrypt(settings, saved.secret), True
    return _environment_key(settings, body.choice.provider), False


@router.get("/model")
async def get_model(request: Request) -> dict:
    state = request.app.state
    try:
        found = await current_model(state.sessions, state.settings)
    except SecretError as error:
        raise HTTPException(409, str(error)) from None
    if found is None:
        return {"configured": False}
    return {"configured": True, "choice": found[0].model_dump(exclude_none=True), "has_key": found[1] is not None}


@router.put("/model")
async def save_model(body: ModelInput, request: Request) -> dict:
    state = request.app.state
    try:
        key, stored = await _key_for(body, state.sessions, state.settings)
        given = body.key and body.key.get_secret_value()
        secret = encrypt(state.settings, key) if given or stored else None
    except SecretError as error:
        raise HTTPException(409, str(error)) from None
    async with state.sessions.begin() as session:
        await session.merge(ModelSettings(tenant_id=DEFAULT_TENANT, secret=secret,
                                          choice=body.choice.model_dump(exclude_none=True)))
    return {"configured": True, "choice": body.choice.model_dump(exclude_none=True), "has_key": key is not None}


@router.post("/model/test")
async def try_model(body: ModelInput, request: Request) -> dict:
    state = request.app.state
    try:
        key, _ = await _key_for(body, state.sessions, state.settings)
    except SecretError as error:
        raise HTTPException(409, str(error)) from None
    problem = await test_connection(body.choice, key)
    return {"ok": problem is None, "message": problem or "The model works and can use tools."}


async def _conversation(session, conversation_id: uuid.UUID) -> Conversation:
    found = await session.get(Conversation, conversation_id)
    if found is None or found.tenant_id != DEFAULT_TENANT:
        raise HTTPException(404, "There is no such conversation.")
    return found


@router.post("/conversations", status_code=201)
async def new_conversation(request: Request) -> dict:
    c = Conversation(id=uuid.uuid4(), tenant_id=DEFAULT_TENANT, title="New conversation")
    async with request.app.state.sessions.begin() as session:
        session.add(c)
    return {"id": c.id, "title": c.title}


@router.get("/conversations")
async def list_conversations(request: Request) -> list[dict]:
    async with request.app.state.sessions() as session:
        rows = await session.execute(select(Conversation.id, Conversation.title, Conversation.created_at).where(
            Conversation.tenant_id == DEFAULT_TENANT).order_by(Conversation.created_at.desc()).limit(100))
        return [dict(r._mapping) for r in rows]


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: uuid.UUID, request: Request) -> dict:
    async with request.app.state.sessions() as session:
        c = await _conversation(session, conversation_id)
        scenarios = await session.scalars(select(SavedScenario).where(
            SavedScenario.conversation_id == c.id).order_by(SavedScenario.created_at))
        return {"id": c.id, "title": c.title, "messages": c.messages, "scenarios": [
            {"id": s.id, "name": s.name, "pack": s.pack, "parent_id": s.parent_id} for s in scenarios]}


@router.get("/conversations/{conversation_id}/scenarios")
async def get_scenarios(conversation_id: uuid.UUID, request: Request) -> list[dict]:
    """The scenarios with all their data, oldest first."""
    async with request.app.state.sessions() as session:
        await _conversation(session, conversation_id)
        rows = await session.scalars(select(SavedScenario).where(
            SavedScenario.conversation_id == conversation_id).order_by(SavedScenario.created_at))
        return [{"id": s.id, "name": s.name, "pack": s.pack, "parent_id": s.parent_id, "data": s.data} for s in rows]


@router.post("/conversations/{conversation_id}/messages")
async def send(conversation_id: uuid.UUID, body: UserMessage, request: Request) -> StreamingResponse:
    """Server-sent events: `progress` while working, then one `answer` or `error`."""
    state = request.app.state
    async with state.sessions() as session:
        conversation = await _conversation(session, conversation_id)
    try:
        found = await current_model(state.sessions, state.settings)
    except SecretError as error:
        raise HTTPException(409, str(error)) from None
    if found is None:
        raise HTTPException(409, "No AI model is set up yet.")
    try:
        model = state.model or make_model(*found)
    except Exception as error:  # noqa: BLE001 - for example no cloud identity on this machine
        raise HTTPException(409, explain_error(error)) from None
    return StreamingResponse(_turn(state.sessions, conversation, body.text, model), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


def _event(name: str, **data) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


async def _turn(sessions, c: Conversation, text: str, model):
    steps: asyncio.Queue[str] = asyncio.Queue()
    deps = Deps(sessions=sessions, tenant_id=c.tenant_id, conversation_id=c.id, notify=steps.put_nowait,
                user_texts=[*(m["text"] for m in c.messages if m["role"] == "user"), text])
    history = ModelMessagesTypeAdapter.validate_python(c.history)
    task = asyncio.create_task(asyncio.wait_for(agent.run(
        text, model=model, deps=deps, message_history=history, usage_limits=UsageLimits(request_limit=30)),
        TURN_SECONDS))
    task.add_done_callback(lambda _: steps.put_nowait(""))  # wakes the loop below
    try:
        while not (task.done() and steps.empty()):
            try:
                step = await asyncio.wait_for(steps.get(), 15)
            except TimeoutError:
                yield ": still working\n\n"  # keeps proxies from closing the connection
                continue
            if step:
                yield _event("progress", text=step)
        try:
            result = task.result()
        except (AgentRunError, TimeoutError) as error:
            yield _event("error", text=explain_error(error))
            return
        except Exception as error:  # noqa: BLE001 - its text may hold customer data
            log.error("Chat turn failed: %s", type(error).__name__)
            yield _event("error", text="Something went wrong. Please try again.")
            return
        answer = {"text": result.output, "unverified_numbers": deps.unverified}
        messages = [*c.messages, {"role": "user", "text": text}, {"role": "assistant", **answer}]
        async with sessions.begin() as session:
            saved = await session.execute(update(Conversation).where(
                Conversation.id == c.id, Conversation.turns == c.turns).values(
                turns=c.turns + 1, messages=messages, title=text[:80] if c.turns == 0 else c.title,
                history=ModelMessagesTypeAdapter.dump_python(result.all_messages(), mode="json")))
        if saved.rowcount == 0:
            yield _event("error", text="Another message was sent in this conversation at the same time.")
            return
        yield _event("answer", **answer)
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
