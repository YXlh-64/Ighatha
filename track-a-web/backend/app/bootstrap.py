"""Container start-up: wait for PostgreSQL, run migrations once, initialize empty local installations.

Serialised with a PostgreSQL advisory lock so several app replicas cannot race. Never contacts
an inference provider: start-up does not depend on provider availability.
"""
from __future__ import annotations

import logging
import os
import sys
import time

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from .config import get_settings

log = logging.getLogger("relief.bootstrap")
LOCK_ID = 7_202_6


def alembic_config() -> Config:
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "alembic"))
    return cfg


def migrate(url: str) -> None:
    engine = create_engine(url, future=True)
    with engine.connect() as conn:
        conn.execute(text("select pg_advisory_lock(:k)"), {"k": LOCK_ID})
        try:
            cfg = alembic_config()
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            conn.commit()
        finally:
            conn.execute(text("select pg_advisory_unlock(:k)"), {"k": LOCK_ID})
            conn.commit()
    engine.dispose()


def wait_for_db(url: str, attempts: int = 60) -> None:
    engine = create_engine(url, future=True)
    for i in range(attempts):
        try:
            with engine.connect() as conn:
                conn.execute(text("select 1"))
            engine.dispose()
            return
        except Exception:
            log.info("waiting for database (%s/%s)", i + 1, attempts)
            time.sleep(1)
    raise SystemExit("database not reachable")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    s = get_settings()
    s.validate_server()
    wait_for_db(s.database_url)
    if s.migrate_on_start:
        migrate(s.migration_url)
        log.info("migrations applied")
    if s.local_seed_enabled or s.app_mode == "browser-test":
        from .db import transaction
        from .local_data import seed_local

        with transaction() as db:
            db.execute(text("select pg_advisory_xact_lock(:k)"), {"k": LOCK_ID + 1})
            if s.app_mode == "browser-test":
                from tests.fixtures import seed_fixtures

                seed_fixtures(db, os.environ["BROWSER_TEST_PASSWORD"])
            else:
                seed_local(db)


if __name__ == "__main__":
    main()
    sys.exit(0)
