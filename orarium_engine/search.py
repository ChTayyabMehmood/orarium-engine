"""Hybrid optimizer: Tabu Search, Large Neighborhood Search, Simulated Annealing."""

from __future__ import annotations

import copy
import math
import os
import random
import time
from collections import deque
from dataclasses import dataclass, field

from .context import EngineContext, EvalResult
from .diagnostics import (
    PROTECTED_ILLEGAL,
    PROVEN_INFEASIBLE,
    SEARCH_INCOMPLETE,
    SOLVER_FAILURE,
    SOLVER_UNAVAILABLE,
    TIMEOUT,
    SolveFailure,
    proofs,
)
from .models import Placement, Problem, Schedule
from .patterns import assign_patterns
from .solver_config import CPSAT, CUSTOM, HYBRID, MODES

try:
    from . import cpsat
except ImportError:  # pragma: no cover - defensive; cpsat never imports ortools eagerly
    cpsat = None  # type: ignore[assignment]


@dataclass
class SolveOptions:
    seed: int = 42
    time_limit_sec: float = 30.0
    restarts: int = 2
    pattern_variants: int = 2
    tabu_iterations: int = 600
    neighborhood: int = 12
    tabu_tenure: int = 20
    lns_iterations: int = 20000
    construct_restarts: int = 10
    sa_iterations: int = 600
    sa_initial_temp: float = 80.0
    use_sa: bool = False
    verbose: bool = False
    locked: dict = field(default_factory=dict)  # (offering_id, block_index) -> Placement to keep
    first_valid: bool = False
    # Optional CP-SAT acceleration. When OR-Tools is installed and the problem
    # policy is fully modelled (see cpsat.applicable), the coordinator tries
    # CP-SAT first and polishes its candidate with the custom search. Set to
    # False (or export ORARIUM_DISABLE_CPSAT=1) for a custom-only run; the
    # engine always works without OR-Tools.
    use_cpsat: bool = True
    # User-selected scheduling mode: "hybrid", "cpsat" or "custom". An empty
    # string keeps the legacy behaviour controlled by ``use_cpsat``.
    mode: str = ""
    # Resource controls (resource profiles set these per run).
    worker_count: int | None = None
    profile: str = "local"
    polish: bool = True


@dataclass
class SolveResult:
    schedule: Schedule
    evaluation: EvalResult
    problem: Problem
    report: dict = field(default_factory=dict)


def _rank(evaluation: EvalResult) -> tuple[int, int]:
    """Always prefer fewer hard violations before optimizing preferences."""
    return evaluation.hard, evaluation.soft


def _mode_name(options: SolveOptions) -> str:
    if options.mode in MODES:
        return options.mode
    return HYBRID if options.use_cpsat else CUSTOM


def _first_valid(ctx: EngineContext, options: SolveOptions, placements: dict, evaluation: EvalResult) -> bool:
    if not options.first_valid or evaluation.hard:
        return False
    from .verifier import verify_summary
    return verify_summary(ctx.p, Schedule(ctx.p.problem_id, list(placements.values())))["hard_violations"] == 0


def _copy_placements(placements: dict[tuple[str, int], Placement]) -> dict[tuple[str, int], Placement]:
    return {k: Placement(**p.__dict__) for k, p in placements.items()}


def _other_days(ctx: EngineContext, placements: dict, key: tuple[str, int]) -> set[str]:
    block = ctx.block_map[key]
    if not ctx.hard_distinct_course_days or block.pattern_len <= 1:
        return set()
    days = set()
    for other in ctx.offering_blocks[block.offering_id]:
        if other.key == key:
            continue
        p = placements.get(other.key)
        if p is not None:
            days.add(p.day)
    return days


def _random_candidate(ctx: EngineContext, placements: dict, key: tuple[str, int],
                      rng: random.Random) -> Placement | None:
    domain = ctx.domains.get(key, [])
    if len(domain) <= 1:
        return None
    current = placements.get(key)
    forbidden = _other_days(ctx, placements, key)
    for _ in range(8):
        cand = rng.choice(domain)
        if current is not None and (
            cand.day == current.day and cand.start_slot == current.start_slot
            and cand.room_id == current.room_id
        ):
            continue
        if cand.day in forbidden:
            continue
        return cand
    return None


def _swap_candidate(ctx: EngineContext, current: dict, key: tuple[str, int],
                    keys: list[tuple[str, int]], rng: random.Random
                    ) -> list[tuple[tuple[str, int], Placement, Placement]] | None:
    """Swap two blocks whose placements are legal in each other's domains."""
    p = current[key]
    sig_p = (p.day, p.start_slot, p.room_id)
    options_list: list[tuple[str, int]] = []
    for other in rng.sample(keys, min(40, len(keys))):
        if other == key:
            continue
        q = current[other]
        sig_q = (q.day, q.start_slot, q.room_id)
        if sig_q == sig_p:
            continue
        if sig_p not in ctx.domain_signatures[other]:
            continue
        if sig_q not in ctx.domain_signatures[key]:
            continue
        if q.day in _other_days(ctx, current, key):
            continue
        if p.day in _other_days(ctx, current, other):
            continue
        options_list.append(other)
    if not options_list:
        return None
    other = rng.choice(options_list)
    q = current[other]
    new_p = Placement(p.offering_id, p.block_index, q.day, q.start_slot,
                      list(range(q.start_slot, q.start_slot + p.duration)),
                      q.room_id, p.duration)
    new_q = Placement(q.offering_id, q.block_index, p.day, p.start_slot,
                      list(range(p.start_slot, p.start_slot + q.duration)),
                      p.room_id, q.duration)
    return [(key, p, new_p), (other, q, new_q)]


def _conflicting_keys(ctx: EngineContext, current: dict, anchor_key: tuple[str, int],
                      anchor: Placement, day: str, slots: list[int],
                      limit: int = 6) -> list[tuple[str, int]]:
    """Blocks at ``day`` that share a teacher, room or section with ``anchor``."""
    block = ctx.block_map[anchor_key]
    wanted = set(slots)
    hits: list[tuple[str, int]] = []
    for key, place in current.items():
        if key == anchor_key or place.day != day or not wanted & set(place.slots):
            continue
        other = ctx.block_map[key]
        if (other.teacher_id == block.teacher_id
                or (place.room_id is not None and place.room_id == anchor.room_id)
                or set(other.section_ids) & set(block.section_ids)):
            hits.append(key)
            if len(hits) >= limit:
                break
    return hits


