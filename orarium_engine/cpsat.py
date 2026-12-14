"""Optional CP-SAT solver backend for the Orarium engine.

This module builds a CP-SAT feasibility model from the engine's canonical
problem and its already-legal placement domains (:class:`EngineContext`), so
there is exactly one definition of per-block legality (availability, rooms,
lab windows, fixed times, locks, closures). The model adds only the
*cross-placement* mandatory rules: exactly-one placement per block, resource
overlaps, workload caps, section caps, distinct course days and the four-day
rule. Every returned candidate still has to pass the independent verifier.

OR-Tools is an optional dependency. Without it (or when a policy is not
modelled, see :func:`applicable`) the hybrid coordinator simply falls back to
the existing custom search. Importing this module never requires ortools to be
installed.
"""

from __future__ import annotations

import os
import time
from collections import defaultdict
from dataclasses import dataclass

try:  # pragma: no cover - exercised when the extra is (not) installed
    from ortools.sat.python import cp_model
except ImportError:  # pragma: no cover
    cp_model = None  # type: ignore[assignment]

from .context import EngineContext
from .models import Placement

FEASIBLE = "feasible"
OPTIMAL = "optimal"
INFEASIBLE = "infeasible"
UNKNOWN = "unknown"
MODEL_INVALID = "model_invalid"

_STATUS_MAP = {} if cp_model is None else {
    cp_model.OPTIMAL: OPTIMAL,
    cp_model.FEASIBLE: FEASIBLE,
    cp_model.INFEASIBLE: INFEASIBLE,
    cp_model.UNKNOWN: UNKNOWN,
    cp_model.MODEL_INVALID: MODEL_INVALID,
}


@dataclass
class CpSatResult:
    """One CP-SAT run: status plus (when feasible) a full placement dict."""

    status: str
    placements: dict[tuple[str, int], Placement] | None
    build_seconds: float
    solve_seconds: float
    first_feasible_sec: float | None = None
    branches: int = 0
    conflicts: int = 0
    # Maximum-coverage runs only:
    covered_blocks: int = 0
    covered_hours: int = 0
    total_blocks: int = 0
    complete_problem_infeasible: bool = False
    # Weighted-objective runs only. ``objective`` is the value of every soft
    # term the model represents; ``ctx.evaluate`` reports the same terms under
    # the same names. ``unmodelled`` lists soft terms left to the custom engine.
    objective: int | None = None
    best_bound: int | None = None
    modelled: tuple[str, ...] = ()
    unmodelled: tuple[str, ...] = ()
    # Repair runs only:
    changed: int = 0


class _FirstSolution(cp_model.CpSolverSolutionCallback if cp_model is not None else object):
    """Records when the first feasible solution was found (true time-to-first)."""

    def __init__(self, started: float):
        if cp_model is not None:
            super().__init__()
        self.started = started
        self.first_sec: float | None = None

    def on_solution_callback(self) -> None:  # pragma: no cover - callback
        if self.first_sec is None:
            self.first_sec = time.perf_counter() - self.started


class _StopWhenComplete(cp_model.CpSolverSolutionCallback if cp_model is not None else object):
    """Stops the coverage search as soon as every teaching block is placed.

    The coverage objective is lexicographic with a known weight, so any
    objective value at or above ``threshold`` can only be a full-coverage
    solution (see ``solve_max_coverage``). This check is O(1) per solution.
    """

    def __init__(self, threshold: int):
        if cp_model is not None:
            super().__init__()
        self.threshold = threshold
        self.first_sec: float | None = None
        self.started = time.perf_counter()

    def on_solution_callback(self) -> None:  # pragma: no cover - callback
        if self.first_sec is None:
            self.first_sec = time.perf_counter() - self.started
        if self.ObjectiveValue() >= self.threshold:
            self.StopSearch()


class _StopFirstSolution(_FirstSolution if cp_model is not None else object):
    """First-valid only: stop the search at the first feasible solution."""

    def __init__(self, started: float):
        super().__init__(started)

    def on_solution_callback(self) -> None:  # pragma: no cover - callback
        super().on_solution_callback()
        self.StopSearch()


def available() -> bool:
    """True when the optional OR-Tools CP-SAT extra is installed."""
    return cp_model is not None


def workers() -> int:
    """CPU-aware worker count, capped to avoid oversubscription."""
    raw = os.environ.get("ORARIUM_CPSAT_WORKERS")
    if raw:
        return max(1, int(raw))
    return min(os.cpu_count() or 4, 8)


def memory_limit_mb() -> int | None:
    """Optional CP-SAT memory cap for memory-constrained (cloud) hosts.

    Unset means no cap. A configured value lets a cloud deployment stop a
    model that would otherwise grow past its container limit; the run then
    reports its real status (usually ``unknown``), never a false optimum.
    """
    raw = os.environ.get("ORARIUM_CPSAT_MAX_MEMORY_MB")
    if not raw:
        return None
    try:
        return max(64, int(raw))
    except ValueError:
        return None


def _configure(solver, time_limit_sec: float, seed: int, worker_count: int | None) -> None:
    solver.parameters.max_time_in_seconds = max(0.1, time_limit_sec)
    solver.parameters.random_seed = seed % (2**31)
    solver.parameters.num_search_workers = max(1, worker_count or workers())
    solver.parameters.log_search_progress = False
    limit = memory_limit_mb()
    if limit:
        solver.parameters.max_memory_in_mb = limit


