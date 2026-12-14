"""Pre-flight feasibility diagnostics.

Every ``proof`` reported here is a *necessary* condition: when it fails, no
timetable can exist for the supplied data. Passing all of them does not prove
that a timetable exists, so a search that later runs out of time is reported as
incomplete rather than infeasible.
"""

from __future__ import annotations

import itertools
from collections import defaultdict

from .context import EngineContext
from .models import Problem, room_satisfies_type
from .validation import validate_problem

INVALID_INPUT = "invalid_input"
PROVEN_INFEASIBLE = "proven_infeasible"
NOT_DISPROVEN = "no_obstacle_found"
SEARCH_INCOMPLETE = "search_incomplete"
TIMEOUT = "timeout"
PROTECTED_ILLEGAL = "protected_illegal"
SOLVER_FAILURE = "solver_failure"
SOLVER_UNAVAILABLE = "solver_unavailable"


class SolveFailure(RuntimeError, ValueError):
    """A solve that produced no verified timetable, with a machine-readable reason."""

    def __init__(self, message: str, status: str, issues: list[dict] | None = None):
        super().__init__(message)
        self.status = status
        self.issues = issues or []


def _issue(code: str, message: str, **detail) -> dict:
    return {"code": code, "message": message, **detail}


def _empty_domain_reason(ctx: EngineContext, key: tuple[str, int]) -> str:
    block = ctx.block_map[key]
    if not ctx._room_candidates(block):
        return ("no active room has the required type, capacity "
                f"({block.student_count} students), features and room restrictions")
    return ("no start time satisfies teacher availability, blocked periods, "
            "lab windows, room availability and any fixed or locked time together")