def _kempe_candidate(ctx: EngineContext, current: dict, key: tuple[str, int],
                     rng: random.Random) -> list[tuple[tuple[str, int], Placement, Placement]] | None:
    """Move a clashing block and the chain of blocks that then become clashing."""
    p = current[key]
    block = ctx.block_map[key]
    current_sig = (p.day, p.start_slot, p.room_id)
    targets: list[Placement] = []
    for other_key, q in current.items():
        if other_key == key:
            continue
        other = ctx.block_map[other_key]
        if not (other.teacher_id == block.teacher_id
                or (q.room_id is not None and q.room_id == p.room_id)
                or set(other.section_ids) & set(block.section_ids)):
            continue
        sig = (q.day, q.start_slot, q.room_id)
        if sig == current_sig or sig not in ctx.domain_signatures[key]:
            continue
        targets.append(next(x for x in ctx.domains[key]
                            if (x.day, x.start_slot, x.room_id) == sig))
    if not targets:
        return None
    cand = rng.choice(targets)
    changes = [(key, p, cand)]
    used = {key}
    first_wave: list[tuple[str, int]] = []

    # A conflicting block at the destination moves back to the origin time.
    for other in _conflicting_keys(ctx, current, key, cand, cand.day, cand.slots):
        if other in used:
            continue
        q = current[other]
        alt = next((x for x in ctx.domains[other]
                    if x.day == p.day and x.start_slot == p.start_slot
                    and p.day not in _other_days(ctx, current, other)), None)
        if alt is None:
            continue
        changes.append((other, q, alt))
        used.add(other)
        first_wave.append(other)
        if len(changes) >= 6:
            return changes

    # Blocks that now conflict at the origin time move to the destination.
    for anchor_key in first_wave:
        anchor = current[anchor_key]
        for other in _conflicting_keys(ctx, current, anchor_key, anchor, p.day, p.slots):
            if other in used:
                continue
            q = current[other]
            alt = next((x for x in ctx.domains[other]
                        if x.day == cand.day and x.start_slot == cand.start_slot
                        and cand.day not in _other_days(ctx, current, other)), None)
            if alt is None:
                continue
            changes.append((other, q, alt))
            used.add(other)
            if len(changes) >= 8:
                return changes
    return changes if len(changes) > 1 else None


def tabu_search(ctx: EngineContext, initial: dict[tuple[str, int], Placement],
                options: SolveOptions, deadline: float | None = None,
                original: dict[tuple[str, int], Placement] | None = None) -> tuple[dict, EvalResult, dict]:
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
    swaps = 0
    kempe = 0
    hot_keys = set(current_eval.clashing_keys | current_eval.soft_hot)
    since_refresh = 0
    current_changes = sum(current[k] != original[k] for k in current) if original is not None else 0
    best_changes_count = current_changes

    def rank(evaluation: EvalResult, changes: int) -> tuple:
        if original is None:
            return _rank(evaluation)
        return evaluation.hard, changes, evaluation.soft

    while iterations < options.tabu_iterations:
        if _first_valid(ctx, options, best, best_eval):
            break
        if deadline is not None and time.perf_counter() >= deadline:
            break
        iterations += 1
        best_changes = None
        best_move_eval = None
        best_reverses: list[tuple] = []
        best_move_changes_count = 0

        hot = sorted(hot_keys)
        for _ in range(options.neighborhood):
            key = rng.choice(hot) if hot and rng.random() < 0.8 else rng.choice(keys)
            changes = None
            roll = rng.random()
            if roll < 0.20:
                changes = _kempe_candidate(ctx, current, key, rng)
            elif roll < 0.45:
                changes = _swap_candidate(ctx, current, key, keys, rng)
            if changes is None:
                cand = _random_candidate(ctx, current, key, rng)
                if cand is None:
                    continue
                changes = [(key, current[key], cand)]

            cand_eval = ctx.evaluate_moves(current, state, changes)
            candidate_changes_count = current_changes
            if original is not None:
                candidate_changes_count += sum(int(new != original[k]) - int(old != original[k])
                                               for k, old, new in changes)
            move_sigs = [(k, new.day, new.start_slot, new.room_id) for k, _, new in changes]
            reverses = [(k, old.day, old.start_slot, old.room_id) for k, old, _ in changes]
            # Tabu stores vacated positions; aspiration may override.
            if any(sig in tabu_set for sig in move_sigs) and rank(cand_eval, candidate_changes_count) >= rank(best_eval, best_changes_count):
                continue
            if best_move_eval is None or rank(cand_eval, candidate_changes_count) < rank(best_move_eval, best_move_changes_count):
                best_changes = changes
                best_move_eval = cand_eval
                best_reverses = reverses
                best_move_changes_count = candidate_changes_count

        if best_changes is None or best_move_eval is None:
            continue
        for key, _, new in best_changes:
            current[key] = new
        # The delta evaluation is already exact for this state. Refresh the
        # full score/hot sets only periodically instead of every accepted move.
        current_eval = best_move_eval
        current_changes = best_move_changes_count
        since_refresh += 1
        if since_refresh >= 10:
            current_eval = ctx.evaluate(current)
            hot_keys = set(current_eval.clashing_keys | current_eval.soft_hot)
            since_refresh = 0
        for key, old, new in best_changes:
            ctx._state_update(state, key, old, -1)
            ctx._state_update(state, key, new, +1)
        if len(best_changes) > 2:
            kempe += 1
        elif len(best_changes) > 1:
            swaps += 1

        for reverse in best_reverses:
            if len(tabu_queue) == options.tabu_tenure:
                tabu_set.discard(tabu_queue.popleft())
            tabu_queue.append(reverse)
            tabu_set.add(reverse)

        if rank(current_eval, current_changes) < rank(best_eval, best_changes_count):
            best = _copy_placements(current)
            best_eval = current_eval
            best_changes_count = current_changes
            if options.verbose:
                print(f"    tabu {iterations}: cost={best_eval.total} hard={best_eval.hard} soft={best_eval.soft}")

    return best, best_eval, {
        "iterations": iterations, "algorithm": "tabu", "swaps": swaps, "kempe_chains": kempe,
    }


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
        delta = cand_eval.soft - current_eval.soft
        if (cand_eval.hard < current_eval.hard or
                (cand_eval.hard == current_eval.hard and
                 (delta <= 0 or rng.random() < math.exp(-delta / max(temp, 0.5))))):
            current[key] = cand
            current_eval = cand_eval          # exact delta score; no full O(N) scan
            ctx._state_update(state, key, old, -1)
            ctx._state_update(state, key, cand, +1)
            if _rank(current_eval) < _rank(best_eval):
                best = _copy_placements(current)
                best_eval = current_eval
        temp = max(0.5, temp * 0.997)

    return best, best_eval, {
        "iterations": iterations, "algorithm": "sa", "final_temp": round(temp, 2),
    }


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
        if _first_valid(ctx, options, best, best_eval):
            break
        if deadline is not None and time.perf_counter() >= deadline:
            break
        iterations += 1

        # Choose a section-day or a small set of offerings to destroy. Prefer
        # section-days with gaps, and while hard conflicts remain also target
        # the section-days involved in overlaps.
        hot_days = sorted(current_eval.hot_section_days)
        if current_eval.hard and current_eval.clashing_keys:
            clash_days: set[tuple[str, str]] = set()
            for key in current_eval.clashing_keys:
                place = current.get(key)
                block = ctx.block_map.get(key)
                if place is not None and block is not None:
                    clash_days.update((sid, place.day) for sid in block.section_ids)
            hot_days = sorted(set(hot_days) | clash_days)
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
        if _rank(cand_eval) < _rank(current_eval) or (cand_eval.hard <= current_eval.hard and rng.random() < 0.02):
            current = new_placements
            current_eval = cand_eval
            if _rank(current_eval) < _rank(best_eval):
                best = _copy_placements(current)
                best_eval = current_eval
                if options.verbose:
                    print(f"    lns {iterations}: cost={best_eval.total} hard={best_eval.hard} soft={best_eval.soft}")

    return best, best_eval, {"iterations": iterations, "algorithm": "lns"}


