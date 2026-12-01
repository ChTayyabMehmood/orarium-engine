# ============================================================================
# ORARIUM ENGINE  ·  PHASE 18 / 20  ·  Command-line interface
# File: cli.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Expose import, solve, verify, baseline, benchmark, scenarios and export as stable commands.
#
# DESIGN NOTES
# - The CLI is the primary public contract for v0.1.0.
# - Each subcommand writes deterministic JSON artefacts to an output directory.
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
from .context import EngineContext
from .importer import ImportOptions, import_real_workbook
from .metrics import build_report
from .models import Problem, Schedule
from .scenarios import run_scenarios
from .search import SolveOptions, solve
from .synthetic import import_synthetic_problem
from .verifier import verify_summary


# --- PHASE 18 · def cmd_import: engine stage marker ---


def cmd_import(args) -> None:
    problem, report = import_real_workbook(
        args.excel, ImportOptions(include_semester_0=args.include_semester_0)
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    problem.save(out)
    report_path = out.with_suffix(".import_report.json")
    report_path.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    print(f"Imported {report.entries} entries -> {report.sections} sections, "
          f"{report.courses} courses, {report.teachers} teachers, "
          f"{len(problem.offerings)} offerings, {sum(len(o.block_pattern) for o in problem.offerings)} blocks")
    print(f"Wrote {out} and {report_path}")
    if report.warnings:
        print("Warnings:", report.warnings[:10])


# --- PHASE 18 · def cmd_import_synthetic: engine stage marker ---


def cmd_import_synthetic(args) -> None:
    problem = import_synthetic_problem(args.input)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    problem.save(out)
    print(f"Imported {len(problem.sections)} sections, {len(problem.courses)} courses, "
          f"{len(problem.teachers)} teachers, {len(problem.rooms)} rooms, "
          f"{len(problem.offerings)} offerings -> {out}")


# --- PHASE 18 · def cmd_solve: engine stage marker ---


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


# --- PHASE 18 · def cmd_verify: engine stage marker ---


def cmd_verify(args) -> None:
    problem = Problem.load(args.problem)
    schedule = Schedule.load(args.schedule)
    summary = verify_summary(problem, schedule)
    print(json.dumps(summary, indent=2))


# --- PHASE 18 · def cmd_baseline: engine stage marker ---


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


# --- PHASE 18 · def cmd_benchmark: engine stage marker ---


def cmd_benchmark(args) -> None:
    problem = Problem.load(args.problem)
    results = benchmark(problem, seconds_per_method=args.seconds, seed=args.seed)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    print(f"Wrote {out}")


# --- PHASE 18 · def cmd_scenarios: engine stage marker ---


def cmd_scenarios(args) -> None:
    problem = Problem.load(args.problem)
    results = run_scenarios(problem)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    print(f"Wrote {out}")


# --- PHASE 18 · def cmd_export: engine stage marker ---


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
            writer.writerows(rows)

    (outdir / "section_grids.json").write_text(
        json.dumps({sid: {d: dict(v) for d, v in days.items()} for sid, days in grids.items()},
                   indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Exported {len(by_section)} section timetables and section_grids.json to {outdir}")


# --- PHASE 18 · def cmd_run_real: engine stage marker ---


def cmd_run_real(args) -> None:
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    print("1/5 Importing workbook...")
    problem, import_report = import_real_workbook(
        args.excel, ImportOptions(include_semester_0=args.include_semester_0)
    )
    problem_path = outdir / "real_problem.json"
    problem.rules["gap_target_slots"] = args.gap_target
    problem.rules["hard_gap_cap"] = args.hard_gap_cap
    problem.save(problem_path)
    (outdir / "real_import_report.json").write_text(
        json.dumps(import_report.to_dict(), indent=2) + "\n", encoding="utf-8"
    )
    print(f"   {import_report.entries} entries, {len(problem.sections)} sections, "
          f"{len(problem.offerings)} offerings, {sum(len(o.block_pattern) for o in problem.offerings)} blocks")

    print("2/5 Building and verifying the current timetable baseline...")
    baseline = build_baseline_schedule(problem)
    baseline.save(outdir / "real_baseline.json")
    baseline_verify = verify_summary(problem, baseline)
    baseline_ctx = EngineContext(problem)
    baseline_eval = baseline_ctx.evaluate({(p.offering_id, p.block_index): p for p in baseline.placements})
    print(f"   baseline hard violations: {baseline_verify['hard_violations']} "
          f"{baseline_verify['by_type']}")

    print("3/5 Solving the weekly timetable...")
    options = SolveOptions(
        seed=args.seed,
        time_limit_sec=args.time,
        restarts=args.restarts,
        pattern_variants=args.variants,
        tabu_iterations=args.tabu,
        neighborhood=args.neighborhood,
        lns_iterations=args.lns,
        use_sa=args.sa,
        verbose=args.verbose,
    )
    start = time.perf_counter()
    result = solve(problem, options)
    runtime = time.perf_counter() - start

    print("4/5 Verifying independently...")
    verify = verify_summary(problem, result.schedule)
    print(f"   solution hard violations: {verify['hard_violations']} {verify['by_type']}")
    result.schedule.save(outdir / "real_schedule.json")

    print("5/5 Writing report...")
    report = build_report(
        problem, result.schedule, result.evaluation,
        baseline_verification=baseline_verify,
        baseline_evaluation=baseline_eval,
        baseline_schedule=baseline,
        runtime=runtime,
    )
    report["import"] = import_report.to_dict()
    report["solve_attempts"] = result.report.get("attempts")
    (outdir / "real_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(f"\nSolution: hard={result.evaluation.hard} soft={result.evaluation.soft} "
          f"4-day={report['four_day']['compliant']}/{report['four_day']['sections']} "
          f"runtime={runtime:.1f}s")
    print(f"Outputs in {outdir}")


# --- PHASE 18 · def main: engine stage marker ---


def main() -> None:
    parser = argparse.ArgumentParser(description="University timetable engine")
    sub = parser.add_subparsers(dest="command", required=True)

    p_import = sub.add_parser("import-real", help="Import the university Excel workbook")
    p_import.add_argument("--excel", default="Finalize Timetable Fall 2026.xlsx")
    p_import.add_argument("--out", default="engine_output/real_problem.json")
    p_import.add_argument("--include-semester-0", action="store_true")
    p_import.set_defaults(func=cmd_import)

    p_syn = sub.add_parser("import-synthetic", help="Import a synthetic dataset JSON")
    p_syn.add_argument("--input", default="dataset_1_constraints.json")
    p_syn.add_argument("--out", default="engine_output/synthetic_1_problem.json")
    p_syn.set_defaults(func=cmd_import_synthetic)

    p_solve = sub.add_parser("solve", help="Solve a canonical problem")
    p_solve.add_argument("--problem", default="engine_output/real_problem.json")
    p_solve.add_argument("--out", default="engine_output/real_schedule.json")
    p_solve.add_argument("--time", type=float, default=60.0)
    p_solve.add_argument("--seed", type=int, default=42)
    p_solve.add_argument("--restarts", type=int, default=1)
    p_solve.add_argument("--variants", type=int, default=1)
    p_solve.add_argument("--tabu", type=int, default=400)
    p_solve.add_argument("--neighborhood", type=int, default=10)
    p_solve.add_argument("--lns", type=int, default=20000)
    p_solve.add_argument("--gap-target", type=int, default=1, help="maximum acceptable idle gap in slots")
    p_solve.add_argument("--hard-gap-cap", action="store_true", help="treat gaps above target as hard violations")
    p_solve.add_argument("--sa", action="store_true")
    p_solve.add_argument("--verbose", action="store_true")
    p_solve.set_defaults(func=cmd_solve)

    p_verify = sub.add_parser("verify", help="Verify a schedule independently")
    p_verify.add_argument("--problem", default="engine_output/real_problem.json")
    p_verify.add_argument("--schedule", default="engine_output/real_schedule.json")
    p_verify.set_defaults(func=cmd_verify)

    p_base = sub.add_parser("baseline", help="Build and verify the current timetable")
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

    p_run = sub.add_parser("run-real", help="Import, baseline, solve, verify, report")
    p_run.add_argument("--excel", default="Finalize Timetable Fall 2026.xlsx")
    p_run.add_argument("--outdir", default="engine_output")
    p_run.add_argument("--time", type=float, default=60.0)
    p_run.add_argument("--seed", type=int, default=42)
    p_run.add_argument("--restarts", type=int, default=1)
    p_run.add_argument("--variants", type=int, default=1)
    p_run.add_argument("--tabu", type=int, default=400)
    p_run.add_argument("--neighborhood", type=int, default=10)
    p_run.add_argument("--lns", type=int, default=20000)
    p_run.add_argument("--gap-target", type=int, default=1, help="maximum acceptable idle gap in slots")
    p_run.add_argument("--hard-gap-cap", action="store_true", help="treat gaps above target as hard violations")
    p_run.add_argument("--sa", action="store_true")
    p_run.add_argument("--verbose", action="store_true")
    p_run.add_argument("--include-semester-0", action="store_true")
    p_run.set_defaults(func=cmd_run_real)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
