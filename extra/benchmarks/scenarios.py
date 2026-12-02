# ============================================================================
# ORARIUM ENGINE  ·  PHASE 14 / 20  ·  Change-resilience engine
# File: scenarios.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Prove the solver reacts correctly when rooms, sections, teachers or scale change.
#
# DESIGN NOTES
# - Removing a room must produce a precise diagnostic, not a silent failure.
# - The 2x-scale scenario is the stress test for the data-driven design.
# ============================================================================

"""Change-resilience scenarios: rooms, sections, teachers, policies, scale."""

from __future__ import annotations

import copy
from collections import defaultdict

from orarium_engine.baseline import build_baseline_schedule
from orarium_engine.context import EngineContext
from orarium_engine.models import Offering, Room, Section, Teacher
from orarium_engine.patterns import assign_patterns
from orarium_engine.search import SolveOptions, solve
from orarium_engine.verifier import verify_summary

# --- PHASE 14 · def _short_solve: engine stage marker ---


def _short_solve(problem, seconds: float, seed: int = 42) -> dict:
    result = solve(problem, SolveOptions(
        seed=seed, time_limit_sec=seconds, restarts=1, pattern_variants=1,
        tabu_iterations=200, neighborhood=8, lns_iterations=80,
    ))
    verify = verify_summary(problem, result.schedule)
    offering_map = {o.offering_id: o for o in problem.offerings}
    used: dict[str, set[str]] = defaultdict(set)
    for p in result.schedule.placements:
        for sid in offering_map[p.offering_id].section_ids:
            used[sid].add(p.day)
    return {
        "hard": result.evaluation.hard,
        "soft": result.evaluation.soft,
        "verified_hard": verify["hard_violations"],
        "four_day_compliant": sum(
            1 for s in problem.sections
            if len(used.get(s.section_id, set())) <= s.target_days
        ),
        "sections": len(problem.sections),
    }


# --- PHASE 14 · def duplicate_problem: engine stage marker ---


def duplicate_problem(problem):
    """Duplicate every section/teacher/room/offering to test 2x scale."""
    p = copy.deepcopy(problem)
    p.problem_id = problem.problem_id + "-2x"
    section_map = {}
    for s in list(p.sections):
        new_id = s.section_id + "-2X"
        section_map[s.section_id] = new_id
        p.sections.append(Section(
            section_id=new_id, program=s.program, semester=s.semester,
            label=s.label + "-2X", student_count=s.student_count,
            target_days=s.target_days,
        ))
    teacher_map = {}
    for t in list(p.teachers):
        new_id = t.teacher_id + "-2X"
        teacher_map[t.teacher_id] = new_id
        p.teachers.append(Teacher(
            teacher_id=new_id, name=t.name + " (2X)", role=t.role,
            max_weekly_hours=t.max_weekly_hours, max_daily_hours=t.max_daily_hours,
            preferences=copy.deepcopy(t.preferences),
            qualified_courses=list(t.qualified_courses),
        ))
    room_map = {}
    for r in list(p.rooms):
        new_id = r.room_id + "-2X"
        room_map[r.room_id] = new_id
        p.rooms.append(Room(
            room_id=new_id, name=r.name + " (2X)", type=r.type,
            category=r.category, capacity=r.capacity,
            features=list(r.features), building=r.building,
        ))
    new_offerings = []
    for o in list(p.offerings):
        new_offerings.append(Offering(
            offering_id=o.offering_id + "-2X",
            course_id=o.course_id,
            section_ids=[section_map.get(sid, sid) for sid in o.section_ids],
            teacher_id=teacher_map.get(o.teacher_id, o.teacher_id),
            block_pattern=list(o.block_pattern),
            elective_group=o.elective_group,
            original_placements=copy.deepcopy(o.original_placements),
        ))
    p.offerings.extend(new_offerings)
    return p


# --- PHASE 14 · def _copy_section_with_teachers: engine stage marker ---


def _copy_section_with_teachers(problem, source_id: str, new_id: str) -> None:
    source = next(s for s in problem.sections if s.section_id == source_id)
    problem.sections.append(Section(
        section_id=new_id, program=source.program, semester=source.semester,
        label=f"{source.label}-X", student_count=source.student_count,
        target_days=source.target_days,
    ))
    teacher_map = {}
    for t in list(problem.teachers):
        if any(o.teacher_id == t.teacher_id and source_id in o.section_ids
               for o in problem.offerings):
            new_tid = t.teacher_id + "-X"
            if new_tid not in teacher_map.values():
                teacher_map[t.teacher_id] = new_tid
                problem.teachers.append(Teacher(
                    teacher_id=new_tid, name=t.name + " (copy)", role=t.role,
                    max_weekly_hours=t.max_weekly_hours, max_daily_hours=t.max_daily_hours,
                    preferences=copy.deepcopy(t.preferences),
                    qualified_courses=list(t.qualified_courses),
                ))
    new_offerings = []
    for o in list(problem.offerings):
        if source_id not in o.section_ids:
            continue
        new_offerings.append(Offering(
            offering_id=o.offering_id + "-X",
            course_id=o.course_id,
            section_ids=[new_id if sid == source_id else sid for sid in o.section_ids],
            teacher_id=teacher_map.get(o.teacher_id, o.teacher_id),
            block_pattern=list(o.block_pattern),
            elective_group=o.elective_group,
            original_placements=copy.deepcopy(o.original_placements),
        ))
    problem.offerings.extend(new_offerings)


