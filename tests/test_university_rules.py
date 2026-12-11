"""Regression cases for operational timetable constraints."""

import time

import pytest

from orarium_engine.context import EngineContext
from orarium_engine.models import Placement, Schedule, Section
from orarium_engine.patterns import assign_patterns
from orarium_engine.validation import validate_problem
from orarium_engine.verifier import verify_summary

from .test_parity import make_problem


def findings(problem, day="Tue", slot=1):
    schedule = Schedule(problem.problem_id, [Placement("O1", 0, day, slot, [slot], "R1", 1)])
    return verify_summary(problem, schedule)["by_type"]


def test_verifier_rejects_invalid_day_fixed_time_and_excluded_room():
    problem = make_problem()
    assert "DAY_RANGE" in findings(problem, "Sunday")
    problem.offerings[0].fixed_time = ["Mon", 2]
    assert "FIXED_TIME" in findings(problem)
    problem.offerings[0].fixed_time = []
    problem.courses[0].excluded_room_ids = ["R1"]
    assert "EXCLUDED_ROOM" in findings(problem)


def test_shared_class_capacity_and_explicit_enrollment():
    problem = make_problem()
    problem.sections.append(Section("S2", "BSCS", 5, "B", 30, 5))
    problem.offerings[0].section_ids.append("S2")
    assert "ROOM_CAPACITY" in findings(problem)
    assert not EngineContext(problem).domains[("O1", 0)]
    problem.offerings[0].student_count = 40
    assert "ROOM_CAPACITY" not in findings(problem)
    assert EngineContext(problem).domains[("O1", 0)]


def test_patterns_follow_configured_days():
    problem = make_problem()
    problem.time_grid.days = ["Sat", "Sun"]
    problem.sections[0].target_days = 2
    assign_patterns(problem)
    assert problem.sections[0].active_days == ["Sat", "Sun"]
    assert EngineContext(problem).domains[("O1", 0)]


def test_soft_day_target_allows_five_days():
    problem = make_problem()
    problem.rules["hard_4day"] = False
    problem.sections[0].target_days = 4
    problem.offerings[0].block_pattern = [1] * 5
    assign_patterns(problem)
    assert problem.sections[0].active_days == problem.time_grid.days
    placements = [Placement("O1", i, day, 1, [1], "R1", 1)
                  for i, day in enumerate(problem.time_grid.days)]
    result = verify_summary(problem, Schedule(problem.problem_id, placements))
    assert result["hard_violations"] == 0
    evaluation = EngineContext(problem).evaluate({(p.offering_id, p.block_index): p for p in placements})
    assert evaluation.components["s8_extra_day"] > 0


def test_nonzero_slot_ids_are_legal():
    problem = make_problem()
    problem.time_grid.slots = [{"slot_id": i, "start": f"{8 + i - 10:02d}:00", "end": f"{9 + i - 10:02d}:00"} for i in (10, 11)]
    assert {p.start_slot for p in EngineContext(problem).domains[("O1", 0)]} == {10, 11}


def test_invalid_input_is_explained():
    problem = make_problem()
    problem.offerings[0].teacher_id = "missing"
    assert any("unknown teacher" in message for message in validate_problem(problem))


def test_empty_scheduled_offering_is_rejected():
    from orarium_engine.models import Offering
    problem = make_problem()
    problem.offerings.append(Offering("empty", "C1", ["S1"], "T1", []))
    assert any("empty has no schedulable blocks" in error for error in validate_problem(problem))


def test_lab_specific_availability_and_preference_are_enforced():
    problem = make_problem()
    course = problem.courses[0]
    course.course_type = 'lab'
    course.block_pattern = [3]
    problem.offerings[0].block_pattern = [3]
    problem.teachers[0].preferences = {'lab_unavailable_days': ['Mon'], 'avoid_lab_days': ['Tue']}
    ctx = EngineContext(problem)
    assert all(p.day != 'Mon' for p in ctx.domains[('O1', 0)])
    bad = Placement('O1', 0, 'Mon', 0, [0, 1, 2], 'R1', 3)
    assert 'TEACHER_UNAVAILABLE' in verify_summary(problem, Schedule(problem.problem_id, [bad]))['by_type']
    tuesday = next(p for p in ctx.domains[('O1', 0)] if p.day == 'Tue')
    wednesday = next(p for p in ctx.domains[('O1', 0)] if p.day == 'Wed')
    assert ctx.evaluate({('O1', 0): tuesday}).components['s3_teacher_pref'] > ctx.evaluate({('O1', 0): wednesday}).components['s3_teacher_pref']
    state = ctx.build_state({('O1', 0): tuesday})
    assert ctx._score_state(state, 1).components['s3_teacher_pref'] == ctx.evaluate({('O1', 0): tuesday}).components['s3_teacher_pref']


