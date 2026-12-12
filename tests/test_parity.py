"""Regression tests for verifier/evaluator parity and slot-index fixes."""

from __future__ import annotations

from orarium_engine.context import EngineContext
from orarium_engine.models import (
    Course,
    Offering,
    Placement,
    Problem,
    Room,
    Section,
    SlotWindow,
    Teacher,
    TimeGrid,
)
from orarium_engine.verifier import verify_summary


def make_problem() -> Problem:
    grid = TimeGrid(
        days=["Mon", "Tue", "Wed", "Thu", "Fri"],
        slots=[{"slot_id": i, "start": f"{8+i:02d}:00", "end": f"{8+i:02d}:55"} for i in range(6)],
        lab_windows=[[0, 1, 2], [3, 4, 5]],
        blocked=[],
    )
    return Problem(
        problem_id="parity-test",
        time_grid=grid,
        rooms=[Room("R1", "R1", "lecture", capacity=50)],
        teachers=[Teacher("T1", "T1", preferences={"avoid_day": "Mon"})],
        sections=[Section("S1", "BSCS", 5, "BSCS-5A", 30, 5)],
        courses=[Course("C1", "C1", "Course 1", 3, "theory", [1], "lecture",
                        unavailable_slots=[SlotWindow("Mon", [0], "busy")])],
        offerings=[Offering("O1", "C1", ["S1"], "T1", [1])],
        rules={"hard_4day": False, "max_days_per_section": 5},
    )


def test_last_slot_is_dynamic():
    p = make_problem()
    ctx = EngineContext(p)
    assert ctx.last_slot_id == 5
    place = Placement("O1", 0, "Tue", 5, [5], "R1", 1)
    result = ctx.evaluate({("O1", 0): place})
    assert result.components["s7_last_slot_theory"] > 0


def test_allocation_room_restriction_applies_to_domain_and_verifier():
    from orarium_engine.models import Schedule
    p = make_problem()
    p.rooms.append(Room("R2", "R2", "lecture", capacity=50))
    p.offerings[0].required_room_ids = ["R2"]
    ctx = EngineContext(p)
    assert ctx.domains[("O1", 0)]
    assert {place.room_id for place in ctx.domains[("O1", 0)]} == {"R2"}
    wrong = Schedule(p.problem_id, [Placement("O1", 0, "Tue", 0, [0], "R1", 1)])
    assert any(v["type"] == "OFFERING_ROOM_LOCK" for v in verify_summary(p, wrong)["violations"])
    p.courses[0].required_room_ids = ["R1"]
    assert not EngineContext(p).domains[("O1", 0)]


def test_avoid_day_without_avoid_slots_is_scored():
    p = make_problem()
    ctx = EngineContext(p)
    mon = ctx.evaluate({("O1", 0): Placement("O1", 0, "Mon", 2, [2], "R1", 1)})
    tue = ctx.evaluate({("O1", 0): Placement("O1", 0, "Tue", 2, [2], "R1", 1)})
    assert mon.components["s3_teacher_pref"] > tue.components["s3_teacher_pref"]


def test_course_unavailability_is_verified_and_delta_matches():
    p = make_problem()
    ctx = EngineContext(p)
    place = Placement("O1", 0, "Mon", 0, [0], "R1", 1)
    full = ctx.evaluate({("O1", 0): place})
    state = ctx.build_state({("O1", 0): place})
    from orarium_engine.models import Placement as P
    other = P("O1", 0, "Tue", 1, [1], "R1", 1)
    delta = ctx.evaluate_move({("O1", 0): place}, state, ("O1", 0), place, other)
    assert full.hard == 1
    assert delta.hard == 0
    from orarium_engine.models import Schedule
    schedule = Schedule("parity-test", [place])
    assert any(v["type"] == "COURSE_UNAVAILABLE"
               for v in verify_summary(p, schedule)["violations"])


