from uuid import uuid4
from sqlalchemy import func, select

from app.db import transaction
from app.models import DonationItem, Lot, StockMovement, Volunteer
from app.seed import did


def post(client, path, data, key=None):
    return client.post(
        path, json=data, headers={"Idempotency-Key": key or str(uuid4())}
    )


def test_physical_offer_partial_receipt_inspection_and_retry(api):
    org = str(did("org.atlas"))
    assert (
        api()
        .post(
            "/auth/signup",
            json={
                "login": "donor",
                "password": "test-password-123",
                "display_name": "Training donor",
            },
        )
        .status_code
        == 201
    )
    donor, coord, store = api("donor"), api("coord.atlas"), api("store.atlas")
    with transaction() as db:
        assert not db.scalar(
            select(Volunteer.id).where(Volunteer.user_id == donor.me["user_id"])
        )
    data = {
        "org_id": org,
        "method": "dropoff",
        "location": "Synthetic collection desk",
        "availability": "Morning",
        "items": [
            {
                "item_id": str(did("item.water_bottle")),
                "quantity": 10,
                "condition": "new",
            },
            {
                "item_id": str(did("item.blanket")),
                "quantity": 4,
                "condition": "damaged",
            },
        ],
    }
    offer = post(donor, "/donations", data).json()
    path = "/donations/" + offer["id"] + "/"

    def step(client, action, version, **fields):
        return post(client, path + action, {"expected_version": version, **fields})

    def detail():
        return donor.get("/donations").json()["items"][0]

    assert not api("vol.amel").get("/donations?view=incoming").json()["items"]
    assert step(donor, "review", 1).status_code == 404
    assert step(coord, "review", 1).json()["status"] == "UNDER_REVIEW"
    assert step(coord, "accept", 2, warehouse_id=str(did("wh.amel"))).status_code == 422
    assert (
        step(coord, "accept", 2, warehouse_id=str(did("wh.atlas"))).json()["status"]
        == "ACCEPTED"
    )
    assert step(coord, "arrange", 3, note="Morning at training desk").status_code == 200
    items = detail()["items"]
    good = next(x["id"] for x in items if x["condition"] == "new")
    damaged = next(x["id"] for x in items if x["condition"] == "damaged")
    assert (
        step(donor, "receive", 4, quantities={good: 8, damaged: 1}).status_code == 404
    )
    assert (
        step(store, "receive", 4, quantities={good: 8, damaged: 1}).json()["status"]
        == "PARTIALLY_RECEIVED"
    )
    assert (
        step(
            store, "inspect", 5, quantities={good: 6, damaged: 1}, note="inspection"
        ).status_code
        == 422
    )
    assert (
        step(
            store,
            "inspect",
            5,
            quantities={good: 6, damaged: 0},
            note="Two unsuitable bottles",
        ).json()["status"]
        == "PARTIALLY_ACCEPTED"
    )
    with transaction() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(DonationItem)
                .where(DonationItem.lot_id.is_not(None))
            )
            == 0
        )
    key = str(uuid4())
    for _ in range(2):
        assert (
            post(store, path + "stock", {"expected_version": 6}, key).json()["status"]
            == "STOCKED"
        )
    assert step(store, "stock", 7).status_code == 409
    with transaction() as db:
        lot = db.scalars(
            select(Lot).join(DonationItem, DonationItem.lot_id == Lot.id)
        ).one()
        assert lot.on_hand == 6
        assert (
            db.scalars(
                select(StockMovement.quantity).where(StockMovement.lot_id == lot.id)
            ).one()
            == 6
        )
    assert len(detail()["history"]) == 7
    assert (
        donor.post("/organizations/" + org + "/volunteer").json()["status"] == "pending"
    )
    assert detail()["status"] == "STOCKED"


