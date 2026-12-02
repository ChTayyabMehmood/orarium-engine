"""Convert an `orarium.dataset.v1` studio dataset to canonical Problem JSON.

Handles the richer studio schema: hard unavailability, VFM campus windows,
teacher soft preferences, room locks, pinned offerings, shared/combined
offerings and per-offering block patterns. Co-teachers and precedence are
recorded in `source` diagnostics (the core model uses one primary teacher).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import fields
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orarium_engine.models import (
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


def _windows(items) -> list[SlotWindow]:
    return [SlotWindow(w.get("day", ""), list(w.get("slots", [])), w.get("reason", ""))
            for w in (items or [])]


def convert(data: dict) -> Problem:
    meta = data.get("meta", {})
    grid = data.get("timeGrid", {})
    days = list(grid.get("days", []))
    slots = [dict(s) for s in grid.get("slots", [])]
    last_slot = max((s.get("slot_id", 0) for s in slots), default=8)
    blocked = _windows(grid.get("blocked", []))

    constraints = data.get("constraints", {})

    def clean(item: dict, cls) -> dict:
        names = {f.name for f in fields(cls)}
        return {k: v for k, v in item.items() if k in names}

    rooms = []
    for r in data.get("rooms", []):
        item = clean(r, Room)
        item["room_id"] = r["id"]
        item["name"] = r.get("name", r["id"])
        item["category"] = r.get("type", "standard")
        item["building"] = r.get("building", "")
        item["unavailable"] = _windows(r.get("unavailable", []))
        rooms.append(Room(**item))

    teachers = []
    for t in data.get("teachers", []):
        soft = t.get("soft") or {}
        avoid_slots = []
        for item in soft.get("avoidSlots", []) or []:
            if isinstance(item, dict):
                avoid_slots.append({
                    "day": item.get("day", ""),
                    "slots": list(item.get("slots", [])),
                    "weight": item.get("weight", 1),
                })
            elif isinstance(item, int):
                avoid_slots.append(item)
        if soft.get("avoidEarly"):
            avoid_slots.append(0)
        if soft.get("avoidLate"):
            avoid_slots.append(last_slot)
        prefs = {
            "avoid_slots": avoid_slots,
            "avoid_days": list(soft.get("avoidDays", []) or []),
            "preferred_days": list(soft.get("preferDays", []) or []),
            "preferred_slots": list(soft.get("preferredSlots", []) or []),
            "lab_unavailable_days": list(t.get("labUnavailableDays", []) or []),
            "avoid_lab_days": list(soft.get("avoidLabDays", []) or []),
        }
        optional = {
            "theory_unavailable_days": t.get("theoryUnavailableDays"),
            "avoid_theory_days": soft.get("avoidTheoryDays"),
            "type_unavailable": t.get("typeUnavailable"),
            "type_avoid": soft.get("typeAvoid"),
            "minimize_visits": soft.get("minimizeVisits"),
        }
        prefs.update({key: value for key, value in optional.items() if value})
        item = {
            "teacher_id": t["id"], "name": t.get("name", t["id"]),
            "role": "VFM" if t.get("role") == "VFM" else "PFM",
            "max_weekly_hours": int(t.get("maxWeeklyHours", 15)),
            "max_daily_hours": int(t.get("maxDailyHours", 5)),
            "available_windows": _windows(t.get("availableWindows", [])),
            "unavailable": _windows(t.get("hardUnavailable", [])),
            "preferences": prefs,
        }
        teachers.append(Teacher(**item))

    sections = []
    for s in data.get("sections", []):
        sections.append(Section(
            section_id=s["id"], program=s.get("program", ""),
            semester=int(s.get("semester", 0)), label=s.get("label", s["id"]),
            student_count=int(s.get("strength", 50)),
            target_days=int(s.get("targetDays", constraints.get("maxDaysPerSection", 4))),
        ))

    assignments = data.get("assignments", [])
    def default_pattern(course):
        if course.get("type") == "lab":
            return [3]
        hours = int(course.get("contactHours", 3))
        if hours <= 0:
            raise ValueError(f"Course {course['id']} needs positive contact hours")
        return [2] * (hours // 2) + ([1] if hours % 2 else [])

    course_data = {c["id"]: c for c in data.get("courses", [])}

    courses = []
    for c in data.get("courses", []):
        ctype = "lab" if c.get("type") == "lab" else "theory"
        pattern = default_pattern(c)
        courses.append(Course(
            course_id=c["id"], code=c.get("code", c["id"]),
            title=c.get("title", c["id"]),
            credit_hours=int(c.get("creditHours", c.get("contactHours", sum(pattern)))),
            course_type=ctype, block_pattern=pattern,
            required_room_type=c.get("requiredRoomType", "lab" if ctype == "lab" else "lecture"),
            required_room_ids=list(c.get("roomLock", []) or []),
            required_features=list(c.get("requiredFeatures", []) or []),
            required_weekly_slots=int(c.get("contactHours", sum(pattern))),
            mode=c.get("mode", "physical"),
        ))

    offerings = []
    diagnostics = []
    for a in assignments:
        pinned = a.get("pinned") or {}
        fixed = [pinned["day"], int(pinned["slot"])] if pinned else []
        offerings.append(Offering(
            offering_id=a.get("offeringId", a["id"]), course_id=a["courseId"],
            section_ids=list(a.get("sectionIds", [])), teacher_id=a["teacherId"],
            block_pattern=list(a.get("blockPattern") or default_pattern(course_data[a["courseId"]])), fixed_time=fixed,
            student_count=a.get("studentCount"),
            required_room_ids=list(a.get("roomLock", []) or []),
        ))
        for extra in a.get("coTeacherIds", []) or []:
            diagnostics.append({"offering": a["id"], "unsupported": "co-teacher", "value": extra})
        if a.get("mustPrecede"):
            diagnostics.append({"offering": a["id"], "unsupported": "precedence",
                                "value": a["mustPrecede"]})

    teacher_map = {t.teacher_id: t for t in teachers}
    for o in offerings:
        course = next(c for c in courses if c.course_id == o.course_id)
        if o.teacher_id in teacher_map:
            teacher_map[o.teacher_id].qualified_courses.append(course.course_id)

    if constraints.get("priorities"):
        # Priority multipliers are translated to engine weights by the Studio only.
        diagnostics.append({"unsupported": "priorities", "value": constraints["priorities"]})

    rules = dict(DEFAULT_RULES)
    # Four days is a preference unless the department makes it mandatory with
    # hardFourDay; the older enforceFourDay flag is not treated as mandatory.
    rules["max_days_per_section"] = int(constraints.get("maxDaysPerSection", 4))
    rules["min_days_per_section"] = int(constraints.get("minDaysPerSection", 1))
    # The same mandatory rules as the Studio compiler (frontend/js/store.mjs).
    rules["max_daily_hours"] = int(constraints.get("maxTeacherDailyHours", 5))
    rules["max_section_daily_slots"] = int(constraints.get("maxDailyHours", 7))
    rules["hard_distinct_course_days"] = constraints.get("hardCourseSpread") is not False
    rules["gap_target_slots"] = int(constraints.get("gapTarget", 1))
    rules["hard_teacher_weekly_cap"] = constraints.get("hardWeeklyCap") is not False
    rules["hard_teacher_daily_cap"] = constraints.get("hardDailyCap") is not False
    rules["hard_4day"] = bool(constraints.get("hardFourDay"))
    rules["slot8_theory_allowed"] = constraints.get("allowLastSlotTheory") is not False
    rules["hard_gap_cap"] = bool(constraints.get("hardGapCap"))
    rules["short_day_hours"] = int(constraints.get("shortDayHours", DEFAULT_RULES["short_day_hours"]))
    slot_ids = sorted(s.get("slot_id", 0) for s in slots)
    rules["early_start_slot"] = int(constraints.get("earlyStartSlot", slot_ids[:2][-1] if slot_ids else 0))
    rules["last_slot_id"] = last_slot
    rules["lunch_preference_slot"] = (int(constraints.get("lunchSlot", 4))
                                     if constraints.get("protectLunch") else None)

    return Problem(
        problem_id=meta.get("name", "studio-dataset"),
        time_grid=TimeGrid(days=days, slots=slots,
                           lab_windows=[list(w) for w in grid.get("labWindows", [])],
                           blocked=blocked),
        rooms=rooms, teachers=teachers, sections=sections, courses=courses,
        offerings=offerings, rules=rules,
        source={"format": "orarium.dataset.v1", **meta, "diagnostics": diagnostics},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    problem = convert(json.loads(Path(args.input).read_text(encoding="utf-8")))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    problem.save(out)
    print(f"Converted {problem.problem_id}: {len(problem.sections)} sections, "
          f"{len(problem.courses)} courses, {len(problem.teachers)} teachers, "
          f"{len(problem.rooms)} rooms, {len(problem.offerings)} offerings, "
          f"{sum(len(o.block_pattern) for o in problem.offerings)} blocks -> {out}")
    if problem.source.get("diagnostics"):
        print(f"Unsupported studio features recorded: {len(problem.source['diagnostics'])}")


if __name__ == "__main__":
    main()
