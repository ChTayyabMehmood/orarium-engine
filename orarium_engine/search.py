# ============================================================================
# ORARIUM ENGINE  ·  PHASE 11 / 20  ·  Hybrid metaheuristic
# File: search.py
# ----------------------------------------------------------------------------
# WHY THIS PHASE EXISTS
# Combine greedy construction, Tabu Search, Large Neighbourhood Search and Simulated Annealing.
#
# DESIGN NOTES
# - Tabu removes hard conflicts; LNS improves soft quality; SA diversifies restarts.
# - No result is accepted from this phase without the independent check in phase 12.
# ============================================================================

"""Hybrid optimizer: Tabu Search, Large Neighborhood Search, Simulated Annealing."""

from __future__ import annotations

import math
import random
import time
from collections import deque
from dataclasses import dataclass, field

from .context import EngineContext, EvalResult
from .models import Placement, Problem, Schedule
from .patterns import assign_patterns


@dataclass
# --- PHASE 11 · class SolveOptions: engine stage marker ---
class SolveOptions:
    seed: int = 42
    time_limit_sec: float = 30.0
    restarts: int = 2
    pattern_variants: int = 2
    tabu_iterations: int = 600
    neighborhood: int = 12
    tabu_tenure: int = 20
    lns_iterations: int = 20000
    sa_iterations: int = 600
    sa_initial_temp: float = 80.0
    use_sa: bool = False
    verbose: bool = False


@dataclass
# --- PHASE 11 · class SolveResult: engine stage marker ---
class SolveResult:
    schedule: Schedule
    evaluation: EvalResult
    problem: Problem
    report: dict = field(default_factory=dict)


# --- PHASE 11 · def _copy_placements: engine stage marker ---


def _copy_placements(placements: dict[tuple[str, int], Placement]) -> dict[tuple[str, int], Placement]:
    return {k: Placement(**p.__dict__) for k, p in placements.items()}


# --- PHASE 11 · def _other_day: engine stage marker ---


def _other_day(ctx: EngineContext, placements: dict, key: tuple[str, int]) -> str | None:
    block = ctx.block_map[key]
    if block.pattern_len <= 1:
        return None
    for other in ctx.offering_blocks[block.offering_id]:
        if other.key == key:
            continue
        p = placements.get(other.key)
        if p is not None:
            return p.day
    return None


# --- PHASE 11 · def _random_candidate: engine stage marker ---


def _random_candidate(ctx: EngineContext, placements: dict, key: tuple[str, int],
                      rng: random.Random) -> Placement | None:
    domain = ctx.domains.get(key, [])
    if len(domain) <= 1:
        return None
    current = placements.get(key)
    forbidden = _other_day(ctx, placements, key)
    for _ in range(8):
        cand = rng.choice(domain)
        if current is not None and (
            cand.day == current.day and cand.start_slot == current.start_slot
            and cand.room_id == current.room_id
        ):
            continue
        if forbidden is not None and cand.day == forbidden:
            continue
        return cand
    return None


# --- PHASE 11 · def tabu_search: engine stage marker ---


