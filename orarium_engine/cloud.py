"""Authenticated FastAPI adapter for Vercel.

Vercel runs this module as a single function (see ``app.py``) and routes every
request to it. It shares all request logic with the local HTTP adapter through
:mod:`orarium_engine.api_core`, and adds the cloud-only concerns:

* coordinator authentication and CSRF protection;
* database-backed generation leases (one solve across instances);
* PostgreSQL (Neon) or SQLite storage selected by ``ORARIUM_DATABASE_URL``;
* strict request-size limits and security headers;
* safe error responses that never expose stack traces or private files.

Static Studio files are served only from ``frontend/``. Datasets, backups,
source code and reports are never mounted.
"""

from __future__ import annotations

import json
import os
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import api_core, auth, store
from .api_core import ApiService, NotFound, StoreLease, error_response

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
# Vercel accepts up to 4.5 MB for a normal function request/response; keep a
# margin so the platform rejection is never reached with a valid JSON body.
CLOUD_MAX_BODY = 4 * 1024 * 1024
MAX_JSON = 256 * 1024
EXPENSIVE_ROUTES = {"/api/solve", "/api/regenerate", "/api/xlsx/read",
                    "/api/xlsx/write", "/api/backup"}
PUBLIC_ROUTES = {"/api/health"}


def _service() -> ApiService:
    return ApiService(ROOT, lease=StoreLease(), deployment="cloud",
                      max_backup_bytes=3_500_000)


