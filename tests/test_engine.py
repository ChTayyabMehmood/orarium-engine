"""Regression tests for the JSON-driven engine, using a deterministic fixture."""

from __future__ import annotations

import copy
from collections import defaultdict

import pytest

from orarium_engine.baseline import build_baseline_schedule
from orarium_engine.context import EngineContext
from orarium_engine.diagnostics import preflight
from orarium_engine.models import Problem, Schedule
from orarium_engine.patterns import assign_patterns
from orarium_engine.search import SolveOptions, solve
from orarium_engine.validation import validate_problem
from orarium_engine.verifier import verify_summary

from .factories import make_problem


@pytest.fixture(scope="module")
def problem():
    return make_problem()


@pytest.fixture(scope="module")
def solved(problem):
    return solve(problem, SolveOptions(
        seed=42, time_limit_sec=3.0, pattern_variants=1,
        tabu_iterations=100, neighborhood=8, lns_iterations=200,
    ))


def test_problem_json_roundtrip(problem, tmp_path):
    path = tmp_path / "problem.json"
    problem.save(path)
    assert Problem.load(path).to_dict() == problem.to_dict()


def test_no_empty_domains_after_patterns(problem):
    p = copy.deepcopy(problem)
    assign_patterns(p, seed=42, variant=0)
    pre = EngineContext(p).precheck()
    assert pre["empty_domains"] == {}
    assert pre["blocks"] == 11


def test_solution_is_hard_feasible(solved):
    summary = verify_summary(solved.problem, solved.schedule)
    assert summary["hard_violations"] == 0, summary
    assert solved.evaluation.hard == 0


def test_solution_respects_room_types_and_features(solved):
    problem = solved.problem
    course_map = problem.course_map
    room_map = problem.room_map
    for p in solved.schedule.placements:
        offering = next(o for o in problem.offerings if o.offering_id == p.offering_id)
        course = course_map[offering.course_id]
        if course.course_type == "theory":
            assert room_map[p.room_id].type == "lecture"
        else:
            assert room_map[p.room_id].type == "lab"
            assert all(f in room_map[p.room_id].features for f in course.required_features)


def test_four_day_compliance(solved):
    problem = solved.problem
    offering_map = {o.offering_id: o for o in problem.offerings}
    used = defaultdict(set)
    for p in solved.schedule.placements:
        for sid in offering_map[p.offering_id].section_ids:
            used[sid].add(p.day)
    for s in problem.sections:
        assert len(used[s.section_id]) <= s.target_days


def test_blocked_windows_and_lab_windows(solved):
    problem = solved.problem
    ctx = EngineContext(problem)
    windows = {tuple(w) for w in ctx.lab_windows}
    for p in solved.schedule.placements:
        assert not any((p.day, s) in ctx.blocked for s in p.slots)
        block = ctx.block_map[(p.offering_id, p.block_index)]
        if block.course_type == "lab" and block.duration == 3:
            assert tuple(p.slots) in windows


def test_capacity_filter(problem):
    p = copy.deepcopy(problem)
    for r in p.rooms:
        if r.room_id == "R1":
            r.capacity = 10
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    big = [b for b in ctx.blocks if b.student_count > 10 and b.required_room_type == "lecture"]
    assert big
    for block in big:
        assert all(pl.room_id != "R1" for pl in ctx.domains[block.key])


def test_construction_is_deterministic(problem):
    p = copy.deepcopy(problem)
    assign_patterns(p, seed=7, variant=0)
    ctx = EngineContext(p)
    a = ctx.construct(seed=7, max_restarts=10)
    b = ctx.construct(seed=7, max_restarts=10)
    assert a is not None and b is not None
    sig = lambda m: {k: (v.day, v.start_slot, v.room_id) for k, v in m.items()}
    assert sig(a) == sig(b)


def test_verifier_catches_bad_moves(solved):
    bad = copy.deepcopy(solved.schedule)
    p = bad.placements[0]
    p.day, p.start_slot, p.slots, p.duration = "Fri", 5, [5], 1
    assert verify_summary(solved.problem, bad)["hard_violations"] > 0


def test_schedule_json_roundtrip(solved, tmp_path):
    path = tmp_path / "schedule.json"
    solved.schedule.save(path)
    assert Schedule.load(path).to_dict() == solved.schedule.to_dict()


def test_overlapping_clock_intervals_are_rejected():
    problem = make_problem()
    problem.time_grid.slots[1]["start"] = "08:30"
    problem.time_grid.slots[1]["end"] = "09:30"
    errors = validate_problem(problem)
    assert any("overlap in time" in error for error in errors)


def test_reversed_clock_order_is_rejected_even_without_overlap_by_start_time():
    problem = make_problem()
    problem.time_grid.slots[0] = {"slot_id": 0, "start": "09:00", "end": "10:00"}
    problem.time_grid.slots[1] = {"slot_id": 1, "start": "08:00", "end": "09:00"}
    errors = validate_problem(problem)
    assert any("slot-ID order" in error for error in errors)


def test_empty_time_grid_is_a_structured_input_error():
    problem = make_problem()
    problem.time_grid.slots = []
    errors = validate_problem(problem)
    assert any("unique slots" in error for error in errors)
    summary = verify_summary(problem, Schedule(problem.problem_id, []))
    assert summary["hard_violations"] > 0
    assert summary["by_type"] == {"INVALID_PROBLEM": len(summary["violations"])}


def test_nonconsecutive_slot_ids_are_rejected():
    problem = make_problem()
    problem.time_grid.slots = [
        {"slot_id": 0, "start": "08:00", "end": "09:00"},
        {"slot_id": 2, "start": "09:00", "end": "10:00"},
    ]
    errors = validate_problem(problem)
    assert any("consecutive" in error for error in errors)


def test_a_stale_active_day_mask_does_not_make_a_soft_four_day_policy_infeasible():
    problem = make_problem()
    problem.rules["hard_4day"] = False
    problem.sections[0].active_days = ["Mon"]
    problem.offerings[0].fixed_time = ["Tue", 0]
    report = preflight(problem)
    assert report["status"] != "proven_infeasible"


def test_baseline_preserves_the_declared_block_pattern_order():
    problem = make_problem()
    offering = problem.offerings[-1]
    assert offering.block_pattern == [2, 1]
    offering.block_pattern = [1, 2]
    offering.original_placements = [
        {"day": "Tue", "start_slot": 0, "slots": [0], "duration": 1, "room_id": "R1"},
        {"day": "Tue", "start_slot": 1, "slots": [1, 2], "duration": 2, "room_id": "R1"},
    ]
    schedule = build_baseline_schedule(problem)
    blocks = sorted((p.block_index, p.duration) for p in schedule.placements
                    if p.offering_id == offering.offering_id)
    assert blocks == [(0, 1), (1, 2)]
