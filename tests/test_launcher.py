"""The launcher reuses its own server but never claims another service."""

import functools
import http.server
import json
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from orarium_engine.studio_server import StudioHandler

ROOT = Path(__file__).resolve().parents[1]


def test_health_names_the_solver_mode():
    handler = functools.partial(StudioHandler, directory=str(ROOT))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{server.server_port}/api/health", timeout=5) as response:
                health = json.load(response)
        finally:
            server.shutdown()
            thread.join()
    assert health["solver"] in {"cpsat-hybrid", "custom-only"}
    assert isinstance(health["ortools"], bool)


def test_existing_studio_is_reused():
    handler = functools.partial(StudioHandler, directory=str(ROOT))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = subprocess.run([sys.executable, str(ROOT / "run_frontend.py"), "--no-browser",
                                     "--port", str(server.server_port)], check=False, capture_output=True, text=True, timeout=10)
            assert result.returncode == 0
            assert "already running" in result.stdout
        finally:
            server.shutdown()
            thread.join()


def test_unrelated_server_is_not_reused():
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = subprocess.run([sys.executable, str(ROOT / "run_frontend.py"), "--no-browser",
                                     "--port", str(server.server_port)], check=False, capture_output=True, text=True, timeout=10)
            assert result.returncode != 0
            assert "unavailable" in result.stderr
        finally:
            server.shutdown()
            thread.join()
