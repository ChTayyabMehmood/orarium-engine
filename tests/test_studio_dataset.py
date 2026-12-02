"""Tests for the studio (orarium.dataset.v1) adapter."""

from __future__ import annotations

import json
from pathlib import Path

from examples.studio_dataset_to_problem import convert
from orarium_engine.context import EngineContext

DATASET = Path(__file__).resolve().parents[1] / "orarium-synthetic-fall2026-26sections.json"


def test_studio_dataset_converts_and_has_legal_domains():
    problem = convert(json.loads(DATASET.read_text(encoding="utf-8")))
    assert len(problem.sections) == 26
    assert len(problem.courses) == 27
    assert len(problem.offerings) == 52
    assert problem.rules["hard_4day"] is False
    assert sum(len(o.block_pattern) for o in problem.offerings) == 105
    assert len(problem.rules["blocked"]) >= 2 if "blocked" in problem.rules else True

    ctx = EngineContext(problem)
    pre = ctx.precheck()
    assert pre["blocks"] == 105
    assert pre["empty_domains"] == {}

    pinned = next(o for o in problem.offerings if o.fixed_time)
    assert pinned.fixed_time == ["Mon", 0]


def test_legacy_four_day_flag_remains_a_preference():
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    data.setdefault("constraints", {})["enforceFourDay"] = True
    assert convert(data).rules["hard_4day"] is False


def test_conversion_preserves_contacts_and_allocation_room_restrictions():
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    assignment = data["assignments"][0]
    assignment["blockPattern"] = []
    assignment["roomLock"] = [data["rooms"][0]["id"]]
    data["constraints"]["protectLunch"] = True
    problem = convert(data)
    offering = next(o for o in problem.offerings if o.offering_id == assignment["offeringId"])
    course = next(c for c in problem.courses if c.course_id == offering.course_id)
    assert sum(offering.block_pattern) == course.required_weekly_slots
    assert offering.required_room_ids == assignment["roomLock"]
    assert len(problem.time_grid.blocked) == len(data["timeGrid"].get("blocked", []))
    assert problem.rules["lunch_preference_slot"] == 4


def test_synthetic_import_rejects_missing_patterns_and_keeps_attendance(tmp_path):
    from orarium_engine.synthetic import import_synthetic_problem
    path = Path(__file__).resolve().parents[1] / 'dataset' / 'synthetic_timetable_dataset.clean.json'
    data = json.loads(path.read_text())
    data['offerings'][0]['student_count'] = 17
    data['offerings'][0]['required_room_ids'] = ['R-test']
    target = tmp_path / 'synthetic.json'
    target.write_text(json.dumps(data))
    offering = import_synthetic_problem(target).offerings[0]
    assert offering.student_count == 17
    assert offering.required_room_ids == ['R-test']
    data['offerings'][0]['block_pattern'] = []
    target.write_text(json.dumps(data))
    import pytest
    with pytest.raises(ValueError, match='no schedulable blocks'):
        import_synthetic_problem(target)