def polish_early_starts(ctx: EngineContext, placements: dict, deadline: float) -> dict:
    """Pull late short days towards the morning wherever that lowers the score.

    Moves single blocks, or a whole section day together, and keeps a change
    only when ``(hard, soft)`` strictly improves. Pinned blocks have a single
    placement in their domain, so they cannot move.
    """
    if not ctx.weights["s19_early_start"]:
        return placements
    current = dict(placements)
    state = ctx.build_state(current)
    best = _rank(ctx._score_state(state, len(current)))

    def attempt(changes: list) -> bool:
        nonlocal best
        score = _rank(ctx.evaluate_moves(current, state, changes))
        if score >= best:
            return False
        for key, old, new in changes:
            ctx._state_update(state, key, old, -1)
            ctx._state_update(state, key, new, +1)
            current[key] = new
        best = score
        return True

    improved = True
    while improved and time.perf_counter() < deadline:
        improved = False
        late = sorted(group for group, stats in state["sd_stats"].items() if stats[4])
        for sid, day in late:
            if time.perf_counter() >= deadline:
                break
            keys = sorted((k for k, p in current.items()
                           if p.day == day and sid in ctx.block_map[k].section_ids),
                          key=lambda k: current[k].start_slot)
            if not keys:
                continue
            moved = False
            # The whole day moves up by the same number of periods.
            for delta in range(current[keys[0]].start_slot - ctx.early_start_slot + 1, 0, -1):
                changes = []
                for key in keys:
                    old = current[key]
                    options = [p for p in ctx.domains[key]
                               if p.day == day and p.start_slot == old.start_slot - delta]
                    if not options:
                        break
                    free = [p for p in options
                            if not any(state["room_occ"].get((p.room_id, day, s)) for s in p.slots)]
                    pool = free or options
                    changes.append((key, old, next((p for p in pool if p.room_id == old.room_id), pool[0])))
                if len(changes) == len(keys) and attempt(changes):
                    moved = True
                    break
            # Otherwise move single blocks to a better day or time.
            if not moved:
                for key in reversed(keys):
                    old = current[key]
                    if any(attempt([(key, old, p)]) for p in ctx.domains[key]
                           if p.start_slot < old.start_slot or p.day != day):
                        moved = True
                        break
            improved = improved or moved
    return current


def _schedule(ctx: EngineContext, placements: dict[tuple[str, int], Placement],
              options: SolveOptions, stats: dict) -> Schedule:
    ordered = sorted(
        placements.values(),
        key=lambda p: (p.offering_id, p.block_index),
    )
    algorithm = stats.get("algorithm") or ("hybrid-tabu-lns" + (
        "-sa" if (stats.get("winning_attempt", {}).get("sa") or {}).get("iterations", 0) > 0 else ""
    ))
    if stats.get("cpsat") and not algorithm.startswith("cpsat-"):
        algorithm = "cpsat-" + algorithm
    return Schedule(
        problem_id=ctx.p.problem_id,
        placements=ordered,
        solver={
            "algorithm": algorithm,
            "seed": options.seed,
            "stats": stats,
        },
    )


