"""Single-coordinator authentication for the cloud deployment.

The local Studio is a trusted single-user tool, so authentication is off when
no coordinator credentials are configured and the app is not in production.
The Vercel deployment is *not* trusted: production refuses every protected
request until a coordinator password hash and a session secret are present.

Passwords use :func:`hashlib.scrypt` (standard library, memory-hard). Sessions
are random tokens stored (hashed) in the database, delivered in an HttpOnly
cookie, and paired with a per-session CSRF token. All of this is framework-free
so the local HTTP server can use the same code if an operator opts in.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass

from . import store

SESSION_COOKIE = "orarium_session"
CSRF_HEADER = "x-orarium-csrf"
SESSION_SECONDS = 12 * 60 * 60
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_LIMIT = 10
EXPENSIVE_WINDOW_SECONDS = 10 * 60
EXPENSIVE_LIMIT = 40

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1


def is_production() -> bool:
    environment = os.environ.get("ORARIUM_ENVIRONMENT", "").strip().lower()
    vercel = os.environ.get("VERCEL_ENV", "").strip().lower()
    return environment in {"production", "prod"} or vercel == "production"


def _secret(name: str) -> str:
    return os.environ.get(name, "").strip()


def password_hash() -> str:
    """The configured hash, or a hash derived from the development password."""
    configured = _secret("ORARIUM_COORDINATOR_PASSWORD_HASH")
    if configured:
        return configured
    plain = _secret("ORARIUM_COORDINATOR_PASSWORD")
    if plain:
        return hash_password(plain)
    return ""


def session_secret() -> str:
    return _secret("ORARIUM_SESSION_SECRET") or _secret("ORARIUM_COORDINATOR_PASSWORD")


def auth_configured() -> bool:
    return bool(password_hash() and session_secret())


def auth_required() -> bool:
    """Authentication is required when configured, and in production always."""
    return is_production() or auth_configured()


def production_ready() -> bool:
    return not is_production() or auth_configured()


def hash_password(password: str, *, salt: bytes | None = None,
                  n: int = _SCRYPT_N, r: int = _SCRYPT_R, p: int = _SCRYPT_P) -> str:
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("The coordinator password must be at least 8 characters.")
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)
    return "$".join(("scrypt", str(n), str(r), str(p),
                     base64.b64encode(salt).decode("ascii"),
                     base64.b64encode(digest).decode("ascii")))


def verify_password(password: str, encoded: str) -> bool:
    if not isinstance(password, str) or not isinstance(encoded, str):
        return False
    parts = encoded.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.b64decode(parts[4], validate=True)
        expected = base64.b64decode(parts[5], validate=True)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p,
                                dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _sign(token: str) -> str:
    secret = session_secret()
    if not secret:
        return ""
    return hmac.new(secret.encode("utf-8"), token.encode("utf-8"), hashlib.sha256).hexdigest()


@dataclass
class Session:
    token: str
    csrf: str
    expires: float
    label: str = ""

    @property
    def cookie_value(self) -> str:
        signature = _sign(self.token)
        return f"{self.token}.{signature}" if signature else self.token


class AuthService:
    def __init__(self, backend=None):
        self.backend = backend or store.get_store()

    # -- sessions ---------------------------------------------------------
    def login(self, password: str, *, client: str = "unknown") -> tuple[Session | None, str]:
        allowed, count = self.backend.hit(f"login:{client}", LOGIN_WINDOW_SECONDS, LOGIN_LIMIT)
        if not allowed:
            return None, f"Too many login attempts ({count}). Try again later."
        encoded = password_hash()
        if not encoded or not session_secret():
            return None, "Coordinator authentication is not configured."
        if not verify_password(password, encoded):
            return None, "Incorrect coordinator password."
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24)
        expires = time.time() + SESSION_SECONDS
        self.backend.put_session(_token_hash(token), csrf, expires, label=client)
        return Session(token=token, csrf=csrf, expires=expires), ""

    def session_from_cookie(self, cookie: str | None) -> Session | None:
        if not cookie:
            return None
        if "." not in cookie:
            return None
        token, signature = cookie.rsplit(".", 1)
        expected = _sign(token)
        if not expected or not hmac.compare_digest(signature, expected):
            return None
        row = self.backend.get_session(_token_hash(token))
        if row is None:
            return None
        return Session(token=token, csrf=row["csrf"], expires=row["expires"],
                       label=row.get("label", ""))

    def logout(self, session: Session | None) -> None:
        if session is not None:
            self.backend.delete_session(_token_hash(session.token))

    # -- requests ---------------------------------------------------------
    def authorise(self, cookie: str | None, csrf_header: str | None,
                  *, method: str, expensive: bool, client: str = "unknown") -> tuple[bool, str, int]:
        """Return ``(allowed, message, http_status)`` for one API request."""
        if not production_ready():
            return False, ("Coordinator authentication is not configured. "
                           "Set ORARIUM_COORDINATOR_PASSWORD_HASH and ORARIUM_SESSION_SECRET."), 503
        if not auth_required():
            return True, "", 200
        session = self.session_from_cookie(cookie)
        if session is None:
            return False, "Sign in to continue.", 401
        if method.upper() not in {"GET", "HEAD", "OPTIONS"} and (
                not csrf_header or not hmac.compare_digest(csrf_header, session.csrf)):
            return False, "The security token is missing or expired. Reload and sign in again.", 403
        if expensive:
            allowed, count = self.backend.hit(
                f"cost:{_token_hash(session.token)}", EXPENSIVE_WINDOW_SECONDS, EXPENSIVE_LIMIT)
            if not allowed:
                return False, ("Too many generation or file requests. "
                               f"Wait a few minutes and try again ({count})."), 429
        return True, "", 200