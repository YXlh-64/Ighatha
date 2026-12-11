"""T37 exercises an actual historical schema, pg_dump archive and separate restored database."""

import os
import subprocess
from uuid import uuid4

from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
import pytest

from app.bootstrap import alembic_config, migrate


def test_upgrade_and_restore(tmp_path):
    url = make_url(os.environ["DATABASE_URL"])
    assert url.database.endswith("_test")
    token = uuid4().hex[:12]
    names = [f"upgrade_{token}_test", f"restore_{token}_test"]
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    engines = []
    try:
        with admin.connect() as conn:
            for name in names:
                conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
                engines.append(create_engine(url.set(database=name)))
        before, restored = engines
        org, family = uuid4(), uuid4()
        with before.begin() as c:
            cfg = alembic_config()
            cfg.attributes["connection"] = c
            command.upgrade(cfg, "0001")
            c.execute(
                text(
                    "INSERT INTO organizations(id,name,approved,is_default_intake) VALUES (:id,'Training',true,true)"
                ),
                {"id": org},
            )
            c.execute(
                text(
                    "INSERT INTO families(id,opaque_ref,household_size,org_id) VALUES (:id,'LEGACY',3,:org)"
                ),
                {"id": family, "org": org},
            )
        migrate(before.url.render_as_string(hide_password=False))
        archive = tmp_path / "training.dump"
        # libpq receives authentication via environment. The command line contains no password.
        env = dict(
            os.environ,
            PGHOST=str(url.query.get("host", url.host or "")),
            PGPORT=str(url.query.get("port", url.port or 5432)),
        )
        if url.username:
            env["PGUSER"] = url.username
        if url.password:
            env["PGPASSWORD"] = url.password
        subprocess.run(["pg_dump", "-Fc", "-f", archive, names[0]], env=env, check=True)
        subprocess.run(
            ["pg_restore", "--exit-on-error", "--no-owner", "-d", names[1], archive], env=env, check=True
        )
        with restored.connect() as c:
            assert c.execute(
                text("SELECT opaque_ref,household_size,version,verified_at FROM families WHERE id=:id"),
                {"id": family},
            ).one() == ("LEGACY", 3, 1, None)
            with pytest.raises(IntegrityError):
                c.execute(text("UPDATE families SET household_size=0 WHERE id=:id"), {"id": family})
    finally:
        for engine in engines:
            engine.dispose()
        with admin.connect() as conn:
            for name in names:
                conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}"')
        admin.dispose()
