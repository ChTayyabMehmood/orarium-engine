"""Timetable editing support: explain problems and find places for a class.

Everything here asks the independent verifier, so manual editing follows the
same mandatory rules as generation. Invalid timetables are accepted as input so
that they can be corrected.
"""

from __future__ import annotations

from .context import EngineContext
from .diagnostics import INVALID_INPUT, SolveFailure
from .models import Placement, Problem, Schedule
from .validation import validate_problem
from .verifier import verify

MAGNITUDES = ("count", "slots", "hours", "gap", "days", "got")


class _Names:
    def __init__(self, ctx: EngineContext):
        self.ctx = ctx
        self.teachers = {t.teacher_id: t.name for t in ctx.p.teachers}
        self.sections = {s.section_id: s.label for s in ctx.p.sections}
        self.rooms = {r.room_id: r.name for r in ctx.p.rooms}
        self.starts = {s["slot_id"]: s["start"] for s in ctx.p.time_grid.slots}

    def offering(self, offering_id: str) -> str:
        offering = self.ctx.offering_map.get(offering_id)
        if offering is None:
            return offering_id
        course = self.ctx.courses[offering.course_id]
        sections = ", ".join(self.sections.get(s, s) for s in offering.section_ids)
        return f"{course.code} ({sections})"

    def time(self, day: str, slot: int) -> str:
        return f"{day} {self.starts.get(slot, slot)}"


def describe(names: _Names, violation: dict) -> str:
    """One plain sentence for a verifier finding."""
    kind = violation["type"]
    subject = names.offering(violation["offering"]) if "offering" in violation else ""
    teacher = names.teachers.get(violation.get("teacher"), violation.get("teacher", ""))
    section = names.sections.get(violation.get("section"), violation.get("section", ""))
    room = names.rooms.get(violation.get("room"), violation.get("room", ""))
    day = violation.get("day", "")
    if kind.endswith("_OVERLAP"):
        resource, day, slot = violation["key"]
        who = {"TEACHER_OVERLAP": names.teachers, "ROOM_OVERLAP": names.rooms,
               "SECTION_OVERLAP": names.sections}[kind].get(resource, resource)
        return f"{who} has two classes at {names.time(day, slot)}."
    messages = {
        "TEACHER_UNAVAILABLE": f"{subject}: the teacher is not available at this time.",
        "ROOM_UNAVAILABLE": f"{subject}: {room} is closed at this time.",
        "BLOCKED_SLOT": f"{subject}: this time is closed for the whole department.",
        "COURSE_UNAVAILABLE": f"{subject}: this course cannot be taught at this time.",
        "ROOM_TYPE": f"{subject}: {room} is the wrong kind of room.",
        "ROOM_CAPACITY": (f"{subject}: {room} has {violation.get('capacity')} seats for "
                          f"{violation.get('students')} students."),
        "ROOM_FEATURE": f"{subject}: {room} lacks required equipment.",
        "ROOM_LOCK": f"{subject}: this course is not allowed in {room}.",
        "OFFERING_ROOM_LOCK": f"{subject}: this class is not allowed in {room}.",
        "EXCLUDED_ROOM": f"{subject}: {room} is excluded for this course.",
        "UNKNOWN_ROOM": f"{subject}: the room no longer exists.",
        "ROOM_INACTIVE": f"{subject}: {room} is not in use.",
        "MISSING_ROOM": f"{subject}: no room is assigned.",
        "LAB_WINDOW": f"{subject}: labs may only start in an approved lab window.",
        "LAST_SLOT_THEORY": f"{subject}: theory classes may not use the last period.",
        "FIXED_TIME": f"{subject}: this class has a fixed time.",
        "SPLIT_DAYS": f"{subject}: its weekly classes must be on different days.",
        "TEACHER_WEEKLY_CAP": (f"{teacher} teaches {violation.get('hours')} hours a week; "
                               f"the limit is {violation.get('cap')}."),
        "TEACHER_CONSECUTIVE_CAP": f"{teacher} exceeds the consecutive teaching limit on {day}.",
        "TEACHER_DAILY_CAP": f"{teacher} exceeds the daily teaching limit on {day}.",
        "SECTION_DAILY_CAP": f"{section} has more classes on {day} than the daily limit.",
        "SECTION_DAYS": f"{section} uses more teaching days than allowed.",
        "SECTION_GAP_CAP": f"{section} has too long a gap on {day}.",
        "MISSING_BLOCK": f"{subject}: class {violation.get('block', 0) + 1} is not placed.",
        "UNKNOWN_BLOCK": f"{subject}: a class no longer belongs to the teaching allocations.",
        "DURATION_MISMATCH": f"{subject}: the class length changed.",
        "COURSE_HOURS": f"{subject}: weekly contact hours are not complete.",
    }
    return messages.get(kind, f"{subject or section or teacher}: {kind.replace('_', ' ').lower()}.")


def _identity(violation: dict) -> tuple:
    return tuple(sorted((k, str(v)) for k, v in violation.items() if k not in MAGNITUDES))


def _size(violation: dict) -> int:
    for key in MAGNITUDES:
        value = violation.get(key)
        if isinstance(value, int):
            return value
        if isinstance(value, list):
            return len(value)
    return 0


def introduced(before: list[dict], after: list[dict]) -> list[dict]:
    """Findings in ``after`` that are new, or worse than they were in ``before``."""
    known: dict[tuple, int] = {}
    for violation in before:
        key = _identity(violation)
        known[key] = max(known.get(key, 0), _size(violation))
    return [v for v in after if _identity(v) not in known or _size(v) > known[_identity(v)]]


