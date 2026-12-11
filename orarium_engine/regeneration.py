"""Regenerate selected blocks while preserving all other placements.

The caller's problem and schedule are never modified. A result is returned only
after the independent verifier accepts the complete timetable; otherwise a
:class:`~orarium_engine.diagnostics.SolveFailure` explains why.
"""

import random
import time
from collections import Counter

from .context import EngineContext
from .diagnostics import (
    INVALID_INPUT,
    PROTECTED_ILLEGAL,
    PROVEN_INFEASIBLE,
    SEARCH_INCOMPLETE,
    SolveFailure,
    proofs,
)
from .models import Placement, Problem, Schedule
from .search import SolveOptions, _schedule, tabu_search
from .validation import validate_problem
from .verifier import verify_summary

EXACT_NODE_LIMIT = 200_000


def _label(keys) -> str:
    return ", ".join(f"{oid} block {index + 1}" for oid, index in sorted(keys)[:10])


def _cells(ctx: EngineContext, key, place: Placement) -> list[tuple]:
    """Resources a placement occupies; two placements sharing one collide."""
    block = ctx.block_map[key]
    out = []
    for slot in place.slots:
        out.append(("teacher", block.teacher_id, place.day, slot))
        if place.room_id is not None:
            out.append(("room", place.room_id, place.day, slot))
        out.extend(("section", sid, place.day, slot) for sid in block.section_ids)
    if ctx.hard_distinct_course_days and block.pattern_len > 1:
        out.append(("course-day", block.offering_id, place.day))
    return out


def _exact_search(ctx: EngineContext, original: dict, movable: list, deadline: float,
                  existing: set):
    """Branch and bound over the movable blocks, minimising changed placements.

    Only placements that already existed in the caller's timetable count as a
    change. A new block has no original time, so any legal placement it takes
    is free; otherwise the solver can report a "minimal" repair that moved an
    existing class unnecessarily.
    """
    order = sorted(movable, key=lambda k: (len(ctx.domains[k]), k))
    values = {k: sorted(ctx.domains[k], key=lambda p: p != original[k]) for k in order}
    current = dict(original)
    taken: Counter = Counter()
    best = None
    best_changes = len(order) + 1
    nodes = 0

    def walk(index: int, changes: int) -> bool:
        nonlocal best, best_changes, nodes
        if index == len(order):
            if ctx.evaluate(current).hard == 0:
                best, best_changes = dict(current), changes
            return True
        key = order[index]
        for place in values[key]:
            nodes += 1
            if nodes > EXACT_NODE_LIMIT or (nodes % 128 == 0 and time.perf_counter() >= deadline):
                return False
            cost = changes + (key in existing and place != original[key])
            if cost >= best_changes:
                continue
            cells = _cells(ctx, key, place)
            if any(taken[c] for c in cells):
                continue
            current[key] = place
            taken.update(cells)
            finished = walk(index + 1, cost)
            taken.subtract(cells)
            if not finished:
                return False
        current[key] = original[key]
        return True

    exhausted = walk(0, 0)
    return best, exhausted


