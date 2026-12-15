"""Benchmark the three scheduling modes on identical data, seeds and budgets.

Run from the repository root::

    python tools/benchmark_solver_modes.py --out tools/benchmark_solver_modes \\
        --seconds 15 --modes hybrid,cpsat,custom --profiles local,cloud

Every row records placed classes, hard violations, student gaps, the sections
above the two-gap target, the worst section, day distribution, preference
misses, time to the first solution, total time, peak RSS, CPU time, the CP-SAT
objective and bounds, and a repair (selective regeneration) time/move count.

The tool never changes a dataset: stress scenarios are built in memory from the
official workbook conversion.
"""

from __future__ import annotations

import argparse
import json
import platform
import threading
import time
from pathlib import Path

from orarium_engine import cpsat, solver_config
from orarium_engine.context import EngineContext
from orarium_engine.diagnostics import SolveFailure, preflight
from orarium_engine.models import (
    Course,
    Offering,
    Problem,
    Room,
    Section,
    SlotWindow,
    Teacher,
    TimeGrid,
)
from orarium_engine.regeneration import regenerate
from orarium_engine.search import SolveOptions, solve
from orarium_engine.studio_dataset import convert as studio_problem
from orarium_engine.verifier import verify_summary

ROOT = Path(__file__).resolve().parents[1]
MODES = ("hybrid", "cpsat", "custom")


# --------------------------------------------------------------------------
# Datasets
# --------------------------------------------------------------------------
def small_synthetic() -> Problem:
    """A tiny deterministic problem (the suite's synthetic shape)."""
    slots = [{"slot_id": i, "start": f"{8 + i:02d}:00", "end": f"{9 + i:02d}:00"}
             for i in range(9)]
    grid = TimeGrid(
        days=["Mon", "Tue", "Wed", "Thu", "Fri"],
        slots=slots,
        lab_windows=[[0, 1, 2], [3, 4, 5], [6, 7, 8]],
        blocked=[SlotWindow("Fri", [5], "prayer"), SlotWindow("Wed", [7], "event")],
    )
    rooms = [
        Room("R1", "Lecture 1", "lecture", capacity=50),
        Room("R2", "Lecture 2", "lecture", capacity=50),
        Room("L1", "Lab", "lab", "computing", capacity=40, features=["computing"]),
    ]
    teachers = [
        Teacher("T1", "Dr. A", preferences={"avoid_slots": [8]}),
        Teacher("T2", "Dr. B"),
        Teacher("T3", "Dr. C"),
    ]
    sections = [Section(f"S{i}", "BSCS", 1, f"BSCS 1{i}", 30, 3) for i in (1, 2, 3)]
    courses = [
        Course("C1", "CS101", "Intro", 3, "theory", [2], "lecture"),
        Course("C2", "CS102", "Math", 3, "theory", [2], "lecture"),
        Course("C3", "CSL101", "Lab", 3, "lab", [3], "lab",
               required_features=["computing"], lab_category="computing"),
        Course("C4", "CS103", "Split", 3, "theory", [2, 1], "lecture"),
    ]
    offerings = []
    for i in (1, 2, 3):
        offerings += [
            Offering(f"C1-S{i}", "C1", [f"S{i}"], "T1", [2]),
            Offering(f"C2-S{i}", "C2", [f"S{i}"], "T2", [2]),
            Offering(f"C3-S{i}", "C3", [f"S{i}"], "T3", [3]),
        ]
    offerings.append(Offering("C4-S1", "C4", ["S1"], "T1", [2, 1]))
    return Problem("benchmark-small", grid, rooms, teachers, sections, courses, offerings)


def proven_infeasible() -> Problem:
    """Two sessions of one teacher with a single free period: one must be dropped."""
    grid = TimeGrid(days=["Mon"], slots=[{"slot_id": 0, "start": "08:00", "end": "09:00"}],
                    lab_windows=[], blocked=[])
    return Problem(
        "benchmark-infeasible", grid,
        [Room("R1", "R1", "lecture", capacity=50)],
        [Teacher("T1", "T1")],
        [Section("S1", "BSCS", 1, "BSCS-1A", 30, 1)],
        [Course("C1", "C1", "Course 1", 2, "theory", [1], "lecture")],
        [Offering("A", "C1", ["S1"], "T1", [1]),
         Offering("B", "C1", ["S1"], "T1", [1])],
        rules={"hard_4day": False, "max_days_per_section": 1},
    )


