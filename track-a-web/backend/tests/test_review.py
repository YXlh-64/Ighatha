from sqlalchemy import text
from app.db import transaction
from app.seed import did
from .helpers import incident, setup_demo_requests, triage


def test_target_accepts_before_case_access(api):
    data = setup_demo_requests(api)
    source, dest, iid = data["coord"], api("coord.atlas"), data["hall"]
    assert dest.get(f"/incidents/{iid}").status_code == 404
    offer = source.post(
        f"/incidents/{iid}/handoff",
        json={
            "expected_version": incident(source, iid)["version"],
            "reason": "Local team can respond",
            "target_org": str(did("org.atlas")),
        },
    )
    assert offer.status_code == 201, offer.text
    pending = dest.get("/handoffs").json()
    assert pending[0]["id"] == offer.json()["id"] and "incident_id" not in pending[0]
    assert dest.get(f"/incidents/{iid}").status_code == 404
    assert dest.post(f"/handoffs/{pending[0]['id']}/accept").status_code == 200
    assert incident(dest, iid)["id"] == iid
    assert dest.post(f"/handoffs/{pending[0]['id']}/accept").status_code == 409


def test_verified_household_dashboard_subject_and_permissions(api):
    data = setup_demo_requests(api)
    c, nid = data["coord"], data["hall_blankets"]
    fid = str(did("family.1"))
    current = c.get("/families/" + fid + "/aid-history").json()
    assert (
        c.post("/families/" + fid + "/verify", json={"expected_version": current["version"]}).status_code
        == 200
    )
    triage(c, data["hall"], family_id=fid)
    with transaction() as db:
        subject = db.execute(
            text("select household_id, area_id from assessed_need_subjects where need_id=:n"), {"n": nid}
        ).one()
        assert str(subject[0]) == fid and subject[1] is None
    need = next(n for n in incident(c, data["hall"])["needs"] if n["id"] == nid)
    assert (
        c.post(
            f"/needs/{nid}/link-source",
            json={
                "source_incident": data["school"],
                "reason": "Same assessed need",
                "expected_version": need["version"],
            },
        ).status_code
        == 200
    )
    r = c.get("/dashboard/summary?hours=24")
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["verified_households"] == s["unreached_households"] == 1
    assert s["distinct_incidents"] == 2 and s["available_volunteers"] > 0
    assert s["inventory"] and all(row["unit"] for row in s["inventory"])
    assert api("coord.atlas").get("/dashboard/summary").json()["distinct_incidents"] == 0
    assert api("vol.atlas").get("/dashboard/summary").status_code == 403


def test_qualification_consent_and_availability(api):
    from app.models import Membership, Volunteer, utcnow
    from datetime import timedelta

    vol, coord = api("vol.atlas"), api("coord")
    me = vol.get("/volunteers/me").json()
    assert vol.post("/volunteers/me/skills/medical").json()["verified"] is False
    with transaction() as db:
        from sqlalchemy import select

        membership = select(Membership).where(
            Membership.user_id == did("user.vol.atlas"), Membership.org_id == did("org.atlas")
        )
        db.scalar(membership).role = "coordinator"
    assert vol.post(f"/volunteers/{me['id']}/skills/medical/verify").status_code == 403
    with transaction() as db:
        db.scalar(membership).role = "volunteer"
    assert coord.post(f"/volunteers/{me['id']}/skills/medical/verify").status_code == 200
    me = vol.get("/volunteers/me").json()
    share = vol.post(
        "/volunteers/me/position",
        json={"consent": True, "latitude": 36.753, "longitude": 3.058, "expected_version": me["version"]},
    )
    assert share.status_code == 200, share.text
    assert share.json()["lat"] == 36.75 and share.json()["lon"] == 3.06
    with transaction() as db:
        from uuid import UUID

        db.get(Volunteer, UUID(me["id"])).position_at = utcnow() - timedelta(hours=5)
    details = next(v for v in coord.get("/volunteers").json() if v["id"] == me["id"])
    assert details["position"] == {"status": "stale"}
    removed = vol.post(
        "/volunteers/me/position", json={"expected_version": share.json()["version"], "consent": False}
    ).json()
    assert removed["status"] == "unknown"
    before = coord.get("/dashboard/summary").json()["available_volunteers"]
    assert (
        vol.patch(
            "/volunteers/me",
            json={
                "expected_version": removed["version"],
                "available_until": (utcnow() - timedelta(hours=1)).isoformat(),
            },
        ).status_code
        == 200
    )
    assert coord.get("/dashboard/summary").json()["available_volunteers"] == before - 1


def test_two_assignments_one_lead(api):
    from .test_concurrency import run_parallel

    ids = setup_demo_requests(api)
    iid = ids["hall"]
    a, b = api("coord"), api("coord")
    state = incident(a, iid)
    body = {
        "expected_version": state["version"],
        "volunteer_id": str(did("volunteer.vol.atlas")),
        "skill": "delivery",
    }
    path = f"/incidents/{iid}/assign"
    first, second = run_parallel(
        lambda: a.post(path, json=body, headers={"Idempotency-Key": "A"}),
        lambda: b.post(path, json=body, headers={"Idempotency-Key": "B"}),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    winner = "A" if first.is_success else "B"
    assert a.post(path, json=body, headers={"Idempotency-Key": winner}).json()["replayed"]


def test_quota_and_expired_session(api, monkeypatch):
    from datetime import timedelta
    from app.config import reset_settings
    from app.models import SessionRow, utcnow
    from sqlalchemy import update
    from app.security import rate_limiter

    coord = api("coord")
    with transaction() as db:
        db.execute(update(SessionRow).values(expires_at=utcnow() - timedelta(seconds=1)))
    assert coord.get("/incidents").status_code == 401
    with monkeypatch.context() as m:
        m.setenv("RATE_LIMIT_ENABLED", "true")
        reset_settings()
        try:
            for _ in range(10):
                rate_limiter.check("login", "testclient:unused", 10, 60)
            result = api().post("/auth/login", json={"login": "unused", "password": "synthetic-test-only"})
            assert result.status_code == 429 and int(result.headers["Retry-After"]) > 0
        finally:
            rate_limiter.reset()
    reset_settings()
