# Acceptance notes

Measured results, unconfirmed university policies and what real department data must provide before a timetable can be accepted. Last updated 2026-12-12.

Most measurements below are on fictional or synthetic data. One official Fall 2026 workbook has now been converted and studied; **no advisor has signed off a timetable, and teacher availability, strengths and room capacities still need confirmation.**

## Official Fall 2026 workbook

`datasets/official/` contains the real BS(CS&IT) workbook, its converted 23-section dataset and the before/after evidence. The original timetable verified with zero hard violations and 77 student gaps. With visiting teachers' current classes kept in place, the generated week had zero hard violations, 7 student gaps (no section above the 2-gap target) and zero visiting-teacher wish misses in 23.9 s. See [the full study](../datasets/official/README.md).

Everything else below was measured on fictional or synthetic data.

## Measured results

Machine: AMD Ryzen 5 7430U (12 threads), Python 3.12. One restart, one day pattern and simulated annealing, as the Studio server runs it, with a 30 s limit (runs finished in 16–19 s). Each pair differs only in the early-start preference.

A *short day* is a section day with four or fewer teaching hours. *Late* means its first class starts at 10:30 or later. *Idle* counts empty periods, closed ones included, between a section's first and last class of each day, summed over all days.

### Fictional sample department, `frontend/data/seed.json` (12 sections, 71 allocations, 115 blocks, 28 teachers, 13 rooms)

| Seed | Early-start preference | Violations | Short days | Late | Starting 12:30 or later | Idle | Sections on 5 days |
|---:|---|---:|---:|---:|---:|---:|---:|
| 42 | on | 0 | 23 | 0 | 0 | 4 | 0 |
| 42 | off | 0 | 24 | 10 | 6 | 1 | 0 |
| 1 | on | 0 | 17 | 2 | 1 | 2 | 0 |
| 1 | off | 0 | 24 | 10 | 8 | 1 | 0 |
| 7 | on | 0 | 15 | 2 | 0 | 3 | 0 |
| 7 | off | 0 | 30 | 16 | 10 | 0 | 0 |

### Synthetic fixture, `tests/fixtures/studio-26-sections.json` (26 sections, 105 blocks)

As stored it is **proven infeasible** (one teacher has six 3-hour labs and a 5-hour daily cap). With that teacher's cap set to 6 in memory:

| Seed | Early-start preference | Violations | Short days | Late | Starting 12:30 or later | Idle | Sections on 5 days |
|---:|---|---:|---:|---:|---:|---:|---:|
| 42 | on | 0 | 88 | 32 | 17 | 0 | 0 |
| 42 | off | 0 | 97 | 70 | 43 | 0 | 0 |
| 1 | on | 0 | 89 | 42 | 24 | 0 | 0 |
| 1 | off | 0 | 95 | 68 | 44 | 0 | 0 |
| 7 | on | 0 | 92 | 34 | 16 | 0 | 0 |
| 7 | off | 0 | 92 | 61 | 37 | 0 | 1 |

**Reading these:** the preference roughly halves or better the number of late short days without adding fifth days. It can cost a few idle periods. Many late days remain on the fixture, where almost every day is short and teachers and rooms are shared.

### `tests/fixtures/synthetic-18-sections.json`

As stored it is **proven infeasible**: section BSCS 3A needs 18 hours but its visiting-faculty windows leave 15.

## What "infeasible" and "incomplete" mean

- **Proven infeasible** means a necessary condition fails; no timetable exists for the data as entered.
- Passing pre-flight does **not** prove that a timetable exists. Some impossible inputs are only discovered by search and are then reported as incomplete or timed out.

## Policies that still need confirmation

Defaults: Monday–Friday, nine hourly periods from 8:30 AM to 5:30 PM; four teaching days are a soft section preference; days of four hours or fewer should start by 9:30. Open questions are listed in [LIMITATIONS.md](LIMITATIONS.md#pending-from-the-department).

## Needed before real acceptance

1. Actual enrollment for every section and an explicit total for every shared allocation.
2. Actual room and lab capacities, features and closures.
3. Final course, teacher, section and workload allocations.
4. Teacher availability, commitments and preferences, including visiting-faculty windows.
5. A pre-flight with no findings, then verified runs on several seeds.
6. Departmental sample formats for the exported timetable.
7. Advisor review of a sample week and confirmation of the rules above.