def _polish_feasible(ctx: EngineContext, initial: dict, evaluation: EvalResult,
                     options: SolveOptions, deadline: float) -> tuple[dict, EvalResult, dict]:
    """Improve a verified-feasible candidate with the custom search.

    Tabu search, LNS and SA polish the soft score from a hard-feasible start.
    The best ``(hard, soft)`` candidate is always kept, so a valid incumbent is
    never lost to a worse later attempt.
    """
    placements, best_eval = dict(initial), evaluation
    start = time.perf_counter()
    budget = max(0.0, deadline - start)
    stats: dict = {}

    tabu_deadline = min(deadline, start + 0.35 * budget)
    tabu_placements, tabu_eval, tabu_stats = tabu_search(ctx, placements, options, tabu_deadline)
    if _rank(tabu_eval) < _rank(best_eval):
        placements, best_eval = tabu_placements, tabu_eval
    stats["tabu"] = {"total": tabu_eval.total, "hard": tabu_eval.hard, "soft": tabu_eval.soft,
                     **tabu_stats}

    if options.use_sa:
        lns_deadline = min(deadline, time.perf_counter() + 0.45 * budget)
    else:
        lns_deadline = deadline
    lns_placements, lns_eval, lns_stats = lns(ctx, tabu_placements, options, lns_deadline)
    if _rank(lns_eval) < _rank(best_eval):
        placements, best_eval = lns_placements, lns_eval
    stats["lns"] = {"total": lns_eval.total, "hard": lns_eval.hard, "soft": lns_eval.soft,
                    **lns_stats}

    if options.use_sa and not _first_valid(ctx, options, placements, best_eval):
        sa_placements, sa_eval, sa_stats = simulated_annealing(ctx, placements, options, deadline)
        if _rank(sa_eval) < _rank(best_eval):
            placements, best_eval = sa_placements, sa_eval
        stats["sa"] = {"total": sa_eval.total, "hard": sa_eval.hard, "soft": sa_eval.soft,
                       **sa_stats}
    return placements, best_eval, stats


def _draft_result(problem, ctx, placements, options, start, attempts, stats, *, coverage,
                  proof_infeasible=False, reason="search_incomplete"):
    """A conflict-free incomplete draft, clearly marked as not a final timetable."""
    from .diagnostics import explain_unresolved
    from .verifier import verify_partial
    placed = dict(placements)
    if not placed:
        raise SolveFailure(
            "No teaching block could be placed within the search budget."
            + (" The complete timetable is proven impossible." if proof_infeasible else
               " This does not prove that none exists."),
            PROVEN_INFEASIBLE if proof_infeasible else SEARCH_INCOMPLETE)
    unresolved = sorted(set(ctx.block_map) - set(placed))
    schedule = _schedule(ctx, placed, options, {
        "elapsed_sec": round(time.perf_counter() - start, 3),
        "attempts": attempts,
        "partial": True,
        **stats,
    })
    summary = verify_partial(problem, schedule)
    if summary["conflict_violations"]:
        # Never hand back a draft that breaks a rule among its placed sessions.
        raise SolveFailure(
            "The partial timetable still conflicts and was discarded.",
            SEARCH_INCOMPLETE, summary["conflicts"][:100])
    explanation = explain_unresolved(problem, placed, unresolved, ctx)
    evaluation = ctx.evaluate(placed)
    schedule.metrics = evaluation.to_dict()
    report = {
        "elapsed_sec": round(time.perf_counter() - start, 3),
        "attempts": attempts,
        "precheck": ctx.precheck(),
        "evaluation": evaluation.to_dict(),
        "verification": {"hard_violations": summary["hard_violations"],
                         "by_type": {"MISSING_BLOCK": summary["missing_blocks"],
                                     "COURSE_HOURS": summary["coverage_violations"] - summary["missing_blocks"]},
                         "violations": []},
        "status": "partial_draft",
        "solver_status": "proven_infeasible" if proof_infeasible else "partial_draft",
        "mode": _mode_name(options),
        "partial": True,
        "reason": reason,
        "coverage": {**coverage, "placed_blocks": len(placed), "total_blocks": len(ctx.block_map),
                     "unresolved_blocks": len(unresolved)},
        "proven_infeasible": bool(proof_infeasible),
        "unresolved": explanation,
        "patterns": {s.section_id: list(s.active_days) for s in problem.sections},
    }
    return SolveResult(schedule=schedule, evaluation=evaluation, problem=problem, report=report)


def _conflict_free_subset(ctx: EngineContext, placements: dict, deadline: float) -> dict:
    """Greedily drop blocks from a violating timetable until no conflict remains.

    Used only as a last resort when CP-SAT is unavailable. Coverage findings
    (missing blocks) do not count as conflicts, so the returned subset is a
    usable incomplete draft. The original placements are never modified.
    """
    from .editing import broken_blocks
    from .models import Schedule
    from .verifier import verify_partial
    current = dict(placements)
    for _ in range(len(current) + 1):
        schedule = Schedule(ctx.p.problem_id, sorted(
            current.values(), key=lambda p: (p.offering_id, p.block_index)))
        summary = verify_partial(ctx.p, schedule)
        if not summary["conflict_violations"] or time.perf_counter() >= deadline:
            return current
        broken = set(broken_blocks(ctx, schedule))
        if not broken:
            # A conflict the block-level audit cannot attribute (for example a
            # gap-cap breach): drop the block on the most loaded section-day.
            counts: dict[tuple[str, str], int] = {}
            for key, place in current.items():
                for sid in ctx.block_map[key].section_ids:
                    counts[(sid, place.day)] = counts.get((sid, place.day), 0) + 1
            if not counts:
                return current
            worst = max(counts, key=counts.get)
            candidates = [k for k, p in current.items()
                          if worst[0] in ctx.block_map[k].section_ids and p.day == worst[1]]
            if not candidates:
                return current
            broken = {candidates[-1]}
        current.pop(min(broken), None)
    return current


def _placements_schedule(problem, placements):
    return Schedule(problem.problem_id, sorted(
        placements.values(), key=lambda p: (p.offering_id, p.block_index)))


def _cpsat_stats(result, budget: float) -> dict:
    stats = {
        "status": result.status,
        "budget_sec": round(budget, 2),
        "build_sec": round(result.build_seconds, 2),
        "solve_sec": round(result.solve_seconds, 2),
        "first_feasible_sec": (round(result.first_feasible_sec, 2)
                               if result.first_feasible_sec is not None else None),
        "branches": result.branches,
        "conflicts": result.conflicts,
        "optimal": result.status == cpsat.OPTIMAL,
    }
    if result.objective is not None:
        stats["objective"] = result.objective
    if result.best_bound is not None:
        stats["best_bound"] = result.best_bound
    if result.modelled:
        stats["modelled_terms"] = list(result.modelled)
    if result.unmodelled:
        stats["unmodelled_terms"] = list(result.unmodelled)
    if result.placements is not None and getattr(result, "changed", 0):
        stats["changed"] = result.changed
    return stats


def _coverage_stats(result) -> dict:
    return {
        "status": result.status,
        "solve_sec": round(result.solve_seconds, 2),
        "placed_blocks": result.covered_blocks,
        "total_blocks": result.total_blocks,
        "placed_hours": result.covered_hours,
        "optimal": result.status == cpsat.OPTIMAL,
        "complete_problem_infeasible": result.complete_problem_infeasible,
    }


