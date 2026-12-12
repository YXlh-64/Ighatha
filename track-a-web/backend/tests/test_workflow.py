"""End-to-end demonstration (README §9) over real HTTP routes and persistent PostgreSQL data,
with the model switched off (manual extraction)."""
from __future__ import annotations

from datetime import timedelta

from app import db as dbmod
from app.models import Incident, utcnow
from .fixtures import did

from .helpers import (
    accept_task,
    assign,
    deliver,
    incident,
    plan_preview,
    setup_requests,
)


def test_full_request_flow_with_model_off(api):
    # Model off: preview falls back to manual entry and the flow continues.
    r = api().post("/intake/preview", json={"text": "في القاعة نحتاجو un kit d'eau و10 بطانيات"})
    assert r.status_code == 200 and r.json()["status"] == "manual" and r.json()["reason"] == "disabled"

    ids = setup_requests(api)
    coord = ids["coord"]
    # Two gateway uploads → one incident; plus the hall web request.
    assert coord.get("/incidents").json()["total"] == 2

    # Compare plans for water kits: nearest-first 1 of 2, joint plan 2 of 2.
    plan = plan_preview(coord, "water_kit")
    assert plan["solution_status"] == "optimal"
    assert plan["baseline"]["needs_fully_planned"] == 1 and plan["baseline"]["needs_total"] == 2
    assert plan["proposed"]["needs_fully_planned"] == 2
    lines = {l["public_ref"]: l["warehouse"] for l in plan["proposed"]["lines"]}
    school_ref = incident(coord, ids["school"])["public_ref"]
    hall_ref = incident(coord, ids["hall"])["public_ref"]
    assert lines == {school_ref: "Amel depot", hall_ref: "Atlas depot"}
    assert any(u["reason"] for u in plan["baseline"]["uncovered"])

    r = coord.post(f"/plans/{plan['plan_id']}/approve", json={"expected_version": plan["version"]})
    assert r.status_code == 200, r.text
    assert len(r.json()["reservations"]) == 2
    stats = coord.get("/analytics").json()
    assert stats["confirmed_deliveries"] == 0  # approval is not delivery

    # Assign responders and deliver through their own accounts.
    assert assign(coord, ids["school"], "vol.amel").status_code == 200
    assert assign(coord, ids["hall"], "vol.atlas").status_code == 200
    amel, atlas = api("vol.amel"), api("vol.atlas")
    t_school = accept_task(amel, ids["school"])
    t_hall = accept_task(atlas, ids["hall"])
    res_school = next(r for r in t_school["reservations"] if r["remaining"] > 0)
    res_hall_kit = next(r for r in t_hall["reservations"] if r["need_id"] == ids["hall_kit"])
    assert deliver(amel, t_school, res_school["id"], 1).status_code == 201
    assert deliver(atlas, t_hall, res_hall_kit["id"], 1).status_code == 201

    # 10 blankets requested; reserve 6 → 10 still needed, 4 open to allocation.
    r = coord.post("/stock/movements", json={"kind": "reserve", "need_id": ids["hall_blankets"],
                                             "lot_id": str(did("lot.atlas.blanket")), "quantity": 6})
    assert r.status_code == 200, r.text
    need = next(n for n in incident(coord, ids["hall"])["needs"] if n["id"] == ids["hall_blankets"])
    assert (need["still_needed"], need["open_to_allocation"], need["reserved"]) == (10, 4, 6)

    t_hall = next(t for t in atlas.get("/tasks").json() if t["id"] == t_hall["id"])
    res_blankets = next(r for r in t_hall["reservations"] if r["need_id"] == ids["hall_blankets"])
    assert deliver(atlas, t_hall, res_blankets["id"], 6).status_code == 201
    need = next(n for n in incident(coord, ids["hall"])["needs"] if n["id"] == ids["hall_blankets"])
    assert (need["still_needed"], need["open_to_allocation"], need["delivered"]) == (4, 4, 6)

    stats = coord.get("/analytics").json()
    delivered = {d["item"]: d["quantity"] for d in stats["delivered_by_item"]}
    assert delivered == {"Water kit": 2, "Blanket": 6}
    outstanding = {(o["item"], o["area"]): o["still_needed"] for o in stats["outstanding"]}
    assert outstanding == {("Blanket", "Hall Quarter"): 4}
    assert stats["distinct_incidents"] == 2
    hall = incident(coord, ids["hall"])
    assert hall["state"] == "IN_PROGRESS"  # still open

    # Resolution is refused while lines are unfulfilled.
    r = coord.post(f"/incidents/{ids['hall']}/resolve", json={"expected_version": hall["version"], "outcome": "done"})
    assert r.status_code == 409 and r.json()["code"] == "unfulfilled_lines"

    # Everyone with access sees the same shortfall after a "restart" (new engine/pool).
    dbmod.reset_engine()
    again = coord.get("/analytics").json()
    assert {(o["item"], o["area"]): o["still_needed"] for o in again["outstanding"]} == outstanding
    # Lot balances reconcile: Atlas blanket lot 6 → 0, kits consumed.
    whs = {w["name"]: w for w in coord.get("/warehouses").json()}
    blank = next(s for s in whs["Atlas depot"]["stock"] if s["code"] == "blanket")
    assert (blank["on_hand"], blank["reserved"]) == (0, 0)


