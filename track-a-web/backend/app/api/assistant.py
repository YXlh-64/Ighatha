"""Authenticated Wabel assistant. Tools are read-only; the original forms own every submission."""

import asyncio
from hashlib import sha256
from anyio import from_thread
import logging
from time import monotonic
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..assistant import drafts, provider, registry, state, workflows
from ..assistant.context import narrow, resolve
from ..assistant.knowledge import HOME, localized
from ..assistant.schemas import (
    Decision,
    Draft,
    Handoff,
    WorkflowDraft,
    Answer,
    DraftUpdate,
    NameFilters,
    Reply,
    Result,
    Scope,
    Space,
    Turn,
    Validate,
)
from ..config import get_settings
from ..db import get_db
from ..errors import AppError, forbidden, invalid
from ..security import rate_limiter, token_hash
from ..models import Incident
from ..services.auth import Principal, visible_incident_filter
from .deps import COOKIE, optional_principal, principal

router = APIRouter(prefix="/assistant", tags=["assistant"])
log = logging.getLogger("uvicorn.error.assistant")


def logged_tool(name):
    if name is None:
        return "none"
    if name in registry.TOOLS or name == "update_donation_draft":
        return name
    return "unregistered"


def log_selection(data, choice, source):
    name = choice.name if isinstance(choice, Decision) else None
    log.info(
        "assistant.selection turn=%s workspace=%s source=%s tool=%s",
        data.turn_id,
        data.workspace,
        source,
        logged_tool(name),
    )


def enabled():
    settings = get_settings()
    return settings.assistant_enabled and settings.llm_mode != "off"


def require_enabled():
    if not enabled():
        raise AppError(404, "assistant_disabled", "The assistant is disabled.")


def owner(request, p):
    return p.user_id, token_hash(request.cookies[COOKIE])


def fingerprint(c):
    return (
        c.scope.workspace,
        c.scope.org_id,
        c.scope.site_id,
        tuple(sorted(c.p.coordinator_orgs)),
        tuple(sorted(c.p.field_orgs)),
        tuple(sorted(c.p.warehouse_ids)),
        tuple(fingerprint(other) for other in c.related),
        tuple(sorted(registry.available(c))),
        tuple(sorted(c.targets)),
        c.p.volunteer_id,
        tuple(sorted(c.p.responder_skills)),
    )


def fresh(request, db, scope, original):
    db.rollback()
    p = optional_principal(request, db)
    if p is None:
        raise AppError(401, "unauthenticated", "Sign in to continue.")
    c = resolve(db, p, scope)
    if fingerprint(c) != original:
        raise state.expired()
    return c


