"""Persistent snapshots of departmental datasets and timetables."""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import solver_config

BACKUP_SCHEMA = 'orarium.backup.v1'
AUTO_KEEP = 40
KINDS = ('manual', 'auto', 'published')


def database_path():
    if local := os.environ.get("ORARIUM_DATA_DIR"):
        return Path(local) / "history.sqlite3"
    root = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local' / 'share'))
    return root / 'orarium' / 'history.sqlite3'


@contextmanager
def connect():
    """One committed-or-rolled-back transaction on the history database."""
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS versions (id INTEGER PRIMARY KEY, name TEXT NOT NULL, '
                       'created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, payload TEXT NOT NULL)')
            columns = {row[1] for row in db.execute('PRAGMA table_info(versions)')}
            for column, default in (('kind', 'manual'), ('semester', '')):
                if column not in columns:
                    db.execute(f"ALTER TABLE versions ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")
            yield db
    finally:
        db.close()


def _check(name, payload):
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError('A version name of at most 200 characters is required.')
    if not isinstance(payload, dict) or not isinstance(payload.get('dataset'), dict):
        raise TypeError('A dataset is required.')
    schedule = payload.get('schedule')
    if schedule is not None and (not isinstance(schedule, dict)
                                 or not isinstance(schedule.get('sessions', []), list)):
        raise TypeError('The saved timetable is malformed.')
    meta = payload['dataset'].get('meta')
    term = meta.get('term') if isinstance(meta, dict) else ''
    return name.strip(), str(term or '')[:200], json.dumps(payload, allow_nan=False, sort_keys=True)


def save_version(name, payload, kind='manual'):
    if kind not in KINDS:
        raise ValueError('Unknown version kind.')
    name, semester, text = _check(name, payload)
    with connect() as db:
        if kind == 'auto':
            latest = db.execute('SELECT id, payload FROM versions ORDER BY id DESC LIMIT 1').fetchone()
            if latest and latest[1] == text:
                return latest[0]
        cursor = db.execute('INSERT INTO versions(name, payload, kind, semester) VALUES (?, ?, ?, ?)',
                            (name, text, kind, semester))
        if kind == 'auto':
            # Only automatic snapshots are ever discarded.
            db.execute("DELETE FROM versions WHERE kind = 'auto' AND id NOT IN "
                       "(SELECT id FROM versions WHERE kind = 'auto' ORDER BY id DESC LIMIT ?)", (AUTO_KEEP,))
        return cursor.lastrowid


def list_versions():
    with connect() as db:
        return [{'id': row[0], 'name': row[1], 'created': row[2], 'kind': row[3], 'semester': row[4]}
                for row in db.execute('SELECT id, name, created, kind, semester FROM versions ORDER BY id DESC')]


def get_version(version_id):
    with connect() as db:
        row = db.execute('SELECT payload FROM versions WHERE id = ?', (version_id,)).fetchone()
    return json.loads(row[0]) if row else None


def export_backup():
    with connect() as db:
        rows = db.execute('SELECT name, created, kind, semester, payload FROM versions ORDER BY id').fetchall()
    return {'schema': BACKUP_SCHEMA,
            'settings': solver_config.load_settings(),
            'versions': [
                {'name': r[0], 'created': r[1], 'kind': r[2], 'semester': r[3], 'snapshot': json.loads(r[4])}
                for r in rows]}


def import_backup(backup):
    """Add the versions of a backup file. Existing versions are never changed.

    Every entry is validated before anything is written.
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
            name, semester, text = _check(entry.get('name'), entry.get('snapshot'))
        except (TypeError, ValueError) as exc:
            raise ValueError(f'Backup entry {number}: {exc}') from exc
        kind = entry.get('kind', 'manual')
        if kind not in KINDS or not isinstance(entry.get('created'), str):
            raise ValueError(f'Backup entry {number} is malformed.')
        prepared.append((name, entry['created'], text, kind, semester))
    added = 0
    with connect() as db:
        for name, created, text, kind, semester in prepared:
            if db.execute('SELECT 1 FROM versions WHERE name = ? AND created = ? AND payload = ? AND kind = ?',
                          (name, created, text, kind)).fetchone():
                continue
            db.execute('INSERT INTO versions(name, created, payload, kind, semester) VALUES (?, ?, ?, ?, ?)',
                       (name, created, text, kind, semester))
            added += 1
    if settings is not None:
        solver_config.save_settings(settings)
    return {'added': added, 'skipped': len(prepared) - added}
