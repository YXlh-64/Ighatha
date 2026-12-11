"""Paths that can lose or duplicate aid under concurrency. Each client runs in its own thread and
its own database transaction."""
from __future__ import annotations

import threading
import uuid

from app.db import transaction
from app.models import Lot, Reservation, StockMovement, Volunteer
from app.seed import did
from sqlalchemy import func, select

from .helpers import accept_task, add_need, assign, deliver, incident, plan_preview, setup_demo_requests, triage


def run_parallel(*fns):
    barrier = threading.Barrier(len(fns))
    results = [None] * len(fns)

    def wrap(i, fn):
        barrier.wait()
        results[i] = fn()

    threads = [threading.Thread(target=wrap, args=(i, f)) for i, f in enumerate(fns)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def lot(name: str) -> Lot:
    with transaction() as db:
        return db.get(Lot, did(name))


def test_two_coordinators_cannot_reserve_the_last_kit_twice(api):
    ids = setup_demo_requests(api)
    a, b = api("coord"), api("coord")
    body = lambda need: {"kind": "reserve", "need_id": need, "lot_id": str(did("lot.atlas.kit")), "quantity": 1}
    r1, r2 = run_parallel(lambda: a.post("/stock/movements", json=body(ids["school_kit"])),
                          lambda: b.post("/stock/movements", json=body(ids["hall_kit"])))
    codes = sorted([r1.status_code, r2.status_code])
    assert codes == [200, 409], (r1.text, r2.text)
    l = lot("lot.atlas.kit")
    assert (l.on_hand, l.reserved) == (1, 1)


def test_concurrent_plan_approvals_only_one_commits(api):
    setup_demo_requests(api)
    a, b = api("coord"), api("coord")
    p1, p2 = plan_preview(a, "water_kit"), plan_preview(b, "water_kit")
    r1, r2 = run_parallel(
        lambda: a.post(f"/plans/{p1['plan_id']}/approve", json={"expected_version": p1["version"]}),
        lambda: b.post(f"/plans/{p2['plan_id']}/approve", json={"expected_version": p2["version"]}),
    )
    assert sorted([r1.status_code, r2.status_code]) == [200, 409]
    loser = r1 if r1.status_code == 409 else r2
    assert loser.json()["code"] == "plan_outdated"
    with transaction() as db:
        assert db.execute(select(func.count(Reservation.id))).scalar_one() == 2


def test_stale_multi_line_plan_commits_nothing(api):
    ids = setup_demo_requests(api)
    coord = ids["coord"]
    plan = plan_preview(coord, "water_kit")
    assert len(plan["proposed"]["lines"]) == 2
    # Someone corrects the Amel stock after the preview (one line's supply changes).
    r = coord.post("/stock/movements", json={"kind": "correction", "lot_id": str(did("lot.amel.kit")),
                                             "quantity": 2, "reason": "recount"})
    assert r.status_code == 200
    r = coord.post(f"/plans/{plan['plan_id']}/approve", json={"expected_version": plan["version"]})
    assert r.status_code == 409 and r.json()["code"] == "plan_outdated"
    with transaction() as db:
        assert db.execute(select(func.count(Reservation.id))).scalar_one() == 0
    assert lot("lot.atlas.kit").reserved == 0 and lot("lot.amel.kit").reserved == 0
    # Recalculate and approve works.
    plan = plan_preview(coord, "water_kit")
    assert coord.post(f"/plans/{plan['plan_id']}/approve", json={"expected_version": plan["version"]}).status_code == 200


def _ready_hall_delivery(api):
    ids = setup_demo_requests(api)
    coord = ids["coord"]
    r = coord.post("/stock/movements", json={"kind": "reserve", "need_id": ids["hall_blankets"],
                                             "lot_id": str(did("lot.atlas.blanket")), "quantity": 6})
    res_id = r.json()["reservation_id"]
    assert assign(coord, ids["hall"], "vol.atlas").status_code == 200
    vol = api("vol.atlas")
    task = accept_task(vol, ids["hall"])
    return ids, vol, task, res_id


def test_repeated_delivery_with_same_key_changes_stock_once(api):
    ids, vol, task, res_id = _ready_hall_delivery(api)
    key = str(uuid.uuid4())
    r1 = deliver(vol, task, res_id, 4, key)
    r2 = deliver(vol, task, res_id, 4, key)
    assert r1.status_code == r2.status_code == 201
    assert r1.json()["delivery_id"] == r2.json()["delivery_id"] and r2.json()["replayed"] is True
    l = lot("lot.atlas.blanket")
    assert (l.on_hand, l.reserved) == (2, 2)
    # Same key, different payload → 409.
    r3 = deliver(vol, task, res_id, 1, key)
    assert r3.status_code == 409 and r3.json()["code"] == "idempotency_mismatch"
    # Over-delivery beyond the remaining reservation is refused.
    r4 = deliver(vol, task, res_id, 3)
    assert r4.status_code == 409 and r4.json()["code"] == "over_delivery"


def test_concurrent_duplicate_delivery_requests_apply_once(api):
    ids, vol, task, res_id = _ready_hall_delivery(api)
    vol2 = api("vol.atlas")
    key = str(uuid.uuid4())
    r1, r2 = run_parallel(lambda: deliver(vol, task, res_id, 5, key), lambda: deliver(vol2, task, res_id, 5, key))
    assert r1.status_code == 201 and r2.status_code == 201, (r1.text, r2.text)
    assert r1.json()["delivery_id"] == r2.json()["delivery_id"]
    l = lot("lot.atlas.blanket")
    assert (l.on_hand, l.reserved) == (1, 1)
    with transaction() as db:
        assert db.execute(select(func.count(StockMovement.id)).where(StockMovement.kind == "distribution")).scalar_one() == 1


def test_volunteer_capacity_is_checked_under_lock(api):
    ids = setup_demo_requests(api)
    coord = ids["coord"]
    with transaction() as db:
        db.get(Volunteer, did("volunteer.vol.atlas")).capacity = 1
    # A second hall incident.
    r = api().post("/intake/requests", json={"submission_id": str(uuid.uuid4()), "text": "second hall request",
                                             "location": {"area_id": str(did("area.hall"))}, "needs": []})
    assert r.status_code == 201
    other = next(i["id"] for i in coord.get("/incidents").json()["items"]
                 if i["id"] not in (ids["hall"], ids["school"]))
    add_need(coord, other, "blanket", 1, "Blanket", "shelter")
    triage(coord, other)
    c1, c2 = api("coord"), api("coord")
    r1, r2 = run_parallel(lambda: assign(c1, ids["hall"], "vol.atlas"), lambda: assign(c2, other, "vol.atlas"))
    assert sorted([r1.status_code, r2.status_code]) == [200, 409], (r1.text, r2.text)
