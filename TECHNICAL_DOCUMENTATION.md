# Orarium Engine — Technical Documentation

**Package:** `orarium-engine`  
**Version:** 0.1.0 (frozen public API)  
**Language:** Python 3.10+, standard library only for the solver  
**License:** MIT  
**Scope:** core timetabling engine (solver, adapters, CLI, tests). The product UI belongs to a separate repository that consumes this package.

---

## 1. Executive summary

Orarium Engine solves the **university course timetabling problem**: assigning every course meeting of every student section to a day, a contiguous time slot range, and a room, subject to a set of hard constraints and a weighted set of soft preferences.

The problem is NP-hard (Section 2.3), so the engine does not attempt exact optimisation. It uses a **multi-stage hybrid metaheuristic**:

1. normalise heterogeneous input into a canonical problem model;
2. pre-assign at most four active days per section;
3. derive the set of all locally legal placements for every atomic meeting ("block");
4. construct an initial timetable greedily with randomised restarts and bounded backtracking;
5. improve it with **Tabu Search** (hard-constraint repair), **Large Neighbourhood Search** (soft-quality optimisation) and optional **Simulated Annealing** (diversification);
6. **independently re-verify** every hard constraint from the final schedule using a separate module that never trusts the solver's own score.

The defining architectural decision is **separation of powers**: the search module proposes a schedule, the verifier disposes. A defect in the optimiser can therefore never silently produce an illegal timetable that is reported as feasible.

The engine is JSON-only: a canonical JSON document or a directly constructed Python `Problem` object works identically (Section 5, Appendix B).

---

## 2. Problem statement

### 2.1 Domain

A university timetable assigns teaching events to resources. The engine models the domain with the following finite sets:

| Symbol | Set | Typical size (real dataset) |
|---|---|---|
| `D` | teaching days `{Mon … Fri}` | 5 |
| `S` | daily slots `{0 … 8}` (08:30–17:25) | 9 |
| `R` | rooms (lecture / lab) | 16 |
| `T` | teachers (PFM / VFM) | — |
| `P` | student sections (programme + semester + batch) | 22 |
| `K` | courses (catalogue entries) | — |
| `O` | offerings (course × section(s) × teacher) | 180 |
| `B` | blocks (one contiguous meeting of an offering) | 244 |

The time grid is `G = D × S`. Two subsets of `G` are reserved: `Bₗₒcₖ` (blocked windows, e.g. Friday prayer) and `W = {[0,1,2], [3,4,5], [6,7,8]}` (lab windows for three-hour labs).

### 2.2 Decision variables

Each offering `o ∈ O` carries a **block pattern** `π(o) = [d₁, d₂, …]`, e.g. `[2,1]` denotes a two-hour meeting and a one-hour meeting on different days. Each element is expanded into a **block** `b ∈ B`, identified by `(offering_id, block_index)`.

The decision variable for block `b` is a **placement**

```
x_b = (day_b, start_b, room_b)
```

where `start_b … start_b + duration_b − 1 ⊆ S` are contiguous, and `room_b ∈ R ∪ {None}` (`None` only for online courses). A schedule is the complete assignment `x = {x_b : b ∈ B}`.

### 2.3 Computational complexity

The timetabling problem contains graph colouring as a special case: construct a conflict graph whose vertices are meetings and whose edges join meetings that cannot share a resource; assigning rooms and slots is then colouring that graph, which is NP-complete. Deciding the existence of a timetable satisfying all hard constraints is therefore **NP-complete**, and optimising the soft objective is **NP-hard**.

The search space is similarly prohibitive. If a block has on the order of `10²` legal placements, the number of candidate schedules for 244 blocks is roughly

```
(10²)^244 = 10^488
```

— hundreds of orders of magnitude beyond exhaustive enumeration. Consequently the engine targets **feasible, near-optimal** schedules under a time budget, and relies on independent verification rather than optimality claims.

### 2.4 Constraint specification

#### Hard constraints (must be satisfied)

