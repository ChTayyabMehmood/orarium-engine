"""Measure the official Fall 2026 timetable before and after Orarium.

The original workbook timetable is already feasible under the converted
dataset, so this script reports its student gaps and visiting-teacher wish
misses, then generates a new week with the same data. By default every class
taught by a visiting teacher is locked in its current place; unchecking that
protection shows the quality/protection trade-off.

Run from the repository root:

    python3 tools/benchmark_official_timetable.py --seconds 30
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter
from pathlib import Path

from orarium_engine.context import EngineContext
from orarium_engine.models import Placement, Schedule
from orarium_engine.search import SolveOptions, solve
from orarium_engine.studio_dataset import convert
from orarium_engine.verifier import verify_summary

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = ROOT / "datasets/official/bs-cs-it-fall-2026.json"
DEFAULT_SCHEDULE = ROOT / "datasets/official/bs-cs-it-fall-2026-original.json"


def placements_of(schedule: Schedule) -> dict[tuple[str, int], Placement]:
    return {(place.offering_id, place.block_index): place for place in schedule.placements}


def metrics(problem, schedule: Schedule) -> dict:
    ctx = EngineContext(problem)
    placed = placements_of(schedule)
    evaluation = ctx.evaluate(placed)
    verification = verify_summary(problem, schedule)
    target = int(problem.rules.get("student_gap_target", 2))
    weekly = evaluation.compactness.get("section_week_gaps", {})
    misses = Counter()
    for key, place in placed.items():
        block = ctx.block_map[key]
        teacher = ctx.teachers.get(block.teacher_id)
        if teacher is not None and teacher.role == "VFM":
            units = ctx._preference_units(block.teacher_id, place.day, place.slots,
                                          block.course_type)
            if units:
                misses[teacher.name] += units
    return {
        "status": "verified_feasible" if verification["hard_violations"] == 0 else "violations",
        "hard_violations": verification["hard_violations"],
        "by_type": verification["by_type"],
        "soft": evaluation.soft,
        "total_gaps": evaluation.compactness.get("total_gaps", 0),
        "weekly_gap_excess": evaluation.compactness.get("weekly_gap_excess", 0),
        "sections_over_target": sum(1 for n in weekly.values() if n > target),
        "max_section_gaps": max(weekly.values(), default=0),
        "visiting_wish_misses": sum(misses.values()),
        "visiting_teachers_with_misses": len(misses),
        "section_gaps": dict(sorted(weekly.items())),
        "components": {k: v for k, v in evaluation.components.items() if v},
    }


def first_feasible(report: dict) -> float | None:
    for attempt in report.get("attempts", []):
        note = attempt.get("cpsat")
        if note and note.get("first_feasible_sec") is not None:
            return round(note.get("build_sec", 0) + note["first_feasible_sec"], 3)
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--original", type=Path, default=DEFAULT_SCHEDULE)
    parser.add_argument("--seconds", type=float, default=30.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path,
                        default=DEFAULT_DATASET.with_name(DEFAULT_DATASET.stem + "-analysis.json"))
    parser.add_argument("--no-visiting-locks", action="store_true",
                        help="let visiting teachers' classes move (higher wish weight only)")
    args = parser.parse_args()

    raw = args.dataset.read_text(encoding="utf-8")
    data = json.loads(raw)
    problem = convert(data)
    original_data = json.loads(args.original.read_text(encoding="utf-8"))
    original = Schedule(problem.problem_id, [
        Placement(item["offeringId"], item["blockIndex"], item["day"], item["startSlot"],
                  item["slots"], item["roomId"], item["duration"])
        for item in original_data["sessions"]
    ])
    role = {teacher.teacher_id: teacher.role for teacher in problem.teachers}
    teacher_of = {offering.offering_id: offering.teacher_id for offering in problem.offerings}
    locked = {
        (item.offering_id, item.block_index): item
        for item in original.placements
        if role.get(teacher_of[item.offering_id]) == "VFM"
    }
    if args.no_visiting_locks:
        locked = {}

    started = time.perf_counter()
    result = solve(problem, SolveOptions(
        seed=args.seed, time_limit_sec=args.seconds, restarts=1, pattern_variants=1,
        use_sa=True, use_cpsat=True, locked=locked))
    elapsed = time.perf_counter() - started
    before = metrics(problem, original)
    after = metrics(problem, result.schedule)
    old = placements_of(original)
    new = placements_of(result.schedule)
    after.update({
        "generated_status": result.report["status"],
        "elapsed_sec": round(elapsed, 3),
        "algorithm": (result.schedule.solver or {}).get("algorithm"),
        "first_feasible_sec": first_feasible(result.report),
        "visiting_classes_locked": len(locked),
        "moved_blocks": sum(1 for key in old if key in new and old[key] != new[key]),
        "new_blocks": sum(1 for key in new if key not in old),
    })
    report = {
        "schema": "orarium.official.analysis.v1",
        "dataset": str(args.dataset.relative_to(ROOT)),
        "dataset_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "source": data.get("meta", {}).get("source"),
        "sections": len(problem.sections),
        "blocks": sum(len(offering.block_pattern) for offering in problem.offerings),
        "teachers": len(problem.teachers),
        "visiting_teachers": sum(teacher.role == "VFM" for teacher in problem.teachers),
        "options": {"seconds": args.seconds, "seed": args.seed,
                    "visiting_locks": not args.no_visiting_locks},
        "original": before,
        "optimized": after,
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}")
    for label, row in (("Original", before), ("Optimized", after)):
        print(f"{label:10s} hard={row['hard_violations']} soft={row['soft']} "
              f"gaps={row['total_gaps']} sections>target={row['sections_over_target']} "
              f"visiting_misses={row['visiting_wish_misses']}")
    print(f"Optimized in {after['elapsed_sec']} s ({after['algorithm']}); "
          f"first feasible {after['first_feasible_sec']}; moved {after['moved_blocks']}; "
          f"visiting classes locked {after['visiting_classes_locked']}")


if __name__ == "__main__":
    main()
