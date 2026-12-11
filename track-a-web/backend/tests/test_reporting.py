"""Inventory and reporting reconcile: the 10/6/4 example, and repeated relays or multiple delivery
rows never inflate incident or household counts."""
from __future__ import annotations

from app.seed import did

from .helpers import accept_task, add_need, assign, deliver, incident, ingest, setup_demo_requests, triage


def test_10_6_4_example_reconciles(api):
    ids = setup_demo_requests(api)
    coord = ids["coord"]
    with_lot = str(did("lot.atlas.blanket"))
    r = coord.post("/stock/movements", json={"kind": "reserve", "need_id": ids["hall_blankets"], "lot_id": with_lot,
                                             "quantity": 6})
    assert r.status_code == 200
    need = next(n for n in incident(coord, ids["hall"])["needs"] if n["id"] == ids["hall_blankets"])
    assert (need["quantity"], need["reserved"], need["delivered"], need["still_needed"],
            need["open_to_allocation"]) == (10, 6, 0, 10, 4)
    # Reserving more than is open is refused.
    r = coord.post("/stock/movements", json={"kind": "reserve", "need_id": ids["hall_blankets"], "lot_id": with_lot,
                                             "quantity": 5})
    assert r.status_code == 409
    assign(coord, ids["hall"], "vol.atlas")
    vol = api("vol.atlas")
    task = accept_task(vol, ids["hall"])
    res = next(x for x in task["reservations"] if x["need_id"] == ids["hall_blankets"])
    # Two partial delivery rows (2 + 4).
    assert deliver(vol, task, res["id"], 2).status_code == 201
    assert deliver(vol, task, res["id"], 4).status_code == 201
    need = next(n for n in incident(coord, ids["hall"])["needs"] if n["id"] == ids["hall_blankets"])
    assert (need["reserved"], need["delivered"], need["still_needed"], need["open_to_allocation"]) == (0, 6, 4, 4)
    stats = coord.get("/analytics").json()
    assert stats["distinct_incidents"] == 2  # multiple delivery rows do not multiply incidents
    assert stats["confirmed_deliveries"] == 2 and stats["delivered_units"] == 6
    assert stats["partially_met_needs"] == 1
    out = {(o["item"], o["area"]): (o["still_needed"], o["open_to_allocation"]) for o in stats["outstanding"]}
    assert out[("Blanket", "Hall Quarter")] == (4, 4)
    # Clicking "partially met" opens the matching filtered list.
    lst = coord.get("/incidents", params={"view": "partially_met"}).json()
    assert [i["id"] for i in lst["items"]] == [ids["hall"]]


def test_repeated_relays_do_not_inflate_counts(api):
    for gw in ("gw-A", "gw-B", "gw-C", "gw-A"):
        ingest("mesh_school_water.json", gateway=gw)
    coord = api("coord")
    stats = coord.get("/analytics").json()
    assert stats["distinct_incidents"] == 1 and stats["open_incidents"] == 1


def test_households_counted_only_when_linked(api):
    ids = setup_demo_requests(api)
    coord = ids["coord"]
    assert coord.get("/analytics").json()["linked_households"] == 0
    triage(coord, ids["hall"], family_id=str(did("family.1")))
    triage(coord, ids["school"], family_id=str(did("family.1")))
    stats = coord.get("/analytics").json()
    assert stats["linked_households"] == 1  # same family linked twice counts once
    detail = incident(coord, ids["hall"])
    assert detail["family"]["opaque_ref"] == "FAM-0001" and len(detail["family_history"]) == 1


def test_unknown_quantities_and_services_are_counted_separately(api):
    ids = setup_demo_requests(api)
    coord = ids["coord"]
    r = coord.post("/needs", json={"incident_id": ids["hall"], "kind": "goods", "category": "food",
                                   "label": "Infant milk", "quantity": None})
    assert r.status_code == 201
    r = coord.post("/needs", json={"incident_id": ids["hall"], "kind": "service", "category": "transport",
                                   "label": "Transport to shelter"})
    assert r.status_code == 201
    add_need(coord, ids["hall"], "tent", 1, "Tent", "shelter")
    stats = coord.get("/analytics").json()
    assert stats["unknown_quantity_lines"] == 1 and stats["open_service_lines"] == 1
    items = {o["item"] for o in stats["outstanding"]}
    assert "Infant milk" not in items and "Tent" in items
