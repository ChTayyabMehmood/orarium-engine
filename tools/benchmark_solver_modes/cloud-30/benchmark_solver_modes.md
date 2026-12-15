# Scheduling-engine benchmark

Seed 42 · budget 30.0 s per run · profiles cloud · CP-SAT available: True

| Dataset | Mode | Profile | Status | Placed | Missing | Hard | Gaps | >2 gaps | 5-day | Pref misses | t-first (s) | Total (s) | Peak RSS (MB) | Objective | Repair (s/moves) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| small-synthetic | hybrid | cloud | feasible | 11/11 | 0 | 0 | 0 | 0 | 0 | 0 | 0.18 | 18.011 | 122.1 | 224 | 0.304/0 |
| small-synthetic | cpsat | cloud | optimal | 11/11 | 0 | 0 | 0 | 0 | 0 | 0 | 0.17 | 27.985 | 123.0 | 224 | 0.046/0 |
| small-synthetic | custom | cloud | feasible | 11/11 | 0 | 0 | 0 | 0 | 0 | 0 | 0.009 | 12.975 | 121.2 | None | 1.345/0 |
| assignment-3 | hybrid | cloud | feasible | 258/258 | 0 | 0 | 9 | 0 | 7 | 5 | 22.318 | 25.545 | 152.7 | None | 2.519/0 |
| assignment-3 | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 30.13 | 1075.2 | None | None/None |
| assignment-3 | custom | cloud | feasible | 258/258 | 0 | 0 | 9 | 0 | 7 | 5 | 22.347 | 25.476 | 915.7 | None | 2.095/0 |
| official-fall-2026 | hybrid | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 77 | 0.93 | 19.527 | 912.0 | None | 2.923/0 |
| official-fall-2026 | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 30.395 | 1457.4 | None | None/None |
| official-fall-2026 | custom | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 77 | 0.932 | 19.663 | 896.2 | None | 2.139/0 |
| official-strict | hybrid | cloud | feasible | 247/247 | 0 | 0 | 1 | 0 | 1 | 85 | 10.197 | 22.089 | 882.8 | None | 3.078/0 |
| official-strict | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 30.088 | 1827.9 | None | None/None |
| official-strict | custom | cloud | feasible | 247/247 | 0 | 0 | 3 | 0 | 1 | 82 | 10.061 | 22.001 | 1636.9 | None | 1.797/0 |
| restricted-faculty | hybrid | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 80 | 0.819 | 19.362 | 1635.9 | None | 2.434/0 |
| restricted-faculty | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 30.112 | 1640.4 | None | None/None |
| restricted-faculty | custom | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 80 | 0.811 | 19.409 | 1640.4 | None | 2.088/0 |
| capacity-stress | hybrid | cloud | feasible | 247/247 | 0 | 0 | 11 | 1 | 8 | 80 | 16.901 | 25.121 | 1055.7 | None | 2.077/0 |
| capacity-stress | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 30.085 | 1052.8 | None | None/None |
| capacity-stress | custom | cloud | feasible | 247/247 | 0 | 0 | 11 | 1 | 8 | 80 | 16.801 | 25.493 | 1052.8 | None | 1.745/0 |
| proven-infeasible | hybrid | cloud | proven_infeasible | -/- | - | - | - | - | - | - | None | 0.0 | 1052.8 | None | None/None |
| proven-infeasible | cpsat | cloud | proven_infeasible | -/- | - | - | - | - | - | - | None | 0.0 | 1052.8 | None | None/None |
| proven-infeasible | custom | cloud | proven_infeasible | -/- | - | - | - | - | - | - | None | 0.0 | 1052.8 | None | None/None |

## Summary

| Mode | Runs | Complete verified | Mean gaps | Mean >2 gaps | Mean total (s) | Mean peak RSS (MB) | Optimal reports |
|---|---|---|---|---|---|---|---|
| hybrid | 7 | 6 | 3.5 | 0.17 | 18.52 | 830.6 | 0 |
| cpsat | 7 | 1 | 0.0 | 0.0 | 25.54 | 1175.6 | 1 |
| custom | 7 | 6 | 3.83 | 0.17 | 17.86 | 1045.1 | 0 |

**Recommended mode from this evidence:** `hybrid` (ranking: hybrid > custom > cpsat).

## Interpretation

- Ranking is by complete verified runs first, then mean student gaps, then mean time. Hybrid and custom finished 6 and 6 runs complete respectively; the tie-break favoured `hybrid`, so treat hybrid and custom as equivalent on this evidence and choose by budget and environment.
- `cpsat` alone timed out on 5 run(s) at this budget. Its complete model is the strongest result (real optimality proofs) on small instances, but it needs a longer budget to reach a first solution at department scale.
- 0 run(s) returned a conflict-free partial draft (0 hard violations, some classes missing); those are never a final timetable.
- Peak RSS is the maximum sampled during a run and is not returned to the OS between runs in the same process, so later rows can look larger; the cloud profile keeps one CP-SAT worker and can cap memory with `ORARIUM_CPSAT_MAX_MEMORY_MB`.
