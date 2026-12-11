"""Run the web demo and its own PostgreSQL cluster on a Linux or macOS workstation."""
from __future__ import annotations

import os
import pwd
import shlex
import shutil
import subprocess
import sys
import tempfile

import psycopg
import uvicorn
from sqlalchemy.engine import URL

from init_demo import ENV, ROOT, parse

STATE = ROOT / ".local-demo"
DATA = STATE / "pgdata"
STATIC = ROOT / "web" / "dist"


def main() -> None:
    if not (STATIC / "index.html").is_file():
        raise SystemExit("Build the web interface first: cd web && npm ci && npm run build")
    if not ENV.is_file():
        raise SystemExit("Generate the demo credentials first: python scripts/init_demo.py")
    settings = parse(ENV.read_text().splitlines())
    if not all(settings.get(key) for key in ("SESSION_SECRET", "DEMO_PASSWORD")):
        raise SystemExit("Complete the demo configuration: python scripts/init_demo.py")
    for program in ("pg_ctl", "initdb", "postgres"):
        if not shutil.which(program):
            raise SystemExit(f"Install PostgreSQL server tools and add {program} to PATH.")

    role = pwd.getpwuid(os.getuid()).pw_name
    STATE.mkdir(exist_ok=True, mode=0o700)
    if not (DATA / "PG_VERSION").is_file():
        subprocess.run(["initdb", "-D", DATA, "--username", role, "--encoding=UTF8",
                        "--locale=C", "--auth-local=peer", "--auth-host=scram-sha-256"],
                       check=True)

    ctl = ["pg_ctl", "-D", str(DATA)]
    if subprocess.run([*ctl, "status"], stdout=subprocess.DEVNULL).returncode == 0:
        raise SystemExit("The project database is already running. See the shutdown steps in README.md.")
    # A short, private socket path works even in a deeply nested checkout. TCP stays disabled.
    with tempfile.TemporaryDirectory(prefix="ighatha-pg-", dir="/tmp") as socket_dir:
        options = f"-c listen_addresses='' -k {shlex.quote(socket_dir)} -p 5432"
        subprocess.run([*ctl, "-l", STATE / "postgres.log", "-o", options, "-w", "start"],
                       check=True)
        try:
            with psycopg.connect(host=socket_dir, port=5432, user=role, dbname="postgres",
                                 autocommit=True) as db:
                if not db.execute("SELECT 1 FROM pg_database WHERE datname = 'relief'").fetchone():
                    db.execute("CREATE DATABASE relief")
            url = URL.create("postgresql+psycopg", username=role, database="relief",
                             query={"host": socket_dir, "port": "5432"})
            os.environ.update(settings)
            os.environ.update(DATABASE_URL=url.render_as_string(), STATIC_DIR=str(STATIC),
                              APP_MODE="demo", LLM_MODE="off")
            sys.path.insert(0, str(ROOT / "backend"))
            from app.bootstrap import main as migrate_and_seed

            migrate_and_seed()
            print("Open http://127.0.0.1:8000 · Ctrl+C stops the app and database.", flush=True)
            uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
        finally:
            subprocess.run([*ctl, "-m", "fast", "-w", "stop"], check=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