| ID | Constraint |
|---|---|
| C1 | Every block is assigned exactly one placement; slots are contiguous and inside the grid. |
| C2 | No placement uses a blocked slot. |
| C3 | Teacher is available (not unavailable, not fixed-busy, inside `available_windows` if any). |
| C4 | Room is available on those slots. |
| C5 | Room type, capacity, required room IDs, excluded IDs and required features are respected. |
| C6 | A three-hour lab starts at a lab-window boundary (`0`, `3` or `6`). |
| C7 | No teacher is double-booked in any `(day, slot)`. |
| C8 | No room is double-booked in any `(day, slot)`. |
| C9 | No section is double-booked in any `(day, slot)`. |
| C10 | All blocks of a split course occupy distinct days. |
| C11 | Teacher weekly cap (and daily cap when `hard_teacher_daily = true`). |
| C12 | Each section meets on at most `target_days` days (default 4). |
| C13 | Contact hours delivered per offering equal `sum(π(o))`. |

#### Soft objective (minimised)

```
F(x) = W_hard · H(x) + Σ_i w_i · s_i(x),        W_hard = 100 000
```

where `H(x)` is the count of hard-violation units. A conflict of `k` placements on one resource slot contributes `k − 1` violations. The dominant hard weight guarantees that any feasible schedule is strictly preferred to any infeasible one regardless of soft quality.

The soft terms and their configured weights (`models.py:319`, `DEFAULT_RULES`) are:

| ID | Definition | Weight |
|---|---|---|
| `s1_gap` | total idle slots between a section's first and last class on a day, excluding blocked slots | 20 |
| `s2_consecutive` | number of hours in runs longer than 3 for section-days and teacher-days | 8 |
| `s3_teacher_pref` | teacher `avoid_slots` / `avoid_day` / `avoid_days` hits | 10 |
| `s5_room_switch` | extra lecture rooms used per section-day | 12 |
| `s6_teacher_balance` | deviation of daily teaching hours from each teacher's mean; soft daily-cap overflow | 12 |
| `s7_last_slot_theory` | theory meetings occupying slot 8 (16:30) | 6 |
| `s8_extra_day` | days above target when the 4-day rule is soft | 40 |
| `s9_fairness` | spread of gaps / days / room switches among parallel sections of the same programme and semester | 25 |
| `s11_room_fit` | wasted room capacity `max(0, capacity − students)` | 1 |
| `s12_gap_excess` | gaps longer than `gap_target_slots` (default 1) | 150 |
| `s13_fragmentation` | extra class groups per section-day | 40 |
| `s14_room_stability` | extra rooms used by one offering across the week | 8 |

`s4_course_spread` penalises consecutive-day placements of split courses. `s10_student_pref` remains declared but unscored and is listed in the roadmap (Section 14).

Alternative configurations: `hard_4day`, `hard_teacher_weekly_cap`, `hard_teacher_daily_cap` and `hard_gap_cap` move the corresponding rule from the soft term into `H(x)`.

---

## 3. Architecture

### 3.1 Phase map

| Phase | File | Responsibility |
|---|---|---|
| 01–04 | `.gitignore`, `pyproject.toml`, `README.md`, `LICENSE` | repository hygiene, packaging, documentation, licensing |
| 05 | `__init__.py` | frozen public API surface |
| 06 | `models.py` | canonical domain model, JSON persistence, rule defaults |
| 07–08 | *removed* | Excel reader and university workbook adapter; the engine is JSON-only |
| 09 | `patterns.py` | per-section active-day assignment |
| 10 | `context.py` | domains, greedy construction, objective evaluation |
| 11 | `search.py` | Tabu Search, LNS, Simulated Annealing, orchestration |
| 12 | `verifier.py` | independent hard-constraint verification |
| 13 | `metrics.py` | section / teacher / room / fairness reports |
| 14 | `scenarios.py` | change-resilience experiments |
| 15 | `benchmark.py` | equal-budget algorithm comparison |
| 16 | `baseline.py` | current manual timetable as a verifiable baseline |
| 17 | `synthetic.py` | synthetic-dataset adapter |
| 18 | `cli.py` | command-line interface |
| 19 | `__main__.py` | `python -m orarium_engine` entry point |
| 20 | `tests/test_engine.py`, `tests/test_incremental.py` | 14 dataset-free regression tests |

### 3.2 Data flow

```
  Dataset JSON                    Canonical JSON / Python object
        │                                    │
        ▼                                    ▼
  synthetic.py                         Problem.load()
        │                                    │
        └──────────────┬─────────────────────┘
                       ▼
               canonical Problem
                          │
              patterns.py (active-day masks)
                          │
              context.EngineContext (domains)
                          │
       ┌──────────────────┴───────────────────┐
       │  construct → Tabu → LNS → (SA)       │   search.py
       └──────────────────┬───────────────────┘
                          ▼
                      Schedule
                          │
              verifier.py (independent audit)
                          │
              metrics.py → report → CLI / CSV export
```