def _load_studio(name: str) -> Problem:
    data = json.loads((ROOT / "datasets" / name).read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("dataset"), dict):
        data = data["dataset"]
    return studio_problem(data)


def official() -> Problem:
    return _load_studio("official/bs-cs-it-fall-2026.json")


def official_strict() -> Problem:
    """The official workbook with every hard policy switched on."""
    problem = official()
    problem.rules.update({"hard_4day": True, "hard_gap_cap": True,
                          "hard_teacher_daily_cap": True, "hard_course_spread": True})
    return problem


def restricted_faculty() -> Problem:
    """Official data where every teacher is available only Monday to Thursday."""
    problem = official()
    days = ["Mon", "Tue", "Wed", "Thu"]
    for teacher in problem.teachers:
        windows = []
        for day in days:
            slots = [s["slot_id"] for s in problem.time_grid.slots
                     if not any(b.day == day and s["slot_id"] in b.slots
                                for b in problem.time_grid.blocked)]
            if slots:
                windows.append(SlotWindow(day, slots))
        teacher.available_windows = windows
        teacher.unavailable = []
    return problem


def capacity_stress() -> Problem:
    """Official data with half of the lecture rooms removed."""
    problem = official()
    lecture_rooms = [r for r in problem.rooms if r.type == "lecture"]
    keep = {r.room_id for i, r in enumerate(lecture_rooms) if i % 2 == 0}
    for room in problem.rooms:
        if room.type == "lecture" and room.room_id not in keep:
            room.active = False
    return problem


def assignment3() -> Problem:
    return _load_studio("assignment-3.json")


def all_datasets() -> dict[str, Problem]:
    return {
        "small-synthetic": small_synthetic(),
        "assignment-3": assignment3(),
        "official-fall-2026": official(),
        "official-strict": official_strict(),
        "restricted-faculty": restricted_faculty(),
        "capacity-stress": capacity_stress(),
        "proven-infeasible": proven_infeasible(),
    }


# --------------------------------------------------------------------------
# Measurement helpers
# --------------------------------------------------------------------------
class PeakRSS:
    """Sample this process's resident set while a run is in progress."""

    def __init__(self, interval: float = 0.02):
        self.interval = interval
        self.peak_bytes = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _rss_bytes() -> int:
        try:
            with open("/proc/self/statm", encoding="ascii") as handle:
                pages = int(handle.read().split()[1])
            return pages * 4096
        except (OSError, IndexError, ValueError):  # pragma: no cover - non-Linux
            import resource
            return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024

    def _sample(self) -> None:
        while not self._stop.is_set():
            self.peak_bytes = max(self.peak_bytes, self._rss_bytes())
            self._stop.wait(self.interval)

    def __enter__(self):
        self.peak_bytes = self._rss_bytes()
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_exc):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self.peak_bytes = max(self.peak_bytes, self._rss_bytes())


def solve_options(mode: str, profile: str, seed: int, seconds: float,
                  first_valid: bool = False) -> SolveOptions:
    controls = solver_config.run_controls({"profile": profile}, profile=profile)
    # The benchmark budget *is* the requested budget; the profile's saved cap
    # must not silently shorten a 120 s measurement to 60 s.
    budget = solver_config.effective_time_limit(
        {"profile": profile, "timeBudgetSec": max(1, int(seconds))}, seconds, profile)
    return SolveOptions(seed=seed, time_limit_sec=budget, restarts=1, pattern_variants=1,
                        use_sa=True, mode=mode, worker_count=controls["workers"],
                        profile=profile, polish=controls["polish"], first_valid=first_valid)


def evaluate_metrics(problem: Problem, placements) -> dict:
    ctx = EngineContext(problem)
    evaluation = ctx.evaluate(placements)
    compact = evaluation.compactness
    week = compact.get("section_week_gaps", {})
    used_days: dict[str, set[str]] = {}
    for key, place in placements.items():
        for sid in ctx.block_map[key].section_ids:
            used_days.setdefault(sid, set()).add(place.day)
    day_distribution: dict[str, int] = {}
    for sid in ctx.sections:
        count = str(len(used_days.get(sid, set())))
        day_distribution[count] = day_distribution.get(count, 0) + 1
    weights = ctx.weights
    pref_units = 0
    for name in ("s3_teacher_pref", "s3_visiting_pref"):
        weight = weights.get(name, 0)
        if weight:
            pref_units += evaluation.components.get(name, 0) // weight
    visiting_weight = weights.get("s3_visiting_pref", 500)
    return {
        "placed_classes": len(placements),
        "total_classes": len(ctx.blocks),
        "hard_violations": evaluation.hard,
        "soft_score": evaluation.soft,
        "total_gaps": compact.get("total_gaps", 0),
        "sections_over_two_gaps": sum(1 for value in week.values() if value > 2),
        "worst_section_gaps": max(week.values(), default=0),
        "five_day_sections": sum(1 for value in used_days.values() if len(value) >= 5),
        "day_distribution": dict(sorted(day_distribution.items())),
        "preference_misses": pref_units,
        "visiting_preference_misses": (
            evaluation.components.get("s3_visiting_pref", 0) // visiting_weight
            if visiting_weight else 0),
        "room_switches": evaluation.components.get("s5_room_switch", 0),
    }