def proofs(ctx: EngineContext) -> list[dict]:
    """Return the reasons why no complete timetable can exist (may be empty)."""
    issues: list[dict] = []
    names = {t.teacher_id: t.name for t in ctx.p.teachers}
    labels = {s.section_id: s.label for s in ctx.p.sections}

    for key, domain in ctx.domains.items():
        if not domain:
            oid, index = key
            issues.append(_issue(
                "NO_PLACEMENT", f"{oid} block {index + 1}: {_empty_domain_reason(ctx, key)}.",
                offering=oid, block=index,
            ))

    teacher_blocks = defaultdict(list)
    section_blocks = defaultdict(list)
    for block in ctx.blocks:
        teacher_blocks[block.teacher_id].append(block)
        for sid in block.section_ids:
            section_blocks[sid].append(block)

    def usable_hours(blocks, daily: int | None) -> list[int]:
        """Upper bound per day: whole blocks must fit the day's open periods and cap."""
        days = []
        for day, slots in open_times(blocks).items():
            limit = len(slots) if daily is None else min(len(slots), daily)
            totals = {0}
            for block in blocks:
                if any(place.day == day for place in ctx.domains[block.key]):
                    totals |= {t + block.duration for t in totals if t + block.duration <= limit}
            days.append(max(totals))
        return days

    def open_times(blocks) -> dict[str, set[int]]:
        days: dict[str, set[int]] = defaultdict(set)
        for block in blocks:
            for place in ctx.domains[block.key]:
                days[place.day].update(place.slots)
        return days

    for tid, blocks in teacher_blocks.items():
        hours = sum(b.duration for b in blocks)
        teacher = ctx.teachers.get(tid)
        if teacher is None or any(not ctx.domains[b.key] for b in blocks):
            continue
        name = names.get(tid, tid)
        if ctx.hard_teacher_cap and hours > teacher.max_weekly_hours:
            issues.append(_issue(
                "TEACHER_WEEKLY_CAP",
                f"{name} is assigned {hours} hours but the weekly cap is {teacher.max_weekly_hours}.",
                teacher=tid, needed=hours, available=teacher.max_weekly_hours))
        daily = min(ctx.max_daily, teacher.max_daily_hours) if ctx.hard_teacher_daily else None
        supply = sum(usable_hours(blocks, daily))
        if hours > supply:
            issues.append(_issue(
                "TEACHER_TIME",
                f"{name} needs {hours} teaching hours but only {supply} are usable "
                "after availability, blocked periods and daily limits (whole sessions "
                "cannot be split across days).",
                teacher=tid, needed=hours, available=supply))

    cap = None if ctx.max_section_daily is None else int(ctx.max_section_daily)
    for sid, blocks in section_blocks.items():
        if any(not ctx.domains[b.key] for b in blocks):
            continue
        hours = sum(b.duration for b in blocks)
        per_day = sorted(usable_hours(blocks, cap), reverse=True)
        section = ctx.sections.get(sid)
        if ctx.hard_4day and section is not None:
            per_day = per_day[:section.target_days]
        supply = sum(per_day)
        if hours > supply:
            issues.append(_issue(
                "SECTION_TIME",
                f"Section {labels.get(sid, sid)} needs {hours} hours but only {supply} are usable "
                "after availability, blocked periods and day limits.",
                section=sid, needed=hours, available=supply))

    # Room supply: blocks confined to a set of rooms cannot need more room-hours
    # than those rooms offer.
    room_sets: dict[frozenset, None] = {}
    block_rooms: dict[tuple, frozenset] = {}
    for block in ctx.blocks:
        rooms = frozenset(p.room_id for p in ctx.domains[block.key] if p.room_id is not None)
        if rooms:
            block_rooms[block.key] = rooms
            room_sets[rooms] = None
    reported: list[frozenset] = []
    for rooms in sorted(room_sets, key=lambda r: (len(r), sorted(r))):
        if any(prior <= rooms for prior in reported):
            continue
        confined = [k for k, r in block_rooms.items() if r <= rooms]
        hours = sum(ctx.block_map[k].duration for k in confined)
        supply = len({(p.room_id, p.day, s) for k in confined for p in ctx.domains[k] for s in p.slots})
        if hours > supply:
            reported.append(rooms)
            issues.append(_issue(
                "ROOM_SUPPLY",
                f"{len(confined)} session blocks can only use {', '.join(sorted(rooms))}: they need "
                f"{hours} room-hours but only {supply} exist.",
                rooms=sorted(rooms), needed=hours, available=supply))

    # Blocks that have exactly one possible placement must not collide.
    single = [(k, d[0]) for k, d in ctx.domains.items() if len(d) == 1]
    for i, (key, place) in enumerate(single):
        block = ctx.block_map[key]
        for other_key, other in single[i + 1:]:
            if place.day != other.day or not set(place.slots) & set(other.slots):
                continue
            peer = ctx.block_map[other_key]
            if (block.teacher_id == peer.teacher_id
                    or set(block.section_ids) & set(peer.section_ids)
                    or (place.room_id is not None and place.room_id == other.room_id)):
                issues.append(_issue(
                    "FIXED_CLASH",
                    f"{key[0]} and {other_key[0]} each have only one possible time and they collide "
                    f"on {place.day}.", offering=key[0], other=other_key[0]))

    if ctx.hard_distinct_course_days:
        for oid, blocks in ctx.offering_blocks.items():
            if len(blocks) < 2 or any(not ctx.domains[b.key] for b in blocks):
                continue
            days = set(open_times(blocks))
            if len(days) < len(blocks):
                issues.append(_issue(
                    "DISTINCT_DAYS",
                    f"{oid} has {len(blocks)} blocks that must be on different days but only "
                    f"{len(days)} day(s) are usable.", offering=oid))
    return issues


