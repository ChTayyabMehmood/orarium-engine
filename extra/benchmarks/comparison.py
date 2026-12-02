# ============================================================================
# ORARIUM ENGINE  ·  PHASE 15 / 20  ·  Algorithm comparison harness
# File: benchmark.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Run greedy, SA, Tabu and the hybrid under an identical time budget for an honest comparison.
#
# DESIGN NOTES
# - Evidence for choosing the hybrid as the default strategy.
# - Same problem, same budget, same verifier - only the search method changes.
# ============================================================================

"""Algorithm comparison on the real problem: greedy, SA, Tabu, hybrid."""

from __future__ import annotations

import time
from collections import defaultdict

from orarium_engine.context import EngineContext
from orarium_engine.patterns import assign_patterns
from orarium_engine.search import SolveOptions, lns, simulated_annealing, tabu_search
from orarium_engine.verifier import verify_summary

# --- PHASE 15 · def _four_day: engine stage marker ---


def _four_day(problem, schedule) -> int:
    offering_map = {o.offering_id: o for o in problem.offerings}
    used: dict[str, set[str]] = defaultdict(set)
    for p in schedule.placements:
        for sid in offering_map[p.offering_id].section_ids:
            used[sid].add(p.day)
    return sum(1 for s in problem.sections if len(used.get(s.section_id, set())) <= s.target_days)


# --- PHASE 15 · def _metrics: engine stage marker ---


def _metrics(problem, schedule, evaluation, runtime: float) -> dict:
    verify = verify_summary(problem, schedule)
    return {
        "hard": evaluation.hard,
        "verified_hard": verify["hard_violations"],
        "soft": evaluation.soft,
        "total": evaluation.total,
        "four_day_compliant": _four_day(problem, schedule),
        "runtime_sec": round(runtime, 2),
    }


# --- PHASE 15 · def benchmark: engine stage marker ---


def benchmark(problem, seconds_per_method: float = 12.0, seed: int = 42) -> dict:
    assign_patterns(problem, seed=seed, variant=0)
    ctx = EngineContext(problem)
    initial = ctx.construct(seed=seed, max_restarts=10)
    if initial is None:
        raise RuntimeError("benchmark construction failed")
    base = ctx.evaluate(initial)

    options = SolveOptions(seed=seed, time_limit_sec=seconds_per_method,
                           tabu_iterations=100_000, neighborhood=10,
                           tabu_tenure=20, lns_iterations=10_000)

    results = {
        "greedy": _metrics(problem, _schedule(problem, initial), base, 0.0),
    }

    start = time.perf_counter()
    sa_placements, sa_eval, sa_stats = simulated_annealing(
        ctx, initial, options, deadline=start + seconds_per_method
    )
    results["sa"] = _metrics(problem, _schedule(problem, sa_placements), sa_eval,
                             time.perf_counter() - start)
    results["sa"]["iterations"] = sa_stats["iterations"]

    start = time.perf_counter()
    tabu_placements, tabu_eval, tabu_stats = tabu_search(
        ctx, initial, options, deadline=start + seconds_per_method
    )
    results["tabu"] = _metrics(problem, _schedule(problem, tabu_placements), tabu_eval,
                               time.perf_counter() - start)
    results["tabu"]["iterations"] = tabu_stats["iterations"]

    start = time.perf_counter()
    hybrid_tabu, _, hybrid_stats = tabu_search(
        ctx, initial, options,
        deadline=start + 0.35 * seconds_per_method,
    )
    hybrid_lns, hybrid_eval, lns_stats = lns(
        ctx, hybrid_tabu, options,
        deadline=start + seconds_per_method,
    )
    results["hybrid_tabu_lns"] = _metrics(
        problem, _schedule(problem, hybrid_lns), hybrid_eval,
        time.perf_counter() - start,
    )
    results["hybrid_tabu_lns"]["tabu_iterations"] = hybrid_stats["iterations"]
    results["hybrid_tabu_lns"]["lns_iterations"] = lns_stats["iterations"]

    return {
        "problem": problem.problem_id,
        "seconds_per_method": seconds_per_method,
        "seed": seed,
        "methods": results,
        "recommendation": _recommend(results),
    }


# --- PHASE 15 · def _schedule: engine stage marker ---


def _schedule(problem, placements):
    from orarium_engine.models import Schedule
    return Schedule(
        problem_id=problem.problem_id,
        placements=sorted(placements.values(), key=lambda p: (p.offering_id, p.block_index)),
    )


# --- PHASE 15 · def _recommend: engine stage marker ---


def _recommend(results: dict) -> str:
    feasible = {k: v for k, v in results.items() if v["hard"] == 0}
    if not feasible:
        return "No method reached zero hard violations."
    best = min(feasible.items(), key=lambda kv: (kv[1]["soft"], kv[1]["runtime_sec"]))
    return (
        f"{best[0]} gives the best feasible soft score "
        f"({best[1]['soft']}) at {best[1]['runtime_sec']}s in this run."
    )