def applicable(problem) -> bool:
    """Whether CP-SAT models this problem completely.

    Every mandatory rule is represented by the placement domains or the
    cross-placement model, including the hard section gap cap. Keeping this
    gate explicit lets a future unmodelled rule opt out without silently
    producing a CP-SAT candidate that the verifier rejects.
    """
    return True


def _signature(place: Placement) -> tuple:
    return (place.day, place.start_slot, place.room_id)


def _any_of(model, variables, name):
    """A Boolean that is true when at least one variable in ``variables`` is."""
    if not variables:
        return 0
    if len(variables) == 1:
        return variables[0]
    result = model.NewBoolVar(name)
    model.AddMaxEquality(result, variables)
    return result


def _add_section_gap_caps(ctx: EngineContext, model, section_occ) -> None:
    """Model the hard section gap cap exactly as the verifier reads it.

    A gap is a run of open periods between a section's first and last class on
    one day. A run longer than ``gap_target`` is forbidden. For every window of
    ``target + 1`` consecutive open periods, a class before the window, a class
    after it and an empty window cannot all be true. Windows at the start or end
    of a day are skipped because gaps outside the first/last class do not count.
    Blocked periods split the day and are not gaps.
    """
    target = int(ctx.gap_target)
    slot_ids = sorted(ctx.slot_ids)
    for section in ctx.p.sections:
        sid = section.section_id
        for day in ctx.days:
            segment: list[int] = []

            def constrain(open_slots: list[int], sid: str = sid, day: str = day) -> None:
                if target < 0 or len(open_slots) <= target + 1:
                    return
                for start in range(len(open_slots) - target):
                    before = open_slots[:start]
                    window = open_slots[start:start + target + 1]
                    after = open_slots[start + target + 1:]
                    if not before or not after:
                        continue
                    before_used = _any_of(
                        model, [var for slot in before
                                for var in section_occ.get((sid, day, slot), [])],
                        f"gap_before_{sid}_{day}_{start}")
                    window_used = _any_of(
                        model, [var for slot in window
                                for var in section_occ.get((sid, day, slot), [])],
                        f"gap_window_{sid}_{day}_{start}")
                    after_used = _any_of(
                        model, [var for slot in after
                                for var in section_occ.get((sid, day, slot), [])],
                        f"gap_after_{sid}_{day}_{start}")
                    # Not (class before AND empty window AND class after).
                    model.Add(before_used + after_used - window_used <= 1)

            for slot in slot_ids:
                if (day, slot) in ctx.blocked:
                    constrain(segment)
                    segment = []
                else:
                    segment.append(slot)
            constrain(segment)


def _build(ctx: EngineContext, model, allow_omission: bool):
    """Add the cross-placement mandatory rules to ``model``.

    One definition is shared by the complete and the maximum-coverage models:
    with ``allow_omission`` each block may stay unplaced (for a partial draft),
    but every *placed* session still obeys every mandatory rule.
    """
    x: dict[tuple[str, int], list] = {}
    omitted: dict[tuple[str, int], object] = {}
    teacher_occ: dict[tuple, list] = defaultdict(list)
    room_occ: dict[tuple, list] = defaultdict(list)
    section_occ: dict[tuple, list] = defaultdict(list)
    teacher_day_places: dict[tuple[str, str], list] = defaultdict(list)
    section_day_places: dict[tuple[str, str], list] = defaultdict(list)
    offering_day_places: dict[tuple[str, str], list] = defaultdict(list)

    for key, domain in ctx.domains.items():
        block = ctx.block_map[key]
        variables = [model.NewBoolVar(f"x_{key[0]}_{key[1]}_{i}") for i in range(len(domain))]
        x[key] = variables
        if allow_omission:
            omitted[key] = model.NewBoolVar(f"omit_{key[0]}_{key[1]}")
            model.AddExactlyOne([*variables, omitted[key]])
        else:
            model.AddExactlyOne(variables)
        for i, place in enumerate(domain):
            var = variables[i]
            for slot in place.slots:
                teacher_occ[(block.teacher_id, place.day, slot)].append(var)
                if place.room_id is not None:
                    room_occ[(place.room_id, place.day, slot)].append(var)
                for sid in block.section_ids:
                    section_occ[(sid, place.day, slot)].append(var)
            teacher_day_places[(block.teacher_id, place.day)].append((key, i, block.duration))
            for sid in block.section_ids:
                section_day_places[(sid, place.day)].append((key, i, block.duration))
            offering_day_places[(block.offering_id, place.day)].append((key, i))

    # Resource conflicts: a teacher, room or section occupies a slot at most once.
    for occupancy in (teacher_occ, room_occ, section_occ):
        for variables in occupancy.values():
            if len(variables) > 1:
                model.Add(sum(variables) <= 1)

    # Teacher workload: weekly cap, daily cap, and consecutive-run cap.
    if ctx.hard_teacher_cap:
        weekly: dict[str, list] = defaultdict(list)
        for (tid, _day), items in teacher_day_places.items():
            weekly[tid].extend((key, i, duration) for key, i, duration in items)
        for tid, items in weekly.items():
            teacher = ctx.teachers.get(tid)
            if teacher is not None:
                model.Add(sum(duration * x[key][i] for key, i, duration in items)
                          <= teacher.max_weekly_hours)

    if ctx.hard_teacher_daily:
        for (tid, day), items in teacher_day_places.items():
            teacher = ctx.teachers.get(tid)
            cap = min(ctx.max_daily, teacher.max_daily_hours) if teacher is not None else ctx.max_daily
            model.Add(sum(duration * x[key][i] for key, i, duration in items) <= cap)

    for tid in ctx.consecutive_caps:
        cap = int(ctx.consecutive_caps[tid])
        for day in ctx.days:
            busy = []
            for slot in ctx.slot_ids:
                covering = teacher_occ.get((tid, day, slot))
                if not covering:
                    busy.append(0)
                else:
                    busy_var = model.NewBoolVar(f"b_{tid}_{day}_{slot}")
                    model.AddMaxEquality(busy_var, covering)
                    busy.append(busy_var)
            for start in range(len(busy) - cap):
                window = busy[start:start + cap + 1]
                if any(isinstance(item, int) for item in window) or len(window) <= cap:
                    continue
                model.Add(sum(window) <= cap)

    # Section caps: daily slots and, when the four-day rule is hard, day count.
    if ctx.max_section_daily is not None:
        cap = int(ctx.max_section_daily)
        for items in section_day_places.values():
            model.Add(sum(duration * x[key][i] for key, i, duration in items) <= cap)

    if ctx.hard_gap_cap:
        _add_section_gap_caps(ctx, model, section_occ)

    if ctx.hard_4day:
        for section in ctx.sections.values():
            used_vars = []
            for day in ctx.days:
                covering = section_day_places.get((section.section_id, day))
                if not covering:
                    continue
                used = model.NewBoolVar(f"used_{section.section_id}_{day}")
                model.AddMaxEquality(used, [x[key][i] for key, i, _d in covering])
                used_vars.append(used)
            model.Add(sum(used_vars) <= int(section.target_days))

    # A split course's blocks must fall on different days when that is hard.
    if ctx.hard_distinct_course_days:
        for offering_id, blocks in ctx.offering_blocks.items():
            if len(blocks) <= 1:
                continue
            for day in ctx.days:
                variables = [x[key][i] for key, i in offering_day_places.get((offering_id, day), [])]
                if len(variables) > 1:
                    model.Add(sum(variables) <= 1)

    return x, omitted, {
        "teacher_occ": teacher_occ,
        "room_occ": room_occ,
        "section_occ": section_occ,
        "teacher_day_places": teacher_day_places,
        "section_day_places": section_day_places,
        "offering_day_places": offering_day_places,
    }


