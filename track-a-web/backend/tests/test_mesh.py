"""Offline gateway: duplicates, out-of-order snapshots, cancellation markers, receipts.

These use the synthetic already-verified fixture (no real signatures). A FakeCodec stands in for
the mobile team's codec to exercise the HTTP routes and receipt retry semantics; it does not
prove compatibility with the real wire format.
"""
from __future__ import annotations

import base64
import json

import pytest

from app.adapters.mesh_codec import event_from_fixture, set_codec
from app.db import transaction
from app.errors import AppError
from app.models import Incident, Outbox
from app.seed import did
from app.services.mesh import retry_pending_signing
from sqlalchemy import func, select

from .helpers import confirm_need, fixture, incident, ingest, plan_preview, triage


class FakeCodec:
    def __init__(self, fail: bool = False):
        self.fail = fail

    def decode_and_verify(self, body: bytes):
        data = json.loads(body)
        if data.get("tampered"):
            raise ValueError("bad signature")
        return event_from_fixture(data)

    def sign_receipt(self, payload):
        if self.fail:
            raise RuntimeError("signer offline")
        return f"receipt:{payload['event_id']}:{payload['result']}".encode()

    def sign_status(self, payload):
        if self.fail:
            raise RuntimeError("signer offline")
        return f"status:{payload['operational_version']}".encode()

    def trust_directory(self):
        return b"\xa1dtrustv1"


def count_incidents() -> int:
    with transaction() as db:
        return db.execute(select(func.count(Incident.id))).scalar_one()


def test_two_gateways_one_incident():
    a = ingest("mesh_school_water.json", gateway="gw-A")
    b = ingest("mesh_school_water.json", gateway="gw-B")
    assert a["result"] == "created" and b["result"] == "duplicate"
    assert a["incident_id"] == b["incident_id"] and count_incidents() == 1
    assert a["receipt_status"] == "pending" and b["receipt_status"] == "pending"  # no signer installed


def test_changed_digest_under_same_id_is_conflict():
    ingest("mesh_school_water.json")
    with pytest.raises(AppError) as e:
        ingest("mesh_school_water.json", event_digest="sha256:other")
    assert e.value.code == "event_digest_conflict"


def test_update_before_creation_and_old_snapshot_cannot_overwrite(api):
    up = ingest("mesh_school_water_rev2.json")
    assert up["result"] == "created"
    old = ingest("mesh_school_water.json")
    assert old["result"] == "stale_ignored"
    coord = api("coord")
    inc = incident(coord, up["incident_id"])
    assert inc["needs"][0]["quantity"] == 3 and inc["mesh"]["source_revision"] == 2


def test_cancellation_first_is_terminal(api):
    c = ingest("mesh_school_cancel_rev3.json")
    assert c["result"] == "cancelled"
    s1 = ingest("mesh_school_water.json")
    s2 = ingest("mesh_school_water_rev2.json")
    assert s1["result"] == s2["result"] == "ignored_cancelled"
    with transaction() as db:
        inc = db.get(Incident, c["incident_id"])
        assert inc.state == "CANCELLED" and inc.cancellation_status == "confirmed"
    assert count_incidents() == 1


def test_old_packet_never_restores_cancelled_request():
    ingest("mesh_school_water.json")
    assert ingest("mesh_school_cancel_rev3.json")["result"] == "cancelled"
    # even a higher revision cannot reopen a cancellation marker
    later = ingest("mesh_school_water_rev2.json", event_id="evt-x", source_revision=9)
    assert later["result"] == "ignored_cancelled"


def test_update_after_reservation_flags_reconciliation_and_blocks_allocation(api):
    created = ingest("mesh_school_water.json")
    coord = api("coord")
    inc = incident(coord, created["incident_id"])
    confirm_need(coord, inc["needs"][0], "water_kit")
    triage(coord, created["incident_id"])
    r = coord.post("/stock/movements", json={"kind": "reserve", "need_id": inc["needs"][0]["id"],
                                             "lot_id": str(did("lot.amel.kit")), "quantity": 1})
    assert r.status_code == 200
    up = ingest("mesh_school_water_rev2.json")
    assert up["result"] == "updated"
    inc = incident(coord, created["incident_id"])
    assert inc["needs_reconcile"] and inc["needs_review"] and inc["needs"][0]["quantity"] == 3
    assert inc["needs"][0]["reserved"] == 1  # reservation kept, nothing silently dropped
    plan = plan_preview(coord, "water_kit")
    assert any(e["reason"] == "reconciliation_required" for e in plan["excluded"])
    r = coord.post("/stock/movements", json={"kind": "reserve", "need_id": inc["needs"][0]["id"],
                                             "lot_id": str(did("lot.atlas.kit")), "quantity": 1})
    assert r.status_code == 409 and r.json()["code"] == "reconciliation_required"
    r = coord.post(f"/incidents/{inc['id']}/reconcile", json={"expected_version": inc["version"],
                                                              "reason": "called requester: 3 kits"})
    assert r.status_code == 200
    assert not incident(coord, inc["id"])["needs_reconcile"]


