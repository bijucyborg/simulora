"""Chat and model settings."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from contextlib import suppress

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import cast, func, select, update
from sqlalchemy.dialects.postgresql import JSONB

from agent.assistant import AssistantError, Question, load_history
from agent.assistant import answer as run_assistant
from agent.matching import under_the_hood
from agent.providers import DEFAULTS, ModelChoice, explain_error, make_model, test_connection
from agent.tooling import Deps

from .access import IN_WORKSPACE, Access, Admin, Planner, Right, Viewer
from .config import Settings
from .models import Conversation, ModelSettings, SavedScenario
from .secrets import SecretError, decrypt, encrypt

log = logging.getLogger(__name__)
router = APIRouter(prefix=IN_WORKSPACE)
TURN_SECONDS = 1800


class ModelInput(BaseModel):
    choice: ModelChoice
    key: SecretStr | None = Field(default=None, description="Leave out to keep the stored key")


class UserMessage(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    time_zone: str = Field(default="UTC", max_length=60, description="Where the user is, such as Europe/Vienna")


def _environment_model(settings: Settings) -> tuple[ModelChoice, SecretStr] | None:
    for provider, key in (("google", settings.gemini_api_key), ("anthropic", settings.anthropic_api_key)):
        if key.get_secret_value():
            return ModelChoice(provider=provider, model=DEFAULTS[provider]), key
    return None


def _environment_key(settings: Settings, provider: str) -> SecretStr | None:
    key = {"google": settings.gemini_api_key, "anthropic": settings.anthropic_api_key,
           "openai": settings.openai_api_key}.get(provider)
    return key if key and key.get_secret_value() else None


async def current_model(at: Access) -> tuple[ModelChoice, SecretStr | None] | None:
    """The saved choice, otherwise whatever key is in the environment."""
    settings = at.settings
    async with at.sessions() as session:
        saved = await session.get(ModelSettings, at.workspace_id)
    if saved is None:
        return _environment_model(settings)
    choice = ModelChoice.model_validate(saved.choice)
    key = decrypt(settings, saved.secret) if saved.secret else _environment_key(settings, choice.provider)
    return choice, key


async def _key_for(body: ModelInput, at: Access) -> tuple[SecretStr | None, bool]:
    """The key to use and whether it is a stored one. A stored key is never sent to a new provider or address."""
    if body.key and body.key.get_secret_value():
        return body.key, False
    async with at.sessions() as session:
        saved = await session.get(ModelSettings, at.workspace_id)
    if saved and saved.secret:
        old = ModelChoice.model_validate(saved.choice)
        if (old.provider, old.endpoint) == (body.choice.provider, body.choice.endpoint):
            return decrypt(at.settings, saved.secret), True
    return _environment_key(at.settings, body.choice.provider), False


@router.get("/model")
async def get_model(at: Viewer) -> dict:
    try:
        found = await current_model(at)
    except SecretError as error:
        raise HTTPException(409, str(error)) from None
    if found is None:
        return {"configured": False}
    shown = None if at.can(Right.ADMIN) else {"provider", "model"}  # addresses and projects are for admins
    return {"configured": True, "choice": found[0].model_dump(exclude_none=True, include=shown), "has_key": found[1] is not None}


@router.put("/model")
async def save_model(body: ModelInput, at: Admin) -> dict:
    try:
        key, stored = await _key_for(body, at)
        given = body.key and body.key.get_secret_value()
        secret = encrypt(at.settings, key) if given or stored else None
    except SecretError as error:
        raise HTTPException(409, str(error)) from None
    async with at.sessions.begin() as session:
        at.note(session, f"set the AI model to {body.choice.provider}, {body.choice.model}")
        await session.merge(ModelSettings(workspace_id=at.workspace_id, secret=secret,
                                          choice=body.choice.model_dump(exclude_none=True)))
    return {"configured": True, "choice": body.choice.model_dump(exclude_none=True), "has_key": key is not None}


@router.post("/model/test")
async def try_model(body: ModelInput, at: Admin) -> dict:
    try:
        key, _ = await _key_for(body, at)
    except SecretError as error:
        raise HTTPException(409, str(error)) from None
    problem = await test_connection(body.choice, key)
    return {"ok": problem is None, "message": problem or "The model works and can use tools."}


async def _conversation(session, at: Access, conversation_id: uuid.UUID) -> Conversation:
    found = await at.find(session, Conversation, conversation_id)
    if found is None:
        raise HTTPException(404, "There is no such conversation.")
    return found


@router.post("/conversations", status_code=201)
async def new_conversation(at: Planner) -> dict:
    c = Conversation(id=uuid.uuid4(), workspace_id=at.workspace_id, title="New conversation")
    async with at.sessions.begin() as session:
        session.add(c)
    return {"id": c.id, "title": c.title}


@router.get("/conversations")
async def list_conversations(at: Viewer) -> list[dict]:
    async with at.sessions() as session:
        rows = await session.execute(select(Conversation.id, Conversation.title, Conversation.created_at).where(
            Conversation.workspace_id == at.workspace_id).order_by(Conversation.created_at.desc()).limit(100))
        return [dict(r._mapping) for r in rows]


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: uuid.UUID, at: Viewer) -> dict:
    async with at.sessions() as session:
        c = await _conversation(session, at, conversation_id)
        scenarios = await session.scalars(select(SavedScenario).where(
            SavedScenario.conversation_id == c.id).order_by(SavedScenario.created_at))
        return {"id": c.id, "title": c.title, "messages": c.messages, "scenarios": [
            {"id": s.id, "name": s.name, "pack": s.pack, "parent_id": s.parent_id} for s in scenarios]}


@router.get("/conversations/{conversation_id}/answers/{place}/record")
async def answer_record(conversation_id: uuid.UUID, place: int, at: Planner) -> dict:
    """Every request to the AI model and every tool call behind an answer. Only for those who may read business data
    themselves, because the results of tools can contain examples of it."""
    async with at.sessions() as session:
        await _conversation(session, at, conversation_id)
        records = await session.scalar(select(Conversation.records).where(Conversation.id == conversation_id))
    if str(place) not in (records or {}):
        raise HTTPException(404, "There is no record for this answer.")
    return {"calls": records[str(place)]}


@router.post("/conversations/{conversation_id}/messages")
async def send(conversation_id: uuid.UUID, body: UserMessage, at: Planner) -> StreamingResponse:
    """Server-sent events: `progress` while working, then one `answer` or `error`."""
    async with at.sessions() as session:
        conversation = await _conversation(session, at, conversation_id)
    try:
        found = await current_model(at)
    except SecretError as error:
        raise HTTPException(409, str(error)) from None
    if found is None:
        raise HTTPException(409, "No AI model is set up yet.")
    try:
        model = at.model or make_model(*found)
    except Exception as error:  # noqa: BLE001 - for example no cloud identity on this machine
        raise HTTPException(409, explain_error(error)) from None
    return StreamingResponse(_turn(at, conversation, body, model), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


def _event(name: str, **data) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


async def _card(deps: Deps, asked: Question) -> dict:
    """What the interface shows next to a question. The steps come from the matches, not from the model."""
    if asked.about == "data":
        return {"found": asked.found, "steps": await under_the_hood(deps)}
    return {"connect": True} if asked.about == "connect" else {}


async def _turn(at: Access, c: Conversation, body: UserMessage, model):
    sessions, text = at.sessions, body.text
    steps: asyncio.Queue[str] = asyncio.Queue()
    deps = Deps(sessions=sessions, workspace_id=c.workspace_id, conversation_id=c.id, notify=steps.put_nowait, access=at,
                time_zone=body.time_zone, draft=dict(c.draft or {}),
                user_texts=[*(m["text"] for m in c.messages if m["role"] == "user"), text])
    task = asyncio.create_task(asyncio.wait_for(run_assistant(deps, model, text, load_history(c.history, c.messages)),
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
        except AssistantError as error:
            yield _event("error", text=str(error))
            return
        except TimeoutError as error:
            yield _event("error", text=explain_error(error))
            return
        except Exception as error:  # noqa: BLE001 - its text may hold customer data
            log.error("Chat turn failed: %s", type(error).__name__)
            yield _event("error", text="Something went wrong. Please try again.")
            return
        answer = {"text": result.text, "choices": result.choices, "unverified_numbers": result.unverified,
                  "assumed": deps.assumed, **(await _card(deps, result.asked) if result.asked else {}),
                  "how": {"steps": deps.steps, "numbers_checked": result.checked, "model": model.label,
                          "model_calls": deps.calls, "tokens": deps.tokens, "recorded": True}}
        messages = [*c.messages, {"role": "user", "text": text, "by": at.user.name}, {"role": "assistant", **answer}]
        async with sessions.begin() as session:
            saved = await session.execute(update(Conversation).where(
                Conversation.id == c.id, Conversation.turns == c.turns).values(
                turns=c.turns + 1, messages=messages, title=text[:80] if c.turns == 0 else c.title,
                history=result.history, draft=deps.draft or None,
                records=func.coalesce(Conversation.records, cast({}, JSONB)).op("||")(
                    cast({str(len(messages) - 1): deps.raw}, JSONB))))
        if saved.rowcount == 0:
            yield _event("error", text="Another message was sent in this conversation at the same time.")
            return
        yield _event("answer", **answer)
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
