# Scheduling: model, constraints and algorithms

## Model

- A **course** is catalogue content: contact hours, lecture or lab, room needs. It has no teacher or time.
- An **offering** (a Studio "assignment") binds a course, one teacher and one or more sections.
- A **block** is one contiguous meeting. An offering's block pattern (for example `[2, 1]`) sums to the course's contact hours. A lab is one 3-period block.
- A block's **domain** is every `(day, start, room)` that satisfies the rules that concern that block alone.
- A **placement** is the chosen member of the domain.

## Mandatory rules

| Rule | Verifier finding |
|---|---|
| Every block placed exactly once | `MISSING_BLOCK`, `UNKNOWN_BLOCK`, `DUPLICATE_PLACEMENT` |
| Correct length, contiguous periods, valid day | `DURATION_MISMATCH`, `NON_CONTIGUOUS`, `SLOT_RANGE`, `DAY_RANGE` |
| Weekly contact hours delivered | `COURSE_HOURS` |
| No teacher, room or section in two places | `TEACHER_OVERLAP`, `ROOM_OVERLAP`, `SECTION_OVERLAP` |
| Teacher availability, including lab-only or theory-only limits | `TEACHER_UNAVAILABLE` |
| Blocked periods and course closures | `BLOCKED_SLOT`, `COURSE_UNAVAILABLE` |
| Room exists, active, open, correct type, large enough, has features | `UNKNOWN_ROOM`, `ROOM_INACTIVE`, `ROOM_UNAVAILABLE`, `ROOM_TYPE`, `ROOM_CAPACITY`, `ROOM_FEATURE`, `MISSING_ROOM` |
| Course and allocation room restrictions (both apply) | `ROOM_LOCK`, `OFFERING_ROOM_LOCK`, `EXCLUDED_ROOM` |
| 3-period labs start only in an approved window | `LAB_WINDOW` |
| Fixed (pinned) time of the first block | `FIXED_TIME` |

### Configurable mandatory rules

| Rule (`problem.rules`) | Engine default | Studio | Finding |
|---|---|---|---|
| `hard_teacher_weekly_cap` | on | on | `TEACHER_WEEKLY_CAP` |
| `hard_teacher_daily_cap`, `max_daily_hours` | off, 5 | on, 5 | `TEACHER_DAILY_CAP` |
| `max_section_daily_slots` | unset | 7 | `SECTION_DAILY_CAP` |
| `hard_distinct_course_days` | on when unset | on (toggle) | `SPLIT_DAYS` |
| `hard_4day` | off | off | `SECTION_DAYS` |
| `hard_gap_cap`, `gap_target_slots` | off, 1 | off, 1 | `SECTION_GAP_CAP` |
| `slot8_theory_allowed` | allowed | allowed | `LAST_SLOT_THEORY` |

## Preferences (soft)

The score is `100000 × hard + Σ weight × units`. Lower is better. Studio priority levels multiply the weights by 0, 0.5, 1 or 3; they never affect mandatory rules.

| Term | Penalises | Weight in `DEFAULT_RULES` | Studio priority group |
|---|---|---:|---|
| `s1_gap` | Idle periods in a section's day | 20 | Compact student days |
| `s12_gap_excess` | Gaps longer than the target | 150 | Compact student days |
| `s13_fragmentation` | Separate class groups in a day | 40 | Compact student days |
| `s8_extra_day` | Days beyond the section target (four) | 40 | Four-day weeks |
| `s15_min_days` | Days short of `min_days_per_section` | 20 | Four-day weeks |
| `s19_early_start` | A short section day starting after the early-start period | 6 | Early start on short days |
| `s3_teacher_pref` | Avoided or non-preferred teacher times | 10 | Teacher wishes |
| `s17_teacher_idle` | Idle periods in a teacher's day | 6 | Fewer idle periods |
| `s18_teacher_visits` | Extra campus days (visiting faculty, or "minimise visits") | 10 | Fewer campus visits |
| `s2_consecutive` | More than three periods in a row | 8 | Balanced days |
| `s6_teacher_balance` | Uneven teacher days | 12 | Balanced days |
| `s9_fairness` | Differences between sections of one cohort | 25 | Balanced days |
| `s4_course_spread` | A course's sessions on adjacent days | 8 | Spread a course |
| `s5_room_switch` | Theory room changes in a section's day | 12 | Stable rooms |
| `s11_room_fit` | Unused seats | 1 | Stable rooms |
| `s14_room_stability` | Extra rooms for one offering | 8 | Stable rooms |
| `s7_last_slot_theory` | Theory in the last period | 6 | Avoid last-period theory |
| `s16_lunch` | Classes across the lunch period, when enabled | 40 | Lunch break |

