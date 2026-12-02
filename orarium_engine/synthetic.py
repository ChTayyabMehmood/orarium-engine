# ============================================================================
# ORARIUM ENGINE  ·  PHASE 17 / 20  ·  Synthetic dataset adapter
# File: synthetic.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Convert the 105-course blueprint datasets into the canonical Problem.
#
# DESIGN NOTES
# - Shows the engine consumes data, not a specific file format.
# - Used by the regression suite to prove generality across two different datasets.
# ============================================================================

"""Import the synthetic dataset JSON format into the canonical engine model."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from .models import (
    DEFAULT_RULES,
    Course,
    Offering,
    Problem,
    Room,
    Section,
    SlotWindow,
    Teacher,
    TimeGrid,
)

# --- PHASE 17 · def _features: engine stage marker ---


def _features(category: str | None) -> list[str]:
    if category in {"computing", "hardware", "electronics"}:
        return [category]
    return []


# --- PHASE 17 · def import_synthetic_problem: engine stage marker ---


def import_synthetic_problem(path: str | Path) -> Problem:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    tg = data["time_grid"]
    rooms = [
        Room(
            room_id=r["room_id"], name=r.get("name", r["room_id"]),
            type=r["type"], category=r.get("category", "standard"),
            capacity=int(r["capacity"]),
            features=_features(r.get("category")),
            unavailable=[SlotWindow(**u) for u in r.get("unavailable_slots", [])],
        )
        for r in data["rooms"]
    ]
    teachers = [
        Teacher(
            teacher_id=t["teacher_id"], name=t.get("name", t["teacher_id"]),
            role=t.get("role", "PFM"),
            max_weekly_hours=int(t.get("max_weekly_hours", 15)),
            max_daily_hours=int(t.get("max_daily_hours", 5)),
            available_windows=[SlotWindow(**w) for w in t.get("available_windows", [])],
            unavailable=[SlotWindow(**w) for w in t.get("unavailable_slots", [])],
            preferences=t.get("preferences") or {},
            qualified_courses=list(t.get("qualified_courses", [])),
        )
        for t in data["teachers"]
    ]
    sections = [
        Section(
            section_id=s["section_id"], program=s["program"],
            semester=int(s["semester"]), label=s.get("label", s["section_id"]),
            student_count=int(s["student_count"]),
            target_days=int(s.get("target_days", 4)),
        )
        for s in data["sections"]
    ]
    courses = []
    for c in data["courses"]:
        lab = c.get("category") == "lab" or c.get("course_type") == "lab"
        pattern = list(c.get("block_pattern", []))
        mode = "unscheduled" if not pattern and c.get("required_room_type") == "none" else "physical"
        lab_category = c.get("lab_category", "")
        courses.append(Course(
            course_id=c["course_id"], code=c.get("code", c["course_id"]),
            title=c.get("title", c["course_id"]),
            credit_hours=int(c.get("credit_hours", 3)),
            course_type="lab" if lab else "theory",
            block_pattern=pattern,
            required_room_type=c.get("required_room_type", "none"),
            required_features=_features(lab_category) if lab else [],
            lab_category=lab_category,
            mode=mode,
        ))
    offerings = []
    for o in data["offerings"]:
        pattern = list(o.get("block_pattern", []))
        if not pattern:
            raise ValueError(f"Offering {o.get('offering_id', '<unknown>')} has no schedulable blocks")
        offerings.append(Offering(
            offering_id=o["offering_id"],
            course_id=o["course_id"],
            section_ids=[o["section_id"]],
            teacher_id=o["teacher_id"],
            block_pattern=pattern,
            student_count=o.get("student_count"),
            required_room_ids=list(o.get("required_room_ids", [])),
        ))
    rules = copy.deepcopy(DEFAULT_RULES)
    rules["max_days_per_section"] = 4
    rules["hard_4day"] = False
    return Problem(
        problem_id=data.get("metadata", {}).get("dataset_name", Path(path).stem),
        time_grid=TimeGrid(
            days=list(tg["days"]), slots=list(tg["slots"]),
            lab_windows=[list(w) for w in tg["lab_windows"]],
            blocked=[SlotWindow(**b) for b in tg.get("blocked_windows", [])],
        ),
        rooms=rooms, teachers=teachers, sections=sections, courses=courses,
        offerings=offerings, rules=rules,
        source={"file": str(path), "format": "synthetic"},
    )
