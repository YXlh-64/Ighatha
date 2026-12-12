"""Run the Android HTTPS client in a separate Gradle process against an ephemeral native backend."""

from base64 import b64encode
import os
from pathlib import Path
import socket
import subprocess
import sys
from threading import Thread
import time

import pytest
import uvicorn
from sqlalchemy import select

from app.db import transaction
from app.adapters.wire import pack
from app.models import Incident
from .helpers import incident, triage


@pytest.mark.skipif(
    os.getenv("RELIEF_ANDROID_LOOP") != "1",
    reason="enable RELIEF_ANDROID_LOOP with the Android SDK installed",
)
def test_android_room_multihop_with_restart(api, app, tmp_path, monkeypatch):
    repo = Path(__file__).resolve().parents[3]
    track = repo / "track-b-mobile"
    group = tmp_path / "group"
    subprocess.run([sys.executable, track / "tools/provision.py", "--out", group], check=True)
    sys.path.insert(0, str(repo / "track-a-web/scripts"))
    from local_tls import certificates

    cert, key = certificates(tmp_path / "tls", "127.0.0.1")
    files = ("public/root.pub", "public/directory.cbor", "private/gateway.crkey")
    bundle = pack({i: (group / name).read_bytes() for i, name in enumerate(files)})
    monkeypatch.delenv("RELIEF_MESH_GROUP", raising=False)
    monkeypatch.setenv("RELIEF_MESH_BUNDLE", b64encode(bundle).decode("ascii"))
    server = uvicorn.Server(
        uvicorn.Config(app, ssl_certfile=cert, ssl_keyfile=key, access_log=False, log_level="error")
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            env = dict(
                os.environ,
                RELIEF_TEST_ORIGIN=f"https://127.0.0.1:{sock.getsockname()[1]}",
                RELIEF_TEST_CA=str(tmp_path / "tls/ca.crt"),
                RELIEF_MESH_GROUP=str(group),
            )
            with (
                (tmp_path / "gradle.log").open("w+") as log,
                subprocess.Popen(
                    [
                        track / "mobile/gradlew",
                        "-p",
                        "mobile",
                        "--offline",
                        ":app:testDebugUnitTest",
                        "-PreliefGatewayUrl=" + env["RELIEF_TEST_ORIGIN"],
                        "-PreliefLiveTest=" + str(sock.getsockname()[1]),
                        "--tests",
                        "*LiveGatewayTest",
                    ],
                    cwd=track,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                ) as run,
            ):
                deadline = time.monotonic() + 150
                reviewed = False
                while run.poll() is None and time.monotonic() < deadline:
                    if not reviewed:
                        with transaction() as db:
                            case_id = db.scalar(select(Incident.id).where(Incident.source == "MESH"))
                        if case_id:
                            triage(api("coord"), str(case_id))
                            reviewed = True
                    time.sleep(0.2)
                if run.poll() is None:
                    run.terminate()
                log.seek(0)
                assert run.wait(timeout=15) == 0 and reviewed, log.read()[-5000:]
            coord = api("coord")
            inbox = coord.get("/incidents?type=SOS")
            assert inbox.status_code == 200, inbox.text
            messages = [
                incident(coord, row["id"])["original_text"]
                for row in inbox.json()["items"] if row["source"] == "MESH"
            ]
            assert messages.count("Two-phone return") == 1
            assert messages.count("Online sender without a relay") == 1
        finally:
            server.should_exit = True
            thread.join(5)
