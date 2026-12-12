"""CP-SAT backend: model correctness, verifier parity and hybrid behaviour.

These tests are skipped as a group when the optional ``ortools`` extra is not
installed; the custom-only engine is covered by the rest of the suite.
"""

import json

import pytest

from orarium_engine import cpsat
from orarium_engine.context import EngineContext
from orarium_engine.diagnostics import PROVEN_INFEASIBLE, SolveFailure
from orarium_engine.models import (
    Course,
    Offering,
    Problem,
    Room,
    Schedule,
    Section,
    SlotWindow,
    Teacher,
    TimeGrid,
)
from orarium_engine.search import SolveOptions, solve
from orarium_engine.verifier import verify_summary

from .factories import make_problem

pytestmark = pytest.mark.skipif(not cpsat.available(), reason="ortools extra not installed")

FAST = {"time_limit_sec": 4.0, "restarts": 1, "pattern_variants": 1}


def _candidate_verified(result):
    summary = verify_summary(result.problem, result.schedule)
    return result.report["status"] == "verified_feasible" and summary["hard_violations"] == 0


def _single_slot_problem():
    """Two blocks that both must use Mon slot 1: infeasible by overlap."""
    problem = Problem(
        "infeasible",
        TimeGrid(["Mon"], [
            {"slot_id": 0, "start": "08:00", "end": "09:00"},
            {"slot_id": 1, "start": "09:00", "end": "10:00"},
        ], []),
        [Room("R1", "R1", "lecture", capacity=40)],
        [Teacher("T1", "T1", available_windows=[SlotWindow("Mon", [1])])],
        [Section("S1", "BSCS", 1, "BSCS 1A", 30, 1)],
        [Course("C1", "C1", "Course", 1, "theory", [1], "lecture",
                required_weekly_slots=1)],
        [Offering("A", "C1", ["S1"], "T1", [1]),
         Offering("B", "C1", ["S1"], "T1", [1])],
    )
    return problem


def test_cpsat_budget_keeps_a_custom_search_reserve():
    from orarium_engine.search import _cpsat_budget, _custom_reserve

    assert _custom_reserve(10.0) >= 2.0
    assert _cpsat_budget(SolveOptions(time_limit_sec=10.0), 10.0) <= 10.0 - _custom_reserve(10.0)
    assert _cpsat_budget(SolveOptions(time_limit_sec=60.0), 60.0) <= 45.0


def test_hybrid_solve_uses_cpsat_and_passes_the_verifier():
    result = solve(make_problem(), SolveOptions(seed=42, use_sa=True, **FAST))
    assert _candidate_verified(result)
    assert any("cpsat" in attempt for attempt in result.report["attempts"])
    assert result.schedule.solver["algorithm"].startswith("cpsat-")


def test_cpsat_candidate_matches_the_independent_verifier_on_several_seeds():
    for seed in (1, 7, 42):
        problem = make_problem()
        ctx = EngineContext(problem)
        outcome = cpsat.solve_feasibility(ctx, 5.0, seed=seed)
        assert outcome.status in (cpsat.FEASIBLE, cpsat.OPTIMAL)
        evaluation = ctx.evaluate(outcome.placements)
        summary = verify_summary(problem, Schedule(
            problem.problem_id,
            sorted(outcome.placements.values(), key=lambda p: (p.offering_id, p.block_index))))
        assert evaluation.hard == 0
        assert summary["hard_violations"] == 0


def test_locked_placements_are_kept_by_cpsat():
    problem = make_problem()
    first = solve(problem, SolveOptions(seed=1, use_cpsat=False, **FAST)).schedule
    locked = {(p.offering_id, p.block_index): p for p in first.placements[:3]}
    second = solve(problem, SolveOptions(seed=99, locked=locked, use_sa=True, **FAST))
    assert _candidate_verified(second)
    kept = {(p.offering_id, p.block_index): p for p in second.schedule.placements}
    assert all(kept[key] == place for key, place in locked.items())


