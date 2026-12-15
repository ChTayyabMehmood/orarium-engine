"""Persistent storage for versions, settings, sessions, leases and rate limits.

Two backends share one small interface:

* **SQLite** (the default) keeps the existing local deployment exactly as it
  was: the same ``history.sqlite3`` file under ``ORARIUM_DATA_DIR`` (or
  ``XDG_DATA_HOME``). Nothing about the local workflow changes.
* **PostgreSQL** (Neon) is selected by setting ``ORARIUM_DATABASE_URL``. It is
  used on Vercel, where the function filesystem is ephemeral.

Only the standard library is needed for SQLite. PostgreSQL support uses
``psycopg`` and is imported lazily, so a local SQLite install never needs it.

The module also owns the cloud generation lease, session store and a small
fixed-window rate limiter; all three are database-backed so they work across
the many short-lived instances a serverless platform creates.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = "orarium.store.v1"

VERSION_KINDS = ("manual", "auto", "published")
AUTO_KEEP = 40


class StorageError(RuntimeError):
    """A storage backend could not complete an operation."""


class WorkspaceConflict(RuntimeError):
    """A caller tried to overwrite a newer working snapshot."""

    def __init__(self, revision: int, snapshot: dict | None, updated: Any = None):
        super().__init__("The working timetable changed on another device.")
        self.revision = revision
        self.snapshot = snapshot
        self.updated = updated


# --------------------------------------------------------------------------
# Backend selection
# --------------------------------------------------------------------------
def database_url() -> str:
    return os.environ.get("ORARIUM_DATABASE_URL", "").strip()


def backend_name() -> str:
    url = database_url()
    if url.startswith(("postgres://", "postgresql://")):
        return "postgres"
    return "sqlite"


def is_postgres() -> bool:
    return backend_name() == "postgres"


def sqlite_path() -> Path:
    if local := os.environ.get("ORARIUM_DATA_DIR"):
        return Path(local) / "history.sqlite3"
    root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / "orarium" / "history.sqlite3"


# --------------------------------------------------------------------------
# SQLite backend
# --------------------------------------------------------------------------
class SqliteStore:
    backend = "sqlite"

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else sqlite_path()

    def connect(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.path, timeout=15)
            db.row_factory = sqlite3.Row
            return db
        except (sqlite3.Error, OSError) as exc:
            raise StorageError(f"SQLite storage is unavailable: {exc}") from exc

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        db = self.connect()
        try:
            try:
                with db:
                    yield db
            except sqlite3.Error as exc:
                raise StorageError(f"SQLite storage error: {exc}") from exc
        finally:
            db.close()

    def initialize(self) -> None:
        with self.transaction() as db:
            self._create_tables(db)

    @staticmethod
    def _create_tables(db: sqlite3.Connection) -> None:
        db.execute(
            "CREATE TABLE IF NOT EXISTS versions (id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
            "created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, payload TEXT NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'manual', semester TEXT NOT NULL DEFAULT '')")
        columns = {row[1] for row in db.execute("PRAGMA table_info(versions)")}
        for column, default in (("kind", "manual"), ("semester", "")):
            if column not in columns:
                db.execute(f"ALTER TABLE versions ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")
        db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, "
                   "updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        db.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, csrf TEXT NOT NULL, "
                   "label TEXT NOT NULL DEFAULT '', created REAL NOT NULL, expires REAL NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS leases (name TEXT PRIMARY KEY, token TEXT NOT NULL, "
                   "created REAL NOT NULL, expires REAL NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS rate_limits (key TEXT PRIMARY KEY, window_start INTEGER NOT NULL, "
                   "count INTEGER NOT NULL)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS workspace (id INTEGER PRIMARY KEY CHECK (id = 1), "
            "revision INTEGER NOT NULL, updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            "payload TEXT NOT NULL)")

    # -- versions -----------------------------------------------------------
    def save_version(self, name: str, payload: dict, kind: str = "manual") -> int:
        name, semester, text = check_version(name, payload, kind)
        with self.transaction() as db:
            return self._insert_version(db, name, semester, text, kind)

    @staticmethod
    def _insert_version(db: sqlite3.Connection, name: str, semester: str,
                        text: str, kind: str) -> int:
        if kind == "auto":
            latest = db.execute("SELECT id, payload FROM versions ORDER BY id DESC LIMIT 1").fetchone()
            if latest and latest[1] == text:
                return int(latest[0])
        cursor = db.execute(
            "INSERT INTO versions(name, payload, kind, semester) VALUES (?, ?, ?, ?)",
            (name, text, kind, semester))
        if kind == "auto":
            db.execute(
                "DELETE FROM versions WHERE kind = 'auto' AND id NOT IN "
                "(SELECT id FROM versions WHERE kind = 'auto' ORDER BY id DESC LIMIT ?)", (AUTO_KEEP,))
        return int(cursor.lastrowid)

    def list_versions(self) -> list[dict]:
        with self.transaction() as db:
            rows = db.execute("SELECT id, name, created, kind, semester FROM versions ORDER BY id DESC").fetchall()
        return [dict(row) for row in rows]

    def get_version(self, version_id: int) -> dict | None:
        with self.transaction() as db:
            row = db.execute("SELECT payload FROM versions WHERE id = ?", (version_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def all_versions(self) -> list[dict]:
        with self.transaction() as db:
            rows = db.execute(
                "SELECT name, created, kind, semester, payload FROM versions ORDER BY id").fetchall()
        return [{"name": r[0], "created": r[1], "kind": r[2], "semester": r[3],
                 "snapshot": json.loads(r[4])} for r in rows]

    def insert_versions(self, entries: list[dict]) -> tuple[int, int]:
        added = 0
        with self.transaction() as db:
            for name, created, text, kind, semester in entries:
                exists = db.execute(
                    "SELECT 1 FROM versions WHERE name = ? AND created = ? AND payload = ? AND kind = ?",
                    (name, created, text, kind)).fetchone()
                if exists:
                    continue
                db.execute("INSERT INTO versions(name, created, payload, kind, semester) VALUES (?, ?, ?, ?, ?)",
                           (name, created, text, kind, semester))
                added += 1
        return added, len(entries) - added

    # -- working workspace -------------------------------------------------
    def get_workspace(self) -> dict | None:
        with self.transaction() as db:
            row = db.execute(
                "SELECT revision, updated, payload FROM workspace WHERE id = 1").fetchone()
        if row is None:
            return None
        return {
            "revision": int(row[0]),
            "updated": str(row[1]),
            "snapshot": json.loads(row[2]),
        }

    def save_workspace(self, payload: dict, expected_revision: int,
                       history_name: str | None = None) -> dict:
        semester, text = check_snapshot(payload)
        history = None
        if history_name is not None:
            name, semester, text = check_version(history_name, payload, "auto")
            history = (name, semester, text)
        with self.transaction() as db:
            # A deferred SQLite transaction could let two browser tabs read
            # revision N before either writes. Lock the single workspace row
            # before the compare-and-swap check.
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT revision, updated, payload FROM workspace WHERE id = 1").fetchone()
            current = int(row[0]) if row else 0
            if expected_revision != current:
                raise WorkspaceConflict(
                    current, json.loads(row[2]) if row else None,
                    str(row[1]) if row else None)
            if row is not None and row[2] == text:
                return {
                    "revision": current,
                    "updated": str(row[1]),
                    "snapshot": payload,
                    "versionId": None,
                }
            updated = _workspace_timestamp()
            revision = current + 1
            if row is None:
                db.execute(
                    "INSERT INTO workspace(id, revision, updated, payload) VALUES (1, ?, ?, ?)",
                    (revision, updated, text))
            else:
                db.execute(
                    "UPDATE workspace SET revision = ?, updated = ?, payload = ? WHERE id = 1",
                    (revision, updated, text))
            version_id = None
            if history is not None:
                version_id = self._insert_version(db, *history, "auto")
        return {
            "revision": revision,
            "updated": updated,
            "snapshot": payload,
            "versionId": version_id,
        }

    # -- settings -----------------------------------------------------------
    def get_setting(self, key: str = "solver") -> dict | None:
        with self.transaction() as db:
            row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def set_setting(self, value: dict, key: str = "solver") -> None:
        text = json.dumps(value, allow_nan=False, sort_keys=True)
        with self.transaction() as db:
            db.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                       "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated = CURRENT_TIMESTAMP",
                       (key, text))

    # -- sessions -----------------------------------------------------------
    def put_session(self, token_hash: str, csrf: str, expires: float, label: str = "") -> None:
        with self.transaction() as db:
            db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
            db.execute("INSERT INTO sessions(token, csrf, label, created, expires) VALUES (?, ?, ?, ?, ?) "
                       "ON CONFLICT(token) DO UPDATE SET csrf = excluded.csrf, expires = excluded.expires",
                       (token_hash, csrf, label, time.time(), expires))

    def get_session(self, token_hash: str) -> dict | None:
        with self.transaction() as db:
            row = db.execute("SELECT token, csrf, label, created, expires FROM sessions WHERE token = ?",
                             (token_hash,)).fetchone()
        if row is None or row[4] < time.time():
            return None
        return {"token": row[0], "csrf": row[1], "label": row[2], "expires": row[4]}

    def delete_session(self, token_hash: str) -> None:
        with self.transaction() as db:
            db.execute("DELETE FROM sessions WHERE token = ?", (token_hash,))

    # -- leases -------------------------------------------------------------
    def acquire_lease(self, name: str, token: str, ttl_seconds: float) -> bool:
        now = time.time()
        with self.transaction() as db:
            row = db.execute("SELECT token, expires FROM leases WHERE name = ?", (name,)).fetchone()
            if row is not None and float(row[1]) >= now and row[0] != token:
                return False
            db.execute("INSERT INTO leases(name, token, created, expires) VALUES (?, ?, ?, ?) "
                       "ON CONFLICT(name) DO UPDATE SET token = excluded.token, created = excluded.created, "
                       "expires = excluded.expires", (name, token, now, now + ttl_seconds))
            return True

    def release_lease(self, name: str, token: str) -> None:
        with self.transaction() as db:
            db.execute("DELETE FROM leases WHERE name = ? AND token = ?", (name, token))

    def lease(self, name: str) -> dict | None:
        with self.transaction() as db:
            row = db.execute("SELECT name, token, created, expires FROM leases WHERE name = ?",
                             (name,)).fetchone()
        if row is None:
            return None
        return {"name": row[0], "token": row[1], "created": row[2], "expires": row[3],
                "active": float(row[3]) >= time.time()}

    # -- rate limit ---------------------------------------------------------
    def hit(self, key: str, window_seconds: int, limit: int) -> tuple[bool, int]:
        now = time.time()
        window = int(now // window_seconds)
        with self.transaction() as db:
            row = db.execute("SELECT window_start, count FROM rate_limits WHERE key = ?", (key,)).fetchone()
            if row is None or int(row[0]) != window:
                db.execute("INSERT INTO rate_limits(key, window_start, count) VALUES (?, ?, 1) "
                           "ON CONFLICT(key) DO UPDATE SET window_start = excluded.window_start, count = 1",
                           (key, window))
                count = 1
            else:
                count = int(row[1]) + 1
                db.execute("UPDATE rate_limits SET count = ? WHERE key = ?", (count, key))
        return count <= limit, count


# --------------------------------------------------------------------------
# PostgreSQL backend (Neon)
# --------------------------------------------------------------------------
class PostgresStore:
    backend = "postgres"

    def __init__(self, url: str | None = None):
        self.url = url or database_url()

    @contextmanager
    def connection(self) -> Iterator[Any]:
        try:
            import psycopg  # type: ignore import-not-found
        except ImportError as exc:  # pragma: no cover - cloud only
            raise StorageError(
                "PostgreSQL storage needs the 'psycopg' package. "
                "Install it with: pip install 'psycopg[binary]'") from exc
        try:
            # A short per-request connection is the serverless-friendly shape;
            # Neon's pooled endpoint handles fan-in.
            with psycopg.connect(self.url, connect_timeout=10, autocommit=True) as connection:
                yield connection
        except psycopg.Error as exc:  # pragma: no cover - cloud only
            raise StorageError(f"PostgreSQL error: {exc}") from exc

    @contextmanager
    def cursor(self) -> Iterator[Any]:
        with self.connection() as connection, connection.cursor() as cursor:
            yield cursor

    @contextmanager
    def transaction_cursor(self) -> Iterator[Any]:
        """One atomic transaction (multi-statement writes)."""
        with self.connection() as connection, connection.transaction(), connection.cursor() as cursor:
            yield cursor

    def initialize(self) -> None:
        with self.transaction_cursor() as cursor:
            for statement in _POSTGRES_SCHEMA:
                cursor.execute(statement)

    def save_version(self, name: str, payload: dict, kind: str = "manual") -> int:
        name, semester, text = check_version(name, payload, kind)
        with self.transaction_cursor() as cursor:
            return self._insert_version(cursor, name, semester, text, kind)

    @staticmethod
    def _insert_version(cursor: Any, name: str, semester: str,
                        text: str, kind: str) -> int:
        if kind == "auto":
            cursor.execute("SELECT id, payload FROM versions ORDER BY id DESC LIMIT 1")
            latest = cursor.fetchone()
            if latest and latest[1] == text:
                return int(latest[0])
        cursor.execute(
            "INSERT INTO versions(name, payload, kind, semester) VALUES (%s, %s, %s, %s) RETURNING id",
            (name, text, kind, semester))
        version_id = int(cursor.fetchone()[0])
        if kind == "auto":
            cursor.execute(
                "DELETE FROM versions WHERE kind = 'auto' AND id NOT IN "
                "(SELECT id FROM versions WHERE kind = 'auto' ORDER BY id DESC LIMIT %s)", (AUTO_KEEP,))
        return version_id

    def list_versions(self) -> list[dict]:
        with self.cursor() as cursor:
            cursor.execute("SELECT id, name, created, kind, semester FROM versions ORDER BY id DESC")
            return [{"id": row[0], "name": row[1],
                     "created": row[2].isoformat() if hasattr(row[2], "isoformat") else str(row[2]),
                     "kind": row[3], "semester": row[4]} for row in cursor.fetchall()]

    def get_version(self, version_id: int) -> dict | None:
        with self.connection() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT payload FROM versions WHERE id = %s", (version_id,))
            row = cursor.fetchone()
        return json.loads(row[0]) if row else None

    def all_versions(self) -> list[dict]:
        with self.cursor() as cursor:
            cursor.execute("SELECT name, created, kind, semester, payload FROM versions ORDER BY id")
            rows = cursor.fetchall()
        return [{"name": r[0], "created": r[1].isoformat() if hasattr(r[1], "isoformat") else str(r[1]),
                 "kind": r[2], "semester": r[3], "snapshot": json.loads(r[4])} for r in rows]

    def insert_versions(self, entries: list[dict]) -> tuple[int, int]:
        added = 0
        with self.transaction_cursor() as cursor:
            for name, created, text, kind, semester in entries:
                cursor.execute(
                    "SELECT 1 FROM versions WHERE name = %s AND created = %s AND payload = %s AND kind = %s",
                    (name, created, text, kind))
                if cursor.fetchone():
                    continue
                cursor.execute(
                    "INSERT INTO versions(name, created, payload, kind, semester) VALUES (%s, %s, %s, %s, %s)",
                    (name, created, text, kind, semester))
                added += 1
        return added, len(entries) - added

    # -- working workspace -------------------------------------------------
    def get_workspace(self) -> dict | None:
        with self.cursor() as cursor:
            cursor.execute("SELECT revision, updated, payload FROM workspace WHERE id = 1")
            row = cursor.fetchone()
        if row is None:
            return None
        return {
            "revision": int(row[0]),
            "updated": row[1].isoformat() if hasattr(row[1], "isoformat") else str(row[1]),
            "snapshot": json.loads(row[2]),
        }

    def save_workspace(self, payload: dict, expected_revision: int,
                       history_name: str | None = None) -> dict:
        semester, text = check_snapshot(payload)
        history = None
        if history_name is not None:
            name, semester, text = check_version(history_name, payload, "auto")
            history = (name, semester, text)
        with self.transaction_cursor() as cursor:
            cursor.execute(
                "SELECT revision, updated, payload FROM workspace WHERE id = 1 FOR UPDATE")
            row = cursor.fetchone()
            current = int(row[0]) if row else 0
            if expected_revision != current:
                raise WorkspaceConflict(
                    current, json.loads(row[2]) if row else None,
                    row[1].isoformat() if row and hasattr(row[1], "isoformat") else
                    (str(row[1]) if row else None))
            if row is not None and row[2] == text:
                updated = row[1].isoformat() if hasattr(row[1], "isoformat") else str(row[1])
                return {
                    "revision": current,
                    "updated": updated,
                    "snapshot": payload,
                    "versionId": None,
                }
            revision = current + 1
            if row is None:
                cursor.execute(
                    "INSERT INTO workspace(id, revision, updated, payload) "
                    "VALUES (1, %s, now(), %s) "
                    "ON CONFLICT (id) DO NOTHING RETURNING revision, updated",
                    (revision, text))
                inserted = cursor.fetchone()
                if inserted is None:
                    # Two first writers can both observe an empty table. The
                    # conditional insert makes the loser a normal workspace
                    # conflict instead of leaking a unique-key 500.
                    cursor.execute(
                        "SELECT revision, updated, payload FROM workspace WHERE id = 1 FOR UPDATE")
                    newer = cursor.fetchone()
                    raise WorkspaceConflict(
                        int(newer[0]), json.loads(newer[2]),
                        newer[1].isoformat() if hasattr(newer[1], "isoformat")
                        else str(newer[1]))
                updated_value = inserted[1]
            else:
                cursor.execute(
                    "UPDATE workspace SET revision = %s, updated = now(), payload = %s "
                    "WHERE id = 1 RETURNING updated", (revision, text))
                updated_value = cursor.fetchone()[0]
            updated = (updated_value.isoformat() if hasattr(updated_value, "isoformat")
                       else str(updated_value))
            version_id = None
            if history is not None:
                version_id = self._insert_version(cursor, *history, "auto")
        return {
            "revision": revision,
            "updated": updated,
            "snapshot": payload,
            "versionId": version_id,
        }

    def get_setting(self, key: str = "solver") -> dict | None:
        with self.connection() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT value FROM settings WHERE key = %s", (key,))
            row = cursor.fetchone()
        return json.loads(row[0]) if row else None

    def set_setting(self, value: dict, key: str = "solver") -> None:
        text = json.dumps(value, allow_nan=False, sort_keys=True)
        with self.cursor() as cursor:
            cursor.execute(
                "INSERT INTO settings(key, value) VALUES (%s, %s) "
                "ON CONFLICT(key) DO UPDATE SET value = EXCLUDED.value, updated = now()", (key, text))

    def put_session(self, token_hash: str, csrf: str, expires: float, label: str = "") -> None:
        with self.transaction_cursor() as cursor:
            cursor.execute("DELETE FROM sessions WHERE expires < %s", (time.time(),))
            cursor.execute(
                "INSERT INTO sessions(token, csrf, label, created, expires) VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT(token) DO UPDATE SET csrf = EXCLUDED.csrf, expires = EXCLUDED.expires",
                (token_hash, csrf, label, time.time(), expires))

    def get_session(self, token_hash: str) -> dict | None:
        with self.cursor() as cursor:
            cursor.execute("SELECT token, csrf, label, created, expires FROM sessions WHERE token = %s",
                           (token_hash,))
            row = cursor.fetchone()
        if row is None or float(row[4]) < time.time():
            return None
        return {"token": row[0], "csrf": row[1], "label": row[2], "expires": float(row[4])}

    def delete_session(self, token_hash: str) -> None:
        with self.connection() as connection, connection.cursor() as cursor:
            cursor.execute("DELETE FROM sessions WHERE token = %s", (token_hash,))

    def acquire_lease(self, name: str, token: str, ttl_seconds: float) -> bool:
        now = time.time()
        with self.cursor() as cursor:
            cursor.execute(
                "INSERT INTO leases(name, token, created, expires) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT(name) DO UPDATE SET token = EXCLUDED.token, created = EXCLUDED.created, "
                "expires = EXCLUDED.expires "
                "WHERE leases.expires < %s OR leases.token = EXCLUDED.token RETURNING token",
                (name, token, now, now + ttl_seconds, now))
            row = cursor.fetchone()
        return bool(row and row[0] == token)

    def release_lease(self, name: str, token: str) -> None:
        with self.cursor() as cursor:
            cursor.execute("DELETE FROM leases WHERE name = %s AND token = %s", (name, token))

    def lease(self, name: str) -> dict | None:
        with self.cursor() as cursor:
            cursor.execute("SELECT name, token, created, expires FROM leases WHERE name = %s", (name,))
            row = cursor.fetchone()
        if row is None:
            return None
        return {"name": row[0], "token": row[1], "created": float(row[2]), "expires": float(row[3]),
                "active": float(row[3]) >= time.time()}

    def hit(self, key: str, window_seconds: int, limit: int) -> tuple[bool, int]:
        window = int(time.time() // window_seconds)
        with self.connection() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO rate_limits(key, window_start, count) VALUES (%s, %s, 1) "
                "ON CONFLICT(key) DO UPDATE SET "
                "count = CASE WHEN rate_limits.window_start = EXCLUDED.window_start "
                "THEN rate_limits.count + 1 ELSE 1 END, "
                "window_start = EXCLUDED.window_start RETURNING count", (key, window))
            count = int(cursor.fetchone()[0])
        return count <= limit, count


_POSTGRES_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS versions (
        id SERIAL PRIMARY KEY, name TEXT NOT NULL, created TIMESTAMPTZ NOT NULL DEFAULT now(),
        payload TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'manual', semester TEXT NOT NULL DEFAULT '')""",
    "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated TIMESTAMPTZ NOT NULL DEFAULT now())",
    """CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY, csrf TEXT NOT NULL, label TEXT NOT NULL DEFAULT '',
        created DOUBLE PRECISION NOT NULL, expires DOUBLE PRECISION NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS leases (
        name TEXT PRIMARY KEY, token TEXT NOT NULL,
        created DOUBLE PRECISION NOT NULL, expires DOUBLE PRECISION NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rate_limits (
        key TEXT PRIMARY KEY, window_start BIGINT NOT NULL, count INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS workspace (
        id SMALLINT PRIMARY KEY CHECK (id = 1), revision BIGINT NOT NULL,
        updated TIMESTAMPTZ NOT NULL DEFAULT now(), payload TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS versions_created_idx ON versions (created DESC)",
    "CREATE INDEX IF NOT EXISTS sessions_expires_idx ON sessions (expires)",
    "CREATE INDEX IF NOT EXISTS leases_expires_idx ON leases (expires)",
)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def _workspace_timestamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def check_snapshot(payload: Any) -> tuple[str, str]:
    """Validate the common shape stored by versions and the working workspace."""
    if not isinstance(payload, dict) or not isinstance(payload.get("dataset"), dict):
        raise TypeError("A dataset is required.")
    schedule = payload.get("schedule")
    if schedule is not None and (not isinstance(schedule, dict)
                                 or not isinstance(schedule.get("sessions", []), list)):
        raise TypeError("The saved timetable is malformed.")
    meta = payload["dataset"].get("meta")
    term = meta.get("term") if isinstance(meta, dict) else ""
    return str(term or "")[:200], json.dumps(payload, allow_nan=False, sort_keys=True)


def check_version(name: Any, payload: Any, kind: str) -> tuple[str, str, str]:
    if not isinstance(kind, str):
        raise TypeError("The version kind must be a string.")
    if kind not in VERSION_KINDS:
        raise ValueError("Unknown version kind.")
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError("A version name of at most 200 characters is required.")
    semester, text = check_snapshot(payload)
    return name.strip(), semester, text


def open_store() -> SqliteStore | PostgresStore:
    return PostgresStore() if is_postgres() else SqliteStore()


_STORE: SqliteStore | PostgresStore | None = None
_INITIALIZED = False


def get_store(*, force_new: bool = False) -> SqliteStore | PostgresStore:
    """The storage backend for this call.

    PostgreSQL is cached per instance because connecting is expensive; SQLite
    resolves its path on every call so tests and CLI runs can redirect
    ``ORARIUM_DATA_DIR``/``XDG_DATA_HOME`` between operations.
    """
    global _STORE, _INITIALIZED
    if is_postgres():
        if force_new or not isinstance(_STORE, PostgresStore):
            _STORE = PostgresStore()
            _INITIALIZED = False
        if not _INITIALIZED:
            _STORE.initialize()
            _INITIALIZED = True
        return _STORE
    sqlite = SqliteStore()
    sqlite.initialize()
    return sqlite


def reset_store() -> None:
    """Drop the cached store (tests switch databases between cases)."""
    global _STORE, _INITIALIZED
    _STORE = None
    _INITIALIZED = False
