# ============================================================================
# ORARIUM ENGINE  ·  PHASE 06 / 20  ·  Canonical domain model
# File: models.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Create one neutral representation of rooms, teachers, sections, courses, offerings and rules.
#
# DESIGN NOTES
# - Every adapter converts its own input into these entities; the solver never sees raw files.
# - JSON persistence makes a solved problem reproducible and diffable.
# ============================================================================

"""Canonical timetable model.

Everything the engine needs is data: rooms, teachers, sections, courses,
offerings, time grid, rules.  No university-specific names or counts are
hardcoded anywhere in this package.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]


@dataclass
# --- PHASE 06 · class SlotWindow: engine stage marker ---
class SlotWindow:
    day: str
    slots: list[int]
    reason: str = ""

    # --- PHASE 06 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        return {"day": self.day, "slots": list(self.slots), "reason": self.reason}


@dataclass
# --- PHASE 06 · class TimeGrid: engine stage marker ---
class TimeGrid:
    days: list[str]
    slots: list[dict]                     # {slot_id, start, end}
    lab_windows: list[list[int]]
    blocked: list[SlotWindow] = field(default_factory=list)

    # --- PHASE 06 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        return {
            "days": list(self.days),
            "slots": [dict(s) for s in self.slots],
            "lab_windows": [list(w) for w in self.lab_windows],
            "blocked": [b.to_dict() for b in self.blocked],
        }

    @property
    # --- PHASE 06 · def slot_ids: engine stage marker ---
    def slot_ids(self) -> list[int]:
        return [s["slot_id"] for s in self.slots]


@dataclass
# --- PHASE 06 · class Room: engine stage marker ---
class Room:
    room_id: str
    name: str
    type: str                 # lecture | lab
    category: str = "standard"  # standard | computing | electronics | online
    capacity: int = 50
    features: list[str] = field(default_factory=list)
    building: str = ""
    active: bool = True
    unavailable: list[SlotWindow] = field(default_factory=list)

    # --- PHASE 06 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        d = asdict(self)
        d["unavailable"] = [u.to_dict() for u in self.unavailable]
        return d


@dataclass
# --- PHASE 06 · class Teacher: engine stage marker ---
class Teacher:
    teacher_id: str
    name: str
    role: str = "PFM"          # PFM | VFM
    max_weekly_hours: int = 15
    max_daily_hours: int = 5
    available_windows: list[SlotWindow] = field(default_factory=list)  # empty => all slots
    unavailable: list[SlotWindow] = field(default_factory=list)
    fixed_busy: list[SlotWindow] = field(default_factory=list)         # MS/PhD etc.
    preferences: dict = field(default_factory=dict)
    qualified_courses: list[str] = field(default_factory=list)

    # --- PHASE 06 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        d = asdict(self)
        for key in ("available_windows", "unavailable", "fixed_busy"):
            d[key] = [w.to_dict() for w in getattr(self, key)]
        return d


@dataclass
# --- PHASE 06 · class Section: engine stage marker ---
class Section:
    section_id: str
    program: str
    semester: int
    label: str
    student_count: int = 50
    target_days: int = 4
    active_days: list[str] = field(default_factory=list)  # empty => all days
    preferred_days: list[str] = field(default_factory=list)
    in_scope: bool = True

    # --- PHASE 06 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
# --- PHASE 06 · class Course: engine stage marker ---
class Course:
    course_id: str
    code: str
    title: str
    credit_hours: int
    course_type: str                 # theory | lab
    block_pattern: list[int]
    required_room_type: str          # lecture | lab | none
    required_room_ids: list[str] = field(default_factory=list)
    required_features: list[str] = field(default_factory=list)
    excluded_room_ids: list[str] = field(default_factory=list)
    lab_category: str = ""
    mode: str = "physical"           # physical | online | unscheduled
    unavailable_slots: list[SlotWindow] = field(default_factory=list)
    required_weekly_slots: int | None = None  # contact periods; separate from academic credit hours

    # --- PHASE 06 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        d = asdict(self)
        d["unavailable_slots"] = [u.to_dict() for u in self.unavailable_slots]
        return d


@dataclass
# --- PHASE 06 · class Offering: engine stage marker ---
class Offering:
    offering_id: str
    course_id: str
    section_ids: list[str]
    teacher_id: str
    block_pattern: list[int]
    elective_group: str = ""
    shared_group: str = ""
    original_placements: list[dict] = field(default_factory=list)
    out_of_scope: bool = False
    fixed_time: list = field(default_factory=list)   # optional [day, start_slot] for the first block
    student_count: int | None = None  # explicit enrolment, especially for shared electives
    required_room_ids: list[str] = field(default_factory=list)  # additional allocation-specific restriction

    # --- PHASE 06 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
# --- PHASE 06 · class Problem: engine stage marker ---
class Problem:
    problem_id: str
    time_grid: TimeGrid
    rooms: list[Room]
    teachers: list[Teacher]
    sections: list[Section]
    courses: list[Course]
    offerings: list[Offering]
    rules: dict = field(default_factory=dict)
    source: dict = field(default_factory=dict)

    # Lookup helpers -------------------------------------------------
    @property
    # --- PHASE 06 · def room_map: engine stage marker ---
    def room_map(self) -> dict[str, Room]:
        return {r.room_id: r for r in self.rooms}

    @property
    # --- PHASE 06 · def teacher_map: engine stage marker ---
    def teacher_map(self) -> dict[str, Teacher]:
        return {t.teacher_id: t for t in self.teachers}

    @property
    # --- PHASE 06 · def section_map: engine stage marker ---
    def section_map(self) -> dict[str, Section]:
        return {s.section_id: s for s in self.sections}

    @property
    # --- PHASE 06 · def course_map: engine stage marker ---
    def course_map(self) -> dict[str, Course]:
        return {c.course_id: c for c in self.courses}

    # --- PHASE 06 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        return {
            "problem_id": self.problem_id,
            "time_grid": self.time_grid.to_dict(),
            "rooms": [r.to_dict() for r in self.rooms],
            "teachers": [t.to_dict() for t in self.teachers],
            "sections": [s.to_dict() for s in self.sections],
            "courses": [c.to_dict() for c in self.courses],
            "offerings": [o.to_dict() for o in self.offerings],
            "rules": dict(self.rules),
            "source": dict(self.source),
        }

    @classmethod
    # --- PHASE 06 · def from_dict: engine stage marker ---
    def from_dict(cls, data: dict) -> Problem:
        return cls(
            problem_id=data["problem_id"],
            time_grid=TimeGrid(
                days=data["time_grid"]["days"],
                slots=data["time_grid"]["slots"],
                lab_windows=data["time_grid"]["lab_windows"],
                blocked=[SlotWindow(**b) for b in data["time_grid"].get("blocked", [])],
            ),
            rooms=[
                Room(**{**r, "unavailable": [SlotWindow(**u) for u in r.get("unavailable", [])]})
                for r in data["rooms"]
            ],
            teachers=[
                Teacher(**{
                    **t,
                    "available_windows": [SlotWindow(**w) for w in t.get("available_windows", [])],
                    "unavailable": [SlotWindow(**w) for w in t.get("unavailable", [])],
                    "fixed_busy": [SlotWindow(**w) for w in t.get("fixed_busy", [])],
                })
                for t in data["teachers"]
            ],
            sections=[Section(**s) for s in data["sections"]],
            courses=[
                Course(**{**c, "unavailable_slots": [
                    SlotWindow(**u) for u in c.get("unavailable_slots", [])
                ]})
                for c in data["courses"]
            ],
            offerings=[Offering(**o) for o in data["offerings"]],
            rules=data.get("rules", {}),
            source=data.get("source", {}),
        )

    # --- PHASE 06 · def save: engine stage marker ---

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")

    @classmethod
    # --- PHASE 06 · def load: engine stage marker ---
    def load(cls, path: str | Path) -> Problem:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


@dataclass
# --- PHASE 06 · class Placement: engine stage marker ---
class Placement:
    offering_id: str
    block_index: int
    day: str
    start_slot: int
    slots: list[int]
    room_id: str | None
    duration: int

    # --- PHASE 06 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
# --- PHASE 06 · class Schedule: engine stage marker ---
class Schedule:
    problem_id: str
    placements: list[Placement]
    solver: dict = field(default_factory=dict)
    metrics: dict = field(default_factory=dict)

    # --- PHASE 06 · def to_dict: engine stage marker ---

    def to_dict(self) -> dict:
        return {
            "problem_id": self.problem_id,
            "solver": dict(self.solver),
            "metrics": dict(self.metrics),
            "placements": [p.to_dict() for p in self.placements],
        }

    @classmethod
    # --- PHASE 06 · def from_dict: engine stage marker ---
    def from_dict(cls, data: dict) -> Schedule:
        return cls(
            problem_id=data["problem_id"],
            placements=[Placement(**p) for p in data["placements"]],
            solver=data.get("solver", {}),
            metrics=data.get("metrics", {}),
        )

    # --- PHASE 06 · def save: engine stage marker ---

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")

    @classmethod
    # --- PHASE 06 · def load: engine stage marker ---
    def load(cls, path: str | Path) -> Schedule:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


DEFAULT_RULES: dict[str, Any] = {
    "max_days_per_section": 4,
    "hard_4day": False,
    "hard_teacher_weekly_cap": True,
    "hard_teacher_daily_cap": False,
    "max_daily_hours": 5,
    "slot8_theory_allowed": True,
    "avoid_slot8_theory": True,
    "gap_target_slots": 1,          # maximum acceptable idle gap between classes
    "hard_gap_cap": False,          # if true, gaps above target are hard violations
    "fairness_weight": 1.0,
    "weights": {
        "hard": 100_000,
        "s1_gap": 20,
        "s2_consecutive": 8,        # acknowledged, but compact grouping has priority
        "s3_teacher_pref": 10,
        "s4_course_spread": 8,
        "s5_room_switch": 12,
        "s6_teacher_balance": 12,
        "s7_last_slot_theory": 6,
        "s8_extra_day": 40,
        "s9_fairness": 25,
        "s10_student_pref": 10,
        "s11_room_fit": 1,
        "s12_gap_excess": 150,      # penalise any gap longer than gap_target_slots
        "s13_fragmentation": 40,    # penalise each extra class-group on a section-day
        "s14_room_stability": 8,    # extra rooms used by one offering across the week
        "s17_teacher_idle": 6,      # idle periods inside a teacher's day
        "s18_teacher_visits": 10,   # campus days beyond the fewest possible
    },
}
