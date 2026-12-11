"""Run with EXPECT_OFFLINE=1 under docker-compose.offline.yml: proves the container has no
internet route while the database (local networking) still works, so the rest of the suite in
that run demonstrates the workflow without internet."""
from __future__ import annotations

import os
import socket

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("EXPECT_OFFLINE") != "1", reason="offline check not requested")


def test_internet_is_unreachable_but_database_works(api):
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53)):
        with pytest.raises(OSError):
            socket.create_connection((host, port), timeout=3).close()
    with pytest.raises(OSError):
        socket.getaddrinfo("app.ai-grid.io", 443)
    assert api().get("/health").json()["database"] == "ok"
