"""Storage backends: SQLite CRUD, database leases, sessions and rate limits.

PostgreSQL is exercised only when ``ORARIUM_TEST_DATABASE_URL`` points at a
throwaway database; without it those cases skip, so the local suite never
needs a server.
"""

import json
import os
import time

import pytest

from orarium_engine import store
from orarium_engine.store import PostgresStore, SqliteStore


@pytest.fixture
def sqlite(tmp_path, monkeypatch):
    monkeypatch.delenv("ORARIUM_DATABASE_URL", raising=False)
    monkeypatch.setenv("ORARIUM_DATA_DIR", str(tmp_path / "data"))
    store.reset_store()
    instance = SqliteStore(tmp_path / "data" / "history.sqlite3")
    instance.initialize()
    instance.initialize()  # migrations must be idempotent
    yield instance
    store.reset_store()


def snapshot(term="Fall"):
    return {"dataset": {"meta": {"term": term}, "teachers": []}, "schedule": None}


def test_sqlite_versions_round_trip_and_backup(sqlite):
    version_id = sqlite.save_version("Week 1", snapshot(), "manual")
    assert version_id > 0
    assert sqlite.get_version(version_id)["dataset"]["meta"]["term"] == "Fall"
    assert sqlite.list_versions()[0]["kind"] == "manual"
    backup = sqlite.all_versions()
    assert backup[0]["snapshot"]["dataset"]["meta"]["term"] == "Fall"


def test_automatic_snapshots_are_deduplicated_and_capped(sqlite):
    first = sqlite.save_version("Auto", {"dataset": {"n": 1}}, "auto")
    assert sqlite.save_version("Auto", {"dataset": {"n": 1}}, "auto") == first
    for number in range(store.AUTO_KEEP + 5):
        sqlite.save_version("Auto", {"dataset": {"n": number + 10}}, "auto")
    auto = [v for v in sqlite.list_versions() if v["kind"] == "auto"]
    assert len(auto) == store.AUTO_KEEP


def test_backup_insert_is_idempotent(sqlite):
    entry = ("Fall", "2026-01-01T00:00:00", json.dumps(snapshot(), sort_keys=True), "manual", "Fall")
    assert sqlite.insert_versions([entry]) == (1, 0)
    assert sqlite.insert_versions([entry]) == (0, 1)


def test_workspace_is_durable_and_rejects_stale_writers(sqlite):
    first = sqlite.save_workspace(snapshot(), 0, "Auto · Fall")
    assert first["revision"] == 1
    assert first["versionId"] is not None
    assert sqlite.get_workspace()["snapshot"]["dataset"]["meta"]["term"] == "Fall"

    with pytest.raises(store.WorkspaceConflict) as conflict:
        sqlite.save_workspace(snapshot("Spring"), 0)
    assert conflict.value.revision == 1
    assert conflict.value.snapshot["dataset"]["meta"]["term"] == "Fall"

    updated = sqlite.save_workspace(snapshot("Spring"), 1)
    assert updated["revision"] == 2
    assert sqlite.get_workspace()["snapshot"]["dataset"]["meta"]["term"] == "Spring"


def test_settings_are_stored_as_one_json_document(sqlite):
    assert sqlite.get_setting("solver") is None
    sqlite.set_setting({"mode": "hybrid"}, "solver")
    assert sqlite.get_setting("solver") == {"mode": "hybrid"}


def test_lease_is_exclusive_and_release_is_token_checked(sqlite):
    assert sqlite.acquire_lease("solve", "first", 60) is True
    assert sqlite.acquire_lease("solve", "second", 60) is False
    sqlite.release_lease("solve", "second")  # a late worker cannot free it
    assert sqlite.lease("solve")["token"] == "first"
    sqlite.release_lease("solve", "first")
    assert sqlite.acquire_lease("solve", "second", 60) is True


def test_expired_lease_is_recovered(sqlite):
    assert sqlite.acquire_lease("solve", "stale", 0.05) is True
    time.sleep(0.08)
    assert sqlite.acquire_lease("solve", "fresh", 60) is True
    assert sqlite.lease("solve")["token"] == "fresh"


def test_lease_ownership_detects_a_superseded_worker(sqlite):
    assert sqlite.acquire_lease("solve", "old-worker", 0.05) is True
    time.sleep(0.08)
    assert sqlite.acquire_lease("solve", "new-worker", 60) is True
    old = sqlite.lease("solve")
    assert old["token"] == "new-worker"
    # The database lease (used by the cloud adapter) reports the new owner, so
    # the old worker knows it must not return its stale result.
    assert sqlite.acquire_lease("solve", "old-worker", 60) is False


def test_sessions_expire_and_can_be_deleted(sqlite):
    sqlite.put_session("hash", "csrf", time.time() + 60, "test")
    assert sqlite.get_session("hash")["csrf"] == "csrf"
    sqlite.put_session("old", "csrf", time.time() - 1, "test")
    assert sqlite.get_session("old") is None
    sqlite.delete_session("hash")
    assert sqlite.get_session("hash") is None


def test_rate_limit_window_counts_and_blocks(sqlite):
    allowed, count = sqlite.hit("login:ip", 60, 2)
    assert allowed and count == 1
    allowed, count = sqlite.hit("login:ip", 60, 2)
    assert allowed and count == 2
    allowed, count = sqlite.hit("login:ip", 60, 2)
    assert not allowed and count == 3


def test_backend_selection_uses_the_database_url(monkeypatch):
    monkeypatch.delenv("ORARIUM_DATABASE_URL", raising=False)
    assert store.backend_name() == "sqlite"
    monkeypatch.setenv("ORARIUM_DATABASE_URL", "postgresql://user:pw@host/db")
    assert store.backend_name() == "postgres"


@pytest.mark.skipif(not os.environ.get("ORARIUM_TEST_DATABASE_URL", "").startswith("postgres"),
                    reason="set ORARIUM_TEST_DATABASE_URL to run PostgreSQL tests")
def test_postgres_backend_round_trip_and_lease(tmp_path, monkeypatch):
    monkeypatch.setenv("ORARIUM_DATABASE_URL",
                       __import__("os").environ["ORARIUM_TEST_DATABASE_URL"])
    postgres = PostgresStore()
    postgres.initialize()
    name = f"pytest-{int(time.time() * 1000)}"
    version_id = postgres.save_version(name, snapshot("Postgres"))
    assert postgres.get_version(version_id)["dataset"]["meta"]["term"] == "Postgres"
    postgres.set_setting({"mode": "custom"})
    assert postgres.get_setting() == {"mode": "custom"}
    current_workspace = postgres.get_workspace()
    expected_revision = current_workspace["revision"] if current_workspace else 0
    workspace = postgres.save_workspace(snapshot("Postgres"), expected_revision, f"Auto · {name}")
    assert workspace["revision"] == expected_revision + 1
    assert postgres.get_workspace()["snapshot"]["dataset"]["meta"]["term"] == "Postgres"
    with pytest.raises(store.WorkspaceConflict):
        postgres.save_workspace(snapshot("Other"), expected_revision)
    assert postgres.acquire_lease(f"lease-{name}", "a", 60) is True
    assert postgres.acquire_lease(f"lease-{name}", "b", 60) is False
    postgres.release_lease(f"lease-{name}", "a")
    assert postgres.acquire_lease(f"lease-{name}", "b", 60) is True
    postgres.release_lease(f"lease-{name}", "b")
