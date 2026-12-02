"""Snapshot storage survives reopening and keeps versions independent."""

from orarium_engine.history import get_version, list_versions, save_version


def test_history_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path))
    first = save_version('Fall 2025', {'dataset': {'name': 'Fall'}, 'schedule': {'sessions': []}})
    second = save_version('Spring 2026', {'dataset': {'name': 'Spring'}, 'schedule': None})
    assert [item['id'] for item in list_versions()] == [second, first]
    assert get_version(first)['dataset']['name'] == 'Fall'
    assert get_version(second)['dataset']['name'] == 'Spring'
    assert get_version(999) is None