def _context(problem: Problem) -> EngineContext:
    errors = validate_problem(problem)
    if errors:
        raise SolveFailure("Invalid timetable problem: " + "; ".join(errors), INVALID_INPUT)
    return EngineContext(problem)


def broken_blocks(ctx: EngineContext, schedule: Schedule) -> list[tuple[str, int]]:
    """Placed blocks that take part in a broken rule and can be fixed by moving."""
    placements = {(p.offering_id, p.block_index): p for p in schedule.placements
                  if (p.offering_id, p.block_index) in ctx.block_map}
    broken = {key for key, place in placements.items() if place not in ctx.domains[key]}
    occupied: dict[tuple, list] = {}
    section_day: dict[tuple, set] = {}
    teacher_day: dict[tuple, set] = {}
    offering_day: dict[tuple, list] = {}
    for key, place in placements.items():
        block = ctx.block_map[key]
        offering_day.setdefault((key[0], place.day), []).append(key)
        for slot in place.slots:
            occupied.setdefault(("t", block.teacher_id, place.day, slot), []).append(key)
            if place.room_id is not None:
                occupied.setdefault(("r", place.room_id, place.day, slot), []).append(key)
            for sid in block.section_ids:
                occupied.setdefault(("s", sid, place.day, slot), []).append(key)
                section_day.setdefault((sid, place.day), set()).add((slot, key))
            teacher_day.setdefault((block.teacher_id, place.day), set()).add((slot, key))
    for keys in occupied.values():
        if len(keys) > 1:
            broken.update(keys)
    if ctx.hard_distinct_course_days:
        for keys in offering_day.values():
            if len(keys) > 1:
                broken.update(keys)
    if ctx.max_section_daily is not None:
        for items in section_day.values():
            if len({slot for slot, _ in items}) > int(ctx.max_section_daily):
                broken.update(key for _, key in items)
    for (tid, _), items in teacher_day.items():
        teacher = ctx.teachers.get(tid)
        slots = {slot for slot, _ in items}
        cap = min(ctx.max_daily, teacher.max_daily_hours) if teacher else ctx.max_daily
        consecutive = ctx.consecutive_caps.get(tid)
        if ((ctx.hard_teacher_daily and len(slots) > cap)
                or (consecutive is not None and ctx._consecutive(slots, consecutive))):
            broken.update(key for _, key in items)
    return sorted(broken)


def check(problem: Problem, schedule: Schedule, baseline: Schedule | None = None) -> dict:
    """Verify a timetable and explain it. With ``baseline``, also report what a
    proposed change would newly break."""
    ctx = _context(problem)
    names = _Names(ctx)
    found = verify(problem, schedule, ctx)

    def explain(items):
        return [{**v, "message": describe(names, v)} for v in items[:200]]

    result = {"hard_violations": len(found), "violations": explain(found),
              "broken": [list(k) for k in broken_blocks(ctx, schedule)]}
    if baseline is not None:
        result["introduced"] = explain(introduced(verify(problem, baseline, ctx), found))
    return result


def placement_options(problem: Problem, schedule: Schedule, key: tuple[str, int]) -> dict:
    """For one block, every day and start with the rooms that would break nothing new."""
    ctx = _context(problem)
    names = _Names(ctx)
    block = ctx.block_map.get(key)
    if block is None:
        raise SolveFailure("Unknown session.", INVALID_INPUT)
    others = [p for p in schedule.placements if (p.offering_id, p.block_index) != key]
    current = next((p for p in schedule.placements if (p.offering_id, p.block_index) == key), None)
    # Testing one block means it is temporarily absent. Its own missing-block,
    # contact-hour and split-day findings would otherwise look pre-existing and
    # hide a move that keeps the class on the same day as its sibling.
    def own_coverage(finding: dict) -> bool:
        return (finding.get("offering") == key[0]
                and finding.get("type") in {"MISSING_BLOCK", "COURSE_HOURS", "SPLIT_DAYS"})

    base = [v for v in verify(problem, Schedule(schedule.problem_id, others), ctx)
            if not own_coverage(v)]
    taken: set[tuple] = {(p.room_id, p.day, s) for p in others for s in p.slots}
    rooms = ctx._room_candidates(block)
    slot_ids = sorted(ctx.slot_ids)
    sibling_days = {p.day for p in others if p.offering_id == key[0]}
    cells = []
    for day in ctx.days:
        for start in slot_ids:
            slots = list(range(start, start + block.duration))
            if any(s not in slot_ids for s in slots):
                cells.append({"day": day, "start": start, "rooms": [],
                              "reasons": ["The class would run past the end of the day."]})
                continue
            if not rooms:
                cells.append({"day": day, "start": start, "rooms": [],
                              "reasons": ["No room has the required type, size and equipment."]})
                continue
            free = [r for r in rooms if r is None or (ctx._room_ok(r, day, slots)
                    and not any((r, day, s) in taken for s in slots))]
            probe = free[0] if free else rooms[0]
            trial = Placement(key[0], key[1], day, start, slots, probe, block.duration)
            new = introduced(base, verify(problem, Schedule(schedule.problem_id, [*others, trial]), ctx))
            # Unplaced siblings and incomplete weekly hours are pending work, not
            # new conflicts. A split-day finding still counts when this trial
            # would put two blocks of the same offering on one day.
            new = [v for v in new if not (
                own_coverage(v) and not (v["type"] == "SPLIT_DAYS" and day in sibling_days))]
            reasons = [describe(names, v) for v in new if free or not v["type"].startswith("ROOM_")]
            if not free:
                reasons.append("No suitable room is free.")
            cells.append({"day": day, "start": start, "rooms": [] if reasons else free,
                          "reasons": list(dict.fromkeys(reasons))[:4]})
    return {"duration": block.duration, "cells": cells,
            "current": current.to_dict() if current else None}