def test_fixed_time_and_shared_sections_and_online_are_respected():
    problem = Problem(
        "shared-online",
        TimeGrid(["Mon", "Tue"], [
            {"slot_id": 0, "start": "08:00", "end": "09:00"},
            {"slot_id": 1, "start": "09:00", "end": "10:00"},
        ], []),
        [Room("R1", "R1", "lecture", capacity=100),
         Room("L1", "L1", "lab", capacity=40, features=["computing"])],
        [Teacher("T1", "T1", max_weekly_hours=10, max_daily_hours=4),
         Teacher("T2", "T2", max_weekly_hours=10, max_daily_hours=4)],
        [Section("S1", "BSCS", 1, "A", 40, 2),
         Section("S2", "BSCS", 1, "B", 40, 2)],
        [Course("C1", "C1", "Shared", 2, "theory", [1, 1], "lecture",
                required_weekly_slots=2),
         Course("C2", "C2", "Online", 2, "theory", [1, 1], "none",
                required_weekly_slots=2, mode="online")],
        [Offering("SH", "C1", ["S1", "S2"], "T1", [1, 1], fixed_time=["Mon", 0]),
         Offering("OL", "C2", ["S1"], "T2", [1, 1])],
        rules={"hard_4day": False, "max_days_per_section": 2,
               "hard_distinct_course_days": True},
    )
    result = solve(problem, SolveOptions(seed=3, use_sa=True, **FAST))
    assert _candidate_verified(result)
    placements = {(p.offering_id, p.block_index): p for p in result.schedule.placements}
    assert (placements[("SH", 0)].day, placements[("SH", 0)].start_slot) == ("Mon", 0)
    assert placements[("SH", 1)].day != "Mon" or placements[("SH", 1)].start_slot != 0
    assert all(p.room_id is None for key, p in placements.items() if key[0] == "OL")


def test_teacher_room_availability_is_never_violated():
    problem = make_problem()
    problem.teachers[0].unavailable = [SlotWindow("Mon", [0])]
    problem.rooms[0].unavailable = [SlotWindow("Tue", [1])]
    result = solve(problem, SolveOptions(seed=5, use_sa=True, **FAST))
    assert _candidate_verified(result)
    problem = result.problem
    ctx = EngineContext(problem)
    for p in result.schedule.placements:
        assert ctx._teacher_ok(ctx.block_map[(p.offering_id, p.block_index)].teacher_id,
                               p.day, p.slots)
        if p.room_id is not None:
            assert ctx._room_ok(p.room_id, p.day, p.slots)


def test_cpsat_proves_infeasibility_when_the_model_is_complete():
    problem = _single_slot_problem()
    ctx = EngineContext(problem)
    outcome = cpsat.solve_feasibility(ctx, 5.0, seed=1)
    assert outcome.status == cpsat.INFEASIBLE


def test_hybrid_returns_a_proven_infeasible_partial_draft(monkeypatch):
    # Bypass the pre-flight necessary conditions so the CP-SAT proof path is
    # the one that decides, as it does for problems the proofs cannot catch.
    from orarium_engine import search as search_module
    monkeypatch.setattr(search_module, "proofs", lambda ctx: [])
    result = solve(_single_slot_problem(), SolveOptions(seed=1, **FAST))
    report = result.report
    assert report["status"] == "partial_draft"
    assert report["partial"] is True
    assert report["proven_infeasible"] is True
    assert len(result.schedule.placements) == 1
    assert len(report["unresolved"]) == 1
    assert report["unresolved"][0]["offering"] in ("A", "B")
    from orarium_engine.verifier import verify_partial
    assert verify_partial(result.problem, result.schedule)["conflict_violations"] == 0


def test_timeout_is_never_reported_as_infeasible():
    problem = make_problem()
    try:
        result = solve(problem, SolveOptions(seed=42, time_limit_sec=2.0,
                                             restarts=1, pattern_variants=1))
    except SolveFailure as failure:
        assert failure.status != PROVEN_INFEASIBLE
    else:
        assert result.report["status"] in ("verified_feasible", "violations")


def test_fallback_without_cpsat(monkeypatch):
    monkeypatch.setenv("ORARIUM_DISABLE_CPSAT", "1")
    result = solve(make_problem(), SolveOptions(seed=42, use_sa=True, **FAST))
    assert _candidate_verified(result)
    assert not result.schedule.solver["algorithm"].startswith("cpsat-")
    assert not any("cpsat" in attempt for attempt in result.report["attempts"])


def test_use_cpsat_flag_off_uses_the_custom_search_only():
    result = solve(make_problem(), SolveOptions(seed=42, use_cpsat=False, use_sa=True, **FAST))
    assert _candidate_verified(result)
    assert not result.schedule.solver["algorithm"].startswith("cpsat-")


