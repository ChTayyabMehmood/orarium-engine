"""Shared fixtures."""

import functools
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from orarium_engine.studio_server import StudioHandler


@pytest.fixture(autouse=True)
def isolated_history(tmp_path, monkeypatch):
    """No test may touch the operator's real version history."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))


@pytest.fixture
def server():
    handler = functools.partial(StudioHandler, directory=str(Path(__file__).resolve().parents[1]))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    thread.join()
    httpd.server_close()