def tabu_search(ctx: EngineContext, initial: dict[tuple[str, int], Placement],
                options: SolveOptions, deadline: float | None = None) -> tuple[dict, EvalResult, dict]:
    rng = random.Random(options.seed)
    current = _copy_placements(initial)
    current_eval = ctx.evaluate(current)
    best = _copy_placements(current)
    best_eval = current_eval
    state = ctx.build_state(current)
    tabu_queue: deque[tuple] = deque(maxlen=options.tabu_tenure)
    tabu_set: set[tuple] = set()
    keys = list(current.keys())
    iterations = 0

    while iterations < options.tabu_iterations:
        if deadline is not None and time.perf_counter() >= deadline:
            break
        iterations += 1
        best_move = None
        best_move_eval = None
        best_reverse = None

        hot = list(current_eval.clashing_keys | current_eval.soft_hot)
        for _ in range(options.neighborhood):
            key = rng.choice(hot) if hot and rng.random() < 0.8 else rng.choice(keys)
            seen: set[tuple] = set()
            tries = 5 if hot else 2
            for _ in range(tries):
                cand = _random_candidate(ctx, current, key, rng)
                if cand is None:
                    break
                sig = (cand.day, cand.start_slot, cand.room_id)
                if sig in seen:
                    continue
                seen.add(sig)
                old = current[key]
                cand_eval = ctx.evaluate_move(current, state, key, old, cand)

                # Tabu stores vacated positions; a move is forbidden when its
                # destination is one of them (aspiration may still override).
                move_sig = (key, cand.day, cand.start_slot, cand.room_id)
                reverse = (key, old.day, old.start_slot, old.room_id)
                is_tabu = move_sig in tabu_set
                if is_tabu and cand_eval.total >= best_eval.total:
                    continue
                if best_move_eval is None or cand_eval.total < best_move_eval.total:
                    best_move = (key, cand)
                    best_move_eval = cand_eval
                    best_reverse = reverse

        if best_move is None or best_move_eval is None:
            continue
        key, cand = best_move
        old = current[key]
        current[key] = cand
        current_eval = ctx.evaluate(current)       # one full refresh per accepted move
        ctx._state_update(state, key, old, -1)
        ctx._state_update(state, key, cand, +1)

        if best_reverse is not None:
            if len(tabu_queue) == options.tabu_tenure:
                tabu_set.discard(tabu_queue.popleft())
            tabu_queue.append(best_reverse)
            tabu_set.add(best_reverse)

        if current_eval.total < best_eval.total:
            best = _copy_placements(current)
            best_eval = current_eval
            if options.verbose:
                print(f"    tabu {iterations}: cost={best_eval.total} hard={best_eval.hard} soft={best_eval.soft}")

    return best, best_eval, {"iterations": iterations, "algorithm": "tabu"}


# --- PHASE 11 · def simulated_annealing: engine stage marker ---


def simulated_annealing(ctx: EngineContext, initial: dict[tuple[str, int], Placement],
                        options: SolveOptions, deadline: float | None = None) -> tuple[dict, EvalResult, dict]:
    rng = random.Random(options.seed + 17)
    current = _copy_placements(initial)
    current_eval = ctx.evaluate(current)
    best = _copy_placements(current)
    best_eval = current_eval
    state = ctx.build_state(current)
    keys = list(current.keys())
    # Scale the starting temperature to the penalty being optimised; a fixed
    # 80 accepts nothing when the soft score is in the thousands.
    temp = max(options.sa_initial_temp, 0.1 * max(1, current_eval.soft))
    iterations = 0

    while iterations < options.sa_iterations:
        if deadline is not None and time.perf_counter() >= deadline:
            break
        iterations += 1
        key = rng.choice(keys)
        cand = _random_candidate(ctx, current, key, rng)
        if cand is None:
            continue
        old = current[key]
        cand_eval = ctx.evaluate_move(current, state, key, old, cand)
        delta = cand_eval.total - current_eval.total
        if delta <= 0 or rng.random() < math.exp(-delta / max(temp, 0.5)):
            current[key] = cand
            current_eval = ctx.evaluate(current)
            ctx._state_update(state, key, old, -1)
            ctx._state_update(state, key, cand, +1)
            if current_eval.total < best_eval.total:
                best = _copy_placements(current)
                best_eval = current_eval
        temp = max(0.5, temp * 0.997)

    return best, best_eval, {
        "iterations": iterations, "algorithm": "sa", "final_temp": round(temp, 2),
    }


# --- PHASE 11 · def lns: engine stage marker ---


