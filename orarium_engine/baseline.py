"""Build the current (source) timetable as a baseline schedule."""

from __future__ import annotations

from .models import Placement, Problem, Schedule


def build_baseline_schedule(problem: Problem) -> Schedule:
    placements: list[Placement] = []
    for offering in problem.offerings:
        # original_placements already follow the offering's declared block
        # pattern. Preserve that order: sorting by duration changes [1, 2] into
        # [2, 1] and makes a valid existing timetable fail verification.
        source = offering.original_placements[: len(offering.block_pattern)]
        for idx, p in enumerate(source):
            room = p.get("room_id")
            if room == "ONLINE":
                room = None
            placements.append(Placement(
                offering_id=offering.offering_id,
                block_index=idx,
                day=p["day"],
                start_slot=p["start_slot"],
                slots=list(p["slots"]),
                room_id=room,
                duration=p["duration"],
            ))
    return Schedule(
        problem_id=problem.problem_id,
        placements=sorted(placements, key=lambda p: (p.offering_id, p.block_index)),
        solver={"algorithm": "baseline-current-timetable"},
    )