def build_model(ctx: EngineContext):
    """Build the CP-SAT feasibility model and its placement variable table.

    Returns ``(model, x)`` where ``x[key][i]`` is the boolean variable for
    ``ctx.domains[key][i]``.
    """
    model = cp_model.CpModel()
    x, _omitted, _occ = _build(ctx, model, allow_omission=False)
    return model, x


def _soft_proxy(ctx: EngineContext, key, place: Placement) -> int:
    """Placement-local part of the engine's soft score, used to rank drafts.

    Only terms that depend on one placement alone are counted (teacher
    preference misses, last-period theory, seat slack). Day-level gap and
    fairness terms are not modelled here; a draft can be improved later in the
    Studio with ordinary editing and selective regeneration.
    """
    weights = ctx.weights
    block = ctx.block_map[key]
    value = weights.get("s3_teacher_pref", 10) * ctx._preference_units(
        block.teacher_id, place.day, place.slots, block.course_type)
    if block.course_type == "theory" and ctx.last_slot_id in place.slots:
        value += weights.get("s7_last_slot_theory", 6)
    if place.room_id is not None:
        room = ctx.rooms.get(place.room_id)
        if room is not None:
            value += weights.get("s11_room_fit", 2) * max(0, room.capacity - block.student_count)
    return max(0, value)


def solve_max_coverage(ctx: EngineContext, time_limit_sec: float, seed: int = 42,
                       stop_when_complete: bool = True,
                       worker_count: int | None = None) -> CpSatResult:
    """Place as many teaching blocks as the mandatory rules allow.

    The objective is lexicographic: first the placed contact hours, then the
    number of placed blocks, then the placement-local soft proxy. Every placed
    session obeys the same mandatory constraints as the complete model; a block
    may only be omitted, never conflicting.
    """
    build_start = time.perf_counter()
    model = cp_model.CpModel()
    x, _omitted, _occ = _build(ctx, model, allow_omission=True)

    soft: dict[tuple[str, int], list[int]] = {}
    for key, domain in ctx.domains.items():
        soft[key] = [_soft_proxy(ctx, key, place) for place in domain]
    max_soft = sum(max(values, default=0) for values in soft.values())
    block_count = len(ctx.blocks)
    hours_weight = block_count + 1
    scale = max_soft + 1

    coverage = sum(ctx.block_map[key].duration * var
                   for key, variables in x.items() for var in variables)
    placed = sum(var for variables in x.values() for var in variables)
    penalty = sum(soft[key][i] * variables[i]
                  for key, variables in x.items() for i in range(len(variables)))
    model.Maximize(scale * (hours_weight * coverage + placed) - penalty)

    # Any full-coverage solution scores at least this much; no partial one can
    # (an hour is worth more than the largest possible soft penalty).
    total_hours = sum(ctx.block_map[key].duration for key in ctx.domains)
    complete_threshold = scale * (hours_weight * total_hours + block_count) - max_soft

    solver = cp_model.CpSolver()
    _configure(solver, time_limit_sec, seed, worker_count)
    solve_start = time.perf_counter()
    callback = _StopWhenComplete(complete_threshold) if stop_when_complete else None
    status = solver.Solve(model, callback)
    solve_seconds = time.perf_counter() - solve_start

    mapped = _STATUS_MAP.get(status, UNKNOWN)
    placements = None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        placements = {}
        for key, domain in ctx.domains.items():
            for index, place in enumerate(domain):
                if solver.Value(x[key][index]):
                    placements[key] = place
    covered_hours = sum(ctx.block_map[key].duration for key in (placements or {}))
    return CpSatResult(
        status=mapped,
        placements=placements,
        build_seconds=time.perf_counter() - build_start - solve_seconds,
        solve_seconds=solve_seconds,
        branches=solver.NumBranches(),
        conflicts=solver.NumConflicts(),
        covered_blocks=len(placements or {}),
        covered_hours=covered_hours,
        total_blocks=block_count,
        # A proven optimum below full coverage proves that no complete
        # timetable exists for this (correctly modelled) problem.
        complete_problem_infeasible=(
            mapped == OPTIMAL and len(placements or {}) < block_count),
    )


