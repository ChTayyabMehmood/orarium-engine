"""Dataset-free tests for the incremental evaluator and search fixes."""

from __future__ import annotations

import time

from orarium_engine.context import EngineContext
from orarium_engine.models import (
    Course, Offering, Problem, Room, Section, SlotWindow, Teacher, TimeGrid,
)
from orarium_engine.patterns import assign_patterns
from orarium_engine.search import SolveOptions, simulated_annealing


def make_problem() -> Problem:
    slots = [
        {"slot_id": i, "start": f"{8 + i // 2:02d}:00", "end": f"{8 + i // 2:02d}:55"}
        for i in range(9)
    ]
    grid = TimeGrid(
        days=["Mon", "Tue", "Wed", "Thu", "Fri"],
        slots=slots,
        lab_windows=[[0, 1, 2], [3, 4, 5], [6, 7, 8]],
        blocked=[SlotWindow("Fri", [5], "prayer"), SlotWindow("Wed", [7], "event")],
    )
    rooms = [
        Room("R1", "Lecture 1", "lecture", capacity=50),
        Room("R2", "Lecture 2", "lecture", capacity=50),
        Room("L1", "Lab", "lab", "computing", capacity=40, features=["computing"]),
    ]
    teachers = [
        Teacher("T1", "Dr. A", preferences={"avoid_slots": [8]}),
        Teacher("T2", "Dr. B"),
        Teacher("T3", "Dr. C"),
    ]
    sections = [Section(f"S{i}", "BSCS", 1, f"BSCS 1{i}", 30, 3) for i in (1, 2, 3)]
    courses = [
        Course("C1", "CS101", "Intro", 3, "theory", [2], "lecture"),
        Course("C2", "CS102", "Math", 3, "theory", [2], "lecture"),
        Course("C3", "CSL101", "Lab", 3, "lab", [3], "lab",
               required_features=["computing"], lab_category="computing"),
        Course("C4", "CS103", "Split", 3, "theory", [2, 1], "lecture"),
    ]
    offerings = []
    for i in (1, 2, 3):
        offerings += [
            Offering(f"C1-S{i}", "C1", [f"S{i}"], "T1", [2]),
            Offering(f"C2-S{i}", "C2", [f"S{i}"], "T2", [2]),
            Offering(f"C3-S{i}", "C3", [f"S{i}"], "T3", [3]),
        ]
    offerings.append(Offering("C4-S1", "C4", ["S1"], "T1", [2, 1]))
    return Problem("test-problem", grid, rooms, teachers, sections, courses, offerings)


def context_and_placements():
    p = make_problem()
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    placements = ctx.construct(seed=42, max_restarts=10)
    assert placements is not None
    return ctx, placements


def assert_scores_equal(full, inc):
    assert inc.total == full.total
    assert inc.hard == full.hard
    assert inc.soft == full.soft
    assert inc.components == full.components


def test_state_score_matches_full_evaluation():
    ctx, placements = context_and_placements()
    base = ctx.evaluate(placements)
    inc = ctx._score_state(ctx.build_state(placements), len(placements))
    assert_scores_equal(base, inc)

    key = next(iter(placements))
    old = placements[key]
    alt = next(p for p in ctx.domains[key] if (p.day, p.start_slot, p.room_id)
               != (old.day, old.start_slot, old.room_id))
    moved = dict(placements)
    moved[key] = alt
    full = ctx.evaluate(moved)

    state = ctx.build_state(placements)
    ctx._state_update(state, key, old, -1)
    ctx._state_update(state, key, alt, +1)
    inc = ctx._score_state(state, len(placements))
    assert_scores_equal(full, inc)


def test_evaluate_move_matches_full_evaluation():
    ctx, placements = context_and_placements()
    key = next(iter(placements))
    old = placements[key]
    alt = next(p for p in ctx.domains[key] if (p.day, p.start_slot, p.room_id)
               != (old.day, old.start_slot, old.room_id))
    full = ctx.evaluate({**placements, key: alt})

    state = ctx.build_state(placements)
    delta = ctx.evaluate_move(placements, state, key, old, alt)
    assert_scores_equal(full, delta)
    # the state must be restored exactly
    assert ctx._score_state(state, len(placements)).total == ctx.evaluate(placements).total


def test_s4_penalizes_consecutive_split_days():
    ctx, placements = context_and_placements()
    offering = next(o for o in ctx.p.offerings if len(o.block_pattern) > 1)
    keys = [b.key for b in ctx.offering_blocks[offering.offering_id]]
    def on(key, day):
        return next(p for p in ctx.domains[key] if p.day == day)

    common = sorted(
        {p.day for p in ctx.domains[keys[0]]} & {p.day for p in ctx.domains[keys[1]]},
        key=ctx.days.index,
    )
    pairs = list(zip(common, common[1:]))
    spaced_pair = next((a, b) for a, b in pairs if ctx.days.index(b) - ctx.days.index(a) > 1)
    consecutive_pair = next((a, b) for a, b in pairs if ctx.days.index(b) - ctx.days.index(a) == 1)

    trial = dict(placements)
    trial[keys[0]] = on(keys[0], spaced_pair[0])
    trial[keys[1]] = on(keys[1], spaced_pair[1])
    spaced = ctx.evaluate(trial).components["s4_course_spread"]
    trial[keys[0]] = on(keys[0], consecutive_pair[0])
    trial[keys[1]] = on(keys[1], consecutive_pair[1])
    consecutive = ctx.evaluate(trial).components["s4_course_spread"]
    assert consecutive > spaced


def test_sa_uses_own_iteration_budget():
    ctx, placements = context_and_placements()
    opts = SolveOptions(seed=7, sa_iterations=150, tabu_iterations=999)
    _, _, stats = simulated_annealing(ctx, placements, opts, deadline=time.perf_counter() + 2.0)
    assert stats["iterations"] > 0
    assert stats["iterations"] <= 150
