"""Transport-independent Orarium API logic.

Both adapters call this module, so the local ``http.server`` and the Vercel
FastAPI function share one implementation (and one scheduling engine):

* :mod:`orarium_engine.studio_server` — trusted local computer.
* :mod:`orarium_engine.cloud` — authenticated same-origin deployment.

The service performs request validation, dataset conversion, solving, repair,
verification, version history, spreadsheet conversion and publication. It does
not know about sockets, cookies or HTML.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import secrets
import threading
import time
from pathlib import Path

from . import cpsat, solver_config, store
from .context import EngineContext
from .diagnostics import (
    INVALID_INPUT,
    SOLVER_UNAVAILABLE,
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

MAX_BODY = 8 * 1024 * 1024
MAX_BACKUP_BODY = 64 * 1024 * 1024
DATA_ROUTES = {"/api/versions", "/api/backup", "/api/xlsx/read", "/api/xlsx/write"}
DATA_ROUTES.add("/api/workspace")
POST_ROUTES = DATA_ROUTES | {"/api/settings", "/api/solve", "/api/regenerate", "/api/verify",
                             "/api/preflight", "/api/check", "/api/options", "/api/publish",
                             "/api/diagnose"}
GET_ROUTES = {"/api/health", "/api/settings", "/api/versions", "/api/backup", "/api/workspace"}
# A solve response may be large; keep the safety margin under the 300 s Hobby
# function limit for response serialization and closing the request.
SOLVE_LEASE_GRACE_SEC = 75.0


def studio_identity(directory) -> str:
    """Identify the checkout without exposing its filesystem path over HTTP."""
    return hashlib.sha256(str(Path(directory).resolve()).encode()).hexdigest()


class NotFound(LookupError):
    pass


class InMemoryLease:
    """The original local single-process lease (thread lock + deadline)."""

    def __init__(self, grace: float = 45.0):
        self.grace = grace
        self._gate = threading.Lock()
        self._owner: object | None = None
        self._until = 0.0

    def acquire(self, seconds: float):
        token = object()
        now = time.monotonic()
        with self._gate:
            if self._owner is not None and now < self._until:
                return None
            self._owner = token
            self._until = now + seconds + self.grace
            return token

    def release(self, token) -> None:
        with self._gate:
            if self._owner is token:
                self._owner = None
                self._until = 0.0

    def owner(self, token) -> bool:
        with self._gate:
            return self._owner is token


class StoreLease:
    """A database-backed lease: one solve across every serverless instance.

    Ownership is a random token with an expiry. Acquisition is atomic in the
    database, release only deletes the caller's own token (so a late worker
    cannot free a newer generation), and an expired lease is recoverable.
    """

    def __init__(self, name: str = "solve", grace: float = SOLVE_LEASE_GRACE_SEC):
        self.name = name
        self.grace = grace

    def acquire(self, seconds: float):
        token = secrets.token_urlsafe(24)
        if store.get_store().acquire_lease(self.name, token, max(30.0, seconds + self.grace)):
            return token
        return None

    def release(self, token) -> None:
        if token is not None:
            store.get_store().release_lease(self.name, token)

    def owner(self, token) -> bool:
        current = store.get_store().lease(self.name)
        return bool(current and current["active"] and current["token"] == token)


class ApiService:
    def __init__(self, directory, *, lease=None, deployment: str = "local",
                 max_backup_bytes: int | None = None):
        self.directory = directory
        self.lease = lease or InMemoryLease()
        self.deployment = deployment
        # Cloud responses are capped by the platform; auto snapshots are the
        # first thing dropped when a backup would not fit.
        self.max_backup_bytes = max_backup_bytes

    # -- health and reads -------------------------------------------------
    def health(self) -> dict:
        settings = solver_config.public_settings(ortools_available=cpsat.available())
        return {
            "status": "ok", "service": "orarium-studio",
            "deployment": self.deployment,
            "checkout": studio_identity(self.directory),
            "solver": "cpsat-hybrid" if cpsat.available() else "custom-only",
            "ortools": cpsat.available(),
            "storage": store.backend_name(),
            "mode": settings["mode"],
            "modeLabel": settings["modeLabel"],
            "configuredMode": settings["mode"],
            "modeReady": settings["modeReady"],
            "profile": settings["profile"],
            "workers": solver_config.effective_workers(settings),
            "settings": settings,
        }

    def get(self, path: str):
        if path == "/api/health":
            return 200, self.health()
        if path == "/api/settings":
            return 200, solver_config.public_settings(ortools_available=cpsat.available())
        if path == "/api/versions":
            return 200, {"versions": list_versions()}
        if path == "/api/backup":
            backup = export_backup()
            if self.max_backup_bytes:
                backup = _compact_backup(backup, self.max_backup_bytes)
            return 200, backup
        if path == "/api/workspace":
            workspace = store.get_store().get_workspace()
            return 200, workspace or {"revision": 0, "updated": None, "snapshot": None}
        if path.startswith("/api/versions/") and path.removeprefix("/api/versions/").isdigit():
            version = get_version(int(path.removeprefix("/api/versions/")))
            if version is None:
                raise NotFound("Version not found.")
            return 200, version
        return None

    # -- writes -----------------------------------------------------------
    def post(self, path: str, request, *, max_body: int = MAX_BODY) -> tuple[int, dict]:
        if path not in POST_ROUTES:
            raise NotFound("Unknown API route.")
        if not isinstance(request, dict):
            raise TypeError("Request must be a JSON object.")
        if path in DATA_ROUTES:
            return self._data_request(path, request, max_body=max_body)
        if path == "/api/settings":
            return self._settings(request)
        if path == "/api/publish":
            return self._publish(request)
        if path in {"/api/check", "/api/options"}:
            problem = Problem.from_dict(request["problem"])
            schedule = Schedule.from_dict(request["schedule"])
            if path == "/api/options":
                key = (str(request["block"][0]), int(request["block"][1]))
                return 200, placement_options(problem, schedule, key)
            baseline = request.get("baseline")
            return 200, check(problem, schedule,
                              Schedule.from_dict(baseline) if baseline else None)
        if path == "/api/preflight":
            return 200, preflight(Problem.from_dict(request["problem"]))
        if path == "/api/verify":
            if request.get("schema") != "orarium.verify.request.v1":
                raise ValueError("Unsupported request schema.")
            problem = Problem.from_dict(request["problem"])
            schedule = Schedule.from_dict(request["schedule"])
            return 200, {"verification": verify_summary(problem, schedule)}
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
            return 200, {
                "unresolved": explanation,
                "missing_blocks": len(unresolved),
                "proven_infeasible": bool(proof_issues),
                "proofs": proof_issues[:100],
                "blocks": len(ctx.blocks),
            }
        return self._solve_request(path, request)

    def _data_request(self, path, request, *, max_body: int) -> tuple[int, dict]:
        if path == "/api/workspace":
            if "expectedRevision" not in request:
                raise ValueError("expectedRevision is required to protect working data.")
            expected = request["expectedRevision"]
            if isinstance(expected, bool) or not isinstance(expected, int) or expected < 0:
                raise ValueError("expectedRevision must be a non-negative integer.")
            snapshot = request.get("snapshot")
            history_name = request.get("historyName")
            if history_name is not None and not isinstance(history_name, str):
                raise TypeError("historyName must be a string.")
            result = store.get_store().save_workspace(snapshot, expected, history_name)
            return 200, {key: value for key, value in result.items() if key != "snapshot"}
        if path == "/api/versions":
            if request.get("kind") == "published":
                raise ValueError("Use /api/publish to publish a timetable.")
            version_id = save_version(request.get("name"), request.get("snapshot"),
                                      request.get("kind", "manual"))
            return 201, {"id": version_id}
        if path == "/api/backup":
            return 200, import_backup(request)
        if path == "/api/xlsx/read":
            data = base64.b64decode(request["content"], validate=True)
            return 200, {"sheets": read_workbook(data)}
        content = write_workbook(request["sheets"])
        return 200, {"content": base64.b64encode(content).decode("ascii")}

    def _settings(self, request) -> tuple[int, dict]:
        payload = request.get("settings", request)
        if not isinstance(payload, dict):
            raise TypeError("Settings must be a JSON object.")
        existing = solver_config.load_settings()
        try:
            candidate = solver_config.normalize_settings({**existing, **payload})
        except solver_config.SolverConfigurationError as exc:
            raise ValueError(str(exc)) from exc
        if solver_config.mode_requires_cpsat(candidate["mode"]) and not cpsat.available():
            raise SolveFailure(
                "Enable the Orarium custom engine: OR-Tools CP-SAT is not "
                "installed on this deployment.", SOLVER_UNAVAILABLE)
        saved = solver_config.save_settings(candidate)
        return 200, solver_config.public_settings(saved, ortools_available=cpsat.available())

    def _publish(self, request) -> tuple[int, dict]:
        snapshot = request["snapshot"]
        dataset = snapshot["dataset"]
        if (dataset.get("meta", {}).get("importReview")
                and snapshot["schedule"].get("published", {}).get("sourceReviewed") is not True):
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
            return 422, {
                "error": "Only a complete timetable without problems can be published.",
                "status": "violations", "issues": result["violations"]}
        return 201, {"id": save_version(request.get("name"), snapshot, "published")}

    def _solve_request(self, path, request) -> tuple[int, dict]:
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
        settings = solver_config.load_settings()
        requested_mode = str(options.get("mode") or settings["mode"])
        if requested_mode not in solver_config.MODES:
            raise ValueError(f"Unknown scheduling mode: {requested_mode}.")
        if solver_config.mode_requires_cpsat(requested_mode) and not cpsat.available():
            raise SolveFailure(
                "The selected scheduling mode needs OR-Tools CP-SAT, which is "
                "not installed. Enable the Orarium custom engine or install "
                "the solver extra.", SOLVER_UNAVAILABLE)
        controls = solver_config.run_controls(
            settings, profile=options.get("profile") or settings["profile"],
            workers=options.get("workers"))
        seconds = solver_config.effective_time_limit(settings, seconds, controls["profile"])
        platform = solver_config.platform_seconds()
        if solver_config.function_limit_active():
            # Leave room under the function limit for verification, storage and
            # serializing the answer (the engine already returns its best
            # verified incumbent at its own deadline).
            seconds = max(1.0, min(seconds, platform - 20.0))
        problem = Problem.from_dict(request["problem"])
        schedule = selected = locked = avoid = None
        if path == "/api/regenerate":
            schedule = Schedule.from_dict(request["schedule"])
            selected = {(str(item[0]), int(item[1])) for item in request["selected"]}
            locked = {(str(item[0]), int(item[1])) for item in request.get("locked", [])}
            avoid = {(str(item[0]), int(item[1])) for item in request.get("avoid", [])}
        solver_options = SolveOptions(
            seed=int(options.get("seed", settings.get("seed", 42))),
            time_limit_sec=seconds, restarts=1, pattern_variants=1, use_sa=True,
            mode=requested_mode, worker_count=controls["workers"],
            profile=controls["profile"], polish=controls["polish"])
        generation = secrets.token_urlsafe(12)
        if path == "/api/solve":
            solver_options.locked = _placements(request.get("locked", []))
            solver_options.first_valid = options.get("firstValid") is True
        return self._run_solve(path, problem, solver_options, schedule=schedule,
                               selected=selected, locked=locked, avoid=avoid,
                               generation=generation)

    def _run_solve(self, path, problem, solver_options, *, schedule=None,
                   selected=None, locked=None, avoid=None, generation="") -> tuple[int, dict]:
        seconds = solver_options.time_limit_sec
        token = self.lease.acquire(seconds)
        if token is None:
            return 503, {"error": "A solve is already running. Wait for it to finish."}
        try:
            if path == "/api/regenerate":
                updated, report = regenerate(problem, schedule, selected or set(),
                                             locked or set(), solver_options, avoid or set())
                response = (200, {"schedule": updated.to_dict(), "report": report,
                                  "generation": generation})
            else:
                result = solve(problem, solver_options)
                if result.report.get("status") == "partial_draft":
                    response = (200, {"schedule": result.schedule.to_dict(),
                                      "report": result.report, "partial": True,
                                      "generation": generation})
                elif result.report["verification"]["hard_violations"]:
                    response = (422, {
                        "error": "No verified feasible timetable was found within the search budget. "
                                 "This does not prove that none exists.",
                        "status": "search_incomplete",
                        "verification": result.report["verification"],
                        "generation": generation,
                    })
                else:
                    response = (200, {"schedule": result.schedule.to_dict(),
                                      "report": result.report, "generation": generation})
            # A worker whose lease expired can finish after a newer generation
            # started. Do not hand it back: the client must not overwrite a
            # newer timetable with a stale one.
            if not self.lease.owner(token):
                return 409, {"error": "A newer generation replaced this run before it finished. "
                                      "Reload and review the current timetable.",
                             "status": "superseded", "generation": generation}
            return response
        finally:
            self.lease.release(token)


def _placements(items):
    placements = [Placement(**item) for item in items]
    return {(p.offering_id, p.block_index): p for p in placements}


def _compact_backup(backup: dict, limit: int) -> dict:
    """Keep a backup under the platform response cap.

    Automatic snapshots are dropped oldest-first; manual and published versions
    are never removed. The caller sees ``truncated`` when anything was dropped.
    """
    import json as _json

    size = len(_json.dumps(backup, allow_nan=False, sort_keys=True).encode("utf-8"))
    if size <= limit:
        return backup
    versions = list(backup.get("versions", []))
    autos = [index for index, entry in enumerate(versions) if entry.get("kind") == "auto"]
    for index in reversed(autos):
        versions.pop(index)
        size = len(_json.dumps({**backup, "versions": versions}, allow_nan=False,
                               sort_keys=True).encode("utf-8"))
        if size <= limit:
            break
    if size > limit:
        raise ValueError(
            "The backup is too large for this deployment even after removing "
            "automatic snapshots. Restore it through the local/CLI database path.")
    return {**backup, "versions": versions, "truncated": True,
            "note": "Automatic snapshots were omitted to fit the cloud response limit."}


def error_response(exc: Exception) -> tuple[int, dict]:
    """Map engine exceptions to the stable API error shape."""
    if isinstance(exc, store.WorkspaceConflict):
        return 409, {
            "error": str(exc),
            "status": "workspace_conflict",
            "revision": exc.revision,
            "updated": exc.updated,
            "snapshot": exc.snapshot,
        }
    if isinstance(exc, SolveFailure):
        return 422, {"error": str(exc), "status": exc.status, "issues": exc.issues}
    if isinstance(exc, TimeoutError):
        return 422, {"error": str(exc), "status": TIMEOUT}
    if isinstance(exc, store.StorageError):
        return 503, {"error": "The deployment database is unavailable.", "status": "storage_unavailable"}
    if isinstance(exc, (KeyError, IndexError, ValueError, TypeError, binascii.Error)):
        return 400, {"error": f"Invalid request: {exc}", "status": INVALID_INPUT}
    return 500, {"error": "The request could not be completed.", "status": "solver_failure"}