def add_hint(model, x: dict, ctx: EngineContext,
             placements: dict[tuple[str, int], Placement]) -> None:
    """Seed the solver with a known-good candidate (used by warm-started runs)."""
    for key, place in placements.items():
        domain = ctx.domains.get(key)
        if not domain:
            continue
        index = next((i for i, candidate in enumerate(domain)
                      if _signature(candidate) == _signature(place)), None)
        if index is not None:
            model.AddHint(x[key][index], 1)


def solve_feasibility(ctx: EngineContext, time_limit_sec: float, seed: int = 42,
                      hint: dict[tuple[str, int], Placement] | None = None,
                      worker_count: int | None = None,
                      ) -> CpSatResult:
    """Run CP-SAT for feasibility on ``ctx.domains`` within ``time_limit_sec``."""
    build_start = time.perf_counter()
    model, x = build_model(ctx)
    if hint:
        add_hint(model, x, ctx, hint)
    solver = cp_model.CpSolver()
    _configure(solver, time_limit_sec, seed, worker_count)
    solve_start = time.perf_counter()
    callback = _FirstSolution(solve_start) if cp_model is not None else None
    status = solver.Solve(model, callback)
    solve_seconds = time.perf_counter() - solve_start

    mapped = _STATUS_MAP.get(status, UNKNOWN)
    placements = None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        placements = {}
        for key, domain in ctx.domains.items():
            for index, place in enumerate(domain):
                if solver.Value(x[key][index]):
                    placements[key] = place
    return CpSatResult(
        status=mapped,
        placements=placements,
        build_seconds=time.perf_counter() - build_start - solve_seconds,
        solve_seconds=solve_seconds,
        first_feasible_sec=callback.first_sec,
        branches=solver.NumBranches(),
        conflicts=solver.NumConflicts(),
    )


# ---------------------------------------------------------------------------
# Complete weighted optimizer
# ---------------------------------------------------------------------------
# The custom engine's soft score is a sum of named terms (``EngineContext``
# ``evaluate``).  The builder below represents the same terms in CP-SAT so an
# optimal CP-SAT solution is optimal for the engine's own objective, not for a
# different surrogate.  ``s6_teacher_balance`` (an integer mean-deviation) is
# deliberately left to the custom engine and reported as unmodelled.
#
# Every helper returns exact 0/1 indicators (not only minimisation lower
# bounds), because fairness terms read some of these indicators in both
# directions: a loose variable could otherwise be inflated to shrink a
# max-min spread.

UNMODELLED_TERMS = ("s6_teacher_balance",)


def _or(model, variables, name):
    """A Boolean equal to the OR of ``variables`` (ints 0/1 allowed)."""
    if any(isinstance(v, int) and v == 1 for v in variables):
        return 1
    live = [v for v in variables if not (isinstance(v, int) and v == 0)]
    if not live:
        return 0
    if len(live) == 1:
        return live[0]
    result = model.NewBoolVar(name)
    model.AddMaxEquality(result, live)
    return result


def _or2(model, a, b, name):
    if isinstance(a, int):
        if a == 1:
            return 1
        return b
    if isinstance(b, int):
        if b == 1:
            return 1
        return a
    result = model.NewBoolVar(name)
    model.AddMaxEquality(result, [a, b])
    return result


def _segments(ctx: EngineContext, day: str) -> list[list[int]]:
    segments: list[list[int]] = []
    segment: list[int] = []
    for slot in sorted(ctx.slot_ids):
        if (day, slot) in ctx.blocked:
            if segment:
                segments.append(segment)
                segment = []
        else:
            segment.append(slot)
    if segment:
        segments.append(segment)
    return segments


def _busy_by_slot(model, ctx: EngineContext, occ, group, day: str, prefix: str) -> dict[int, object]:
    busy: dict[int, object] = {}
    for slot in ctx.slot_ids:
        variables = occ.get((group, day, slot))
        if variables:
            busy[slot] = _or(model, variables, f"{prefix}_{day}_{slot}")
    return busy


def _max_zero(model, expression, upper: int, name: str):
    variable = model.NewIntVar(0, max(0, int(upper)), name)
    model.Add(variable >= expression)
    return variable


