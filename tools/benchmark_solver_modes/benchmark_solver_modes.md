# Scheduling-engine benchmark

Seed 42 · budget 15.0 s per run · profiles local, cloud · CP-SAT available: True

| Dataset | Mode | Profile | Status | Placed | Missing | Hard | Gaps | >2 gaps | 5-day | Pref misses | t-first (s) | Total (s) | Peak RSS (MB) | Objective | Repair (s/moves) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| small-synthetic | hybrid | local | feasible | 11/11 | 0 | 0 | 0 | 0 | 0 | 0 | 0.14 | 12.897 | 222.4 | 224 | 1.262/0 |
| small-synthetic | cpsat | local | feasible | 11/11 | 0 | 0 | 0 | 0 | 0 | 0 | 0.15 | 15.255 | 248.6 | 224 | 0.052/0 |
| small-synthetic | custom | local | feasible | 11/11 | 0 | 0 | 0 | 0 | 0 | 0 | 0.009 | 8.01 | 222.8 | None | 1.403/0 |
| small-synthetic | hybrid | cloud | feasible | 11/11 | 0 | 0 | 0 | 0 | 0 | 0 | 0.18 | 9.011 | 222.8 | 224 | 0.317/0 |
| small-synthetic | cpsat | cloud | feasible | 11/11 | 0 | 0 | 0 | 0 | 0 | 0 | 0.18 | 15.043 | 192.8 | 224 | 0.047/0 |
| small-synthetic | custom | cloud | feasible | 11/11 | 0 | 0 | 0 | 0 | 0 | 0 | 0.009 | 7.927 | 192.8 | None | 1.37/0 |
| assignment-3 | hybrid | local | partial_draft | 257/258 | 1 | 0 | 4 | 0 | 6 | 6 | 14.298 | 13.919 | 224.6 | None | 0.205/None |
| assignment-3 | cpsat | local | timeout | -/- | - | - | - | - | - | - | None | 15.69 | 889.7 | None | None/None |
| assignment-3 | custom | local | feasible | 258/258 | 0 | 0 | 15 | 1 | 4 | 6 | 13.896 | 15.569 | 778.8 | None | 2.045/0 |
| assignment-3 | hybrid | cloud | feasible | 258/258 | 0 | 0 | 15 | 1 | 4 | 6 | 13.891 | 15.4 | 771.5 | None | 2.549/0 |
| assignment-3 | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 15.224 | 1009.7 | None | None/None |
| assignment-3 | custom | cloud | partial_draft | 257/258 | 1 | 0 | 4 | 0 | 6 | 6 | 13.852 | 13.942 | 951.4 | None | 0.202/None |
| official-fall-2026 | hybrid | local | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 85 | 1.047 | 12.477 | 949.1 | None | 2.863/0 |
| official-fall-2026 | cpsat | local | timeout | -/- | - | - | - | - | - | - | None | 14.718 | 1182.2 | None | None/None |
| official-fall-2026 | custom | local | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 85 | 0.954 | 12.516 | 1015.6 | None | 2.408/0 |
| official-fall-2026 | hybrid | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 85 | 0.924 | 12.444 | 1007.4 | None | 2.92/0 |
| official-fall-2026 | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 14.749 | 1183.7 | None | None/None |
| official-fall-2026 | custom | cloud | feasible | 247/247 | 0 | 0 | 0 | 0 | 0 | 85 | 0.929 | 12.501 | 1015.9 | None | 2.417/0 |
| official-strict | hybrid | local | feasible | 247/247 | 0 | 0 | 3 | 0 | 0 | 92 | 8.475 | 14.57 | 1012.9 | None | 2.316/0 |
| official-strict | cpsat | local | timeout | -/- | - | - | - | - | - | - | None | 15.219 | 1564.7 | None | None/None |
| official-strict | custom | local | feasible | 247/247 | 0 | 0 | 3 | 0 | 0 | 92 | 8.536 | 14.671 | 1244.9 | None | 1.65/0 |
| official-strict | hybrid | cloud | feasible | 247/247 | 0 | 0 | 3 | 0 | 0 | 92 | 8.547 | 14.57 | 1242.9 | None | 2.292/0 |
| official-strict | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 14.908 | 1570.9 | None | None/None |
| official-strict | custom | cloud | feasible | 247/247 | 0 | 0 | 3 | 0 | 0 | 92 | 8.473 | 14.622 | 1381.4 | None | 1.614/0 |
| restricted-faculty | hybrid | local | feasible | 247/247 | 0 | 0 | 4 | 0 | 0 | 89 | 0.782 | 12.77 | 1381.4 | None | 2.636/0 |
| restricted-faculty | cpsat | local | timeout | -/- | - | - | - | - | - | - | None | 15.596 | 1381.6 | None | None/None |
| restricted-faculty | custom | local | feasible | 247/247 | 0 | 0 | 4 | 0 | 0 | 89 | 0.785 | 12.821 | 1294.9 | None | 2.304/0 |
| restricted-faculty | hybrid | cloud | feasible | 247/247 | 0 | 0 | 4 | 0 | 0 | 89 | 0.798 | 12.79 | 1294.9 | None | 2.647/0 |
| restricted-faculty | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 15.434 | 1294.9 | None | None/None |
| restricted-faculty | custom | cloud | feasible | 247/247 | 0 | 0 | 4 | 0 | 0 | 89 | 0.784 | 12.885 | 1294.9 | None | 2.284/0 |
| capacity-stress | hybrid | local | partial_draft | 245/247 | 2 | 0 | 14 | 0 | 9 | 87 | 13.846 | 13.837 | 1294.9 | None | 0.171/None |
| capacity-stress | cpsat | local | timeout | -/- | - | - | - | - | - | - | None | 15.616 | 1293.9 | None | None/None |
| capacity-stress | custom | local | partial_draft | 245/247 | 2 | 0 | 14 | 0 | 9 | 86 | 13.824 | 13.889 | 1293.9 | None | 0.135/None |
| capacity-stress | hybrid | cloud | partial_draft | 245/247 | 2 | 0 | 14 | 0 | 9 | 86 | 13.886 | 13.901 | 1293.9 | None | 0.165/None |
| capacity-stress | cpsat | cloud | timeout | -/- | - | - | - | - | - | - | None | 15.612 | 1293.9 | None | None/None |
| capacity-stress | custom | cloud | partial_draft | 245/247 | 2 | 0 | 14 | 0 | 9 | 86 | 13.845 | 13.898 | 1293.9 | None | 0.136/None |
| proven-infeasible | hybrid | local | proven_infeasible | -/- | - | - | - | - | - | - | None | 0.001 | 1293.9 | None | None/None |
| proven-infeasible | cpsat | local | proven_infeasible | -/- | - | - | - | - | - | - | None | 0.0 | 1293.9 | None | None/None |
| proven-infeasible | custom | local | proven_infeasible | -/- | - | - | - | - | - | - | None | 0.0 | 1293.9 | None | None/None |
| proven-infeasible | hybrid | cloud | proven_infeasible | -/- | - | - | - | - | - | - | None | 0.0 | 1293.9 | None | None/None |
| proven-infeasible | cpsat | cloud | proven_infeasible | -/- | - | - | - | - | - | - | None | 0.0 | 1293.9 | None | None/None |
| proven-infeasible | custom | cloud | proven_infeasible | -/- | - | - | - | - | - | - | None | 0.0 | 1293.9 | None | None/None |

