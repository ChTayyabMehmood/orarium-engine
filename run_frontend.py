#!/usr/bin/env python3
"""Launch ORARIUM Timetable Studio with a local web server.

The studio uses ES modules and fetches seed JSON, so it must be served over
HTTP. Double-clicking frontend/index.html (file://) will not work.

Usage:
    python3 run_frontend.py            # serves on http://127.0.0.1:8000/frontend/
    python3 run_frontend.py --port 8899
    python3 run_frontend.py --no-browser
"""

from __future__ import annotations

import argparse
import functools
import http.server
import socketserver
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        # Keep the terminal readable; the browser console is the useful place.
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ORARIUM Timetable Studio")
    parser.add_argument("--port", type=int, default=8000, help="local port (default: 8000)")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    args = parser.parse_args()

    handler = functools.partial(QuietHandler, directory=str(ROOT))
    with socketserver.TCPServer((args.host, args.port), handler) as server:
        url = f"http://{args.host}:{args.port}/frontend/"
        print(f"ORARIUM running at {url}")
        print("Press Ctrl+C to stop.")
        if not args.no_browser:
            threading.Timer(0.6, webbrowser.open, args=[url]).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