### 3.3 Design principles

1. **Canonical model.** All adapters emit the same `Problem`; solver code contains no university-specific names or counts.
2. **Separation of powers.** `search.py` and `verifier.py` share only the data model; the verifier derives rules afresh and never reads `EvalResult`.
3. **Data-driven domains.** Adding a room, teacher or section changes the domains without touching solver code.
4. **Determinism.** Every stochastic component is seeded; identical seeds and inputs yield identical schedules.
5. **Zero runtime dependencies.** Solver and adapters use only the standard library; pytest is only a test extra.

---

## 4. Canonical data model (`models.py`)

| Entity | Key fields | Notes |
|---|---|---|
| `TimeGrid` | `days`, `slots`, `lab_windows`, `blocked` | `slots` are `{slot_id, start, end}` |
| `SlotWindow` | `day`, `slots`, `reason` | used for blocked / unavailable / busy ranges |
| `Room` | `room_id`, `name`, `type`, `category`, `capacity`, `features`, `building`, `active`, `unavailable` | `type ∈ {lecture, lab}` |
| `Teacher` | `teacher_id`, `name`, `role`, `max_weekly_hours`, `max_daily_hours`, `available_windows`, `unavailable`, `fixed_busy`, `preferences`, `qualified_courses` | empty `available_windows` means unrestricted |
| `Section` | `section_id`, `program`, `semester`, `label`, `student_count`, `target_days`, `active_days`, `preferred_days`, `in_scope` | `active_days` assigned in phase 09 |
| `Course` | `course_id`, `code`, `title`, `credit_hours`, `course_type`, `block_pattern`, `required_room_type`, `required_room_ids`, `required_features`, `excluded_room_ids`, `lab_category`, `mode` | `mode ∈ {physical, online, unscheduled}` |
| `Offering` | `offering_id`, `course_id`, `section_ids`, `teacher_id`, `block_pattern`, `elective_group`, `shared_group`, `original_placements`, `out_of_scope` | one per (section, course, teacher) |
| `Problem` | `problem_id`, `time_grid`, `rooms`, `teachers`, `sections`, `courses`, `offerings`, `rules`, `source` | provides `*_map` lookup properties |
| `Placement` | `offering_id`, `block_index`, `day`, `start_slot`, `slots`, `room_id`, `duration` | one assignment for one block |
| `Schedule` | `problem_id`, `placements`, `solver`, `metrics` | `solver` records algorithm, seed and statistics |

`Problem` and `Schedule` implement `to_dict` / `from_dict` and `save` / `load`, making every instance reproducible and diffable as UTF-8 JSON. `Block` is an internal immutable dataclass (`context.py:25`) derived from offerings and not serialised.

---

## 5. Input adapters

### 5.1 Canonical JSON (`models.py`)

`Problem.load(path)` reads the canonical JSON written by `Problem.save(path)`. This is the primary input contract: time grid, rooms, teachers, sections, courses, offerings and rules. Callers may also construct `Problem` directly with dataclasses — the solver only sees the canonical model, never a file format. `Schedule.save/load` provides the matching output contract.

### 5.2 Synthetic dataset adapter (`synthetic.py:39`)

`import_synthetic_problem(path)` maps a simpler JSON schema onto the canonical model: time grid, rooms (with `unavailable_slots`), teachers (with `available_windows`, `unavailable_slots` and `preferences`), sections, courses and offerings. Lab features are derived from `lab_category`; a course with an empty `block_pattern` and `required_room_type = "none"` becomes `unscheduled`.

### 5.3 HSTT XML benchmark adapter (`examples/hstt_xml_to_json.py`)

A standalone converter maps the public ITC-style High School Timetabling XML format to canonical JSON: time IDs become `(day, slot)` pairs, `Class`/`Teacher`/`Room` resources become sections/teachers/rooms, events become offerings, `AvoidUnavailableTimesConstraint` becomes teacher/room `SlotWindow`s, fixed `<Time>` values become `Offering.fixed_time`, and splittable events become several 2-hour blocks. The adapter can read a local file or download a URL. It is intentionally outside `orarium_engine/` so the core remains JSON-only.