def test_full_and_incremental_scores_ignore_unscheduled_offerings():
    p = make_problem()
    p.rules["hard_distinct_course_days"] = True
    p.courses.append(Course("C2", "C2", "Unscheduled", 2, "theory", [1, 1], "none",
                            mode="unscheduled"))
    p.offerings.append(Offering("OU", "C2", ["S1"], "T1", [1, 1]))
    placements = {("O1", 0): Placement("O1", 0, "Tue", 0, [0], "R1", 1)}
    ctx = EngineContext(p)
    full = ctx.evaluate(placements)
    incremental = ctx._score_state(ctx.build_state(placements), len(placements))
    assert (full.hard, full.soft) == (incremental.hard, incremental.soft)


def test_visiting_teacher_preferences_cost_more_than_regular():
    p = make_problem()
    ctx = EngineContext(p)
    place = Placement("O1", 0, "Mon", 2, [2], "R1", 1)
    regular = ctx.evaluate({("O1", 0): place})
    assert regular.components["s3_teacher_pref"] > 0

    p.teachers[0].role = "VFM"
    visiting_ctx = EngineContext(p)
    visiting = visiting_ctx.evaluate({("O1", 0): place})
    assert visiting.components["s3_teacher_pref"] == 0
    assert visiting.components["s3_visiting_pref"] > regular.components["s3_teacher_pref"] * 5

    state = visiting_ctx.build_state({("O1", 0): place})
    incremental = visiting_ctx._score_state(state, 1)
    assert (visiting.hard, visiting.soft) == (incremental.hard, incremental.soft)
    assert visiting.components["s3_visiting_pref"] == incremental.components["s3_visiting_pref"]


def test_weekly_student_gap_excess_is_scored_and_matches_incremental():
    grid = TimeGrid(
        ["Mon"],
        [{"slot_id": i, "start": f"{8 + i:02d}:00", "end": f"{9 + i:02d}:00"} for i in range(6)],
        [],
        [],
    )
    sections = [Section("S1", "BSCS", 1, "BSCS-1A", 30, 1)]
    courses = [Course(f"C{i}", f"C{i}", f"Course {i}", 1, "theory", [1], "lecture",
                      required_weekly_slots=1) for i in range(1, 4)]
    offerings = [Offering(f"O{i}", f"C{i}", ["S1"], "T1", [1]) for i in range(1, 4)]
    problem = Problem(
        "weekly-gaps", grid, [Room("R1", "R1", "lecture", capacity=40)],
        [Teacher("T1", "T1")], sections, courses, offerings,
        rules={"student_gap_target": 1},
    )
    placements = {
        ("O1", 0): Placement("O1", 0, "Mon", 0, [0], "R1", 1),
        ("O2", 0): Placement("O2", 0, "Mon", 2, [2], "R1", 1),
        ("O3", 0): Placement("O3", 0, "Mon", 4, [4], "R1", 1),
    }
    ctx = EngineContext(problem)
    full = ctx.evaluate(placements)
    assert full.compactness["total_gaps"] == 2
    assert full.components["s20_weekly_gap_excess"] == 300
    incremental = ctx._score_state(ctx.build_state(placements), len(placements))
    assert full.soft == incremental.soft
    assert full.components["s20_weekly_gap_excess"] == incremental.components["s20_weekly_gap_excess"]


def test_type_specific_teacher_preference_changes_only_the_matching_soft_score():
    problem = make_problem()
    problem.teachers[0].preferences = {"type_prefer": {"theory": [{"day": "Tue", "slots": [0]}]}}
    ctx = EngineContext(problem)
    assert ctx._preference_units("T1", "Tue", [0], "theory") == 0
    assert ctx._preference_units("T1", "Tue", [1], "theory") == 1
    assert ctx._preference_units("T1", "Tue", [1], "lab") == 0
    assert ctx._teacher_ok("T1", "Tue", [1], "theory")
    problem.teachers[0].preferences["preferred_slots"] = [{"day": "Tue", "slots": [1]}]
    assert ctx._preference_units("T1", "Tue", [0], "theory") == 0
    assert ctx._preference_units("T1", "Tue", [0], "lab") == 1
