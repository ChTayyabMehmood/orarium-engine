"""Engine context: block domains, greedy construction, and objective evaluation."""

from __future__ import annotations

import itertools
import math
import random
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .models import DEFAULT_RULES, Offering, Placement, Problem, room_satisfies_type


@dataclass(frozen=True)
class Block:
    offering_id: str
    block_index: int
    duration: int
    section_ids: tuple[str, ...]
    teacher_id: str
    course_type: str
    required_room_type: str
    required_room_ids: tuple[str, ...]
    offering_room_ids: tuple[str, ...]
    required_features: tuple[str, ...]
    excluded_room_ids: tuple[str, ...]
    mode: str
    student_count: int
    pattern_len: int

    @property
    def key(self) -> tuple[str, int]:
        return (self.offering_id, self.block_index)


@dataclass
class EvalResult:
    total: int
    hard: int
    soft: int
    components: dict[str, int] = field(default_factory=dict)
    violations: list[dict] = field(default_factory=list)
    section_metrics: dict[str, dict] = field(default_factory=dict)
    teacher_metrics: dict[str, dict] = field(default_factory=dict)
    room_metrics: dict[str, dict] = field(default_factory=dict)
    clashing_keys: set[tuple] = field(default_factory=set)
    soft_hot: set[tuple] = field(default_factory=set)
    hot_section_days: set[tuple[str, str]] = field(default_factory=set)
    compactness: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "hard": self.hard,
            "soft": self.soft,
            "components": self.components,
            "violations": self.violations[:200],
        }


