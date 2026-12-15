-- Orarium cloud schema (PostgreSQL / Neon).
--
-- The app applies exactly this DDL idempotently at startup; the file exists so
-- a department DBA can review or apply it manually:
--
--     psql "$ORARIUM_DATABASE_URL" -f orarium_engine/migrations/001_init.sql
--
-- SQLite (the local deployment) is migrated automatically by
-- orarium_engine.store.SqliteStore.initialize(). There are no destructive
-- steps; every statement is safe to run repeatedly.

CREATE TABLE IF NOT EXISTS versions (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    created TIMESTAMPTZ NOT NULL DEFAULT now(),
    payload TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'manual',
    semester TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    csrf TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    created DOUBLE PRECISION NOT NULL,
    expires DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS leases (
    name TEXT PRIMARY KEY,
    token TEXT NOT NULL,
    created DOUBLE PRECISION NOT NULL,
    expires DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS rate_limits (
    key TEXT PRIMARY KEY,
    window_start BIGINT NOT NULL,
    count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS workspace (
    id SMALLINT PRIMARY KEY CHECK (id = 1),
    revision BIGINT NOT NULL,
    updated TIMESTAMPTZ NOT NULL DEFAULT now(),
    payload TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS versions_created_idx ON versions (created DESC);
CREATE INDEX IF NOT EXISTS sessions_expires_idx ON sessions (expires);
CREATE INDEX IF NOT EXISTS leases_expires_idx ON leases (expires);