def explain_unresolved(problem: Problem, placements: dict, unresolved: list[tuple[str, int]],
                       ctx: EngineContext | None = None) -> list[dict]:
    """Evidence about each teaching block a draft could not place.

    ``proven`` holds statements that follow from the data (an empty domain, or
    a workload that exceeds a cap even with every block placed). ``suspected``
    holds bottlenecks that depend on the current draft and could often be
    removed by moving other classes. Nothing here is reported as a proof of
    infeasibility unless it is one.
    """
    if not unresolved:
        return []
    if ctx is None:
        ctx = EngineContext(problem, build_domains=True)
    courses = problem.course_map
    teachers = {t.teacher_id: t for t in problem.teachers}
    sections = {s.section_id: s for s in problem.sections}
    items = placements.values() if isinstance(placements, dict) else placements
    placed = {(p.offering_id, p.block_index): p for p in items}
    teacher_placed_hours: dict[str, int] = defaultdict(int)
    section_day_slots: dict[tuple[str, str], set[int]] = defaultdict(set)
    teacher_day_slots: dict[tuple[str, str], set[int]] = defaultdict(set)
    for key, place in placed.items():
        block = ctx.block_map.get(key)
        if block is None:
            continue
        teacher_placed_hours[block.teacher_id] += len(place.slots)
        for slot in place.slots:
            teacher_day_slots[(block.teacher_id, place.day)].add(slot)
            for sid in block.section_ids:
                section_day_slots[(sid, place.day)].add(slot)

    out = []
    for key in unresolved:
        block = ctx.block_map[key]
        offering = ctx.offering_map.get(key[0])
        course = courses.get(offering.course_id) if offering else None
        domain = ctx.domains.get(key, [])
        teacher = teachers.get(block.teacher_id)
        room_ids = sorted({p.room_id for p in domain if p.room_id is not None})
        days = sorted({p.day for p in domain}, key=ctx.days.index)

        conflicts: dict[tuple, dict] = {}
        for candidate in domain:
            for other_key, other in placed.items():
                if other_key == key or other.day != candidate.day or not set(other.slots) & set(candidate.slots):
                    continue
                peer = ctx.block_map.get(other_key)
                if peer is None:
                    continue
                resources = []
                if peer.teacher_id == block.teacher_id:
                    resources.append("teacher")
                if candidate.room_id is not None and candidate.room_id == other.room_id:
                    resources.append("room")
                if set(peer.section_ids) & set(block.section_ids):
                    resources.append("section")
                if resources:
                    entry = conflicts.setdefault(other_key, {
                        "offering": other_key[0], "block": other_key[1],
                        "day": other.day, "start": other.start_slot,
                        "resources": [], "hits": 0})
                    entry["resources"] = sorted(set(entry["resources"]) | set(resources))
                    entry["hits"] += 1

        proven: list[str] = []
        suspected: list[str] = []
        actions: list[str] = []

        if not domain:
            proven.append(_empty_domain_reason(ctx, key) + ".")
        else:
            suspected.append(
                f"{len(conflicts)} other class(es) in this draft share its teacher, section or room "
                "at times it could otherwise use." if conflicts else
                "No single placement is blocked alone; the limits or the combination of classes are.")

        cap = teacher.max_weekly_hours if teacher else None
        if cap is not None and ctx.hard_teacher_cap and teacher_placed_hours[block.teacher_id] + block.duration > cap:
            proven.append(f"{teacher.name} already has {teacher_placed_hours[block.teacher_id]} placed hours "
                          f"and this block needs {block.duration} more; the weekly cap is {cap}.")
            actions.append(f"Raise {teacher.name}'s weekly cap or move one of their classes to another teacher.")
        consecutive = ctx.consecutive_caps.get(block.teacher_id)
        if consecutive is not None and block.duration > consecutive:
            proven.append(f"This block lasts {block.duration} periods but {teacher.name if teacher else block.teacher_id} "
                          f"may teach at most {consecutive} consecutive hours.")
            actions.append("Shorten the block pattern or raise the consecutive-hour limit.")
        elif consecutive is not None and domain:
            runs = []
            for candidate in domain:
                taken = teacher_day_slots.get((block.teacher_id, candidate.day), set())
                if set(candidate.slots) & taken:
                    continue  # a direct overlap, reported with the conflicting classes
                ordered = sorted(taken | set(candidate.slots))
                longest, run = 1, 1
                for a, b in itertools.pairwise(ordered):
                    run = run + 1 if b == a + 1 else 1
                    longest = max(longest, run)
                runs.append(longest)
            if runs and min(runs) > consecutive:
                suspected.append(
                    f"Wherever it can go without overlapping, {teacher.name if teacher else block.teacher_id} would teach "
                    f"{min(runs)} consecutive hours (limit {consecutive}) because of classes already on that day.")
                actions.append("Move one of that teacher's neighbouring classes to another day "
                               "or raise the consecutive-hour limit.")

        if ctx.max_section_daily is not None and days:
            over = [day for day in days
                    if any(len(section_day_slots.get((sid, day), set())) + block.duration > int(ctx.max_section_daily)
                           for sid in block.section_ids)]
            if len(over) == len(days):
                suspected.append(f"On every candidate day, one of its sections would exceed the "
                                 f"{int(ctx.max_section_daily)}-slot daily limit.")
                actions.append("Reduce the section's classes on those days or raise the section daily limit.")

        if block.course_type == "lab" and block.duration == 3 and not domain:
            actions.append("Add an available lab room with the required equipment and an approved lab window.")
        if teacher and teacher.available_windows and not days:
            actions.append(f"Open more available periods for {teacher.name}.")
        if not room_ids and domain:
            suspected.append("No eligible room is free at any usable time.")
            actions.append("Free a suitable room or widen its availability.")
        if conflicts:
            worst = sorted(conflicts.values(), key=lambda c: -c["hits"])[:3]
            for item in worst:
                actions.append(f"Move {item['offering']} block {item['block'] + 1} "
                               f"({item['day']} {item['start']}) or unlock it for regeneration.")
        if not actions and domain:
            actions.append("Try more search time, another seed, or relax one preference.")

        out.append({
            "offering": key[0],
            "block": key[1],
            "course": course.code if course else "",
            "course_title": course.title if course else "",
            "sections": [sections[s].label if s in sections else s for s in block.section_ids],
            "teacher": block.teacher_id,
            "teacher_name": teacher.name if teacher else block.teacher_id,
            "duration": block.duration,
            "contact_hours": course.required_weekly_slots if course and course.required_weekly_slots is not None else None,
            "domain_size": len(domain),
            "days_available": days,
            "rooms_eligible": room_ids,
            "conflicting_blocks": sorted(conflicts.values(), key=lambda c: -c["hits"])[:5],
            "proven": proven,
            "suspected": suspected,
            "actions": list(dict.fromkeys(actions))[:5],
        })
    return out