class EngineContext:
    def __init__(self, problem: Problem, deadline: float | None = None, *, build_domains: bool = True):
        self.p = problem
        self.deadline = deadline
        self.rules = problem.rules
        # One set of defaults for the Studio, the library and the command line;
        # a problem only needs to name the weights it changes.
        self.weights = {**DEFAULT_RULES["weights"], **(self.rules.get("weights") or {})}
        self.days = list(problem.time_grid.days)
        self.slot_ids = [s["slot_id"] for s in problem.time_grid.slots]
        self.blocked = {
            (b.day, s) for b in problem.time_grid.blocked for s in b.slots
        }
        self.lab_windows = [tuple(w) for w in problem.time_grid.lab_windows]
        self.hard_4day = bool(self.rules.get("hard_4day", False))
        self.hard_teacher_cap = bool(self.rules.get("hard_teacher_weekly_cap", True))
        self.hard_teacher_daily = bool(self.rules.get("hard_teacher_daily_cap", False))
        self.max_daily = int(self.rules.get("max_daily_hours", 5))
        self.max_section_daily = self.rules.get("max_section_daily_slots")
        self.gap_target = max(0, int(self.rules.get("gap_target_slots", 1)))
        self.hard_gap_cap = bool(self.rules.get("hard_gap_cap", False))
        self.hard_distinct_course_days = bool(self.rules.get("hard_distinct_course_days", True))
        configured_last = self.rules.get("last_slot_id")
        self.last_slot_id = (int(configured_last) if configured_last is not None
                             else max(self.slot_ids, default=8))

        # Short section days should start early.
        self.short_day_hours = int(self.rules.get("short_day_hours", DEFAULT_RULES["short_day_hours"]))
        configured_early = self.rules.get("early_start_slot")
        self.early_start_slot = (int(configured_early) if configured_early is not None
                                 else sorted(self.slot_ids)[:2][-1] if self.slot_ids else 0)

        self.rooms = {r.room_id: r for r in problem.rooms if r.active}
        self.teachers = {t.teacher_id: t for t in problem.teachers}
        self.consecutive_caps = {t.teacher_id: t.max_consecutive_hours for t in problem.teachers
                                 if t.max_consecutive_hours is not None}
        self.sections = {s.section_id: s for s in problem.sections}
        self.courses = problem.course_map
        self.offering_map = {o.offering_id: o for o in problem.offerings}
        self.course_unavailable: dict[str, set[tuple[str, int]]] = {
            c.course_id: {(w.day, s) for w in c.unavailable_slots for s in w.slots}
            for c in problem.courses
        }

        # Teacher hard-busy slots and VFM windows.
        self.teacher_busy: dict[tuple[str, str], set[int]] = defaultdict(set)
        self.teacher_windows: dict[tuple[str, str], set[int] | None] = {}
        for t in problem.teachers:
            for w in list(t.unavailable) + list(t.fixed_busy):
                self.teacher_busy[(t.teacher_id, w.day)].update(w.slots)
            if t.available_windows:
                windows: dict[str, set[int]] = defaultdict(set)
                for w in t.available_windows:
                    windows[w.day].update(w.slots)
                for day in self.days:
                    self.teacher_windows[(t.teacher_id, day)] = set(windows.get(day, set()))
            else:
                for day in self.days:
                    self.teacher_windows[(t.teacher_id, day)] = None

        # Room hard-busy slots.
        self.room_busy: dict[tuple[str, str], set[int]] = defaultdict(set)
        for r in problem.rooms:
            for w in r.unavailable:
                self.room_busy[(r.room_id, w.day)].update(w.slots)

        # Section active days. They restrict placement only when the four-day
        # policy is mandatory; a soft policy must not make a supplied mask look
        # like an impossible input during pre-flight.
        self.section_days: dict[str, set[str]] = {
            s.section_id: (set(self.days) if not self.hard_4day or not s.active_days
                           else set(s.active_days))
            for s in problem.sections
        }
        self.section_size = {s.section_id: s.student_count for s in problem.sections}
        fairness_groups: dict[tuple[str, int], list[str]] = defaultdict(list)
        for section in problem.sections:
            fairness_groups[(section.program, section.semester)].append(section.section_id)
        self.fairness_groups = tuple(group for group in fairness_groups.values() if len(group) > 1)

        # Blocks.
        self.blocks: list[Block] = []
        self.block_map: dict[tuple[str, int], Block] = {}
        self.offering_blocks: dict[str, list[Block]] = defaultdict(list)
        for o in problem.offerings:
            course = self.courses[o.course_id]
            if course.mode == "unscheduled" or not o.block_pattern:
                continue
            max_size = (o.student_count if o.student_count is not None else
                        sum(self.section_size[s] for s in o.section_ids if s in self.section_size))
            for idx, duration in enumerate(o.block_pattern):
                block = Block(
                    offering_id=o.offering_id,
                    block_index=idx,
                    duration=duration,
                    section_ids=tuple(o.section_ids),
                    teacher_id=o.teacher_id,
                    course_type=course.course_type,
                    required_room_type=course.required_room_type,
                    required_room_ids=tuple(course.required_room_ids),
                    offering_room_ids=tuple(o.required_room_ids),
                    required_features=tuple(course.required_features),
                    excluded_room_ids=tuple(course.excluded_room_ids),
                    mode=course.mode,
                    student_count=max_size,
                    pattern_len=len(o.block_pattern),
                )
                self.blocks.append(block)
                self.block_map[block.key] = block
                self.offering_blocks[o.offering_id].append(block)

        self.pinned: set[tuple[str, int]] = set()
        self.domains: dict[tuple[str, int], list[Placement]] = {}
        self.domain_signatures: dict[tuple[str, int], set[tuple]] = {}
        if build_domains:
            for block in self.blocks:
                self.domains[block.key] = self._build_domain(block)
                self.domain_signatures[block.key] = {
                    (p.day, p.start_slot, p.room_id) for p in self.domains[block.key]
                }

    def pin(self, fixed: dict[tuple[str, int], Placement]) -> list[tuple[str, int]]:
        """Restrict blocks to exact placements; return the keys that are no longer legal."""
        illegal = []
        for key, place in fixed.items():
            if place not in self.domains.get(key, []):
                illegal.append(key)
                continue
            self.domains[key] = [place]
            self.domain_signatures[key] = {(place.day, place.start_slot, place.room_id)}
            self.pinned.add(key)
        return sorted(illegal)

    # ------------------------------------------------------------------
    # Hard eligibility
    # ------------------------------------------------------------------
    def _teacher_ok(self, teacher_id: str, day: str, slots: list[int], course_type: str = "") -> bool:
        teacher = self.teachers.get(teacher_id)
        if teacher and course_type:
            prefs = teacher.preferences or {}
            if day in (prefs.get(f"{course_type}_unavailable_days") or []):
                return False
            for window in (prefs.get("type_unavailable") or {}).get(course_type, []):
                if window["day"] == day and any(s in window["slots"] for s in slots):
                    return False
        busy = self.teacher_busy.get((teacher_id, day), set())
        if any(s in busy for s in slots):
            return False
        window = self.teacher_windows.get((teacher_id, day))
        return not (window is not None and any(s not in window for s in slots))

    def _early_units(self, slots: set[int], day: str) -> int:
        """Hours a short day starts after the early-start period; days of one or
        two hours count double."""
        if not slots or len(slots) > self.short_day_hours:
            return 0
        first = min(slots)
        late = sum(1 for s in self.slot_ids
                   if self.early_start_slot <= s < first and (day, s) not in self.blocked)
        return late * (2 if len(slots) <= 2 else 1)

    def _early_cost(self, units_by_section: dict[str, int]) -> int:
        """Weighted early-start penalty. A section's penalty always stays below
        the price of one extra teaching day, so a four-day week wins."""
        weight = self.weights["s19_early_start"]
        if not weight:
            return 0
        extra_day = self.weights["s8_extra_day"]
        cap = max(0, extra_day - 1) if extra_day else None
        return sum(units * weight if cap is None else min(units * weight, cap)
                   for units in units_by_section.values())

    def _preference_units(self, teacher_id: str, day: str, slots: list[int], course_type: str) -> int:
        """Soft preference misses of one placement; shared by full and incremental scoring."""
        teacher = self.teachers.get(teacher_id)
        if teacher is None:
            return 0
        prefs = teacher.preferences or {}
        units = 0
        for item in prefs.get("avoid_slots", []) or []:
            if isinstance(item, dict):
                if item.get("day") == day and any(s in item.get("slots", []) for s in slots):
                    units += int(item.get("weight", 1))
            elif isinstance(item, int) and item in slots:
                units += 1
        general = prefs.get("preferred_slots") or []
        scoped = (prefs.get("type_prefer") or {}).get(course_type, [])
        preferred = scoped or general
        if preferred:
            wanted = {s for item in preferred if item.get("day") == day for s in item.get("slots", [])}
            if any(s not in wanted for s in slots):
                units += 1
        for window in (prefs.get("type_avoid") or {}).get(course_type, []):
            if window["day"] == day and any(s in window["slots"] for s in slots):
                units += 1
        if prefs.get("avoid_day") and day == prefs.get("avoid_day"):
            units += 1
        if day in (prefs.get("avoid_days") or []):
            units += 1
        preferred_days = prefs.get("preferred_days") or prefs.get("prefer_days") or []
        if preferred_days and day not in preferred_days:
            units += 1
        if day in (prefs.get(f"avoid_{course_type}_days") or []):
            units += 1
        return units

    def _visit_units(self, teacher_daily: dict[str, list[int]]) -> int:
        """Campus days beyond the fewest that could hold each teacher's hours."""
        units = 0
        for tid, values in teacher_daily.items():
            teacher = self.teachers.get(tid)
            if teacher is None or not values:
                continue
            per_day = max(1, min(self.max_daily, teacher.max_daily_hours))
            extra = max(0, len(values) - math.ceil(sum(values) / per_day))
            visiting = teacher.role == "VFM" or (teacher.preferences or {}).get("minimize_visits")
            units += extra * (2 if visiting else 1)
        return units

    def _room_ok(self, room_id: str, day: str, slots: list[int]) -> bool:
        busy = self.room_busy.get((room_id, day), set())
        return not any(s in busy for s in slots)

    def _room_candidates(self, block: Block) -> list[str | None]:
        if block.mode == "online" or block.required_room_type == "none":
            return [None]
        out = []
        for room in self.rooms.values():
            if not room.active:
                continue
            if not room_satisfies_type(room.type, block.required_room_type, room.features):
                continue
            if room.capacity < block.student_count:
                continue
            if block.required_room_ids and room.room_id not in block.required_room_ids:
                continue
            if block.offering_room_ids and room.room_id not in block.offering_room_ids:
                continue
            if room.room_id in block.excluded_room_ids:
                continue
            if any(f not in room.features for f in block.required_features):
                continue
            out.append(room.room_id)
        return out

    def _build_domain(self, block: Block) -> list[Placement]:
        rooms = self._room_candidates(block)
        if not rooms or block.duration > self.consecutive_caps.get(block.teacher_id, block.duration):
            return []
        allowed_days = set(self.days)
        for sid in block.section_ids:
            allowed_days &= self.section_days.get(sid, set(self.days))
        if not allowed_days:
            return []

        if block.course_type == "lab" and block.duration == 3:
            starts = [w[0] for w in self.lab_windows if len(w) == 3 and tuple(range(w[0], w[0] + 3)) == w]
        else:
            starts = list(self.slot_ids)

        out: list[Placement] = []
        offering = self.offering_map.get(block.offering_id)
        unavailable_slots = (self.course_unavailable.get(offering.course_id, set())
                             if offering is not None else set())
        slot8_allowed = bool(self.rules.get("slot8_theory_allowed", True))
        for day in self.days:
            if self.deadline is not None and time.perf_counter() >= self.deadline:
                raise TimeoutError("Time limit reached while building placement domains")
            if day not in allowed_days:
                continue
            for start in starts:
                slots = list(range(start, start + block.duration))
                if any(s not in self.slot_ids for s in slots):
                    continue
                if any((day, s) in self.blocked for s in slots):
                    continue
                if any((day, s) in unavailable_slots for s in slots):
                    continue
                if block.course_type == "theory" and not slot8_allowed and self.last_slot_id in slots:
                    continue
                if not self._teacher_ok(block.teacher_id, day, slots, block.course_type):
                    continue
                for room in rooms:
                    if room is not None and not self._room_ok(room, day, slots):
                        continue
                    out.append(Placement(
                        offering_id=block.offering_id,
                        block_index=block.block_index,
                        day=day,
                        start_slot=start,
                        slots=slots,
                        room_id=room,
                        duration=block.duration,
                    ))
        offering = self.offering_map.get(block.offering_id)
        if offering is not None and offering.fixed_time and block.block_index == 0:
            fixed_day, fixed_start = str(offering.fixed_time[0]), int(offering.fixed_time[1])
            out = [p for p in out if p.day == fixed_day and p.start_slot == fixed_start]
        return out

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def _offering_order(self, rng: random.Random,
                        fail_count: dict[str, int] | None = None) -> list[Offering]:
        fail_count = fail_count or {}

        def difficulty(o: Offering) -> tuple:
            blocks = self.offering_blocks.get(o.offering_id, [])
            if not blocks:
                return (999, 0, 0, 0, o.offering_id)
            course = self.courses[o.course_id]
            is_lab = course.course_type == "lab"
            min_domain = min(len(self.domains[b.key]) for b in blocks)
            locked = 1 if course.required_room_ids or len(self._room_candidates(blocks[0])) <= 2 else 0
            multi = 1 if len(o.section_ids) > 1 else 0
            return (
                0 if any(b.key in self.pinned for b in blocks) else 1,
                0 if is_lab else 1,
                0 if multi else 1,
                0 if locked else 1,
                min_domain,
                -sum(b.duration for b in blocks),
                -fail_count.get(o.offering_id, 0),
                o.offering_id,
            )

        order = [o for o in self.p.offerings if self.offering_blocks.get(o.offering_id)]
        rng.shuffle(order)
        order.sort(key=difficulty)
        return order

    def _score(self, block: Block, place: Placement, occ: dict, rng: random.Random) -> float:
        conflicts = 0
        for s in place.slots:
            if (block.teacher_id, place.day, s) in occ["teacher"]:
                conflicts += 1
            if place.room_id is not None and (place.room_id, place.day, s) in occ["room"]:
                conflicts += 1
            for sid in block.section_ids:
                if (sid, place.day, s) in occ["section"]:
                    conflicts += 1
        room_fit = 0.0
        if place.room_id is not None:
            room_fit = (self.rooms[place.room_id].capacity - block.student_count) * 0.2
        slot8 = 1 if (self.last_slot_id in place.slots and block.course_type == "theory") else 0
        section_day = sum(occ["section_day"].get((sid, place.day), 0) for sid in block.section_ids)
        teacher_day = occ["teacher_day"].get((block.teacher_id, place.day), 0)
        day_load = occ["day"].get(place.day, 0)

        # Compactness: reward touching existing classes, punish creating a gap
        # larger than the target and punishing a new group on that day.
        adjacency = 0
        gap_bad = 0
        same_day = 0
        for sid in block.section_ids:
            existing = occ["section_slots"].get((sid, place.day), set())
            if not existing:
                continue
            same_day += 1
            adjacency += sum(
                1 for s in place.slots if (s - 1 in existing) or (s + 1 in existing)
            )
            nearest = min(min(abs(s - e) for e in existing) for s in place.slots)
            if nearest > self.gap_target + 1:
                gap_bad += 1

        return (
            conflicts * 10_000
            + room_fit
            + slot8 * 18
            + section_day * 1.5
            + teacher_day * 1.0
            + day_load * 0.35
            - adjacency * 30
            - same_day * 8
            + gap_bad * 80
            + rng.random() * 1.5
        )

    def _place_offering(self, offering: Offering, occ: dict, rng: random.Random,
                        top_k: int = 8) -> list[Placement] | None:
        blocks = sorted(
            self.offering_blocks.get(offering.offering_id, []),
            key=lambda b: (-b.duration, b.block_index),
        )
        if not blocks:
            return []

        chosen: list[Placement] = []
        used_days: set[str] = set()

        def conflicts_of(block: Block, place: Placement) -> int:
            hits = 0
            for s in place.slots:
                if (block.teacher_id, place.day, s) in occ["teacher"]:
                    hits += 1
                if place.room_id is not None and (place.room_id, place.day, s) in occ["room"]:
                    hits += 1
                for sid in block.section_ids:
                    if (sid, place.day, s) in occ["section"]:
                        hits += 1
            return hits

        def recurse(i: int) -> bool:
            if i == len(blocks):
                return True
            block = blocks[i]
            fresh: list[tuple] = []
            fallback: list[tuple] = []
            for index, place in enumerate(self.domains[block.key]):
                if index % 256 == 0 and self.deadline is not None and time.perf_counter() >= self.deadline:
                    return False
                entry = (self._score(block, place, occ, rng), place,
                         conflicts_of(block, place))
                if block.pattern_len > 1 and place.day in used_days:
                    fallback.append(entry)
                else:
                    fresh.append(entry)
            # Prefer a different day; only fall back to a used day when no
            # unused-day placement exists. A later split-day violation can be
            # repaired by Tabu, whereas returning None kills the whole attempt.
            candidates = fresh or fallback
            if not candidates:
                return False
            candidates.sort(key=lambda x: x[0])

            # Keep at most two rooms per (day, start_slot) so backtracking
            # explores different times instead of eight rooms at one time.
            per_slot: dict[tuple[str, int], int] = defaultdict(int)
            distinct: list[tuple] = []
            for entry in candidates:
                place = entry[1]
                slot = (place.day, place.start_slot)
                if per_slot[slot] >= 2:
                    continue
                per_slot[slot] += 1
                distinct.append(entry)
            clean = [c for c in distinct if c[2] == 0]
            for _, place, _ in (clean or distinct)[:top_k]:
                self._apply(block, place, occ)
                chosen.append(place)
                used_days.add(place.day) if block.pattern_len > 1 else None
                if recurse(i + 1):
                    return True
                if block.pattern_len > 1:
                    used_days.discard(place.day)
                chosen.pop()
                self._undo(block, place, occ)
            return False

        if recurse(0):
            return chosen
        return None

    @staticmethod
    def _new_occ() -> dict:
        return {
            "teacher": Counter(),
            "room": Counter(),
            "section": Counter(),
            "section_slots": defaultdict(set),
            "section_day": defaultdict(int),
            "teacher_day": defaultdict(int),
            "day": defaultdict(int),
        }

    def _apply(self, block: Block, place: Placement, occ: dict) -> None:
        for s in place.slots:
            occ["teacher"][(block.teacher_id, place.day, s)] += 1
            if place.room_id is not None:
                occ["room"][(place.room_id, place.day, s)] += 1
            for sid in block.section_ids:
                occ["section"][(sid, place.day, s)] += 1
                occ["section_slots"][(sid, place.day)].add(s)
        for sid in block.section_ids:
            occ["section_day"][(sid, place.day)] += len(place.slots)
        occ["teacher_day"][(block.teacher_id, place.day)] += len(place.slots)
        occ["day"][place.day] += len(place.slots)

    def _undo(self, block: Block, place: Placement, occ: dict) -> None:
        def remove(counter, key):
            counter[key] -= 1
            if counter[key] <= 0:
                del counter[key]

        for s in place.slots:
            remove(occ["teacher"], (block.teacher_id, place.day, s))
            if place.room_id is not None:
                remove(occ["room"], (place.room_id, place.day, s))
            for sid in block.section_ids:
                remove(occ["section"], (sid, place.day, s))
                if (sid, place.day, s) not in occ["section"]:
                    occ["section_slots"][(sid, place.day)].discard(s)
        for sid in block.section_ids:
            occ["section_day"][(sid, place.day)] -= len(place.slots)
        occ["teacher_day"][(block.teacher_id, place.day)] -= len(place.slots)
        occ["day"][place.day] -= len(place.slots)

    def construct(self, seed: int = 42, max_restarts: int = 30,
                  deadline: float | None = None) -> dict[tuple[str, int], Placement] | None:
        fail_count: dict[str, int] = {}
        for attempt in range(max_restarts):
            if deadline is not None and time.perf_counter() >= deadline:
                break
            rng = random.Random(seed + attempt * 101)
            occ = self._new_occ()
            placements: dict[tuple[str, int], Placement] = {}
            ok = True
            # "Squeaky wheel": offerings that failed an earlier restart are
            # placed first on the next attempt.
            for offering in self._offering_order(rng, fail_count):
                if deadline is not None and time.perf_counter() >= deadline:
                    return None
                placed = self._place_offering(offering, occ, rng)
                if placed is None:
                    fail_count[offering.offering_id] = fail_count.get(offering.offering_id, 0) + 1
                    ok = False
                    break
                for block, place in zip(
                    sorted(self.offering_blocks[offering.offering_id], key=lambda b: (-b.duration, b.block_index)),
                    placed,
                ):
                    placements[block.key] = place
            if ok and len(placements) == len(self.blocks):
                return placements
        return None

    # ------------------------------------------------------------------
    # Evaluation
    # ------------------------------------------------------------------
    def evaluate(self, placements: dict[tuple[str, int], Placement]) -> EvalResult:
        w = self.weights
        hard = 0
        violations: list[dict] = []

        teacher_occ: dict[tuple, list[tuple]] = defaultdict(list)
        room_occ: dict[tuple, list[tuple]] = defaultdict(list)
        section_occ: dict[tuple, list[tuple]] = defaultdict(list)
        section_day_slots: dict[tuple[str, str], set[int]] = defaultdict(set)
        teacher_day_slots: dict[tuple[str, str], set[int]] = defaultdict(set)
        section_day_rooms: dict[tuple[str, str], set[str]] = defaultdict(set)
        offering_days: dict[str, set[str]] = defaultdict(set)
        teacher_hours: dict[str, int] = defaultdict(int)
        section_hours: dict[str, int] = defaultdict(int)
        section_hard: dict[str, int] = defaultdict(int)
        blocks_by_section_day: dict[tuple[str, str], list[tuple]] = defaultdict(list)

        for key, place in placements.items():
            block = self.block_map.get(key)
            if block is None:
                hard += 1
                continue
            for s in place.slots:
                teacher_occ[(block.teacher_id, place.day, s)].append(key)
                if place.room_id is not None:
                    room_occ[(place.room_id, place.day, s)].append(key)
                for sid in block.section_ids:
                    section_occ[(sid, place.day, s)].append(key)
                    section_day_slots[(sid, place.day)].add(s)
                teacher_day_slots[(block.teacher_id, place.day)].add(s)
            for sid in block.section_ids:
                section_hours[sid] += len(place.slots)
                blocks_by_section_day[(sid, place.day)].append(key)
                if place.room_id is not None and block.course_type == "theory":
                    section_day_rooms[(sid, place.day)].add(place.room_id)
            offering_days[block.offering_id].add(place.day)
            teacher_hours[block.teacher_id] += len(place.slots)

            # Hard eligibility (defensive; domains normally guarantee these).
            if any((place.day, s) in self.blocked for s in place.slots):
                hard += 1
                violations.append({"type": "BLOCKED_SLOT", "offering": block.offering_id})
            offering = self.offering_map.get(block.offering_id)
            course_unavailable = (self.course_unavailable.get(offering.course_id, set())
                                  if offering is not None else set())
            if any((place.day, s) in course_unavailable for s in place.slots):
                hard += 1
                violations.append({"type": "COURSE_UNAVAILABLE", "offering": block.offering_id})
            if not self._teacher_ok(block.teacher_id, place.day, place.slots, block.course_type):
                hard += 1
                violations.append({"type": "TEACHER_UNAVAILABLE", "offering": block.offering_id})
            if place.room_id is not None:
                room = self.rooms.get(place.room_id)
                if room is None or not self._room_ok(place.room_id, place.day, place.slots):
                    hard += 1
                    violations.append({"type": "ROOM_UNAVAILABLE", "offering": block.offering_id})
                elif not room_satisfies_type(room.type, block.required_room_type, room.features):
                    hard += 1
                    violations.append({"type": "ROOM_TYPE", "offering": block.offering_id})
                elif room.capacity < block.student_count:
                    hard += 1
                    violations.append({"type": "ROOM_CAPACITY", "offering": block.offering_id})
                elif block.required_features and not all(f in room.features for f in block.required_features):
                    hard += 1
                    violations.append({"type": "ROOM_FEATURES", "offering": block.offering_id})
            if (block.course_type == "lab" and block.duration == 3
                    and tuple(place.slots) not in self.lab_windows):
                hard += 1
                violations.append({"type": "LAB_WINDOW", "offering": block.offering_id})

        # Overlaps.
        clashing_keys: set[tuple] = set()
        for name, occ in (("teacher", teacher_occ), ("room", room_occ), ("section", section_occ)):
            for key, keys in occ.items():
                if len(keys) > 1:
                    hard += len(keys) - 1
                    clashing_keys.update(keys)
                    violations.append({"type": f"{name.upper()}_OVERLAP", "key": str(key), "count": len(keys)})

        # Missing blocks.
        expected = len(self.blocks)
        if len(placements) != expected:
            hard += abs(expected - len(placements))
            violations.append({"type": "BLOCK_COUNT", "expected": expected, "got": len(placements)})

        # Distinct days for split courses. Skip unscheduled/blockless offerings so
        # the full score matches the incremental score and the verifier.
        for o in self.p.offerings:
            if o.offering_id not in self.offering_blocks:
                continue
            if self.hard_distinct_course_days and len(o.block_pattern) > 1:
                days = offering_days.get(o.offering_id, set())
                if len(days) < len(o.block_pattern):
                    hard += len(o.block_pattern) - len(days)
                    violations.append({"type": "SPLIT_DAYS", "offering": o.offering_id})

        # Teacher weekly / daily caps.
        for tid, hours in teacher_hours.items():
            teacher = self.teachers.get(tid)
            if teacher is None:
                continue
            if self.hard_teacher_cap and hours > teacher.max_weekly_hours:
                hard += hours - teacher.max_weekly_hours
                violations.append({"type": "TEACHER_WEEKLY_CAP", "teacher": tid,
                                   "hours": hours, "cap": teacher.max_weekly_hours})
        for (tid, day), slots in teacher_day_slots.items():
            if tid in self.consecutive_caps and (excess := self._consecutive(slots, self.consecutive_caps[tid])):
                hard += excess
                violations.append({"type": "TEACHER_CONSECUTIVE_CAP", "teacher": tid, "day": day,
                                   "cap": self.consecutive_caps[tid], "count": excess})
            cap = min(self.max_daily, self.teachers[tid].max_daily_hours) if tid in self.teachers else self.max_daily
            if self.hard_teacher_daily and len(slots) > cap:
                hard += len(slots) - cap
                violations.append({"type": "TEACHER_DAILY_CAP", "teacher": tid, "day": day})

        # Section 4-day rule.
        used_days: dict[str, set[str]] = defaultdict(set)
        for (sid, day) in section_day_slots:
            used_days[sid].add(day)
        for sid, days in used_days.items():
            target = self.sections[sid].target_days
            if self.hard_4day and len(days) > target:
                hard += len(days) - target
                section_hard[sid] += len(days) - target
                violations.append({"type": "SECTION_DAYS", "section": sid,
                                   "days": sorted(days), "target": target})

        if self.max_section_daily is not None:
            for (sid, day), slots in section_day_slots.items():
                if len(slots) > int(self.max_section_daily):
                    hard += len(slots) - int(self.max_section_daily)
                    violations.append({"type": "SECTION_DAILY_CAP", "section": sid, "day": day})

        # ---- Soft components: gaps, long gaps, fragmentation ----
        s1 = 0
        gap_excess = 0
        fragmentation = 0
        soft_hot: set[tuple] = set()
        hot_section_days: set[tuple[str, str]] = set()
        section_gap_stats: dict[tuple[str, str], dict] = {}
        section_week_gaps: dict[str, int] = defaultdict(int)
        for (sid, day), slots in section_day_slots.items():
            ordered = sorted(slots)
            if not ordered:
                continue
            runs: list[int] = []
            run = 0
            for s in range(ordered[0] + 1, ordered[-1]):
                if s not in slots and (day, s) not in self.blocked:
                    run += 1
                else:
                    if run:
                        runs.append(run)
                        run = 0
            if run:
                runs.append(run)
            gaps = sum(runs)
            excess = sum(max(0, r - self.gap_target) for r in runs)
            groups = 1
            for a, b in itertools.pairwise(ordered):
                if b > a + 1 and any(
                    s not in slots and (day, s) not in self.blocked
                    for s in range(a + 1, b)
                ):
                    groups += 1
            frag = groups - 1
            s1 += gaps
            section_week_gaps[sid] += gaps
            gap_excess += excess
            fragmentation += frag
            key = (sid, day)
            section_gap_stats[key] = {
                "gaps": gaps,
                "max_run": max(runs, default=0),
                "excess": excess,
                "groups": groups,
            }
            if excess or frag:
                hot_section_days.add(key)
                soft_hot.update(blocks_by_section_day.get(key, ()))
            if self.hard_gap_cap:
                for r in runs:
                    if r > self.gap_target:
                        hard += r - self.gap_target
                        violations.append({
                            "type": "SECTION_GAP_CAP", "section": sid,
                            "day": day, "gap": r, "target": self.gap_target,
                        })

        s2 = sum(self._consecutive(slots) for slots in section_day_slots.values())
        s2 += sum(self._consecutive(slots) for slots in teacher_day_slots.values())

        weekly_gap_target = max(0, int(self.rules.get("student_gap_target", 2)))
        weekly_gap_excess = sum(max(0, total - weekly_gap_target)
                                for total in section_week_gaps.values())
        if weekly_gap_excess and w.get("s20_weekly_gap_excess", 300):
            for (sid, _day) in section_day_slots:
                if section_week_gaps.get(sid, 0) > weekly_gap_target:
                    hot_section_days.add((sid, _day))
                    soft_hot.update(blocks_by_section_day.get((sid, _day), ()))

        s3 = 0
        s3_visiting = 0
        for key, place in placements.items():
            block = self.block_map[key]
            units = self._preference_units(block.teacher_id, place.day, place.slots, block.course_type)
            teacher = self.teachers.get(block.teacher_id)
            if teacher is not None and teacher.role == "VFM":
                s3_visiting += units
            else:
                s3 += units

        s5 = sum(max(0, len(rooms) - 1) for rooms in section_day_rooms.values())

        s6 = 0
        teacher_daily: dict[str, list[int]] = defaultdict(list)
        for (tid, _), slots in teacher_day_slots.items():
            teacher_daily[tid].append(len(slots))
        for values in teacher_daily.values():
            if len(values) > 1:
                mean = sum(values) / len(values)
                s6 += int(sum(abs(v - mean) for v in values))
        if not self.hard_teacher_daily:
            for tid, values in teacher_daily.items():
                cap = min(self.max_daily, self.teachers[tid].max_daily_hours) if tid in self.teachers else self.max_daily
                for h in values:
                    if h > cap:
                        s6 += (h - cap) * 2

        s7 = sum(
            1 for key, place in placements.items()
            if self.block_map[key].course_type == "theory" and self.last_slot_id in place.slots
        )

        s8 = 0
        if not self.hard_4day:
            for sid, days in used_days.items():
                target = self.sections[sid].target_days
                if len(days) > target:
                    s8 += len(days) - target

        # Section metrics (gaps, days, room switches) for fairness. Built in
        # one pass so fairness stays O(section-days), not O(sections²).
        gaps_by_section: dict[str, int] = defaultdict(int)
        for (sid, day), slots in section_day_slots.items():
            if not slots:
                continue
            gaps_by_section[sid] += sum(
                1 for s in range(min(slots) + 1, max(slots))
                if s not in slots and (day, s) not in self.blocked
            )
        switches_by_section: dict[str, int] = defaultdict(int)
        for (sid, _), rooms in section_day_rooms.items():
            switches_by_section[sid] += max(0, len(rooms) - 1)
        section_metrics: dict[str, dict] = {
            sid: {
                "hours": section_hours.get(sid, 0),
                "days_used": len(used_days.get(sid, set())),
                "gaps": gaps_by_section.get(sid, 0),
                "room_switches": switches_by_section.get(sid, 0),
            }
            for sid in self.sections
        }
        s9 = 0
        for members in self.fairness_groups:
            for metric in ("gaps", "days_used", "room_switches"):
                values = [section_metrics[m][metric] for m in members]
                s9 += max(values) - min(values)

        # s4: a split course on consecutive days (Mon + Tue) is worse than
        # one spread out (Mon + Wed), so penalise consecutive day pairs.
        day_index = {d: i for i, d in enumerate(self.days)}
        s4 = 0
        for o in self.p.offerings:
            if len(o.block_pattern) <= 1:
                continue
            if not self.hard_distinct_course_days and offering_days.get(o.offering_id):
                s4 += max(0, len(o.block_pattern) - len(offering_days[o.offering_id]))
            days = sorted(
                (d for d in offering_days.get(o.offering_id, set()) if d in day_index),
                key=day_index.get,
            )
            for a, b in itertools.pairwise(days):
                if day_index[b] - day_index[a] == 1:
                    s4 += 1

        s11 = 0
        offering_rooms: dict[str, set[str]] = defaultdict(set)
        for key, place in placements.items():
            if place.room_id is not None:
                block = self.block_map[key]
                room = self.rooms[place.room_id]
                s11 += max(0, room.capacity - block.student_count)
                offering_rooms[block.offering_id].add(place.room_id)
        s14 = sum(max(0, len(rooms) - 1) for rooms in offering_rooms.values())
        min_days = int(self.rules.get("min_days_per_section", 0))
        s15 = sum(max(0, min_days - len(days)) for days in used_days.values())
        s17 = sum(sum(self._gap_runs(slots, day)) for (_, day), slots in teacher_day_slots.items())
        s18 = self._visit_units(teacher_daily)
        lunch_slot = self.rules.get("lunch_preference_slot")
        s16 = sum(lunch_slot in place.slots for place in placements.values()) if lunch_slot is not None else 0

        early_units: dict[str, int] = defaultdict(int)
        for (sid, day), slots in section_day_slots.items():
            units = self._early_units(slots, day)
            if units:
                early_units[sid] += units
                if w["s19_early_start"]:
                    soft_hot.update(blocks_by_section_day.get((sid, day), ()))
                    hot_section_days.add((sid, day))

        components = {
            "s1_gap": s1 * w.get("s1_gap", 15),
            "s2_consecutive": s2 * w.get("s2_consecutive", 20),
            "s3_teacher_pref": s3 * w.get("s3_teacher_pref", 10),
            "s3_visiting_pref": s3_visiting * w.get("s3_visiting_pref", 500),
            "s4_course_spread": s4 * w.get("s4_course_spread", 8),
            "s5_room_switch": s5 * w.get("s5_room_switch", 8),
            "s6_teacher_balance": s6 * w.get("s6_teacher_balance", 12),
            "s7_last_slot_theory": s7 * w.get("s7_last_slot_theory", 6),
            "s8_extra_day": s8 * w.get("s8_extra_day", 40),
            "s9_fairness": s9 * w.get("s9_fairness", 25),
            "s11_room_fit": s11 * w.get("s11_room_fit", 2),
            "s12_gap_excess": gap_excess * w.get("s12_gap_excess", 120),
            "s13_fragmentation": fragmentation * w.get("s13_fragmentation", 60),
            "s14_room_stability": s14 * w.get("s14_room_stability", 8),
            "s15_min_days": s15 * w.get("s15_min_days", 20),
            "s16_lunch": s16 * w.get("s16_lunch", 40),
            "s17_teacher_idle": s17 * w.get("s17_teacher_idle", 6),
            "s18_teacher_visits": s18 * w.get("s18_teacher_visits", 10),
            "s19_early_start": self._early_cost(early_units),
            "s20_weekly_gap_excess": weekly_gap_excess * w.get("s20_weekly_gap_excess", 300),
        }
        soft = sum(components.values())
        total = hard * w.get("hard", 100_000) + soft

        # Teacher / room metrics.
        teacher_metrics = {
            tid: {"hours": h, "days": len({d for (t, d) in teacher_day_slots if t == tid}),
                  "max_daily": max((len(s) for (t, d), s in teacher_day_slots.items() if t == tid), default=0)}
            for tid, h in teacher_hours.items()
        }
        room_metrics = defaultdict(lambda: {"hours": 0})
        for (rid, day, slot), keys in room_occ.items():
            room_metrics[rid]["hours"] += len(keys)

        compactness = {
            "total_gaps": s1,
            "gap_excess": gap_excess,
            "fragmentation": fragmentation,
            "max_gap": max((v["max_run"] for v in section_gap_stats.values()), default=0),
            "hot_section_days": len(hot_section_days),
            "avg_gaps_per_section": round(s1 / max(len(self.sections), 1), 2),
            "weekly_gap_excess": weekly_gap_excess,
            "student_gap_target": weekly_gap_target,
            "section_week_gaps": dict(section_week_gaps),
            "section_days": dict(section_gap_stats),
        }

        return EvalResult(
            total=total, hard=hard, soft=soft, components=components,
            violations=violations, section_metrics=section_metrics,
            teacher_metrics=teacher_metrics, room_metrics=dict(room_metrics),
            clashing_keys=clashing_keys,
            soft_hot=soft_hot, hot_section_days=hot_section_days,
            compactness=compactness,
        )

    # ------------------------------------------------------------------
    # Incremental evaluation -------------------------------------------
    # ------------------------------------------------------------------
    # A candidate move touches one teacher, one or two rooms and one or two
    # sections.  Keeping occupancy in a state object lets us score a move
    # without rebuilding every dictionary from all placements.
    def build_state(self, placements: dict[tuple[str, int], Placement]) -> dict:
        st: dict = {
            # Reference counts: two placements may occupy the same slot, so a
            # plain set cannot be updated correctly when one of them leaves.
            "teacher_occ": Counter(),
            "room_occ": Counter(),
            "section_occ": Counter(),
            "teacher_slot_count": Counter(),
            "section_slot_count": Counter(),
            "room_slot_count": Counter(),
            "teacher_day_slots": defaultdict(set),
            "section_day_slots": defaultdict(set),
            "section_day_rooms": defaultdict(set),
            "offering_day_count": Counter(),
            "offering_days": defaultdict(set),
            "teacher_hours": defaultdict(int),
            "section_hours": defaultdict(int),
            # Cached per-group statistics: a move only recomputes the few
            # section-days and teacher-days it actually touches.
            "sd_stats": {},                 # (sid, day) -> (gaps, excess, frag, runs, early)
            "sec_early": defaultdict(int),  # sid -> late hours on short days
            "td_penalty": {},               # (tid, day) -> consecutive-over-3
            "sec_days": Counter(),          # sid -> number of active days
            "sec_gaps": defaultdict(int),
            "sec_switches": defaultdict(int),
            "total_s1": 0,
            "total_excess": 0,
            "total_frag": 0,
            "total_s2_sec": 0,
            "total_s2_teacher": 0,
            "td_idle": {},                  # (tid, day) -> idle periods
            "total_idle": 0,
            "total_s5": 0,
            "offering_room_count": Counter(),
            "offering_rooms": defaultdict(set),
            "total_s14": 0,
            "hard_overlap": 0,
            "course_unavailable": 0,
            "s3": 0,
            "s3_visiting": 0,
            "s7": 0,
            "s11": 0,
            "s16": 0,
        }
        for key, place in placements.items():
            self._state_update(st, key, place, +1)
        return st

    @staticmethod
    def _occ_update(occ: Counter, prefix: tuple, slots: list[int], sign: int, st: dict) -> None:
        for s in slots:
            k = prefix + (s,)
            c = occ[k]
            if sign > 0:
                if c:                       # one more placement on an occupied slot = one clash
                    st["hard_overlap"] += 1
                occ[k] = c + 1
            else:
                if c <= 1:
                    occ.pop(k, None)
                else:
                    occ[k] = c - 1
                    st["hard_overlap"] -= 1

    @staticmethod
    def _count_slot(counts: Counter, sets: dict, group: tuple, items, sign: int) -> None:
        """Keep a set of slots/rooms with reference counts so overlaps are safe."""
        target = sets[group]
        for item in items:
            k = group + (item,)
            c = counts[k]
            if sign > 0:
                counts[k] = c + 1
                if c == 0:
                    target.add(item)
            elif c <= 1:
                counts.pop(k, None)
                target.discard(item)
            else:
                counts[k] = c - 1

    def _update_sd_stats(self, st: dict, sid: str, day: str) -> None:
        """Recompute one section-day's cached gap/fragmentation statistics."""
        group = (sid, day)
        old = st["sd_stats"].pop(group, None)
        if old:
            st["total_s1"] -= old[0]
            st["total_excess"] -= old[1]
            st["total_frag"] -= old[2]
            st["total_s2_sec"] -= old[3]
            st["sec_gaps"][sid] -= old[0]
            st["sec_early"][sid] -= old[4]
        slots = st["section_day_slots"].get(group, set())
        if slots:
            runs = self._gap_runs(slots, day)
            new = (
                sum(runs),
                sum(max(0, r - self.gap_target) for r in runs),
                self._group_count(slots, day) - 1,
                self._consecutive(slots),
                self._early_units(slots, day),
            )
            st["sd_stats"][group] = new
        else:
            new = (0, 0, 0, 0, 0)
        st["total_s1"] += new[0]
        st["total_excess"] += new[1]
        st["total_frag"] += new[2]
        st["total_s2_sec"] += new[3]
        st["sec_gaps"][sid] += new[0]
        st["sec_early"][sid] += new[4]

    def _update_td_stats(self, st: dict, tid: str, day: str) -> None:
        """Recompute one teacher-day's cached consecutive-hours penalty."""
        group = (tid, day)
        old = st["td_penalty"].pop(group, 0)
        st["total_s2_teacher"] -= old
        slots = st["teacher_day_slots"].get(group, set())
        idle = sum(self._gap_runs(slots, day)) if slots else 0
        st["total_idle"] += idle - st["td_idle"].pop(group, 0)
        if idle:
            st["td_idle"][group] = idle
        new = self._consecutive(slots)
        if new:
            st["td_penalty"][group] = new
        st["total_s2_teacher"] += new

    def _state_update(self, st: dict, key: tuple[str, int], place: Placement, sign: int) -> None:
        block = self.block_map[key]
        tid, day, slots = block.teacher_id, place.day, place.slots
        rid = place.room_id

        offering = self.offering_map.get(key[0])
        course_unavailable = (self.course_unavailable.get(offering.course_id, set())
                              if offering is not None else set())
        if any((day, s) in course_unavailable for s in slots):
            st["course_unavailable"] += sign

        self._occ_update(st["teacher_occ"], (tid, day), slots, sign, st)
        if rid is not None:
            self._occ_update(st["room_occ"], (rid, day), slots, sign, st)
        for sid in block.section_ids:
            self._occ_update(st["section_occ"], (sid, day), slots, sign, st)

        for sid in block.section_ids:
            group = (sid, day)
            before = bool(st["section_day_slots"].get(group))
            self._count_slot(st["section_slot_count"], st["section_day_slots"],
                             group, slots, sign)
            if before != bool(st["section_day_slots"].get(group)):
                st["sec_days"][sid] += 1 if sign > 0 else -1
            if rid is not None and block.course_type == "theory":
                rooms_before = len(st["section_day_rooms"].get(group, ()))
                self._count_slot(st["room_slot_count"], st["section_day_rooms"],
                                 group, (rid,), sign)
                delta = (max(0, len(st["section_day_rooms"].get(group, ())) - 1)
                         - max(0, rooms_before - 1))
                st["total_s5"] += delta
                st["sec_switches"][sid] += delta
            self._update_sd_stats(st, sid, day)
            st["section_hours"][sid] += sign * len(slots)

        self._count_slot(st["teacher_slot_count"], st["teacher_day_slots"],
                         (tid, day), slots, sign)
        self._update_td_stats(st, tid, day)
        st["teacher_hours"][tid] += sign * len(slots)

        if rid is not None:
            oid = block.offering_id
            room_key = (oid, rid)
            room_count = st["offering_room_count"][room_key]
            before_rooms = len(st["offering_rooms"].get(oid, ()))
            if sign > 0:
                st["offering_room_count"][room_key] = room_count + 1
                if room_count == 0:
                    st["offering_rooms"][oid].add(rid)
            elif room_count <= 1:
                st["offering_room_count"].pop(room_key, None)
                st["offering_rooms"][oid].discard(rid)
            else:
                st["offering_room_count"][room_key] = room_count - 1
            st["total_s14"] += (max(0, len(st["offering_rooms"].get(oid, ())) - 1)
                                - max(0, before_rooms - 1))

        offering_day = (block.offering_id, day)
        count = st["offering_day_count"][offering_day]
        if sign > 0:
            st["offering_day_count"][offering_day] = count + 1
            st["offering_days"][block.offering_id].add(day)
        else:
            if count <= 1:
                st["offering_day_count"].pop(offering_day, None)
                st["offering_days"][block.offering_id].discard(day)
            else:
                st["offering_day_count"][offering_day] = count - 1

        units = self._preference_units(tid, day, slots, block.course_type)
        teacher = self.teachers.get(tid)
        if teacher is not None and teacher.role == "VFM":
            st["s3_visiting"] += sign * units
        else:
            st["s3"] += sign * units
        if block.course_type == "theory" and self.last_slot_id in slots:
            st["s7"] += sign
        if self.rules.get("lunch_preference_slot") is not None and self.rules["lunch_preference_slot"] in slots:
            st["s16"] += sign
        if rid is not None:
            room = self.rooms.get(rid)
            if room is not None:
                st["s11"] += sign * max(0, room.capacity - block.student_count)

    def _gap_runs(self, slots: set[int], day: str) -> list[int]:
        ordered = sorted(slots)
        if not ordered:
            return []
        runs: list[int] = []
        run = 0
        for s in range(ordered[0] + 1, ordered[-1]):
            if s not in slots and (day, s) not in self.blocked:
                run += 1
            else:
                if run:
                    runs.append(run)
                    run = 0
        if run:
            runs.append(run)
        return runs

    def _group_count(self, slots: set[int], day: str) -> int:
        ordered = sorted(slots)
        if not ordered:
            return 0
        groups = 1
        for a, b in itertools.pairwise(ordered):
            if b > a + 1 and any(
                s not in slots and (day, s) not in self.blocked for s in range(a + 1, b)
            ):
                groups += 1
        return groups

    @staticmethod
    def _consecutive(slots: set[int], cap: int = 3) -> int:
        if len(slots) <= cap:
            return 0
        ordered = sorted(slots)
        penalty, run = 0, 1
        for i in range(1, len(ordered)):
            if ordered[i] == ordered[i - 1] + 1:
                run += 1
            else:
                penalty += max(0, run - cap)
                run = 1
        return penalty + max(0, run - cap)

    def _score_state(self, st: dict, block_count: int) -> EvalResult:
        w = self.weights
        hard = st["hard_overlap"] + st["course_unavailable"]

        expected = len(self.blocks)
        if block_count != expected:
            hard += abs(expected - block_count)

        for oid, days in st["offering_days"].items():
            o = self.offering_map.get(oid)
            if self.hard_distinct_course_days and o is not None and len(o.block_pattern) > 1 and len(days) < len(o.block_pattern):
                hard += len(o.block_pattern) - len(days)

        for tid, hours in st["teacher_hours"].items():
            teacher = self.teachers.get(tid)
            if teacher and self.hard_teacher_cap and hours > teacher.max_weekly_hours:
                hard += hours - teacher.max_weekly_hours
        for (tid, day), slots in st["teacher_day_slots"].items():
            if tid in self.consecutive_caps:
                hard += self._consecutive(slots, self.consecutive_caps[tid])
            cap = min(self.max_daily, self.teachers[tid].max_daily_hours) if tid in self.teachers else self.max_daily
            if self.hard_teacher_daily and len(slots) > cap:
                hard += len(slots) - cap

        for sid, days_used in st["sec_days"].items():
            sec = self.sections.get(sid)
            if sec and self.hard_4day and days_used > sec.target_days:
                hard += days_used - sec.target_days

        if self.max_section_daily is not None:
            hard += sum(max(0, len(slots) - int(self.max_section_daily))
                        for slots in st["section_day_slots"].values())

        if self.hard_gap_cap:
            for (sid, day), stats in st["sd_stats"].items():
                excess = stats[1]
                if excess:
                    hard += excess

        s1 = st["total_s1"]
        gap_excess = st["total_excess"]
        fragmentation = st["total_frag"]
        s2 = st["total_s2_sec"] + st["total_s2_teacher"]
        s3 = st["s3"]
        s3_visiting = st["s3_visiting"]

        day_index = {d: i for i, d in enumerate(self.days)}
        s4 = 0
        for oid, days in st["offering_days"].items():
            o = self.offering_map.get(oid)
            if o is None or len(o.block_pattern) <= 1:
                continue
            if not self.hard_distinct_course_days and days:
                s4 += max(0, len(o.block_pattern) - len(days))
            ordered = sorted((d for d in days if d in day_index), key=day_index.get)
            for a, b in itertools.pairwise(ordered):
                if day_index[b] - day_index[a] == 1:
                    s4 += 1

        s5 = st["total_s5"]

        teacher_daily: dict[str, list[int]] = defaultdict(list)
        for (tid, _), slots in st["teacher_day_slots"].items():
            if slots:
                teacher_daily[tid].append(len(slots))
        s6 = 0
        for values in teacher_daily.values():
            if len(values) > 1:
                mean = sum(values) / len(values)
                s6 += int(sum(abs(v - mean) for v in values))
        if not self.hard_teacher_daily:
            for tid, values in teacher_daily.items():
                cap = min(self.max_daily, self.teachers[tid].max_daily_hours) if tid in self.teachers else self.max_daily
                for h in values:
                    if h > cap:
                        s6 += (h - cap) * 2

        s7 = st["s7"]
        s8 = 0
        if not self.hard_4day:
            for sid, days_used in st["sec_days"].items():
                sec = self.sections.get(sid)
                if sec and days_used > sec.target_days:
                    s8 += days_used - sec.target_days

        section_metrics = {
            sid: {
                "gaps": st["sec_gaps"].get(sid, 0),
                "days_used": st["sec_days"].get(sid, 0),
                "room_switches": st["sec_switches"].get(sid, 0),
            }
            for sid in self.sections
        }
        s9 = 0
        for members in self.fairness_groups:
            for metric in ("gaps", "days_used", "room_switches"):
                values = [section_metrics[m][metric] for m in members]
                s9 += max(values) - min(values)

        s11 = st["s11"]
        min_days = int(self.rules.get("min_days_per_section", 0))
        s15 = sum(max(0, min_days - count) for count in st["sec_days"].values() if count > 0)
        weekly_gap_target = max(0, int(self.rules.get("student_gap_target", 2)))
        weekly_gap_excess = sum(max(0, count - weekly_gap_target)
                                for count in st["sec_gaps"].values())
        components = {
            "s1_gap": s1 * w.get("s1_gap", 15),
            "s2_consecutive": s2 * w.get("s2_consecutive", 20),
            "s3_teacher_pref": s3 * w.get("s3_teacher_pref", 10),
            "s3_visiting_pref": s3_visiting * w.get("s3_visiting_pref", 500),
            "s4_course_spread": s4 * w.get("s4_course_spread", 8),
            "s5_room_switch": s5 * w.get("s5_room_switch", 8),
            "s6_teacher_balance": s6 * w.get("s6_teacher_balance", 12),
            "s7_last_slot_theory": s7 * w.get("s7_last_slot_theory", 6),
            "s8_extra_day": s8 * w.get("s8_extra_day", 40),
            "s9_fairness": s9 * w.get("s9_fairness", 25),
            "s11_room_fit": s11 * w.get("s11_room_fit", 2),
            "s12_gap_excess": gap_excess * w.get("s12_gap_excess", 120),
            "s13_fragmentation": fragmentation * w.get("s13_fragmentation", 60),
            "s14_room_stability": st["total_s14"] * w.get("s14_room_stability", 8),
            "s15_min_days": s15 * w.get("s15_min_days", 20),
            "s16_lunch": st["s16"] * w.get("s16_lunch", 40),
            "s17_teacher_idle": st["total_idle"] * w.get("s17_teacher_idle", 6),
            "s18_teacher_visits": self._visit_units(teacher_daily) * w.get("s18_teacher_visits", 10),
            "s19_early_start": self._early_cost(st["sec_early"]),
            "s20_weekly_gap_excess": weekly_gap_excess * w.get("s20_weekly_gap_excess", 300),
        }
        soft = sum(components.values())
        total = hard * w.get("hard", 100_000) + soft
        return EvalResult(total=total, hard=hard, soft=soft, components=components)

    def evaluate_moves(self, placements: dict[tuple[str, int], Placement], state: dict,
                       changes: list[tuple[tuple[str, int], Placement, Placement]]) -> EvalResult:
        """Score several simultaneous block moves without copying the schedule.

        Each change is ``(key, old_placement, new_placement)``. The state is
        restored exactly, so many candidate moves can share one baseline.
        """
        for key, old, new in changes:
            self._state_update(state, key, old, -1)
            self._state_update(state, key, new, +1)
        result = self._score_state(state, len(placements))
        for key, old, new in reversed(changes):
            self._state_update(state, key, new, -1)
            self._state_update(state, key, old, +1)
        return result

    def evaluate_move(self, placements: dict[tuple[str, int], Placement], state: dict,
                      key: tuple[str, int], old: Placement, new: Placement) -> EvalResult:
        """Score a one-block move."""
        return self.evaluate_moves(placements, state, [(key, old, new)])

    # ------------------------------------------------------------------
    def precheck(self) -> dict:
        empty = {k: len(v) for k, v in self.domains.items() if not v}
        block_count = len(self.blocks)
        domain_total = sum(len(v) for v in self.domains.values())
        teacher_hours: Counter[str] = Counter()
        for offering in self.p.offerings:
            teacher_hours[offering.teacher_id] += sum(offering.block_pattern)
        return {
            "blocks": block_count,
            "offerings": len(self.offering_blocks),
            "empty_domains": empty,
            "average_domain": round(domain_total / max(block_count, 1), 1),
            "min_domain": min((len(v) for v in self.domains.values()), default=0),
            "teacher_overload": [
                {"teacher": t.teacher_id, "hours": teacher_hours[t.teacher_id], "cap": t.max_weekly_hours}
                for t in self.p.teachers
                if teacher_hours[t.teacher_id] > t.max_weekly_hours
            ],
        }
