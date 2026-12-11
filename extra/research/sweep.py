"""Run reproducible section-count and mutation-rate research sweeps."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from orarium_engine.models import Problem

from .compare import experiment


def sweep(problem, sizes, rates, runs=10, evaluations=100, seed=42, population_size=12):
    output = {'problem': problem.problem_id, 'runs': runs, 'evaluations': evaluations,
              'seed': seed, 'population_size': population_size, 'scaling': [], 'sensitivity': []}
    for size in sizes:
        if size < 1 or size > len(problem.sections):
            raise ValueError('section count outside the problem')
        subset = copy.deepcopy(problem)
        subset.sections = subset.sections[:size]
        ids = {s.section_id for s in subset.sections}
        # A shared allocation cannot be split without changing its meaning.
        subset.offerings = [o for o in subset.offerings if set(o.section_ids) <= ids]
        if not subset.offerings:
            raise ValueError(f'no complete allocations remain at size {size}')
        result = experiment(subset, runs, evaluations, seed, population_size)
        output['scaling'].append({'sections': size, 'offerings': len(subset.offerings),
            'blocks': sum(len(o.block_pattern) for o in subset.offerings), 'summary': result['summary']})
    for rate in rates:
        result = experiment(problem, runs, evaluations, seed, population_size, rate)
        output['sensitivity'].append({'mutation': rate, 'summary': result['summary']})
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('problem')
    parser.add_argument('--sizes', type=int, nargs='+', required=True)
    parser.add_argument('--rates', type=float, nargs='+', default=[0, .08, .3])
    parser.add_argument('--runs', type=int, default=10)
    parser.add_argument('--evaluations', type=int, default=100)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--population', type=int, default=12)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    result = sweep(Problem.load(args.problem), args.sizes, args.rates, args.runs,
                   args.evaluations, args.seed, args.population)
    Path(args.out).write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
