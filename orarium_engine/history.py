"""Persistent snapshots of departmental datasets and timetables."""

import json
import os
import sqlite3
from pathlib import Path


def database_path():
    root = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local' / 'share'))
    return root / 'orarium' / 'history.sqlite3'


def connect():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS versions (id INTEGER PRIMARY KEY, name TEXT NOT NULL, '
               'created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, payload TEXT NOT NULL)')
    return db


def save_version(name, payload):
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError('A version name of at most 200 characters is required.')
    if not isinstance(payload, dict) or not isinstance(payload.get('dataset'), dict):
        raise TypeError('A dataset is required.')
    with connect() as db:
        cursor = db.execute('INSERT INTO versions(name, payload) VALUES (?, ?)',
                            (name.strip(), json.dumps(payload, allow_nan=False)))
        return cursor.lastrowid


def list_versions():
    with connect() as db:
        return [{'id': row[0], 'name': row[1], 'created': row[2]}
                for row in db.execute('SELECT id, name, created FROM versions ORDER BY id DESC')]


def get_version(version_id):
    with connect() as db:
        row = db.execute('SELECT payload FROM versions WHERE id = ?', (version_id,)).fetchone()
    return json.loads(row[0]) if row else None