def _day_terms(model, ctx: EngineContext, busy: dict[int, object], day: str,
               prefix: str, *, early: bool = False) -> dict:
    """Exact section/teacher day terms: gaps, excess, fragmentation, starts, runs."""
    open_slots = [s for s in sorted(ctx.slot_ids) if (day, s) not in ctx.blocked]
    values = [busy.get(s, 0) for s in open_slots]
    used = _or(model, values, f"{prefix}_used_{day}")
    hours = sum(values)
    terms: dict = {
        "gap": [], "excess": [], "used": used, "hours": hours,
        "frag": 0, "late": [], "consecutive": [],
    }
    if isinstance(used, int) and used == 0:
        return terms

    # Prefix / suffix "any class up to / after here", over all open slots.
    prefix_any: list = []
    running: object = 0
    for index, value in enumerate(values):
        running = _or2(model, running, value, f"{prefix}_pre_{day}_{index}")
        prefix_any.append(running)
    suffix_any: list = [0] * len(values)
    running = 0
    for index in range(len(values) - 1, -1, -1):
        running = _or2(model, running, values[index], f"{prefix}_suf_{day}_{index}")
        suffix_any[index] = running

    target = int(ctx.gap_target)
    for segment in _segments(ctx, day):
        segment_gaps: list = []
        for position in range(1, len(segment) - 1):
            slot = segment[position]
            value = busy.get(slot, 0)
            before = prefix_any[open_slots.index(slot) - 1]
            after = suffix_any[open_slots.index(slot) + 1]
            gap = model.NewBoolVar(f"{prefix}_gap_{day}_{slot}")
            model.Add(gap <= before)
            model.Add(gap <= after)
            model.Add(gap + value <= 1)
            model.Add(gap >= before + after - value - 1)
            terms["gap"].append(gap)
            segment_gaps.append(gap)
            # A run position contributes excess once ``target + 1`` gaps
            # precede/finish it; summed over a run this is r - target.
            if target >= 0 and position - target >= 1 and len(segment_gaps) > target:
                window = segment_gaps[len(segment_gaps) - target - 1:]
                excess = model.NewIntVar(0, 1, f"{prefix}_ex_{day}_{slot}")
                model.Add(excess >= sum(window) - target)
                terms["excess"].append(excess)

    # Fragmentation: group starts on the ordered open-slot list. A blocked
    # period does not separate groups (the full evaluator treats it as a gap
    # free boundary), so this list must not be split at blocked slots.
    starts = []
    for index, value in enumerate(values):
        previous = values[index - 1] if index else 0
        start = model.NewBoolVar(f"{prefix}_start_{day}_{index}")
        model.Add(start <= value)
        model.Add(start <= 1 - previous)
        model.Add(start >= value - previous)
        starts.append(start)
    terms["frag"] = _max_zero(model, sum(starts) - 1, len(open_slots), f"{prefix}_frag_{day}")

    # Early start: an open period before the first class that is not earlier
    # than the configured early-start period, counting only days with a class
    # after it. ``_early_units`` doubles one- and two-hour days.
    if early:
        late_vars = []
        for index, slot in enumerate(open_slots):
            if slot < int(ctx.early_start_slot):
                continue
            after = suffix_any[index + 1] if index + 1 < len(open_slots) else 0
            before = prefix_any[index]
            late = model.NewBoolVar(f"{prefix}_late_{day}_{slot}")
            model.Add(late <= 1 - before)
            model.Add(late <= after)
            model.Add(late >= after - before)
            late_vars.append(late)
        terms["late"] = late_vars

    # Consecutive-run excess: every window of cap+1 consecutive slot ids with
    # all periods busy contributes one. Blocked periods are never busy, so a
    # window crossing one contributes nothing.
    cap = 3
    day_values = {slot: busy.get(slot, 0) for slot in ctx.slot_ids}
    ordered = sorted(ctx.slot_ids)
    for start in range(len(ordered) - cap):
        window = [day_values[ordered[start + k]] for k in range(cap + 1)]
        if all(isinstance(value, int) and value == 0 for value in window):
            continue
        excess = model.NewIntVar(0, cap + 1, f"{prefix}_run_{day}_{ordered[start]}")
        model.Add(excess >= sum(window) - cap)
        terms["consecutive"].append(excess)
    return terms