def test_warehouse_delegation_is_per_site_and_revocable(api):
    coord, member = api("coord.atlas"), api("vol.atlas")
    oid = str(did("org.atlas"))
    site = coord.post(
        "/warehouses", json={"name": "Training store", "org_id": oid}
    ).json()["id"]
    roster = coord.get("/organizations/" + oid + "/roster").json()["members"]
    mid = next(m["id"] for m in roster if m["user_id"] == member.me["user_id"])
    path = "/api/v1/organizations/" + oid + "/members/" + mid + "/responsibilities"
    body = {
        "field_authorized": True,
        "responder_authorized": False,
        "warehouse_ids": [site],
    }
    assert member.c.put(path, json=body, headers=member._h()).status_code == 403
    assert coord.c.put(path, json=body, headers=coord._h()).status_code == 200
    assert [w["id"] for w in member.get("/warehouses").json()] == [site]
    assert (
        member.get("/warehouses/" + str(did("wh.atlas")) + "/movements").status_code
        == 403
    )
    body["warehouse_ids"] = [str(did("wh.amel"))]
    assert coord.c.put(path, json=body, headers=coord._h()).status_code == 404
    assert (
        coord.post("/organizations/" + oid + "/members/" + mid + "/revoke").status_code
        == 200
    )
    assert member.get("/warehouses").status_code == 403


def test_field_household_without_phone_partial_aid_and_shared_remaining(api):
    from .helpers import accept_task, assign, confirm_need, deliver, incident, triage
    from app.models import Membership

    coord, field = api("coord.atlas"), api("vol.atlas")
    oid = str(did("org.atlas"))
    body = {
        "org_id": oid,
        "household_size": 3,
        "contact": "Training desk",
        "support": "Training access note",
        "area_id": str(did("area.hall")),
    }
    assert field.post("/families", json=body).status_code == 403
    mid = next(
        m["id"]
        for m in coord.get(f"/organizations/{oid}/roster").json()["members"]
        if m["user_id"] == field.me["user_id"]
    )
    assert (
        coord.c.put(
            f"/api/v1/organizations/{oid}/members/{mid}/responsibilities",
            headers=coord._h(),
            json={
                "field_authorized": True,
                "responder_authorized": False,
                "warehouse_ids": [],
            },
        ).status_code
        == 200
    )
    fid = field.post("/families", json=body).json()["id"]
    assert (
        field.post(
            f"/families/{fid}/members", json={"label": "Training member"}
        ).status_code
        == 201
    )
    assessment = {
        "submission_id": str(uuid4()),
        "org_id": oid,
        "family_id": fid,
        "text": "Training assessment",
        "accessibility": "Training entrance closed",
        "fix": {
            "lat": 35.125,
            "lon": 2,
            "accuracy_m": 25,
            "observed_at": "2026-01-01T08:00:00Z",
        },
        "area_id": body["area_id"],
        "needs": [
            {
                "kind": "goods",
                "category": "shelter",
                "label": "Blankets",
                "quantity": 10,
                "unit": "piece",
            }
        ],
    }
    assert field.post("/intake/field", json=assessment).status_code == 201
    assert (
        field.post(
            "/intake/field", json={**assessment, "org_id": str(did("org.amel"))}
        ).status_code
        == 403
    )
    iid = coord.get("/incidents?source=FIELD").json()["items"][0]["id"]
    assert incident(coord, iid)["accessibility"] == assessment["accessibility"]
    household_fix = next(
        r
        for r in coord.get("/geography?kind=household").json()["items"]
        if r["id"] == fid
    )
    assert household_fix["latitude"] == 35.125 and household_fix["accuracy"] == 25
    area_fix = next(
        r
        for r in coord.get("/geography?kind=area").json()["items"]
        if r["id"] == body["area_id"]
    )
    assert area_fix["latitude"] is None
    triage(coord, iid)
    n = incident(coord, iid)["needs"][0]
    confirm_need(coord, n, "blanket")
    assert assign(coord, iid, "vol.atlas").status_code == 200
    t = accept_task(field, iid)
    rid = post(
        coord,
        "/stock/movements",
        {
            "kind": "reserve",
            "quantity": 6,
            "lot_id": str(did("lot.atlas.blanket")),
            "need_id": n["id"],
        },
    ).json()["reservation_id"]
    assert deliver(field, t, rid, 6).status_code == 201
    history = coord.get(f"/families/{fid}/aid-history").json()
    assert history["assessments"][0]["observation"] == "Training assessment"
    from app.models import AuditEvent

    assert coord.get(f"/families/{fid}/aid-history").is_success
    with transaction() as db:
        access = db.scalars(
            select(AuditEvent).where(
                AuditEvent.actor_id == coord.me["user_id"],
                AuditEvent.action == "access.sensitive",
                AuditEvent.object_id == fid,
            )
        ).one()
        assert access.details == {} and access.reason is None
    assert history["contact"] == "Training desk"
    coverage = coord.get("/dashboard/summary").json()
    assert coverage["registered_households"] >= coverage["reached_households"] == 1
    assert history["remaining"] == [{"item": "Blanket", "unit": "piece", "quantity": 4}]
    with transaction() as db:
        other = Membership(
            user_id=did("user.vol.amel"),
            org_id=did("org.intake"),
            role="coordinator",
            status="approved",
        )
        db.add(other)
    reader = api("vol.amel")
    assert reader.get(f"/families/{fid}/aid-history").status_code == 404
    assert (
        coord.post(
            f"/families/{fid}/share",
            json={
                "destination": str(did("org.intake")),
                "reason": "Shared response",
                "expected_version": history["version"],
            },
        ).status_code
        == 200
    )
    shared = reader.get(f"/families/{fid}/aid-history").json()
    assert (
        shared["delivered"][0]["quantity"] == 6
        and shared["remaining"] == history["remaining"]
        and shared["members"] == []
        and "assessments" not in shared
        and "contact" not in shared
        and "support" not in shared
    )