def test_cpsat_models_the_hard_gap_cap():
    problem = Problem(
        "gap-cap",
        TimeGrid(["Mon"], [
            {"slot_id": i, "start": f"{8 + i:02d}:00", "end": f"{9 + i:02d}:00"}
            for i in range(4)
        ], []),
        [Room("R1", "R1", "lecture", capacity=40)],
        [Teacher("T1", "T1", available_windows=[
            SlotWindow("Mon", [0]), SlotWindow("Mon", [3])])],
        [Section("S1", "BSCS", 1, "BSCS 1A", 30, 1)],
        [Course("C1", "C1", "Course", 1, "theory", [1], "lecture",
                required_weekly_slots=1)],
        [Offering("A", "C1", ["S1"], "T1", [1]),
         Offering("B", "C1", ["S1"], "T1", [1])],
        rules={"hard_gap_cap": True, "gap_target_slots": 0, "hard_4day": False},
    )
    assert cpsat.applicable(problem)
    ctx = EngineContext(problem)
    # Both blocks can only use slots 0 or 3, which would leave one empty period
    # between them: exactly the run the hard cap forbids.
    outcome = cpsat.solve_feasibility(ctx, 5.0, seed=1)
    assert outcome.status == cpsat.INFEASIBLE


def test_cpsat_candidate_obeys_the_hard_gap_cap():
    problem = Problem(
        "gap-cap-feasible",
        TimeGrid(["Mon"], [
            {"slot_id": i, "start": f"{8 + i:02d}:00", "end": f"{9 + i:02d}:00"}
            for i in range(4)
        ], []),
        [Room("R1", "R1", "lecture", capacity=40)],
        [Teacher("T1", "T1")],
        [Section("S1", "BSCS", 1, "BSCS 1A", 30, 1)],
        [Course("C1", "C1", "Course", 1, "theory", [1], "lecture",
                required_weekly_slots=1)],
        [Offering("A", "C1", ["S1"], "T1", [1]),
         Offering("B", "C1", ["S1"], "T1", [1])],
        rules={"hard_gap_cap": True, "gap_target_slots": 0, "hard_4day": False},
    )
    ctx = EngineContext(problem)
    outcome = cpsat.solve_feasibility(ctx, 5.0, seed=1)
    assert outcome.status in (cpsat.FEASIBLE, cpsat.OPTIMAL)
    summary = verify_summary(problem, Schedule(problem.problem_id, sorted(
        outcome.placements.values(), key=lambda p: (p.offering_id, p.block_index))))
    assert summary["hard_violations"] == 0


def test_cpsat_honours_a_nonzero_gap_target():
    problem = Problem(
        "gap-target-one",
        TimeGrid(["Mon"], [
            {"slot_id": i, "start": f"{8 + i:02d}:00", "end": f"{9 + i:02d}:00"}
            for i in range(5)
        ], []),
        [Room("R1", "R1", "lecture", capacity=40)],
        [Teacher("T1", "T1", available_windows=[SlotWindow("Mon", [0])]),
         Teacher("T2", "T2", available_windows=[SlotWindow("Mon", [1, 2, 3])])],
        [Section("S1", "BSCS", 1, "BSCS 1A", 30, 1)],
        [Course("C1", "C1", "Course 1", 1, "theory", [1], "lecture",
                required_weekly_slots=1),
         Course("C2", "C2", "Course 2", 1, "theory", [1], "lecture",
                required_weekly_slots=1)],
        [Offering("A", "C1", ["S1"], "T1", [1]),
         Offering("B", "C2", ["S1"], "T2", [1])],
        rules={"hard_gap_cap": True, "gap_target_slots": 1, "hard_4day": False},
    )
    ctx = EngineContext(problem)
    outcome = cpsat.solve_feasibility(ctx, 5.0, seed=1)
    assert outcome.status in (cpsat.FEASIBLE, cpsat.OPTIMAL)
    summary = verify_summary(problem, Schedule(problem.problem_id, sorted(
        outcome.placements.values(), key=lambda p: (p.offering_id, p.block_index))))
    assert summary["hard_violations"] == 0
    b = next(p for (oid, _), p in outcome.placements.items() if oid == "B")
    assert b.start_slot != 3  # that would leave a two-period gap, above the cap


def test_hybrid_uses_cpsat_with_the_hard_gap_cap():
    problem = make_problem()
    problem.rules["hard_gap_cap"] = True
    result = solve(problem, SolveOptions(seed=42, **FAST))
    assert _candidate_verified(result)
    assert any("cpsat" in attempt for attempt in result.report["attempts"])


def test_candidate_and_incumbent_never_lost_to_a_worse_polish():
    problem = make_problem()
    ctx = EngineContext(problem)
    outcome = cpsat.solve_feasibility(ctx, 5.0, seed=7)
    assert outcome.status in (cpsat.FEASIBLE, cpsat.OPTIMAL)
    # A long polish run must not return a hard-infeasible candidate from a
    # feasible start (the search always keeps the best (hard, soft)).
    result = solve(problem, SolveOptions(seed=7, use_sa=True, time_limit_sec=5.0,
                                         restarts=1, pattern_variants=1))
    assert _candidate_verified(result)
    assert result.report["evaluation"]["hard"] == 0


