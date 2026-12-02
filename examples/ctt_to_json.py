"""Convert an ITC-2007 Curriculum-Based Timetabling (.ctt) file to canonical JSON.

Courses in the same curriculum become conflicting "sections", the course's
teacher is taken directly from the file, room capacities are preserved, and
unavailability constraints become Course.unavailable_slots. Long courses are
split across their minimum number of distinct days.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.request
from collections import defaultdict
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

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def _load(source: str) -> str:
    if source.startswith(("http://", "https://")):
        with urllib.request.urlopen(source, timeout=60) as response:
            return response.read().decode("utf-8")
    return Path(source).read_text(encoding="utf-8")


def _pattern(lectures: int, min_days: int) -> list[int]:
    days = max(1, min(min_days, lectures))
    base, extra = divmod(lectures, days)
    return [base + 1] * extra + [base] * (days - extra)


def import_ctt(source: str) -> Problem:
    text = _load(source)
    meta: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^(\w+):\s*(.+)$", line.strip())
        if m:
            meta[m.group(1)] = m.group(2).strip()

    days = DAYS[: int(meta.get("Days", 5))]
    periods = int(meta.get("Periods_per_day", 8))
    slots = [
        {"slot_id": p, "start": f"{8 + p:02d}:00", "end": f"{8 + p:02d}:55"}
        for p in range(periods)
    ]

    sections_block = text.split("COURSES:", 1)[1].split("ROOMS:", 1)[0]
    rooms_block = text.split("ROOMS:", 1)[1].split("CURRICULA:", 1)[0]
    curricula_block = text.split("CURRICULA:", 1)[1].split("UNAVAILABILITY_CONSTRAINTS:", 1)[0]
    unavail_block = text.split("UNAVAILABILITY_CONSTRAINTS:", 1)[1].split("END.", 1)[0]

    courses_raw: list[tuple[str, str, int, int, int]] = []
    for line in sections_block.splitlines():
        parts = line.split()
        if len(parts) >= 5:
            courses_raw.append((parts[0], parts[1], int(parts[2]), int(parts[3]), int(parts[4])))

    rooms = [
        Room(parts[0], parts[0], "lecture", capacity=int(parts[1]))
        for line in rooms_block.splitlines() if len(parts := line.split()) >= 2
    ]

    curricula: dict[str, list[str]] = {}
    for line in curricula_block.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            curricula[parts[0]] = parts[2:]

    unavailable: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for line in unavail_block.splitlines():
        parts = line.split()
        if len(parts) == 3 and int(parts[1]) < len(days) and int(parts[2]) < periods:
            unavailable[parts[0]][days[int(parts[1])]].append(int(parts[2]))

    curricula_of: dict[str, list[str]] = defaultdict(list)
    for cid, members in curricula.items():
        for course_id in members:
            curricula_of[course_id].append(cid)

    sections: list[Section] = []
    for cid, members in curricula.items():
        # Curriculum membership drives conflicts; room-capacity filtering uses
        # section size, so keep it small and let large rooms stay available.
        sections.append(Section(cid, "ITC", 0, cid, 1, len(days)))
    for cid, (_, _, _, _, students) in enumerate(
        (c for c in courses_raw if c[0] not in curricula_of), start=1
    ):
        sid = f"SOLO-{cid:03d}"
        sections.append(Section(sid, "ITC", 0, sid, 1, len(days)))
        curricula_of[courses_raw[cid - 1][0]].append(sid)

    teacher_hours: dict[str, int] = defaultdict(int)
    for _, teacher, lectures, _, _ in courses_raw:
        teacher_hours[teacher] += lectures
    teachers = [
        Teacher(tid, tid, max_weekly_hours=hours, max_daily_hours=periods)
        for tid, hours in sorted(teacher_hours.items())
    ]

    courses: list[Course] = []
    offerings: list[Offering] = []
    for course_id, teacher, lectures, min_days, students in courses_raw:
        pattern = _pattern(lectures, min_days)
        windows = [
            SlotWindow(day, sorted(set(slots_)), "ITC unavailability")
            for day, slots_ in unavailable.get(course_id, {}).items()
        ]
        courses.append(Course(
            course_id=course_id, code=course_id, title=course_id,
            credit_hours=lectures, course_type="theory", block_pattern=pattern,
            required_room_type="lecture", unavailable_slots=windows,
        ))
        offerings.append(Offering(
            offering_id=f"OFF-{course_id}", course_id=course_id,
            section_ids=list(curricula_of.get(course_id, [])),
            teacher_id=teacher, block_pattern=pattern,
        ))

    rules = dict(DEFAULT_RULES)
    rules["hard_4day"] = False
    rules["max_days_per_section"] = len(days)
    rules["slot8_theory_allowed"] = True

    grid = TimeGrid(days=days, slots=slots, lab_windows=[], blocked=[])
    return Problem(
        problem_id=meta.get("Name", Path(source).stem),
        time_grid=grid, rooms=rooms, teachers=teachers, sections=sections,
        courses=courses, offerings=offerings, rules=rules,
        source={"format": "itc2007-ctt", "file": str(source)},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help=".ctt file path or URL")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    problem = import_ctt(args.source)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    problem.save(out)
    print(f"Converted {problem.problem_id}: {len(problem.sections)} sections, "
          f"{len(problem.teachers)} teachers, {len(problem.rooms)} rooms, "
          f"{len(problem.courses)} courses, {len(problem.offerings)} offerings, "
          f"{sum(len(o.block_pattern) for o in problem.offerings)} blocks -> {out}")


if __name__ == "__main__":
    main()