def test_verified_responder_can_also_donate_and_loses_mission_permission_on_revocation(
    api,
):
    from .helpers import accept_task, assign, setup_demo_requests

    ids = setup_demo_requests(api)
    coord, vol = ids["coord"], api("vol.atlas")
    oid = str(did("org.atlas"))
    vid = vol.me["volunteer_id"]
    assert (
        vol.post(
            "/volunteers/me/skills/medical",
            json={"qualification_ref": "TRAINING-CERT-1"},
        ).status_code
        == 200
    )
    assert (
        assign(coord, ids["hall"], "vol.atlas", skill="medical").json()["code"]
        == "skill_not_verified"
    )
    assert coord.post(f"/volunteers/{vid}/skills/medical/verify").status_code == 200
    assert (
        assign(coord, ids["hall"], "vol.atlas", skill="medical").json()["code"]
        == "responder_authorization_required"
    )
    mid = next(
        m["id"]
        for m in coord.get(f"/organizations/{oid}/roster").json()["members"]
        if m["user_id"] == vol.me["user_id"]
    )
    path = f"/api/v1/organizations/{oid}/members/{mid}/responsibilities"
    rights = {
        "field_authorized": False,
        "responder_authorized": True,
        "warehouse_ids": [],
    }
    assert coord.c.put(path, headers=coord._h(), json=rights).status_code == 200
    assert assign(coord, ids["hall"], "vol.atlas", skill="medical").status_code == 200
    task = accept_task(vol, ids["hall"])
    data = {
        "org_id": oid,
        "method": "dropoff",
        "location": "Training desk",
        "availability": "Afternoon",
        "items": [
            {
                "item_id": str(did("item.dressing")),
                "quantity": 4,
                "condition": "new",
                "batch": "Demo A",
                "expires_at": "2090-01-01T00:00:00Z",
            }
        ],
    }
    row = post(vol, "/donations", data).json()
    assert vol.get("/donations").json()["items"][0]["id"] == row["id"]
    store = api("store.atlas")
    line = vol.get("/donations").json()["items"][0]["items"][0]["id"]
    for client, action, fields in [
        (coord, "review", {}),
        (coord, "accept", {"warehouse_id": str(did("wh.atlas"))}),
        (coord, "arrange", {"note": "Synthetic handover"}),
        (store, "receive", {"quantities": {line: 4}}),
    ]:
        row = post(
            client,
            "/donations/" + row["id"] + "/" + action,
            {"expected_version": row["version"], **fields},
        ).json()
    assert (
        post(
            store,
            "/donations/" + row["id"] + "/inspect",
            {"expected_version": row["version"], "quantities": {line: 4}},
        ).status_code
        == 403
    )
    assert (
        coord.c.put(
            path, headers=coord._h(), json={**rights, "responder_authorized": False}
        ).status_code
        == 200
    )
    assert (
        vol.post(
            "/tasks/" + task["id"] + "/transition",
            json={"action": "start", "expected_version": task["version"]},
        ).status_code
        == 403
    )
    assert vol.get("/auth/me").json()["responder_skills"] == []
    assert not vol.get("/tasks").json()[0]["authorized_response"]
    assert vol.post(
        "/tasks/" + task["id"] + "/transition",
        json={"action": "arrive", "expected_version": task["version"]},
    ).status_code == 403
    # The independently verified site inspector can accept the medical batch.
    assert store.post(f"/organizations/{oid}/volunteer").json()["status"] == "approved"
    store = api("store.atlas")
    assert store.post(
        "/volunteers/me/skills/medical", json={"qualification_ref": "TRAINING-SITE-2"}
    ).is_success
    assert coord.post(
        f"/volunteers/{store.me['volunteer_id']}/skills/medical/verify"
    ).is_success
    decision = post(
        store,
        "/donations/" + row["id"] + "/inspect",
        {"expected_version": row["version"], "quantities": {line: 4}},
    )
    assert decision.json()["status"] == "INSPECTED"
    assert post(
        store,
        "/donations/" + row["id"] + "/stock",
        {"expected_version": decision.json()["version"]},
    ).is_success
    assert vol.get("/donations").json()["items"][0]["status"] == "STOCKED"