def regenerate(problem: Problem, schedule: Schedule, selected: set[tuple[str, int]],
               locked: set[tuple[str, int]], options: SolveOptions,
               avoid: set[tuple[str, int]] = frozenset()) -> tuple[Schedule, dict]:
    """Re-place the selected, unlocked blocks. Blocks in ``avoid`` must also
    leave their current day and start ("find another time")."""
    errors = validate_problem(problem)
    if errors:
        raise SolveFailure("Invalid timetable problem: " + "; ".join(errors), INVALID_INPUT)
    if schedule.problem_id != problem.problem_id:
        raise SolveFailure("Schedule does not belong to this problem.", INVALID_INPUT)
    start = time.perf_counter()
    deadline = start + options.time_limit_sec
    ctx = EngineContext(problem, deadline=deadline)
    original = {(p.offering_id, p.block_index): p for p in schedule.placements}
    expected = set(ctx.block_map)
    if len(original) != len(schedule.placements) or not set(original) <= expected:
        raise SolveFailure("The schedule contains unknown or repeated sessions.", INVALID_INPUT)
    missing = expected - set(original)
    if not missing <= selected - locked:
        raise SolveFailure("Every unplaced session must be selected and unlocked.", INVALID_INPUT)
    if not selected or not selected <= expected or not locked <= expected:
        raise SolveFailure("Select existing sessions and provide valid lock IDs.", INVALID_INPUT)
    movable = selected - locked
    if not movable:
        raise SolveFailure("All selected sessions are locked.", INVALID_INPUT)

    existing = movable - missing
    if not avoid <= existing:
        raise SolveFailure("Only selected, placed sessions can be asked to change time.", INVALID_INPUT)
    protected = {key: original[key] for key in expected - movable}
    illegal = ctx.pin(protected)
    if illegal:
        raise SolveFailure(
            f"Protected sessions are no longer legal: {_label(illegal)}. "
            "Expand the scope or unlock them.", PROTECTED_ILLEGAL,
            [{"code": "PROTECTED_ILLEGAL", "offering": o, "block": i} for o, i in illegal])
    for key in avoid:
        old = (original[key].day, original[key].start_slot)
        ctx.domains[key] = [p for p in ctx.domains[key] if (p.day, p.start_slot) != old]
    occupied = {cell for key, place in protected.items() for cell in _cells(ctx, key, place)}
    blocked = []
    for key in sorted(movable):
        ctx.domains[key] = [p for p in ctx.domains[key]
                            if not occupied.intersection(_cells(ctx, key, p))]
        ctx.domain_signatures[key] = {(p.day, p.start_slot, p.room_id) for p in ctx.domains[key]}
        if not ctx.domains[key]:
            blocked.append(key)
    if blocked:
        raise SolveFailure(
            f"No time or room is free for {_label(blocked)} without moving a protected session. "
            "Expand the scope or unlock sessions.", PROVEN_INFEASIBLE,
            [{"code": "SCOPE_BLOCKED", "offering": o, "block": i} for o, i in blocked])
    issues = proofs(ctx)
    if issues:
        raise SolveFailure("The selected scope cannot be scheduled. "
                           + " ".join(i["message"] for i in issues[:3]), PROVEN_INFEASIBLE, issues[:100])

    # A new block has no earlier placement; any legal one is its starting point.
    for key in sorted(missing):
        original[key] = ctx.domains[key][0]

    exact, exhausted = _exact_search(ctx, original, sorted(movable),
                                     start + 0.5 * options.time_limit_sec, existing)
    if exhausted and exact is None:
        raise SolveFailure(
            "Every combination of the selected sessions breaks a mandatory rule. "
            "Expand the scope or unlock sessions.", PROVEN_INFEASIBLE)

    def rank(placements, evaluation):
        return evaluation.hard, sum(placements[k] != original[k] for k in existing), evaluation.soft

    rng = random.Random(options.seed)
    best = dict(exact) if exact is not None else dict(original)
    for key in movable:
        if best[key] not in ctx.domains[key]:
            best[key] = rng.choice(ctx.domains[key])
    evaluation = ctx.evaluate(best)
    stats: dict = {"algorithm": "scoped-exact" if exhausted else "scoped-tabu"}
    stale = 0
    attempt = 0
    while time.perf_counter() < deadline and stale < 3:
        initial = dict(best)
        if attempt and evaluation.hard:
            for key in rng.sample(sorted(movable), max(1, len(movable) // 4)):
                initial[key] = rng.choice(ctx.domains[key])
        attempt_options = SolveOptions(**{**options.__dict__, "seed": options.seed + attempt * 7919})
        candidate, candidate_eval, search_stats = tabu_search(
            ctx, initial, attempt_options, deadline, original=original)
        attempt += 1
        if rank(candidate, candidate_eval) < rank(best, evaluation):
            best, evaluation, stale = candidate, ctx.evaluate(candidate), 0
            stats.update(search_stats)
        elif not evaluation.hard:
            stale += 1

    # Put back every moved block whose original placement still fits.
    for key in sorted(movable):
        if best[key] != original[key] and original[key] in ctx.domains[key]:
            trial = {**best, key: original[key]}
            trial_eval = ctx.evaluate(trial)
            if trial_eval.hard <= evaluation.hard:
                best, evaluation = trial, trial_eval

    result = _schedule(ctx, best, options, {**stats, "attempts_run": attempt})
    verification = verify_summary(problem, result)
    if verification["hard_violations"]:
        raise SolveFailure("No verified timetable was found within the selected scope and time budget. "
                           "This does not prove that none exists.", SEARCH_INCOMPLETE)
    if any(best[key] != original[key] for key in expected - movable):
        raise SolveFailure("Protected sessions changed during regeneration.", SEARCH_INCOMPLETE)
    changed = sum(best[k] != original[k] for k in existing)
    minimum = None if not exhausted else sum(exact[k] != original[k] for k in existing)
    return result, {"verification": verification, "changed": changed, "added": len(missing),
                    "minimal_change_proven": minimum is not None and changed == minimum,
                    "evaluation": evaluation.to_dict()}
