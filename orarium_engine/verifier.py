"""Independent hard-constraint verifier.

This module never trusts the solver's score.  It re-derives every hard rule
from the problem and the final schedule.
"""

from __future__ import annotations

from collections import defaultdict

from .context import EngineContext
from .models import Problem, Schedule, room_satisfies_type
from .validation import validate_problem


def verify(problem: Problem, schedule: Schedule, ctx: EngineContext | None = None) -> list[dict]:
    """List every broken mandatory rule.

    ``ctx`` lets a caller that checks many variants of one already validated
    problem avoid rebuilding it each time.
    """
    if ctx is None:
        input_errors = validate_problem(problem)
        if input_errors:
            return [{"type": "INVALID_PROBLEM", "detail": error} for error in input_errors]
        # Verification checks placements directly and does not need to
        # enumerate every possible time/room combination for every block.
        ctx = EngineContext(problem, build_domains=False)
    violations: list[dict] = []
    if schedule.problem_id != problem.problem_id:
        violations.append({"type": "PROBLEM_MISMATCH", "expected": problem.problem_id,
                           "got": schedule.problem_id})
    pmap: dict[tuple[str, int], object] = {
        (p.offering_id, p.block_index): p for p in schedule.placements
    }
    if len(pmap) != len(schedule.placements):
        violations.append({"type": "DUPLICATE_PLACEMENT", "count": len(schedule.placements) - len(pmap)})

    offerings = {o.offering_id: o for o in problem.offerings}
    rooms = problem.room_map
    courses = problem.course_map
    expected_keys = set(ctx.block_map.keys())
    got_keys = set(pmap.keys())
    for key in expected_keys - got_keys:
        violations.append({"type": "MISSING_BLOCK", "offering": key[0], "block": key[1]})
    for key in got_keys - expected_keys:
        violations.append({"type": "UNKNOWN_BLOCK", "offering": key[0], "block": key[1]})

    teacher_occ: dict[tuple, int] = defaultdict(int)
    room_occ: dict[tuple, int] = defaultdict(int)
    section_occ: dict[tuple, int] = defaultdict(int)
    teacher_day: dict[tuple[str, str], set[int]] = defaultdict(set)
    section_day: dict[tuple[str, str], set[int]] = defaultdict(set)
    offering_days: dict[str, set[str]] = defaultdict(set)
    teacher_hours: dict[str, int] = defaultdict(int)

    for key, place in pmap.items():
        block = ctx.block_map.get(key)
        if block is None:
            continue
        offering = offerings[block.offering_id]
        if place.day not in ctx.days:
            violations.append({"type": "DAY_RANGE", "offering": block.offering_id, "day": place.day})
        if offering.fixed_time and block.block_index == 0 and [place.day, place.start_slot] != list(offering.fixed_time):
            violations.append({"type": "FIXED_TIME", "offering": block.offering_id,
                               "expected": list(offering.fixed_time)})
        if place.duration != block.duration:
            violations.append({"type": "DURATION_MISMATCH", "offering": block.offering_id,
                               "block": block.block_index, "expected": block.duration,
                               "got": place.duration})
        if place.slots != list(range(place.start_slot, place.start_slot + place.duration)):
            violations.append({"type": "NON_CONTIGUOUS", "offering": block.offering_id,
                               "block": block.block_index, "slots": place.slots})
        if any(s not in ctx.slot_ids for s in place.slots):
            violations.append({"type": "SLOT_RANGE", "offering": block.offering_id})
        if (block.course_type == "theory" and not ctx.rules.get("slot8_theory_allowed", True)
                and ctx.last_slot_id in place.slots):
            violations.append({"type": "LAST_SLOT_THEORY", "offering": block.offering_id})
        if any((place.day, s) in ctx.blocked for s in place.slots):
            violations.append({"type": "BLOCKED_SLOT", "offering": block.offering_id,
                               "day": place.day, "slots": place.slots})
        course_unavailable = ctx.course_unavailable.get(offering.course_id, set())
        if any((place.day, s) in course_unavailable for s in place.slots):
            violations.append({"type": "COURSE_UNAVAILABLE", "offering": block.offering_id,
                               "day": place.day, "slots": place.slots})
        if not ctx._teacher_ok(block.teacher_id, place.day, place.slots, block.course_type):
            violations.append({"type": "TEACHER_UNAVAILABLE", "offering": block.offering_id,
                               "teacher": block.teacher_id, "day": place.day})
        if place.room_id is not None:
            room = rooms.get(place.room_id)
            if room is None:
                violations.append({"type": "UNKNOWN_ROOM", "offering": block.offering_id,
                                   "room": place.room_id})
            else:
                if not room.active:
                    violations.append({"type": "ROOM_INACTIVE", "offering": block.offering_id,
                                       "room": room.room_id})
                if not room_satisfies_type(room.type, block.required_room_type, room.features):
                    violations.append({"type": "ROOM_TYPE", "offering": block.offering_id,
                                       "room": room.room_id, "expected": block.required_room_type,
                                       "got": room.type})
                if room.capacity < block.student_count:
                    violations.append({"type": "ROOM_CAPACITY", "offering": block.offering_id,
                                       "room": room.room_id, "capacity": room.capacity,
                                       "students": block.student_count})
                if block.required_room_ids and room.room_id not in block.required_room_ids:
                    violations.append({"type": "ROOM_LOCK", "offering": block.offering_id,
                                       "room": room.room_id, "allowed": list(block.required_room_ids)})
                if block.offering_room_ids and room.room_id not in block.offering_room_ids:
                    violations.append({"type": "OFFERING_ROOM_LOCK", "offering": block.offering_id,
                                       "room": room.room_id, "allowed": list(block.offering_room_ids)})
                if room.room_id in block.excluded_room_ids:
                    violations.append({"type": "EXCLUDED_ROOM", "offering": block.offering_id,
                                       "room": room.room_id})
                if any(f not in room.features for f in block.required_features):
                    violations.append({"type": "ROOM_FEATURE", "offering": block.offering_id,
                                       "room": room.room_id, "required": list(block.required_features)})
                if not ctx._room_ok(room.room_id, place.day, place.slots):
                    violations.append({"type": "ROOM_UNAVAILABLE", "offering": block.offering_id,
                                       "room": room.room_id, "day": place.day})
        elif block.mode != "online" and block.required_room_type != "none":
            violations.append({"type": "MISSING_ROOM", "offering": block.offering_id})

        if (block.course_type == "lab" and block.duration == 3
                and tuple(place.slots) not in ctx.lab_windows):
            violations.append({"type": "LAB_WINDOW", "offering": block.offering_id,
                               "slots": place.slots})

        for s in place.slots:
            teacher_occ[(block.teacher_id, place.day, s)] += 1
            if place.room_id is not None:
                room_occ[(place.room_id, place.day, s)] += 1
            for sid in block.section_ids:
                section_occ[(sid, place.day, s)] += 1
                section_day[(sid, place.day)].add(s)
            teacher_day[(block.teacher_id, place.day)].add(s)
        offering_days[block.offering_id].add(place.day)
        teacher_hours[block.teacher_id] += len(place.slots)

    for label, occ in (("TEACHER", teacher_occ), ("ROOM", room_occ), ("SECTION", section_occ)):
        for key, count in occ.items():
            if count > 1:
                violations.append({"type": f"{label}_OVERLAP", "key": list(key), "count": count})

    for oid, days in offering_days.items():
        offering = offerings[oid]
        if ctx.hard_distinct_course_days and len(offering.block_pattern) > 1 and len(days) < len(offering.block_pattern):
            violations.append({"type": "SPLIT_DAYS", "offering": oid,
                               "days": sorted(days), "blocks": len(offering.block_pattern)})

    for tid, hours in teacher_hours.items():
        teacher = ctx.teachers.get(tid)
        if teacher and ctx.hard_teacher_cap and hours > teacher.max_weekly_hours:
            violations.append({"type": "TEACHER_WEEKLY_CAP", "teacher": tid,
                               "hours": hours, "cap": teacher.max_weekly_hours})
    for (tid, day), slots in teacher_day.items():
        consecutive = ctx.consecutive_caps.get(tid)
        if consecutive is not None and (excess := ctx._consecutive(slots, consecutive)):
            violations.append({"type": "TEACHER_CONSECUTIVE_CAP", "teacher": tid, "day": day,
                               "cap": consecutive, "count": excess})
        cap = min(ctx.max_daily, ctx.teachers[tid].max_daily_hours) if tid in ctx.teachers else ctx.max_daily
        if len(slots) > cap and ctx.hard_teacher_daily:
            violations.append({"type": "TEACHER_DAILY_CAP", "teacher": tid,
                               "day": day, "hours": len(slots), "cap": cap})

    used_days: dict[str, set[str]] = defaultdict(set)
    for (sid, day) in section_day:
        used_days[sid].add(day)
    if ctx.hard_4day:
        for sid, days in used_days.items():
            target = ctx.sections[sid].target_days
            if len(days) > target:
                violations.append({"type": "SECTION_DAYS", "section": sid,
                                   "days": sorted(days), "target": target})

    if ctx.max_section_daily is not None:
        for (sid, day), slots in section_day.items():
            if len(slots) > int(ctx.max_section_daily):
                violations.append({"type": "SECTION_DAILY_CAP", "section": sid, "day": day,
                                   "slots": len(slots), "cap": int(ctx.max_section_daily)})

    if ctx.hard_gap_cap:
        for (sid, day), slots in section_day.items():
            ordered = sorted(slots)
            if not ordered:
                continue
            run = 0
            for s in range(ordered[0] + 1, ordered[-1]):
                if s not in slots and (day, s) not in ctx.blocked:
                    run += 1
                else:
                    if run > ctx.gap_target:
                        violations.append({"type": "SECTION_GAP_CAP", "section": sid,
                                           "day": day, "gap": run, "target": ctx.gap_target})
                    run = 0
            if run > ctx.gap_target:
                violations.append({"type": "SECTION_GAP_CAP", "section": sid,
                                   "day": day, "gap": run, "target": ctx.gap_target})

    # Course contact-hour audit.
    for o in problem.offerings:
        course = courses[o.course_id]
        if course.mode == "unscheduled":
            continue
        got = sum(
            pmap[(o.offering_id, i)].duration
            for i in range(len(o.block_pattern)) if (o.offering_id, i) in pmap
        )
        expected = course.required_weekly_slots if course.required_weekly_slots is not None else sum(o.block_pattern)
        if got != expected:
            violations.append({"type": "COURSE_HOURS", "offering": o.offering_id,
                               "expected": expected, "got": got})

    return violations


