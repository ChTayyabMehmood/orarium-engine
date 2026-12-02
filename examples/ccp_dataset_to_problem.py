"""Convert the CCP assignment's synthetic dataset JSON to canonical Problem JSON.

The assignment dataset uses `unavailable_slots`, `category`, singular
`section_id` and `blocked_windows`. This adapter normalises those names and
drops unknown fields so `Problem.load()` can consume the result directly.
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


def convert(data: dict) -> Problem:
    meta = data.get("metadata", {})
    grid = data["time_grid"]

    def clean(item: dict, cls) -> dict:
        names = {f.name for f in fields(cls)}
        out = dict(item)
        if "unavailable_slots" in out and "unavailable" in names:
            out["unavailable"] = out.pop("unavailable_slots")
        return {k: v for k, v in out.items() if k in names}

    def windows(items) -> list[SlotWindow]:
        return [SlotWindow(**w) for w in (items or [])]

    rooms = []
    for r in grid.get("rooms", data.get("rooms", [])):
        item = clean({**r, "name": r.get("name", r["room_id"])}, Room)
        item["unavailable"] = windows(item.get("unavailable", []))
        category = item.get("category", "")
        if item.get("type") == "lab" and category in {"computing", "hardware", "electronics"}:
            item["features"] = [category]
        rooms.append(Room(**item))
    teachers = []
    for t in data["teachers"]:
        item = clean(t, Teacher)
        for key in ("available_windows", "unavailable", "fixed_busy"):
            item[key] = windows(item.get(key, []))
        teachers.append(Teacher(**item))
    sections = [Section(**clean(s, Section)) for s in data["sections"]]

    courses = []
    for c in data["courses"]:
        item = clean(c, Course)
        item.setdefault("code", c["course_id"])
        item.setdefault("title", c.get("title", c["course_id"]))
        item.setdefault("course_type", "lab" if c.get("category") == "lab" else "theory")
        item.setdefault("mode", "physical")
        if item["course_type"] == "lab":
            item.setdefault("required_features", [])
            item.setdefault("lab_category", "")
        item["unavailable_slots"] = windows(item.get("unavailable_slots", []))
        courses.append(Course(**item))
    course_ids = {c.course_id for c in courses}
    section_ids = {s.section_id for s in sections}

    offerings = []
    for o in data["offerings"]:
        if o.get("course_id") not in course_ids:
            raise ValueError(f"Offering {o.get('offering_id')} references unknown course {o.get('course_id')}")
        item = {
            "offering_id": o["offering_id"],
            "course_id": o["course_id"],
            "section_ids": [o["section_id"]] if "section_id" in o else list(o.get("section_ids", [])),
            "teacher_id": o["teacher_id"],
            "block_pattern": o.get("block_pattern", [2, 1]),
            "student_count": o.get("student_count"),
        }
        if not item["section_ids"] or any(sid not in section_ids for sid in item["section_ids"]):
            raise ValueError(f"Offering {o.get('offering_id')} references missing or unknown sections")
        if "contact_hours" in o and sum(item["block_pattern"]) != o["contact_hours"]:
            raise ValueError(f"Offering {o.get('offering_id')} block pattern does not match contact hours")
        offerings.append(Offering(**item))

    # Keep all days open initially. The four-day preference is a soft goal
    # (s8_extra_day); forcing it before slot search empties lab domains when
    # Friday/Wednesday windows are blocked.
    for section in sections:
        section.target_days = len(grid["days"])
    rules = dict(DEFAULT_RULES)
    rules["hard_4day"] = False
    rules["max_days_per_section"] = len(grid["days"])
    return Problem(
        problem_id=meta.get("dataset_name", Path("dataset").stem),
        time_grid=TimeGrid(
            days=grid["days"],
            slots=grid["slots"],
            lab_windows=grid.get("lab_windows", []),
            blocked=[SlotWindow(**b) for b in grid.get("blocked_windows", grid.get("blocked", []))],
        ),
        rooms=rooms, teachers=teachers, sections=sections, courses=courses,
        offerings=offerings, rules=rules, source={"format": "ccp-dataset", **meta},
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


if __name__ == "__main__":
    main()
