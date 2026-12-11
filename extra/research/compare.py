"""Run repeatable GA/SA experiments on a canonical departmental problem.

Example: python -m extra.research.compare problem.json --runs 10 --evaluations 500 --out results.json
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from orarium_engine.models import Problem, Schedule
from orarium_engine.verifier import verify_summary

from .algorithms import compare_run


def experiment(problem, runs=10, evaluations=500, seed=42, population_size=12, mutation=0.08, initial_schedule=None):
    if runs < 1:
        raise ValueError('runs must be positive')
    if initial_schedule is not None and verify_summary(problem, initial_schedule)["hard_violations"]:
        raise ValueError('A common starting timetable must pass independent verification.')
    results = [compare_run(problem, method, seed + run, evaluations, population_size, mutation, initial_schedule)
               for run in range(runs) for method in ('ga', 'sa')]
    summary = {}
    for method in ('ga', 'sa'):
        rows = [row for row in results if row['method'] == method]
        summary[method] = {
            'runs': len(rows),
            'verified_feasible': sum(row['verification']['hard_violations'] == 0 for row in rows),
            **{name: {'mean': statistics.mean(row[name] for row in rows),
                      'stdev': statistics.stdev(row[name] for row in rows) if len(rows) > 1 else 0}
               for name in ('hard', 'soft', 'runtime_sec')},
        }
    return {'problem': problem.problem_id, 'parameters': {'runs': runs, 'evaluations': evaluations,
            'seed': seed, 'population_size': population_size, 'mutation': mutation,
            'initial': 'verified timetable' if initial_schedule is not None else 'seeded construction'},
            'summary': summary, 'runs': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('problem', help='Canonical Problem JSON')
    parser.add_argument('--runs', type=int, default=10)
    parser.add_argument('--evaluations', type=int, default=500)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--population', type=int, default=12)
    parser.add_argument('--mutation', type=float, default=.08)
    parser.add_argument('--initial-schedule', type=Path, help='Optional verified timetable shared by every run.')
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    initial = Schedule.from_dict(json.loads(args.initial_schedule.read_text(encoding='utf-8'))) if args.initial_schedule else None
    result = experiment(Problem.load(args.problem), args.runs, args.evaluations, args.seed, args.population, args.mutation, initial)
    Path(args.out).write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(json.dumps(result['summary'], indent=2))


if __name__ == '__main__':
    main()
