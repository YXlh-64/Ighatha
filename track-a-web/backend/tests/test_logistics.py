from uuid import uuid4
from sqlalchemy import select
from app.db import transaction
from app.models import Lot, FieldCustody, Delivery
from app.seed import did
from .helpers import accept_task, assign, setup_demo_requests


def post(client, path, data, key=None):
    return client.post(path, json=data, headers={"Idempotency-Key": key or str(uuid4())})


def test_two_party_transfer_and_duplicate_receipt(api):
    all_staff, store = api("coord"), api("store.atlas")
    assert store.get("/incidents").status_code == 403
    lot = str(did("lot.atlas.blanket"))
    assert (
        all_staff.post(
            "/stock/movements", json={"kind": "receipt", "lot_id": lot, "quantity": 4}
        ).status_code
        == 200
    )
    data = {
        "source_wh": str(did("wh.atlas")),
        "destination_wh": str(did("wh.amel")),
        "item_id": str(did("item.blanket")),
        "quantity": 10,
    }
    first = post(all_staff, "/transfers", data)
    assert first.status_code == 201, first.text
    path = "/transfers/" + first.json()["id"]
    assert (
        post(store, path + "/approve", {"lot_id": lot, "quantity": 10, "expected_version": 1}).status_code
        == 200
    )
    assert post(store, path + "/dispatch", {"expected_version": 2}).json()["in_transit"] == 10
    receipt = {"expected_version": 3, "quantity": 6}
    assert post(store, path + "/receive", receipt).status_code == 403
    assert post(all_staff, path + "/receive", receipt, "partial").json()["in_transit"] == 4
    assert post(all_staff, path + "/receive", receipt, "partial").json()["replayed"]
    assert post(all_staff, path + "/receive", {**receipt, "quantity": 7}, "partial").status_code == 409
    assert (
        post(all_staff, path + "/receive", {"quantity": 4, "expected_version": 4}).json()["state"]
        == "received"
    )
    with transaction() as db:
        lots = db.scalars(select(Lot).where(Lot.item_id == did("item.blanket"))).all()
        assert sum(l.on_hand for l in lots) == 10 and sum(l.reserved for l in lots) == 0
        assert db.scalars(select(Delivery)).first() is None


def test_custody_and_quarantine(api):
    ids = setup_demo_requests(api)
    c = ids["coord"]
    lot = str(did("lot.atlas.blanket"))
    c.post("/stock/movements", json={"kind": "receipt", "lot_id": lot, "quantity": 4})
    rid = c.post(
        "/stock/movements",
        json={"kind": "reserve", "lot_id": lot, "need_id": ids["hall_blankets"], "quantity": 10},
    ).json()["reservation_id"]
    assert assign(c, ids["hall"], "vol.atlas").status_code == 200
    v = api("vol.atlas")
    task = accept_task(v, ids["hall"])
    path = f"/tasks/{task['id']}/reservations/{rid}/issue"
    assert post(api("vol.amel"), path, {"expected_version": 1, "quantity": 8}).status_code in (403, 404)
    result = post(v, path, {"expected_version": 1, "quantity": 8})
    assert result.status_code == 200, result.text
    custody = "/custody/" + result.json()["id"]
    body = {"expected_version": 1, "quantity": 4}
    assert post(v, custody + "/deliver", body, "delivery").json()["remaining"] == 4
    assert post(v, custody + "/deliver", body, "delivery").json()["replayed"]
    assert (
        c.post(
            "/stock/movements",
            json={"kind": "release", "reservation_id": rid, "quantity": 2, "reason": "Release remainder"},
        ).status_code
        == 200
    )
    assert (
        post(
            v,
            custody + "/return",
            {"quantity": 4, "expected_version": 2, "reason": "Returned after exercise"},
        ).json()["remaining"]
        == 0
    )
    with transaction() as db:
        entry = db.scalars(select(FieldCustody)).one()
        assert (entry.issued, entry.delivered, entry.returned) == (8, 4, 4)
        assert db.get(Lot, did("lot.atlas.blanket")).on_hand == 2
        returned = db.scalars(select(Lot).where(Lot.quarantined.is_(True))).one()
        assert returned.on_hand == 4
        assert db.scalars(select(Delivery.quantity)).all() == [4]
        returned_id = str(returned.id)
    assert (
        c.post(
            "/stock/movements",
            json={"kind": "reserve", "lot_id": returned_id, "need_id": ids["hall_blankets"], "quantity": 1},
        ).status_code
        == 409
    )