def _custom_reserve(total: float) -> float:
    """Time kept back for the custom search/partial fallback.

    CP-SAT can spend its whole slice without returning a candidate. The custom
    engine must still get enough time to construct a timetable (or a
    conflict-free draft), otherwise the hybrid would be worse than custom-only.
    """
    return min(max(2.0, 0.3 * total), 12.0)


def _cpsat_budget(options: SolveOptions, remaining: float) -> float:
    """Share of the remaining budget for the CP-SAT feasibility model.

    Measured on the 27-section Studio workload, CP-SAT needs 10-17 s to find a
    complete week, while the maximum-coverage model is slower to reach full
    coverage. The feasibility model therefore gets the larger share, but the
    custom reserve is never handed to CP-SAT. Cloud benchmarks at a 30 s budget
    showed the split can leave the custom engine short on very large instances;
    hybrid therefore skips the probe there (see the ``use_cpsat`` gate).
    """
    total = options.time_limit_sec
    return max(2.0, min(0.6 * total, 45.0, remaining - _custom_reserve(total)))


def _solve_cpsat_only(problem: Problem, options: SolveOptions, start: float,
                      deadline: float) -> SolveResult:
    """CP-SAT only: optimize and return without ever invoking custom search."""
    if cpsat is None or not cpsat.available():
        raise SolveFailure(
            "CP-SAT only is selected but OR-Tools is not installed. Install the "
            "optional solver extra or enable the Orarium custom engine.",
            SOLVER_UNAVAILABLE)
    if not cpsat.applicable(problem):
        raise SolveFailure(
            "CP-SAT only is selected but this problem uses a policy the CP-SAT "
            "model does not cover. Enable Hybrid or the custom engine.",
            SOLVER_UNAVAILABLE)
    attempts: list[dict] = []
    assign_patterns(problem, seed=options.seed, variant=0)
    if options.locked and problem.rules.get("hard_4day", False):
        for section in problem.sections:
            section.active_days = list(problem.time_grid.days)
    try:
        ctx = EngineContext(problem, deadline=deadline)
    except TimeoutError as exc:
        raise SolveFailure(f"No complete starting schedule: {exc}.", TIMEOUT) from exc
    illegal = ctx.pin(options.locked)
    if illegal:
        raise SolveFailure(
            "Locked sessions are no longer legal: "
            + ", ".join(f"{oid} block {index + 1}" for oid, index in illegal[:10])
            + ". Unlock them or undo the data change.", PROTECTED_ILLEGAL,
            [{"code": "LOCK_ILLEGAL", "offering": oid, "block": index} for oid, index in illegal])
    issues = proofs(ctx)
    if issues:
        raise SolveFailure(
            "No complete timetable is possible with this data. "
            + " ".join(i["message"] for i in issues[:3]), PROVEN_INFEASIBLE, issues[:100])

    from .verifier import verify_summary
    budget = max(0.5, deadline - time.perf_counter())
    result = cpsat.solve_optimized(ctx, budget, seed=options.seed,
                                   worker_count=options.worker_count,
                                   stop_at_first_solution=options.first_valid)
    stats = _cpsat_stats(result, budget)
    attempts.append({"cpsat": dict(stats)})
    if result.status in (cpsat.FEASIBLE, cpsat.OPTIMAL) and result.placements is not None:
        evaluation = ctx.evaluate(result.placements)
        verification = verify_summary(problem, _placements_schedule(problem, result.placements))
        stats["verifier_findings"] = verification["hard_violations"]
        if evaluation.hard or verification["hard_violations"]:
            raise SolveFailure(
                "CP-SAT returned a placement that failed independent verification.",
                SOLVER_FAILURE, verification.get("violations", [])[:10])
        stats["hard"] = 0
        stats["soft"] = evaluation.soft
        solver_status = "optimal" if result.status == cpsat.OPTIMAL else "feasible"
        return _solve_result(
            problem, ctx, result.placements, options, start, attempts,
            {"algorithm": "cpsat", "cpsat": stats, "winning_attempt": {"cpsat": stats}},
            solver_status=solver_status)

    if result.status == cpsat.MODEL_INVALID:
        raise SolveFailure("CP-SAT rejected the generated model (model_invalid).",
                           SOLVER_FAILURE, [{"code": "CPSAT_MODEL_INVALID", "solver": "cpsat"}])

    if result.status == cpsat.INFEASIBLE:
        # With a soft four-day policy, or with locked sessions (which open every
        # day in the model), the model is complete and infeasibility is a proof.
        proven = not problem.rules.get("hard_4day", False) or bool(options.locked)
        remaining = deadline - time.perf_counter()
        coverage = None
        cov_stats = None
        if remaining >= 0.5:
            coverage = cpsat.solve_max_coverage(
                ctx, max(0.5, remaining), seed=options.seed + 2,
                worker_count=options.worker_count)
            cov_stats = _coverage_stats(coverage)
            stats["coverage"] = cov_stats
        if coverage is not None and coverage.placements:
            proof = proven and coverage.complete_problem_infeasible
            return _draft_result(
                problem, ctx, coverage.placements, options, start, attempts,
                {"algorithm": "cpsat-partial", "cpsat": stats}, coverage=cov_stats,
                proof_infeasible=proof,
                reason="proven_infeasible" if proof else "search_incomplete")
        if proven:
            raise SolveFailure(
                "CP-SAT proved that no timetable exists for this data and scope.",
                PROVEN_INFEASIBLE, [{"code": "CPSAT_INFEASIBLE", "solver": "cpsat"}])
        raise SolveFailure(
            "CP-SAT found no complete timetable. This does not prove that none exists.",
            SEARCH_INCOMPLETE)

    # UNKNOWN (time limit or no solution yet): use any remaining time for the
    # best conflict-free partial draft, never for the custom engine.
    remaining = deadline - time.perf_counter()
    if remaining >= 0.5:
        coverage = cpsat.solve_max_coverage(
            ctx, remaining, seed=options.seed + 2, worker_count=options.worker_count)
        cov_stats = _coverage_stats(coverage)
        stats["coverage"] = cov_stats
        if coverage.placements:
            if coverage.covered_blocks == len(ctx.blocks):
                evaluation = ctx.evaluate(coverage.placements)
                verification = verify_summary(
                    problem, _placements_schedule(problem, coverage.placements))
                if evaluation.hard == 0 and verification["hard_violations"] == 0:
                    stats["hard"] = 0
                    stats["soft"] = evaluation.soft
                    return _solve_result(
                        problem, ctx, coverage.placements, options, start, attempts,
                        {"algorithm": "cpsat", "cpsat": stats,
                         "winning_attempt": {"cpsat": stats}},
                        solver_status="feasible")
            proof = bool(coverage.complete_problem_infeasible)
            return _draft_result(
                problem, ctx, coverage.placements, options, start, attempts,
                {"algorithm": "cpsat-partial", "cpsat": stats}, coverage=cov_stats,
                proof_infeasible=proof,
                reason="proven_infeasible" if proof else "search_incomplete")
    raise SolveFailure(
        "CP-SAT did not find a complete timetable within the time limit. "
        "This does not prove that none exists.", TIMEOUT,
        [{"code": "CPSAT_NO_SOLUTION", "solver": "cpsat", "status": result.status}])


