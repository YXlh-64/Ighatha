"""Local startup must be repeatable and keep existing installations isolated."""

from dataclasses import replace

import pytest
from sqlalchemy import func, select

from app import bootstrap, db, local_data, models
from app.config import get_settings, reset_settings
from .conftest import PASSWORD


@pytest.fixture
def local_workspace(monkeypatch, request):
    monkeypatch.setenv("APP_MODE", getattr(request, "param", "local"))
    monkeypatch.setenv("WABEL_PASSWORD", PASSWORD)
    reset_settings()
    yield
    reset_settings()


def test_local_roles_and_inventory(local_workspace, api):
    with db.transaction() as session:
        assert local_data.seed_local(session)
    with db.transaction() as session:
        assert not local_data.seed_local(session)
        assert set(session.scalars(select(models.User.login))) == set(local_data.ACCOUNTS)
        assert "جمعية البركة للتكافل" in session.scalars(select(models.Organization.name)).all()
        assert session.scalar(select(func.count()).select_from(models.Incident)) == 11
        assert session.scalar(select(func.count()).select_from(models.Donation)) == 5
        assert session.scalar(select(func.count()).select_from(models.Warehouse)) == 4
    admin = api("admin")
    assert "admin" in admin.me["roles"]
    assert admin.me["display_name"] == local_data.ACCOUNTS["admin"]
    # Check both the header identity and all records shown on the administration page.
    for route in ("/auth/me", "/admin/accounts", "/admin/organizations", "/impact", "/health"):
        response = admin.get(route)
        assert response.status_code == 200
        assert "demo" not in response.text.casefold(), route
    assert len(api("coord").me["coordinator_orgs"]) == 4
    assert len(api("baraka").me["coordinator_orgs"]) == 1
    assert api("warehouse").me["warehouse_ids"]
    assert api("responder").me["responder_skills"]
    assert api("field").me["field_orgs"]
    assert api("volunteer").me["volunteer_id"]
    assert not api("donor").me["volunteer_id"]
    assert api("donor").get("/geography").status_code == 403


def test_reject_other_modes_and_populated_databases(monkeypatch):
    with db.transaction() as session:
        with pytest.raises(RuntimeError, match="APP_MODE"):
            local_data.seed_local(session)
        settings = replace(get_settings(), app_mode="local", local_password=PASSWORD)
        monkeypatch.setattr(local_data, "get_settings", lambda: settings)
        with pytest.raises(RuntimeError, match="empty local database"):
            local_data.seed_local(session)


@pytest.mark.parametrize("local_workspace", ["demo"], indirect=True)
def test_assistant_demo_bootstrap_can_restart(local_workspace, monkeypatch, api):
    monkeypatch.setenv("ASSISTANT_ENABLED", "true")
    monkeypatch.setenv("LLM_MODE", "auto")
    reset_settings()
    bootstrap.main()
    donor_id = api("donor").me["user_id"]
    bootstrap.main()
    donor = api("donor")
    assert donor.me["user_id"] == donor_id
    assert donor.get("/assistant/capabilities?workspace=personal").json()["enabled"] is True
