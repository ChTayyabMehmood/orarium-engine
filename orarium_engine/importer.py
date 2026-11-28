# ============================================================================
# ORARIUM ENGINE  ·  PHASE 08 / 20  ·  Domain adapter (university-specific)
# File: importer.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Normalize the five messy workbook sheets into the canonical Problem from phase 06.
#
# DESIGN NOTES
# - This is the layer that contains local policy: lab categories, blocked windows, shared classes.
# - Isolating it is what lets the core solver stay general-purpose.
# ============================================================================

"""Import the university Excel workbook into the canonical Problem model.

The workbook is messy by design: three different column layouts, inconsistent
teacher names, time/room/code typos, merged classes recorded as free text, and
MS/PhD sheets mixed with undergraduate data.  This module normalizes all of it.

It also extracts the current timetable as ``original_placements`` so the same
schedule can be used as a baseline for the independent verifier.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .models import (
    DAYS, DEFAULT_RULES, Course, Offering, Problem, Room, Section, SlotWindow,
    Teacher, TimeGrid,
)
from .xlsx import read_workbook

UNDERGRAD_SHEETS = {"BSCS": "BSCS", "BSIT": "BSIT", "BSAI": "BSAI"}
GRAD_SHEETS = {"MSAI", "PHD CS"}
LAB_PREFIXES = ("CSL", "CEL", "GSL", "AIL", "ITL", "SEL", "PHL", "CYL")

SLOT_TIMES = [
    ("08:30", "09:25"), ("09:30", "10:25"), ("10:30", "11:25"),
    ("11:30", "12:25"), ("12:30", "13:25"), ("13:30", "14:25"),
    ("14:30", "15:25"), ("15:30", "16:25"), ("16:30", "17:25"),
]

TEACHER_ALIASES = {
    "Mr. Rizwan Kahlid": "Mr. Rizwan Khalid",
    "Mr. Rizwan Khalid": "Mr. Rizwan Khalid",
    "Mr. Sauood": "Mr. M. Sauood",
    "Mr. M. Sauood": "Mr. M. Sauood",
    "Mr. M. Sauood.": "Mr. M. Sauood",
    "Ms. Aqsa": "Ms. Aqsa Javed",
    "Dr. Junaid": "Dr. Junaid Nasir",
    "Dr. Yasir Iftihar": "Dr. Yasir Iftikhar",
    "Ms. Mehreen": "Ms. Mehreen Tariq",
    "Dr.Azeem": "Dr. Azeem",
    "Dr. Azeem": "Dr. Azeem",
    "Ms.Asma Riffat": "Ms. Asma Riffat",
    "MS. Iqra Nazir": "Ms. Iqra Nazir",
    "Ms. Anna Bashir": "Ms. Anna Bashir",
    "Ms. Sarah Chaudhry": "Ms. Sarah Chaudhry",
    "Mr. Noman Sarwar": "Mr. Noman Sarwar",
    "M Umar Tariq": "Mr. Umar Tariq",
    "Hafiz M Hassan Ameer": "Hafiz M. Hassan Ameer",
    "Dr. Amin Ullah": "Dr. Amin Ullah",
    "Dr. Aroosa": "Dr. Aroosa",
    "Dr. Azeem": "Dr. Azeem",
    "ODL": "",
    "Online": "",
}


@dataclass
# --- PHASE 08 · class ImportOptions: engine stage marker ---
class ImportOptions:
    lecture_capacity: int = 50
    lab_capacity: int = 50
    regular_section_size: int = 50
    senior_section_size: int = 25
    pfm_max_hours: int = 15
    vfm_max_hours: int = 8
    hard_4day: bool = True
    drop_after_hours: bool = True
    include_semester_0: bool = False


@dataclass
# --- PHASE 08 · class RawEntry: engine stage marker ---
class RawEntry:
    sheet: str
    program: str
    section_raw: str
    section_id: str
    course_raw: str
    course_id: str
    title: str
    status: str
    credits: int | None
    teacher_raw: str
    teacher_id: str
    role: str
    day: str
    start_min: int
    end_min: int
    room_raw: str
    room_id: str
    is_lab: bool
    row: int


@dataclass
# --- PHASE 08 · class ImportReport: engine stage marker ---
class ImportReport:
    sheets: list[str] = field(default_factory=list)
    entries: int = 0
    sections: int = 0
    courses: int = 0
    teachers: int = 0
    rooms: int = 0
    dropped_after_hours: int = 0
    warnings: list[str] = field(default_factory=list)
    baseline_violations: dict = field(default_factory=dict)

    # --- PHASE 08 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        return {
            "sheets": self.sheets,
            "entries": self.entries,
            "sections": self.sections,
            "courses": self.courses,
            "teachers": self.teachers,
            "rooms": self.rooms,
            "dropped_after_hours": self.dropped_after_hours,
            "warnings": self.warnings,
            "baseline_violations": self.baseline_violations,
        }


# ---------------------------------------------------------------------------
# Normalizers
# ---------------------------------------------------------------------------
# --- PHASE 08 · def norm_code: engine stage marker ---
def norm_code(raw: str) -> str:
    s = str(raw).strip().upper()
    s = s.replace("–", "-")
    s = re.split(r"/", s)[0].strip()          # ISL 101/HSS 116 -> ISL 101
    s = re.sub(r"[^A-Z0-9]+", " ", s)
    s = re.sub(r"([A-Z]+)(\d+)", r"\1 \2", s)  # CEN122 -> CEN 122
    return re.sub(r"\s+", " ", s).strip()


# --- PHASE 08 · def norm_room: engine stage marker ---


def norm_room(raw: str) -> str:
    s = str(raw).strip().upper().replace(" ", "")
    s = s.replace("FT-", "FT")
    s = s.rstrip(")")
    if s in {"ONLINE", "ON-LINE", "ONLINE)"}:
        return "ONLINE"
    return s


# --- PHASE 08 · def norm_teacher: engine stage marker ---


def norm_teacher(raw: str) -> str:
    s = str(raw).strip()
    s = re.sub(r"^ODL\s*/?\s*", "", s, flags=re.I)
    s = re.sub(r"\s*\((PFM|VFM|MS Faculty|IPFP|Online)\)", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip().rstrip(".")
    s = re.sub(r"^(Dr|Ms|Mr|Prof)\.?\s*", lambda m: m.group(1) + ". ", s, flags=re.I)
    for old, new in TEACHER_ALIASES.items():
        if s.lower() == old.lower():
            return new
    return s


# --- PHASE 08 · def teacher_id_for: engine stage marker ---


def teacher_id_for(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").upper()
    return f"T-{slug}" if slug else "T-TBD"


# --- PHASE 08 · def parse_section: engine stage marker ---


def parse_section(raw: str) -> tuple[int, str] | None:
    m = re.search(r"Semester\s*-?\s*(\d+)\s*([A-Za-z]?)", raw, flags=re.I)
    if not m:
        return None
    sem = int(m.group(1))
    letter = (m.group(2) or "A").upper()
    return sem, letter


# --- PHASE 08 · def parse_time: engine stage marker ---


def parse_time(raw: str) -> tuple[int, int] | None:
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*-+\s*(\d{1,2})(?::(\d{2}))?", raw)
    if not m:
        return None
    h1, m1, h2, m2 = int(m.group(1)), int(m.group(2) or 0), int(m.group(3)), int(m.group(4) or 0)
    # --- PHASE 08 · def fix: engine stage marker ---
    def fix(h: int) -> int:
        return h + 12 if h < 7 else h      # 1:30 -> 13:30, 6:00 -> 18:00
    start = fix(h1) * 60 + m1
    end = fix(h2) * 60 + m2
    if end <= start:
        end += 12 * 60
    return start, end


# --- PHASE 08 · def slot_for_start: engine stage marker ---


def slot_for_start(start_min: int) -> int:
    return int(round((start_min - 8 * 60 - 30) / 60))


# --- PHASE 08 · def duration_hours: engine stage marker ---


def duration_hours(start_min: int, end_min: int) -> int:
    return max(1, int(round((end_min - start_min) / 60)))


# --- PHASE 08 · def is_lab_course: engine stage marker ---


def is_lab_course(code: str, title: str) -> bool:
    if re.search(r"\blab\b", title, flags=re.I):
        return True
    first = code.split()[0] if code.split() else ""
    return first.startswith(LAB_PREFIXES)


# --- PHASE 08 · def infer_block_pattern: engine stage marker ---


def infer_block_pattern(credits: int | None, lab: bool, scheduled: bool) -> list[int]:
    if not scheduled:
        return []
    if lab:
        return [3]
    if credits is None:
        return [2, 1]
    if credits >= 3:
        return [2, 1]
    if credits == 2:
        return [2]
    if credits == 1:
        return [1]
    return [1]


# ---------------------------------------------------------------------------
# Sheet parsing
# ---------------------------------------------------------------------------
# --- PHASE 08 · def _find_code_column: engine stage marker ---
def _find_code_column(cells: dict, max_row: int = 6) -> int | None:
    for (c, r), v in cells.items():
        if r <= max_row and isinstance(v, str) and v.strip().lower() == "course code":
            return c
    return None


# --- PHASE 08 · def _find_day_columns: engine stage marker ---


def _find_day_columns(cells: dict) -> dict[str, int]:
    for (c, r), v in cells.items():
        if isinstance(v, str) and v.strip() == "Mon":
            mapping = {}
            for cc in range(c, c + 5):
                val = cells.get((cc, r))
                if isinstance(val, str) and val.strip() in DAYS:
                    mapping[val.strip()] = cc
            if len(mapping) == 5:
                return mapping
    return {}


# --- PHASE 08 · def _find_sections: engine stage marker ---


def _find_sections(cells: dict) -> list[tuple[int, str]]:
    found = []
    for (c, r), v in cells.items():
        if c <= 3 and isinstance(v, str) and re.match(r"\s*Semester", v, flags=re.I):
            found.append((r, re.sub(r"\s+", " ", v).strip()))
    return sorted(set(found))


# --- PHASE 08 · def _split_cell: engine stage marker ---


def _split_cell(cell: str) -> list[str]:
    return [p.strip() for p in re.split(r"[\n;]+", str(cell)) if p.strip()]


# --- PHASE 08 · def parse_sheet: engine stage marker ---


def parse_sheet(sheet: str, program: str, cells: dict, options: ImportOptions,
                report: ImportReport) -> tuple[list[RawEntry], list[Section]]:
    code_col = _find_code_column(cells)
    day_cols = _find_day_columns(cells)
    sections_raw = _find_sections(cells)
    if code_col is None or len(day_cols) != 5 or not sections_raw:
        report.warnings.append(f"{sheet}: could not detect layout")
        return [], []

    max_row = max(r for _, r in cells)
    entries: list[RawEntry] = []
    sections: list[Section] = []
    seen_section_ids: Counter = Counter()

    for idx, (row, section_raw) in enumerate(sections_raw):
        end_row = sections_raw[idx + 1][0] if idx + 1 < len(sections_raw) else max_row + 1
        parsed = parse_section(section_raw)
        if parsed is None:
            report.warnings.append(f"{sheet}: unparsed section header {section_raw!r}")
            continue
        sem, letter = parsed
        if sem == 0 and not options.include_semester_0:
            # Allied/remedial evening courses are out of the undergraduate grid.
            continue
        base_id = f"{program}-S{sem}{letter}"
        seen_section_ids[base_id] += 1
        section_id = base_id if seen_section_ids[base_id] == 1 else f"{base_id}-{seen_section_ids[base_id]}"
        size = options.senior_section_size if sem >= 7 else options.regular_section_size
        sections.append(Section(
            section_id=section_id,
            program=program,
            semester=sem,
            label=f"{program} {sem}{letter}",
            student_count=size,
            target_days=4,
            in_scope=True,
        ))

        for rr in range(row + 1, end_row):
            raw_code = cells.get((code_col, rr))
            if not isinstance(raw_code, str) or not raw_code.strip():
                continue
            if raw_code.strip().lower() == "course code":
                continue
            if re.match(r"Total\s+Credit", raw_code, flags=re.I):
                continue
            code = norm_code(raw_code)
            if not code:
                continue
            title = re.sub(r"\s+", " ", str(cells.get((code_col + 1, rr), ""))).strip()
            status = str(cells.get((code_col + 2, rr), "")).strip()
            credits_raw = cells.get((code_col + 3, rr))
            try:
                credits = int(float(str(credits_raw))) if credits_raw not in (None, "") else None
            except ValueError:
                credits = None
            teacher_raw = str(cells.get((code_col + 4, rr), "")).strip()
            teacher = norm_teacher(teacher_raw)
            if not teacher:
                teacher = f"TBD-{code}-{section_id}"
            elif teacher.upper().startswith("NEW PFM"):
                teacher = f"TBD-PFM-{code}-{section_id}"
            role = "VFM" if ("VFM" in status.upper() or status.strip().upper() == "V") else "PFM"
            lab = is_lab_course(code, title)

            for day, col in day_cols.items():
                raw_cell = cells.get((col, rr))
                if not isinstance(raw_cell, str) or not raw_cell.strip():
                    continue
                for part in _split_cell(raw_cell):
                    tm = parse_time(part)
                    if tm is None:
                        continue
                    start, end = tm
                    rm = re.search(r"\(([^)]+)\)", part)
                    if rm:
                        room_raw = rm.group(1)
                    else:
                        tail = re.sub(
                            r"^\s*\d{1,2}(?::\d{2})?\s*-+\s*\d{1,2}(?::\d{2})?",
                            "", part,
                        ).strip()
                        room_raw = tail.strip("() ")
                    room = norm_room(room_raw)
                    entries.append(RawEntry(
                        sheet=sheet, program=program, section_raw=section_raw,
                        section_id=section_id, course_raw=raw_code.strip(),
                        course_id=code, title=title, status=status, credits=credits,
                        teacher_raw=teacher_raw, teacher_id=teacher_id_for(teacher),
                        role=role, day=day, start_min=start, end_min=end,
                        room_raw=room_raw, room_id=room, is_lab=lab, row=rr,
                    ))

    return entries, sections


# ---------------------------------------------------------------------------
# Problem construction
# ---------------------------------------------------------------------------
# --- PHASE 08 · def build_problem: engine stage marker ---
def build_problem(workbook: dict, options: ImportOptions | None = None) -> tuple[Problem, ImportReport]:
    options = options or ImportOptions()
    report = ImportReport(sheets=list(workbook.keys()))
    report.sheets = list(workbook.keys())

    all_entries: list[RawEntry] = []
    sections: list[Section] = []
    for sheet, program in UNDERGRAD_SHEETS.items():
        if sheet not in workbook:
            report.warnings.append(f"missing sheet {sheet}")
            continue
        entries, sheet_sections = parse_sheet(sheet, program, workbook[sheet], options, report)
        all_entries.extend(entries)
        sections.extend(sheet_sections)

    # ------------------------------------------------------------------
    # Rooms: infer from the current timetable.
    # ------------------------------------------------------------------
    physical_rooms = {e.room_id for e in all_entries if e.room_id and e.room_id != "ONLINE"}
    rooms: list[Room] = []
    for rid in sorted(physical_rooms):
        if rid == "E-L":
            room = Room(rid, "Electronics / Hardware Lab", "lab", "electronics",
                        options.lab_capacity, ["electronics", "physics_equipment"])
        elif rid in {"PL1", "PL2", "SL1", "SL2", "NW-L"}:
            room = Room(rid, rid, "lab", "computing", options.lab_capacity, ["computing"])
        else:
            room = Room(rid, rid, "lecture", "standard", options.lecture_capacity)
        rooms.append(room)

    # ------------------------------------------------------------------
    # Courses: infer type, pattern, room policy, lab category.
    #
    # Some codes are reused for both a theory course and its lab in different
    # batches (e.g. SEN 320).  Split identity by (code, theory/lab) so the room
    # policy and block pattern stay correct.
    # ------------------------------------------------------------------
    code_types: dict[str, set[bool]] = defaultdict(set)
    for e in all_entries:
        code_types[e.course_id].add(e.is_lab)

    # --- PHASE 08 · def entry_course_id: engine stage marker ---

    def entry_course_id(e: RawEntry) -> str:
        if len(code_types[e.course_id]) > 1 and e.is_lab:
            return f"{e.course_id} (Lab)"
        return e.course_id

    by_course: dict[str, list[RawEntry]] = defaultdict(list)
    for e in all_entries:
        by_course[entry_course_id(e)].append(e)

    courses: list[Course] = []
    for course_id, es in sorted(by_course.items()):
        code = es[0].course_id
        titles = [e.title for e in es if e.title]
        title = max(titles, key=len) if titles else code
        credits_counts = [e.credits for e in es if e.credits is not None]
        credits = Counter(credits_counts).most_common(1)[0][0] if credits_counts else 3
        lab = any(e.is_lab for e in es)
        scheduled = any(e.room_id != "" for e in es)
        pattern = infer_block_pattern(credits, lab, scheduled)
        rooms_used = {e.room_id for e in es if e.room_id}
        online = rooms_used == {"ONLINE"} or (not rooms_used and "ONLINE" in [e.room_id for e in es])
        unscheduled = bool(re.search(r"\b(FYP|Project|Internship)\b", title, flags=re.I)) and not rooms_used

        if unscheduled:
            courses.append(Course(
                course_id=course_id, code=code, title=title, credit_hours=credits,
                course_type="theory", block_pattern=[], required_room_type="none",
                mode="unscheduled",
            ))
            continue

        if lab:
            category = "electronics" if "E-L" in rooms_used else "computing"
            features = ["electronics"] if category == "electronics" else ["computing"]
            courses.append(Course(
                course_id=course_id, code=code, title=title, credit_hours=credits,
                course_type="lab", block_pattern=pattern,
                required_room_type="lab", required_features=features,
                lab_category=category, mode="online" if online else "physical",
            ))
        else:
            courses.append(Course(
                course_id=course_id, code=code, title=title, credit_hours=credits,
                course_type="theory", block_pattern=pattern,
                required_room_type="none" if online else "lecture",
                mode="online" if online else "physical",
            ))

    course_map = {c.course_id: c for c in courses}
    entry_course: dict[tuple[str, str, str, int], str] = {}
    for e in all_entries:
        entry_course[(e.section_id, e.course_id, e.teacher_id, e.row)] = entry_course_id(e)

    # ------------------------------------------------------------------
    # Teachers
    # ------------------------------------------------------------------
    by_teacher: dict[str, list[RawEntry]] = defaultdict(list)
    for e in all_entries:
        by_teacher[e.teacher_id].append(e)

    teachers: list[Teacher] = []
    for tid, es in sorted(by_teacher.items()):
        name = norm_teacher(es[0].teacher_raw)
        if not name:
            name = "Online / ODL"
        elif name.upper().startswith("NEW PFM"):
            name = "TBD — new PFM"
        role = "VFM" if any(e.role == "VFM" for e in es) else "PFM"
        cap = options.vfm_max_hours if role == "VFM" else options.pfm_max_hours
        days = sorted({e.day for e in es}, key=DAYS.index)
        windows = []
        if role == "VFM":
            # Visiting faculty: assume they are on campus on the days they teach.
            windows = [SlotWindow(d, list(range(9)), "VFM campus day") for d in days]
        teachers.append(Teacher(
            teacher_id=tid, name=name, role=role,
            max_weekly_hours=cap, max_daily_hours=5,
            available_windows=windows,
            qualified_courses=sorted({e.course_id for e in es}),
        ))
    teacher_map = {t.teacher_id: t for t in teachers}

    # MS/PhD fixed commitments for teachers who also teach undergraduate.
    grad_busy = _grad_busy_windows(workbook)
    for tid, windows in grad_busy.items():
        if tid in teacher_map:
            teacher_map[tid].fixed_busy.extend(windows)

    # ------------------------------------------------------------------
    # Offerings: one per (section, course, teacher)
    # ------------------------------------------------------------------
    grouped: dict[tuple[str, str, str], list[RawEntry]] = defaultdict(list)
    for e in all_entries:
        grouped[(e.section_id, entry_course_id(e), e.teacher_id)].append(e)

    offerings: list[Offering] = []
    for (section_id, course_id, teacher_id), es in sorted(grouped.items()):
        course = course_map.get(course_id)
        if course is None or course.mode == "unscheduled":
            continue
        # Use the section's own credit value for the weekly pattern.  The same
        # code can appear with different credits in different programs.
        entry_credits = next((e.credits for e in es if e.credits is not None), course.credit_hours)
        pattern = infer_block_pattern(entry_credits, course.course_type == "lab", True)
        # Some 0/1-credit Quran courses have three contact hours in the source
        # timetable; use the real contact load rather than the credit count.
        orig_hours = sum(duration_hours(e.start_min, e.end_min) for e in es)
        if course.course_type == "theory" and entry_credits in (0, 1) and orig_hours >= 3:
            pattern = [3]
        placements = []
        after_hours = False
        for e in es:
            slot = slot_for_start(e.start_min)
            dur = duration_hours(e.start_min, e.end_min)
            if slot < 0 or slot + dur > 9:
                after_hours = True
            placements.append({
                "day": e.day, "start_slot": slot, "slots": list(range(slot, slot + dur)),
                "room_id": e.room_id if e.room_id != "ONLINE" else None,
                "duration": dur,
            })
        if after_hours and options.drop_after_hours:
            report.dropped_after_hours += 1
            continue
        title = course.title
        m = re.search(r"Elective\s*(\d+)", title, flags=re.I)
        elective_group = f"{section_id}-E{m.group(1)}" if m else ""
        oid = f"OFF-{section_id}-{course_id.replace(' ', '')}"
        while any(o.offering_id == oid for o in offerings):
            oid += "X"
        offerings.append(Offering(
            offering_id=oid, course_id=course_id, section_ids=[section_id],
            teacher_id=teacher_id, block_pattern=pattern,
            elective_group=elective_group, original_placements=placements,
        ))

    # Merge identical shared classes across sections.
    offerings = _merge_shared(offerings)

    # Keep only sections that have at least one offering.
    active_sections = {sid for o in offerings for sid in o.section_ids}
    sections = [s for s in sections if s.section_id in active_sections]

    # ------------------------------------------------------------------
    # Time grid and rules
    # ------------------------------------------------------------------
    time_grid = TimeGrid(
        days=list(DAYS),
        slots=[{"slot_id": i, "start": a, "end": b} for i, (a, b) in enumerate(SLOT_TIMES)],
        lab_windows=[[0, 1, 2], [3, 4, 5], [6, 7, 8]],
        blocked=[
            SlotWindow("Fri", [5], "Friday Jummah Prayer Break"),
            SlotWindow("Wed", [7], "Weekly CSP & Departmental Events"),
        ],
    )

    rules = dict(DEFAULT_RULES)
    rules["max_days_per_section"] = 4
    rules["hard_4day"] = options.hard_4day
    rules["max_daily_hours"] = 5
    rules["slot8_theory_allowed"] = True

    problem = Problem(
        problem_id="university-fall-2026",
        time_grid=time_grid,
        rooms=rooms,
        teachers=teachers,
        sections=sections,
        courses=courses,
        offerings=offerings,
        rules=rules,
        source={
            "file": "Finalize Timetable Fall 2026.xlsx",
            "import_options": options.__dict__,
            "raw_entries": len(all_entries),
            "dropped_after_hours": report.dropped_after_hours,
        },
    )

    report.entries = len(all_entries)
    report.sections = len(sections)
    report.courses = len(courses)
    report.teachers = len(teachers)
    report.rooms = len(rooms)
    return problem, report


# --- PHASE 08 · def _merge_shared: engine stage marker ---


def _merge_shared(offerings: list[Offering]) -> list[Offering]:
    """Merge offerings that are the same class taught to multiple sections."""
    merged: list[Offering] = []
    by_signature: dict[tuple, Offering] = {}
    for o in offerings:
        sig = (
            o.course_id, o.teacher_id,
            tuple(sorted((p["day"], p["start_slot"], p.get("room_id") or "")
                         for p in o.original_placements)),
        )
        if sig in by_signature:
            existing = by_signature[sig]
            existing.section_ids = sorted(set(existing.section_ids + o.section_ids))
            existing.shared_group = existing.offering_id
        else:
            by_signature[sig] = o
            merged.append(o)
    return merged


# --- PHASE 08 · def _grad_busy_windows: engine stage marker ---


def _grad_busy_windows(workbook: dict) -> dict[str, list[SlotWindow]]:
    """Extract MS/PhD teaching times as fixed busy windows for shared teachers."""
    busy: dict[str, list[SlotWindow]] = defaultdict(list)
    for sheet in GRAD_SHEETS:
        cells = workbook.get(sheet)
        if not cells:
            continue
        code_col = _find_code_column(cells)
        day_cols = _find_day_columns(cells)
        if code_col is None or len(day_cols) != 5:
            continue
        for (c, r), raw in cells.items():
            if c != code_col or not isinstance(raw, str) or raw.strip().lower() == "course code":
                continue
            teacher = norm_teacher(str(cells.get((code_col + 4, r), "")))
            if not teacher:
                continue
            tid = teacher_id_for(teacher)
            for day, col in day_cols.items():
                cell = cells.get((col, r))
                if not isinstance(cell, str) or not cell.strip():
                    continue
                tm = parse_time(cell)
                if not tm:
                    continue
                start, end = tm
                slot = slot_for_start(start)
                dur = duration_hours(start, end)
                busy[tid].append(SlotWindow(day, list(range(max(0, slot), max(0, slot) + dur)),
                                            "MS/PhD teaching"))
    return busy


# --- PHASE 08 · def import_real_workbook: engine stage marker ---


def import_real_workbook(path: str | Path, options: ImportOptions | None = None):
    workbook = read_workbook(path)
    return build_problem(workbook, options)
