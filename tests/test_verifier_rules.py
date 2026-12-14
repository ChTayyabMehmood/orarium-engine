"""The independent verifier rejects every kind of mandatory-rule breach."""

import copy

import pytest

from orarium_engine.models import SlotWindow
from orarium_engine.search import SolveOptions, solve
from orarium_engine.verifier import verify

from .factories import make_problem


@pytest.fixture(scope="module")
def solved():
    problem = make_problem()
    options = SolveOptions(seed=3, time_limit_sec=10, restarts=1, pattern_variants=1)
    result = solve(problem, options)
    assert verify(result.problem, result.schedule) == []
    return result.problem, result.schedule


def _place(schedule, offering, block=0):
    return next(p for p in schedule.placements if (p.offering_id, p.block_index) == (offering, block))


def _move(place, day=None, start=None, room=None):
    if day is not None:
        place.day = day
    if start is not None:
        place.start_slot = start
        place.slots = list(range(start, start + place.duration))
    if room is not None:
        place.room_id = room


def _teacher(problem, tid):
    return next(t for t in problem.teachers if t.teacher_id == tid)


def _room(problem, rid):
    return next(r for r in problem.rooms if r.room_id == rid)


def _overlap(first, second):
    def mutate(problem, schedule):
        source = _place(schedule, first)
        _move(_place(schedule, second), source.day, source.start_slot, source.room_id)
    return mutate


def _on_placement(offering, change):
    def mutate(problem, schedule):
        change(problem, _place(schedule, offering))
    return mutate


CASES = {
    "TEACHER_OVERLAP": _overlap("C1-S1", "C1-S2"),
    "ROOM_OVERLAP": _overlap("C1-S1", "C2-S2"),
    "SECTION_OVERLAP": _overlap("C1-S1", "C2-S1"),
    "ROOM_CAPACITY": _on_placement("C1-S1", lambda p, x: setattr(_room(p, x.room_id), "capacity", 5)),
    "ROOM_TYPE": _on_placement("C1-S1", lambda p, x: setattr(x, "room_id", "L1")),
    "ROOM_INACTIVE": _on_placement("C1-S1", lambda p, x: setattr(_room(p, x.room_id), "active", False)),
    "ROOM_FEATURE": _on_placement("C3-S1", lambda p, x: setattr(_room(p, "L1"), "features", [])),
    "ROOM_UNAVAILABLE": _on_placement("C1-S1", lambda p, x: _room(p, x.room_id).unavailable.append(
        SlotWindow(x.day, list(x.slots)))),
    "TEACHER_UNAVAILABLE": _on_placement("C1-S1", lambda p, x: _teacher(p, "T1").unavailable.append(
        SlotWindow(x.day, list(x.slots)))),
    "BLOCKED_SLOT": _on_placement("C1-S1", lambda p, x: p.time_grid.blocked.append(
        SlotWindow(x.day, list(x.slots)))),
    "LAB_WINDOW": _on_placement("C3-S1", lambda p, x: _move(x, start=1)),
    "NON_CONTIGUOUS": _on_placement("C3-S1", lambda p, x: setattr(x, "slots", [0, 1, 3])),
    "COURSE_HOURS": _on_placement("C1-S1", lambda p, x: setattr(x, "duration", 1)),
    "OFFERING_ROOM_LOCK": _on_placement("C1-S1", lambda p, x: setattr(
        next(o for o in p.offerings if o.offering_id == "C1-S1"), "required_room_ids",
        ["R2" if x.room_id == "R1" else "R1"])),
    "TEACHER_WEEKLY_CAP": lambda p, s: (p.rules.update(hard_teacher_weekly_cap=True),
                                        setattr(_teacher(p, "T1"), "max_weekly_hours", 1)),
    "TEACHER_DAILY_CAP": lambda p, s: (p.rules.update(hard_teacher_daily_cap=True),
                                       setattr(_teacher(p, "T3"), "max_daily_hours", 2)),
    "SECTION_DAILY_CAP": lambda p, s: p.rules.update(max_section_daily_slots=1),
}


@pytest.mark.parametrize("expected", sorted(CASES))
def test_verifier_reports_breach(solved, expected):
    problem, schedule = copy.deepcopy(solved)
    CASES[expected](problem, schedule)
    assert expected in {v["type"] for v in verify(problem, schedule)}


def test_verifier_reports_missing_and_duplicate_blocks(solved):
    problem, schedule = copy.deepcopy(solved)
    schedule.placements.pop()
    assert "MISSING_BLOCK" in {v["type"] for v in verify(problem, schedule)}
    schedule.placements.append(copy.deepcopy(schedule.placements[0]))
    assert "DUPLICATE_PLACEMENT" in {v["type"] for v in verify(problem, schedule)}


def test_mixed_use_lab_hosts_theory_but_plain_lab_does_not():
    from orarium_engine.context import EngineContext

    from .factories import make_problem

    problem = make_problem()
    lab = next(r for r in problem.rooms if r.room_id == "L1")
    theory_block = next(b for b in EngineContext(problem).block_map.values()
                        if b.required_room_type == "lecture")
    lab_block = next(b for b in EngineContext(problem).block_map.values()
                     if b.required_room_type == "lab")
    assert "L1" not in EngineContext(problem)._room_candidates(theory_block)
    lab.features.append("theory")
    ctx = EngineContext(problem)
    assert "L1" in ctx._room_candidates(theory_block)
    assert ctx._room_candidates(lab_block) == ["L1"]
