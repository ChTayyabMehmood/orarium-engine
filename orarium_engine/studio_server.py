"""Local HTTP adapter for Timetable Studio and the Python solver.

The service is intended for a trusted local computer, not public deployment.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import threading
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import cpsat
from .context import EngineContext
from .diagnostics import (
    INVALID_INPUT,
    TIMEOUT,
    SolveFailure,
    explain_unresolved,
    preflight,
    proofs,
)
from .editing import check, placement_options
from .history import (
    export_backup,
    get_version,
    import_backup,
    list_versions,
    save_version,
)
from .models import Placement, Problem, Schedule
from .regeneration import regenerate
from .search import SolveOptions, solve
from .studio_dataset import convert as studio_problem
from .validation import validate_problem
from .verifier import verify_summary
from .xlsx import read_workbook, write_workbook

_solve_lock = threading.Lock()
MAX_BODY = 8 * 1024 * 1024
MAX_BACKUP_BODY = 64 * 1024 * 1024
DATA_ROUTES = {"/api/versions", "/api/backup", "/api/xlsx/read", "/api/xlsx/write"}
POST_ROUTES = DATA_ROUTES | {"/api/solve", "/api/regenerate", "/api/verify", "/api/preflight",
                             "/api/check", "/api/options", "/api/publish", "/api/diagnose"}


def studio_identity(directory):
    """Identify the checkout without exposing its filesystem path over HTTP."""
    return hashlib.sha256(str(Path(directory).resolve()).encode()).hexdigest()


def _data_request(path, request):
    """Version history, backup and spreadsheet requests (no solving involved)."""
    if path == "/api/versions":
        if request.get("kind") == "published":
            raise ValueError("Use /api/publish to publish a timetable.")
        version_id = save_version(request.get("name"), request.get("snapshot"),
                                  request.get("kind", "manual"))
        return HTTPStatus.CREATED, {"id": version_id}
    if path == "/api/backup":
        return HTTPStatus.OK, import_backup(request)
    if path == "/api/xlsx/read":
        data = base64.b64decode(request["content"], validate=True)
        return HTTPStatus.OK, {"sheets": read_workbook(data)}
    content = write_workbook(request["sheets"])
    return HTTPStatus.OK, {"content": base64.b64encode(content).decode("ascii")}


def _publish(request):
    """Save a version as published only if the engine verifies its own placements."""
    snapshot = request["snapshot"]
    dataset = snapshot["dataset"]
    if dataset.get("meta", {}).get("importReview") and snapshot["schedule"].get("published", {}).get("sourceReviewed") is not True:
        raise ValueError("Confirm the department workbook inputs before publication.")
    problem = studio_problem(dataset)
    unsupported = problem.source["diagnostics"]
    if unsupported:
        raise ValueError("Resolve unsupported teaching allocation fields before publication.")
    placements = [Placement(
        offering_id=s["offeringId"], block_index=int(s["blockIndex"]), day=s["day"],
        start_slot=int(s["startSlot"]), slots=[int(x) for x in s["slots"]],
        room_id=s.get("roomId"), duration=int(s["duration"]),
    ) for s in snapshot["schedule"]["sessions"]]
    result = check(problem, Schedule(problem.problem_id, placements))
    if result["hard_violations"] or not placements:
        return HTTPStatus.UNPROCESSABLE_ENTITY, {
            "error": "Only a complete timetable without problems can be published.",
            "status": "violations", "issues": result["violations"]}
    return HTTPStatus.CREATED, {"id": save_version(request.get("name"), snapshot, "published")}


def _placements(items):
    placements = [Placement(**item) for item in items]
    return {(p.offering_id, p.block_index): p for p in placements}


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
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page was closed or reloaded before the answer arrived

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
            return self._json(HTTPStatus.OK, {
                "status": "ok", "service": "orarium-studio",
                "checkout": studio_identity(self.directory),
                "solver": "cpsat-hybrid" if cpsat.available() else "custom-only",
                "ortools": cpsat.available(),
            })
        if path == "/api/versions":
            return self._json(HTTPStatus.OK, {"versions": list_versions()})
        if path == "/api/backup":
            return self._json(HTTPStatus.OK, export_backup())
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
        if path not in POST_ROUTES:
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
            limit = MAX_BACKUP_BODY if path == "/api/backup" else MAX_BODY
            if not 0 < length <= limit:
                raise ValueError(f"Request size must be between 1 byte and {limit // 1024 // 1024} MB.")
            request = json.loads(self.rfile.read(length))
            if not isinstance(request, dict):
                raise TypeError("Request must be a JSON object.")
            if path in DATA_ROUTES:
                return self._json(*_data_request(path, request))
            if path == "/api/publish":
                return self._json(*_publish(request))
            if path in {"/api/check", "/api/options"}:
                problem = Problem.from_dict(request["problem"])
                schedule = Schedule.from_dict(request["schedule"])
                if path == "/api/options":
                    key = (str(request["block"][0]), int(request["block"][1]))
                    return self._json(HTTPStatus.OK, placement_options(problem, schedule, key))
                baseline = request.get("baseline")
                return self._json(HTTPStatus.OK, check(
                    problem, schedule, Schedule.from_dict(baseline) if baseline else None))
            if path == "/api/preflight":
                return self._json(HTTPStatus.OK, preflight(Problem.from_dict(request["problem"])))
            if path == "/api/verify":
                if request.get("schema") != "orarium.verify.request.v1":
                    raise ValueError("Unsupported request schema.")
                problem = Problem.from_dict(request["problem"])
                schedule = Schedule.from_dict(request["schedule"])
                return self._json(HTTPStatus.OK, {"verification": verify_summary(problem, schedule)})
            if path == "/api/diagnose":
                if request.get("schema") != "orarium.diagnose.request.v1":
                    raise ValueError("Unsupported request schema.")
                problem = Problem.from_dict(request["problem"])
                errors = validate_problem(problem)
                if errors:
                    raise SolveFailure("Invalid timetable problem: " + "; ".join(errors),
                                       INVALID_INPUT)
                schedule = Schedule.from_dict(request["schedule"])
                ctx = EngineContext(problem)
                placed = {(p.offering_id, p.block_index): p for p in schedule.placements}
                unresolved = sorted(set(ctx.block_map) - set(placed))
                explanation = explain_unresolved(problem, placed, unresolved, ctx)
                proof_issues = proofs(ctx)
                return self._json(HTTPStatus.OK, {
                    "unresolved": explanation,
                    "missing_blocks": len(unresolved),
                    "proven_infeasible": bool(proof_issues),
                    "proofs": proof_issues[:100],
                    "blocks": len(ctx.blocks),
                })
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
                avoid = {(str(item[0]), int(item[1])) for item in request.get("avoid", [])}
            solver_options = SolveOptions(seed=int(options.get("seed", 42)), time_limit_sec=seconds,
                                          restarts=1, pattern_variants=1, use_sa=True)
            if path == "/api/solve":
                solver_options.locked = _placements(request.get("locked", []))
                solver_options.first_valid = options.get("firstValid") is True
        except SolveFailure as exc:
            return self._json(HTTPStatus.UNPROCESSABLE_ENTITY,
                              {"error": str(exc), "status": exc.status, "issues": exc.issues})
        except (KeyError, IndexError, ValueError, TypeError, binascii.Error) as exc:
            return self._json(HTTPStatus.BAD_REQUEST,
                              {"error": f"Invalid request: {exc}", "status": INVALID_INPUT})
        if not _solve_lock.acquire(blocking=False):
            return self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "A solve is already running."})
        try:
            if path == "/api/regenerate":
                updated, report = regenerate(problem, schedule, selected, locked, solver_options, avoid)
                return self._json(HTTPStatus.OK, {"schedule": updated.to_dict(), "report": report})
            result = solve(problem, solver_options)
            if result.report.get("status") == "partial_draft":
                # A conflict-free incomplete draft: usable for correction and
                # selective repair, never publishable as a final timetable.
                return self._json(HTTPStatus.OK, {
                    "schedule": result.schedule.to_dict(),
                    "report": result.report,
                    "partial": True,
                })
            if result.report["verification"]["hard_violations"]:
                return self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {
                    "error": "No verified feasible timetable was found within the search budget. "
                             "This does not prove that none exists.",
                    "status": "search_incomplete",
                    "verification": result.report["verification"],
                })
            return self._json(HTTPStatus.OK, {"schedule": result.schedule.to_dict(), "report": result.report})
        except SolveFailure as exc:
            return self._json(HTTPStatus.UNPROCESSABLE_ENTITY,
                              {"error": str(exc), "status": exc.status, "issues": exc.issues})
        except TimeoutError as exc:
            return self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(exc), "status": TIMEOUT})
        except (ValueError, RuntimeError) as exc:
            return self._json(HTTPStatus.UNPROCESSABLE_ENTITY,
                              {"error": str(exc), "status": INVALID_INPUT})
        finally:
            _solve_lock.release()