def verify_summary(problem: Problem, schedule: Schedule) -> dict:
    violations = verify(problem, schedule)
    by_type: dict[str, int] = defaultdict(int)
    for v in violations:
        by_type[v["type"]] += 1
    return {
        "hard_violations": len(violations),
        "by_type": dict(sorted(by_type.items())),
        "violations": violations[:200],
    }


def verify_partial(problem: Problem, schedule: Schedule) -> dict:
    """Verify a draft separately from complete verification.

    ``conflict_violations`` counts broken rules among the sessions that *are*
    placed (overlaps, caps, availability, rooms, ...). ``missing_blocks`` counts
    unplaced teaching blocks. A draft is usable only when no session conflicts,
    even if coverage is incomplete.
    """
    violations = verify(problem, schedule)
    missing_offerings = {v.get("offering") for v in violations if v["type"] == "MISSING_BLOCK"}

    def is_coverage(finding: dict) -> bool:
        # Under-delivered hours belong to coverage only when a block of that
        # offering is actually missing; otherwise they are a real data conflict.
        return (finding["type"] == "MISSING_BLOCK"
                or (finding["type"] == "COURSE_HOURS" and finding.get("offering") in missing_offerings))

    conflicts = [v for v in violations if not is_coverage(v)]
    coverage = [v for v in violations if is_coverage(v)]
    return {
        "conflict_violations": len(conflicts),
        "conflicts": conflicts[:200],
        "missing_blocks": sum(1 for v in coverage if v["type"] == "MISSING_BLOCK"),
        "coverage_violations": len(coverage),
        "hard_violations": len(violations),
    }