def lns(ctx: EngineContext, initial: dict[tuple[str, int], Placement],
        options: SolveOptions, deadline: float | None = None) -> tuple[dict, EvalResult, dict]:
    rng = random.Random(options.seed + 31)
    current = _copy_placements(initial)
    current_eval = ctx.evaluate(current)
    best = _copy_placements(current)
    best_eval = current_eval
    iterations = 0

    # Precompute offering -> blocks.
    offering_ids = [oid for oid, blocks in ctx.offering_blocks.items() if blocks]

    while iterations < options.lns_iterations:
        if deadline is not None and time.perf_counter() >= deadline:
            break
        iterations += 1

        # Choose a section-day or a small set of offerings to destroy. Prefer
        # section-days with gaps, and while hard conflicts remain also target
        # the section-days involved in overlaps.
        hot_days = list(current_eval.hot_section_days)
        if current_eval.hard and current_eval.clashing_keys:
            clash_days: set[tuple[str, str]] = set()
            for key in current_eval.clashing_keys:
                place = current.get(key)
                block = ctx.block_map.get(key)
                if place is not None and block is not None:
                    clash_days.update((sid, place.day) for sid in block.section_ids)
            hot_days = list(set(hot_days) | clash_days)
        use_section_day = bool(hot_days and rng.random() < 0.75) or rng.random() < 0.6
        if use_section_day:
            if hot_days and rng.random() < 0.75:
                sid, day = rng.choice(hot_days)
            else:
                sid = rng.choice(list(ctx.sections.keys()))
                day = rng.choice(ctx.days)
            targets = [
                oid for oid, blocks in ctx.offering_blocks.items()
                if any(
                    sid in b.section_ids and current.get(b.key) is not None
                    and current[b.key].day == day
                    for b in blocks
                )
            ]
            if not targets:
                continue
        else:
            targets = rng.sample(offering_ids, min(3, len(offering_ids)))

        removed_keys = [
            b.key for oid in targets for b in ctx.offering_blocks.get(oid, [])
        ]
        if not removed_keys:
            continue

        occ = ctx._new_occ()
        for key, p in current.items():
            if key in removed_keys:
                continue
            ctx._apply(ctx.block_map[key], p, occ)

        new_placements = {k: v for k, v in current.items() if k not in removed_keys}
        ok = True
        for oid in targets:
            offering = ctx.offering_map[oid]
            placed = ctx._place_offering(offering, occ, rng)
            if placed is None:
                ok = False
                break
            for block, place in zip(
                sorted(ctx.offering_blocks[oid], key=lambda b: (-b.duration, b.block_index)),
                placed,
            ):
                new_placements[block.key] = place
        if not ok:
            continue

        cand_eval = ctx.evaluate(new_placements)
        if cand_eval.total < current_eval.total or rng.random() < 0.02:
            current = new_placements
            current_eval = cand_eval
            if current_eval.total < best_eval.total:
                best = _copy_placements(current)
                best_eval = current_eval
                if options.verbose:
                    print(f"    lns {iterations}: cost={best_eval.total} hard={best_eval.hard} soft={best_eval.soft}")

    return best, best_eval, {"iterations": iterations, "algorithm": "lns"}


# --- PHASE 11 · def _schedule: engine stage marker ---


def _schedule(ctx: EngineContext, placements: dict[tuple[str, int], Placement],
              options: SolveOptions, stats: dict) -> Schedule:
    ordered = sorted(
        placements.values(),
        key=lambda p: (p.offering_id, p.block_index),
    )
    return Schedule(
        problem_id=ctx.p.problem_id,
        placements=ordered,
        solver={
            "algorithm": "hybrid-tabu-lns" + ("-sa" if options.use_sa else ""),
            "seed": options.seed,
            "stats": stats,
        },
    )


# --- PHASE 11 · def solve: engine stage marker ---


