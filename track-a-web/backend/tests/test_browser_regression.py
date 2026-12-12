"""Run the original web acceptance suite on a disposable native server."""

import os
from pathlib import Path
import socket
import subprocess
from threading import Thread
import time

import pytest
import uvicorn
from app.main import create_app
from app.config import reset_settings
from .helpers import ingest


@pytest.mark.skipif(
    not os.getenv("RELIEF_WEB_REGRESSION"), reason="enable RELIEF_WEB_REGRESSION with a Chromium build"
)
@pytest.mark.parametrize("project", ["desktop", "operations", "mapping", "mobile", "assistant"])
def test_existing_browser_workflows(monkeypatch, project, assistant_model):
    web = Path(__file__).resolve().parents[2] / "web"
    monkeypatch.setenv("STATIC_DIR", str(web / "dist"))
    if project == "assistant":
        monkeypatch.setenv("ASSISTANT_ENABLED", "true")
        monkeypatch.setenv("LLM_MODE", "auto")
    reset_settings()
    for name in ("gw-A", "gw-B"):
        ingest("mesh_school_water.json", gateway=name, age_minutes=20)
    server = uvicorn.Server(uvicorn.Config(create_app(), log_level="error", access_log=False))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.02)
            env = dict(os.environ, BASE_URL=f"http://127.0.0.1:{sock.getsockname()[1]}")
            subprocess.run(
                [web / "node_modules/.bin/playwright", "test", "--project", project], cwd=web, env=env, check=True, timeout=240
            )
        finally:
            server.should_exit = True
            thread.join(5)
            reset_settings()