def solve(problem: Problem, options: SolveOptions | None = None) -> SolveResult:
    options = options or SolveOptions()
    from .validation import validate_problem
    errors = validate_problem(problem)
    if errors:
        raise ValueError("Invalid timetable problem: " + "; ".join(errors))
    if not math.isfinite(options.time_limit_sec) or options.time_limit_sec <= 0:
        raise ValueError("time_limit_sec must be finite and positive")
    if options.tabu_tenure <= 0 or options.neighborhood <= 0 or options.construct_restarts <= 0:
        raise ValueError("tabu tenure, neighborhood and construction restarts must be positive")
    if min(options.tabu_iterations, options.lns_iterations, options.sa_iterations) < 0:
        raise ValueError("search iteration counts cannot be negative")
    # Pattern selection is search state and must not mutate the caller's input.
    problem = copy.deepcopy(problem)
    start = time.perf_counter()
    deadline = start + options.time_limit_sec
    mode = options.mode if options.mode in MODES else (HYBRID if options.use_cpsat else CUSTOM)
    if mode == CPSAT:
        return _solve_cpsat_only(problem, options, start, deadline)
    # Reject impossible inputs before spending the search budget.
    try:
        ctx = EngineContext(problem, deadline=deadline)
    except TimeoutError as exc:
        raise SolveFailure(f"No complete starting schedule: {exc}.", TIMEOUT) from exc
    illegal = ctx.pin(options.locked)
    if illegal:
        raise SolveFailure(
            "Locked sessions are no longer legal: "
            + ", ".join(f"{oid} block {index + 1}" for oid, index in illegal[:10])
            + ". Unlock them or undo the data change.", PROTECTED_ILLEGAL,
            [{"code": "LOCK_ILLEGAL", "offering": oid, "block": index} for oid, index in illegal])
    issues = proofs(ctx)
    if issues:
        raise SolveFailure(
            "No complete starting schedule is possible with this data. "
            + " ".join(i["message"] for i in issues[:3]), PROVEN_INFEASIBLE, issues[:100])
    best: tuple[dict, EvalResult, Problem, dict] | None = None
    best_patterns: dict[str, list[str]] | None = None
    attempts: list[dict] = []
    cpsat_stats: dict | None = None
    cpsat_recorded = False
    # A conflict-free incomplete draft kept as a fallback: placements, context,
    # coverage statistics, and whether complete scheduling is proven impossible.
    partial: tuple[dict, EngineContext, dict, bool] | None = None

    use_cpsat = (
        mode != CUSTOM
        and cpsat is not None
        and options.use_cpsat
        and os.environ.get("ORARIUM_DISABLE_CPSAT", "") != "1"
        and cpsat.available()
        and cpsat.applicable(problem)
        and options.time_limit_sec >= 2.0
        # Short budgets at department scale: CP-SAT's model and first solution
        # consume the time the custom engine needs to construct a complete week.
        and not (options.time_limit_sec < 20.0 and len(ctx.block_map) > 50)
        # Measured cloud runs: CP-SAT-only timed out on 247-258 block instances
        # at 30 s and 60 s, while the same budget let the custom engine finish.
        # Hybrid therefore skips the CP-SAT probe below 120 s on large data and
        # spends the whole budget on the engine that can complete it. An
        # explicit `cpsat` mode is never gated.
        and not (mode == HYBRID and len(ctx.block_map) > 150
                 and options.time_limit_sec < 120.0)
    )
    if use_cpsat and time.perf_counter() < deadline:
        # A consistent day pattern must be set before building CP-SAT domains.
        assign_patterns(problem, seed=options.seed, variant=0)
        if options.locked and problem.rules.get("hard_4day", False):
            for section in problem.sections:
                section.active_days = list(problem.time_grid.days)
        try:
            cp_ctx = EngineContext(problem, deadline=deadline)
        except TimeoutError as exc:
            raise SolveFailure(f"No complete starting schedule: {exc}.", TIMEOUT) from exc
        illegal = cp_ctx.pin(options.locked)
        if illegal:
            raise SolveFailure(
                "Locked sessions are no longer legal: "
                + ", ".join(f"{oid} block {index + 1}" for oid, index in illegal[:10])
                + ". Unlock them or undo the data change.", PROTECTED_ILLEGAL,
                [{"code": "LOCK_ILLEGAL", "offering": oid, "block": index} for oid, index in illegal])
        complete_candidate: dict | None = None
        cp_result = None
        if any(not domain for domain in cp_ctx.domains.values()):
            # The day pattern left a block with no legal placement. The custom
            # loop already handles this case; CP-SAT would have an empty domain.
            cpsat_stats = {"status": "skipped", "reason": "empty_domains"}
        else:
            cp_budget = _cpsat_budget(options, deadline - time.perf_counter())
            cp_result = cpsat.solve_optimized(
                cp_ctx, cp_budget, seed=options.seed,
                worker_count=options.worker_count)
            cpsat_stats = _cpsat_stats(cp_result, cp_budget)
        if cp_result is not None and cp_result.status in (cpsat.FEASIBLE, cpsat.OPTIMAL) and cp_result.placements is not None:
            cp_eval = cp_ctx.evaluate(cp_result.placements)
            # The model must agree with the independent verifier; if they ever
            # disagree the candidate is rejected (never the check).
            from .verifier import verify_summary
            cp_verified = verify_summary(problem, _placements_schedule(problem, cp_result.placements))["hard_violations"]
            cpsat_stats["verifier_findings"] = cp_verified
            if cp_eval.hard == 0 and cp_verified == 0:
                cpsat_stats["hard"] = 0
                cpsat_stats["soft"] = cp_eval.soft
                complete_candidate = cp_result.placements
        elif cp_result is not None and cp_result.status == cpsat.INFEASIBLE and not problem.rules.get("hard_4day", False):
            # With a soft four-day policy the model is complete: the domains
            # carry every per-block rule and the model every cross-placement
            # rule, so CP-SAT infeasibility is a genuine proof.
            cpsat_stats["complete_model"] = "proven_infeasible"
            coverage = cpsat.solve_max_coverage(
                cp_ctx, max(1.0, deadline - time.perf_counter() - 0.3),
                seed=options.seed + 2, worker_count=options.worker_count)
            cpsat_stats["coverage"] = _coverage_stats(coverage)
            if coverage.placements:
                partial = (coverage.placements, cp_ctx, cpsat_stats["coverage"], True)
            else:
                raise SolveFailure(
                    "CP-SAT proved that no timetable exists for this data and scope.",
                    PROVEN_INFEASIBLE,
                    [{"code": "CPSAT_INFEASIBLE", "solver": "cpsat"}])
        elif cp_result is not None and cp_result.status == cpsat.UNKNOWN:
            # No complete candidate. Do not spend the remaining time on the
            # coverage model: the custom engine needs that budget to finish a
            # complete week (a 120 s cloud run that gave coverage 57 s returned
            # a partial draft, while the same custom budget alone completed).
            # If the custom search also fails, the final fallback builds a
            # conflict-free subset instead.
            cpsat_stats["coverage_skipped"] = "custom_engine_first"
        if complete_candidate is not None:
            cp_eval = cp_ctx.evaluate(complete_candidate)
            attempts.append({"cpsat": cpsat_stats})
            cpsat_recorded = True
            unmodelled_weight = sum(
                cp_ctx.weights.get(name, 0)
                for name in (cp_result.unmodelled if cp_result is not None else ()))
            optimal_same = (
                cp_result is not None and cp_result.status == cpsat.OPTIMAL
                and unmodelled_weight == 0)
            if optimal_same and not options.first_valid:
                # Optimality is proven for the same weighted objective, so
                # polishing cannot improve it. Return the verified incumbent.
                cpsat_stats["hard"] = 0
                cpsat_stats["soft"] = cp_eval.soft
                best = (complete_candidate, cp_eval, cp_ctx, {
                    "algorithm": "cpsat-optimal",
                    "cpsat": cpsat_stats,
                    "winning_attempt": {"cpsat": cpsat_stats},
                })
                best_patterns = {s.section_id: list(s.active_days) for s in problem.sections}
            elif options.first_valid or not options.polish:
                cpsat_stats["hard"] = 0
                cpsat_stats["soft"] = cp_eval.soft
                best = (complete_candidate, cp_eval, cp_ctx, {
                    "algorithm": "cpsat",
                    "solver_status": ("optimal" if cp_result is not None
                                      and cp_result.status == cpsat.OPTIMAL else "feasible"),
                    "cpsat": cpsat_stats,
                    "winning_attempt": {"cpsat": cpsat_stats},
                })
                best_patterns = {s.section_id: list(s.active_days) for s in problem.sections}
            else:
                polished, polished_eval, polish_stats = _polish_feasible(
                    cp_ctx, complete_candidate, cp_eval, options, deadline)
                cpsat_stats["polish"] = dict(polish_stats)
                # The CP-SAT candidate is verified. Keep it if polishing somehow
                # ended in a state the verifier rejects (evaluator disagreement)
                # or scored worse: a verified incumbent is never lost.
                polished_verified = verify_summary(
                    problem, _placements_schedule(problem, polished))["hard_violations"]
                if polished_verified or _rank(polished_eval) > _rank(cp_eval):
                    if polished_verified:
                        cpsat_stats["polish_rejected_verifier_findings"] = polished_verified
                    polished, polished_eval = complete_candidate, cp_eval
                cpsat_stats["hard"] = 0
                cpsat_stats["soft"] = polished_eval.soft
                best = (polished, polished_eval, cp_ctx, {
                    "algorithm": "cpsat-then-polish",
                    "cpsat": cpsat_stats,
                    "winning_attempt": {"cpsat": cpsat_stats, "sa": polish_stats.get("sa")},
                })
                best_patterns = {s.section_id: list(s.active_days) for s in problem.sections}
        if use_cpsat and cpsat_stats is not None and not cpsat_recorded:
            attempts.append({"cpsat": cpsat_stats})
            cpsat_recorded = True
        if partial is not None and best is None and partial[3]:
            # Complete scheduling is proven impossible: return the best draft
            # now rather than spending the rest of the budget on a futile search.
            return _draft_result(problem, partial[1], partial[0], options, start, attempts,
                                 {"algorithm": "cpsat-partial"}, coverage=partial[2],
                                 proof_infeasible=True, reason="proven_infeasible")

    restarts = max(1, options.restarts)
    variants = max(1, options.pattern_variants)
    total_attempts = restarts * variants
    attempt_no = 0

    for variant in range(variants):
        if best is not None:
            break
        for restart in range(restarts):
            if time.perf_counter() >= deadline:
                break
            attempt_no += 1
            # Reset/assign the 4-day patterns for this attempt.
            assign_patterns(problem, seed=options.seed + restart * 997, variant=variant)
            if options.locked and problem.rules.get("hard_4day", False):
                # A day pattern must not exclude a locked placement; the verifier
                # still enforces the day limit.
                for section in problem.sections:
                    section.active_days = list(problem.time_grid.days)
            try:
                ctx = EngineContext(problem, deadline=deadline)
                ctx.pin(options.locked)
            except TimeoutError:
                attempts.append({"attempt": attempt_no, "error": "domain_time_limit"})
                break
            pre = ctx.precheck()
            if pre["empty_domains"]:
                attempts.append({"attempt": attempt_no, "variant": variant, "restart": restart,
                                 "error": "empty_domains", "precheck": pre})
                continue

            initial = ctx.construct(
                seed=options.seed + restart * 997 + variant * 13,
                max_restarts=options.construct_restarts,
                deadline=deadline,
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

            # Explicit 35% Tabu / 45% LNS / 20% SA budget. A small extra Tabu
            # repair slice is taken from the LNS share when hard conflicts remain.
            tabu_deadline = min(attempt_deadline, attempt_start + 0.35 * budget)
            tabu_placements, tabu_eval, tabu_stats = tabu_search(ctx, initial, options, tabu_deadline)
            if tabu_eval.hard > 0:
                fix_now = time.perf_counter()
                fix_deadline = min(
                    attempt_deadline,
                    fix_now + 0.10 * budget,
                )
                tabu_placements, tabu_eval, fix_stats = tabu_search(
                    ctx, tabu_placements, options, fix_deadline
                )
                tabu_stats["hard_fix_iterations"] = fix_stats["iterations"]

            use_sa = options.use_sa
            if use_sa:
                lns_deadline = min(attempt_deadline, time.perf_counter() + 0.45 * budget)
            else:
                lns_deadline = attempt_deadline
            lns_placements, lns_eval, lns_stats = lns(ctx, tabu_placements, options, lns_deadline)
            chosen_placements, chosen_eval = lns_placements, lns_eval
            sa_eval = None
            sa_stats: dict = {}
            if use_sa and not _first_valid(ctx, options, chosen_placements, chosen_eval):
                sa_placements, sa_eval, sa_stats = simulated_annealing(
                    ctx, lns_placements, options, attempt_deadline
                )
                if _rank(sa_eval) < _rank(chosen_eval):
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
            if _first_valid(ctx, options, chosen_placements, chosen_eval):
                return _solve_result(problem, ctx, chosen_placements, options, start, attempts,
                                     {"attempt": attempt_no, "variant": variant, "restart": restart,
                                      "winning_attempt": attempts[-1]})
            if best is None or _rank(chosen_eval) < _rank(best[1]):
                best = (chosen_placements, chosen_eval, ctx, {"attempt": attempt_no,
                                                              "variant": variant,
                                                              "restart": restart,
                                                              "winning_attempt": attempts[-1]})
                best_patterns = {s.section_id: list(s.active_days) for s in problem.sections}
        if time.perf_counter() >= deadline:
            break

    if best is None:
        if partial is not None:
            return _draft_result(problem, partial[1], partial[0], options, start, attempts,
                                 {"algorithm": "cpsat-partial"}, coverage=partial[2],
                                 proof_infeasible=partial[3],
                                 reason="proven_infeasible" if partial[3] else "search_incomplete")
        empty = {key for attempt in attempts for key in attempt.get("precheck", {}).get("empty_domains", {})}
        detail = (" No eligible time or room for: " + ", ".join(f"{oid} block {index}" for oid, index in sorted(empty)[:10])
                  + ". Check room capacity and availability windows.") if empty else " Check availability, capacity, and the time limit."
        raise SolveFailure("No complete starting schedule was found within the available search." + detail,
                           TIMEOUT if time.perf_counter() >= deadline else SEARCH_INCOMPLETE)

    # Restore the patterns belonging to the winning variant.
    if best_patterns is not None:
        for section in problem.sections:
            if section.section_id in best_patterns:
                section.active_days = list(best_patterns[section.section_id])

    placements, best_eval, ctx, stats = best
    if best_eval.hard > 0:
        # The custom search never reached a conflict-free week. Return the best
        # usable result instead of discarding everything: the CP-SAT draft when
        # there is one, otherwise a conflict-free subset of this incumbent.
        if partial is not None:
            return _draft_result(problem, partial[1], partial[0], options, start, attempts,
                                 {"algorithm": "cpsat-partial"}, coverage=partial[2],
                                 proof_infeasible=partial[3],
                                 reason="proven_infeasible" if partial[3] else "search_incomplete")
        subset = _conflict_free_subset(ctx, placements, deadline + 2.0)
        if subset and len(subset) < len(placements):
            return _draft_result(problem, ctx, subset, options, start, attempts,
                                 {"algorithm": "custom-partial"},
                                 coverage={"status": "heuristic", "optimal": False,
                                           "complete_problem_infeasible": False},
                                 reason="search_incomplete")
        return _solve_result(problem, ctx, placements, options, start, attempts, stats,
                             solver_status=stats.get("solver_status"))
    placements = polish_early_starts(
        ctx, placements, time.perf_counter() + min(3.0, 0.1 * options.time_limit_sec))
    return _solve_result(problem, ctx, placements, options, start, attempts, stats,
                         solver_status=stats.get("solver_status"))


def _solve_result(problem, ctx, placements, options, start, attempts, stats,
                  solver_status: str | None = None):
    # Incremental scores omit detailed metrics; rebuild them for the final result.
    evaluation = ctx.evaluate(placements)
    schedule = _schedule(ctx, placements, options, {
        "elapsed_sec": round(time.perf_counter() - start, 3),
        "attempts": attempts,
        **stats,
    })
    schedule.metrics = evaluation.to_dict()
    from .verifier import verify_summary
    verification = verify_summary(problem, schedule)
    verified = verification["hard_violations"] == 0
    if solver_status is None:
        if stats.get("algorithm") == "cpsat-optimal":
            solver_status = "optimal"
        solver_status = solver_status or ("feasible" if verified else "violations")
    report = {
        "elapsed_sec": round(time.perf_counter() - start, 3),
        "attempts": attempts,
        "precheck": ctx.precheck(),
        "evaluation": evaluation.to_dict(),
        "verification": verification,
        "status": "verified_feasible" if verified else "violations",
        "solver_status": solver_status,
        "mode": _mode_name(options),
        "profile": options.profile,
        "patterns": {s.section_id: list(s.active_days) for s in problem.sections},
    }
    return SolveResult(schedule=schedule, evaluation=evaluation, problem=problem, report=report)