Results on `AustraliaBGHS98.xml` (387 events → 777 blocks, 273 sections, 436 teachers, 45 rooms), 180 s, seed 42: initial hard 76, final hard 39, soft 8 899; the independent verifier reports 39 section overlaps. The instance is a stress test rather than a solved benchmark: multi-teacher/multi-room events are reduced to their first resource and workload/spread preferences are not modelled. ITC-2007 `comp01` and `comp13` independently verify with 0 hard violations; `comp05` now builds successfully (after candidate deduplication in `_place_offering`) and reaches 8 hard violations in 120 s.

### 5.4 ITC-2007 CTT adapter (`examples/ctt_to_json.py`)

`.ctt` instances map directly onto the canonical model: courses carry their assigned teacher and minimum-day pattern, curricula become conflicting sections, room capacities are preserved, and `UNAVAILABILITY_CONSTRAINTS` become `Course.unavailable_slots` (enforced in `_build_domain`). `comp01`, `comp13` and `ToyExample` independently verify with 0 hard violations.

### 5.5 Four-day pattern layer (`patterns.py:68`)

Before slot scheduling, each section receives an active-day mask:

1. If the current timetable already uses ≤ `target_days`, keep those days.
2. Otherwise choose a day to free by minimising the tuple
   `(shortfall, teacher_locked, hours, labs, rng)`, where `shortfall` is the number of split courses that would lack distinct teacher days, `teacher_locked` counts offerings whose teacher is available only on that day, and `hours`/`labs` are the load removed.
3. `variant > 0` rotates which day is freed, generating structurally different restarts.
4. If still above target, keep the days with the highest historical load.
5. Align shared offerings: if the union of their sections' active days fits within the smallest target, use the union; otherwise use the intersection; otherwise use the first section's mask.

This converts the "at most four days" rule from a constraint the search must discover into a structural property of the instance.

### 5.4 Synthetic and direct adapters

`import_synthetic_problem(path)` (`synthetic.py:39`) maps a simpler JSON schema (time grid, rooms, teachers, sections, courses, offerings) onto the canonical model, deriving lab features from `lab_category` and treating empty patterns with `required_room_type = "none"` as unscheduled.

`Problem.load(path)` accepts the canonical JSON produced by `Problem.save`. Callers may also instantiate `Problem` directly in Python and pass it to `solve`. **The solver never reads a spreadsheet** (Appendix B demonstrates a full solve without one).

---

## 6. Domain construction (`context.py:209`)

`EngineContext.__init__` precomputes calendars: blocked slots, teacher busy sets and availability windows, room busy sets, section active days and sizes. It then expands every offering into blocks and computes each block's domain:

```
Dom(b) = { (d, s₀, ρ) :
    ρ ∈ candidates(b),
    d ∈ ⋂_{sec ∈ b.sections} active_days(sec),
    [s₀, s₀ + duration_b) ⊆ S,
    no slot in [s₀, s₀ + duration_b) is blocked,
    (theory ∧ slot 8 forbidden) ⇒ 8 ∉ slots,
    teacher_b available on all slots,
    ρ available on all slots }
```

Room candidates are filtered by `type`, `capacity ≥ max(section sizes)`, required/excluded room IDs, required features and `mode` (online/none → `ρ = None`). Three-hour labs only use lab-window starts; other durations use all feasible starts.

`precheck()` reports block count, empty domains, average/minimum domain size and teacher overload. An empty domain is a precise infeasibility diagnosis — for example, removing the electronics lab empties the domains of the hardware-lab offerings.

**Complexity:** domain construction is `O(|B| · |D| · |S| · |R|)` with small constants; it is performed once per attempt.

---

## 7. Greedy construction (`context.py:257, 334, 424`)

### 7.1 Offering ordering

Offerings are shuffled and sorted by the difficulty tuple

```
(lab? 0:1,  multi-section? 0:1,  locked? 0:1,
 min_domain_size, −Σ durations, offering_id)
```

so labs, shared classes and room-locked courses are placed first, then increasingly flexible offerings.

### 7.2 Candidate scoring

For each candidate placement the context computes a scalar score (lower is better):

```
score = 10 000 · conflicts
      + 0.2 · (capacity − students)
      + 18 · [8 ∈ slots ∧ theory]
      + 1.5 · section_day_load + 1.0 · teacher_day_load + 0.35 · global_day_load
      − 30 · adjacency            (slots touching existing classes of the same section-day)
      − 8  · same_day             (already scheduled on that day)
      + 80 · gap_bad              (nearest existing class farther than gap_target + 1)
      + U[0, 1.5)                 (deterministic tie-breaking noise)
```