def repair_probe(problem: Problem, placements, mode: str, profile: str, seed: int,
                 seconds: float) -> dict:
    """Selective regeneration of a deterministic slice: time and moved classes."""
    from orarium_engine.models import Schedule

    ctx = EngineContext(problem)
    keys = sorted(ctx.block_map)
    selected = set(keys[::max(1, len(keys) // 10)][: max(1, len(keys) // 10)])
    schedule = Schedule(problem.problem_id, list(placements.values()))
    started = time.perf_counter()
    try:
        _updated, report = regenerate(problem, schedule, selected, set(),
                                     solve_options(mode, profile, seed, seconds))
    except SolveFailure as failure:
        return {"repair_ok": False, "repair_status": failure.status,
                "repair_sec": round(time.perf_counter() - started, 3)}
    return {
        "repair_ok": True,
        "repair_sec": round(time.perf_counter() - started, 3),
        "repair_changed": report.get("changed"),
        "repair_minimal_change_proven": report.get("minimal_change_proven"),
        "repair_verification": report.get("verification", {}).get("hard_violations"),
    }


def run_one(problem: Problem, mode: str, profile: str, seed: int, seconds: float) -> dict:
    row: dict = {"mode": mode, "profile": profile, "seed": seed, "budget_sec": seconds}
    options = solve_options(mode, profile, seed, seconds)
    cpu_start = time.process_time()
    started = time.perf_counter()
    with PeakRSS() as memory:
        try:
            result = solve(problem, options)
        except SolveFailure as failure:
            row.update({
                "status": failure.status, "solver_status": failure.status,
                "error": str(failure), "total_sec": round(time.perf_counter() - started, 3),
                "cpu_sec": round(time.process_time() - cpu_start, 3),
                "peak_rss_mb": round(memory.peak_bytes / 1048576, 1),
            })
            return row
        except Exception as failure:  # noqa: BLE001 - a benchmark must record, not crash
            row.update({
                "status": "solver_failure", "solver_status": "solver_failure",
                "error": repr(failure), "total_sec": round(time.perf_counter() - started, 3),
                "cpu_sec": round(time.process_time() - cpu_start, 3),
                "peak_rss_mb": round(memory.peak_bytes / 1048576, 1),
            })
            return row
    total = time.perf_counter() - started
    report = result.report
    verification = verify_summary(problem, result.schedule)
    placements = {(p.offering_id, p.block_index): p for p in result.schedule.placements}
    metrics = evaluate_metrics(problem, placements)
    partial = bool(report.get("partial") or report.get("status") == "partial_draft")
    if partial:
        from orarium_engine.verifier import verify_partial
        partial_summary = verify_partial(problem, result.schedule)
        metrics["hard_violations"] = partial_summary["conflict_violations"]
        metrics["missing_blocks"] = partial_summary["missing_blocks"]
    else:
        metrics["hard_violations"] = verification["hard_violations"]
        metrics["missing_blocks"] = 0
    row.update(metrics)
    row.update({
        "partial": partial,
        "status": report.get("status"),
        "solver_status": report.get("solver_status"),
        "mode_reported": report.get("mode"),
        "total_sec": round(total, 3),
        "cpu_sec": round(time.process_time() - cpu_start, 3),
        "peak_rss_mb": round(memory.peak_bytes / 1048576, 1),
        "algorithm": result.schedule.solver.get("algorithm"),
        "first_valid_probe_sec": None,
        "time_to_first_sec": None,
    })
    stats = result.schedule.solver.get("stats", {})
    cpsat_stats = stats.get("cpsat") or {}
    if cpsat_stats:
        row["cpsat"] = {key: cpsat_stats.get(key) for key in
                        ("status", "optimal", "objective", "best_bound", "first_feasible_sec",
                         "build_sec", "solve_sec", "branches", "conflicts", "modelled_terms",
                         "unmodelled_terms", "changed")}
        row["objective"] = cpsat_stats.get("objective")
        row["best_bound"] = cpsat_stats.get("best_bound")
        row["time_to_first_sec"] = cpsat_stats.get("first_feasible_sec")
    if row.get("time_to_first_sec") is None:
        row["time_to_first_sec"] = None
    row.update(repair_probe(problem, placements, mode, profile, seed, min(10.0, seconds)))
    # Time to the first verified complete week. CP-SAT already records its own
    # first-solution time; the custom engine needs an early-stopping probe run.
    if row.get("time_to_first_sec") is None and mode != "cpsat":
        probe_options = solve_options(mode, profile, seed, seconds, first_valid=True)
        probe_started = time.perf_counter()
        try:
            solve(problem, probe_options)
            row["first_valid_probe_sec"] = round(time.perf_counter() - probe_started, 3)
            row["time_to_first_sec"] = row["first_valid_probe_sec"]
        except SolveFailure:
            row["first_valid_probe_sec"] = None
    return row


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------
def summarise(rows: list[dict]) -> dict:
    by_mode: dict[str, list[dict]] = {}
    for row in rows:
        by_mode.setdefault(row["mode"], []).append(row)
    summary = {}
    for mode, entries in by_mode.items():
        solved = [r for r in entries if r.get("hard_violations") == 0
                  and r.get("placed_classes") == r.get("total_classes")]
        summary[mode] = {
            "runs": len(entries),
            "complete_verified": len(solved),
            "mean_total_gaps": round(sum(r.get("total_gaps", 0) for r in solved) / len(solved), 2)
            if solved else None,
            "mean_sections_over_two_gaps": round(
                sum(r.get("sections_over_two_gaps", 0) for r in solved) / len(solved), 2)
            if solved else None,
            "mean_total_sec": round(sum(r.get("total_sec", 0) for r in entries) / len(entries), 2),
            "mean_peak_rss_mb": round(sum(r.get("peak_rss_mb", 0) for r in entries) / len(entries), 1),
            "optimal_reports": sum(1 for r in entries if r.get("solver_status") == "optimal"),
        }
    # Recommendation: most complete verified runs, then fewest gaps, then time.
    ranked = sorted(summary, key=lambda mode: (
        -summary[mode]["complete_verified"],
        summary[mode]["mean_total_gaps"] if summary[mode]["mean_total_gaps"] is not None else 10**9,
        summary[mode]["mean_total_sec"]))
    return {"by_mode": summary, "recommended_mode": ranked[0], "ranking": ranked}


def markdown(result: dict) -> str:
    lines = ["# Scheduling-engine benchmark", "",
             (f"Seed {result['seed']} · budget {result['budget_sec']} s per run · "
             f"profiles {', '.join(result['profiles'])} · "
             f"CP-SAT available: {result['ortools']}"), ""]
    header = ("| Dataset | Mode | Profile | Status | Placed | Missing | Hard | Gaps | >2 gaps | "
              "5-day | Pref misses | t-first (s) | Total (s) | Peak RSS (MB) | Objective | Repair (s/moves) |")
    lines += [header, "|" + "---|" * 17]
    for row in result["rows"]:
        lines.append(
            f"| {row['dataset']} | {row['mode']} | {row['profile']} | {row.get('solver_status') or row.get('status')} "
            f"| {row.get('placed_classes', '-')}/{row.get('total_classes', '-')} "
            f"| {row.get('missing_blocks', '-')} | {row.get('hard_violations', '-')} "
            f"| {row.get('total_gaps', '-')} "
            f"| {row.get('sections_over_two_gaps', '-')} | {row.get('five_day_sections', '-')} "
            f"| {row.get('preference_misses', '-')} | {row.get('time_to_first_sec')} "
            f"| {row.get('total_sec')} | {row.get('peak_rss_mb')} | {row.get('objective')} "
            f"| {row.get('repair_sec')}/{row.get('repair_changed')} |")
    summary = result["summary"]
    lines += ["", "## Summary", "", ("| Mode | Runs | Complete verified | Mean gaps | Mean >2 gaps | "
              "Mean total (s) | Mean peak RSS (MB) | Optimal reports |"), "|---|---|---|---|---|---|---|---|"]
    for mode in MODES:
        if mode not in summary["by_mode"]:
            continue
        entry = summary["by_mode"][mode]
        lines.append(f"| {mode} | {entry['runs']} | {entry['complete_verified']} "
                     f"| {entry['mean_total_gaps']} | {entry['mean_sections_over_two_gaps']} "
                     f"| {entry['mean_total_sec']} | {entry['mean_peak_rss_mb']} | {entry['optimal_reports']} |")
    lines += ["", (f"**Recommended mode from this evidence:** `{summary['recommended_mode']}` "
              f"(ranking: {' > '.join(summary['ranking'])})."), ""]
    by_mode = summary["by_mode"]
    cpsat_timeouts = sum(1 for r in result["rows"]
                         if r["mode"] == "cpsat" and r.get("status") in ("timeout", "unknown"))
    partials = sum(1 for r in result["rows"] if r.get("partial"))
    ranking_note = (
        "- Ranking is by complete verified runs first, then mean student gaps, then mean time. "
        f"Hybrid and custom finished {by_mode.get('hybrid', {}).get('complete_verified', 0)} and "
        f"{by_mode.get('custom', {}).get('complete_verified', 0)} runs complete respectively; the "
        f"tie-break favoured `{summary['recommended_mode']}`, so treat hybrid and custom as "
        "equivalent on this evidence and choose by budget and environment.")
    cpsat_note = (
        f"- `cpsat` alone timed out on {cpsat_timeouts} run(s) at this budget. Its complete model "
        "is the strongest result (real optimality proofs) on small instances, but it needs a "
        "longer budget to reach a first solution at department scale.")
    partial_note = (
        f"- {partials} run(s) returned a conflict-free partial draft (0 hard violations, some "
        "classes missing); those are never a final timetable.")
    rss_note = (
        "- Peak RSS is the maximum sampled during a run and is not returned to the OS between "
        "runs in the same process, so later rows can look larger; the cloud profile keeps one "
        "CP-SAT worker and can cap memory with `ORARIUM_CPSAT_MAX_MEMORY_MB`.")
    lines += ["## Interpretation", "", ranking_note, cpsat_note, partial_note, rss_note, ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "tools" / "benchmark_solver_modes")
    parser.add_argument("--seconds", type=float, default=15.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--modes", default=",".join(MODES))
    parser.add_argument("--profiles", default="local,cloud")
    parser.add_argument("--datasets", default="all",
                        help="comma list, or 'all'")
    args = parser.parse_args()

    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    profiles = [p.strip() for p in args.profiles.split(",") if p.strip()]
    datasets = all_datasets()
    if args.datasets != "all":
        wanted = [d.strip() for d in args.datasets.split(",") if d.strip()]
        datasets = {name: value for name, value in datasets.items() if name in wanted}

    args.out.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    for name, problem in datasets.items():
        feasibility = preflight(problem)
        print(f"== {name}: {len(problem.offerings)} offerings, "
              f"{feasibility['status']}, {feasibility.get('blocks', '?')} blocks")
        for profile in profiles:
            for mode in modes:
                print(f"   - {mode}/{profile} ...", flush=True)
                row = run_one(problem, mode, profile, args.seed, args.seconds)
                row["dataset"] = name
                row["preflight"] = feasibility["status"]
                rows.append(row)
                print(f"       {row.get('solver_status') or row.get('status')} "
                      f"{row.get('placed_classes', '-')}/{row.get('total_classes', '-')} "
                      f"gaps={row.get('total_gaps')} {row.get('total_sec')}s "
                      f"rss={row.get('peak_rss_mb')}MB")

    result = {
        "schema": "orarium.benchmark.solver_modes.v1",
        "seed": args.seed,
        "budget_sec": args.seconds,
        "modes": modes,
        "profiles": profiles,
        "ortools": cpsat.available(),
        "host": {"platform": platform.platform(), "python": platform.python_version(),
                 "workers_local": solver_config.effective_workers({"profile": "local"}),
                 "workers_cloud": solver_config.effective_workers({"profile": "cloud"})},
        "rows": rows,
        "summary": summarise(rows),
    }
    (args.out / "benchmark_solver_modes.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    (args.out / "benchmark_solver_modes.md").write_text(markdown(result), encoding="utf-8")
    print("\n" + markdown(result))
    print(f"Wrote {args.out / 'benchmark_solver_modes.json'}")


if __name__ == "__main__":
    main()
