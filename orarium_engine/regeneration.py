"""Regenerate selected blocks while preserving all other placements."""

import random
import time

from .context import EngineContext
from .models import Problem, Schedule
from .search import SolveOptions, _schedule, tabu_search
from .validation import validate_problem
from .verifier import verify_summary


def regenerate(problem: Problem, schedule: Schedule, selected: set[tuple[str, int]],
               locked: set[tuple[str, int]], options: SolveOptions) -> tuple[Schedule, dict]:
    errors = validate_problem(problem)
    if errors:
        raise ValueError('Invalid timetable problem: ' + '; '.join(errors))
    if schedule.problem_id != problem.problem_id:
        raise ValueError('Schedule does not belong to this problem.')
    deadline = time.perf_counter() + options.time_limit_sec
    ctx = EngineContext(problem, deadline=deadline)
    original = {(p.offering_id, p.block_index): p for p in schedule.placements}
    expected = set(ctx.block_map)
    if len(original) != len(schedule.placements) or set(original) != expected:
        raise ValueError('A complete schedule with unique session IDs is required.')
    if not selected or not selected <= expected or not locked <= expected:
        raise ValueError('Select existing sessions and provide valid lock IDs.')
    movable = selected - locked
    if not movable:
        raise ValueError('All selected sessions are locked.')
    current = dict(original)
    rng = random.Random(options.seed)
    for key, place in original.items():
        signature = (place.day, place.start_slot, place.room_id)
        if key not in movable:
            if signature not in ctx.domain_signatures[key] or place != next(
                p for p in ctx.domains[key] if (p.day, p.start_slot, p.room_id) == signature
            ):
                raise ValueError(f'Protected session {key} is no longer legal. Expand the scope or unlock it.')
            ctx.domains[key] = [place]
            ctx.domain_signatures[key] = {signature}
        else:
            if not ctx.domains[key]:
                raise ValueError(f'No eligible placement for session {key}.')
            if signature not in ctx.domain_signatures[key] or place != next(
                p for p in ctx.domains[key] if (p.day, p.start_slot, p.room_id) == signature
            ):
                current[key] = rng.choice(ctx.domains[key])
    best, evaluation, stats = tabu_search(ctx, current, options, deadline, original=original)
    result = _schedule(ctx, best, options, stats)
    verification = verify_summary(problem, result)
    if verification['hard_violations']:
        raise RuntimeError('No verified timetable found within the selected scope and time budget.')
    if any(best[key] != original[key] for key in expected - movable):
        raise RuntimeError('Protected sessions changed during regeneration.')
    return result, {'verification': verification, 'changed': sum(best[k] != original[k] for k in movable),
                    'evaluation': evaluation.to_dict()}