# --- PHASE 14 · def run_scenarios: engine stage marker ---


def run_scenarios(problem) -> dict:
    results = {}

    # 1. Baseline (current timetable)
    baseline = build_baseline_schedule(problem)
    base_summary = verify_summary(problem, baseline)
    results["baseline"] = {
        "hard": base_summary["hard_violations"],
        "by_type": base_summary["by_type"],
    }

    # 2. Remove the electronics lab -> hardware labs must be diagnosed.
    p = copy.deepcopy(problem)
    p.rooms = [r for r in p.rooms if r.room_id != "E-L"]
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    pre = ctx.precheck()
    affected = sorted({k[0] for k in pre["empty_domains"]})
    results["remove_E_L"] = {
        "empty_domains": len(pre["empty_domains"]),
        "affected_offerings": affected[:10],
        "diagnosed": bool(pre["empty_domains"]),
    }

    # 3. Add a second electronics lab -> both labs become legal.
    p = copy.deepcopy(problem)
    p.rooms.append(Room("E-L2", "Electronics Lab 2", "lab", "electronics", 50,
                        ["electronics", "physics_equipment"]))
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    hardware_keys = [k for k, b in ctx.block_map.items()
                     if "GSL113" in k[0] or "CEL122" in k[0]]
    results["add_E_L2"] = {
        "uses_new_lab": any(
            any(pl.room_id == "E-L2" for pl in ctx.domains[k]) for k in hardware_keys
        ),
        "empty_domains": len(ctx.precheck()["empty_domains"]),
    }

    # 4. Remove one lecture room (T6) -> solve on 9 lecture rooms.
    p = copy.deepcopy(problem)
    p.rooms = [r for r in p.rooms if r.room_id != "T6"]
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    if ctx.precheck()["empty_domains"]:
        results["remove_T6"] = {"feasible": False,
                                "empty_domains": len(ctx.precheck()["empty_domains"])}
    else:
        results["remove_T6"] = {"feasible": True, **_short_solve(p, 10.0)}

    # 5. Add a new section (copy of BSCS 1A with its own teachers).
    p = copy.deepcopy(problem)
    _copy_section_with_teachers(p, "BSCS-S1A", "BSCS-S1C")
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    results["add_section"] = {
        "sections": len(p.sections),
        "offerings": len(p.offerings),
        "empty_domains": len(ctx.precheck()["empty_domains"]),
    }
    if not ctx.precheck()["empty_domains"]:
        results["add_section"].update(_short_solve(p, 10.0))

    # 6. Make a teacher unavailable on Monday -> domains must exclude Monday.
    p = copy.deepcopy(problem)
    target = next(t for t in p.teachers if t.teacher_id == "T-MR-MUDASSAR")
    from .models import SlotWindow
    target.unavailable.append(SlotWindow("Mon", list(range(9)), "scenario: no Monday"))
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    keys = [k for k, b in ctx.block_map.items() if b.teacher_id == target.teacher_id]
    results["teacher_no_monday"] = {
        "blocks": len(keys),
        "monday_domains": sum(
            1 for k in keys for pl in ctx.domains[k] if pl.day == "Mon"
        ),
        "empty_domains": len(ctx.precheck()["empty_domains"]),
    }

    # 7. Shrink a room -> it must disappear from big-section domains.
    p = copy.deepcopy(problem)
    for r in p.rooms:
        if r.room_id == "FT4":
            r.capacity = 10
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    big = [b for b in ctx.blocks if b.student_count > 10 and b.required_room_type == "lecture"]
    results["shrink_FT4"] = {
        "big_blocks": len(big),
        "FT4_in_big_domains": sum(
            1 for b in big for pl in ctx.domains[b.key] if pl.room_id == "FT4"
        ),
    }

    # 8. Scale: duplicate all sections, teachers, rooms, offerings.
    p = duplicate_problem(problem)
    assign_patterns(p, seed=42, variant=0)
    ctx = EngineContext(p)
    pre = ctx.precheck()
    results["scale_2x"] = {
        "sections": len(p.sections),
        "teachers": len(p.teachers),
        "rooms": len(p.rooms),
        "offerings": len(p.offerings),
        "blocks": pre["blocks"],
        "empty_domains": len(pre["empty_domains"]),
    }
    if not pre["empty_domains"]:
        results["scale_2x"].update(_short_solve(p, 25.0))

    return results