def _soft_objective(ctx: EngineContext, model, x, occ) -> tuple[object, tuple[str, ...], tuple[str, ...]]:
    """Build the engine's weighted soft score for CP-SAT.

    Returns ``(expression, modelled_term_names, unmodelled_term_names)``.
    """
    w = ctx.weights
    days = list(ctx.days)
    terms: list = []
    modelled: list[str] = []

    def add(name: str, expression) -> None:
        modelled.append(name)
        terms.append(expression)

    # ---- Placement-local terms ----------------------------------------
    preference = []
    visiting_preference = []
    last_slot = []
    room_fit = []
    lunch = []
    lunch_slot = ctx.rules.get("lunch_preference_slot")
    for key, domain in ctx.domains.items():
        block = ctx.block_map[key]
        teacher = ctx.teachers.get(block.teacher_id)
        visiting = teacher is not None and teacher.role == "VFM"
        for index, place in enumerate(domain):
            variable = x[key][index]
            units = ctx._preference_units(block.teacher_id, place.day, place.slots,
                                          block.course_type)
            if units:
                (visiting_preference if visiting else preference).append(units * variable)
            if block.course_type == "theory" and ctx.last_slot_id in place.slots:
                last_slot.append(variable)
            if place.room_id is not None:
                room = ctx.rooms.get(place.room_id)
                if room is not None and room.capacity > block.student_count:
                    room_fit.append((room.capacity - block.student_count) * variable)
            if lunch_slot is not None and lunch_slot in place.slots:
                lunch.append(variable)
    if preference:
        add("s3_teacher_pref", w.get("s3_teacher_pref", 10) * sum(preference))
    if visiting_preference:
        add("s3_visiting_pref", w.get("s3_visiting_pref", 500) * sum(visiting_preference))
    if last_slot:
        add("s7_last_slot_theory", w.get("s7_last_slot_theory", 6) * sum(last_slot))
    if room_fit:
        add("s11_room_fit", w.get("s11_room_fit", 2) * sum(room_fit))
    if lunch:
        add("s16_lunch", w.get("s16_lunch", 40) * sum(lunch))

    # ---- Section day terms --------------------------------------------
    section_busy = {
        section.section_id: {
            day: _busy_by_slot(model, ctx, occ["section_occ"], section.section_id, day,
                               f"busy_s_{section.section_id}")
            for day in days
        }
        for section in ctx.p.sections
    }
    section_day: dict[tuple[str, str], dict] = {}
    for section in ctx.p.sections:
        sid = section.section_id
        for day in days:
            if not occ["section_day_places"].get((sid, day)):
                continue
            section_day[(sid, day)] = _day_terms(
                model, ctx, section_busy[sid][day], day, f"s_{sid}", early=True)

    section_gaps: dict[str, object] = {}
    section_days_used: dict[str, object] = {}
    gap_terms: list = []
    excess_terms: list = []
    frag_terms: list = []
    run_terms: list = []
    early_units: dict[str, object] = {}
    for (sid, _day), value in section_day.items():
        gap_terms.extend(value["gap"])
        excess_terms.extend(value["excess"])
        frag_terms.append(value["frag"])
        run_terms.extend(value["consecutive"])
        section_gaps[sid] = section_gaps.get(sid, 0) + sum(value["gap"])
        section_days_used[sid] = section_days_used.get(sid, 0) + value["used"]
        units = sum(value["late"]) if value["late"] else 0
        early_units[sid] = early_units.get(sid, 0) + units
    if gap_terms:
        add("s1_gap", w.get("s1_gap", 20) * sum(gap_terms))
    if excess_terms:
        add("s12_gap_excess", w.get("s12_gap_excess", 150) * sum(excess_terms))
    if frag_terms:
        add("s13_fragmentation", w.get("s13_fragmentation", 40) * sum(frag_terms))
    if run_terms:
        add("s2_consecutive", w.get("s2_consecutive", 8) * sum(run_terms))

    # ---- Teaching-day policy ------------------------------------------
    sections_with_blocks = {sid for block in ctx.blocks for sid in block.section_ids}
    sections_with_blocks = {sid for sid in ctx.sections if sid in sections_with_blocks}
    extra_days = []
    short_days = []
    min_days = int(ctx.rules.get("min_days_per_section", 0))
    for sid in sections_with_blocks:
        used = section_days_used.get(sid, 0)
        target = int(ctx.sections[sid].target_days)
        if not ctx.hard_4day:
            extra_days.append(_max_zero(model, used - target, len(days), f"extra_days_{sid}"))
        if min_days:
            short_days.append(_max_zero(model, min_days - used, len(days), f"min_days_{sid}"))
    if extra_days:
        add("s8_extra_day", w.get("s8_extra_day", 40) * sum(extra_days))
    if short_days:
        add("s15_min_days", w.get("s15_min_days", 20) * sum(short_days))

    # Weekly student gap excess above the target.
    weekly_target = max(0, int(ctx.rules.get("student_gap_target", 2)))
    weekly_excess = []
    for sid in sections_with_blocks:
        weekly_excess.append(_max_zero(
            model, section_gaps.get(sid, 0) - weekly_target,
            len(days) * len(ctx.slot_ids), f"weekly_excess_{sid}"))
    if weekly_excess:
        add("s20_weekly_gap_excess",
            w.get("s20_weekly_gap_excess", 300) * sum(weekly_excess))

    # Early starts on short days, capped per section below one extra day.
    weight = w.get("s19_early_start", 6)
    extra_day = w.get("s8_extra_day", 40)
    cap = max(0, extra_day - 1) if extra_day else None
    early_costs = []
    for sid, units in early_units.items():
        if isinstance(units, int) and units == 0:
            continue
        if cap is None:
            early_costs.append(weight * units)
            continue
        # A section's early-start penalty is min(units * weight, extra_day - 1).
        maximum = int(cap) + int(weight) * len(days) * len(ctx.slot_ids)
        cost = model.NewIntVar(0, maximum, f"early_cost_{sid}")
        chooser = model.NewBoolVar(f"early_cap_{sid}")
        model.Add(cost >= weight * units - maximum * chooser)
        model.Add(cost >= cap - maximum * (1 - chooser))
        early_costs.append(cost)
    if early_costs:
        add("s19_early_start", sum(early_costs))

    # ---- Teacher day terms --------------------------------------------
    teacher_busy = {
        teacher.teacher_id: {
            day: _busy_by_slot(model, ctx, occ["teacher_occ"], teacher.teacher_id, day,
                               f"busy_t_{teacher.teacher_id}")
            for day in days
        }
        for teacher in ctx.p.teachers
    }
    teacher_days_used: dict[str, object] = {}
    teacher_hours: dict[str, object] = {}
    teacher_gaps = []
    teacher_runs = []
    for teacher in ctx.p.teachers:
        tid = teacher.teacher_id
        for day in days:
            if not teacher_busy[tid][day]:
                continue
            value = _day_terms(model, ctx, teacher_busy[tid][day], day, f"t_{tid}")
            teacher_gaps.extend(value["gap"])
            teacher_runs.extend(value["consecutive"])
            teacher_days_used[tid] = teacher_days_used.get(tid, 0) + value["used"]
            teacher_hours[tid] = teacher_hours.get(tid, 0) + value["hours"]
    if teacher_gaps:
        add("s17_teacher_idle", w.get("s17_teacher_idle", 6) * sum(teacher_gaps))
    if teacher_runs:
        # s2 already includes section runs; add the teacher half here.
        terms.append(w.get("s2_consecutive", 8) * sum(teacher_runs))

    visit_units = []
    for tid, used in teacher_days_used.items():
        teacher = ctx.teachers.get(tid)
        if teacher is None:
            continue
        hours = teacher_hours.get(tid, 0)
        per_day = max(1, min(ctx.max_daily, teacher.max_daily_hours))
        need = model.NewIntVar(0, len(days), f"need_days_{tid}")
        model.Add(need * per_day >= hours)
        model.Add(need * per_day <= hours + per_day - 1)
        extra = _max_zero(model, used - need, len(days), f"visit_extra_{tid}")
        visiting = teacher.role == "VFM" or (teacher.preferences or {}).get("minimize_visits")
        visit_units.append((2 if visiting else 1) * extra)
    if visit_units:
        add("s18_teacher_visits", w.get("s18_teacher_visits", 10) * sum(visit_units))

    # ---- Room stability and section room movement ---------------------
    section_theory_rooms: dict[tuple[str, str], dict[str, list]] = {}
    offering_rooms_used: dict[str, dict[str, list]] = {}
    for key, domain in ctx.domains.items():
        block = ctx.block_map[key]
        for index, place in enumerate(domain):
            if place.room_id is None:
                continue
            if block.course_type == "theory":
                for sid in block.section_ids:
                    section_theory_rooms.setdefault((sid, place.day), {}).setdefault(
                        place.room_id, []).append(x[key][index])
            offering_rooms_used.setdefault(block.offering_id, {}).setdefault(
                place.room_id, []).append(x[key][index])

    switch_terms = []
    section_day_switches: dict[str, object] = {}
    for (sid, day), rooms in section_theory_rooms.items():
        used = []
        for room_id, variables in rooms.items():
            indicator = _or(model, variables, f"room_used_{sid}_{day}_{room_id}")
            model.Add(indicator <= sum(variables))
            used.append(indicator)
        switch = _max_zero(model, sum(used) - 1, len(used), f"room_switch_{sid}_{day}")
        switch_terms.append(switch)
        section_day_switches[sid] = section_day_switches.get(sid, 0) + switch
    if switch_terms:
        add("s5_room_switch", w.get("s5_room_switch", 12) * sum(switch_terms))

    stability_terms = []
    for offering_id, rooms in offering_rooms_used.items():
        used = []
        for room_id, variables in rooms.items():
            indicator = _or(model, variables, f"offer_room_{offering_id}_{room_id}")
            model.Add(indicator <= sum(variables))
            used.append(indicator)
        stability_terms.append(_max_zero(
            model, sum(used) - 1, len(used), f"room_stability_{offering_id}"))
    if stability_terms:
        add("s14_room_stability", w.get("s14_room_stability", 8) * sum(stability_terms))

    # ---- Split-course spread -----------------------------------------
    spread_terms = []
    adjacent_terms = []
    for offering_id, blocks in ctx.offering_blocks.items():
        if len(blocks) <= 1:
            continue
        off_day = {}
        for day in days:
            variables = [x[key][index] for key, index in
                         occ["offering_day_places"].get((offering_id, day), [])]
            if variables:
                off_day[day] = _or(model, variables, f"off_day_{offering_id}_{day}")
        if not ctx.hard_distinct_course_days and off_day:
            spread_terms.append(_max_zero(
                model, len(blocks) - sum(off_day.values()), len(blocks),
                f"spread_{offering_id}"))
        for index in range(len(days) - 1):
            first, second = off_day.get(days[index], 0), off_day.get(days[index + 1], 0)
            if (isinstance(first, int) and first == 0) or (isinstance(second, int) and second == 0):
                continue
            adjacent = model.NewBoolVar(f"adjacent_{offering_id}_{index}")
            model.Add(adjacent >= first + second - 1)
            adjacent_terms.append(adjacent)
    if spread_terms:
        add("s4_course_spread_shortfall",
            w.get("s4_course_spread", 8) * sum(spread_terms))
    if adjacent_terms:
        add("s4_course_spread_adjacent",
            w.get("s4_course_spread", 8) * sum(adjacent_terms))

    # ---- Fairness between parallel sections ---------------------------
    fairness_terms = []
    metrics = {
        "gaps": section_gaps,
        "days_used": section_days_used,
        "room_switches": section_day_switches,
    }
    for group in ctx.fairness_groups:
        for metric_name, values in metrics.items():
            members = [values.get(sid, 0) for sid in group]
            if not members:
                continue
            upper = len(days) * len(ctx.slot_ids)
            maximum = model.NewIntVar(0, upper, f"fair_max_{group[0]}_{metric_name}")
            minimum = model.NewIntVar(0, upper, f"fair_min_{group[0]}_{metric_name}")
            for value in members:
                model.Add(maximum >= value)
                model.Add(minimum <= value)
            fairness_terms.append(maximum - minimum)
    if fairness_terms:
        add("s9_fairness", w.get("s9_fairness", 25) * sum(fairness_terms))

    unmodelled = tuple(name for name in UNMODELLED_TERMS
                       if w.get(name, 0) or name == "s6_teacher_balance")
    return sum(terms), tuple(dict.fromkeys(modelled)), unmodelled