def test_raw_request_survives_restart_and_is_flagged_for_review(api):
    body = {"submission_id": "3f8a3a8e-7f0b-4a51-9d0a-1d2c3b4a5f60", "text": "نحتاجو الما", "needs": []}
    r = api().post("/intake/requests", json=body)
    assert r.status_code == 201
    receipt = r.json()
    assert set(receipt) == {"receipt_ref", "submission_id", "status"}  # no private details
    dbmod.reset_engine()
    coord = api("coord")
    items = coord.get("/incidents").json()["items"]
    assert len(items) == 1 and items[0]["needs_review"] is True and items[0]["state"] == "RECEIVED"
    # Same submission retried → same receipt, still one row.
    assert api().post("/intake/requests", json=body).json()["receipt_ref"] == receipt["receipt_ref"]
    assert coord.get("/incidents").json()["total"] == 1
    # Same ID with a changed payload → 409.
    r = api().post("/intake/requests", json={**body, "text": "autre chose"})
    assert r.status_code == 409 and r.json()["code"] == "submission_mismatch"
    assert set(r.json()) >= {"code", "message", "correlation_id"}


def test_text_limit_and_field_errors(api):
    r = api().post("/intake/requests", json={"submission_id": "3f8a3a8e-7f0b-4a51-9d0a-1d2c3b4a5f61",
                                              "text": "x" * 4001, "needs": []})
    assert r.status_code == 422 and "text" in r.json()["field_errors"]
    r = api().post("/intake/requests", json={"submission_id": "3f8a3a8e-7f0b-4a51-9d0a-1d2c3b4a5f62",
                                              "text": "y" * 4000, "needs": []})
    assert r.status_code == 201


def test_cancellation_releases_reservations_and_keeps_deliveries(api):
    ids = setup_requests(api)
    coord = ids["coord"]
    r = coord.post("/stock/movements", json={"kind": "reserve", "need_id": ids["hall_blankets"],
                                             "lot_id": str(did("lot.atlas.blanket")), "quantity": 3})
    assert r.status_code == 200
    hall = incident(coord, ids["hall"])
    r = coord.post(f"/incidents/{ids['hall']}/cancel-confirm",
                   json={"expected_version": hall["version"], "reason": "family relocated (field check)"})
    assert r.status_code == 200 and r.json()["state"] == "CANCELLED"
    whs = {w["name"]: w for w in coord.get("/warehouses").json()}
    blank = next(s for s in whs["Atlas depot"]["stock"] if s["code"] == "blanket")
    assert (blank["on_hand"], blank["reserved"], blank["available"]) == (6, 0, 6)


def test_version_conflict_on_stale_triage(api):
    ids = setup_requests(api)
    coord = ids["coord"]
    r = coord.post(f"/incidents/{ids['hall']}/triage",
                   json={"expected_version": 1, "reviewed_severity": "critical", "reason": "x"})
    assert r.status_code == 409 and r.json()["code"] == "version_conflict"


def test_inbox_pages_by_server_arrival_including_delayed_sos(api):
    coord = api("coord")
    now = utcnow()
    yesterday = now - timedelta(days=1)
    with dbmod.transaction() as db:
        for ref, severity, arrived, created in (
            ("older-critical", "critical", yesterday, yesterday),
            ("earlier-today", "high", now - timedelta(hours=1), now - timedelta(hours=1)),
            ("just-relayed", "high", now, yesterday - timedelta(hours=1)),
        ):
            db.add(Incident(public_ref=ref, source="MESH", type="SOS",
                            intake_org_id=did("org.intake"), reported_severity=severity,
                            arrived_at=arrived, source_created_at=created))

    def refs(**params):
        response = coord.get("/incidents", params=params)
        assert response.status_code == 200
        return [row["public_ref"] for row in response.json()["items"]]

    assert refs(limit=2) == ["just-relayed", "earlier-today"]
    assert refs(limit=2, offset=2) == ["older-critical"]
    assert refs(type="SOS", state="RECEIVED", limit=1) == ["just-relayed"]
    assert refs(view="unassigned_urgent") == ["older-critical", "earlier-today", "just-relayed"]


def test_field_assessment_and_inbox_filters(api):
    coord = api("coord")
    r = coord.post("/intake/field", json={"submission_id": "9a1b2c3d-0000-4000-8000-000000000001",
                                         "area_id": str(did("area.river")), "severity": "high",
                                         "households": 4, "text": "Visited: no water point",
                                         "needs": [{"kind": "goods", "category": "water", "label": "Water",
                                                    "quantity": None}]})
    assert r.status_code == 201, r.text
    items = coord.get("/incidents", params={"type": "ASSESSMENT"}).json()["items"]
    assert len(items) == 1 and items[0]["source"] == "FIELD"
    assert coord.get("/incidents", params={"view": "unassigned_urgent"}).json()["total"] == 1
    assert coord.get("/incidents", params={"view": "unknown_quantity"}).json()["total"] == 1
    stats = coord.get("/analytics").json()
    assert stats["unknown_quantity_lines"] == 1
    assert all(a["name"] != "Riverside" for a in stats["unassessed_areas"])
    assert coord.get("/incidents", params={"limit": 101}).status_code == 422
    assert coord.get("/incidents", params={"state": "BOGUS"}).status_code == 422
