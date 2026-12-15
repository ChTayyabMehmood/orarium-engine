"""Local HTTP adapter for Timetable Studio and the Python solver.

The service is intended for a trusted local computer, not public deployment.
The request logic itself lives in :mod:`orarium_engine.api_core`, shared with
the authenticated Vercel FastAPI adapter (:mod:`orarium_engine.cloud`).
"""

from __future__ import annotations

import json
import threading
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler
from urllib.parse import unquote, urlsplit

from . import api_core
from .api_core import ApiService, NotFound, error_response

# Only one solve may run at a time. The owner is a lease rather than a bare
# lock: if a worker outlives its requested time limit (for example because its
# client disconnected and the thread hung), the next request can take over
# instead of being blocked forever by a stale "already running" state. The old
# worker's release is ignored because its token no longer matches.
_SOLVE_LEASE_GRACE_SEC = 45.0
_solve_gate = threading.Lock()
_solve_owner: object | None = None
_solve_lease_until = 0.0
MAX_BODY = api_core.MAX_BODY
MAX_BACKUP_BODY = api_core.MAX_BACKUP_BODY
DATA_ROUTES = api_core.DATA_ROUTES
POST_ROUTES = api_core.POST_ROUTES
# Kept for callers that imported these helpers directly.
_placements = api_core._placements
backend = api_core.store.backend_name


def _acquire_solve_slot(seconds: float, *, now: float | None = None) -> object | None:
    """Claim the single solve slot, or return None while a live solve runs."""
    global _solve_owner, _solve_lease_until
    token = object()
    current = time.monotonic() if now is None else now
    with _solve_gate:
        if _solve_owner is not None and current < _solve_lease_until:
            return None
        # No active owner, or the previous worker outlived its lease.
        _solve_owner = token
        _solve_lease_until = current + seconds + _SOLVE_LEASE_GRACE_SEC
        return token


def _release_solve_slot(token: object) -> None:
    global _solve_owner, _solve_lease_until
    with _solve_gate:
        if _solve_owner is token:
            _solve_owner = None
            _solve_lease_until = 0.0


class _LocalLease:
    """Adapter from the shared API service to the in-process lease above."""

    def acquire(self, seconds: float):
        return _acquire_solve_slot(seconds)

    def release(self, token) -> None:
        _release_solve_slot(token)

    def owner(self, token) -> bool:
        # A local single-process lease only expires when a worker hangs; there
        # is no second instance that could supersede it.
        return True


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

    def _service(self) -> ApiService:
        return ApiService(self.directory, lease=_LocalLease(), deployment="local")

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if not self._local_host():
            return self.send_error(HTTPStatus.FORBIDDEN)
        if path.startswith("/api/"):
            try:
                result = self._service().get(path)
            except NotFound:
                return self.send_error(HTTPStatus.NOT_FOUND)
            except Exception as exc:  # noqa: BLE001 - keep the HTTP shape stable
                status, payload = error_response(exc)
                return self._json(status, payload)
            if result is None:
                return self.send_error(HTTPStatus.NOT_FOUND)
            return self._json(*result)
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
            status, payload = self._service().post(path, request, max_body=limit)
            return self._json(status, payload)
        except Exception as exc:  # noqa: BLE001 - error_response owns the mapping
            status, payload = error_response(exc)
            return self._json(status, payload)
