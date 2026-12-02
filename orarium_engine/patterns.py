# ============================================================================
# ORARIUM ENGINE  ·  PHASE 09 / 20  ·  Four-day pattern layer
# File: patterns.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Assign each section at most four active days before any slot is chosen.
#
# DESIGN NOTES
# - Solving days first shrinks the search space dramatically.
# - Visiting-faculty windows and split-course requirements are respected here.
# ============================================================================

"""4-day pattern assignment per section.

The university targets four teaching days per batch.  We choose an active-day
mask for each section before slot scheduling, then the solver only uses those
days.  Sections that already fit in <=4 days keep their current pattern;
sections using 5 days get a free day chosen to minimise estimated disruption.
"""

from __future__ import annotations

import random
from collections import defaultdict

from .models import Problem

# --- PHASE 09 · def teacher_day_lock: engine stage marker ---


def teacher_day_lock(problem: Problem, teacher_id: str) -> set[str]:
    """Days a teacher can use; empty means all days are open."""
    for t in problem.teachers:
        if t.teacher_id == teacher_id:
            if not t.available_windows:
                return set()
            return {w.day for w in t.available_windows}
    return set()


# --- PHASE 09 · def day_shortfall: engine stage marker ---


def day_shortfall(problem: Problem, offering, active_days: set[str]) -> int:
    """How many distinct teaching days are missing for this offering."""
    teacher_days = teacher_day_lock(problem, offering.teacher_id)
    available = teacher_days if teacher_days else set(problem.time_grid.days)
    need = max(1, len(offering.block_pattern)) if problem.rules.get("hard_distinct_course_days", True) else 1
    missing_fixed = bool(offering.fixed_time and offering.fixed_time[0] not in active_days)
    return max(0, need - len(available & active_days)) + int(missing_fixed)


# --- PHASE 09 · def _current_days: engine stage marker ---


def _current_days(problem: Problem) -> dict[str, set[str]]:
    used: dict[str, set[str]] = defaultdict(set)
    for o in problem.offerings:
        for p in o.original_placements:
            for sid in o.section_ids:
                used[sid].add(p["day"])
    return used


# --- PHASE 09 · def assign_patterns: engine stage marker ---


def assign_patterns(problem: Problem, seed: int = 42, variant: int = 0,
                    respect_current: bool = True) -> dict[str, list[str]]:
    rng = random.Random(seed + variant * 7919)
    DAYS = list(problem.time_grid.days)
    if not DAYS:
        raise ValueError("time grid must contain at least one day")
    if not problem.rules.get("hard_4day", False):
        for section in problem.sections:
            section.active_days = list(DAYS)
        return {section.section_id: list(section.active_days) for section in problem.sections}
    current = _current_days(problem)
    course_map = problem.course_map

    for s in problem.sections:
        target = max(1, min(len(DAYS), s.target_days))
        if target >= len(DAYS):
            # No day needs to be freed; keeping all days also preserves
            # benchmark events with fixed times on any day.
            s.active_days = sorted(DAYS, key=DAYS.index)
            continue
        days = sorted(current.get(s.section_id, set()), key=DAYS.index)
        if respect_current and days and len(days) <= target:
            active = days
        elif respect_current and days and variant == 0:
            # Keep as many current days as possible; choose the free day with
            # the least scheduled load.
            candidates = []
            for d in DAYS:
                entries = [
                    o for o in problem.offerings
                    if s.section_id in o.section_ids
                    and any(p["day"] == d for p in o.original_placements)
                ]
                hours = sum(sum(o.block_pattern) for o in entries)
                labs = sum(
                    1 for o in entries
                    if course_map[o.course_id].course_type == "lab"
                )
                # Freeing this day must still leave enough distinct teacher
                # days for every split course in the section.
                active_after = set(DAYS) - {d}
                all_entries = [
                    o for o in problem.offerings if s.section_id in o.section_ids
                ]
                shortfall = sum(day_shortfall(problem, o, active_after) for o in all_entries)
                teacher_locked = sum(
                    1 for o in entries
                    if teacher_day_lock(problem, o.teacher_id) == {d}
                )
                candidates.append((shortfall, teacher_locked, hours, labs, rng.random(), d))
            candidates.sort()
            free = candidates[min(variant, len(candidates) - 1)][5]
            active = [d for d in DAYS if d != free]
        else:
            # Variant restarts: rotate the free day for 5-day sections.
            candidates = []
            for d in DAYS:
                entries = [
                    o for o in problem.offerings
                    if s.section_id in o.section_ids
                    and any(p["day"] == d for p in o.original_placements)
                ]
                hours = sum(sum(o.block_pattern) for o in entries)
                labs = sum(
                    1 for o in entries
                    if course_map[o.course_id].course_type == "lab"
                )
                active_after = set(DAYS) - {d}
                all_entries = [
                    o for o in problem.offerings if s.section_id in o.section_ids
                ]
                shortfall = sum(day_shortfall(problem, o, active_after) for o in all_entries)
                teacher_locked = sum(
                    1 for o in entries
                    if teacher_day_lock(problem, o.teacher_id) == {d}
                )
                candidates.append((shortfall, teacher_locked, hours, labs, rng.random(), d))
            candidates.sort()
            free = candidates[variant % len(candidates)][5]
            active = [d for d in DAYS if d != free]

        if len(active) > target:
            # Keep the target days with the most original load.
            load = {}
            for d in active:
                load[d] = sum(
                    sum(o.block_pattern) for o in problem.offerings
                    if s.section_id in o.section_ids
                    and any(p["day"] == d for p in o.original_placements)
                )
            active = sorted(active, key=lambda d: (-load[d], DAYS.index(d)))[:target]
        required = {o.fixed_time[0] for o in problem.offerings
                    if s.section_id in o.section_ids and o.fixed_time and o.fixed_time[0] in DAYS}
        for day in sorted(required - set(active), key=DAYS.index):
            removable = next((d for d in reversed(active) if d not in required), None)
            if removable is None:
                break
            active.remove(removable)
            active.append(day)
        s.active_days = sorted(active, key=DAYS.index)

    # Align shared (multi-section) offerings: all attendees need a common day.
    section_map = {s.section_id: s for s in problem.sections}
    for o in problem.offerings:
        if len(o.section_ids) < 2:
            continue
        sets = [set(section_map[sid].active_days) for sid in o.section_ids if sid in section_map]
        if len(sets) < 2:
            continue
        union = set().union(*sets)
        inter = set.intersection(*sets)
        min_target = min(section_map[sid].target_days for sid in o.section_ids if sid in section_map)
        if union and len(union) <= min_target:
            chosen = sorted(union, key=DAYS.index)
        elif inter:
            chosen = sorted(inter, key=DAYS.index)
        else:
            chosen = sorted(sets[0], key=DAYS.index)
        for sid in o.section_ids:
            if sid in section_map:
                section_map[sid].active_days = chosen

    return {s.section_id: list(s.active_days) for s in problem.sections}
