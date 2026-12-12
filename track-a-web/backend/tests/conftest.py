"""Test harness: a disposable PostgreSQL database (relief_test), migrated with Alembic, reseeded
with the deterministic fixtures before every test. Routine tests never call a model."""
from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

TEST_URL = os.environ.get("TEST_DATABASE_URL") or os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://relief:relief@localhost:5432/relief"
).rsplit("/", 1)[0] + "/relief_test"

if not (make_url(TEST_URL).database or "").endswith("_test"):
    raise RuntimeError("Refusing to run tests against a database whose name does not end in _test")

os.environ.update({
    "DATABASE_URL": TEST_URL,
    "APP_MODE": "test",
    "LLM_MODE": "off",
    "OPENAI_API_KEY": "",
    "RATE_LIMIT_ENABLED": "false",
    "BROWSER_TEST_PASSWORD": "test-password-123",
    "SESSION_SECRET": "test-secret",
})

from app.config import reset_settings  # noqa: E402

reset_settings()

from app import db as dbmod  # noqa: E402
from app.models import Base  # noqa: E402
from .fixtures import did, seed_fixtures  # noqa: E402

PASSWORD = "test-password-123"


def _ensure_database() -> None:
    url = make_url(TEST_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(text("select 1 from pg_database where datname = :n"), {"n": url.database}).first()
        if exists:
            conn.execute(text(f'drop database "{url.database}" with (force)'))
        conn.execute(text(f'create database "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def database():
    _ensure_database()
    from app.bootstrap import migrate

    migrate(TEST_URL)  # exercises the real migration
    dbmod.reset_engine()
    yield
    dbmod.reset_engine()


@pytest.fixture(autouse=True)
def clean_db(database, request):
    from app.adapters.mesh_codec import set_codec
    from app.security import rate_limiter

    engine = dbmod.get_engine()
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"truncate {tables} restart identity cascade"))
    if "local_workspace" not in request.fixturenames:
        with dbmod.transaction() as s:
            seed_fixtures(s, PASSWORD)
    set_codec(None)
    rate_limiter.reset()
    yield


@pytest.fixture
def app():
    from app.main import create_app

    return create_app()


class Api:
    """A logged-in (or anonymous) browser-like client with CSRF handling."""

    def __init__(self, app, login: str | None = None):
        from fastapi.testclient import TestClient

        self.c = TestClient(app)
        self.csrf = ""
        if login:
            r = self.c.post("/api/v1/auth/login", json={"login": login, "password": PASSWORD})
            assert r.status_code == 200, r.text
            self.csrf = r.json()["csrf_token"]
            self.me = r.json()

    def _h(self, headers=None):
        h = {"X-CSRF-Token": self.csrf} if self.csrf else {}
        h.update(headers or {})
        return h

    def get(self, path, **kw):
        return self.c.get(f"/api/v1{path}", **kw)

    def post(self, path, json=None, headers=None, **kw):
        return self.c.post(f"/api/v1{path}", json=json, headers=self._h(headers), **kw)

    def patch(self, path, json=None, headers=None):
        return self.c.patch(f"/api/v1{path}", json=json, headers=self._h(headers))


@pytest.fixture
def api(app):
    def make(login: str | None = None) -> Api:
        return Api(app, login)

    return make


def new_submission(text_: str, area: str | None = None, needs=None) -> dict:
    body = {"submission_id": str(uuid.uuid4()), "text": text_, "needs": needs or []}
    if area:
        body["location"] = {"area_id": str(did(area))}
    return body


ITEM = {k: str(did(f"item.{k}")) for k in ("water_kit", "blanket", "infant_milk", "water_bottle", "tent")}

@pytest.fixture
def assistant_model(monkeypatch):
    import httpx
    from app.assistant import provider
    from .scripted_model import app as fixture_app

    monkeypatch.setenv("OPENAI_BASE_URL", "https://model.test/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    monkeypatch.setenv("OPENAI_MODEL", "fixture-model")
    original = provider.completion

    async def request(*args, **kwargs):
        if kwargs.get("transport") is None:
            kwargs["transport"] = httpx.ASGITransport(app=fixture_app)
        return await original(*args, **kwargs)

    monkeypatch.setattr(provider, "completion", request)
