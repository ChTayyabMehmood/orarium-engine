"""Reproduce Assignment 3 experiments and an independently verified baseline."""

from __future__ import annotations

import argparse
import copy
import json
import platform
import random
from collections import Counter
from pathlib import Path

from orarium_engine.context import EngineContext
from orarium_engine.models import Schedule
from orarium_engine.search import SolveOptions, solve
from orarium_engine.studio_dataset import convert
from orarium_engine.verifier import verify_summary

from .compare import experiment

ROOT = Path(__file__).resolve().parents[2]


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def section_subset(problem, count):
    """Interleave programs, retaining an allocation only when all sections fit."""
    groups = {}
    for section in problem.sections:
        groups.setdefault(section.program, []).append(section)
    ordered = [group[i] for i in range(max(map(len, groups.values())))
               for group in groups.values() if i < len(group)]
    subset = copy.deepcopy(problem)
    ids = {section.section_id for section in ordered[:count]}
    subset.sections = [s for s in subset.sections if s.section_id in ids]
    subset.offerings = [o for o in subset.offerings if set(o.section_ids) <= ids]
    return subset


def measure(problem, evaluations, mutation=.08, initial=None):
    result = experiment(problem, runs=10, evaluations=evaluations, seed=42, population_size=12,
                        mutation=mutation, initial_schedule=initial)
    for method in ("ga", "sa"):
        rows = [row for row in result["runs"] if row["method"] == method]
        counts = Counter()
        for row in rows:
            counts.update(row["verification"]["by_type"])
            del row["schedule"]
            del row["verification"]["violations"]
        result["summary"][method]["verifier_findings"] = dict(counts.most_common())
    result["size"] = {"sections": len(problem.sections), "allocations": len(problem.offerings),
                      "blocks": sum(len(o.block_pattern) for o in problem.offerings)}
    result["host"] = {"platform": platform.platform(), "python": platform.python_version()}
    return result


def perturb_baseline(problem, schedule):
    """Build a weaker, still verified starting timetable for the improvement test."""
    rng = random.Random(241)
    ctx = EngineContext(problem)
    placements = {(p.offering_id, p.block_index): p for p in schedule.placements}
    keys = sorted(placements)
    state = ctx.build_state(placements)
    score = ctx.evaluate(placements)
    for _ in range(2400):
        key = rng.choice(keys)
        old = placements[key]
        candidate = rng.choice(ctx.domains[key])
        changed = ctx.evaluate_move(placements, state, key, old, candidate)
        if changed.hard == 0 and changed.soft > score.soft:
            placements[key] = candidate
            ctx._state_update(state, key, old, -1)
            ctx._state_update(state, key, candidate, 1)
            score = changed
    alternative = Schedule(problem.problem_id, [placements[key] for key in keys])
    if verify_summary(problem, alternative)["hard_violations"]:
        raise RuntimeError("Perturbation broke a hard rule.")
    return alternative


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--phase", choices=("baseline", "cold", "warm", "improve", "all"), default="all")
    parser.add_argument("--evaluations", type=int, default=300)
    parser.add_argument("--improvement-evaluations", type=int, default=500)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    dataset_path = ROOT / "extra" / "datasets" / "assignment-3.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))["dataset"]
    problem = convert(dataset)
    problem.save(args.out / "problem.json")
    if args.phase in ("baseline", "all"):
        result = solve(problem, SolveOptions(seed=42, time_limit_sec=90, restarts=1,
                                             pattern_variants=1, use_sa=True))
        verification = verify_summary(problem, result.schedule)
        if verification["hard_violations"]:
            raise RuntimeError("The baseline failed independent verification.")
        write_json(args.out / "baseline-schedule.json", result.schedule.to_dict())
        ctx = EngineContext(problem)
        counts = [len(ctx.domains[b.key]) for b in ctx.blocks]
        write_json(args.out / "baseline-report.json", {**result.report, "domain_sizes": counts})
    if args.phase in ("cold", "all"):
        for size in (8, 15, len(problem.sections)):
            print(f"Cold start · {size} sections", flush=True)
            report = measure(section_subset(problem, size), args.evaluations)
            write_json(args.out / f"cold-{size}.json", report)
    if args.phase in ("warm", "improve", "all"):
        initial = Schedule.from_dict(json.loads((args.out / "baseline-schedule.json").read_text(encoding="utf-8")))
    if args.phase in ("warm", "all"):
        for rate in (0, .08, .30):
            print(f"Common feasible starting point · mutation {rate:.2f}", flush=True)
            report = measure(problem, args.evaluations, rate, initial)
            write_json(args.out / f"warm-{rate:.2f}.json", report)
    if args.phase in ("improve", "all"):
        print("Common feasible starting point · lower initial quality", flush=True)
        alternative = perturb_baseline(problem, initial)
        write_json(args.out / "perturbed-schedule.json", alternative.to_dict())
        write_json(args.out / "improve.json", measure(problem, args.improvement_evaluations, initial=alternative))


if __name__ == "__main__":
    main()