def _client(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("content-type", "").lower()


def _same_origin(request: Request) -> bool:
    """Reject a browser request sent by another site (defence in depth)."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    return urlsplit(origin).netloc == request.headers.get("host", "")


def _storage_ready() -> bool:
    """On a real Vercel deployment, refuse ephemeral SQLite storage."""
    if not (os.environ.get("VERCEL") or os.environ.get("ORARIUM_REQUIRE_POSTGRES") == "1"):
        return True
    return store.backend_name() == "postgres"


async def _body(request: Request, limit: int) -> dict:
    declared = request.headers.get("content-length")
    if declared is not None and int(declared) > limit:
        raise ValueError(f"Request body must not exceed {limit // 1024 // 1024} MB on this deployment.")
    raw = await request.body()
    if not raw:
        raise ValueError("A JSON object is required.")
    if len(raw) > limit:
        raise ValueError(f"Request body must not exceed {limit // 1024 // 1024} MB on this deployment.")
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise TypeError("Request must be a JSON object.")
    return payload


def _json(payload, status: int = 200, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(payload, status_code=status, headers=headers)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Storage is initialized lazily by API/auth handlers. Static Studio assets
    # should not wait for a Neon connection during a cold start, and a missing
    # database must not take the process down before health/auth can report it.
    yield


app = FastAPI(title="Orarium", docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; "
        "base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
    if auth.is_production():
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(NotFound)
async def not_found(_request: Request, _exc: NotFound):
    return _json({"error": "Not found.", "status": "not_found"}, 404)


@app.exception_handler(Exception)
async def unhandled(_request: Request, exc: Exception):
    traceback.print_exc()
    return _json({"error": "The request could not be completed.", "status": "solver_failure"}, 500)


# --------------------------------------------------------------------------
# Authentication
# --------------------------------------------------------------------------
@app.get("/api/auth/status")
async def auth_status(request: Request):
    cookie = request.cookies.get(auth.SESSION_COOKIE)
    # The initial Studio request has no cookie. Avoid opening Neon just to
    # answer the unauthenticated state; login and cookie-bearing checks still
    # use the database-backed session store below.
    if not cookie:
        return {
            "required": auth.auth_required(),
            "configured": auth.auth_configured(),
            "authenticated": False,
            "csrf": None,
            "deployment": "cloud",
        }
    try:
        service = auth.AuthService()
        session = service.session_from_cookie(cookie)
    except Exception as exc:  # noqa: BLE001 - storage outage fails closed
        code, payload = error_response(exc)
        return _json(payload, code)
    return {
        "required": auth.auth_required(),
        "configured": auth.auth_configured(),
        "authenticated": session is not None,
        "csrf": session.csrf if session is not None else None,
        "deployment": "cloud",
    }


@app.post("/api/auth/login")
async def auth_login(request: Request):
    if not _same_origin(request):
        return _json({"error": "Cross-origin requests are not allowed.", "status": "unauthorised"}, 403)
    if not _storage_ready():
        return _json({"error": "Set ORARIUM_DATABASE_URL before signing in.", "status": "storage_unavailable"}, 503)
    try:
        payload = await _body(request, MAX_JSON)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        return _json({"error": f"Invalid request: {exc}", "status": "invalid_input"}, 400)
    password = payload.get("password")
    if not isinstance(password, str) or not password:
        return _json({"error": "Enter the coordinator password.", "status": "unauthorised"}, 400)
    try:
        session, message = auth.AuthService().login(password, client=_client(request))
    except Exception as exc:  # noqa: BLE001 - storage outage fails closed
        code, payload = error_response(exc)
        return _json(payload, code)
    if session is None:
        status = 429 if "Too many" in message else (503 if "not configured" in message else 401)
        return _json({"error": message, "status": "unauthorised"}, status)
    response = _json({"ok": True, "csrf": session.csrf, "expires": session.expires})
    response.set_cookie(
        auth.SESSION_COOKIE, session.cookie_value, max_age=auth.SESSION_SECONDS,
        httponly=True, secure=auth.is_production(), samesite="lax", path="/")
    return response


@app.post("/api/auth/logout")
async def auth_logout(request: Request):
    if not _same_origin(request):
        return _json({"error": "Cross-origin requests are not allowed.", "status": "unauthorised"}, 403)
    if not _storage_ready():
        return _json({"error": "Set ORARIUM_DATABASE_URL before signing out.", "status": "storage_unavailable"}, 503)
    service = auth.AuthService()
    session = service.session_from_cookie(request.cookies.get(auth.SESSION_COOKIE))
    allowed, message, status = service.authorise(
        request.cookies.get(auth.SESSION_COOKIE), request.headers.get(auth.CSRF_HEADER),
        method="POST", expensive=False, client=_client(request))
    if not allowed:
        return _json({"error": message, "status": "unauthorised"}, status)
    service.logout(session)
    response = _json({"ok": True})
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return response


# --------------------------------------------------------------------------
# API (same routes and payloads as the local server)
# --------------------------------------------------------------------------
async def _dispatch(request: Request, path: str):
    if not _same_origin(request):
        return _json({"error": "Cross-origin requests are not allowed.", "status": "unauthorised"}, 403)
    if not _storage_ready():
        return _json({"error": "Set ORARIUM_DATABASE_URL to the Neon PostgreSQL connection "
                               "string; the serverless filesystem cannot hold timetable data.",
                      "status": "storage_unavailable"}, 503)
    if path in PUBLIC_ROUTES:
        try:
            return _json(api_core.ApiService(ROOT, lease=StoreLease(),
                                             deployment="cloud").health())
        except Exception:  # noqa: BLE001 - health must always answer
            traceback.print_exc()
            return _json({"status": "degraded", "service": "orarium-studio",
                          "deployment": "cloud"}, 200)

    try:
        allowed, message, status = auth.AuthService().authorise(
            request.cookies.get(auth.SESSION_COOKIE),
            request.headers.get(auth.CSRF_HEADER),
            method=request.method, expensive=path in EXPENSIVE_ROUTES,
            client=_client(request))
    except Exception as exc:  # noqa: BLE001 - storage outage must fail closed
        code, payload = error_response(exc)
        return _json(payload, code)
    if not allowed:
        return _json({"error": message,
                      "status": "unauthorised" if status in (401, 403) else
                                "rate_limited" if status == 429 else "solver_unavailable"},
                     status)

    try:
        if request.method == "GET":
            result = _service().get(path)
            if result is None:
                raise NotFound("Unknown API route.")
            code, payload = result
        else:
            if not _wants_json(request):
                return _json({"error": "Expected JSON."}, 415)
            body = await _body(request, CLOUD_MAX_BODY)
            code, payload = _service().post(path, body, max_body=CLOUD_MAX_BODY)
        return _json(payload, code)
    except NotFound:
        return _json({"error": "Not found.", "status": "not_found"}, 404)
    except Exception as exc:  # noqa: BLE001 - error_response owns the mapping
        code, payload = error_response(exc)
        return _json(payload, code)


@app.get("/api/{path:path}")
async def api_get(path: str, request: Request):
    return await _dispatch(request, "/api/" + path)


@app.post("/api/{path:path}")
async def api_post(path: str, request: Request):
    return await _dispatch(request, "/api/" + path)


@app.head("/api/{path:path}")
async def api_head(path: str, request: Request):
    return await _dispatch(request, "/api/" + path)


# --------------------------------------------------------------------------
# Static Studio shell
# --------------------------------------------------------------------------
@app.get("/")
async def root():
    return RedirectResponse("/frontend/")


app.mount("/frontend", StaticFiles(directory=FRONTEND, html=True), name="frontend")
