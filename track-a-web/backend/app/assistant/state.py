"""Bounded, process-local task state; a session cookie and the same validated scope are required."""

import asyncio
from collections import OrderedDict, deque
from contextlib import asynccontextmanager, contextmanager, suppress
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic
from uuid import UUID, uuid4

from ..config import get_settings
from ..errors import AppError, conflict
from .schemas import Answer, Decision, Draft, WorkflowDraft

LOCK = Lock()


@dataclass
class Conversation:
    owner: tuple
    scope: tuple
    id: UUID = field(default_factory=uuid4)
    started: float = field(default_factory=monotonic)
    touched: float = field(default_factory=monotonic)
    busy: bool = False
    turns: OrderedDict = field(default_factory=OrderedDict)
    pending: tuple[str, str] | None = None
    narration: str | None = None
    history: deque = field(default_factory=lambda: deque(maxlen=8))
    draft: Draft | None = None
    workflow: WorkflowDraft | None = None


sessions: dict[UUID, Conversation] = {}


def expired():
    return conflict(
        "conversation_expired", "This conversation has ended. Start a new conversation."
    )


def prune():
    now = monotonic()
    s = get_settings()
    for cid, conv in list(sessions.items()):
        if (
            now - conv.started >= 60 * s.assistant_absolute_minutes
            or now - conv.touched >= 60 * s.assistant_idle_minutes
        ):
            del sessions[cid]


def lookup(cid, owner, scope=None):
    prune()
    conv = sessions.get(cid)
    if not conv or conv.owner != owner or (scope is not None and conv.scope != scope):
        raise expired()
    return conv


def begin(cid, owner, scope, turn_id, signature):
    with LOCK:
        prune()
        if sum(s.busy for s in sessions.values()) >= 16:
            raise AppError(
                429, "assistant_busy", "The assistant is busy. Try again shortly."
            )
        if cid:
            conv = lookup(cid, owner, scope)
        else:
            conv = next(
                (
                    s
                    for s in sessions.values()
                    if s.owner == owner and s.scope == scope and turn_id in s.turns
                ),
                None,
            )
            if conv is None:
                if len(sessions) >= 1024:
                    raise AppError(
                        429,
                        "assistant_busy",
                        "The assistant is busy. Try again shortly.",
                    )
                conv = Conversation(owner, scope)
                sessions[conv.id] = conv
        if conv.busy:
            raise conflict("turn_busy", "A turn is already in progress.")
        previous, choice = conv.turns.get(turn_id, (signature, None))
        if previous != signature:
            raise conflict(
                "turn_conflict", "This turn was already used with different input."
            )
        if turn_id in conv.turns and turn_id != next(reversed(conv.turns)):
            raise conflict("stale_turn", "A newer turn is available.")
        conv.busy = True
        conv.touched = monotonic()
        conv.turns[turn_id] = (signature, choice)
        if len(conv.turns) > 10:
            conv.turns.popitem(last=False)
        return conv, choice


def finish(
    conv,
    turn,
    signature,
    decision: Decision | Answer,
    draft=None,
    workflow=None,
    exchange=None,
    narration=None,
    pending=None,
):
    with LOCK:
        lookup(conv.id, conv.owner, conv.scope)
        if exchange and conv.turns[turn][1] is None:
            conv.history.extend(exchange)
        conv.turns[turn] = (signature, decision)
        conv.pending = pending
        conv.narration = narration
        if draft is not None or workflow is not None:
            conv.draft = draft
            conv.workflow = workflow
        conv.touched = monotonic()


def clear(cid, owner):
    with LOCK:
        del sessions[lookup(cid, owner).id]


def logout(owner):
    with LOCK:
        for cid in [cid for cid, s in sessions.items() if s.owner == owner]:
            del sessions[cid]


@asynccontextmanager
async def lifespan(app):
    """Erase expired drafts even when there are no incoming assistant requests."""

    async def sweep():
        while True:
            await asyncio.sleep(60)
            with LOCK:
                prune()

    worker = asyncio.create_task(sweep()) if get_settings().assistant_enabled else None
    try:
        yield
    finally:
        if worker:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


@contextmanager
def edit(cid, owner, scope, draft_id, version, field):
    with LOCK:
        conv = lookup(cid, owner, scope)
        current = getattr(conv, field)
        if (
            conv.busy
            or not current
            or current.id != draft_id
            or current.version != version
        ):
            raise conflict(
                "stale_draft", "This draft changed. Open the latest version."
            )
        conv.busy = True
        draft = current.model_copy(deep=True)
    try:
        yield draft
        with LOCK:
            lookup(cid, owner, scope)
            setattr(conv, field, draft)
            conv.touched = monotonic()
    finally:
        with LOCK:
            conv.busy = False