Conflicts are counted against occupancy sets for teacher, room and section. The negative adjacency and same-day terms implement compactness; the positive gap term discourages fragmented days.

### 7.3 Backtracking construction

For each offering, blocks are placed largest-first by a recursive procedure:

1. Generate all domain candidates not on a day already used by a sibling block of a split course.
2. Score and sort them; try the best `top_k = 8`.
3. Apply the placement to a temporary occupancy structure, recurse, undo on failure.

`construct()` restarts with fresh seeds (default `max_restarts = 10`, up to 30 internally) and returns a complete placement map only when every block is assigned. **Construction minimises conflicts but does not forbid them** — the 10 000 weight makes them unattractive, not impossible. Feasibility repair is therefore delegated to Tabu Search.

---

## 8. Evaluation (`context.py:448`)

`evaluate(placements)` rebuilds all occupancy maps from scratch and returns an `EvalResult` containing `total = 10⁵·hard + soft`, component breakdown, violation list, per-section/teacher/room metrics, clashing keys and hot sets.

The evaluator covers C1–C12 (C13 is verified separately):

- per-placement defensive checks: blocked slots, teacher availability, room availability/type/capacity/features, lab window;
- overlap detection by counting occupancy of `(teacher|room|section, day, slot)` triples;
- block count, split-course days, teacher caps, section day limits;
- gap analysis per section-day: idle runs, excess over `gap_target`, number of disjoint class groups;
- consecutive-run analysis, teacher preferences, room switches, teacher balance, slot-8 theory, extra days, fairness across parallel sections, room fit.

The hot sets produced here drive the search:

| Set | Contents | Consumer |
|---|---|---|
| `clashing_keys` | blocks participating in hard overlaps | Tabu (80% of key samples) |
| `soft_hot` | blocks on section-days with gaps or fragmentation | Tabu |
| `hot_section_days` | `(section, day)` pairs with excess gaps or fragmentation | LNS destroy operator |

**Cost.** A full evaluation is `O(|B|·duration + |D|·|S|·(|T|+|R|+|P|) + |hot|·|B|)` per call. Because Tabu evaluates dozens of candidates per iteration and LNS evaluates every destroyed/repaired neighbourhood, evaluation throughput — not move generation — is the practical bottleneck (Section 13).

---

## 9. Search algorithms (`search.py`)

### 9.1 Tabu Search — feasibility repair

**Objective:** drive `H(x)` to zero. The search always accepts its best sampled neighbour, even when that neighbour is worse, and forbids recently visited states to prevent short cycles.

**Parameters:** `tabu_iterations = 600`, `neighborhood = 12`, `tabu_tenure = 20`.

```
current ← copy(initial); evaluate(current)
best ← current
while iterations < tabu_iterations and time < deadline:
    hot ← clashing_keys ∪ soft_hot
    repeat neighborhood times:
        key ← hot with p=0.8, else random block
        repeat (5 if hot else 2) times:
            cand ← random element of Dom(key)
            delta-score move via evaluate_move() (no full scan)
            reverse ← (key, old.day, old.start, old.room)
            if reverse ∈ tabu_set and cand.score ≥ best.score: skip
            track the candidate with minimum score
    apply best candidate to current
    push reverse into FIFO tabu queue (tenure 20)
    if current.score < best.score: best ← current
return best
```

The aspiration criterion (`cand.score ≥ best.score` gating) permits a tabu move when it improves the global best.

**Tabu list semantics.** The list stores recently *vacated* positions `(key, old.day, old.start_slot, old.room_id)` and forbids a candidate whose destination is one of them:

```python
move_sig = (key, cand.day, cand.start_slot, cand.room_id)
is_tabu = move_sig in tabu_set
```

This was corrected from an earlier implementation that tested the position being left, which failed to prevent `A → B → A` cycles. Aspiration still permits a tabu move that beats the global best.

**Move operators.** The neighbourhood mixes three move types: single-block relocation (55%), pairwise swap of two mutually legal placements (25%), and a bounded **Kempe chain** (20%) that moves a clashing block, the blocks it displaces at the destination, and the blocks displaced by those in one atomic multi-block move. All are scored through `EngineContext.evaluate_moves()`, which updates reference-counted state and restores it afterwards; one full evaluation is performed after each accepted move to refresh hot sets.

**Throughput.** Cached per-section-day gap/fragmentation/consecutive statistics make a delta score O(1) state updates plus O(sections) fairness aggregation. `construct()` also uses a squeaky-wheel restart: offerings that failed an earlier restart gain priority on the next one.

