"""Benchmark the custom-only, CP-SAT-only and hybrid solvers on the same
datasets, budgets and seeds. Outputs a JSON report and a printed summary.

Run from the repository root:

    python3 -m extra.research.hybrid_benchmark --out results.json

Default conditions: the new synthetic department (22 sections, 239 blocks)
and the Assignment 3 benchmark (23 sections, 258 blocks), budgets 10/30 s,
seeds 42-47, three modes. Add ``--budgets 60 120`` or ``--seeds 42 43 ...``
for a fuller matrix. Each run is wall-clock bounded, so a full matrix takes a
while; use the same machine and report the host with the JSON.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from orarium_engine import cpsat
from orarium_engine.context import EngineContext
from orarium_engine.search import SolveOptions, solve
from orarium_engine.studio_dataset import convert
from orarium_engine.verifier import verify_summary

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


def load_dataset(name: str):
    if name == "synthetic-22":
        raw = json.loads((ROOT / "extra/datasets/orarium-synthetic-dataset.json").read_text(encoding="utf-8"))
        return convert({"timeGrid": DEFAULT_GRID, **raw})
    if name == "assignment-3":
        raw = json.loads((ROOT / "extra/datasets/assignment-3.json").read_text(encoding="utf-8"))
        return convert(raw["dataset"])
    if name == "studio-27":
        raw = json.loads((ROOT / "extra/datasets/sample-27-sections.json").read_text(encoding="utf-8"))
        return convert(raw)
    raise ValueError(f"unknown dataset {name!r}")


def run_custom(problem, seed, budget):
    start = time.perf_counter()
    try:
        result = solve(problem, SolveOptions(
            seed=seed, time_limit_sec=budget, restarts=1, pattern_variants=1,
            use_sa=True, use_cpsat=False))
        elapsed = time.perf_counter() - start
        return {
            "feasible": result.report["status"] == "verified_feasible",
            "hard": result.report["evaluation"]["hard"],
            "soft": result.report["evaluation"]["soft"],
            "elapsed": elapsed,
            "algorithm": result.schedule.solver["algorithm"],
        }
    except Exception as exc:  # noqa: BLE001 - benchmark reports every failure mode
        elapsed = time.perf_counter() - start
        return {"feasible": False, "hard": None, "soft": None, "elapsed": elapsed,
                "error": f"{type(exc).__name__}: {exc}"}


def run_hybrid(problem, seed, budget):
    start = time.perf_counter()
    try:
        result = solve(problem, SolveOptions(
            seed=seed, time_limit_sec=budget, restarts=1, pattern_variants=1,
            use_sa=True, use_cpsat=True))
        elapsed = time.perf_counter() - start
        cpsat_note = next((a.get("cpsat", {}) for a in result.report["attempts"] if "cpsat" in a), {})
        if cpsat_note.get("first_feasible_sec") is not None:
            first = cpsat_note.get("build_sec", 0) + cpsat_note["first_feasible_sec"]
        elif cpsat_note:
            first = cpsat_note.get("build_sec", 0) + cpsat_note.get("solve_sec", 0)
        else:
            first = None
        return {
            "feasible": result.report["status"] == "verified_feasible",
            "status": result.report["status"],
            "partial": bool(result.report.get("partial")),
            "coverage": result.report.get("coverage"),
            "hard": result.report["evaluation"]["hard"],
            "soft": result.report["evaluation"]["soft"],
            "elapsed": elapsed,
            "first_feasible": first,
            "algorithm": result.schedule.solver["algorithm"],
        }
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - start
        return {"feasible": False, "hard": None, "soft": None, "elapsed": elapsed,
                "error": f"{type(exc).__name__}: {exc}"}


def run_cpsat_only(problem, seed, budget):
    start = time.perf_counter()
    try:
        ctx = EngineContext(problem)
        result = cpsat.solve_feasibility(ctx, budget, seed=seed)
        elapsed = time.perf_counter() - start
        if result.status in (cpsat.FEASIBLE, cpsat.OPTIMAL):
            evaluation = ctx.evaluate(result.placements)
            summary = verify_summary(problem, _schedule_of(ctx, result.placements))
            return {
                "feasible": evaluation.hard == 0 and summary["hard_violations"] == 0,
                "hard": evaluation.hard, "soft": evaluation.soft, "elapsed": elapsed,
                "first_feasible": (result.build_seconds + result.first_feasible_sec
                                   if result.first_feasible_sec is not None
                                   else result.build_seconds + result.solve_seconds),
                "status": result.status,
            }
        return {"feasible": False, "hard": None, "soft": None, "elapsed": elapsed,
                "status": result.status}
    except Exception as exc:  # noqa: BLE001
        return {"feasible": False, "hard": None, "soft": None,
                "elapsed": time.perf_counter() - start, "error": f"{type(exc).__name__}: {exc}"}


def _schedule_of(ctx, placements):
    from orarium_engine.models import Schedule
    return Schedule(ctx.p.problem_id, sorted(placements.values(), key=lambda p: (p.offering_id, p.block_index)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "extra/research/results/hybrid-benchmark.json")
    parser.add_argument("--datasets", nargs="+", default=["synthetic-22", "assignment-3", "studio-27"])
    parser.add_argument("--budgets", nargs="+", type=float, default=[10.0, 30.0])
    parser.add_argument("--seeds", nargs="+", type=int, default=list(range(42, 48)))
    parser.add_argument("--modes", nargs="+", default=["custom", "cpsat", "hybrid"])
    args = parser.parse_args()

    if not cpsat.available():
        parser.error('The CP-SAT extra is required: pip install -e ".[solver]"')

    results = {"host": {"platform": platform.platform(), "python": platform.python_version(),
                        "ortools": cpsat.available()}, "runs": []}
    for dataset_name in args.datasets:
        problem = load_dataset(dataset_name)
        results["runs"].append({"dataset": dataset_name,
                                "sections": len(problem.sections),
                                "blocks": sum(len(o.block_pattern) for o in problem.offerings),
                                "conditions": []})
        for budget in args.budgets:
            for seed in args.seeds:
                row = {"dataset": dataset_name, "budget": budget, "seed": seed}
                for mode in args.modes:
                    if mode == "custom":
                        outcome = run_custom(problem, seed, budget)
                    elif mode == "hybrid":
                        outcome = run_hybrid(problem, seed, budget)
                    else:
                        outcome = run_cpsat_only(problem, seed, budget)
                    row[mode] = outcome
                    results["runs"][-1]["conditions"].append(row)
                    print(f"{dataset_name} budget={budget:g}s seed={seed} {mode:8s} -> "
                          f"{'OK' if outcome.get('feasible') else 'FAIL'} "
                          f"hard={outcome.get('hard')} soft={outcome.get('soft')} "
                          f"elapsed={outcome.get('elapsed', 0):.1f}s", flush=True)
    results["out_dir"] = str(args.out.parent)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote {args.out}")


if __name__ == "__main__":
    main()
