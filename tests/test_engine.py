# ============================================================================
# ORARIUM ENGINE  ·  PHASE 20 / 20  ·  Regression suite
# File: test_engine.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Lock in the engine behaviour with tests that exercise import, solve, verify and repair.
#
# DESIGN NOTES
# - 16 tests cover the real workbook and the synthetic adapters.
# - This file closes the engine-only repository: the product repo comes later.
# ============================================================================

"""Regression tests for the timetable engine on the real university workbook."""

from __future__ import annotations

import copy
from collections import defaultdict
from pathlib import Path

import pytest

from orarium_engine.baseline import build_baseline_schedule
from orarium_engine.context import EngineContext
from orarium_engine.importer import import_real_workbook
from orarium_engine.models import Problem, Room, Schedule
from orarium_engine.patterns import assign_patterns
from orarium_engine.search import SolveOptions, solve
from orarium_engine.synthetic import import_synthetic_problem
from orarium_engine.verifier import verify_summary

WORKBOOK = "Finalize Timetable Fall 2026.xlsx"


@pytest.fixture(scope="module")
# --- PHASE 20 · def problem: engine stage marker ---
def problem():
    if not Path(WORKBOOK).exists():
        pytest.skip(f"dataset not present: {WORKBOOK}")
    p, report = import_real_workbook(WORKBOOK)
    assert report.warnings == []
    return p


@pytest.fixture(scope="module")
# --- PHASE 20 · def solved: engine stage marker ---
def solved(problem):
    return solve(problem, SolveOptions(
        seed=42, time_limit_sec=15.0, pattern_variants=1,
        tabu_iterations=120, neighborhood=8, lns_iterations=40,
    ))


# --- PHASE 20 · def test_import_shape: engine stage marker ---


def test_import_shape(problem):
    assert len(problem.sections) == 22
    assert len(problem.offerings) == 180
    assert sum(len(o.block_pattern) for o in problem.offerings) == 244
    assert len(problem.rooms) == 16
    assert len({r.room_id for r in problem.rooms}) == 16
    assert len({o.offering_id for o in problem.offerings}) == 180
    assert len({c.course_id for c in problem.courses}) == len(problem.courses)


# --- PHASE 20 · def test_problem_json_roundtrip: engine stage marker ---


def test_problem_json_roundtrip(problem, tmp_path):
    path = tmp_path / "problem.json"
    problem.save(path)
    loaded = Problem.load(path)
    assert loaded.to_dict() == problem.to_dict()


# --- PHASE 20 · def test_no_empty_domains_after_patterns: engine stage marker ---


def test_no_empty_domains_after_patterns(problem):
    assign_patterns(problem, seed=42, variant=0)
    ctx = EngineContext(problem)
    pre = ctx.precheck()
    assert pre["empty_domains"] == {}
    assert pre["blocks"] == 244


# --- PHASE 20 · def test_solution_is_hard_feasible: engine stage marker ---


def test_solution_is_hard_feasible(solved):
    summary = verify_summary(solved.problem, solved.schedule)
    assert summary["hard_violations"] == 0, summary
    assert solved.evaluation.hard == 0


# --- PHASE 20 · def test_solution_respects_room_locks_and_types: engine stage marker ---


def test_solution_respects_room_locks_and_types(solved):
    problem = solved.problem
    course_map = problem.course_map
    room_map = {r.room_id: r for r in problem.rooms}
    for p in solved.schedule.placements:
        offering = next(o for o in problem.offerings if o.offering_id == p.offering_id)
        course = course_map[offering.course_id]
        if p.room_id is None:
            assert course.mode == "online", (offering.offering_id, course.course_id)
            continue
        if course.course_type == "theory":
            assert room_map[p.room_id].type == "lecture", (offering.offering_id, p.room_id)
        if course.course_id in {"GSL 113", "CEL 122"}:
            assert p.room_id == "E-L", (course.course_id, p.room_id)


# --- PHASE 20 · def test_four_day_compliance: engine stage marker ---


def test_four_day_compliance(solved):
    problem = solved.problem
    offering_map = {o.offering_id: o for o in problem.offerings}
    used = defaultdict(set)
    for p in solved.schedule.placements:
        for sid in offering_map[p.offering_id].section_ids:
            used[sid].add(p.day)
    for s in problem.sections:
        assert len(used[s.section_id]) <= s.target_days, (s.section_id, used[s.section_id])


# --- PHASE 20 · def test_blocked_windows_and_lab_windows: engine stage marker ---


def test_blocked_windows_and_lab_windows(solved):
    problem = solved.problem
    ctx = EngineContext(problem)
    blocked = ctx.blocked
    windows = {tuple(w) for w in ctx.lab_windows}
    for p in solved.schedule.placements:
        assert not any((p.day, s) in blocked for s in p.slots), (p.offering_id, p.day, p.slots)
        block = ctx.block_map[(p.offering_id, p.block_index)]
        if block.course_type == "lab" and block.duration == 3:
            assert tuple(p.slots) in windows