def test_scoped_notifications_thresholds_metrics_and_suspension(api):
    from .contributions_support import stock_water

    row = stock_water(api)
    coord, vol, admin = api("coord.atlas"), api("vol.atlas"), api("admin")
    notice = next(
        n
        for n in vol.get("/notifications").json()["items"]
        if n["action"] == "donation.stocked"
    )
    assert (
        api("vol.amel")
        .post("/notifications/" + notice["id"] + "/acknowledge")
        .status_code
        == 404
    )
    assert (
        vol.post("/notifications/" + notice["id"] + "/acknowledge").status_code == 200
    )
    assert any(n["read_at"] for n in vol.get("/notifications").json()["items"])
    path = "/warehouses/" + str(did("wh.atlas"))
    assert (
        coord.c.put(
            "/api/v1" + path + "/threshold",
            headers=coord._h(),
            json={
                "item_id": str(did("item.water_bottle")),
                "minimum": 8,
                "maximum": 10,
            },
        ).status_code
        == 200
    )
    assert coord.get(path + "/alerts").json()[0]["kind"] == "shortage"
    stats = coord.get("/dashboard/operations", params={"category": "water"}).json()
    assert stats["stocked_offers"] == 1 and stats["received"][0]["accepted"] == 5
    assert (
        coord.get("/geography", params={"kind": "warehouse"}).json()["items"][0][
            "latitude"
        ]
        is None
    )
    assert admin.get("/geography").status_code == 403
    assert (
        admin.post(
            "/admin/accounts/" + vol.me["user_id"] + "/access",
            json={"active": False, "administrator": False},
        ).status_code
        == 200
    )
    assert vol.get("/donations").status_code == 401
    assert (
        admin.post(
            "/admin/accounts/" + vol.me["user_id"] + "/access",
            json={"active": True, "administrator": False},
        ).status_code
        == 200
    )
    assert vol.get("/donations").status_code == 401


