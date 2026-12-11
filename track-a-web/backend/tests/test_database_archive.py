"""Rehearse a populated, application-only cutover with real API records and a second database."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app import db as dbmod
from app.config import reset_settings
from app.database_archive import backup, restore
from .helpers import assign, ingest, triage
from .contributions_support import stock_water
from .test_mobile_wire import (
    CP,
    group,
    mobile,
    post,
)  # group is the shared Kotlin provisioning fixture
from app.adapters.wire import decode, digest, pack


@pytest.mark.usefixtures("database")
def test_populated_database_cutover(tmp_path, monkeypatch, api, app, request):
    from app.bootstrap import migrate
    from app.db import transaction

    url = make_url(os.environ["DATABASE_URL"])
    destination = "migration_" + uuid4().hex[:12] + "_test"
    source = url.database
    assert source.endswith("_test")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{destination}"')
    try:
        coord = api("coord")
        case_id = ingest("mesh_school_water.json")["incident_id"]
        triage(coord, case_id)
        assert assign(coord, case_id, "vol.amel").status_code == 200
        stock_water(api)
        if CP:
            directory = request.getfixturevalue("group")
            source_bytes = (directory / "source.cbor").read_bytes()
            header = decode(source_bytes, 2048)[0]
            receipt = decode(post(app, "events", source_bytes).content, 70000)[3]
            (directory / "receipt.cbor").write_bytes(receipt)
            mobile("verify", directory)
            with transaction() as db:
                wire_id = db.scalar(
                    text(
                        "SELECT incident_id FROM mesh_events WHERE wire_bytes=:packet"
                    ),
                    {"packet": source_bytes},
                )
            triage(coord, str(wire_id))
            query = pack({0: [{0: digest(header[5]), 1: header[2], 2: b""}]})
            signed_return = post(app, "updates", query).content
        with transaction() as db:
            db.execute(text("CREATE TABLE unrelated_fixture (id integer)"))
        services = tmp_path / "services.conf"
        services.write_text(
            "".join(
                f"[{key}]\nhost={url.query['host']}\nport=5432\ndbname={name}\n"
                for key, name in (("source", source), ("target", destination))
            )
        )
        monkeypatch.setenv("PGSERVICEFILE", str(services))
        archive = tmp_path / "backup"
        result = backup("source", archive)
        for name in [
            "users",
            "organizations",
            "volunteers",
            "donations",
            "donation_events",
            "families",
            "needs",
            "warehouses",
            "stock_movements",
            "tasks",
            "mesh_events",
            "outbox",
        ]:
            assert result["contents"][name]["rows"] > 0
        assert "unrelated_fixture" not in result["relations"]
        restore("target", archive)
        with pytest.raises(ValueError, match="already contains"):
            restore("target", archive)
        target_url = url.set(database=destination).render_as_string(hide_password=False)
        migrate(target_url)
        monkeypatch.setenv("DATABASE_URL", target_url)
        dbmod.reset_engine()
        reset_settings()
        if CP:
            assert (
                decode(post(app, "events", source_bytes).content, 70000)[3] == receipt
            )
            recovered = post(app, "updates", query).content
            assert recovered == signed_return
            (directory / "status.cbor").write_bytes(decode(recovered, 70000)[0][-1])
            mobile("verify-status", directory)
        assert api("coord").get("/incidents/" + str(case_id)).status_code == 200
        assert api("vol.amel").get("/tasks").json()
        assert (
            api("store.atlas")
            .get("/donations?view=incoming")
            .json()["items"][0]["status"]
            == "STOCKED"
        )
        assert api("store.atlas").get("/warehouses").status_code == 200
        with transaction() as db:
            assert db.scalar(text("SELECT to_regclass('unrelated_fixture')")) is None
    finally:
        monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        dbmod.reset_engine()
        reset_settings()
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{destination}"')
        admin.dispose()
