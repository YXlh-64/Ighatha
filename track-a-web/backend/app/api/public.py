"""Health, authentication, public intake, reference lists and the offline gateway routes."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..adapters import llm
from ..adapters.mesh_codec import MAX_EVENT_BYTES, get_codec
from ..config import get_settings
from ..db import get_db
from ..errors import AppError
from ..models import Area, Donation, Organization, Task
from ..schemas import IntakeIn, LoginIn, MeOut, PreviewIn, ReceiptOut, SignupIn
from ..security import rate_limiter
from ..services import auth as auth_svc
from ..services import incidents as inc_svc
from ..services import mesh as mesh_svc
from ..services.auth import Principal
from ..services.reports import list_organizations
from .deps import COOKIE, client_id, optional_principal, principal, tx

from ..adapters.mobile import configured_keys
from ..adapters.wire import pack
from ..services import mobile_gateway

router = APIRouter()


@router.get("/health/live", tags=["system"])
def live():
    return {"status":"ok"}


@router.get("/health/ready", tags=["system"])
def ready(db: Session = Depends(get_db)):
    db.execute(text("select 1"))
    return {"status":"ready"}


@router.get("/health", tags=["system"])
def health(db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        db.execute(text("select 1"))
        database = "ok"
    except Exception:
        database = "unavailable"
    s = get_settings()
    ep = llm.resolve_endpoint(s)
    return {
        "status": "ok" if database == "ok" else "degraded",
        "database": database,
        "inference": "manual" if isinstance(ep, str) else ep.provider,
        "inference_note": ep if isinstance(ep, str) else None,
        "mesh_codec": "configured" if configured_keys() or get_codec() else "unavailable",
        "mode": s.app_mode,
    }


# --------------------------------------------------------------------------- auth


def _me(p: Principal) -> MeOut:
    return MeOut(user_id=p.user_id, login=p.login, display_name=p.display_name, roles=p.roles(),
                 warehouse_orgs=sorted(p.warehouse_orgs), warehouse_ids=sorted(p.warehouse_ids),
                 volunteer_org_id=p.volunteer_org_id, responder_skills=sorted(p.responder_skills),
                 field_orgs=sorted(p.field_orgs, key=str), volunteer_status=p.volunteer_status,
                 coordinator_orgs=sorted(p.coordinator_orgs, key=str), volunteer_id=p.volunteer_id,
                 csrf_token=p.csrf_token)


@router.post("/auth/login", response_model=MeOut, tags=["auth"])
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> MeOut:
    rate_limiter.check("login", f"{client_id(request)}:{data.login.lower()}", 10, 60)
    with tx(db):
        token, row, user = auth_svc.login(db, data.login, data.password)
    s = get_settings()
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=s.secure_cookies,
                        max_age=s.session_hours * 3600, path="/")
    return _me(auth_svc.load_principal(db, user, row.csrf_token))


@router.post("/auth/logout", tags=["auth"])
def logout(request: Request, response: Response, p: Principal = Depends(principal),
           db: Session = Depends(get_db)) -> dict[str, str]:
    with tx(db):
        auth_svc.logout(db, request.cookies.get(COOKIE))
    from ..assistant import state
    from ..security import token_hash
    state.logout((p.user_id, token_hash(request.cookies[COOKIE])))
    response.delete_cookie(COOKIE, path="/")
    return {"status": "signed_out"}


@router.get("/auth/me", response_model=MeOut, tags=["auth"])
def me(p: Principal = Depends(principal)) -> MeOut:
    return _me(p)


@router.post("/auth/signup", tags=["auth"], status_code=201)
def signup(data: SignupIn, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    rate_limiter.check("signup", client_id(request), 5, 60)
    with tx(db):
        user = auth_svc.signup_contributor(db, data.login, data.display_name, data.password, data.org_id)
    return {"user_id": user.id, "status": "pending_approval" if data.org_id else "active"}


# --------------------------------------------------------------------------- reference data


@router.get("/impact", tags=["reference"])
def impact(db: Session = Depends(get_db)):
    """Only platform totals. No location, individual data or drill-down filters."""
    return {
        "associations": db.scalar(select(func.count(Organization.id)).where(
            Organization.approved, ~Organization.is_default_intake)),
        "missions": db.scalar(select(func.count(Task.id)).where(Task.state == "done")),
        "donations": db.scalar(select(func.count(Donation.id)).where(Donation.status == "STOCKED")),
    }


@router.get("/areas", tags=["reference"])
def areas(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return [{"id": a.id, "name": a.name, "name_ar": a.name_ar}
            for a in db.execute(select(Area).order_by(Area.name)).scalars()]


@router.get("/organizations", tags=["reference"])
def organizations(db: Session = Depends(get_db),
                  p: Principal | None = Depends(optional_principal)) -> list[dict[str, Any]]:
    return list_organizations(db, include_pending=bool(p and p.is_admin))


# --------------------------------------------------------------------------- public intake


@router.post("/intake/preview", tags=["intake"])
def intake_preview(data: PreviewIn, request: Request) -> dict[str, Any]:
    """Temporary interpretation only. Zero operational writes; failures return manual entry."""
    rate_limiter.check("preview", client_id(request), 20, 60)
    return llm.interpret(data.text).as_dict()


@router.post("/intake/requests", response_model=ReceiptOut, status_code=201, tags=["intake"])
def intake_request(data: IntakeIn, request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    rate_limiter.check("intake", client_id(request), 30, 60)
    with tx(db):
        return inc_svc.create_web_request(db, data)


# --------------------------------------------------------------------------- offline gateway


def _require_codec():
    codec = get_codec()
    if codec is None:
        raise AppError(503, "mesh_codec_unavailable",
                       "Network mesh ingestion is disabled until the team codec and trust keys are "
                       "installed. Contact the gateway administrator.")
    return codec


async def wire_body(request: Request, limit: int) -> bytes:
    if request.url.scheme != "https":
        raise AppError(400, "https_required", "The mobile gateway requires HTTPS.")
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/cbor":
        raise AppError(415, "unsupported_media", "Expected a CBOR packet.")
    rate_limiter.check("mesh-global", "all", 1200, 60)
    rate_limiter.check("mesh-peer", client_id(request), 180, 60)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise AppError(413, "event_too_large", "Packet exceeds the size bound.")
        data.extend(chunk)
    return bytes(data)


CBOR = {"application/cbor": {"schema": {"type": "string", "format": "binary"}}}
WIRE_INPUT = {"requestBody": {"required": True, "content": CBOR}}
WIRE_OUTPUT = {200: {"description": "Canonical Android v1 CBOR packet", "content": CBOR}}


@router.post("/mesh/events", tags=["mesh"], response_class=Response, response_model=None,
             openapi_extra=WIRE_INPUT, responses={**WIRE_OUTPUT, 425: {"description": "Original CREATE pending"}})
async def mesh_event(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    keys = configured_keys()
    if keys is not None:
        raw = await wire_body(request, 2048)
        with tx(db):
            outcome = mobile_gateway.ingest(db, raw, keys)
        if outcome is None:
            raise AppError(425, "source_pending", "Waiting for the original signed request.")
        return Response(pack(outcome), media_type="application/cbor")
    codec = _require_codec()
    body = await request.body()
    if len(body) > MAX_EVENT_BYTES:
        raise AppError(413, "event_too_large", "Event exceeds the size bound.")
    try:
        event = codec.decode_and_verify(body)
    except Exception:
        raise AppError(400, "invalid_event", "Event failed verification.")
    with tx(db):
        return JSONResponse(jsonable_encoder(mesh_svc.ingest_verified_event(db, event, codec)))


class MeshKey(BaseModel):
    owner_fingerprint: str = Field(max_length=128)
    request_id: str = Field(max_length=128)


class MeshUpdatesIn(BaseModel):
    incident_keys: list[MeshKey] = Field(max_length=32)
    cursor: int = 0


@router.post("/mesh/updates", tags=["mesh"], response_class=Response, response_model=None,
             openapi_extra=WIRE_INPUT, responses=WIRE_OUTPUT)
async def mesh_updates(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    keys = configured_keys()
    if keys is not None:
        raw = await wire_body(request, 8192)
        with tx(db):
            page = mobile_gateway.updates(db, raw, keys)
        return Response(pack(page), media_type="application/cbor")
    _require_codec()
    try:
        data = MeshUpdatesIn.model_validate(await request.json())
    except ValueError:
        raise AppError(422, "invalid", "Invalid update query.") from None
    return JSONResponse(jsonable_encoder(mesh_svc.relay_updates(
        db, [(k.owner_fingerprint, k.request_id) for k in data.incident_keys], data.cursor)))


@router.get("/mesh/trust-directory", tags=["mesh"], response_class=Response, responses=WIRE_OUTPUT)
def trust_directory() -> Response:
    keys = configured_keys()
    if keys:
        return Response(keys.public_directory, media_type="application/cbor")
    codec = _require_codec()
    return Response(codec.trust_directory(), media_type="application/cbor")