# --- PHASE 20 · def test_shared_class_merging: engine stage marker ---


def test_shared_class_merging(problem):
    shared = [o for o in problem.offerings if len(o.section_ids) > 1]
    assert shared, "expected shared classes from the real workbook"
    # BSCS 6A + 7B share CSC 341 / CSL 341.
    assert any(
        set(o.section_ids) >= {"BSCS-S6A", "BSCS-S7B"} for o in shared
    )


# --- PHASE 20 · def test_baseline_failures: engine stage marker ---


def test_baseline_failures(problem):
    baseline = build_baseline_schedule(problem)
    summary = verify_summary(problem, baseline)
    assert summary["hard_violations"] > 0
    assert summary["by_type"].get("ROOM_OVERLAP", 0) >= 1
    assert summary["by_type"].get("ROOM_TYPE", 0) >= 7
    assert summary["by_type"].get("SECTION_DAYS", 0) >= 8
    assert any("NW-L" in str(v.get("key")) for v in summary["violations"]
               if v["type"] == "ROOM_OVERLAP")


# --- PHASE 20 · def test_remove_electronics_lab_is_diagnosed: engine stage marker ---


def test_remove_electronics_lab_is_diagnosed(problem):
    p = copy.deepcopy(problem)
    p.rooms = [r for r in p.rooms if r.room_id != "E-L"]
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    pre = ctx.precheck()
    assert pre["empty_domains"], "removing E-L must make hardware labs infeasible"
    empty_offerings = {key[0] for key in pre["empty_domains"]}
    assert any("GSL113" in oid or "CEL122" in oid for oid in empty_offerings)


# --- PHASE 20 · def test_add_electronics_lab_is_used: engine stage marker ---


def test_add_electronics_lab_is_used(problem):
    p = copy.deepcopy(problem)
    p.rooms.append(Room("E-L2", "Electronics Lab 2", "lab", "electronics", 50,
                        ["electronics", "physics_equipment"]))
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    for oid in ("OFF-BSCS-S1A-GSL113", "OFF-BSAI-S1A-GSL113"):
        key = (oid, 0)
        if key in ctx.domains:
            assert any(pl.room_id == "E-L2" for pl in ctx.domains[key])


# --- PHASE 20 · def test_capacity_filter: engine stage marker ---


def test_capacity_filter(problem):
    p = copy.deepcopy(problem)
    for r in p.rooms:
        if r.room_id == "FT4":
            r.capacity = 10
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    big_section_blocks = [
        b for b in ctx.blocks
        if b.student_count > 10 and b.required_room_type == "lecture"
    ]
    assert big_section_blocks
    for block in big_section_blocks[:20]:
        assert all(pl.room_id != "FT4" for pl in ctx.domains[block.key])


# --- PHASE 20 · def test_construction_is_deterministic: engine stage marker ---


def test_construction_is_deterministic(problem):
    p = copy.deepcopy(problem)
    assign_patterns(p, seed=7, variant=0)
    ctx = EngineContext(p)
    a = ctx.construct(seed=7, max_restarts=10)
    b = ctx.construct(seed=7, max_restarts=10)
    assert a is not None and b is not None
    sig_a = {k: (v.day, v.start_slot, v.room_id) for k, v in a.items()}
    sig_b = {k: (v.day, v.start_slot, v.room_id) for k, v in b.items()}
    assert sig_a == sig_b


# --- PHASE 20 · def test_verifier_catches_bad_moves: engine stage marker ---


def test_verifier_catches_bad_moves(problem, solved):
    bad = copy.deepcopy(solved.schedule)
    p = bad.placements[0]
    p.day, p.slots = "Fri", [5]
    p.start_slot = 5
    p.duration = 1
    summary = verify_summary(solved.problem, bad)
    assert summary["hard_violations"] > 0


# --- PHASE 20 · def test_synthetic_105_course_dataset_imports: engine stage marker ---


def test_synthetic_105_course_dataset_imports():
    if not Path("dataset_1_constraints.json").exists():
        pytest.skip("dataset not present: dataset_1_constraints.json")
    p = import_synthetic_problem("dataset_1_constraints.json")
    assert len(p.sections) == 18
    assert len(p.courses) == 105
    assert len(p.teachers) == 40
    assert len(p.rooms) == 14
    assert len(p.offerings) == 97
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    assert ctx.precheck()["empty_domains"] == {}


# --- PHASE 20 · def test_schedule_json_roundtrip: engine stage marker ---


def test_schedule_json_roundtrip(solved, tmp_path):
    path = tmp_path / "schedule.json"
    solved.schedule.save(path)
    loaded = Schedule.load(path)
    assert loaded.to_dict() == solved.schedule.to_dict()
