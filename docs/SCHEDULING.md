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

## Scheduling engine modes

Settings → **Scheduling Engine** has two toggles. Their combination selects one
of three modes; the selection is stored in the browser and on the server
(`solver-settings.json`), survives restarts, and travels with backups.

| CP-SAT | Custom | Active mode | What runs |
|---|---|---|---|
| on | on | `hybrid` | CP-SAT optimizes first, the custom engine polishes with the remaining budget |
| on | off | `cpsat` | Only CP-SAT (never the custom search) |
| off | on | `custom` | Only the Orarium custom engine; works without OR-Tools |
| off | off | — | Invalid: the Studio and `/api/settings` refuse it |

* **Google CP-SAT** (`cpsat.py`) needs the optional `solver` extra (`ortools`).
  When it is missing, the CP-SAT toggle is disabled in Settings and a
  CP-SAT-only request fails with `solver_unavailable` — never a silent fallback.
* **Orarium Custom Engine** (`search.py`) is always available: greedy
  construction, Tabu, LNS, simulated annealing and Kempe chains, plus the
  academic GA/SA experiments in [`extra/`](../extra/README.md).
* Every mode ends with the same independent `verifier.py` check. Hard rules are
  never relaxed for a mode.

The mode is machine configuration, not timetable data: exported workbooks,
JSON timetables and printouts are unchanged, while the selection persists in
the browser and in `solver-settings.json` and is carried by downloaded
backups.

### What CP-SAT optimizes

`solve_optimized()` builds one model with every mandatory rule (the placement
domains plus the cross-placement model) and minimizes the engine's own weighted
soft score, so an `optimal` status means optimal for the same objective the
custom engine scores:

| Modelled exactly | Terms |
|---|---|
| Student gaps and runs | `s1_gap`, `s12_gap_excess`, `s13_fragmentation`, `s20_weekly_gap_excess` |
| Teaching days | `s8_extra_day`, `s15_min_days`, `s19_early_start` (capped per section) |
| Teacher wishes | `s3_teacher_pref`, `s3_visiting_pref`, `s17_teacher_idle`, `s18_teacher_visits` |
| Rooms | `s5_room_switch`, `s11_room_fit`, `s14_room_stability` |
| Balance | `s2_consecutive`, `s9_fairness` (max–min over parallel sections) |
| Other | `s4_course_spread`, `s7_last_slot_theory`, `s16_lunch` |

