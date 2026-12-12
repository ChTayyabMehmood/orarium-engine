"""Validate structural input before attempting a timetable search."""

import itertools
import re
from collections import Counter
from math import isfinite

from .models import Problem

_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _minutes(value) -> int | None:
    match = _HHMM.fullmatch(str(value).strip()) if isinstance(value, str) else None
    if not match:
        return None
    return int(match.group(1)) * 60 + int(match.group(2))


def _slot_time_errors(slots: list[dict]) -> list[str]:
    """Reject wall-clock intervals that cannot represent distinct periods.

    Periods must move forward in slot-ID order and must not overlap. Passing
    gaps (a short break between periods) remain allowed.
    """
    errors = []
    timed = []
    for slot in slots:
        slot_id = slot.get("slot_id")
        start, end = _minutes(slot.get("start")), _minutes(slot.get("end"))
        if start is None or end is None:
            errors.append(f"slot {slot_id} must have HH:MM start and end times")
        elif end <= start:
            errors.append(f"slot {slot_id} must end after it starts")
        elif isinstance(slot_id, int) and not isinstance(slot_id, bool):
            timed.append((slot_id, start, end))
        else:
            errors.append(f"slot {slot_id} must have an integer slot ID")
    ordered = sorted(timed)
    for (id_a, _start_a, end_a), (id_b, start_b, _end_b) in itertools.pairwise(ordered):
        if start_b < end_a:
            errors.append(f"slot {id_b} starts before slot {id_a} ends: clock intervals "
                          "must follow slot-ID order and must not overlap in time")
    return errors