def test_reservation_request_requires_current_warehouse_delegation_and_leaves_no_duplicate_stock(
    api,
):
    from .helpers import setup_demo_requests

    ids = setup_demo_requests(api)
    coord, store = ids["coord"], api("store.atlas")
    nid, wid = ids["hall_blankets"], str(did("wh.atlas"))
    row = post(
        coord, "/needs/" + nid + "/stock-requests", {"warehouse_id": wid, "quantity": 4}
    ).json()
    path = "/stock-requests/" + row["id"] + "/approve"
    with transaction() as db:
        assert db.get(Lot, did("lot.atlas.blanket")).reserved == 0
    assert api("vol.atlas").get("/stock-requests").status_code == 403
    assert store.get("/stock-requests").json()[0]["status"] == "pending"
    assert store.get("/incidents/" + ids["hall"]).status_code == 404
    key = str(uuid4())
    for _ in range(2):
        assert (
            post(store, path, {"lot_id": str(did("lot.atlas.blanket"))}, key).json()[
                "status"
            ]
            == "approved"
        )
    with transaction() as db:
        assert db.get(Lot, did("lot.atlas.blanket")).reserved == 4
    assert (
        coord.get("/stock-requests", params={"need_id": nid}).json()[0]["status"]
        == "approved"
    )


def test_mission_proposal_progress_failure_and_source_initiated_transfer(api):
    from .helpers import incident, setup_demo_requests

    ids = setup_demo_requests(api)
    coord, vol = ids["coord"], api("vol.atlas")
    iid = ids["hall"]
    proposal = coord.post(
        f"/incidents/{iid}/mission-proposals",
        json={
            "expected_version": incident(coord, iid)["version"],
            "skill": "delivery",
            "role": "support",
            "reason": "Deliver training blankets",
        },
    )
    assert proposal.status_code == 201, proposal.text
    task = proposal.json()["id"]
    assert api("vol.amel").get("/notifications").json()["items"] == []
    response = coord.post(
        f"/incidents/{iid}/assign",
        json={
            "expected_version": incident(coord, iid)["version"],
            "proposal_id": task,
            "volunteer_id": vol.me["volunteer_id"],
            "role": "support",
            "skill": "delivery",
        },
    )
    assert response.status_code == 200, response.text
    for action, fields in [
        ("accept", {}),
        ("start", {}),
        ("progress", {"reason": "At training site"}),
        ("fail", {"reason": "Access closed"}),
    ]:
        t = next(x for x in vol.get("/tasks").json() if x["id"] == task)
        reply = vol.post(
            f"/tasks/{task}/transition",
            json={"action": action, "expected_version": t["version"], **fields},
        )
        assert reply.status_code == 200, reply.text
    another = coord.post(
        f"/incidents/{iid}/mission-proposals",
        json={
            "expected_version": incident(coord, iid)["version"],
            "role": "support",
            "skill": "assessment",
            "reason": "Optional follow-up",
        },
    ).json()
    cancel_path = f"/incidents/{iid}/missions/{another['id']}/cancel"
    cancel = {"expected_version": 1, "reason": "Visit was completed by another team"}
    assert vol.post(cancel_path, json=cancel).status_code == 404
    assert coord.post(cancel_path, json=cancel).json()["state"] == "cancelled"
    assert coord.post(cancel_path, json=cancel).status_code == 409
    store = api("store.atlas")
    transfer = post(
        store,
        "/transfers",
        {
            "item_id": str(did("item.blanket")),
            "source_wh": str(did("wh.atlas")),
            "destination_wh": str(did("wh.amel")),
            "quantity": 2,
        },
    ).json()
    path = "/transfers/" + transfer["id"]
    assert transfer["state"] == "awaiting_destination"
    assert post(store, path + "/endorse", {"expected_version": 1}).status_code == 403
    assert (
        post(
            store,
            path + "/approve",
            {
                "expected_version": 1,
                "quantity": 2,
                "lot_id": str(did("lot.atlas.blanket")),
            },
        ).status_code
        == 409
    )
    assert (
        post(coord, path + "/endorse", {"expected_version": 1}).json()["state"]
        == "requested"
    )
    assert (
        post(
            store,
            path + "/reject",
            {"expected_version": 2, "reason": "Training stock retained"},
        ).json()["state"]
        == "rejected"
    )


