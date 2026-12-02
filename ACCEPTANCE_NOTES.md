# Acceptance notes

Measured results, unconfirmed university policies and what real department data must provide before a timetable can be accepted. Last updated 2026-12-03.

Everything below was measured on demo, seed or synthetic data. **No official department dataset has been loaded and no advisor has accepted a timetable.**

## Measured results

Machine: AMD Ryzen 5 7430U (12 threads), Python 3.12. The solver was run with one restart, one day pattern and simulated annealing enabled, the same settings the Studio server uses.

### Bundled seed (22 sections, 180 offerings, 245 blocks, 78 teachers, 16 rooms)

As stored, the seed is **proven infeasible**: shared allocations CSC 341 and CSL 341 have a combined section strength of 75, and eligible rooms have a placeholder capacity of 50. For measurement only, attendance of those two allocations was set to 50 in memory. The stored data was not changed.

| Seed | Time (120 s limit) | Hard violations | Soft score | Student gap periods | Sections on 4 days / 5 days |
|---:|---:|---:|---:|---:|---:|
| 42 | 66.5 s | 0 | 9093 | 0 | 13 / 9 |
| 1 | 63.2 s | 0 | 9180 | 2 | 10 / 12 |
| 7 | 63.2 s | 0 | 9305 | 1 | 13 / 9 |

The four-day week is a soft target. At this size, 9 to 12 of 22 sections used the five-day fallback.

Closing one room for one occupied period and allowing only the affected block to move was refused as proven infeasible: no free time or room existed without moving a protected session. The coordinator has to widen the scope in that case.

### 26-section synthetic fixture (52 offerings, 105 blocks)

As stored, the fixture is **proven infeasible**: one teacher has six 3-hour labs and a 5-hour daily cap, so at most five labs fit in a five-day week. With that teacher's daily cap set to 6 in memory:

- Seeds 1, 2, 3, 42 and 99 all reached zero hard violations, in about 6 s with an 8 s limit and about 16 s with a 30 s limit.
- Soft score 4386 to 4680; no student gaps; every section stayed within four days except one section in one seed.
- After a new teacher absence, selective regeneration changed one block (proven minimal) in 0.7 s. With a five-block section scope it changed one block in 1.9 s. Nothing outside the scope moved.

### `dataset/synthetic_timetable_dataset.clean.json` (18 sections, 97 offerings)

As stored, it is **proven infeasible**: section BSCS 3A needs 18 hours but its visiting faculty windows leave 15. The pre-ITC engine (commit `c9f6723^`) leaves four section clashes on the same data. On a copy with two visiting-faculty windows widened to the full day, both the pre-ITC and current engines reached zero hard violations on seeds 1, 2 and 42. No lost departmental behaviour was found in that comparison. The intentional difference is that the four-day week is now a preference rather than a hard rule.

## What "infeasible" and "incomplete" mean

- **Proven infeasible** means a necessary condition fails; no timetable exists for the data as entered.
- Passing pre-flight does **not** prove that a timetable exists. Some impossible inputs are only discovered by search and are then reported as incomplete or timed out.

## Policies that still need confirmation

Approved default: Monday–Friday, nine hourly periods from 8:30 AM to 5:30 PM (45 a week); four teaching days are a soft section preference. The seed and synthetic fixture list each period as 55 minutes of class (the last ends 5:25 PM).

| Question | Current behaviour |
|---|---|
| Are teacher weekly and daily caps mandatory? | Studio-compiled problems treat both as hard. |
| Approved lab windows, Friday prayer, CSP/event periods and any lunch rule | Entered by the operator; no break is assumed. |
| Must a course's weekly sessions fall on different days, and may theory use other patterns? | Distinct days are enforced for split courses; patterns are editable per allocation. |
| May theory use the last period? | Allowed, with a penalty. |
| Section-specific events, co-teachers and course precedence | Not enforced. |

## Needed before real acceptance

1. Actual enrollment for every section and an explicit total for every shared allocation.
2. Actual room and lab capacities, features and closures.
3. Final course, teacher, section and workload allocations.
4. Teacher availability, commitments and preferences, including visiting-faculty windows.
5. A pre-flight with no findings, then verified runs on several seeds.
6. Advisor review of a sample week and confirmation of the rules above.
