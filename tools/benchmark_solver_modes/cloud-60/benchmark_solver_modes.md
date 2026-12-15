# Scheduling-engine benchmark

Seed 42 · budget 60.0 s per run · profiles cloud · CP-SAT available: True

| Dataset | Mode | Profile | Status | Placed | Missing | Hard | Gaps | >2 gaps | 5-day | Pref misses | t-first (s) | Total (s) | Peak RSS (MB) | Objective | Repair (s/moves) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| assignment-3 | hybrid | cloud | feasible | 258/258 | 0 | 0 | 9 | 0 | 7 | 5 | 37.847 | 40.951 | 134.5 | None | 2.592/0 |
| assignment-3 | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 60.134 | 1073.9 | None | None/None |
| assignment-3 | custom | cloud | feasible | 258/258 | 0 | 0 | 9 | 0 | 7 | 5 | 40.965 | 43.027 | 875.0 | None | 2.123/0 |
| official-fall-2026 | hybrid | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 72 | 1.536 | 33.043 | 870.9 | None | 5.502/0 |
| official-fall-2026 | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 60.148 | 1454.6 | None | None/None |
| official-fall-2026 | custom | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 68 | 0.935 | 32.971 | 1156.6 | None | 2.35/0 |

## Summary

| Mode | Runs | Complete verified | Mean gaps | Mean >2 gaps | Mean total (s) | Mean peak RSS (MB) | Optimal reports |
|---|---|---|---|---|---|---|---|
| hybrid | 2 | 2 | 4.5 | 0.0 | 37.0 | 502.7 | 0 |
| cpsat | 2 | 0 | None | None | 60.14 | 1264.2 | 0 |
| custom | 2 | 2 | 4.5 | 0.0 | 38.0 | 1015.8 | 0 |

**Recommended mode from this evidence:** `hybrid` (ranking: hybrid > custom > cpsat).

## Interpretation

- Ranking is by complete verified runs first, then mean student gaps, then mean time. Hybrid and custom finished 2 and 2 runs complete respectively; the tie-break favoured `hybrid`, so treat hybrid and custom as equivalent on this evidence and choose by budget and environment.
- `cpsat` alone timed out on 2 run(s) at this budget. Its complete model is the strongest result (real optimality proofs) on small instances, but it needs a longer budget to reach a first solution at department scale.
- 0 run(s) returned a conflict-free partial draft (0 hard violations, some classes missing); those are never a final timetable.
- Peak RSS is the maximum sampled during a run and is not returned to the OS between runs in the same process, so later rows can look larger; the cloud profile keeps one CP-SAT worker and can cap memory with `ORARIUM_CPSAT_MAX_MEMORY_MB`.
