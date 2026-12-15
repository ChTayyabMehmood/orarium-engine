"""Persistent snapshots of departmental datasets and timetables.

This module is the public version-history API used by the local HTTP server and
the Vercel FastAPI adapter. Storage lives in :mod:`orarium_engine.store`:
SQLite by default, PostgreSQL (Neon) when ``ORARIUM_DATABASE_URL`` is set.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import solver_config, store

BACKUP_SCHEMA = store.SCHEMA.replace("store", "backup")
AUTO_KEEP = store.AUTO_KEEP
KINDS = store.VERSION_KINDS


def database_path() -> Path:
    """The SQLite file used by the local deployment (kept for callers/tests)."""
    return store.sqlite_path()


def backend() -> str:
    return store.backend_name()


def save_version(name: str, payload: dict, kind: str = 'manual') -> int:
    return store.get_store().save_version(name, payload, kind)


def list_versions() -> list[dict]:
    return store.get_store().list_versions()


def get_version(version_id: int) -> dict | None:
    return store.get_store().get_version(version_id)


def export_backup() -> dict:
    return {'schema': BACKUP_SCHEMA,
            'settings': solver_config.load_settings(),
            'versions': store.get_store().all_versions()}


def import_backup(backup: dict) -> dict:
    """Add the versions of a backup file. Existing versions are never changed.

    Every entry is validated before anything is written. A solver-mode section
    is optional and applied only when it is a valid configuration.
    """
    if not isinstance(backup, dict) or backup.get('schema') != BACKUP_SCHEMA:
        raise ValueError('This is not an Orarium backup file.')
    entries = backup.get('versions')
    if not isinstance(entries, list):
        raise TypeError('The backup has no version list.')
    settings = backup.get('settings')
    if settings is not None:
        try:
            settings = solver_config.normalize_settings(settings)
        except (TypeError, ValueError) as exc:
            raise ValueError(f'The backup solver settings are invalid: {exc}') from exc
    prepared = []
    for number, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            raise TypeError(f'Backup entry {number} is malformed.')
        try:
            name, semester, text = store.check_version(
                entry.get('name'), entry.get('snapshot'), entry.get('kind', 'manual'))
        except (TypeError, ValueError) as exc:
            raise ValueError(f'Backup entry {number}: {exc}') from exc
        kind = entry.get('kind', 'manual')
        if not isinstance(entry.get('created'), str):
            raise TypeError(f'Backup entry {number} is malformed.')
        prepared.append((name, entry['created'], text, kind, semester))
    added, skipped = store.get_store().insert_versions(prepared)
    if settings is not None:
        solver_config.save_settings(settings)
    return {'added': added, 'skipped': skipped}


def _json(payload) -> str:  # pragma: no cover - convenience for scripts
    return json.dumps(payload, allow_nan=False, sort_keys=True)
