# Scheduling-engine benchmark

Seed 101 · budget 60.0 s per run · profiles cloud · CP-SAT available: True

| Dataset | Mode | Profile | Status | Placed | Missing | Hard | Gaps | >2 gaps | 5-day | Pref misses | t-first (s) | Total (s) | Peak RSS (MB) | Objective | Repair (s/moves) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| official-fall-2026 | hybrid | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 79 | 0.981 | 33.369 | 144.4 | None | 2.878/0 |
| official-fall-2026 | custom | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 79 | 1.118 | 33.405 | 187.5 | None | 2.269/0 |

## Summary

| Mode | Runs | Complete verified | Mean gaps | Mean >2 gaps | Mean total (s) | Mean peak RSS (MB) | Optimal reports |
|---|---|---|---|---|---|---|---|
| hybrid | 1 | 1 | 0.0 | 0.0 | 33.37 | 144.4 | 0 |
| custom | 1 | 1 | 0.0 | 0.0 | 33.41 | 187.5 | 0 |

**Recommended mode from this evidence:** `hybrid` (ranking: hybrid > custom).

## Interpretation

- Ranking is by complete verified runs first, then mean student gaps, then mean time. Hybrid and custom finished 1 and 1 runs complete respectively; the tie-break favoured `hybrid`, so treat hybrid and custom as equivalent on this evidence and choose by budget and environment.
- `cpsat` alone timed out on 0 run(s) at this budget. Its complete model is the strongest result (real optimality proofs) on small instances, but it needs a longer budget to reach a first solution at department scale.
- 0 run(s) returned a conflict-free partial draft (0 hard violations, some classes missing); those are never a final timetable.
- Peak RSS is the maximum sampled during a run and is not returned to the OS between runs in the same process, so later rows can look larger; the cloud profile keeps one CP-SAT worker and can cap memory with `ORARIUM_CPSAT_MAX_MEMORY_MB`.