def solve_optimized(ctx: EngineContext, time_limit_sec: float, seed: int = 42,
                    hint: dict[tuple[str, int], Placement] | None = None,
                    worker_count: int | None = None,
                    stop_at_first_solution: bool = False) -> CpSatResult:
    """Find a complete timetable minimizing the engine's weighted soft score.

    The mandatory rules are exactly those of :func:`_build`; every candidate is
    still verified independently by the caller. An ``OPTIMAL`` status means
    optimal for the modelled terms listed on the result (see
    :data:`UNMODELLED_TERMS`), never for an unmodelled surrogate.
    """
    build_start = time.perf_counter()
    model = cp_model.CpModel()
    x, _omitted, occ = _build(ctx, model, allow_omission=False)
    objective, modelled, unmodelled = _soft_objective(ctx, model, x, occ)
    model.Minimize(objective)
    if hint:
        add_hint(model, x, ctx, hint)
    build_seconds = time.perf_counter() - build_start

    solver = cp_model.CpSolver()
    _configure(solver, time_limit_sec - build_seconds, seed, worker_count)
    solve_start = time.perf_counter()
    callback = (_StopFirstSolution(solve_start) if stop_at_first_solution
                else _FirstSolution(solve_start))
    status = solver.Solve(model, callback)
    solve_seconds = time.perf_counter() - solve_start

    mapped = _STATUS_MAP.get(status, UNKNOWN)
    placements = None
    objective_value = None
    best_bound = None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        placements = {}
        for key, domain in ctx.domains.items():
            for index, place in enumerate(domain):
                if solver.Value(x[key][index]):
                    placements[key] = place
        objective_value = round(solver.ObjectiveValue())
        best_bound = round(solver.BestObjectiveBound())
    return CpSatResult(
        status=mapped,
        placements=placements,
        build_seconds=build_seconds,
        solve_seconds=solve_seconds,
        first_feasible_sec=callback.first_sec,
        branches=solver.NumBranches(),
        conflicts=solver.NumConflicts(),
        objective=objective_value,
        best_bound=best_bound,
        modelled=modelled,
        unmodelled=unmodelled,
    )