def validate_problem(problem: Problem) -> list[str]:
    errors = []

    def positive_number(value):
        return isinstance(value, int) and not isinstance(value, bool) and value > 0

    days = problem.time_grid.days
    slots = problem.time_grid.slot_ids
    if not days or len(set(days)) != len(days):
        errors.append("time grid must contain unique days")
    if not slots or len(set(slots)) != len(slots):
        errors.append("time grid must contain unique slots")
    if any(not isinstance(slot, int) or isinstance(slot, bool) or slot < 0 for slot in slots):
        errors.append("slot IDs must be non-negative integers")
    elif slots and sorted(slots) != list(range(min(slots), max(slots) + 1)):
        errors.append("slot IDs must be consecutive (for example 0, 1, 2, ...)")
    errors.extend(_slot_time_errors(problem.time_grid.slots))
    for window in problem.time_grid.blocked:
        if window.day not in days or any(slot not in slots for slot in window.slots):
            errors.append(f"invalid blocked window on {window.day!r}")
    for window in problem.time_grid.lab_windows:
        if not window or any(slot not in slots for slot in window):
            errors.append("lab window references an unknown slot")
        elif window != list(range(window[0], window[0] + len(window))):
            errors.append("lab windows must use consecutive slot IDs")
    for label, items, attr in (
        ("room", problem.rooms, "room_id"), ("teacher", problem.teachers, "teacher_id"),
        ("section", problem.sections, "section_id"), ("course", problem.courses, "course_id"),
        ("offering", problem.offerings, "offering_id"),
    ):
        counts = Counter(getattr(item, attr) for item in items)
        errors.extend(f"duplicate or empty {label} id: {key!r}" for key, count in counts.items()
                      if not key or count > 1)
    teachers = problem.teacher_map
    sections = problem.section_map
    courses = problem.course_map
    room_ids = set(problem.room_map)
    for room in problem.rooms:
        if not positive_number(room.capacity):
            errors.append(f"room {room.room_id} must have a positive capacity")
        for window in room.unavailable:
            if window.day not in days or any(slot not in slots for slot in window.slots):
                errors.append(f"room {room.room_id} has an invalid availability window")
    for teacher in problem.teachers:
        if not positive_number(teacher.max_daily_hours) or not positive_number(teacher.max_weekly_hours):
            errors.append(f"teacher {teacher.teacher_id} must have positive load limits")
        if teacher.max_consecutive_hours is not None and not positive_number(teacher.max_consecutive_hours):
            errors.append(f"teacher {teacher.teacher_id} must have a positive consecutive-hour limit")
        preferences = teacher.preferences if teacher.preferences is not None else {}
        if not isinstance(preferences, dict):
            errors.append(f"teacher {teacher.teacher_id} preferences must be an object")
            continue
        for field in ("lab_unavailable_days", "avoid_lab_days",
                      "theory_unavailable_days", "avoid_theory_days"):
            values = preferences.get(field) or []
            if not isinstance(values, list) or any(day not in days for day in values):
                errors.append(f"teacher {teacher.teacher_id} has an invalid {field} day")
        for field in ("type_unavailable", "type_avoid", "type_prefer"):
            by_type = preferences.get(field) or {}
            if not isinstance(by_type, dict) or any(
                kind not in ("lab", "theory") or not isinstance(windows, list) or any(
                    not isinstance(w, dict) or w.get("day") not in days
                    or not isinstance(w.get("slots"), list) or not w["slots"]
                    or any(slot not in slots for slot in w["slots"])
                    for w in windows)
                for kind, windows in by_type.items()
            ):
                errors.append(f"teacher {teacher.teacher_id} has an invalid {field} window")
        for window in teacher.available_windows + teacher.unavailable + teacher.fixed_busy:
            if window.day not in days or any(slot not in slots for slot in window.slots):
                errors.append(f"teacher {teacher.teacher_id} has an invalid availability window")
    for section in problem.sections:
        if not positive_number(section.student_count) or not positive_number(section.target_days):
            errors.append(f"section {section.section_id} must have positive size and target days")
    weights = problem.rules.get("weights") or {}
    if not isinstance(weights, dict) or any(
        not isinstance(v, (int, float)) or isinstance(v, bool) or not isfinite(v) or v < 0
        for v in weights.values()
    ):
        errors.append("optimisation weights must be finite non-negative numbers")
    for course in problem.courses:
        for window in course.unavailable_slots:
            if window.day not in days or any(slot not in slots for slot in window.slots):
                errors.append(f"course {course.course_id} has an invalid availability window")
    if not any(o.block_pattern and courses.get(o.course_id) and courses[o.course_id].mode != "unscheduled"
               for o in problem.offerings):
        errors.append("problem must contain at least one schedulable teaching block")
    for offering in problem.offerings:
        label = f"offering {offering.offering_id}"
        if any(room_id not in room_ids for room_id in offering.required_room_ids):
            errors.append(f"{label} references an unknown eligible room")
        if offering.course_id not in courses:
            errors.append(f"{label} references unknown course {offering.course_id}")
        if offering.teacher_id not in teachers:
            errors.append(f"{label} references unknown teacher {offering.teacher_id}")
        if not offering.section_ids or any(s not in sections for s in offering.section_ids):
            errors.append(f"{label} must reference existing sections")
        if len(set(offering.section_ids)) != len(offering.section_ids):
            errors.append(f"{label} contains duplicate sections")
        valid_pattern = isinstance(offering.block_pattern, list) and all(
            isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in offering.block_pattern
        )
        if not valid_pattern:
            errors.append(f"{label} has an invalid block duration")
        course = courses.get(offering.course_id)
        if course and course.mode != "unscheduled" and not offering.block_pattern:
            errors.append(f"{label} has no schedulable blocks")
        if course and course.mode != "unscheduled" and course.course_type == "lab" and offering.block_pattern != [3]:
            errors.append(f"{label} lab must be one consecutive three-period block")
        if (course and course.mode != "unscheduled" and course.course_type == "theory"
                and course.credit_hours == 3 and course.required_weekly_slots is not None
                and (course.required_weekly_slots != 3 or offering.block_pattern not in ([2, 1], [1, 2]))):
            errors.append(f"{label} three-credit theory must use two blocks of one and two periods")
        if course and course.mode != "unscheduled" and course.required_weekly_slots is not None:
            if not positive_number(course.required_weekly_slots):
                errors.append(f"course {course.course_id} has invalid required weekly slots")
            elif valid_pattern and sum(offering.block_pattern) != course.required_weekly_slots:
                errors.append(f"{label} block pattern does not match course contact slots")
        if offering.student_count is not None and not positive_number(offering.student_count):
            errors.append(f"{label} must have positive enrollment")
        if offering.fixed_time and (len(offering.fixed_time) != 2 or
                                    offering.fixed_time[0] not in days or offering.fixed_time[1] not in slots):
            errors.append(f"{label} has an invalid fixed time")
    return errors
