# ============================================================================
# ORARIUM ENGINE  ·  PHASE 13 / 20  ·  Reporting & fairness
# File: metrics.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Turn a verified schedule into section, teacher, room and fairness reports.
#
# DESIGN NOTES
# - Reports are consumed by the future product UI, so their JSON shape is part of the contract.
# - Parallel sections are compared on gaps, days used and room switches.
# ============================================================================

"""Quality metrics and report assembly."""

from __future__ import annotations

from collections import defaultdict

from .context import EvalResult
from .models import Schedule
from .verifier import verify_summary


# --- PHASE 13 · def section_report: engine stage marker ---


def section_report(problem, schedule: Schedule, evaluation: EvalResult) -> dict:
    sections = {}
    for s in problem.sections:
        m = evaluation.section_metrics.get(s.section_id, {})
        sections[s.section_id] = {
            "program": s.program,
            "semester": s.semester,
            "label": s.label,
            "student_count": s.student_count,
            "target_days": s.target_days,
            "active_days": list(s.active_days),
            "days_used": m.get("days_used", 0),
            "contact_hours": m.get("hours", 0),
            "gaps": m.get("gaps", 0),
            "room_switches": m.get("room_switches", 0),
        }
    return sections


# --- PHASE 13 · def teacher_report: engine stage marker ---


def teacher_report(problem, evaluation: EvalResult) -> dict:
    out = {}
    for t in problem.teachers:
        m = evaluation.teacher_metrics.get(t.teacher_id, {})
        if not m:
            continue
        out[t.teacher_id] = {
            "name": t.name,
            "role": t.role,
            "hours": m.get("hours", 0),
            "max_weekly_hours": t.max_weekly_hours,
            "days": m.get("days", 0),
            "max_daily_hours": m.get("max_daily", 0),
        }
    return out


# --- PHASE 13 · def room_report: engine stage marker ---


def room_report(problem, evaluation: EvalResult) -> dict:
    out = {}
    open_slots = len(problem.time_grid.days) * len(problem.time_grid.slots)
    for r in problem.rooms:
        m = evaluation.room_metrics.get(r.room_id, {})
        hours = m.get("hours", 0)
        out[r.room_id] = {
            "type": r.type,
            "category": r.category,
            "capacity": r.capacity,
            "hours_used": hours,
            "utilization_pct": round(100 * hours / max(open_slots, 1), 2),
        }
    return out


# --- PHASE 13 · def fairness_report: engine stage marker ---


def fairness_report(sections: dict) -> list[dict]:
    groups: dict[tuple[str, int], list[str]] = defaultdict(list)
    for sid, m in sections.items():
        groups[(m["program"], m["semester"])].append(sid)
    out = []
    for (program, semester), members in sorted(groups.items()):
        if len(members) < 2:
            continue
        out.append({
            "program": program,
            "semester": semester,
            "sections": members,
            "gap_spread": max(sections[m]["gaps"] for m in members)
            - min(sections[m]["gaps"] for m in members),
            "days_spread": max(sections[m]["days_used"] for m in members)
            - min(sections[m]["days_used"] for m in members),
        })
    return out


# --- PHASE 13 · def build_report: engine stage marker ---


def build_report(problem, schedule: Schedule, evaluation: EvalResult,
                 baseline_verification: dict | None = None,
                 baseline_evaluation: EvalResult | None = None,
                 baseline_schedule: Schedule | None = None,
                 runtime: float | None = None) -> dict:
    verification = verify_summary(problem, schedule)
    sections = section_report(problem, schedule, evaluation)
    four_day = sum(
        1 for m in sections.values() if m["days_used"] <= m["target_days"]
    )
    report = {
        "problem": problem.problem_id,
        "solver": schedule.solver,
        "runtime_sec": runtime if runtime is not None else schedule.solver.get("elapsed_sec"),
        "hard_violations": verification["hard_violations"],
        "hard_by_type": verification["by_type"],
        "soft_penalty": evaluation.soft,
        "soft_components": evaluation.components,
        "compactness": {
            **{k: v for k, v in evaluation.compactness.items() if k != "section_days"},
            "section_days": {
                f"{sid}|{day}": stats
                for (sid, day), stats in evaluation.compactness.get("section_days", {}).items()
            },
        },
        "four_day": {
            "sections": len(sections),
            "compliant": four_day,
            "compliance_pct": round(100 * four_day / max(len(sections), 1), 2),
        },
        "sections": sections,
        "teachers": teacher_report(problem, evaluation),
        "rooms": room_report(problem, evaluation),
        "fairness": fairness_report(sections),
        "violations": verification["violations"],
    }
    if baseline_verification is not None:
        baseline_four = None
        if baseline_schedule is not None:
            offering_map = {o.offering_id: o for o in problem.offerings}
            used: dict[str, set[str]] = defaultdict(set)
            for p in baseline_schedule.placements:
                for sid in offering_map[p.offering_id].section_ids:
                    used[sid].add(p.day)
            baseline_four = sum(
                1 for s in problem.sections
                if len(used.get(s.section_id, set())) <= s.target_days
            )
        report["baseline"] = {
            "hard_violations": baseline_verification["hard_violations"],
            "hard_by_type": baseline_verification["by_type"],
            "soft_penalty": baseline_evaluation.soft if baseline_evaluation else None,
            "four_day_compliant": baseline_four,
            "four_day_total": len(problem.sections),
        }
    return report