def solve_repair(ctx: EngineContext, original: dict[tuple[str, int], Placement],
                 movable: set[tuple[str, int]], existing: set[tuple[str, int]],
                 time_limit_sec: float, seed: int = 42,
                 worker_count: int | None = None) -> CpSatResult:
    """Minimise changed placements first, then the engine's soft score.

    ``ctx`` must already be scoped: protected sessions pinned to their old
    placement and movable domains restricted to legal free times. Only keys in
    ``existing`` have an old placement that counts as a change; a newly placed
    block is free to take any legal slot.
    """
    build_start = time.perf_counter()
    model = cp_model.CpModel()
    x, _omitted, occ = _build(ctx, model, allow_omission=False)
    soft, modelled, unmodelled = _soft_objective(ctx, model, x, occ)
    change_vars = []
    for key in sorted(existing):
        domain = ctx.domains.get(key)
        if not domain:
            continue
        old = original.get(key)
        if old is None:
            continue
        signature = _signature(old)
        same = [x[key][index] for index, place in enumerate(domain)
                if _signature(place) == signature]
        changed = model.NewBoolVar(f"changed_{key[0]}_{key[1]}")
        model.Add(changed + sum(same) == 1)
        change_vars.append(changed)
    # Warm-start with the caller's timetable where it is still legal.
    for key, place in original.items():
        domain = ctx.domains.get(key)
        if not domain:
            continue
        signature = _signature(place)
        for index, candidate in enumerate(domain):
            if _signature(candidate) == signature:
                model.AddHint(x[key][index], 1)
                break
    # The change count must dominate any possible soft improvement.
    model.Minimize(10**6 * sum(change_vars) + soft)
    build_seconds = time.perf_counter() - build_start

    solver = cp_model.CpSolver()
    _configure(solver, time_limit_sec - build_seconds, seed, worker_count)
    solve_start = time.perf_counter()
    callback = _FirstSolution(solve_start)
    status = solver.Solve(model, callback)
    solve_seconds = time.perf_counter() - solve_start

    mapped = _STATUS_MAP.get(status, UNKNOWN)
    placements = None
    changed = 0
    objective_value = None
    best_bound = None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        placements = {}
        for key, domain in ctx.domains.items():
            for index, place in enumerate(domain):
                if solver.Value(x[key][index]):
                    placements[key] = place
        changed = sum(int(solver.Value(variable)) for variable in change_vars)
        objective_value = round(solver.ObjectiveValue())
        best_bound = round(solver.BestObjectiveBound())
    return CpSatResult(
        status=mapped,
        placements=placements,
        build_seconds=build_seconds,
        solve_seconds=solve_seconds,
        first_feasible_sec=callback.first_sec,
        branches=solver.NumBranches(),
        conflicts=solver.NumConflicts(),
        objective=objective_value,
        best_bound=best_bound,
        modelled=modelled,
        unmodelled=unmodelled,
        changed=changed,
    )
