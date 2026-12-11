"""Permissions and availability: object scope, verified skills, unavailable responders,
unauthorized inventory, expired lots, CSRF and signup limits."""
from __future__ import annotations

import uuid
from datetime import timedelta

from app.db import transaction
from app.models import Lot, Volunteer, utcnow
from app.seed import did

from .helpers import accept_task, assign, deliver, incident, plan_preview, setup_demo_requests


def test_volunteer_sees_only_assigned_cases(api):
    ids = setup_demo_requests(api)
    coord = ids["coord"]
    assert assign(coord, ids["hall"], "vol.atlas").status_code == 200
    atlas, amel = api("vol.atlas"), api("vol.amel")
    view = atlas.get(f"/incidents/{ids['hall']}").json()
    assert view["view"] == "volunteer" and "original_text" not in view and "family" not in view
    assert amel.get(f"/incidents/{ids['hall']}").status_code == 404
    assert atlas.get(f"/incidents/{ids['school']}").status_code == 404
    assert amel.get("/tasks").json() == []
    assert atlas.get("/incidents").status_code == 403  # no inbox for volunteers
    assert atlas.get("/warehouses").status_code == 403
    # Volunteers cannot transition someone else's task.
    task = atlas.get("/tasks").json()[0]
    r = amel.post(f"/tasks/{task['id']}/transition", json={"expected_version": task["version"], "action": "accept"})
    assert r.status_code == 404


def test_unverified_unavailable_and_out_of_area_responders_are_excluded(api):
    ids = setup_demo_requests(api)
    coord = ids["coord"]
    vols = {v["name"]: v for v in coord.get("/volunteers", params={"incident_id": ids["hall"]}).json()}
    assert vols["Yacine (Atlas volunteer)"]["eligible"] is True
    assert "skill_not_verified" in vols["Omar (unverified volunteer)"]["ineligible_reasons"]
    assert "outside_service_area" in vols["Nadia (Amel volunteer)"]["ineligible_reasons"]
    r = assign(coord, ids["hall"], "vol.new")
    assert r.status_code == 409 and r.json()["code"] == "skill_not_verified"
    with transaction() as db:
        db.get(Volunteer, did("volunteer.vol.atlas")).available = False
    r = assign(coord, ids["hall"], "vol.atlas")
    assert r.status_code == 409 and r.json()["code"] == "volunteer_unavailable"
    # After a coordinator verifies Omar's skill he becomes eligible.
    r = coord.post(f"/volunteers/{did('volunteer.vol.new')}/skills/delivery/verify")
    assert r.status_code == 200
    assert assign(coord, ids["hall"], "vol.new").status_code == 200


def test_coordinator_without_grant_cannot_see_inventory_or_cases(api):
    ids = setup_demo_requests(api)
    atlas_coord = api("coord.atlas")
    whs = [w["name"] for w in atlas_coord.get("/warehouses").json()]
    assert whs == ["Atlas depot"]  # Amel stock is not visible
    assert atlas_coord.get(f"/incidents/{ids['hall']}").status_code == 404
    assert atlas_coord.get("/incidents").json()["total"] == 0
    r = atlas_coord.post("/stock/movements", json={"kind": "receipt", "lot_id": str(did("lot.amel.kit")), "quantity": 5})
    assert r.status_code == 403
    # An explicit grant during triage opens the case to Atlas.
    coord = ids["coord"]
    inc = incident(coord, ids["hall"])
    r = coord.post(f"/incidents/{ids['hall']}/triage", json={
        "expected_version": inc["version"], "reviewed_severity": "high", "reason": "share with Atlas",
        "grant_org_ids": [str(did("org.atlas"))]})
    assert r.status_code == 200
    assert atlas_coord.get(f"/incidents/{ids['hall']}").status_code == 200
    # Atlas-only planning only sees Atlas stock.
    plan = plan_preview(atlas_coord, "water_kit")
    assert [w["name"] for w in plan["warehouses"]] == ["Atlas depot"]


