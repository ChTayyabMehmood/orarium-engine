#!/usr/bin/env python3
"""Launch ORARIUM Timetable Studio for the department timetable.

The studio uses ES modules and fetches seed JSON, so it must be served over
HTTP. Double-clicking frontend/index.html (file://) will not work.

Usage:
    python3 run_frontend.py            # serves on http://127.0.0.1:8000/frontend/
    python3 run_frontend.py --port 8899
    python3 run_frontend.py --no-browser
"""

from __future__ import annotations

import argparse
import errno
import functools
import http.server
import json
import os
import threading
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from orarium_engine import cpsat, solver_config
from orarium_engine.api_core import studio_identity
from orarium_engine.studio_server import StudioHandler

ROOT = Path(__file__).resolve().parent


def existing_studio(host: str, port: int) -> bool:
    """Only reuse a responding Studio serving this checkout."""
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/health", timeout=2) as response:
            data = json.load(response)
        return (isinstance(data, dict) and data.get("status") == "ok"
                and data.get("service") == "orarium-studio"
                and data.get("checkout") == studio_identity(ROOT))
    except (OSError, ValueError, urllib.error.URLError):
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ORARIUM Timetable Studio")
    parser.add_argument("--port", type=int, default=8000, help="local port (default: 8000)")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    args = parser.parse_args()

    if args.host not in {"127.0.0.1", "localhost"}:
        parser.error("This local-only server must bind to localhost.")
    os.environ.setdefault("ORARIUM_DATA_DIR", str(ROOT / ".orarium"))
    handler = functools.partial(StudioHandler, directory=str(ROOT))
    url = f"http://{args.host}:{args.port}/frontend/"
    try:
        server = http.server.ThreadingHTTPServer((args.host, args.port), handler)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            if existing_studio(args.host, args.port):
                print(f"Orarium is already running at {url}")
                if not args.no_browser:
                    webbrowser.open(url)
                return
            parser.exit(1, f"Port {args.port} is unavailable. Stop the old server, or run "
                        f"python3 run_frontend.py --port 8001.\n")
        raise
    with server:
        print(f"ORARIUM running at {url}")
        mode = solver_config.load_settings()
        print(f"Solver: {mode['modeLabel']} · {mode['profile']} profile"
              + (" (OR-Tools installed)" if cpsat.available() else " (install .[solver] for CP-SAT)"))
        print("Press Ctrl+C to stop.")
        if not args.no_browser:
            threading.Timer(0.6, webbrowser.open, args=[url]).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
