"""FastAPI adapter compatibility, authorisation and private-file protection."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orarium_engine import auth, cpsat, store

from .factories import make_problem
from .test_parity import make_problem as small_problem

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "coordinator-pass"


def _prepare(tmp_path, monkeypatch, *, production: bool, configured: bool):
    monkeypatch.delenv("ORARIUM_DATABASE_URL", raising=False)
    monkeypatch.setenv("ORARIUM_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ORARIUM_ENVIRONMENT", "production" if production else "development")
    if configured:
        monkeypatch.setenv("ORARIUM_SESSION_SECRET", "test-session-secret")
        monkeypatch.setenv("ORARIUM_COORDINATOR_PASSWORD_HASH", auth.hash_password(PASSWORD))
    else:
        monkeypatch.delenv("ORARIUM_COORDINATOR_PASSWORD_HASH", raising=False)
        monkeypatch.delenv("ORARIUM_COORDINATOR_PASSWORD", raising=False)
        monkeypatch.delenv("ORARIUM_SESSION_SECRET", raising=False)
    store.reset_store()


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app import app
    _prepare(tmp_path, monkeypatch, production=False, configured=False)
    with TestClient(app) as instance:
        yield instance
    store.reset_store()


@pytest.fixture
def protected(tmp_path, monkeypatch):
    from app import app
    _prepare(tmp_path, monkeypatch, production=True, configured=True)
    with TestClient(app, base_url="https://testserver") as instance:
        yield instance
    store.reset_store()


def login(client):
    response = client.post("/api/auth/login", json={"password": PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()["csrf"]


def test_health_and_static_shell_are_available_without_a_session(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["deployment"] == "cloud"
    assert body["storage"] == "sqlite"
    assert body["service"] == "orarium-studio"
    index = client.get("/frontend/")
    assert index.status_code == 200 and "ORARIUM" in index.text
    assert "default-src 'self'" in index.headers["content-security-policy"]
    assert client.get("/").status_code == 200


def test_private_files_are_not_reachable(client):
    for path in ("/orarium_engine/cloud.py", "/datasets/official/bs-cs-it-fall-2026.json",
                 "/.env", "/requirements.txt", "/frontend/%2e%2e/orarium_engine/cloud.py",
                 "/orarium_engine/../.env"):
        response = client.get(path)
        assert response.status_code == 404, path


def test_settings_and_versions_contract(client):
    settings = client.get("/api/settings")
    assert settings.status_code == 200 and settings.json()["mode"] in ("hybrid", "cpsat", "custom")
    saved = client.post("/api/settings", json={"settings": {"cpsatEnabled": False, "customEnabled": True}})
    assert saved.status_code == 200 and saved.json()["mode"] == "custom"
    created = client.post("/api/versions", json={
        "name": "Week 1", "snapshot": {"dataset": {"meta": {"term": "Fall"}}, "schedule": None}})
    assert created.status_code == 201
    listed = client.get("/api/versions").json()["versions"]
    assert listed and listed[0]["name"] == "Week 1"
    snapshot = client.get(f"/api/versions/{created.json()['id']}")
    assert snapshot.json()["dataset"]["meta"]["term"] == "Fall"
    assert client.get("/api/versions/999999").status_code == 404
    assert client.post("/api/versions", json={
        "name": "Bad", "kind": "published",
        "snapshot": {"dataset": {"meta": {}}, "schedule": None}}).status_code == 400


def test_solve_regenerate_and_verification_contract(client):
    problem = make_problem()
    solved = client.post("/api/solve", json={
        "schema": "orarium.solve.request.v1", "problem": problem.to_dict(),
        "options": {"timeLimitSec": 4, "seed": 0, "mode": "custom"}})
    assert solved.status_code == 200, solved.text
    body = solved.json()
    assert body["report"]["status"] == "verified_feasible"
    assert body["report"]["mode"] == "custom"
    assert body["generation"]
    schedule = body["schedule"]

    selected = [[schedule["placements"][0]["offering_id"], 0]]
    regenerated = client.post("/api/regenerate", json={
        "schema": "orarium.regenerate.request.v1", "problem": problem.to_dict(),
        "schedule": schedule, "selected": selected, "locked": [],
        "options": {"timeLimitSec": 4, "seed": 0, "mode": "custom"}})
    assert regenerated.status_code == 200, regenerated.text
    assert regenerated.json()["report"]["verification"]["hard_violations"] == 0

    verified = client.post("/api/verify", json={
        "schema": "orarium.verify.request.v1", "problem": problem.to_dict(), "schedule": schedule})
    assert verified.status_code == 200
    assert verified.json()["verification"]["hard_violations"] == 0

    checked = client.post("/api/check", json={"problem": problem.to_dict(), "schedule": schedule})
    assert checked.status_code == 200 and checked.json()["hard_violations"] == 0

    options = client.post("/api/options", json={
        "problem": problem.to_dict(), "schedule": schedule, "block": selected[0]})
    assert options.status_code == 200 and "cells" in options.json()

    diagnose = client.post("/api/diagnose", json={
        "schema": "orarium.diagnose.request.v1", "problem": problem.to_dict(),
        "schedule": {"problem_id": problem.problem_id, "placements": []}})
    assert diagnose.status_code == 200 and diagnose.json()["missing_blocks"] > 0

    preflight = client.post("/api/preflight", json={"problem": problem.to_dict()})
    assert preflight.status_code == 200 and preflight.json()["status"] != "proven_infeasible"


def test_xlsx_round_trip_and_backup(client):
    sheets = [{"name": "Summary", "rows": [["Measure", "Value"], ["Classes", 11]]}]
    written = client.post("/api/xlsx/write", json={"sheets": sheets})
    assert written.status_code == 200
    read = client.post("/api/xlsx/read", json={"content": written.json()["content"]})
    assert read.status_code == 200
    assert read.json()["sheets"][0]["name"] == "Summary"
    backup = client.get("/api/backup")
    assert backup.status_code == 200 and backup.json()["schema"] == "orarium.backup.v1"


def test_workspace_persists_across_requests_and_rejects_stale_writers(client):
    snapshot = {"dataset": {"meta": {"term": "Fall"}}, "schedule": None}
    initial = client.get("/api/workspace")
    assert initial.status_code == 200
    assert initial.json()["revision"] == 0 and initial.json()["snapshot"] is None

    saved = client.post("/api/workspace", json={
        "expectedRevision": 0, "snapshot": snapshot, "historyName": "Auto · Fall"})
    assert saved.status_code == 200 and saved.json()["revision"] == 1
    assert saved.json()["versionId"] is not None
    assert client.get("/api/workspace").json()["snapshot"] == snapshot

    stale = client.post("/api/workspace", json={
        "expectedRevision": 0,
        "snapshot": {"dataset": {"meta": {"term": "Spring"}}, "schedule": None}})
    assert stale.status_code == 409
    assert stale.json()["status"] == "workspace_conflict"
    assert stale.json()["revision"] == 1
    assert stale.json()["snapshot"] == snapshot


def test_cloud_backup_restore_is_supported_within_the_request_limit(client):
    backup = client.get("/api/backup").json()
    response = client.post("/api/backup", json=backup)
    assert response.status_code == 200
    assert response.json() == {"added": 0, "skipped": 0}


def test_publish_rejects_an_incomplete_snapshot(client):
    dataset = json.loads((ROOT / "frontend" / "data" / "seed.json").read_text(encoding="utf-8"))
    response = client.post("/api/publish", json={
        "name": "Draft", "snapshot": {"dataset": dataset, "schedule": {"sessions": []}}})
    assert response.status_code == 422
    assert response.json()["status"] == "violations"


def test_production_fails_closed_without_credentials(tmp_path, monkeypatch):
    from app import app
    _prepare(tmp_path, monkeypatch, production=True, configured=False)
    with TestClient(app, base_url="https://testserver") as client:
        assert client.get("/api/auth/status").json()["configured"] is False
        assert client.get("/api/versions").status_code == 503
        assert client.post("/api/auth/login", json={"password": "anything"}).status_code == 503
    store.reset_store()


def test_authentication_csrf_and_private_api(protected):
    status = protected.get("/api/auth/status").json()
    assert status["required"] is True and status["authenticated"] is False
    assert protected.get("/api/versions").status_code == 401
    assert protected.post("/api/solve", json={}).status_code == 401

    assert protected.post("/api/auth/login", json={"password": "wrong"}).status_code == 401
    csrf = login(protected)
    assert protected.get("/api/versions").status_code == 200

    no_csrf = protected.post("/api/versions", json={
        "name": "Blocked", "snapshot": {"dataset": {"meta": {}}, "schedule": None}})
    assert no_csrf.status_code == 403
    allowed = protected.post("/api/versions", headers={"X-Orarium-CSRF": csrf}, json={
        "name": "Allowed", "snapshot": {"dataset": {"meta": {}}, "schedule": None}})
    assert allowed.status_code == 201
    assert protected.post("/api/auth/logout", headers={"X-Orarium-CSRF": csrf}).status_code == 200
    assert protected.get("/api/versions").status_code == 401


def test_cross_origin_requests_are_refused(protected):
    response = protected.post("/api/auth/login", headers={"Origin": "https://evil.example"},
                              json={"password": PASSWORD})
    assert response.status_code == 403
    allowed = protected.post("/api/auth/login", headers={"Origin": "https://testserver"},
                             json={"password": PASSWORD})
    assert allowed.status_code == 200
    csrf = allowed.json()["csrf"]
    refused_logout = protected.post("/api/auth/logout",
                                    headers={"Origin": "https://evil.example",
                                             "X-Orarium-CSRF": csrf})
    assert refused_logout.status_code == 403


def test_health_stays_public_but_does_not_leak_a_session(protected):
    body = protected.get("/api/health")
    assert body.status_code == 200
    assert body.json()["deployment"] == "cloud"
    assert "settings" in body.json()  # solver configuration, not teacher data


def test_duplicate_solve_is_refused_while_the_lease_is_held(client, monkeypatch):
    held = store.get_store().acquire_lease("solve", "held-by-another-instance", 120)
    assert held is True
    try:
        response = client.post("/api/solve", json={
            "schema": "orarium.solve.request.v1", "problem": small_problem().to_dict(),
            "options": {"timeLimitSec": 4, "seed": 0, "mode": "custom"}})
        assert response.status_code == 503
        assert "already running" in response.json()["error"]
    finally:
        store.get_store().release_lease("solve", "held-by-another-instance")


def test_cloud_request_size_limit_is_enforced(client, monkeypatch):
    from orarium_engine import cloud
    monkeypatch.setattr(cloud, "CLOUD_MAX_BODY", 200)
    response = client.post("/api/settings", json={"settings": {"note": "x" * 400}})
    assert response.status_code == 400
    assert "MB" in response.json()["error"] or "exceed" in response.json()["error"]


@pytest.mark.skipif(not cpsat.available(), reason="ortools extra not installed")
def test_cp_sat_mode_is_usable_from_the_cloud_adapter(client):
    problem = make_problem()
    response = client.post("/api/solve", json={
        "schema": "orarium.solve.request.v1", "problem": problem.to_dict(),
        "options": {"timeLimitSec": 4, "seed": 0, "mode": "cpsat", "profile": "cloud"}})
    assert response.status_code == 200, response.text
    assert response.json()["report"]["mode"] == "cpsat"
    assert response.json()["report"]["verification"]["hard_violations"] == 0


def test_unknown_api_route_is_json_404(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json()["status"] == "not_found"
    response = client.post("/api/does-not-exist", json={})
    assert response.status_code == 404


def test_database_outage_fails_closed(client, monkeypatch):
    from orarium_engine import auth
    from orarium_engine.store import StorageError

    def outage(*_args, **_kwargs):
        raise StorageError("database down")

    monkeypatch.setattr(auth.AuthService, "authorise", outage)
    response = client.get("/api/versions")
    assert response.status_code == 503
    assert response.json()["status"] == "storage_unavailable"


def test_backup_compaction_drops_automatic_snapshots_first():
    from orarium_engine.api_core import _compact_backup
    backup = {
        "schema": "orarium.backup.v1",
        "settings": {"mode": "hybrid"},
        "versions": [
            {"name": "Keep", "created": "2026-01-01", "kind": "manual", "semester": "",
             "snapshot": {"dataset": {"x": "y" * 200}, "schedule": None}},
            {"name": "Auto", "created": "2026-01-02", "kind": "auto", "semester": "",
             "snapshot": {"dataset": {"x": "z" * 200}, "schedule": None}},
        ],
    }
    compact = _compact_backup(backup, 500)
    assert compact["truncated"] is True
    assert [entry["kind"] for entry in compact["versions"]] == ["manual"]
