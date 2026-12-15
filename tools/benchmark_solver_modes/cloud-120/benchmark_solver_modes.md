# Scheduling-engine benchmark

Seed 42 · budget 120.0 s per run · profiles cloud · CP-SAT available: True

| Dataset | Mode | Profile | Status | Placed | Missing | Hard | Gaps | >2 gaps | 5-day | Pref misses | t-first (s) | Total (s) | Peak RSS (MB) | Objective | Repair (s/moves) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| assignment-3 | hybrid | cloud | partial_draft | 257/258 | 1 | 0 | 5 | 0 | 6 | 8 | 119.404 | 119.416 | 1094.8 | None | 0.157/None |
| assignment-3 | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 120.581 | 1093.8 | None | None/None |
| assignment-3 | custom | cloud | partial_draft | 257/258 | 1 | 0 | 2 | 0 | 6 | 5 | 68.176 | 64.976 | 957.9 | None | 0.161/None |
| official-fall-2026 | hybrid | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 91 | 111.483 | 118.97 | 1469.3 | None | 3.168/0 |
| official-fall-2026 | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 120.139 | 1469.3 | None | None/None |
| official-fall-2026 | custom | cloud | feasible | 247/247 | 0 | 0 | 4 | 0 | 1 | 58 | 0.927 | 60.331 | 1183.2 | None | 2.234/0 |

## Summary

| Mode | Runs | Complete verified | Mean gaps | Mean >2 gaps | Mean total (s) | Mean peak RSS (MB) | Optimal reports |
|---|---|---|---|---|---|---|---|
| hybrid | 2 | 1 | 0.0 | 0.0 | 119.19 | 1282.0 | 0 |
| cpsat | 2 | 0 | None | None | 120.36 | 1281.5 | 0 |
| custom | 2 | 1 | 4.0 | 0.0 | 62.65 | 1070.5 | 0 |

**Recommended mode from this evidence:** `hybrid` (ranking: hybrid > custom > cpsat).

## Interpretation

- Ranking is by complete verified runs first, then mean student gaps, then mean time. Hybrid and custom finished 1 and 1 runs complete respectively; the tie-break favoured `hybrid`, so treat hybrid and custom as equivalent on this evidence and choose by budget and environment.
- `cpsat` alone timed out on 2 run(s) at this budget. Its complete model is the strongest result (real optimality proofs) on small instances, but it needs a longer budget to reach a first solution at department scale.
- 2 run(s) returned a conflict-free partial draft (0 hard violations, some classes missing); those are never a final timetable.
- Peak RSS is the maximum sampled during a run and is not returned to the OS between runs in the same process, so later rows can look larger; the cloud profile keeps one CP-SAT worker and can cap memory with `ORARIUM_CPSAT_MAX_MEMORY_MB`.
