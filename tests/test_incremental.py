"""Dataset-free tests for the incremental evaluator and search fixes."""

from __future__ import annotations

import itertools
import time

from orarium_engine.context import EngineContext
from orarium_engine.patterns import assign_patterns
from orarium_engine.search import SolveOptions, simulated_annealing

from .factories import make_problem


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
    pairs = list(itertools.combinations(common, 2))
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


def test_incremental_scoring_matches_full_with_studio_preferences_and_section_cap():
    problem = make_problem()
    problem.rules.update(min_days_per_section=3, lunch_preference_slot=4, max_section_daily_slots=3)
    problem.teachers[0].preferences = {"preferred_days": ["Mon"], "avoid_slots": [4]}
    assign_patterns(problem)
    ctx = EngineContext(problem)
    placements = ctx.construct(seed=7)
    assert placements is not None
    state = ctx.build_state(placements)
    assert_scores_equal(ctx.evaluate(placements), ctx._score_state(state, len(placements)))
    for key in list(placements)[:5]:
        old = placements[key]
        for new in ctx.domains[key][:10]:
            full = ctx.evaluate({**placements, key: new})
            incremental = ctx.evaluate_move(placements, state, key, old, new)
            assert_scores_equal(full, incremental)