### 9.2 Large Neighbourhood Search — soft optimisation

**Objective:** improve compactness and fairness once feasibility is reached.

**Parameters:** `lns_iterations = 20 000`, acceptance `Δ < 0 ∨ ξ < 0.02`.

```
current ← copy(input); evaluate(current)
while iterations < lns_iterations and time < deadline:
    if hot_section_days and ξ < 0.75:
        destroy all offerings meeting a hot section-day
    elif ξ < 0.6:
        destroy all offerings meeting a random section-day
    else:
        destroy 3 random offerings
    rebuild occupancy from surviving placements
    greedily re-place each destroyed offering via _place_offering
    if any re-placement fails: continue
    evaluate(new)
    if new.score < current.score or ξ < 0.02: current ← new
    track best
return best
```

The destroy operator is adaptive: it preferentially targets exactly the section-days that the objective flagged. The repair operator reuses construction logic, so it inherits domain legality and compactness scoring. The 2% uphill acceptance provides diversification; `best` is always preserved.

### 9.3 Simulated Annealing — diversification

**Objective:** escape shallow local minima by accepting uphill moves with a decaying probability.

**Parameters:** `T₀ = 80`, cooling factor `α = 0.997`, `T_min = 0.5`, iteration cap inherited from `tabu_iterations`.

```
current ← copy(input); evaluate(current); T ← 80
while iterations < cap and time < deadline:
    key ← random block; cand ← random element of Dom(key)
    evaluate(current with key → cand); Δ ← cand.score − current.score
    if Δ ≤ 0 or ξ < exp(−Δ / max(T, 0.5)):
        current ← cand
        if current.score < best.score: best ← current
    T ← max(0.5, 0.997 · T)
return best
```

**Time budget.** `solve()` partitions each attempt explicitly: Tabu 35%, an extra repair slice of 10% when hard conflicts remain, LNS 45%, and SA 20% (only when hard = 0). SA has its own `sa_iterations` cap and an initial temperature scaled to the soft penalty (`max(sa_initial_temp, 0.1 × soft)`).

### 9.4 Orchestration (`solve`, `search.py:315`)

For `variant ∈ [0, pattern_variants)` and `restart ∈ [0, restarts)`:

1. `assign_patterns(problem, seed, variant)` mutates each section's `active_days`.
2. A fresh `EngineContext` rebuilds domains; `precheck()` skips attempts with empty domains.
3. `construct()` produces a starting schedule.
4. The attempt deadline is `t₀ + T · attempt_no / total_attempts`.
5. Tabu receives 35% of the attempt budget. If hard violations remain, a second Tabu pass receives another 10%.
6. LNS receives the rest.
7. SA runs only if enabled (currently without available time — Section 9.3).
8. The best attempt by evaluator score is retained, together with its pattern mask; the winning patterns are restored onto `problem` before returning.

`SolveResult` bundles `schedule`, `evaluation`, `problem` and a diagnostic `report` containing all attempts, prechecks and patterns.

---

## 10. Independent verification (`verifier.py:30`)

`verify(problem, schedule)` constructs a **new** `EngineContext` and audits the final placements without consulting `EvalResult`:

| Category | Checks |
|---|---|
| Structural | duplicate, missing and unknown `(offering, block)` keys |
| Geometry | duration match, contiguous slots, slot range |
| Calendar | blocked slots, teacher availability, room availability |
| Room | existence, type, capacity, locks, features, required room for physical courses |
| Modality | three-hour lab window, missing room for non-online courses |
| Resources | teacher / room / section overlap counts |
| Curriculum | split-course distinct days, contact-hour audit per offering |
| Workload | teacher weekly cap, daily cap when configured |
| Calendar policy | section day limit when `hard_4day` |

`verify_summary()` returns `{hard_violations, by_type, violations}` with the first 200 violations retained. This module is the trust boundary of the system: a schedule is accepted only when this independent audit reports zero violations.

**Known discrepancy.** `hard_gap_cap` is counted in `evaluate()` but is not checked by `verify()`. With that flag enabled, the evaluator can count gap violations while the verifier reports zero; callers should interpret the two numbers accordingly.

---

## 11. Reporting, scenarios and benchmarking

