"""Run the web demo and its own PostgreSQL cluster on a Linux or macOS workstation."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from pathlib import Path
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


@contextmanager
def project_socket(reuse: bool):
    ctl = ["pg_ctl", "-D", str(DATA)]
    if subprocess.run([*ctl, "status"], stdout=subprocess.DEVNULL).returncode == 0:
        if not reuse:
            raise SystemExit("The project database is running. Use --reuse-database to attach the dashboard.")
        lines = (DATA / "postmaster.pid").read_text().splitlines()
        if len(lines) < 5 or Path(lines[1]).resolve() != DATA.resolve() or not Path(lines[4]).is_absolute():
            raise SystemExit("Cannot identify the private socket for this project database.")
        yield lines[4], int(lines[3])
        return
    if reuse:
        raise SystemExit("The project database is stopped. Start the launcher without --reuse-database.")
    with tempfile.TemporaryDirectory(prefix="ighatha-pg-", dir="/tmp") as socket_dir:
        options = f"-c listen_addresses='' -k {shlex.quote(socket_dir)} -p 5432"
        subprocess.run([*ctl, "-l", STATE / "postgres.log", "-o", options, "-w", "start"], check=True)
        try:
            yield socket_dir, 5432
        finally:
            subprocess.run([*ctl, "-m", "fast", "-w", "stop"], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway-host", help="private LAN IPv4 address for the HTTPS phone demo")
    parser.add_argument("--reuse-database", action="store_true", help="attach to this project’s already-running PostgreSQL cluster")
    args = parser.parse_args()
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

    with project_socket(args.reuse_database) as (socket_dir, port):
        with psycopg.connect(host=socket_dir, port=port, user=role, dbname="postgres",
                             autocommit=True) as db:
            if Path(db.execute("SHOW data_directory").fetchone()[0]).resolve() != DATA.resolve():
                raise SystemExit("The database socket points to a different cluster.")
            if not db.execute("SELECT 1 FROM pg_database WHERE datname = 'relief'").fetchone():
                db.execute("CREATE DATABASE relief")
        url = URL.create("postgresql+psycopg", username=role, database="relief",
                         query={"host": socket_dir, "port": str(port)})
        os.environ.update(settings)
        os.environ.update(DATABASE_URL=url.render_as_string(), MIGRATION_DATABASE_URL=url.render_as_string(),
                          MIGRATE_ON_START="true", STATIC_DIR=str(STATIC),
                          APP_MODE="demo", LLM_MODE="off")
        if args.gateway_host:
            os.environ["SECURE_COOKIES"] = "true"
        sys.path.insert(0, str(ROOT / "backend"))
        from app.bootstrap import main as migrate_and_seed

        migrate_and_seed()
        if args.gateway_host:
            from demo_tls import certificates
            from app.adapters.mobile import configured_keys

            os.environ.setdefault("RELIEF_MESH_GROUP", str(ROOT.parent/"track-b-mobile/mobile/.demo"))
            configured_keys()
            cert, key = certificates(STATE/"tls", args.gateway_host)
            print(f"Gateway and dashboard: https://{args.gateway_host}:8443", flush=True)
            print(f"Public CA for the training devices: {STATE/'tls/ca.crt'}", flush=True)
            uvicorn.run("app.main:app", host=args.gateway_host, port=8443,
                        ssl_certfile=cert, ssl_keyfile=key, proxy_headers=False, access_log=False)
        else:
            print("Open http://127.0.0.1:8000", flush=True)
            uvicorn.run("app.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
