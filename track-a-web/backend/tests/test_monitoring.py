"""The public site has aggregates only. Map records must follow coordinator grants."""
from uuid import uuid4

from app.seed import did


def test_sos_location_priority_and_map_scope(api):
    public = api()
    before = public.get("/impact").json()
    assert set(before) == {"associations", "missions", "donations", "demo"}
    report = {
        "submission_id": str(uuid4()), "type": "SOS", "severity": "critical",
        "text": "Training request", "location": {"lat": 36.75, "lon": 3.1, "accuracy_m": 125},
    }
    response = public.post("/intake/requests", json=report)
    assert response.status_code == 201
    assert set(response.json()) == {"receipt_ref", "submission_id", "status"}
    assert public.post("/intake/requests", json=report).json() == response.json()
    assert public.post("/intake/requests", json={**report, "severity": "high"}).status_code == 409
    assert public.get("/impact").json() == before
    assert public.get("/geography").status_code == 401

    coord = api("coord")
    case, = coord.get("/geography").json()["items"]
    assert case["label"] == response.json()["receipt_ref"]
    assert case["type"] == "SOS" and case["severity"] == "critical" and not case["reviewed"]
    assert (case["latitude"], case["longitude"], case["accuracy"]) == (36.75, 3.1, 125)
    assert "original_text" not in case
    atlas = api("coord.atlas")
    assert atlas.get("/geography").json()["items"] == []
    assert atlas.get(f"/geography?org_id={did('org.amel')}").status_code == 403
    assert coord.get(f"/geography?org_id={did('org.atlas')}").json()["items"] == []


def test_landmark_only_is_not_a_coordinate(api):
    response = api().post("/intake/requests", json={
        "submission_id": str(uuid4()), "text": "Water", "location": {"landmark": "Training hall"},
    })
    assert response.status_code == 201
    case, = api("coord").get("/geography").json()["items"]
    assert case["type"] == "AID" and case["landmark"] == "Training hall"
    assert case["latitude"] is case["longitude"] is case["at"] is None