def test_applicant_profile_does_not_confer_field_or_mission_access(api):
    assert (
        api()
        .post(
            "/auth/signup",
            json={
                "login": "trainee.profile",
                "display_name": "Trainee",
                "password": "test-password-123",
                "org_id": str(did("org.atlas")),
            },
        )
        .status_code
        == 201
    )
    member = api("trainee.profile")
    profile = member.get("/volunteers/me").json()
    assert (
        member.patch(
            "/volunteers/me",
            json={
                "expected_version": profile["version"],
                "experience": "Training",
                "area_id": str(did("area.hall")),
            },
        ).status_code
        == 200
    )
    assert (
        member.post(
            "/volunteers/me/skills/rescue",
            json={"qualification_ref": "Training document"},
        ).json()["verified"]
        is False
    )
    assert member.get("/tasks").status_code == 403
    assert member.get("/families").status_code == 403


def test_warehouse_operating_details_and_cross_owner_household_merge(api):
    coordinator, warehouse = api("coord"), api("store.atlas")
    site = warehouse.get("/warehouses").json()[0]
    fields = {
        "expected_version": site["version"],
        "address": "Training depot",
        "longitude": 2.0,
        "latitude": 34.5,
        "operational_status": "limited",
        "capacity_note": "30 pallets",
    }
    assert (
        warehouse.c.patch(
            "/api/v1/warehouses/" + str(did("wh.amel")) + "/location",
            headers=warehouse._h(),
            json=fields,
        ).status_code
        == 403
    )
    assert warehouse.c.patch(
        "/api/v1/warehouses/" + site["id"] + "/location",
        headers=warehouse._h(),
        json=fields,
    ).is_success
    updated = warehouse.get("/warehouses").json()[0]
    assert (updated["capacity_note"], updated["operational_status"]) == (
        "30 pallets",
        "limited",
    )
    fids = [
        coordinator.post("/families", json={"org_id": str(did("org." + org))}).json()[
            "id"
        ]
        for org in ("atlas", "amel")
    ]
    merge = {
        "expected_version": 1,
        "destination": fids[1],
        "reason": "Synthetic team verified the duplicate",
    }
    assert (
        api("coord.atlas")
        .post("/families/" + fids[0] + "/merge", json=merge)
        .status_code
        == 404
    )
    assert coordinator.post("/families/" + fids[0] + "/merge", json=merge).is_success


def test_expiry_after_inspection_requires_reinspection_before_inventory(
    api, monkeypatch
):
    from datetime import datetime, timezone
    from app.api import donations
    from .contributions_support import stock_water

    row = stock_water(api, stop_after="inspect", expires_at="2090-01-01T00:00:00Z")
    manager = api("store.atlas")
    path = "/donations/" + row["id"]
    line = manager.get("/donations?view=incoming").json()["items"][0]["items"][0]["id"]
    monkeypatch.setattr(
        donations, "utcnow", lambda: datetime(2090, 1, 2, tzinfo=timezone.utc)
    )
    assert (
        post(manager, path + "/stock", {"expected_version": row["version"]}).status_code
        == 422
    )
    version = row["version"]
    rejected = post(
        manager,
        path + "/inspect",
        {
            "expected_version": version,
            "quantities": {line: 0},
            "note": "Expired before stock posting",
        },
    )
    assert rejected.json()["status"] == "REJECTED"
    with transaction() as db:
        assert db.get(DonationItem, line).lot_id is None