def test_inactive_rooms_are_not_eligible_and_are_verified():
    problem = make_problem()
    problem.rooms[0].active = False
    assert not EngineContext(problem).domains[('O1', 0)]
    assert 'ROOM_INACTIVE' in findings(problem)


def test_teacher_specific_daily_cap():
    problem = make_problem()
    problem.offerings[0].block_pattern = [2]
    problem.teachers[0].max_daily_hours = 1
    problem.rules.update(hard_teacher_daily_cap=True, max_daily_hours=5)
    place = Placement("O1", 0, "Tue", 1, [1, 2], "R1", 2)
    ctx = EngineContext(problem)
    placements = {("O1", 0): place}
    assert ctx.evaluate(placements).hard == 1
    assert ctx._score_state(ctx.build_state(placements), 1).hard == 1
    assert "TEACHER_DAILY_CAP" in verify_summary(problem, Schedule(problem.problem_id, [place]))["by_type"]


def test_constructor_undo_keeps_other_overlapping_occupancy():
    problem = make_problem()
    ctx = EngineContext(problem)
    block = ctx.block_map[("O1", 0)]
    place = Placement("O1", 0, "Tue", 1, [1], "R1", 1)
    occupancy = ctx._new_occ()
    ctx._apply(block, place, occupancy)
    ctx._apply(block, place, occupancy)
    ctx._undo(block, place, occupancy)
    assert ("T1", "Tue", 1) in occupancy["teacher"]
    assert ("R1", "Tue", 1) in occupancy["room"]
    assert ("S1", "Tue", 1) in occupancy["section"]
    assert 1 in occupancy["section_slots"][("S1", "Tue")]


def test_construction_respects_expired_deadline():
    ctx = EngineContext(make_problem())
    assert ctx.construct(deadline=time.perf_counter() - 1) is None
    with pytest.raises(TimeoutError):
        EngineContext(make_problem(), deadline=time.perf_counter() - 1)


def test_fixed_time_only_pins_first_block():
    problem = make_problem()
    problem.offerings[0].block_pattern = [1, 1]
    problem.offerings[0].fixed_time = ["Tue", 1]
    ctx = EngineContext(problem)
    assert {(p.day, p.start_slot) for p in ctx.domains[("O1", 0)]} == {("Tue", 1)}
    assert any(p.day == "Wed" for p in ctx.domains[("O1", 1)])


def test_day_patterns_keep_fixed_classes_on_available_days():
    problem = make_problem()
    problem.rules["hard_4day"] = True
    problem.sections[0].target_days = 1
    problem.offerings[0].fixed_time = ["Fri", 1]
    assign_patterns(problem)
    assert problem.sections[0].active_days == ["Fri"]
    assert EngineContext(problem).domains[("O1", 0)]


def test_course_spread_can_be_a_preference_instead_of_a_hard_rule():
    problem = make_problem()
    problem.offerings[0].block_pattern = [1, 1]
    problem.rules["hard_distinct_course_days"] = False
    placements = {
        ("O1", 0): Placement("O1", 0, "Tue", 1, [1], "R1", 1),
        ("O1", 1): Placement("O1", 1, "Tue", 2, [2], "R1", 1),
    }
    ctx = EngineContext(problem)
    assert ctx.evaluate(placements).hard == 0
    assert ctx._score_state(ctx.build_state(placements), 2).hard == 0
    assert "SPLIT_DAYS" not in verify_summary(problem, Schedule(problem.problem_id, list(placements.values())))["by_type"]


def test_solve_does_not_mutate_input_problem():
    from orarium_engine import SolveOptions, solve

    problem = make_problem()
    original = problem.to_dict()
    result = solve(problem, SolveOptions(time_limit_sec=1, restarts=1, pattern_variants=1))
    assert result.report["status"] == "verified_feasible"
    assert problem.to_dict() == original