**Reported as not modelled:** `s6_teacher_balance` (an integer mean-deviation
over a teacher's days). It stays in the custom engine's score, and `hybrid`
keeps polishing so it can still improve. The Settings capability matrix and
`report["cpsat"]["unmodelled_terms"]` list it; nothing else is unmodelled.

### Solver status

Every solve report carries `solver_status`, independent of the older
`status` field:

| `solver_status` | Meaning |
|---|---|
| `optimal` | Proven optimal for the modelled objective (CP-SAT `OPTIMAL`) |
| `feasible` | Complete timetable found and independently verified |
| `proven_infeasible` | A real proof (pre-flight proof or a complete CP-SAT model below full coverage) |
| `partial_draft` | Conflict-free but incomplete draft, with `unresolved` evidence |
| `time_limit` / `unknown` | Budget exhausted; never presented as proof |
| `invalid_input` | Malformed problem, locks or schedule |
| `solver_failure` | The solver rejected its own model or returned a candidate the verifier refused |

Optimality is only ever claimed by an actual CP-SAT proof; the custom engine
never claims it.

### Resource profiles

| | Cloud | Local |
|---|---|---|
| CP-SAT workers | 1 (hard cap) | configurable, `0` = up to 8 |
| Time budget | strict cap (`timeBudgetSec`, default 240 s) | request budget (`quickSec`/`thoroughSec`) |
| Custom polish after CP-SAT | off | on |
| Default | opt-in in Settings | default |

The profile travels with each solve request (`options.profile`), so a cloud
deployment cannot accidentally run a local-sized search. One solve runs at a
time (a lease with a 45 s grace period), and a disconnect or timeout returns the
slot to the next request.

## Generation

`search.solve()`:

1. Copies and validates the problem, builds domains, pins locked placements and runs the pre-flight proofs. The mode chosen in Settings decides which of the next two steps runs.
2. **CP-SAT (`hybrid` and `cpsat`).** `cpsat.solve_optimized()` builds the complete model (mandatory rules + the modelled soft terms above) and minimizes it within its share of the budget. The candidate is accepted only after the independent verifier agrees; if the model and verifier ever disagree the candidate is rejected (never the check). If CP-SAT proves the model infeasible, the maximum-coverage model runs for the best conflict-free draft, and a proven optimum below full coverage reports *proven infeasible*. `cpsat` mode returns that result directly — it never invokes the custom search; with **First valid** it stops at the first feasible solution instead of optimizing to the budget.
   - **Hybrid polish:** when CP-SAT proves optimality for the same weighted objective (no unmodelled weight left), polishing is skipped because it cannot improve the incumbent. Otherwise (or with `firstValid`), the custom search gets the remaining budget and the best verified incumbent is kept — a later, worse candidate never replaces a better one. The `cloud` profile sets `polish=False`, so hybrid stops after CP-SAT. If CP-SAT returns *unknown* in Hybrid, the remaining time goes to the custom engine rather than to the maximum-coverage model, because measured 120 s runs showed coverage starving the engine that can complete the week; a conflict-free subset is the final fallback.
   - CP-SAT is skipped when OR-Tools is absent, when `use_cpsat=False` / `ORARIUM_DISABLE_CPSAT=1` forces a custom-only run, or at department scale when the time limit is under 20 s (its model and first solution would consume the budget; the custom search gets that run instead). In **Hybrid** it also skips the CP-SAT probe above 150 teaching blocks below a 120 s budget: measured cloud runs showed CP-SAT timing out there while the custom engine completed within the same budget, so the whole budget goes to the engine that can finish. An explicit `cpsat` mode is never gated. Above that floor CP-SAT may use up to 60% of the budget, but a custom-search reserve is always kept back so a CP-SAT timeout cannot starve the fallback.
3. For each restart and day-pattern variant (custom search, unchanged; `hybrid` only when CP-SAT did not already finish the run):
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
2. **CP-SAT repair (`cpsat` and `hybrid`).** `cpsat.solve_repair()` minimizes the number of changed placements first (a lexicographic objective), then the engine's soft score, warm-started from the current timetable. The scope is the caller's scope: protected sessions are pinned, `avoid` blocks must leave their time, and nothing outside the selection may move. An `optimal` result proves the change count minimal for that scope; a `SOLVE` failure or an infeasible scoped model reports `proven_infeasible` with the reason and leaves the timetable untouched. `cpsat` mode never runs the custom search; `hybrid` may improve the CP-SAT repair with Tabu on the remaining budget.
3. A branch-and-bound search (custom modes) minimises the number of changed blocks (node limit 200,000, half the time budget).
4. If that is not exhaustive, Tabu search is used and the result is not claimed minimal.
5. Unnecessary moves are reverted, and the whole timetable is verified.

The report carries `mode`, `solver_status`, `changed`, `minimal_change_proven`
and, when CP-SAT ran, its `cpsat` statistics (status, objective, bound, changed
count, modelled/unmodelled terms).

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
| `solver_failure` | The solver rejected its own model or returned a rejected candidate |
| `solver_unavailable` | The selected mode needs OR-Tools, which is not installed |

A solve can also succeed with `partial_draft`: a conflict-free but incomplete
result (see Partial scheduling). Its `proven_infeasible` field distinguishes a
proven-impossible week from an unfinished search. A timeout is never reported
as proven infeasibility.

## Archived algorithms

The genetic-algorithm comparison, sweeps and benchmark adapters live in [`extra/`](../extra/README.md) and are not used in production.