def capacity_report(ctx: EngineContext) -> list[dict]:
    """Aggregate demand against supply, per room type."""
    rows = []
    open_periods = [(d, s) for d in ctx.days for s in ctx.slot_ids if (d, s) not in ctx.blocked]
    for room_type in ("lecture", "lab"):
        demand = sum(b.duration for b in ctx.blocks
                     if b.required_room_type == room_type and b.mode != "online")
        rooms = [r for r in ctx.rooms.values()
                 if room_satisfies_type(r.type, room_type, r.features)]
        supply = sum(1 for r in rooms for d, s in open_periods
                     if s not in ctx.room_busy.get((r.room_id, d), set()))
        rows.append({"resource": f"{room_type} room-hours", "demand": demand, "supply": supply,
                     "rooms": len(rooms),
                     "load_percent": round(100 * demand / supply, 1) if supply else None})
    return rows


def preflight(problem: Problem) -> dict:
    errors = validate_problem(problem)
    if errors:
        return {"status": INVALID_INPUT,
                "issues": [_issue("INVALID_INPUT", e) for e in errors], "capacity": []}
    ctx = EngineContext(problem)
    issues = proofs(ctx)
    return {"status": PROVEN_INFEASIBLE if issues else NOT_DISPROVEN,
            "issues": issues[:100], "capacity": capacity_report(ctx),
            "blocks": len(ctx.blocks)}
