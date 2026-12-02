"""Local HTTP adapter for Timetable Studio and the Python solver.

The service is intended for a trusted local computer, not public deployment.
"""

from __future__ import annotations

import json
import threading
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler
from urllib.parse import unquote, urlsplit

from .history import get_version, list_versions, save_version
from .models import Problem, Schedule
from .regeneration import regenerate
from .search import SolveOptions, solve
from .verifier import verify_summary

_solve_lock = threading.Lock()
MAX_BODY = 8 * 1024 * 1024


class StudioHandler(SimpleHTTPRequestHandler):
    """Serve Studio files and accept same-origin local solver requests."""

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def _json(self, status, data):
        body = json.dumps(data, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _local_host(self):
        return self.headers.get("Host", "").split(":", 1)[0].lower() in {"localhost", "127.0.0.1"}

    def _static_allowed(self):
        path = unquote(urlsplit(self.path).path)
        return self._local_host() and path.startswith("/frontend/") and ".." not in path

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if not self._local_host():
            return self.send_error(HTTPStatus.FORBIDDEN)
        if path == "/api/health":
            return self._json(HTTPStatus.OK, {"status": "ok"})
        if path == "/api/versions":
            return self._json(HTTPStatus.OK, {"versions": list_versions()})
        if path.startswith("/api/versions/") and path.removeprefix("/api/versions/").isdigit():
            version = get_version(int(path.removeprefix("/api/versions/")))
            return self._json(HTTPStatus.OK, version) if version else self.send_error(HTTPStatus.NOT_FOUND)
        if not self._static_allowed():
            return self.send_error(HTTPStatus.NOT_FOUND)
        return super().do_GET()

    def do_HEAD(self):
        if not self._static_allowed():
            return self.send_error(HTTPStatus.NOT_FOUND)
        return super().do_HEAD()

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in {"/api/solve", "/api/regenerate", "/api/verify", "/api/versions"}:
            return self.send_error(HTTPStatus.NOT_FOUND)
        origin = self.headers.get("Origin")
        if not self._local_host():
            return self._json(HTTPStatus.FORBIDDEN, {"error": "Only localhost requests are allowed."})
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            return self._json(HTTPStatus.FORBIDDEN, {"error": "Cross-origin requests are not allowed."})
        if self.headers.get_content_type() != "application/json":
            return self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected JSON."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                raise ValueError("Request size must be between 1 byte and 8 MB.")
            request = json.loads(self.rfile.read(length))
            if not isinstance(request, dict):
                raise TypeError("Request must be a JSON object.")
            if path == "/api/versions":
                version_id = save_version(request.get("name"), request.get("snapshot"))
                return self._json(HTTPStatus.CREATED, {"id": version_id})
            if path == "/api/verify":
                if request.get("schema") != "orarium.verify.request.v1":
                    raise ValueError("Unsupported request schema.")
                problem = Problem.from_dict(request["problem"])
                schedule = Schedule.from_dict(request["schedule"])
                return self._json(HTTPStatus.OK, {"verification": verify_summary(problem, schedule)})
            expected_schema = ("orarium.regenerate.request.v1" if path == "/api/regenerate"
                               else "orarium.solve.request.v1")
            if request.get("schema") != expected_schema:
                raise ValueError("Unsupported request schema.")
            options = request.get("options") or {}
            if not isinstance(options, dict):
                raise TypeError("Options must be a JSON object.")
            seconds = float(options.get("timeLimitSec", 30))
            if not 1 <= seconds <= 300:
                raise ValueError("Time limit must be between 1 and 300 seconds.")
            problem = Problem.from_dict(request["problem"])
            if path == "/api/regenerate":
                schedule = Schedule.from_dict(request["schedule"])
                selected = {(str(item[0]), int(item[1])) for item in request["selected"]}
                locked = {(str(item[0]), int(item[1])) for item in request.get("locked", [])}
            solver_options = SolveOptions(seed=int(options.get("seed", 42)), time_limit_sec=seconds,
                                          restarts=1, pattern_variants=1, use_sa=True)
        except (KeyError, IndexError, ValueError, TypeError, json.JSONDecodeError) as exc:
            return self._json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid solve request: {exc}"})
        if not _solve_lock.acquire(blocking=False):
            return self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "A solve is already running."})
        try:
            if path == "/api/regenerate":
                updated, report = regenerate(problem, schedule, selected, locked, solver_options)
                return self._json(HTTPStatus.OK, {"schedule": updated.to_dict(), "report": report})
            result = solve(problem, solver_options)
            if result.report["verification"]["hard_violations"]:
                return self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {
                    "error": "No verified feasible timetable was found within the search budget.",
                    "verification": result.report["verification"],
                })
            return self._json(HTTPStatus.OK, {"schedule": result.schedule.to_dict(), "report": result.report})
        except (ValueError, RuntimeError, TimeoutError) as exc:
            return self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(exc)})
        finally:
            _solve_lock.release()
