# ============================================================================
# ORARIUM ENGINE  ·  Command-line interface
# ----------------------------------------------------------------------------
# JSON in, JSON out. The CLI accepts a canonical Problem JSON, solves it,
# verifies it independently, and writes deterministic JSON artefacts.
# ============================================================================

"""Command-line interface for the timetable engine."""

from __future__ import annotations

import argparse
import csv
import json
import time
from collections import defaultdict
from pathlib import Path

from .baseline import build_baseline_schedule
from .benchmark import benchmark
from .metrics import build_report
from .models import Problem, Schedule
from .scenarios import run_scenarios
from .search import SolveOptions, solve
from .synthetic import import_synthetic_problem
from .verifier import verify_summary


def cmd_import_synthetic(args) -> None:
    problem = import_synthetic_problem(args.input)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    problem.save(out)
    print(f"Imported {len(problem.sections)} sections, {len(problem.courses)} courses, "
          f"{len(problem.teachers)} teachers, {len(problem.rooms)} rooms, "
          f"{len(problem.offerings)} offerings -> {out}")


def cmd_solve(args) -> None:
    problem = Problem.load(args.problem)
    problem.rules["gap_target_slots"] = args.gap_target
    problem.rules["hard_gap_cap"] = args.hard_gap_cap
    options = SolveOptions(
        seed=args.seed,
        time_limit_sec=args.time,
        restarts=args.restarts,
        pattern_variants=args.variants,
        tabu_iterations=args.tabu,
        neighborhood=args.neighborhood,
        lns_iterations=args.lns,
        construct_restarts=args.construct_restarts,
        use_sa=args.sa,
        verbose=args.verbose,
    )
    start = time.perf_counter()
    result = solve(problem, options)
    runtime = time.perf_counter() - start
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    result.schedule.save(out)
    report = build_report(problem, result.schedule, result.evaluation, runtime=runtime)
    report_path = out.with_suffix(".report.json")
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Solved {result.schedule.problem_id}: hard={result.evaluation.hard} "
          f"soft={result.evaluation.soft} runtime={runtime:.1f}s")
    print(f"Wrote {out} and {report_path}")


def cmd_verify(args) -> None:
    problem = Problem.load(args.problem)
    schedule = Schedule.load(args.schedule)
    print(json.dumps(verify_summary(problem, schedule), indent=2))


def cmd_baseline(args) -> None:
    problem = Problem.load(args.problem)
    schedule = build_baseline_schedule(problem)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    schedule.save(out)
    summary = verify_summary(problem, schedule)
    print(f"Baseline hard violations: {summary['hard_violations']}")
    print(json.dumps(summary["by_type"], indent=2))
    print(f"Wrote {out}")


def cmd_benchmark(args) -> None:
    problem = Problem.load(args.problem)
    results = benchmark(problem, seconds_per_method=args.seconds, seed=args.seed)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    print(f"Wrote {out}")


def cmd_scenarios(args) -> None:
    problem = Problem.load(args.problem)
    results = run_scenarios(problem)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    print(f"Wrote {out}")


