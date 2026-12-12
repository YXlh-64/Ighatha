from sqlalchemy import select
from app.db import transaction
from app.models import Membership
from .fixtures import did


def test_scoped_roster_and_suspension(api):
    own, foreign = str(did("org.atlas")), str(did("org.amel"))
    coord = api("coord.atlas")
    assert coord.get(f"/organizations/{foreign}/roster").status_code == 403
    roster = coord.get(f"/organizations/{own}/roster").json()["members"]
    team = coord.post(f"/organizations/{own}/teams", json={"name": "Training responders"}).json()["id"]
    headers = coord._h()
    add = lambda mid: coord.c.put(f"/api/v1/teams/{team}/members/{mid}", headers=headers)
    assert add(roster[0]["id"]).status_code == 200
    assert add(roster[0]["id"]).status_code == 200
    with transaction() as db:
        other = db.scalar(select(Membership.id).where(Membership.org_id == did("org.amel")))
    assert add(other).status_code == 404
    assert (
        api("admin")
        .post(f"/admin/organizations/{own}/suspend", json={"reason": "Training review"})
        .status_code
        == 200
    )
    assert coord.get(f"/organizations/{own}/roster").status_code == 403


def test_invitation_bound_to_member_and_profile_scope(api):
    oid = str(did("org.atlas"))
    manager = api("coord.atlas")
    profile = manager.get(f"/organizations/{oid}/profile").json()
    assert (
        manager.patch(
            f"/organizations/{oid}/profile",
            json={
                "expected_version": profile["version"],
                "name": profile["name"],
                "contact": "Training desk",
                "area_ids": [str(did("area.hall"))],
            },
        ).status_code
        == 200
    )
    assert "contact" not in api("vol.amel").get(f"/organizations/{oid}/profile").json()
    assert (
        api()
        .post(
            "/auth/signup",
            json={
                "login": "trainee",
                "display_name": "Training volunteer",
                "password": "test-password-123",
                "org_id": oid,
            },
        )
        .status_code
        == 201
    )
    member = next(
        m for m in manager.get(f"/organizations/{oid}/roster").json()["members"] if m["status"] == "pending"
    )
    path = f"/organizations/{oid}/members/{member['id']}/invite"
    old = manager.post(path).json()["token"]
    fresh = manager.post(path).json()["token"]
    pending = api("trainee")
    assert pending.post("/invitations/accept", json={"token": old}).status_code == 404
    assert api("vol.amel").post("/invitations/accept", json={"token": fresh}).status_code == 404
    assert pending.post("/invitations/accept", json={"token": fresh}).status_code == 200
    assert pending.post("/invitations/accept", json={"token": fresh}).status_code == 404
    assert pending.get("/tasks").status_code == 200