@router.get("/capabilities")
def capabilities(
    workspace: Space,
    org_id: UUID | None = None,
    site_id: UUID | None = None,
    include_related_reads: bool = True,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    c = resolve(
        db,
        p,
        Scope(
            workspace=workspace,
            org_id=org_id,
            site_id=site_id,
            include_related_reads=include_related_reads,
        ),
    )
    return {
        "idle_seconds": get_settings().assistant_idle_minutes * 60,
        "enabled": enabled(),
        "tools": list(registry.read_contexts(c)) if enabled() else [],
        "suggestions": list(registry.quick_actions(c)) if enabled() else [],
        "sites": [{"id": r.id, "name": r.name} for r in c.sites],
        "choose_org": False,
        "choose_site": False,
    }


@router.post("/conversations")
def create_conversation(
    data: Scope,
    request: Request,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    require_enabled()
    c = resolve(db, p, data)
    rate_limiter.check("assistant-session", str(p.user_id), 12, 60)
    with state.LOCK:
        state.prune()
        if len(state.sessions) >= 1024:
            raise AppError(429, "assistant_busy", "Try again shortly.")
        conv = state.Conversation(owner(request, p), fingerprint(c))
        state.sessions[conv.id] = conv
        return {"id": conv.id}


@router.delete("/conversations/{cid}", status_code=204)
def clear(cid: UUID, request: Request, p: Principal = Depends(principal)):
    state.clear(cid, owner(request, p))


async def inference(conv, call, kwargs, deadline):
    task = asyncio.create_task(call(**kwargs))
    try:
        async with asyncio.timeout(max(0, deadline - monotonic())):
            while not task.done():
                await asyncio.wait([task], timeout=0.2)
                with state.LOCK:
                    state.lookup(conv.id, conv.owner, conv.scope)
            return await task
    except TimeoutError as exc:
        raise provider.Unavailable("deadline") from exc
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def choose(data, c, conv, deadline):
    if data.quick_action:
        quick = registry.quick_actions(c).get(data.quick_action)
        if not quick:
            raise forbidden("Action unavailable in this workspace.")
        decision = Decision(name=quick[0], arguments=quick[1])
        log_selection(data, decision, "quick_action")
        return decision
    contexts = registry.read_contexts(c)
    manifest = [
        registry.TOOLS[name].manifest(name, context)
        for name, context in contexts.items()
        if name != "unsupported"
    ]
    items = []
    if conv.draft and "prepare_donation_draft" in registry.available(c):
        items = [line.evidence for line in conv.draft.items]
        manifest.append(
            {
                "name": "update_donation_draft",
                "description": "Update only the indicated fields of the current offer. Copy location and availability verbatim.",
                "parameters": DraftUpdate.model_json_schema(),
            }
        )
    request = dict(
        settings=get_settings(),
        tools=manifest,
        text=data.message,
        workspace=c.scope.workspace,
        history=list(conv.history),
        locale=data.language,
        draft_items=items,
    )
    decision = from_thread.run(inference, conv, provider.select_tool, request, deadline)
    log_selection(data, decision, "model")
    if isinstance(decision, Decision) and decision.name in contexts:
        try:
            tool_arguments(
                registry.TOOLS[decision.name],
                contexts[decision.name],
                decision.arguments,
            )
        except ValidationError as exc:
            # One schema correction within the same deadline. Only diagnostics go to the model.
            request["tools"] = [
                tool for tool in manifest if tool["name"] == decision.name
            ]
            request["correction"] = [
                (str(error["loc"][0])[:80], error["type"])
                for error in exc.errors()
                if error["loc"]
            ]
            decision = from_thread.run(
                inference, conv, provider.select_tool, request, deadline
            )
            log_selection(data, decision, "model_retry")
    return decision


def tool_arguments(spec, c, arguments):
    fields = spec.scope_fields(c)
    filters = NameFilters.model_validate(
        {k: v for k, v in arguments.items() if k in fields}
    )
    args = spec.schema.model_validate(
        {k: v for k, v in arguments.items() if k not in fields}
    )
    return filters, args


def execute_tool(db, c, choice, data, conv, replay, message):
    tool = choice.name
    allowed = registry.available(c)
    if (
        tool == "update_donation_draft"
        and conv.draft
        and "prepare_donation_draft" in allowed
    ):
        draft = (
            conv.draft
            if replay
            else drafts.update(
                db,
                conv.draft,
                DraftUpdate.model_validate(choice.arguments),
                data.message,
            )
        )
        return Result(
            type="draft",
            message=localized(data.language, "Updated your draft.", "حُدّثت المسودة."),
            draft=draft,
            actions=["offer"],
        )
    spec = allowed.get(tool)
    if spec is None:
        if tool not in registry.TOOLS:
            raise provider.Unavailable("unknown_tool")
        return registry.unsupported(c, data.language)
    filters, args = tool_arguments(spec, c, choice.arguments)
    c = narrow(c, filters.model_dump(exclude_none=True), data.language)
    if isinstance(c, Result):
        return c
    if not spec.allowed(c):
        return registry.unsupported(c, data.language)
    if replay and conv.workflow and tool.startswith("prepare_"):
        return Result(
            type="draft",
            message=localized(data.language, "Review your draft.", "راجع مسودتك."),
            workflow=workflows.validate_workflow(
                db, c, conv.workflow.model_copy(deep=True)
            ),
            actions=[conv.workflow.target],
        )
    if replay and conv.draft and tool == "prepare_donation_draft":
        return Result(
            type="draft",
            message=localized(
                data.language, "Review your current draft.", "راجع مسودتك الحالية."
            ),
            draft=drafts.validate(db, conv.draft.model_copy(deep=True)),
            actions=["offer"],
        )
    result = spec.run(db, c, args, data.language, message)
    result.site_id = c.scope.site_id
    return result


@router.post("/chat", response_model=Reply)
def chat(
    data: Turn,
    request: Request,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    require_enabled()
    start = monotonic()
    c = resolve(db, p, data)
    signature = sha256(
        data.model_dump_json(exclude={"conversation_id"}).encode()
    ).hexdigest()
    rate_limiter.check("assistant-turn", str(p.user_id), 6, 60)
    conv, replay = state.begin(
        data.conversation_id, owner(request, p), fingerprint(c), data.turn_id, signature
    )
    reason = "internal_error"
    tool = None
    try:
        db.rollback()  # release the connection before any inference
        deadline = start + 25
        if replay:
            choice = replay
            log_selection(data, choice, "replay")
        else:
            choice = choose(data, c, conv, deadline)
        if isinstance(choice, Decision):
            tool = choice.name
        c = fresh(request, db, data, conv.scope)
        narration = None
        pending = None
        allowed_targets = c.targets
        if isinstance(choice, Answer):
            result = Result(type="answer", message=choice.answer)
            history_reply = choice.answer[:3000]
        else:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise provider.Unavailable("deadline")
            db.execute(
                text("select set_config('statement_timeout', :ms, true)"),
                {"ms": str(max(1, int(remaining * 1000)))},
            )
            bound = registry.read_contexts(c).get(tool, c)
            allowed_targets = bound.targets
            message = data.message
            if not replay and conv.pending and conv.pending[0] == tool:
                message = conv.pending[1] + "\n" + message
            result = execute_tool(db, bound, choice, data, conv, replay, message)
            if result.type == "clarification":
                pending = conv.pending if replay else (tool, message[-8000:])
            # The provider can explain the action; identifiers, rows, addresses and counts stay on the server.
            if not data.quick_action and result.type not in (
                "unsupported",
                "clarification",
            ):
                metrics = dict(result._metrics)
                if result.count is not None:
                    metrics["count"] = result.count
                if replay:
                    narration = conv.narration
                else:
                    summary = (
                        registry.TOOLS[tool].description
                        if result.type == "information"
                        else result.message
                    )
                    if result.count == 0:
                        summary += " The database returned no matching records for the applied filters."
                    elif result._metrics:
                        summary += " The query succeeded. Answer with the requested measure. A follow-up naming a place asks for the same measure within that place."
                        if result.count:
                            summary += " Matching records exist. Use {{count}} only for a question about the number or existence of records."
                    elif result.count is not None:
                        summary += " The database found matching records for the applied filters. For a question about whether records exist, answer yes and use {{count}} for how many."
                    if result.site_id and result.type == "information":
                        summary += " These results cover one warehouse only."
                    db.rollback()
                    try:
                        narration = from_thread.run(
                            inference,
                            conv,
                            provider.describe,
                            dict(
                                settings=get_settings(),
                                text=data.message,
                                tool=tool,
                                summary=summary,
                                metrics=list(metrics),
                                query_arguments=choice.arguments
                                if result.type == "information"
                                else None,
                            ),
                            deadline,
                        )
                    except provider.Unavailable:
                        pass  # The authorized result and review controls are still usable.
                if narration and (
                    not metrics
                    or any("{{" + key + "}}" in narration for key in metrics)
                ):
                    rendered = narration
                    for key, value in metrics.items():
                        rendered = rendered.replace("{{" + key + "}}", str(value))
                    if "{{" not in rendered and "}}" not in rendered:
                        result.message = rendered
            history_reply = f"Used {tool}. Fetch records again for current facts."
            if pending:
                history_reply = f"Asked for a more specific name to continue {tool}."
        current = fresh(request, db, data, conv.scope)
        if tool == "list_urgent_requests" and result.cards:
            current = registry.read_contexts(current)[tool]
            ids = {r.record_id for r in result.cards}
            visible = set(
                db.scalars(
                    select(Incident.id).where(
                        Incident.id.in_(ids), visible_incident_filter(current.p)
                    )
                )
            )
            if ids != visible:
                raise state.expired()
        # Keep a complete card or omit it. The count still describes the full scoped query.
        while result.cards and len(result.model_dump_json().encode()) > 64000:
            result.cards.pop()
        if len(result.model_dump_json().encode()) > 64000:
            raise provider.Unavailable("output_limit")
        if not set(result.actions) <= allowed_targets:
            raise forbidden("Action unavailable.")
        state.finish(
            conv,
            data.turn_id,
            signature,
            choice,
            result.draft,
            result.workflow,
            exchange=(
                {"role": "user", "content": data.message or data.quick_action},
                {"role": "assistant", "content": history_reply},
            ),
            narration=narration,
            pending=pending,
        )
        reason = result.type
    except AppError as exc:
        reason = exc.code
        raise
    except (provider.Unavailable, ValidationError) as exc:
        reason = (
            exc.args[0]
            if isinstance(exc, provider.Unavailable)
            else "invalid_arguments"
        )
        fresh(request, db, data, conv.scope)
        with state.LOCK:
            state.lookup(conv.id, conv.owner, conv.scope)
        result = Result(
            type="unavailable",
            message=localized(
                data.language,
                "I couldn’t complete this request. Retry or open the workflow.",
                "تعذّر إكمال الطلب. أعد المحاولة أو افتح الصفحة مباشرة.",
            ),
            actions=[HOME[data.workspace]],
        )
    finally:
        with state.LOCK:
            conv.busy = False
        log.info(
            "assistant.turn_finished turn=%s schema=%s tool=%s outcome=%s ms=%d",
            data.turn_id,
            provider.VERSION,
            logged_tool(tool),
            reason,
            (monotonic() - start) * 1000,
        )
    return Reply(conversation_id=conv.id, turn_id=data.turn_id, **result.model_dump())


@router.post("/drafts/{draft_id}/validate", response_model=Draft)
def validate(
    draft_id: UUID,
    data: Validate,
    request: Request,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    require_enabled()
    c = resolve(db, p, data)
    if "prepare_donation_draft" not in registry.available(c):
        raise forbidden()
    signature = fingerprint(c)
    with state.edit(
        data.conversation_id,
        owner(request, p),
        signature,
        draft_id,
        data.version,
        "draft",
    ) as draft:
        if data.items is not None:
            if len(data.items) != len(draft.items):
                raise invalid(
                    "Review the existing lines before adding items in the form."
                )
            for i, edits in enumerate(data.items):
                draft.items[i] = draft.items[i].model_copy(
                    update=edits.model_dump(exclude_unset=True)
                )
        for key in ("method", "availability", "location"):
            if key in data.model_fields_set:
                setattr(draft, key, getattr(data, key))
        draft.version += 1
        drafts.validate(db, draft)
        fresh(request, db, data, signature)
    return draft


@router.post("/drafts/{draft_id}/handoff", response_model=WorkflowDraft)
def handoff(
    draft_id: UUID,
    data: Handoff,
    request: Request,
    p: Principal = Depends(principal),
    db: Session = Depends(get_db),
):
    require_enabled()
    c = resolve(db, p, data)
    signature = fingerprint(c)
    with state.edit(
        data.conversation_id,
        owner(request, p),
        signature,
        draft_id,
        data.version,
        "workflow",
    ) as draft:
        if data.mission_id is not None:
            if draft.kind != "report":
                raise invalid("Unexpected mission selection.")
            draft.mission_id = data.mission_id
        workflows.validate_workflow(db, c, draft)
        if draft.kind == "report" and not draft.mission_id:
            raise invalid("Choose an assigned mission.")
        fresh(request, db, data, signature)
    return draft
