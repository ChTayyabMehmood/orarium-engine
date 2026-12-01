# ============================================================================
# ORARIUM ENGINE  ·  PHASE 16 / 20  ·  Baseline importer
# File: baseline.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Model the current manual timetable so improvements can be measured against reality.
#
# DESIGN NOTES
# - A solver without a baseline cannot claim improvement.
# - Baseline violations are reported by the same verifier as generated schedules.
# ============================================================================

"""Build the current (source) timetable as a baseline schedule."""

from __future__ import annotations

from .models import Placement, Problem, Schedule


# --- PHASE 16 · def build_baseline_schedule: engine stage marker ---


def build_baseline_schedule(problem: Problem) -> Schedule:
    placements: list[Placement] = []
    for offering in problem.offerings:
        # Match source blocks to the canonical pattern order: [2,1] means the
        # 2-hour block is index 0 and the 1-hour block is index 1.
        source = sorted(
            offering.original_placements[: len(offering.block_pattern)],
            key=lambda p: -p["duration"],
        )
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
