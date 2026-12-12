from __future__ import annotations

import json
import os
import uuid
from datetime import timedelta

from app.adapters.mesh_codec import event_from_fixture
from app.db import transaction
from app.models import utcnow
from .fixtures import did
from app.services.mesh import ingest_verified_event

FIXTURES = os.environ.get("PROTOCOL_DIR") or next(
    p for p in ("/app/protocol/fixtures",
                os.path.join(os.path.dirname(__file__), "..", "..", "protocol", "fixtures"))
    if os.path.isdir(p)
)


def fixture(name: str, **override) -> dict:
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        data = json.load(f)
    data.update(override)
    return data


def ingest(name: str, gateway: str = "gw-A", age_minutes: int = 20, codec=None, **override) -> dict:
    data = fixture(name, **override)
    data["created_at"] = (utcnow() - timedelta(minutes=age_minutes)).isoformat()
    with transaction() as db:
        return ingest_verified_event(db, event_from_fixture(data, gateway_id=gateway), codec)


def incident(api, incident_id: str) -> dict:
    r = api.get(f"/incidents/{incident_id}")
    assert r.status_code == 200, r.text
    return r.json()


def triage(api, incident_id: str, severity: str = "high", **extra) -> dict:
    inc = incident(api, incident_id)
    r = api.post(f"/incidents/{incident_id}/triage",
                 json={"expected_version": inc["version"], "reviewed_severity": severity,
                       "reason": "reviewed by coordinator", **extra})
    assert r.status_code == 200, r.text
    return r.json()


def confirm_need(api, need: dict, item_code: str, quantity: int | None = None) -> dict:
    body = {"expected_version": need["version"], "item_id": str(did(f"item.{item_code}")),
            "review_status": "confirmed"}
    if quantity is not None:
        body["quantity"] = quantity
    r = api.patch(f"/needs/{need['id']}", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def add_need(api, incident_id: str, item_code: str, quantity: int | None, label: str, category: str) -> dict:
    r = api.post("/needs", json={"incident_id": incident_id, "kind": "goods", "category": category,
                                 "label": label, "quantity": quantity, "item_id": str(did(f"item.{item_code}"))})
    assert r.status_code == 201, r.text
    return r.json()


def assign(api, incident_id: str, volunteer_login: str, **extra):
    inc = incident(api, incident_id)
    return api.post(f"/incidents/{incident_id}/assign",
                    json={"expected_version": inc["version"], "volunteer_id": str(did(f"volunteer.{volunteer_login}")),
                          "skill": "delivery", **extra})


def accept_task(vol_api, incident_id: str) -> dict:
    task = next(t for t in vol_api.get("/tasks").json() if t["incident"]["id"] == incident_id
                and t["state"] == "assigned")
    r = vol_api.post(f"/tasks/{task['id']}/transition", json={"expected_version": task["version"], "action": "accept"})
    assert r.status_code == 200, r.text
    return next(t for t in vol_api.get("/tasks").json() if t["id"] == task["id"])


def deliver(vol_api, task: dict, reservation_id: str, quantity: int, key: str | None = None):
    return vol_api.post("/deliveries", json={"task_id": task["id"], "reservation_id": reservation_id,
                                             "quantity": quantity},
                        headers={"Idempotency-Key": key or str(uuid.uuid4())})


def plan_preview(api, item_code: str, **extra) -> dict:
    from .fixtures import ITEMS

    unit = next(i[4] for i in ITEMS if i[0] == item_code)
    r = api.post("/plans/preview", json={"item_id": str(did(f"item.{item_code}")), "unit": unit, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def setup_requests(api_factory) -> dict:
    """Prepare the requests for the planning workflow and return their IDs."""
    first = ingest("mesh_school_water.json", gateway="gw-A", age_minutes=20)
    second = ingest("mesh_school_water.json", gateway="gw-B", age_minutes=20)
    assert first["incident_id"] == second["incident_id"]
    public = api_factory()
    r = public.post("/intake/requests", json={
        "submission_id": str(uuid.uuid4()),
        "text": "في القاعة نحتاجو un kit d'eau و10 بطانيات",
        "location": {"area_id": str(did("area.hall"))},
        "needs": [],
    })
    assert r.status_code == 201, r.text
    coord = api_factory("coord")
    items = coord.get("/incidents").json()["items"]
    hall_id = next(i["id"] for i in items if i["source"] == "WEB")
    school_id = first["incident_id"]
    school = incident(coord, school_id)
    confirm_need(coord, school["needs"][0], "water_kit")
    triage(coord, school_id, "high")
    kit = add_need(coord, hall_id, "water_kit", 1, "Water kit", "water")
    blankets = add_need(coord, hall_id, "blanket", 10, "Blankets", "shelter")
    triage(coord, hall_id, "high")
    return {"school": school_id, "hall": hall_id, "hall_kit": kit["id"], "hall_blankets": blankets["id"],
            "school_kit": school["needs"][0]["id"], "coord": coord, "receipt": r.json()}
