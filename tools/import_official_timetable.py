"""Convert the official BS(CS&IT) timetable workbook into a Studio dataset.

The workbook is a real departmental timetable with one sheet per programme.
Each section block starts with a "Semester ..." header and each row is one
course allocation, with day cells such as ``8:30-10:25(B2)``.

The converter emits:

* a Studio dataset (``*.json``) for the day programmes (BSCS, BSIT, BSAI);
* the original timetable as an Orarium schedule, for before/after comparison;
* a small manifest with source hash and conversion assumptions.

Run it from the repository root:

    python3 tools/import_official_timetable.py \
        datasets/official/BS-CS-IT-Timetable-Fall-2026.xlsx \
        --out datasets/official/bs-cs-it-fall-2026.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

try:
    from openpyxl import load_workbook
except ImportError as exc:  # pragma: no cover - documented install path
    raise SystemExit('Install the workbook extra first: pip install -e ".[workbook]"') from exc

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]
SLOT_STARTS = [8 * 60 + 30 + 60 * i for i in range(9)]
SLOT_TIMES = [(f"{m // 60:02d}:{m % 60:02d}", f"{(m + 60) // 60:02d}:{(m + 60) % 60:02d}")
              for m in SLOT_STARTS]
LAB_WINDOWS = [[0, 1, 2], [3, 4, 5], [6, 7, 8]]
PROGRAMS = {
    "BSCS": {"code": 1, "title": 2, "status": 3, "credits": 4, "teacher": 5,
             "type": 11, "days": range(6, 11), "header": 2},
    "BSIT": {"code": 2, "title": 3, "status": 4, "credits": 5, "teacher": 6,
             "type": 7, "days": range(8, 13), "header": 3},
    "BSAI": {"code": 1, "title": 2, "status": 3, "credits": 4, "teacher": 5,
             "type": 6, "days": range(7, 12), "header": 2},
}
ENTRY = re.compile(
    r"(\d{1,2})[:.](\d{2})\s*-\s*(\d{1,2})[:.](\d{2})\s*(?:\(([^)]*)\)|(ONLINE))?",
    re.IGNORECASE,
)
HEADER = re.compile(r"Semester[\s-]*(\d+)\s*([A-Za-z])?", re.IGNORECASE)
ROOM_ALIASES = {"FT-5": "FT5", "FT-7": "FT7", "NW-L": "Networks Lab", "E-L": "Electronics Lab"}
# Named computing/electronics labs in the workbook. PL1 and SL2 also host
# theory classes in the original week (mixed-use), so they carry the extra
# "theory" feature; PL2 and SL1 remain lab-only.
LAB_ROOM_CODES = {"PL1", "PL2", "SL1", "SL2"}
MIXED_USE_LAB_CODES = {"PL1", "SL2"}


@dataclass
class Entry:
    day: str
    start: int
    duration: int
    room: str | None


@dataclass
class Row:
    section: str
    program: str
    semester: int
    code: str
    title: str
    status: str
    credits: float
    teacher: str
    course_type: str
    entries: list[Entry] = field(default_factory=list)


def clean(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def slot_index(hour: int, minute: int) -> int | None:
    if hour < 8:
        hour += 12
    minutes = hour * 60 + minute
    try:
        return SLOT_STARTS.index(minutes)
    except ValueError:
        return None


def parse_entries(value: str) -> list[Entry]:
    out: list[Entry] = []
    for match in ENTRY.finditer(value):
        h1, m1, h2, m2, room, online = match.groups()
        start_hour = int(h1)
        # 8:30-... is morning; 2:30-... is afternoon unless an explicit 24h
        # hour was written. The official workbook uses 12-hour times.
        start = slot_index(start_hour, int(m1))
        if start is None:
            continue
        end_minutes = int(h2) * 60 + int(m2)
        if int(h2) < 8:
            end_minutes += 12 * 60
        start_minutes = SLOT_STARTS[start]
        duration = round((end_minutes - start_minutes) / 60)
        if duration <= 0 or start + duration > len(SLOT_STARTS):
            continue
        label = clean(room or online or "")
        normalized = ROOM_ALIASES.get(label.upper(), label)
        if normalized.lower() in {"online", "ol", "online class"}:
            normalized = None
        out.append(Entry(day="", start=start, duration=duration, room=normalized or None))
    return out


def clean_teacher(value: str) -> str:
    name = clean(value)
    name = re.sub(r"^ODL\s*/\s*", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\([^)]*\)", "", name).strip(" /")
    name = re.sub(r"\bODL\b", "", name, flags=re.IGNORECASE).strip(" /")
    return clean(name) or "ODL"


def teacher_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def room_key(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "", name)


def room_id(name: str) -> str:
    return f"R-{room_key(name)}"


def section_id(program: str, label: str) -> str:
    return f"S-{room_key(label)}"




def teacher_id(name: str) -> str:
    return f"T-{teacher_key(name)}"


def is_lab(code: str, title: str, course_type: str) -> bool:
    """Official lab rows say "Lab" in the type or title.

    A code-ending heuristic would misclassify ISL 101 (Islamic Studies), so it
    is deliberately not used.
    """
    return "lab" in course_type.lower() or "lab" in title.lower()


def is_visiting(status: str, teacher: str) -> bool:
    text = f"{status} {teacher}".upper()
    return bool(re.search(r"\bVFM\b|\bV\b", text)) or "VISITING" in text


def parse_workbook(path: Path) -> tuple[list[Row], dict]:
    workbook = load_workbook(path, data_only=True)
    rows: list[Row] = []
    ignored: list[dict] = []
    for sheet, cfg in PROGRAMS.items():
        if sheet not in workbook.sheetnames:
            continue
        ws = workbook[sheet]
        current: tuple[str, str, int] | None = None
        for index in range(1, (ws.max_row or 0) + 1):
            header = clean(ws.cell(index, cfg["header"]).value)
            match = HEADER.search(header)
            if match:
                number = int(match.group(1))
                letter = (match.group(2) or "").upper()
                label = f"{sheet} {number}{letter}".strip()
                current = (label, sheet, number)
                continue
            code = clean(ws.cell(index, cfg["code"]).value)
            if not code or not current:
                continue
            if re.match(r"^(course code|total|note|pre[\s-]*req)", code, re.IGNORECASE):
                continue
            entries: list[Entry] = []
            for offset, column in enumerate(cfg["days"]):
                value = ws.cell(index, column).value
                if not isinstance(value, str) or not ENTRY.search(value):
                    continue
                for entry in parse_entries(value):
                    entry.day = DAYS[offset]
                    entries.append(entry)
            if not entries:
                ignored.append({"sheet": sheet, "row": index, "code": code,
                                "reason": "no usable day/time cell"})
                continue
            title = clean(ws.cell(index, cfg["title"]).value)
            status = clean(ws.cell(index, cfg["status"]).value)
            teacher = clean_teacher(ws.cell(index, cfg["teacher"]).value)
            course_type = clean(ws.cell(index, cfg["type"]).value)
            try:
                credits = float(ws.cell(index, cfg["credits"]).value or 0)
            except (TypeError, ValueError):
                credits = 0.0
            rows.append(Row(current[0], sheet, current[2], code, title, status,
                            credits, teacher, course_type, entries))
    workbook.close()
    return rows, {"ignored_rows": ignored}


def build(rows: list[Row], source: Path) -> tuple[dict, dict, dict]:
    section_info: dict[str, dict] = {}
    teachers: dict[str, dict] = {}
    courses: dict[str, dict] = {}
    assignments: list[dict] = []
    counts: dict[str, int] = defaultdict(int)

    for row in rows:
        sid = section_id(row.program, row.section)
        section = section_info.setdefault(sid, {
            "id": sid, "label": row.section, "program": row.program,
            "semester": row.semester, "strength": 50, "targetDays": 1,
            "_days": set(), "maxDaily": 0, "_daily": defaultdict(int),
        })
        for entry in row.entries:
            section["_days"].add(entry.day)
            section["_daily"][entry.day] += entry.duration
            section["maxDaily"] = max(section["maxDaily"], section["_daily"][entry.day])

        key = teacher_key(row.teacher)
        teacher = teachers.setdefault(key, {
            "id": teacher_id(row.teacher), "name": row.teacher, "role": "regular",
            "maxWeeklyHours": 8, "maxDailyHours": 6, "maxConsecutiveHours": None,
            "availableWindows": [], "hardUnavailable": [], "soft": {},
            "_load": 0, "_daily": defaultdict(int), "_days": set(), "_slots": defaultdict(set),
            "_visiting": False,
        })
        if is_visiting(row.status, row.teacher):
            teacher["_visiting"] = True
        for entry in row.entries:
            teacher["_load"] += entry.duration
            teacher["_daily"][entry.day] += entry.duration
            teacher["_days"].add(entry.day)
            teacher["_slots"][entry.day].update(
                range(entry.start, entry.start + entry.duration))

        lab_candidate = is_lab(row.code, row.title, row.course_type)
        pattern = [entry.duration for entry in row.entries]
        # A lab represented by one continuous block stays a lab. A lab split
        # across days (the official SEN 320 case) is kept as a lecture-pattern
        # offering that still requires a lab room, because Orarium's lab rule
        # is one consecutive three-period block.
        kind = "lab" if lab_candidate and len(pattern) == 1 and pattern[0] >= 3 else "lecture"
        if kind == "lab":
            pattern = [3]
        total = sum(pattern)
        online = all(entry.room is None for entry in row.entries)
        credit_hours = row.credits or total
        if (kind == "lecture" and credit_hours == 3
                and pattern not in ([2, 1], [1, 2])):
            # The workbook has one 3-credit row timetabled for a single period.
            # Keep the schedulable hours rather than rejecting the real data.
            credit_hours = total
        cid = f"C-{room_key(row.code)}-{total}{'L' if kind == 'lab' else ''}{'O' if online else ''}"
        courses.setdefault(cid, {
            "id": cid, "code": row.code, "title": row.title,
            "contactHours": total,
            "creditHours": credit_hours,
            "type": kind,
            "mode": "online" if online else "physical",
            # Preserve the real lab requirement instead of normalising every
            # lab course to a lecture room. Mixed-use labs still host theory
            # through their explicit "theory" feature.
            "requiredRoomType": "none" if online else ("lab" if lab_candidate else "lecture"),
        })
        base = f"A-{room_key(row.section)}-{room_key(row.code)}"
        counts[base] += 1
        aid = base if counts[base] == 1 else f"{base}-{counts[base]}"
        assignments.append({
            "id": aid,
            "offeringId": aid,
            "courseId": cid,
            "teacherId": teacher["id"],
            "sectionIds": [sid],
            "studentCount": 50,
            "blockPattern": pattern,
            "_days": [entry.day for entry in row.entries],
            "_entries": [{"day": e.day, "start": e.start, "duration": e.duration,
                          "room": e.room} for e in row.entries],
        })

    sections = []
    for section in section_info.values():
        days = sorted(section.pop("_days"), key=DAYS.index)
        daily = section.pop("_daily")
        section["targetDays"] = max(1, min(5, len(days)))
        section["_maxDaily"] = max(daily.values(), default=0)
        sections.append(section)
    sections.sort(key=lambda s: (s["program"], s["semester"], s["label"]))

    teacher_list = []
    for teacher in teachers.values():
        teacher["maxWeeklyHours"] = max(8, teacher["_load"] + 2)
        teacher["maxDailyHours"] = max(5, max(teacher["_daily"].values(), default=0) + 1)
        if teacher["_visiting"]:
            teacher["role"] = "visiting"
            # Without separate preference data, preserve the days and times the
            # visiting teacher already teaches. The engine weights these wishes
            # far above regular-teacher wishes.
            teacher["soft"] = {
                "preferDays": sorted(teacher["_days"], key=DAYS.index),
                "preferredSlots": [
                    {"day": day, "slots": sorted(teacher["_slots"][day])}
                    for day in DAYS if teacher["_slots"].get(day)
                ],
                "minimizeVisits": True,
            }
        for key in ("_load", "_daily", "_days", "_slots", "_visiting"):
            teacher.pop(key, None)
        teacher_list.append(teacher)
    teacher_list.sort(key=lambda t: t["name"].lower())

    course_list = list(courses.values())
    course_list.sort(key=lambda c: c["code"])

    rooms: dict[str, dict] = {}
    for assignment in assignments:
        for entry in assignment["_entries"]:
            if not entry["room"]:
                continue
            rid = room_id(entry["room"])
            name = entry["room"]
            code = name.upper()
            lab_room = "lab" in name.lower() or code in LAB_ROOM_CODES
            features = ["computing"] if lab_room else []
            if lab_room and code in MIXED_USE_LAB_CODES:
                features.append("theory")
            rooms.setdefault(rid, {
                "id": rid, "name": name,
                "type": "lab" if lab_room else "lecture",
                "category": "computing" if lab_room else "standard",
                "capacity": 120, "features": features,
            })
    room_list = sorted(rooms.values(), key=lambda r: r["name"])

    max_section_daily = max((s.pop("_maxDaily") for s in sections), default=7)
    max_teacher_daily = max((t["maxDailyHours"] for t in teacher_list), default=7)
    dataset = {
        "schema": "orarium.dataset.v1",
        "meta": {
            "name": "Department of Computing — Fall 2026 official timetable",
            "institution": "Department of Computing",
            "term": "Fall 2026",
            "source": source.name,
            "notes": ("Converted from the official BS(CS&IT) workbook. Room capacities, "
                      "section strengths and non-teaching availability were not supplied; "
                      "visiting teachers are given their current days/times as preferences."),
        },
        "timeGrid": {
            "days": DAYS,
            "slots": [{"slot_id": i, "start": start, "end": end}
                      for i, (start, end) in enumerate(SLOT_TIMES)],
            "labWindows": LAB_WINDOWS,
            "blocked": [],
        },
        "teachers": teacher_list,
        "rooms": room_list,
        "courses": course_list,
        "sections": sections,
        "assignments": [{
            key: value for key, value in assignment.items() if not key.startswith("_")
        } for assignment in assignments],
        "constraints": {
            "maxDaysPerSection": 5,
            "minDaysPerSection": 1,
            "maxDailyHours": max(7, max_section_daily),
            "maxTeacherDailyHours": max_teacher_daily,
            "gapTarget": 1,
            "studentGapTarget": 2,
            "hardWeeklyCap": True,
            "hardDailyCap": False,
            "hardCourseSpread": False,
            "hardFourDay": False,
            "hardGapCap": False,
            "allowLastSlotTheory": True,
            "protectLunch": False,
            "lunchSlot": None,
            "shortDayHours": 4,
            "earlyStartSlot": 1,
            "priorities": {"gaps": 3, "visiting": 3},
            "targets": {"fiveDay": 20, "longGaps": 0, "lateShort": 25,
                        "wishes": 10, "idle": 2, "lastPeriod": 10},
        },
    }
    schedule = {
        "schema": "orarium.schedule.v1",
        "problem_id": "official-fall-2026",
        "generatedAt": "2026-12-12T00:00:00.000Z",
        "lockedSessions": [],
        "sessions": [],
    }
    for assignment in assignments:
        for index, entry in enumerate(assignment["_entries"]):
            schedule["sessions"].append({
                "id": f"{assignment['id']}::{index}",
                "offeringId": assignment["id"],
                "assignmentId": assignment["id"],
                "blockIndex": index,
                "courseId": assignment["courseId"],
                "teacherId": assignment["teacherId"],
                "sectionIds": assignment["sectionIds"],
                "studentCount": assignment["studentCount"],
                "day": entry["day"],
                "startSlot": entry["start"],
                "slots": list(range(entry["start"], entry["start"] + entry["duration"])),
                "duration": entry["duration"],
                "roomId": room_id(entry["room"]) if entry["room"] else None,
            })
    manifest = {
        "source": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "sections": len(sections),
        "teachers": len(teacher_list),
        "rooms": len(room_list),
        "courses": len(course_list),
        "allocations": len(assignments),
        "blocks": sum(len(a["blockPattern"]) for a in assignments),
        "visiting_teachers": sum(t["role"] == "visiting" for t in teacher_list),
        "assumptions": [
            "room capacities and section strengths were not in the workbook",
            "teacher availability outside the timetable is unknown",
            "visiting teachers' current days/times are used as their preferences",
            "MSAI and PhD evening sheets are outside the nine-period day grid",
        ],
    }
    return dataset, schedule, manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    rows, meta = parse_workbook(args.workbook)
    dataset, schedule, manifest = build(rows, args.workbook)
    manifest.update(meta)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(dataset, indent=2) + "\n", encoding="utf-8")
    schedule_path = args.out.with_name(args.out.stem + "-original.json")
    schedule_path.write_text(json.dumps(schedule, indent=2) + "\n", encoding="utf-8")
    manifest_path = args.manifest or args.out.with_name(args.out.stem + "-manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}, {schedule_path}, {manifest_path}")
    print(json.dumps({k: manifest[k] for k in
                      ("sections", "teachers", "rooms", "courses", "allocations", "blocks",
                       "visiting_teachers")}, indent=2))


if __name__ == "__main__":
    main()