def test_delivery_correction_returns_to_custody_exactly_once(api):
    from .helpers import incident, deliver

    values = setup_demo_requests(api)
    coord, iid, nid = values["coord"], values["hall"], values["hall_blankets"]
    result = coord.post(
        "/stock/movements",
        json={"kind": "reserve", "lot_id": str(did("lot.atlas.blanket")), "need_id": nid, "quantity": 4},
    ).json()
    assert assign(coord, iid, "vol.atlas").status_code == 200
    vol = api("vol.atlas")
    task = accept_task(vol, iid)
    assert deliver(vol, task, result["reservation_id"], 4).status_code == 201
    with transaction() as db:
        delivery = str(db.scalar(select(Delivery.id)))
    need = next(n for n in incident(coord, iid)["needs"] if n["id"] == nid)
    posted = coord.get(f"/incidents/{iid}/deliveries").json()["items"][0]
    assert posted["id"] == delivery and posted["correctable"] == 4
    assert api("coord.atlas").get(f"/incidents/{iid}/deliveries").status_code == 404
    path = f"/deliveries/{delivery}/correct"
    body = {"expected_version": need["version"], "quantity": 2, "reason": "Two remained with volunteer"}
    assert post(vol, path, body).status_code in (403, 404)
    assert post(coord, path, body, "reverse").status_code == 200
    assert post(coord, path, body, "reverse").json()["replayed"]
    need = next(n for n in incident(coord, iid)["needs"] if n["id"] == nid)
    assert need["still_needed"] == 8
    assert vol.get("/tasks").json()[0]["custody"][0]["remaining"] == 2
    assert (
        post(coord, path, {**body, "expected_version": need["version"], "quantity": 3}).status_code == 409
    )


def test_transfer_loss_or_cancel_releases_balance(api):
    coord = api("coord")
    lot = str(did("lot.atlas.blanket"))
    data = {
        "source_wh": str(did("wh.atlas")),
        "destination_wh": str(did("wh.amel")),
        "item_id": str(did("item.blanket")),
        "quantity": 4,
    }
    for cancel in (True, False):
        path = "/transfers/" + post(coord, "/transfers", data).json()["id"]
        assert (
            post(
                coord, path + "/approve", {"expected_version": 1, "lot_id": lot, "quantity": 4}
            ).status_code
            == 200
        )
        if cancel:
            assert (
                post(
                    coord, path + "/cancel", {"expected_version": 2, "reason": "Request withdrawn"}
                ).json()["state"]
                == "cancelled"
            )
        else:
            assert post(coord, path + "/dispatch", {"expected_version": 2}).status_code == 200
            assert (
                post(coord, path + "/receive", {"expected_version": 3, "quantity": 3}).json()["in_transit"]
                == 1
            )
            status = post(
                coord, path + "/loss", {"expected_version": 4, "quantity": 1, "reason": "Damage recorded"}
            ).json()
            assert (status["lost"], status["received"], status["in_transit"]) == (1, 3, 0)
    assert coord.get(f"/warehouses/{did('wh.atlas')}/movements").json()["total"] >= 4


def test_ten_litres_and_competing_reservations(api):
    from .helpers import deliver, incident
    from .test_concurrency import run_parallel

    data = setup_demo_requests(api)
    coord, iid = data["coord"], data["hall"]
    item = coord.post(
        "/items", json={"code": "water_litre", "name": "Water in litres", "category": "water", "unit": "L"}
    ).json()["id"]
    lot = coord.post(
        "/lots", json={"item_id": item, "warehouse_id": str(did("wh.atlas")), "quantity": 10}
    ).json()["id"]
    need = coord.post(
        "/needs",
        json={
            "incident_id": iid,
            "kind": "goods",
            "category": "water",
            "label": "Water",
            "item_id": item,
            "quantity": 10,
        },
    ).json()["id"]
    body = {"kind": "reserve", "need_id": need, "lot_id": lot, "quantity": 7}
    a, b = api("coord"), api("coord")
    one, two = run_parallel(
        lambda: a.post("/stock/movements", json=body), lambda: b.post("/stock/movements", json=body)
    )
    assert sorted([one.status_code, two.status_code]) == [200, 409]
    first = (one if one.is_success else two).json()["reservation_id"]
    second = coord.post("/stock/movements", json={**body, "quantity": 3}).json()["reservation_id"]
    assert assign(coord, iid, "vol.atlas").status_code == 200
    vol = api("vol.atlas")
    task = accept_task(vol, iid)

    def remaining():
        return next(n for n in incident(coord, iid)["needs"] if n["id"] == need)["still_needed"]

    assert deliver(vol, task, first, 4).status_code == 201 and remaining() == 6
    assert deliver(vol, task, first, 3).status_code == 201
    assert deliver(vol, task, second, 3).status_code == 201 and remaining() == 0
    totals = coord.get("/dashboard/summary").json()["delivered_by_item"]
    assert any(row["unit"] == "L" and row["quantity"] == 10 for row in totals)
