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


def available() -> bool:
    """True when the optional OR-Tools CP-SAT extra is installed."""
    return cp_model is not None


def workers() -> int:
    """CPU-aware worker count, capped to avoid oversubscription."""
    raw = os.environ.get("ORARIUM_CPSAT_WORKERS")
    if raw:
        return max(1, int(raw))
    return min(os.cpu_count() or 4, 8)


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

    return x, omitted


def build_model(ctx: EngineContext):
    """Build the CP-SAT feasibility model and its placement variable table.

    Returns ``(model, x)`` where ``x[key][i]`` is the boolean variable for
    ``ctx.domains[key][i]``.
    """
    model = cp_model.CpModel()
    x, _omitted = _build(ctx, model, allow_omission=False)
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
                       stop_when_complete: bool = True) -> CpSatResult:
    """Place as many teaching blocks as the mandatory rules allow.

    The objective is lexicographic: first the placed contact hours, then the
    number of placed blocks, then the placement-local soft proxy. Every placed
    session obeys the same mandatory constraints as the complete model; a block
    may only be omitted, never conflicting.
    """
    build_start = time.perf_counter()
    model = cp_model.CpModel()
    x, _omitted = _build(ctx, model, allow_omission=True)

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
    solver.parameters.max_time_in_seconds = max(0.1, time_limit_sec)
    solver.parameters.random_seed = seed % (2**31)
    solver.parameters.num_search_workers = workers()
    solver.parameters.log_search_progress = False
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
                      ) -> CpSatResult:
    """Run CP-SAT for feasibility on ``ctx.domains`` within ``time_limit_sec``."""
    build_start = time.perf_counter()
    model, x = build_model(ctx)
    if hint:
        add_hint(model, x, ctx, hint)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.1, time_limit_sec)
    solver.parameters.random_seed = seed % (2**31)
    solver.parameters.num_search_workers = workers()
    solver.parameters.log_search_progress = False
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
