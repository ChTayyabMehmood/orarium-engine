"""Regression tests for the JSON-driven engine, using a deterministic fixture."""

from __future__ import annotations

import copy
from collections import defaultdict

import pytest

from orarium_engine.context import EngineContext
from orarium_engine.models import Problem, Room, Schedule
from orarium_engine.patterns import assign_patterns
from orarium_engine.search import SolveOptions, solve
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
