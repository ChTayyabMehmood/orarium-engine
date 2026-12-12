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
| `s20_weekly_gap_excess` | Total weekly gaps above `student_gap_target` (default 2) per section | 300 | Compact student days |
| `s8_extra_day` | Days beyond the section target (four) | 40 | Four-day weeks |
| `s15_min_days` | Days short of `min_days_per_section` | 20 | Four-day weeks |
| `s19_early_start` | A short section day starting after the early-start period | 6 | Early start on short days |
| `s3_teacher_pref` | Avoided or non-preferred teacher times | 10 | Teacher wishes |
| `s3_visiting_pref` | The same wishes for visiting (`VFM`) teachers | 500 | Visiting teacher wishes |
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
2. **CP-SAT acceleration (optional).** When the `solver` extra (`ortools`) is installed and `cpsat.applicable` confirms every mandatory rule is modelled, the coordinator first asks the CP-SAT backend to find any feasible assignment. The model reuses the engine's legal placement domains and adds only cross-placement mandatory rules, so there is exactly one source of per-block rules. The hard section gap cap is modelled with section-day occupancy windows, so CP-SAT runs for every supported policy. A CP-SAT candidate is accepted only after the independent verifier agrees. The coordinator then hands the remaining budget to the custom search to improve quality. CP-SAT is skipped only when OR-Tools is absent, when `use_cpsat=False` / `ORARIUM_DISABLE_CPSAT=1` forces a custom-only run, or at department scale when the time limit is under 20 s (its model and first solution would consume the budget; the custom search gets that run instead). From 20 s, CP-SAT may use up to 60% of the budget, but a custom-search reserve is always kept back so a CP-SAT timeout cannot starve the fallback. If the complete maximum-coverage model is solved to optimality below full coverage, the solve reports *proven infeasible* instead of merely exhausting the budget.
3. For each restart and day-pattern variant (custom search, unchanged):
   - **Greedy construction** places the hardest offerings first (locked, labs, shared, restricted rooms, small domains) with bounded backtracking; offerings that failed move earlier on the next restart.
   - **Tabu search** removes conflicts using relocations, swaps and Kempe chains.
   - **Large neighbourhood search** destroys and rebuilds section-days or offerings.
   - **Simulated annealing** (when `use_sa`) accepts some worse moves to escape local optima. The Studio server enables it; the library and command line do not unless asked.
4. Keeps the best attempt by `(hard, soft)`, applies the early-start polish, rebuilds the metrics and verifies.

Once a feasible timetable is found it is never discarded: the hybrid keeps the
best verified incumbent and only replaces it with a strictly better one. The
library returns a result even if violations remain, with
`report["status"] == "violations"`. The server rejects such a result. Callers
of the library must check the status.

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

## Partial scheduling

When the whole week cannot be scheduled, the engine does not discard the work.
It returns the best **conflict-free incomplete draft**:

1. **Maximum coverage (CP-SAT).** Each block is either placed legally or
   omitted. The objective is lexicographic: most placed contact hours, then
   most placed blocks, then the lowest placement-local soft proxy (teacher
   wishes, last-period theory, seat slack). Every placed session obeys the same
   mandatory constraints as a complete timetable, and locked placements stay
   fixed. With a correct model, a proven optimum below full coverage *proves*
   that the complete problem is infeasible; a time-limited optimum is only the
   best found.
2. **Custom fallback.** Without OR-Tools, the best incumbent of the custom
   search is reduced to a conflict-free subset by dropping the blocks that take
   part in broken rules, so a usable draft still comes back.

The draft is verified with `verifier.verify_partial()`, which separates
`conflict_violations` (broken rules among placed sessions - must be zero) from
`missing_blocks` (coverage). `diagnostics.explain_unresolved()` describes every
omitted block: course, sections, teacher, duration, usable days, eligible rooms,
conflicting placed classes, proven facts (for example an empty domain or a
weekly cap that is already exceeded), *suspected* bottlenecks, and suggested
actions. A suspected cause is never labelled as proven.

An incomplete draft is never published or exported as final: the Studio's
publish and export checks require every class to be placed, and the server's
publish endpoint re-verifies the whole snapshot. It can be edited, repaired
with selective regeneration, or filled in later.

If pre-flight already proves the data impossible (for example an empty domain or
a teacher whose hours cannot fit), `solve()` reports `proven_infeasible` with
the exact reason instead of spending the budget on a draft: the Studio shows
that reason with a Fix link and does not start generation until it is resolved.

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

A solve can also succeed with `partial_draft`: a conflict-free but incomplete
result (see Partial scheduling). Its `proven_infeasible` field distinguishes a
proven-impossible week from an unfinished search. A timeout is never reported
as proven infeasibility.

## Archived algorithms

The genetic-algorithm comparison, sweeps and benchmark adapters live in [`extra/`](../extra/README.md) and are not used in production.