`s10_student_pref` has a weight but is not scored. The Studio's base weights equal `DEFAULT_RULES` (a test checks this); with every priority at Normal it sends none.

### Short days start early

A section day with at most `short_day_hours` (4) teaching hours should begin by `early_start_slot` (the second period, 9:30). Each open hour before the first class and from that period costs one unit; days of one or two hours cost two units per hour. A section's total early-start penalty is capped just below `s8_extra_day`, so it never justifies an extra teaching day. After the main search, `polish_early_starts` pulls late short days forward when that lowers the score without adding violations. It is a preference: shared teachers and rooms can make late starts unavoidable.

## Generation

`search.solve()`:

1. Copies and validates the problem, builds domains, pins locked placements and runs the pre-flight proofs.
2. For each restart and day-pattern variant:
   - **Greedy construction** places the hardest offerings first (locked, labs, shared, restricted rooms, small domains) with bounded backtracking; offerings that failed move earlier on the next restart.
   - **Tabu search** removes conflicts using relocations, swaps and Kempe chains.
   - **Large neighbourhood search** destroys and rebuilds section-days or offerings.
   - **Simulated annealing** (when `use_sa`) accepts some worse moves to escape local optima. The Studio server enables it; the library and command line do not unless asked.
3. Keeps the best attempt by `(hard, soft)`, applies the early-start polish, rebuilds the metrics and verifies.

The library returns a result even if violations remain, with `report["status"] == "violations"`. The server rejects such a result. Callers of the library must check the status.

Runs use a seed, but the time limit also affects the result, so different machines can produce different timetables.

## Selective regeneration

`regeneration.regenerate()` keeps every unselected or locked block exactly fixed.

1. Domains of movable blocks drop anything colliding with protected blocks.
2. A branch-and-bound search minimises the number of changed blocks (node limit 200,000, half the time budget).
3. If that is not exhaustive, Tabu search is used and the result is not claimed minimal.
4. Unnecessary moves are reverted, and the whole timetable is verified.

The schedule may lack blocks (new allocations); they must be selected. Blocks listed in `avoid` must leave their current day and start.

The input is never modified.

## Editing support

`editing.py` accepts invalid timetables. `check` explains each finding and lists the classes involved; with a baseline it reports only what a change newly breaks. `placement_options` tests every day and start for one block and returns the rooms that introduce nothing new.

## Pre-flight and failure reasons

`diagnostics.proofs()` reports **necessary** conditions only: a block with no legal placement; a teacher or section needing more hours than whole blocks can fit into usable days; a set of rooms with too few room-hours; two blocks with a single, colliding option; a split course with too few usable days.

| Status | Meaning |
|---|---|
| `invalid_input` | The data is malformed |
| `proven_infeasible` | No timetable exists for this data or scope |
| `protected_illegal` | A locked or protected session breaks a current rule |
| `timeout` | Time ran out |
| `search_incomplete` | No verified result found; **not** proof of infeasibility |
| `no_obstacle_found` | Pre-flight found nothing; **not** proof of feasibility |

## Archived algorithms

The genetic-algorithm comparison, sweeps and benchmark adapters live in [`extra/`](../extra/README.md) and are not used in production.