def test_incumbent_inputs_are_never_mutated():
    problem = make_problem()
    before = problem.to_dict()
    solve(problem, SolveOptions(seed=9, **FAST))
    assert problem.to_dict() == before


def _pigeonhole_problem():
    """Pre-flight passes, but no complete week exists (consecutive cap)."""
    return Problem(
        "consecutive",
        TimeGrid(["Mon"], [
            {"slot_id": i, "start": f"{8 + i:02d}:00", "end": f"{9 + i:02d}:00"} for i in range(4)
        ], []),
        [Room("R1", "R1", "lecture", capacity=80)],
        [Teacher("T1", "T1", max_weekly_hours=10, max_daily_hours=5, max_consecutive_hours=2)],
        [Section("S1", "BSCS", 1, "BSCS 1A", 30, 1)],
        [Course("C1", "C1", "First", 2, "theory", [2], "lecture", required_weekly_slots=2),
         Course("C2", "C2", "Second", 2, "theory", [2], "lecture", required_weekly_slots=2)],
        [Offering("A", "C1", ["S1"], "T1", [2]),
         Offering("B", "C2", ["S1"], "T1", [2])],
        rules={"hard_4day": False, "max_days_per_section": 1, "hard_teacher_daily_cap": False},
    )


def test_max_coverage_places_everything_when_a_complete_week_exists():
    problem = make_problem()
    ctx = EngineContext(problem)
    outcome = cpsat.solve_max_coverage(ctx, 5.0, seed=3)
    assert outcome.status in (cpsat.FEASIBLE, cpsat.OPTIMAL)
    assert outcome.covered_blocks == len(ctx.blocks)
    assert outcome.complete_problem_infeasible is False


def test_max_coverage_keeps_the_most_blocks_and_proves_the_rest_impossible():
    from orarium_engine.diagnostics import preflight
    problem = _pigeonhole_problem()
    assert preflight(problem)["status"] != "proven_infeasible"
    ctx = EngineContext(problem)
    outcome = cpsat.solve_max_coverage(ctx, 5.0, seed=3)
    assert outcome.status == cpsat.OPTIMAL
    assert outcome.covered_blocks == 1
    assert outcome.complete_problem_infeasible is True


def test_search_returns_a_usable_partial_draft_with_actionable_evidence():
    from orarium_engine.verifier import verify_partial
    result = solve(_pigeonhole_problem(), SolveOptions(seed=3, **FAST))
    report = result.report
    assert report["status"] == "partial_draft"
    assert report["partial"] is True
    assert report["proven_infeasible"] is True
    assert report["coverage"]["placed_blocks"] == 1
    assert report["coverage"]["optimal"] is True
    summary = verify_partial(result.problem, result.schedule)
    assert summary["conflict_violations"] == 0
    assert summary["missing_blocks"] == 1
    [evidence] = report["unresolved"]
    assert evidence["teacher"] == "T1"
    assert evidence["domain_size"] >= 1
    assert evidence["days_available"] == ["Mon"]
    assert evidence["rooms_eligible"] == ["R1"]
    assert any("consecutive" in line for line in evidence["suspected"] + evidence["proven"])
    assert evidence["actions"]


def test_partial_draft_keeps_locked_placements():
    problem = _pigeonhole_problem()
    ctx = EngineContext(problem)
    locked = {("B", 0): ctx.domains[("B", 0)][0]}
    result = solve(problem, SolveOptions(seed=3, locked=locked, **FAST))
    assert result.report["status"] == "partial_draft"
    placed = {(p.offering_id, p.block_index): p for p in result.schedule.placements}
    assert placed[("B", 0)] == locked[("B", 0)]
    assert ("A", 0) not in placed


def test_partial_draft_is_served_as_200_and_never_as_a_final_timetable(server):
    from .test_studio_server import post
    problem = _pigeonhole_problem()
    status, result = post(server, {
        "schema": "orarium.solve.request.v1",
        "problem": json.loads(json.dumps(problem.to_dict())),
        "options": {"timeLimitSec": 4, "seed": 3},
    })
    assert status == 200, result
    assert result["partial"] is True
    assert result["report"]["status"] == "partial_draft"
    assert result["report"]["unresolved"]
    assert result["schedule"]["solver"]["stats"]["partial"] is True