- **`metrics.py`** — `section_report`, `teacher_report`, `room_report`, `fairness_report` and `build_report`. The report contains verification results, soft components, compactness, four-day compliance, full entity tables and an optional baseline comparison.
- **`baseline.py`** — reconstructs the current manual timetable from `original_placements` and sorts source blocks by descending duration to match canonical block indices.
- **`scenarios.py`** — eight experiments: baseline, remove electronics lab, add second electronics lab, remove lecture room `T6`, add a section, teacher unavailable on Monday, shrink room `FT4`, and 2× scale duplication. Each reports empty domains or a short solve plus verification.
- **`benchmark.py`** — runs greedy, SA, Tabu and hybrid Tabu+LNS under an identical per-method budget, reports hard/soft/four-day/runtime and recommends the best feasible method.
- **`cli.py`** — subcommands `import-synthetic`, `solve`, `verify`, `baseline`, `export`, `benchmark`, `scenarios`. `export` writes per-section CSV timetables and a `section_grids.json` index.

---

## 12. Complexity and measured behaviour

| Operation | Complexity | Notes |
|---|---|---|
| Domain construction | `O(|B|·|D|·|S|·|R|)` | once per attempt |
| Full evaluation | `O(|B|·d̄ + |D|·|S|·(|T|+|R|+|P|) + |hot|·|B|)` | once per accepted move (hot-set refresh) |
| Delta evaluation | `O(d̄)` state updates + `O(|P|·|D| + |T|·|D|)` scoring | used for all candidate moves; reference-counted to handle overlaps |
| Tabu iteration | up to `neighborhood · tries = 60` evaluations | delta-scored, one full evaluation on acceptance |
| LNS iteration | one destroy + one repair + one evaluation | capped at 20 000 iterations |
| Construction | offering sort + `top_k` backtracking | up to 10 restarts |

**Regression run (`tests/factories.py`):** 11 blocks; initial cost 698 → Tabu 432 → LNS 432; hard violations 0; software-verified by `verify_summary`; runtime approximately 0.55 s.

**Delta-evaluation throughput (measured here, 800 scored moves):** 11-block synthetic problem — 8.8k → 15.3k evals/s (1.7×); 22-block scaled problem — 4.5k → 11.1k evals/s (2.5×). After caching per-section-day gap/fragmentation statistics and replacing an O(sections²) fairness loop with a one-pass accumulator, the 777-block BGHS98 instance scores a move in 0.8 ms versus 23.8 ms for a full evaluation — **30×**. `tests/test_incremental.py` proves the fast score matches `evaluate()` exactly on every soft component.

The engine is data-driven, so the same pipeline applies to larger canonical problems; runtime grows with the number of blocks and search iterations. The regression suite runs without any external dataset.

---

## 13. Reproducibility and testing

All randomness derives from `SolveOptions.seed` via `random.Random(seed + offsets)`; construction, Tabu, LNS and SA use distinct deterministic offsets. `Problem` and `Schedule` round-trip through JSON at the data level (`to_dict()` equality). The regression suite has 21 dataset-free tests: 10 engine tests, 4 delta-evaluation/search tests, 4 benchmark/dataset-adapter tests and 3 parity tests. The CCP adapter converts both 105-course assignment datasets (165 blocks) to canonical problems with no empty domains; both verify with 0 hard violations after a 60 s solve. The studio adapter converts the 26-section / 105-block stress dataset, which also verifies with 0 hard violations after a 90 s solve (co-teacher and precedence annotations are diagnostics only). CI runs `ruff check` and `pytest -q` on every push.

---

## 14. Known issues and improvement roadmap

| # | Issue | Severity | Proposed remedy |
|---|---|---|---|
| 1 | Tabu list semantics | Fixed | Candidate signature is checked against vacated positions |
| 2 | SA received an expired deadline | Fixed | Explicit phase budget; SA has `sa_iterations` and scaled temperature |
| 3 | Full re-evaluation per candidate | Fixed | Reference-counted delta state + `evaluate_move()`; verified equal to `evaluate()` |
| 4 | Move set limited to single-block relocation | Medium — quality | Add swaps, ejection chains, Kempe chains and section-day swaps |
| 5 | `hard_gap_cap` not audited by verifier | Medium — consistency | Mirror the check in `verify()` |
| 6 | `s10_student_pref` unused | Low — dead config | Implement or remove from `DEFAULT_RULES` (`s4_course_spread` is now scored) |
| 7 | Teacher assignment fixed per offering | Medium — real-world use | Auto-assign from `qualified_courses` with workload balancing |
| 8 | Preferences are soft only | Medium — policy | Support hard preference flags via `unavailable_slots` or a strictness field |
| 9 | No tabular input adapter | Medium — usability | CSV adapter: rooms, teachers, preferences, courses, sections, offerings → `Problem` |
| 10 | No population-based search | Enhancement | Memetic GA: chromosome = placement map, respectful crossover, mutation, Tabu/LNS local search on offspring |
| 11 | No exact baseline | Enhancement | OR-Tools CP-SAT feasibility model as an optimality reference |
| 12 | Test datasets absent | Operational | Supply fixtures or generate deterministic synthetic fixtures in CI |

