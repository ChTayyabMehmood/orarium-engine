"""Coordinator authentication: hashing, sessions, CSRF and fail-closed rules."""

import time

import pytest

from orarium_engine import auth
from orarium_engine.store import SqliteStore


@pytest.fixture
def store(tmp_path):
    instance = SqliteStore(tmp_path / "auth.sqlite3")
    instance.initialize()
    return instance


@pytest.fixture
def configured(monkeypatch, tmp_path):
    monkeypatch.delenv("ORARIUM_DATABASE_URL", raising=False)
    monkeypatch.setenv("ORARIUM_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ORARIUM_ENVIRONMENT", "production")
    monkeypatch.setenv("ORARIUM_SESSION_SECRET", "test-session-secret")
    monkeypatch.setenv("ORARIUM_COORDINATOR_PASSWORD_HASH", auth.hash_password("coordinator-pass"))
    return auth


def test_password_hash_round_trip_and_rejects_a_wrong_password():
    encoded = auth.hash_password("a long password")
    assert encoded.startswith("scrypt$")
    assert auth.verify_password("a long password", encoded) is True
    assert auth.verify_password("wrong password", encoded) is False
    assert auth.verify_password("a long password", "not-a-hash") is False
    with pytest.raises(ValueError):
        auth.hash_password("short")


def test_short_password_is_refused():
    with pytest.raises(ValueError):
        auth.hash_password("short")


def test_development_without_credentials_keeps_the_local_workflow(monkeypatch, store):
    monkeypatch.delenv("ORARIUM_DATABASE_URL", raising=False)
    monkeypatch.setenv("ORARIUM_ENVIRONMENT", "development")
    monkeypatch.delenv("ORARIUM_COORDINATOR_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("ORARIUM_COORDINATOR_PASSWORD", raising=False)
    service = auth.AuthService(store)
    allowed, _message, status = service.authorise(None, None, method="POST", expensive=True)
    assert allowed and status == 200


def test_production_without_credentials_fails_closed(monkeypatch, store):
    monkeypatch.setenv("ORARIUM_ENVIRONMENT", "production")
    monkeypatch.delenv("ORARIUM_COORDINATOR_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("ORARIUM_COORDINATOR_PASSWORD", raising=False)
    monkeypatch.delenv("ORARIUM_SESSION_SECRET", raising=False)
    service = auth.AuthService(store)
    allowed, message, status = service.authorise(None, None, method="GET", expensive=False)
    assert not allowed and status == 503
    assert "not configured" in message
    session, message = service.login("anything")
    assert session is None and "not configured" in message


def test_login_session_cookie_and_csrf(configured, store):
    service = configured.AuthService(store)
    session, message = service.login("coordinator-pass", client="1.2.3.4")
    assert session is not None and message == ""
    cookie = session.cookie_value
    loaded = service.session_from_cookie(cookie)
    assert loaded is not None and loaded.csrf == session.csrf
    # A tampered cookie is rejected.
    assert service.session_from_cookie(cookie + "x") is None
    # GET is allowed; POST requires the CSRF token.
    allowed, _message, status = service.authorise(cookie, None, method="GET", expensive=False)
    assert allowed and status == 200
    allowed, message, status = service.authorise(cookie, "wrong", method="POST", expensive=False)
    assert not allowed and status == 403
    allowed, _message, status = service.authorise(cookie, session.csrf, method="POST", expensive=False)
    assert allowed and status == 200


def test_wrong_password_is_rejected_and_counted(configured, store):
    service = configured.AuthService(store)
    for _ in range(configured.LOGIN_LIMIT):
        session, message = service.login("wrong", client="9.9.9.9")
        assert session is None and "Incorrect" in message
    session, message = service.login("coordinator-pass", client="9.9.9.9")
    assert session is None and "Too many" in message


def test_expired_session_is_not_accepted(configured, store):
    service = configured.AuthService(store)
    session, _ = service.login("coordinator-pass", client="10.0.0.1")
    store.put_session(auth._token_hash(session.token), session.csrf, time.time() - 1)
    assert service.session_from_cookie(session.cookie_value) is None


def test_logout_deletes_the_session(configured, store):
    service = configured.AuthService(store)
    session, _ = service.login("coordinator-pass", client="10.0.0.2")
    service.logout(session)
    assert service.session_from_cookie(session.cookie_value) is None


def test_expensive_requests_are_rate_limited(configured, store):
    service = configured.AuthService(store)
    session, _ = service.login("coordinator-pass", client="10.0.0.3")
    for _ in range(configured.EXPENSIVE_LIMIT):
        allowed, _message, status = service.authorise(
            session.cookie_value, session.csrf, method="POST", expensive=True)
        assert allowed
    allowed, _message, status = service.authorise(
        session.cookie_value, session.csrf, method="POST", expensive=True)
    assert not allowed and status == 429