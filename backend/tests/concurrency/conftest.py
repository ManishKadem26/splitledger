"""A real server with several worker processes, as in production.

An in-process test client could pass even with a Python-level lock, because all the
requests would share one process. Separate workers share only the database.
"""

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator

import httpx2
import pytest

from app.db.session import get_engine
from tests.conftest import BACKEND

WORKERS = 4


@pytest.fixture(scope="session")
def server(database: None) -> Iterator[str]:
    get_engine().dispose()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    process = subprocess.Popen(  # noqa: S603 - fixed arguments
        [
            *(sys.executable, "-m", "uvicorn", "app.main:app"),
            *("--port", str(port), "--workers", str(WORKERS)),
        ],
        cwd=BACKEND,
        env={**os.environ, "LOG_LEVEL": "ERROR"},
    )
    url = f"http://127.0.0.1:{port}"
    try:
        _wait_until_ready(url, process)
        yield url
    finally:
        process.terminate()
        process.wait(timeout=20)


def _wait_until_ready(url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and process.poll() is None:
        try:
            if httpx2.get(f"{url}/health/ready", trust_env=False).status_code == 200:
                return
        except httpx2.TransportError:
            pass
        time.sleep(0.2)
    pytest.fail("The test server did not start")