def test_expired_lots_are_excluded_from_planning_and_delivery(api):
    ids = setup_demo_requests(api)
    coord = ids["coord"]
    with transaction() as db:
        db.get(Lot, did("lot.amel.kit")).expires_at = utcnow() - timedelta(days=1)
    plan = plan_preview(coord, "water_kit")
    supply = {w["name"]: w["supply"] for w in plan["warehouses"]}
    assert supply["Amel depot"] == 0 and plan["proposed"]["needs_fully_planned"] == 1
    r = coord.post("/stock/movements", json={"kind": "reserve", "need_id": ids["school_kit"],
                                             "lot_id": str(did("lot.amel.kit")), "quantity": 1})
    assert r.status_code == 409 and r.json()["code"] == "insufficient_stock"

    # A reservation whose lot expires before delivery is flagged, not delivered.
    with transaction() as db:
        db.get(Lot, did("lot.amel.kit")).expires_at = utcnow() + timedelta(days=1)
    r = coord.post("/stock/movements", json={"kind": "reserve", "need_id": ids["school_kit"],
                                             "lot_id": str(did("lot.amel.kit")), "quantity": 1})
    res_id = r.json()["reservation_id"]
    assert assign(coord, ids["school"], "vol.amel").status_code == 200
    vol = api("vol.amel")
    task = accept_task(vol, ids["school"])
    with transaction() as db:
        db.get(Lot, did("lot.amel.kit")).expires_at = utcnow() - timedelta(minutes=1)
    r = deliver(vol, task, res_id, 1)
    assert r.status_code == 409 and r.json()["code"] == "lot_expired"
    res = next(x for x in incident(coord, ids["school"])["reservations"] if x["id"] == res_id)
    assert res["needs_release"] is True and res["consumed"] == 0


def test_admin_has_no_narrative_access_and_audit_is_sanitized(api):
    ids = setup_demo_requests(api)
    admin = api("admin")
    assert admin.get(f"/incidents/{ids['hall']}").status_code == 404
    assert admin.get("/incidents").status_code == 403
    audit = admin.get("/admin/audit").json()
    assert audit["total"] > 0
    blob = str(audit)
    assert "بطانيات" not in blob and "kit d'eau" not in blob
    assert api("coord").get("/admin/audit").status_code == 403
    # Organization approval
    pending = did("org.pending")
    assert admin.post(f"/admin/organizations/{pending}/approve").json()["approved"] is True


def test_csrf_is_required_for_authenticated_changes(api):
    ids = setup_demo_requests(api)
    coord = api("coord")
    inc = incident(coord, ids["hall"])
    r = coord.c.post(f"/api/v1/incidents/{ids['hall']}/triage",
                     json={"expected_version": inc["version"], "reviewed_severity": "high", "reason": "x"})
    assert r.status_code == 403 and r.json()["code"] == "csrf_failed"


def test_signup_never_grants_privileged_role(api):
    anon = api()
    r = anon.post("/auth/signup", json={"login": "newbie", "display_name": "New", "password": "long-enough-pw",
                                        "org_id": str(did("org.atlas"))})
    assert r.status_code == 201 and r.json()["status"] == "pending_approval"
    r = anon.post("/auth/signup", json={"login": "evil", "display_name": "E", "password": "long-enough-pw",
                                        "org_id": str(did("org.atlas")), "role": "coordinator"})
    assert r.status_code == 422  # extra fields forbidden
    me = anon.c.post("/api/v1/auth/login", json={"login": "newbie", "password": "long-enough-pw"}).json()
    assert me["roles"] == []  # pending membership grants nothing


def test_login_failures_and_session_logout(api):
    anon = api()
    r = anon.post("/auth/login", json={"login": "coord", "password": "wrong"})
    assert r.status_code == 401 and r.json()["code"] == "invalid_credentials"
    coord = api("coord")
    assert coord.get("/auth/me").status_code == 200
    assert coord.post("/auth/logout").status_code == 200
    assert coord.get("/auth/me").status_code == 401


def test_unknown_routes_and_bad_ids_use_error_envelope(api):
    coord = api("coord")
    r = coord.get(f"/incidents/{uuid.uuid4()}")
    assert r.status_code == 404 and set(r.json()) >= {"code", "message", "correlation_id"}
    r = coord.get("/incidents/not-a-uuid")
    assert r.status_code == 422
