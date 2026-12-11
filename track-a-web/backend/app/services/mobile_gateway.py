"""Android v1 ingress and per-incident egress in the same PostgreSQL transaction as coordination."""

from datetime import datetime, timezone
import hmac
import time

from sqlalchemy import select, text

from ..adapters.mobile import source_event
from ..adapters.wire import check, decode, digest, kid, size
from ..errors import AppError, conflict
from ..models import Incident, MeshEvent, Outbox, utcnow
from .common import audit
from .mesh import _lock_key, ingest_verified_event


def invalid():
    return AppError(422, "invalid_mesh_event", "The packet could not be verified.")


def authorize_control(db, raw, envelope, owner, rid, keys):
    header = envelope[0]
    control = header[13]
    target = db.scalar(select(MeshEvent).where(MeshEvent.event_id == control[0].hex()))
    if target is None or target.result == "staged":
        raise AppError(425, "target_pending", "The signed source event is still pending.")
    if not target.wire_bytes or target.kind not in ("snapshot", "cancel"):
        raise invalid()
    original = decode(target.wire_bytes, 2048)[0]
    if not (
        target.owner_fp == owner
        and target.request_id == rid
        and original[4] == header[4]
        and target.source_revision == header[6]
        and target.event_digest == control[1].hex()
        and control[4] in original[12]
        and (control[2] == 0 or ((control[2] in (4, 5)) == (original[3] == 2)))
    ):
        raise invalid()
    # Our own returns are already durable. An unknown signature from our key is never new field work.
    if header[7] == keys.member[0]:
        saved = db.scalar(select(Outbox).where(Outbox.wire_id == header[1].hex()))
        if not saved or saved.signed_bytes != raw:
            raise invalid()
        return 1
    # Sequence allocation for all writers must follow the same incident lock as polling.
    db.get(Incident, target.incident_id, with_for_update=True)
    db.add(
        MeshEvent(
            event_id=header[1].hex(),
            event_digest=digest(raw).hex(),
            owner_fp=owner,
            request_id=rid,
            source_revision=header[6],
            kind="field",
            result="provisional",
            incident_id=target.incident_id,
            wire_bytes=raw,
            received_at=utcnow(),
            expires_at=datetime.fromtimestamp(header[9], timezone.utc),
        )
    )
    db.add(
        Outbox(
            incident_id=target.incident_id,
            kind="field",
            source_revision=header[6],
            event_ref=header[1].hex(),
            wire_id=header[1].hex(),
            status="signed",
            signed_bytes=raw,
            expires_at=datetime.fromtimestamp(header[9], timezone.utc),
        )
    )
    audit(
        db,
        None,
        "mesh.field_observation",
        "incident",
        target.incident_id,
        incident_id=target.incident_id,
        action_code=control[2],
        provisional=True,
    )
    return 0


def sign_work(db, work, inc, keys):
    if work.signed_bytes:
        return work.signed_bytes
    target = db.scalar(
        select(MeshEvent).where(
            MeshEvent.incident_id == inc.id,
            MeshEvent.wire_bytes.is_not(None),
            MeshEvent.kind.in_(("snapshot", "cancel")),
            MeshEvent.source_revision == work.source_revision,
        )
    )
    if not target:
        raise AppError(503, "mesh_target_unavailable", "Signing target is unavailable.")
    h = decode(target.wire_bytes, 2048)[0]
    if kid(keys.member[1]) not in h[12]:
        raise AppError(503, "recipient_key_unavailable", "The original destination key is required.")
    action, detail = 0, ""
    if work.kind == "status":
        state = work.payload["state"]
        if h[3] == 2:
            action = 5 if work.payload["cancellation_status"] == "confirmed" else 4
        else:
            action = {"ACCEPTED": 1, "IN_PROGRESS": 2, "RESOLVED": 3}.get(state, 0)
        # CR v1 can carry reviewed/assigned privately inside an exact signed receipt.
        detail = "CR_STATE/" + state
    now = int(time.time())
    raw = keys.response(h, target.wire_bytes, inc.mesh_reply_key, action, work.seq, now, detail)
    work.signed_bytes = raw
    work.wire_id = decode(raw, 2048)[0][1].hex()
    work.expires_at = datetime.fromtimestamp(now + 172800, timezone.utc)
    work.status = "signed"
    if work.kind == "receipt":
        target.receipt_event_bytes = raw
    db.flush()
    return raw


def apply_source(db, ev, keys, staged=None):
    result = ingest_verified_event(db, ev, staged=staged)
    work = db.scalar(select(Outbox).where(Outbox.kind == "receipt", Outbox.event_ref == ev.event_id))
    inc = db.get(Incident, work.incident_id)
    receipt = sign_work(db, work, inc, keys)
    return receipt, inc


