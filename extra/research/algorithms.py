"""Research-only GA and annealing over the production timetable domains.

Both algorithms use the same lexicographic (hard violations, soft penalty)
objective and a seeded, fixed evaluation budget. Results require independent
verification before they can be considered feasible.
"""
from __future__ import annotations

import math
import random
import time

from orarium_engine.context import EngineContext
from orarium_engine.models import Schedule
from orarium_engine.verifier import verify_summary


def _rank(score):
    return score.hard, score.soft


def compare_run(problem, method, seed=42, evaluations=500, population_size=12, mutation=0.08, initial_schedule=None):
    if method not in {'ga', 'sa'}:
        raise ValueError('method must be ga or sa')
    if evaluations < 2 or population_size < 2 or not 0 <= mutation <= 1:
        raise ValueError('invalid search parameters')
    start = time.perf_counter()
    ctx = EngineContext(problem)
    keys = sorted(ctx.block_map)
    if not keys or any(not ctx.domains[key] for key in keys):
        raise ValueError('Every required block must have a nonempty domain')
    rng = random.Random(seed)
    used = 0
    trace = []

    def evaluate(candidate):
        nonlocal used
        used += 1
        return ctx.evaluate(candidate)

    def random_candidate():
        return {key: rng.choice(ctx.domains[key]) for key in keys}

    if initial_schedule is None:
        initial = ctx.construct(seed=seed, max_restarts=10) or random_candidate()
    else:
        initial = {(p.offering_id, p.block_index): p for p in initial_schedule.placements}
    initial_score = evaluate(initial)
    best, best_score = dict(initial), initial_score
    trace.append({'evaluations': used, 'hard': best_score.hard, 'soft': best_score.soft})

    def update(candidate, score):
        nonlocal best, best_score
        if _rank(score) < _rank(best_score):
            best, best_score = dict(candidate), score
            trace.append({'evaluations': used, 'hard': score.hard, 'soft': score.soft})

    if method == 'ga':
        population = [(dict(initial), initial_score)]
        while len(population) < min(population_size, evaluations):
            # Seed the population near a complete construction. Fully random
            # chromosomes are usually dominated by clashes on real datasets,
            # leaving crossover with only one viable parent.
            candidate = dict(initial)
            key = rng.choice(keys)
            candidate[key] = rng.choice(ctx.domains[key])
            score = evaluate(candidate)
            population.append((candidate, score))
            update(candidate, score)
        while used < evaluations:
            def tournament():
                return min(rng.sample(population, min(3, len(population))), key=lambda x: _rank(x[1]))[0]
            a, b = tournament(), tournament()
            child = {key: (a[key] if rng.random() < .5 else b[key]) for key in keys}
            for key in keys:
                if rng.random() < mutation:
                    child[key] = rng.choice(ctx.domains[key])
            score = evaluate(child)
            update(child, score)
            # Try one repair of a clashing gene. The extra score consumes the
            # same objective-evaluation budget as every search proposal.
            clashes = sorted(score.clashing_keys)
            if score.hard and clashes and used < evaluations:
                repaired = dict(child)
                key = rng.choice(clashes)
                repaired[key] = a[key] if a[key] != child[key] else rng.choice(ctx.domains[key])
                repaired_score = evaluate(repaired)
                update(repaired, repaired_score)
                if _rank(repaired_score) < _rank(score):
                    child, score = repaired, repaired_score
            population.append((child, score))
            population.sort(key=lambda x: _rank(x[1]))
            population.pop()
    else:
        current, score = dict(initial), initial_score
        temperature = max(1.0, score.soft * .1)
        while used < evaluations:
            key = rng.choice(keys)
            candidate = dict(current)
            candidate[key] = rng.choice(ctx.domains[key])
            candidate_score = evaluate(candidate)
            update(candidate, candidate_score)
            delta = candidate_score.soft - score.soft
            if (candidate_score.hard < score.hard or
                (candidate_score.hard == score.hard and
                 (delta <= 0 or rng.random() < math.exp(-delta / max(temperature, .5))))):
                current, score = candidate, candidate_score
            temperature = max(.5, temperature * .997)

    schedule = Schedule(problem.problem_id, sorted(best.values(), key=lambda p: (p.offering_id, p.block_index)))
    verification = verify_summary(problem, schedule)
    return {'method': method, 'seed': seed, 'evaluations': used,
            'runtime_sec': time.perf_counter() - start,
            'hard': best_score.hard, 'soft': best_score.soft,
            'soft_breakdown': best_score.components,
            'verification': verification, 'convergence': trace,
            'schedule': schedule.to_dict()}
