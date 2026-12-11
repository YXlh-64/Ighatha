"""Run pytest against a private, disposable PostgreSQL cluster (native development)."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory(prefix="relief-test-", dir="/tmp") as tmp:
    data = Path(tmp) / "data"
    subprocess.run(
        [
            "initdb",
            "-D",
            data,
            "--encoding=UTF8",
            "--locale=C",
            "--auth-local=peer",
            "--auth-host=scram-sha-256",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    ctl = ["pg_ctl", "-D", data]
    subprocess.run(
        [*ctl, "-l", Path(tmp) / "postgres.log", "-o", f"-h '' -k {tmp} -p 5432", "-w", "start"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    try:
        env = dict(os.environ, TEST_DATABASE_URL=f"postgresql+psycopg:///relief_test?host={tmp}&port=5432")
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", *sys.argv[1:]],
            env=env,
            cwd=Path(__file__).resolve().parents[1] / "backend",
        )
    finally:
        subprocess.run([*ctl, "-m", "fast", "-w", "stop"], check=True, stdout=subprocess.DEVNULL)
    sys.exit(result.returncode)