def test_cancel_with_active_work_requires_field_review(api):
    created = ingest("mesh_school_water.json")
    coord = api("coord")
    inc = incident(coord, created["incident_id"])
    confirm_need(coord, inc["needs"][0], "water_kit")
    triage(coord, created["incident_id"])
    coord.post("/stock/movements", json={"kind": "reserve", "need_id": inc["needs"][0]["id"],
                                         "lot_id": str(did("lot.amel.kit")), "quantity": 1})
    c = ingest("mesh_school_cancel_rev3.json")
    assert c["result"] == "cancel_review"
    inc = incident(coord, created["incident_id"])
    assert inc["state"] != "CANCELLED" and inc["cancellation_status"] == "requested" and inc["needs_review"]


def test_stale_event_is_flagged(api):
    created = ingest("mesh_school_water.json", age_minutes=60 * 48)
    inc = incident(api("coord"), created["incident_id"])
    assert inc["stale"] and inc["needs_review"]


def test_mesh_routes_disabled_without_codec(api):
    anon = api()
    r = anon.post("/mesh/events", content=b"\xa0")
    assert r.status_code == 503 and r.json()["code"] == "mesh_codec_unavailable"
    assert anon.get("/mesh/trust-directory").status_code == 503
    assert anon.post("/mesh/updates", json={"incident_keys": []}).status_code == 503


def test_mesh_routes_with_codec_return_same_receipt_on_retry(api):
    set_codec(FakeCodec())
    anon = api()
    body = json.dumps(fixture("mesh_school_water.json")).encode()
    r1 = anon.c.post("/api/v1/mesh/events", content=body, headers={"Content-Type": "application/cbor"})
    r2 = anon.c.post("/api/v1/mesh/events", content=body, headers={"Content-Type": "application/cbor"})
    assert r1.status_code == r2.status_code == 200
    a, b = r1.json(), r2.json()
    assert a["result"] == "created" and b["result"] == "duplicate"
    assert a["receipt_status"] == "signed" and a["receipt_event_bytes"] == b["receipt_event_bytes"]
    assert base64.b64decode(a["receipt_event_bytes"]).startswith(b"receipt:evt-demo-school-0001")
    assert {"result", "event_id", "event_digest", "receipt_event_bytes"} <= set(a)
    tampered = anon.c.post("/api/v1/mesh/events", content=json.dumps({"tampered": True}).encode())
    assert tampered.status_code == 400
    assert anon.c.post("/api/v1/mesh/events", content=b"x" * 20000).status_code == 413
    assert anon.get("/mesh/trust-directory").content == b"\xa1dtrustv1"

    # A coordinator change queues a status event; the relay page carries only signed bytes.
    coord = api("coord")
    triage(coord, a["incident_id"])
    with transaction() as db:
        retry_pending_signing(db, FakeCodec())
    key = {"owner_fingerprint": "fp-demo-owner-7f3a", "request_id": "req-0001"}
    page = anon.post("/mesh/updates", json={"incident_keys": [key]}).json()
    kinds = [i["kind"] for i in page["items"]]
    assert "receipt" in kinds and "status" in kinds
    assert all(set(i) == {"owner_fingerprint", "request_id", "kind", "event_bytes"} for i in page["items"])
    nxt = anon.post("/mesh/updates", json={"incident_keys": [key], "cursor": page["next_cursor"]}).json()
    assert nxt["items"] == []
    too_many = [{"owner_fingerprint": f"o{i}", "request_id": "r"} for i in range(33)]
    assert anon.post("/mesh/updates", json={"incident_keys": too_many}).status_code == 422
    # Alias route for mesh clients
    assert coord.get("/incidents/fp-demo-owner-7f3a/req-0001").json()["id"] == a["incident_id"]


def test_signer_unavailable_keeps_pending_work_for_safe_retry():
    res = ingest("mesh_school_water.json", codec=FakeCodec(fail=True))
    assert res["receipt_status"] == "pending"
    with transaction() as db:
        assert retry_pending_signing(db, FakeCodec()) >= 1
    again = ingest("mesh_school_water.json", gateway="gw-B")
    assert again["receipt_status"] == "signed"
    with transaction() as db:
        assert db.execute(select(func.count(Outbox.id)).where(Outbox.status == "pending")).scalar_one() == 0