def cmd_export(args) -> None:
    problem = Problem.load(args.problem)
    schedule = Schedule.load(args.schedule)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    offering_map = {o.offering_id: o for o in problem.offerings}
    course_map = problem.course_map
    sections = {s.section_id: s for s in problem.sections}
    slots = {s["slot_id"]: s for s in problem.time_grid.slots}

    by_section = defaultdict(list)
    grids = defaultdict(lambda: defaultdict(dict))
    for p in schedule.placements:
        offering = offering_map[p.offering_id]
        course = course_map[offering.course_id]
        start = slots[p.slots[0]]["start"]
        end = slots[p.slots[-1]]["end"]
        for sid in offering.section_ids:
            row = {
                "section": sections[sid].label,
                "day": p.day,
                "slots": f"{p.slots[0]}-{p.slots[-1]}",
                "start": start,
                "end": end,
                "course": course.code,
                "title": course.title,
                "teacher": offering.teacher_id,
                "room": p.room_id or "ONLINE",
                "type": course.course_type,
            }
            by_section[sid].append(row)
            for s in p.slots:
                grids[sid][p.day][s] = {
                    "course": course.code, "title": course.title,
                    "teacher": offering.teacher_id,
                    "room": p.room_id or "ONLINE",
                }

    for sid, rows in by_section.items():
        rows.sort(key=lambda r: (problem.time_grid.days.index(r["day"]), int(r["slots"].split("-")[0])))
        path = outdir / f"{sections[sid].label.replace(' ', '_')}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows({key: "'" + value if isinstance(value, str)
                              and value.lstrip().startswith(("=", "+", "-", "@")) else value
                              for key, value in row.items()} for row in rows)

    (outdir / "section_grids.json").write_text(
        json.dumps({sid: {d: dict(v) for d, v in days.items()} for sid, days in grids.items()},
                   indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Exported {len(by_section)} section timetables and section_grids.json to {outdir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="University timetable engine (JSON in, JSON out)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_syn = sub.add_parser("import-synthetic", help="Import a synthetic dataset JSON")
    p_syn.add_argument("--input", default="dataset_1_constraints.json")
    p_syn.add_argument("--out", default="engine_output/synthetic_1_problem.json")
    p_syn.set_defaults(func=cmd_import_synthetic)

    p_solve = sub.add_parser("solve", help="Solve a canonical problem JSON")
    p_solve.add_argument("--problem", default="engine_output/real_problem.json")
    p_solve.add_argument("--out", default="engine_output/real_schedule.json")
    p_solve.add_argument("--time", type=float, default=60.0)
    p_solve.add_argument("--seed", type=int, default=42)
    p_solve.add_argument("--restarts", type=int, default=1)
    p_solve.add_argument("--variants", type=int, default=1)
    p_solve.add_argument("--tabu", type=int, default=400)
    p_solve.add_argument("--neighborhood", type=int, default=10)
    p_solve.add_argument("--lns", type=int, default=20000)
    p_solve.add_argument("--construct-restarts", type=int, default=10)
    p_solve.add_argument("--gap-target", type=int, default=1, help="maximum acceptable idle gap in slots")
    p_solve.add_argument("--hard-gap-cap", action="store_true", help="treat gaps above target as hard violations")
    p_solve.add_argument("--sa", action="store_true")
    p_solve.add_argument("--verbose", action="store_true")
    p_solve.set_defaults(func=cmd_solve)

    p_verify = sub.add_parser("verify", help="Verify a schedule independently")
    p_verify.add_argument("--problem", default="engine_output/real_problem.json")
    p_verify.add_argument("--schedule", default="engine_output/real_schedule.json")
    p_verify.set_defaults(func=cmd_verify)

    p_base = sub.add_parser("baseline", help="Build and verify a baseline schedule")
    p_base.add_argument("--problem", default="engine_output/real_problem.json")
    p_base.add_argument("--out", default="engine_output/real_baseline.json")
    p_base.set_defaults(func=cmd_baseline)

    p_export = sub.add_parser("export", help="Export per-section CSV timetables and grids")
    p_export.add_argument("--problem", default="engine_output/real_problem.json")
    p_export.add_argument("--schedule", default="engine_output/real_schedule.json")
    p_export.add_argument("--outdir", default="engine_output/export")
    p_export.set_defaults(func=cmd_export)

    p_bench = sub.add_parser("benchmark", help="Compare greedy, SA, Tabu, and hybrid")
    p_bench.add_argument("--problem", default="engine_output/real_problem.json")
    p_bench.add_argument("--out", default="engine_output/algorithm_comparison.json")
    p_bench.add_argument("--seconds", type=float, default=12.0)
    p_bench.add_argument("--seed", type=int, default=42)
    p_bench.set_defaults(func=cmd_benchmark)

    p_scen = sub.add_parser("scenarios", help="Run room/section/teacher change scenarios")
    p_scen.add_argument("--problem", default="engine_output/real_problem.json")
    p_scen.add_argument("--out", default="engine_output/scenarios.json")
    p_scen.set_defaults(func=cmd_scenarios)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