## Summary

| Mode | Runs | Complete verified | Mean gaps | Mean >2 gaps | Mean total (s) | Mean peak RSS (MB) | Optimal reports |
|---|---|---|---|---|---|---|---|
| hybrid | 14 | 9 | 3.22 | 0.11 | 11.33 | 964.8 | 0 |
| cpsat | 14 | 2 | 0.0 | 0.0 | 13.08 | 1121.0 | 0 |
| custom | 14 | 9 | 3.22 | 0.11 | 10.95 | 1040.6 | 0 |

**Recommended mode from this evidence:** `custom` (ranking: custom > hybrid > cpsat).

## Interpretation

- Ranking is by complete verified runs first, then mean student gaps, then mean time. Hybrid and custom finished 9 and 9 runs complete respectively; the tie-break favoured `custom`, so treat hybrid and custom as equivalent on this evidence and choose by budget and environment.
- `cpsat` alone timed out on 10 run(s) at this budget. Its complete model is the strongest result (real optimality proofs) on small instances, but it needs a longer budget to reach a first solution at department scale.
- 6 run(s) returned a conflict-free partial draft (0 hard violations, some classes missing); those are never a final timetable.
- Peak RSS is the maximum sampled during a run and is not returned to the OS between runs in the same process, so later rows can look larger; the cloud profile keeps one CP-SAT worker and can cap memory with `ORARIUM_CPSAT_MAX_MEMORY_MB`.