def ingest(db, raw, keys):
    try:
        env = keys.verify(raw, int(time.time()))
        h = env[0]
        ev = source_event(raw, env, keys) if h[3] <= 2 else None
    except Exception:
        raise invalid() from None
    eid, owner, rid = h[1].hex(), digest(h[5]).hex(), h[2].hex()
    d = digest(raw)
    db.execute(text("select pg_advisory_xact_lock(hashtextextended(:id, 11))"), {"id": eid})
    _lock_key(db, owner, rid)
    prior = db.scalar(select(MeshEvent).where(MeshEvent.event_id == eid))
    if prior:
        if prior.wire_bytes != raw or prior.event_digest != d.hex():
            raise conflict("event_digest_conflict", "The event ID conflicts with an existing packet.")
        if prior.result == "rejected":
            raise invalid()
        if prior.result == "staged":
            return None
        return {0: 1, 1: h[1], 2: d, 3: prior.receipt_event_bytes or b""}
    if not ev:
        flag = authorize_control(db, raw, env, owner, rid, keys)
        return {0: flag, 1: h[1], 2: d, 3: b""}
    existing_revision = db.scalar(
        select(MeshEvent.id).where(
            MeshEvent.owner_fp == owner,
            MeshEvent.request_id == rid,
            MeshEvent.source_revision == h[6],
            MeshEvent.kind.in_(("snapshot", "cancel")),
            MeshEvent.wire_bytes.is_not(None),
        )
    )
    if existing_revision:
        raise conflict("revision_conflict", "A different packet already claims this revision.")
    if h[3] == 1 and not db.scalar(
        select(Incident.id).where(Incident.mesh_owner_fp == owner, Incident.mesh_request_id == rid)
    ):
        db.add(
            MeshEvent(
                event_id=eid,
                event_digest=d.hex(),
                owner_fp=owner,
                request_id=rid,
                source_revision=h[6],
                kind="snapshot",
                result="staged",
                wire_bytes=raw,
                expires_at=ev.expires_at,
            )
        )
        return None
    receipt, inc = apply_source(db, ev, keys)
    if h[3] in (0, 2):
        staged = db.scalars(
            select(MeshEvent)
            .where(MeshEvent.owner_fp == owner, MeshEvent.request_id == rid, MeshEvent.result == "staged")
            .order_by(MeshEvent.source_revision)
        )
        for row in staged:
            pending = source_event(row.wire_bytes, decode(row.wire_bytes, 2048), keys)
            if pending.incident_type != inc.type or (
                inc.mesh_reply_key and pending.reply_key != inc.mesh_reply_key
            ):
                row.result = "rejected"
            else:
                apply_source(db, pending, keys, staged=row)
    return {0: 0, 1: h[1], 2: d, 3: receipt}


def cursor(keys, scope, seq):
    serial = seq.to_bytes(8, "big")
    tag = hmac.digest(keys.seed, b"CR-CURSOR-v1\0" + scope + serial, "sha256")[:16]
    return serial + tag


def updates(db, raw, keys):
    try:
        body = decode(raw, 8192)
        check(set(body) == {0} and isinstance(body[0], list) and len(body[0]) <= 32)
        requests = []
        for item in body[0]:
            check(set(item) == {0, 1, 2} and size(item[0], 32) and size(item[1], 16))
            token = item[2]
            check(token == b"" or size(token, 24))
            seq = int.from_bytes(token[:8], "big")
            check(
                seq < 2**63
                and (not token or hmac.compare_digest(token, cursor(keys, item[0] + item[1], seq)))
            )
            requests.append((item[0], item[1], seq))
        check(len({(o, r) for o, r, _ in requests}) == len(requests))
    except Exception:
        raise invalid() from None
    packets, tokens = [], []
    # Consistent locking order for overlapping gateway queries, independent cursor per incident.
    for owner, rid, seq in sorted(requests):
        inc = db.scalar(
            select(Incident)
            .where(Incident.mesh_owner_fp == owner.hex(), Incident.mesh_request_id == rid.hex())
            .with_for_update()
        )
        if inc:
            works = db.scalars(
                select(Outbox)
                .where(
                    Outbox.incident_id == inc.id,
                    Outbox.seq > seq,
                    (Outbox.expires_at.is_(None)) | (Outbox.expires_at > utcnow()),
                )
                .order_by(Outbox.seq)
                .limit(32 - len(packets))
            )
            for work in works:
                packet = sign_work(db, work, inc, keys)
                signer = decode(packet, 2048)[0][7]
                if any(member[0] == signer for member in keys.directory[3]):
                    packets.append(packet)
                seq = work.seq
        tokens.append({0: owner, 1: rid, 2: cursor(keys, owner + rid, seq)})
    return {0: packets, 1: tokens}