---

## 15. Glossary

- **Block** — atomic meeting of an offering; `(offering_id, block_index)` plus duration.
- **Domain** — set of locally legal placements of one block.
- **Placement** — concrete `(day, start, slots, room)` assignment for a block.
- **Offering** — a course taught to one or more sections by one teacher.
- **Hard constraint** — rule that must hold; violation penalty 100 000.
- **Soft constraint** — weighted preference contributing to `F(x)`.
- **Tabu tenure** — number of recent moves kept in the forbidden list.
- **Aspiration** — override that permits a tabu move improving the global best.
- **LNS** — Large Neighbourhood Search; destroy part of a solution and greedily repair it.
- **SA** — Simulated Annealing; accept uphill moves with probability `exp(−Δ/T)`.
- **Hot set** — evaluator-produced set of problematic blocks or section-days guiding search.
- **Memetic algorithm** — population search where each individual is locally improved.
- **Delta evaluation** — recomputing only the parts of the objective affected by a move.

---

## 16. One-paragraph description for presentation

> "The engine addresses the NP-hard university timetabling problem through a canonical, data-driven model and a hybrid metaheuristic. Messy inputs are normalised into rooms, teachers, sections, courses and offerings; a four-day mask is assigned per section before scheduling; a domain of locally legal placements is derived for every meeting block. An initial timetable is constructed greedily with randomised backtracking, then improved by Tabu Search for hard-constraint repair and Large Neighbourhood Search for compactness and fairness, with Simulated Annealing available for diversification. A separate verifier re-derives every hard rule from the final schedule, so the optimiser's own score is never trusted. The public API is `Problem.load`, `solve` and `verify`; all stochastic components are seeded, and every artifact is reproducible JSON."

---

## Appendix A — File index

```
orarium_engine/
  __init__.py      public API
  __main__.py      python -m entry point
  models.py        canonical domain model, DEFAULT_RULES
  patterns.py      four-day active-day assignment
  context.py       domains, construction, objective
  search.py        Tabu, LNS, SA, solve orchestration
  verifier.py      independent hard-constraint audit
  metrics.py       report assembly
  scenarios.py     change-resilience experiments
  benchmark.py     algorithm comparison
  baseline.py      current manual timetable
  synthetic.py     synthetic JSON adapter
  cli.py           command-line interface
examples/
  hstt_xml_to_json.py   HSTT XML -> canonical JSON benchmark adapter
  ctt_to_json.py       ITC-2007 .ctt -> canonical JSON adapter
  ccp_dataset_to_problem.py  CCP assignment JSON -> canonical JSON adapter
  studio_dataset_to_problem.py  orarium.dataset.v1 -> canonical JSON adapter
frontend/             self-contained Timetable Studio (HTML/CSS/JS)
dataset/              anonymized CCP JSON datasets
run_frontend.py       local web server for the studio
tests/
  factories.py     deterministic in-memory problem
  test_engine.py   10 engine regression tests
  test_incremental.py  4 delta-evaluation / search tests
  test_hstt.py     converter regression test
```

## Appendix B — JSON execution example

A canonical problem is read from JSON, solved, and audited. No spreadsheet is involved. `tests/factories.py` builds an equivalent in-memory instance for the regression suite.

```bash
python -m orarium_engine.cli import-synthetic --input data.json --out problem.json
python -m orarium_engine.cli solve --problem problem.json --out schedule.json --time 5
python -m orarium_engine.cli verify --problem problem.json --schedule schedule.json
```

The verifier reports `{"hard_violations": 0, "by_type": {}, "violations": []}` on a successful solve.

The equivalent programmatic interface is:

```python
from orarium_engine import Problem, solve, verify

problem = Problem.load("demo_canonical.json")
result = solve(problem)
report = verify(problem, result.schedule)
assert report["hard_violations"] == 0
```
