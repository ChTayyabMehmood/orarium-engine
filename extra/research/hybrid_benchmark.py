"""Benchmark the custom-only, CP-SAT-only and hybrid solvers on the same
datasets, budgets and seeds. Outputs a JSON report and a printed summary.

Run from the repository root:

    python3 -m extra.research.hybrid_benchmark --out results.json

Default conditions: the synthetic department (22 sections, 239 blocks), the
Assignment 3 benchmark (23 sections, 258 blocks) and the 27-section Studio
workload (299 blocks), budgets 10/30 s, seeds 42-47, three modes. Every run is
wall-clock bounded, so the full matrix takes a while; report the ``host``,
``commit`` and dataset hashes from the JSON with any comparison.

Each outcome records feasibility, independent-verifier findings, soft score,
total wall time, process CPU time, peak RSS, time-to-first-feasible and
coverage. A per-dataset repair trial then sends the busiest teacher home for a
day and re-places their classes, recording repair wall time and the number of
moved classes for each mode that reached a complete timetable.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

try:  # Linux/macOS only; Windows has no resource module.
    import resource
except ImportError:  # pragma: no cover - benchmark runs on POSIX in CI
    resource = None  # type: ignore[assignment]

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from orarium_engine import cpsat
from orarium_engine.context import EngineContext
from orarium_engine.models import Schedule, SlotWindow
from orarium_engine.regeneration import regenerate
from orarium_engine.search import SolveOptions, solve
from orarium_engine.studio_dataset import convert
from orarium_engine.verifier import verify_partial, verify_summary

ROOT = Path(__file__).resolve().parents[2]

DEFAULT_GRID = {
    "days": ["Mon", "Tue", "Wed", "Thu", "Fri"],
    "slots": [{"slot_id": i, "start": s, "end": e} for i, (s, e) in enumerate(zip(
        ["08:30", "09:30", "10:30", "11:30", "12:30", "13:30", "14:30", "15:30", "16:30"],
        ["09:30", "10:30", "11:30", "12:30", "13:30", "14:30", "15:30", "16:30", "17:30"],
    ))],
    "labWindows": [[0, 1, 2], [3, 4, 5], [6, 7, 8]],
    "blocked": [],
}

DATASETS = {
    "synthetic-22": ROOT / "extra/datasets/orarium-synthetic-dataset.json",
    "assignment-3": ROOT / "extra/datasets/assignment-3.json",
    "studio-27": ROOT / "extra/datasets/sample-27-sections.json",
}


def load_dataset(name: str):
    raw = json.loads(DATASETS[name].read_text(encoding="utf-8"))
    if name == "synthetic-22":
        return convert({"timeGrid": DEFAULT_GRID, **raw})
    if name == "assignment-3":
        return convert(raw["dataset"])
    return convert(raw)


def git_commit() -> dict:
    def run(*args: str) -> str | None:
        try:
            return subprocess.check_output(["git", *args], cwd=ROOT, text=True,
                                           stderr=subprocess.DEVNULL).strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    return {"commit": run("rev-parse", "HEAD"), "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
            "dirty": bool(run("status", "--porcelain"))}


def _peak_rss_mb() -> float:
    if resource is None:
        return 0.0
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(value / (1024 * 1024) if sys.platform == "darwin" else value / 1024, 1)


def _verification(problem, schedule, partial: bool) -> dict:
    if partial:
        summary = verify_partial(problem, schedule)
        counts: dict[str, int] = {}
        for finding in summary["conflicts"]:
            counts[finding["type"]] = counts.get(finding["type"], 0) + 1
        return {"hard": summary["conflict_violations"], "by_type": counts,
                "missing_blocks": summary["missing_blocks"]}
    summary = verify_summary(problem, schedule)
    return {"hard": summary["hard_violations"], "by_type": summary["by_type"],
            "missing_blocks": 0}


def _coverage(report: dict, schedule: Schedule, total_blocks: int) -> dict:
    placed = len(schedule.placements)
    report_coverage = report.get("coverage") or {}
    return {
        "placed_blocks": report_coverage.get("placed_blocks", placed),
        "total_blocks": report_coverage.get("total_blocks", total_blocks),
        "ratio": round(placed / total_blocks, 4) if total_blocks else 1.0,
        "optimal": report_coverage.get("optimal"),
        "complete_problem_infeasible": bool(report.get("proven_infeasible")
                                             or report_coverage.get("complete_problem_infeasible")),
    }


def _solve_outcome(problem, result, started: float, cpu_started: float,
                   first_feasible: float | None = None) -> tuple[dict, Schedule]:
    report = result.report
    schedule = result.schedule
    partial = bool(report.get("partial"))
    total_blocks = sum(len(o.block_pattern) for o in problem.offerings)
    verification = _verification(problem, schedule, partial)
    return {
        "feasible": report["status"] == "verified_feasible" and verification["hard"] == 0,
        "status": report["status"],
        "partial": partial,
        "hard": verification["hard"],
        "evaluation_hard": report["evaluation"]["hard"],
        "soft": report["evaluation"]["soft"],
        "elapsed": round(time.perf_counter() - started, 3),
        "cpu_seconds": round(time.process_time() - cpu_started, 3),
        "peak_rss_mb": _peak_rss_mb(),
        "first_feasible": round(first_feasible, 3) if first_feasible is not None else None,
        "verification": verification,
        "coverage": _coverage(report, schedule, total_blocks),
        "algorithm": (schedule.solver or {}).get("algorithm"),
    }, schedule


def _first_feasible_custom(problem, seed: int, budget: float) -> float | None:
    """Construction-to-first-verified-feasible probe for the custom search.

    ``first_valid`` stops Tabu and LNS as soon as the independent verifier
    accepts a candidate, so the elapsed time is an upper bound on the custom
    engine's time-to-first (it includes the construction attempt that found it).
    """
    started = time.perf_counter()
    try:
        result = solve(problem, SolveOptions(
            seed=seed, time_limit_sec=budget, restarts=1, pattern_variants=1,
            use_sa=False, use_cpsat=False, first_valid=True))
    except Exception:  # noqa: BLE001 - probe only, the quality run reports failures
        return None
    return time.perf_counter() - started if result.report["status"] == "verified_feasible" else None


def run_custom(problem, seed, budget):
    started = time.perf_counter()
    cpu_started = time.process_time()
    try:
        result = solve(problem, SolveOptions(
            seed=seed, time_limit_sec=budget, restarts=1, pattern_variants=1,
            use_sa=True, use_cpsat=False))
        outcome, schedule = _solve_outcome(problem, result, started, cpu_started)
        if outcome["feasible"]:
            outcome["first_feasible"] = _first_feasible_custom(problem, seed, budget)
        return outcome, schedule
    except Exception as exc:  # noqa: BLE001 - benchmark reports every failure mode
        return {"feasible": False, "hard": None, "soft": None,
                "elapsed": round(time.perf_counter() - started, 3),
                "cpu_seconds": round(time.process_time() - cpu_started, 3),
                "peak_rss_mb": _peak_rss_mb(),
                "error": f"{type(exc).__name__}: {exc}"}, None


def run_hybrid(problem, seed, budget):
    started = time.perf_counter()
    cpu_started = time.process_time()
    try:
        result = solve(problem, SolveOptions(
            seed=seed, time_limit_sec=budget, restarts=1, pattern_variants=1,
            use_sa=True, use_cpsat=True))
        cpsat_note = next((a.get("cpsat", {}) for a in result.report["attempts"] if "cpsat" in a), {})
        if cpsat_note.get("first_feasible_sec") is not None:
            first = cpsat_note.get("build_sec", 0) + cpsat_note["first_feasible_sec"]
        elif cpsat_note:
            first = cpsat_note.get("build_sec", 0) + cpsat_note.get("solve_sec", 0)
        else:
            first = None
        outcome, schedule = _solve_outcome(problem, result, started, cpu_started, first)
        return outcome, schedule
    except Exception as exc:  # noqa: BLE001
        return {"feasible": False, "hard": None, "soft": None,
                "elapsed": round(time.perf_counter() - started, 3),
                "cpu_seconds": round(time.process_time() - cpu_started, 3),
                "peak_rss_mb": _peak_rss_mb(),
                "error": f"{type(exc).__name__}: {exc}"}, None


def run_cpsat_only(problem, seed, budget):
    started = time.perf_counter()
    cpu_started = time.process_time()
    try:
        ctx = EngineContext(problem)
        result = cpsat.solve_feasibility(ctx, budget, seed=seed)
        elapsed = time.perf_counter() - started
        if result.status in (cpsat.FEASIBLE, cpsat.OPTIMAL):
            schedule = Schedule(problem.problem_id, sorted(
                result.placements.values(), key=lambda p: (p.offering_id, p.block_index)))
            evaluation = ctx.evaluate(result.placements)
            verification = verify_summary(problem, schedule)
            first = (result.build_seconds + result.first_feasible_sec
                     if result.first_feasible_sec is not None
                     else result.build_seconds + result.solve_seconds)
            return {
                "feasible": evaluation.hard == 0 and verification["hard_violations"] == 0,
                "status": result.status,
                "partial": False,
                "hard": evaluation.hard, "soft": evaluation.soft,
                "elapsed": round(elapsed, 3),
                "cpu_seconds": round(time.process_time() - cpu_started, 3),
                "peak_rss_mb": _peak_rss_mb(),
                "first_feasible": round(first, 3),
                "verification": {"hard": verification["hard_violations"],
                                 "by_type": verification["by_type"], "missing_blocks": 0},
                "coverage": {"placed_blocks": len(result.placements),
                             "total_blocks": len(ctx.block_map),
                             "ratio": round(len(result.placements) / len(ctx.block_map), 4),
                             "optimal": result.status == cpsat.OPTIMAL,
                             "complete_problem_infeasible": result.complete_problem_infeasible},
                "algorithm": "cpsat", "model_seconds": round(result.build_seconds, 3),
            }, schedule
        return {"feasible": False, "hard": None, "soft": None,
                "elapsed": round(elapsed, 3),
                "cpu_seconds": round(time.process_time() - cpu_started, 3),
                "peak_rss_mb": _peak_rss_mb(),
                "status": result.status, "partial": False}, None
    except Exception as exc:  # noqa: BLE001
        return {"feasible": False, "hard": None, "soft": None,
                "elapsed": round(time.perf_counter() - started, 3),
                "cpu_seconds": round(time.process_time() - cpu_started, 3),
                "peak_rss_mb": _peak_rss_mb(),
                "error": f"{type(exc).__name__}: {exc}"}, None


def repair_trial(problem, schedule: Schedule, seed: int, budget: float) -> dict:
    """Send one teacher home for a day and re-place their classes.

    Mirrors the Studio's absence workflow: the teacher's whole day becomes
    unavailable, their classes that day are selected, and every other class is
    protected. If the narrow scope is blocked by protected classes, the trial
    widens once to every class of the affected sections (the Studio's "search
    more widely" path) instead of silently moving unrelated classes.
    """
    if not schedule.placements:
        return {"error": "no placements to disturb"}
    offerings = {offering.offering_id: offering for offering in problem.offerings}
    loads: dict[tuple[str, str], list[tuple[str, int]]] = {}
    for place in schedule.placements:
        block = offerings.get(place.offering_id)
        if block is None:
            continue
        loads.setdefault((block.teacher_id, place.day), []).append(
            (place.offering_id, place.block_index))
    if not loads:
        return {"error": "no teacher placement found"}
    (teacher_id, day), narrow = max(
        sorted(loads.items()), key=lambda item: len(item[1]))
    if len(narrow) < 2:
        return {"error": "no teacher has two classes on one day"}
    absent = copy.deepcopy(problem)
    teacher = next(t for t in absent.teachers if t.teacher_id == teacher_id)
    teacher.unavailable = [*teacher.unavailable, SlotWindow(day, sorted(absent.time_grid.slot_ids))]

    started = time.perf_counter()
    cpu_started = time.process_time()
    attempts: list[dict] = []
    narrow_keys = set(narrow)
    selected = narrow_keys
    wide = narrow_keys
    sections = {sid for oid, _ in narrow_keys for sid in offerings[oid].section_ids}
    wide = {(place.offering_id, place.block_index) for place in schedule.placements
            if set(offerings[place.offering_id].section_ids) & sections}
    for attempt_no, keys in enumerate((narrow_keys, wide)):
        if attempt_no and keys <= narrow_keys:
            break
        remaining = budget - (time.perf_counter() - started)
        if remaining < 1.0:
            break
        seconds = remaining if attempt_no else max(1.0, 0.4 * budget)
        attempt_started = time.perf_counter()
        try:
            _, report = regenerate(
                absent, schedule, set(keys), set(),
                SolveOptions(seed=seed, time_limit_sec=seconds, restarts=1,
                             pattern_variants=1, use_sa=True))
        except Exception as exc:  # noqa: BLE001 - try the wider scope next
            attempts.append({"selected": len(keys), "ok": False,
                             "elapsed": round(time.perf_counter() - attempt_started, 3),
                             "error": f"{type(exc).__name__}: {exc}"})
            if attempt_no:
                break
            selected = wide
            continue
        attempts.append({"selected": len(keys), "ok": True,
                         "moved": report["changed"],
                         "elapsed": round(time.perf_counter() - attempt_started, 3)})
        return {
            "absence": {"teacher": teacher_id, "day": day},
            "selected": len(keys),
            "narrow_selected": len(narrow_keys),
            "widened": bool(attempt_no),
            "moved": report["changed"],
            "added": report["added"],
            "elapsed": round(time.perf_counter() - started, 3),
            "cpu_seconds": round(time.process_time() - cpu_started, 3),
            "peak_rss_mb": _peak_rss_mb(),
            "verified": report["verification"]["hard_violations"] == 0,
            "minimal_change_proven": report["minimal_change_proven"],
            "attempts": attempts,
        }
    return {"absence": {"teacher": teacher_id, "day": day},
            "selected": len(selected),
            "narrow_selected": len(narrow_keys),
            "widened": selected is wide,
            "elapsed": round(time.perf_counter() - started, 3),
            "cpu_seconds": round(time.process_time() - cpu_started, 3),
            "peak_rss_mb": _peak_rss_mb(),
            "attempts": attempts,
            "error": attempts[-1]["error"] if attempts else "no attempt made"}


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path,
                        default=ROOT / "extra/research/results/hybrid-benchmark.json")
    parser.add_argument("--datasets", nargs="+", default=list(DATASETS),
                        choices=list(DATASETS))
    parser.add_argument("--budgets", nargs="+", type=float, default=[10.0, 30.0])
    parser.add_argument("--seeds", nargs="+", type=int, default=list(range(42, 48)))
    parser.add_argument("--modes", nargs="+", default=["custom", "cpsat", "hybrid"],
                        choices=["custom", "cpsat", "hybrid"])
    parser.add_argument("--repair-budget", type=float, default=20.0)
    parser.add_argument("--skip-repair", action="store_true",
                        help="omit the closure-repair trial")
    args = parser.parse_args()

    if not cpsat.available():
        parser.error('The CP-SAT extra is required: pip install -e ".[solver]"')

    runners = {"custom": run_custom, "cpsat": run_cpsat_only, "hybrid": run_hybrid}
    results = {
        "host": {"platform": platform.platform(), "python": platform.python_version(),
                 "ortools": cpsat.available()},
        "git": git_commit(),
        "options": {"datasets": args.datasets, "budgets": args.budgets,
                    "seeds": args.seeds, "modes": args.modes,
                    "repair_budget": args.repair_budget},
        "runs": [],
    }
    for dataset_name in args.datasets:
        problem = load_dataset(dataset_name)
        dataset_bytes = DATASETS[dataset_name].read_bytes()
        problem_bytes = json.dumps(problem.to_dict(), sort_keys=True).encode("utf-8")
        blocks = sum(len(o.block_pattern) for o in problem.offerings)
        entry = {
            "dataset": dataset_name,
            "sections": len(problem.sections),
            "blocks": blocks,
            "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
            "problem_sha256": hashlib.sha256(problem_bytes).hexdigest(),
            "conditions": [], "repair": {},
        }
        schedules: dict[tuple[float, int, str], Schedule] = {}
        for budget in args.budgets:
            for seed in args.seeds:
                row = {"dataset": dataset_name, "budget": budget, "seed": seed}
                for mode in args.modes:
                    outcome, schedule = runners[mode](problem, seed, budget)
                    row[mode] = outcome
                    if schedule is not None and outcome.get("feasible"):
                        schedules[(budget, seed, mode)] = schedule
                    print(f"{dataset_name} budget={budget:g}s seed={seed} {mode:8s} -> "
                          f"{'OK' if outcome.get('feasible') else outcome.get('status', 'FAIL')} "
                          f"hard={outcome.get('hard')} soft={outcome.get('soft')} "
                          f"elapsed={outcome.get('elapsed', 0):.1f}s "
                          f"cpu={outcome.get('cpu_seconds', 0):.1f}s "
                          f"first={outcome.get('first_feasible')}", flush=True)
                entry["conditions"].append(row)
        if not args.skip_repair:
            for mode in args.modes:
                candidates = [(budget, seed) for (budget, seed, m), schedule in schedules.items()
                              if m == mode and budget == max(args.budgets)]
                if not candidates:
                    entry["repair"][mode] = {"error": "no complete timetable at the largest budget"}
                    continue
                budget, seed = min(candidates)
                print(f"{dataset_name} repair {mode:8s} from {budget:g}s seed={seed} ...", flush=True)
                entry["repair"][mode] = repair_trial(
                    problem, schedules[(budget, seed, mode)], seed, args.repair_budget)
                print(f"{dataset_name} repair {mode:8s} -> "
                      f"{entry['repair'][mode].get('moved')} moved, "
                      f"{entry['repair'][mode].get('elapsed', 0):.1f}s", flush=True)
        results["runs"].append(entry)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote {args.out}")


if __name__ == "__main__":
    main()