def solve(problem: Problem, options: SolveOptions | None = None) -> SolveResult:
    options = options or SolveOptions()
    start = time.perf_counter()
    deadline = start + options.time_limit_sec
    best: tuple[dict, EvalResult, Problem, dict] | None = None
    best_patterns: dict[str, list[str]] | None = None
    attempts: list[dict] = []

    restarts = max(1, options.restarts)
    variants = max(1, options.pattern_variants)
    total_attempts = restarts * variants
    attempt_no = 0

    for variant in range(variants):
        for restart in range(restarts):
            if time.perf_counter() >= deadline:
                break
            attempt_no += 1
            # Reset/assign the 4-day patterns for this attempt.
            assign_patterns(problem, seed=options.seed + restart * 997, variant=variant)
            ctx = EngineContext(problem)
            pre = ctx.precheck()
            if pre["empty_domains"]:
                attempts.append({"attempt": attempt_no, "variant": variant, "restart": restart,
                                 "error": "empty_domains", "precheck": pre})
                continue

            initial = ctx.construct(
                seed=options.seed + restart * 997 + variant * 13,
                max_restarts=10,
            )
            if initial is None:
                attempts.append({"attempt": attempt_no, "variant": variant, "restart": restart,
                                 "error": "construction_failed", "precheck": pre})
                continue

            eval0 = ctx.evaluate(initial)
            if options.verbose:
                print(f"  attempt {attempt_no} (variant {variant}, restart {restart}): "
                      f"constructed cost={eval0.total} hard={eval0.hard} soft={eval0.soft}")

            attempt_deadline = min(
                deadline,
                start + options.time_limit_sec * attempt_no / total_attempts,
            )
            attempt_start = time.perf_counter()
            if attempt_deadline <= attempt_start:
                attempt_deadline = min(deadline, attempt_start + 3.0)
            budget = max(0.0, attempt_deadline - attempt_start)

            # Explicit phase budget. Tabu repairs hard conflicts, LNS improves
            # soft quality, and SA gets a real slice instead of an expired one.
            tabu_deadline = min(attempt_deadline, attempt_start + 0.30 * budget)
            tabu_placements, tabu_eval, tabu_stats = tabu_search(ctx, initial, options, tabu_deadline)
            # Feasibility first: if hard conflicts remain, spend another slice
            # on Tabu before any soft optimisation.
            if tabu_eval.hard > 0:
                fix_now = time.perf_counter()
                fix_deadline = min(
                    attempt_deadline,
                    fix_now + 0.25 * max(0.0, attempt_deadline - fix_now),
                )
                tabu_placements, tabu_eval, fix_stats = tabu_search(
                    ctx, tabu_placements, options, fix_deadline
                )
                tabu_stats["hard_fix_iterations"] = fix_stats["iterations"]

            remaining = max(0.0, attempt_deadline - time.perf_counter())
            use_sa = options.use_sa and tabu_eval.hard == 0
            lns_deadline = (
                time.perf_counter() + 0.60 * remaining if use_sa else attempt_deadline
            )
            lns_placements, lns_eval, lns_stats = lns(ctx, tabu_placements, options, lns_deadline)
            chosen_placements, chosen_eval = lns_placements, lns_eval
            sa_eval = None
            sa_stats: dict = {}
            if use_sa:
                sa_placements, sa_eval, sa_stats = simulated_annealing(
                    ctx, lns_placements, options, attempt_deadline
                )
                if sa_eval.total < chosen_eval.total:
                    chosen_placements, chosen_eval = sa_placements, sa_eval

            attempts.append({
                "attempt": attempt_no,
                "variant": variant,
                "restart": restart,
                "initial": {"total": eval0.total, "hard": eval0.hard, "soft": eval0.soft},
                "tabu": {"total": tabu_eval.total, "hard": tabu_eval.hard, "soft": tabu_eval.soft, **tabu_stats},
                "lns": {"total": lns_eval.total, "hard": lns_eval.hard, "soft": lns_eval.soft, **lns_stats},
                "sa": ({"total": sa_eval.total, "hard": sa_eval.hard, "soft": sa_eval.soft, **sa_stats}
                       if sa_eval is not None else None),
                "chosen": {"total": chosen_eval.total, "hard": chosen_eval.hard, "soft": chosen_eval.soft},
                "precheck": pre,
            })
            if best is None or chosen_eval.total < best[1].total:
                best = (chosen_placements, chosen_eval, ctx, {"attempt": attempt_no,
                                                              "variant": variant,
                                                              "restart": restart,
                                                              "attempts": attempts[-1]})
                best_patterns = {s.section_id: list(s.active_days) for s in problem.sections}
        if time.perf_counter() >= deadline:
            break

    if best is None:
        raise RuntimeError("No feasible construction found; see attempts: " + repr(attempts))

    # Restore the patterns belonging to the winning variant.
    if best_patterns is not None:
        for section in problem.sections:
            if section.section_id in best_patterns:
                section.active_days = list(best_patterns[section.section_id])

    placements, evaluation, ctx, stats = best
    schedule = _schedule(ctx, placements, options, {
        "elapsed_sec": round(time.perf_counter() - start, 3),
        "attempts": attempts,
        **stats,
    })
    schedule.metrics = evaluation.to_dict()
    report = {
        "elapsed_sec": round(time.perf_counter() - start, 3),
        "attempts": attempts,
        "precheck": ctx.precheck(),
        "evaluation": evaluation.to_dict(),
        "patterns": {s.section_id: list(s.active_days) for s in problem.sections},
    }
    return SolveResult(schedule=schedule, evaluation=evaluation, problem=problem, report=report)
