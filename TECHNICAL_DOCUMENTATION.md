# Orarium — Technical Documentation

**Product:** Orarium, a weekly timetable generator for one university department  
**Version:** 0.1.0  
**Language:** Python 3.10+, standard library only for the solver  
**UI:** dependency-free HTML/CSS/ES modules in `frontend/`  
**License:** MIT

**Scope.** This document describes the engine as deployed for **one department**. It is not a specification for a general-purpose timetabling service. Public benchmark adapters in `examples/` are development regression tools, not product targets.

---

## 1. Product context

The department needs one verified weekly timetable from its own courses, sections, teachers, rooms, availability, and rules. The target deployment is:

| Entity | Target size |
|---|---:|
| Courses | 101+ |
| Sections / batches | 16+ |
| Teachers | 35+ |
| Lecture rooms | 8 |
| Labs | 5 |
| Time slots | 45/week (Monday–Friday × 9 hourly periods, 8:30 AM–5:30 PM) |

The operator is the timetable coordinator. The advisor confirms the rule interpretation and approves the final timetable.

The product is complete for this deployment when the department dataset reaches zero hard violations across repeated seeds, all contact hours are delivered, the advisor approves the rule interpretation, and the coordinator can generate, inspect, repair, and export from the studio. See [`PRODUCT.md`](PRODUCT.md) for the full definition of done.

---

## 2. Problem statement

### 2.1 Sets

| Symbol | Set | Target size |
|---|---|---:|
| `D` | teaching days | 5 |
| `S` | daily slots | 9 |
| `G = D × S` | weekly time grid | 45 |
| `R` | rooms (lecture + lab) | 13 (8 + 5) |
| `T` | teachers | 35+ |
| `P` | sections / batches | 16+ |
| `K` | course catalogue entries | 101+ |
| `O` | offerings (course × section(s) × teacher) | actual teaching load |
| `B` | blocks (atomic meetings of an offering) | sum of block patterns |

A **course** is catalogue content: code, title, credit hours, lecture/lab type, room requirements. An **offering** binds a course, a teacher, and one or more sections. A **block** is one contiguous meeting of an offering.

### 2.2 Decision variables

Each offering `o` carries a block pattern `π(o) = [d₁, d₂, …]`, for example `[2, 1]` for a two-hour lecture plus a one-hour meeting, or `[3]` for a three-hour lab. Each element becomes a block `b = (offering_id, block_index)`.

For each block the engine chooses a placement:

```
x_b = (day_b, start_b, room_b)
```

where `start_b … start_b + duration_b − 1` are contiguous slots and `room_b ∈ R ∪ {None}` (`None` only for online courses). A schedule is the complete assignment of every block.

### 2.3 Hard constraints

These must hold in every accepted timetable.

| # | Department rule | Engine enforcement | Independent verifier |
|---|---|---|---|
| 1 | No teacher teaches two classes at once. | Teacher occupancy in construction and evaluator | `TEACHER_OVERLAP` |
| 2 | No room hosts two classes at once. | Room occupancy in construction and evaluator | `ROOM_OVERLAP` |
| 3 | Teacher admin/MS-PhD/consultancy commitments. | Hard `unavailable` / `fixed_busy` / `available_windows` restrict domains | `TEACHER_UNAVAILABLE`, `TEACHER_BUSY` |
| 4 | No section attends two classes at once. | Section occupancy in construction and evaluator | `SECTION_OVERLAP` |
| 5 | Room capacity ≥ section size (25/50). | Room candidates filtered by capacity; shared electives use `student_count` | `ROOM_CAPACITY` |
| 6 | Labs only in labs; lectures never in labs. | `required_room_type` filters the domain | `ROOM_TYPE` |
| 7 | Teachers only in available slots. | Availability windows restrict domains | `TEACHER_UNAVAILABLE` |
| 8 | Required weekly contact hours. | Block patterns sum to contact hours; evaluator audits | `COURSE_HOURS` |
| 9 | Three-credit labs consecutive. | `[3]` block, contiguous, lab-window start | `LAB_WINDOW`, `NON_CONTIGUOUS`, `DURATION_MISMATCH` |
| 10 | Other advisor rules. | Discovery backlog: each rule needs domain + evaluator + verifier support | Must be added with the rule |

A placement is only legal if all applicable hard rules hold. The verifier re-derives these rules from the final schedule rather than trusting the search score.

### 2.4 Soft constraints

| # | Department rule | Engine term | Status |
|---|---|---|---|
| 1 | Minimise section gaps. | `s1_gap`, `s12_gap_excess` | Supported |
| 2 | Avoid >3 consecutive hours. | `s2_consecutive` | Supported |
| 3 | Honour teacher time preferences. | `s3_teacher_pref` | Supported (avoid slots/days) |
| 4 | Spread course sessions across days. | `s4_course_spread` | Supported; must be configured soft |
| 5 | Few rooms and buildings per batch. | `s5_room_switch`, `s14_room_stability`; building term | Rooms supported; building term planned |
| 6 | Balance teacher daily workload. | `s6_teacher_balance` | Supported |
| 7 | Avoid theory in the last slot. | `s7_last_slot_theory` | Supported |
| 8 | Friday prayer break. | Blocked window | Supported |
| 9 | CSP hours / weekly events. | Blocked windows | Global windows supported; section-specific planned |
| 10 | Student demands. | `Section.preferred_days`; `s10_student_pref` | Field exists; term planned |

### 2.5 Objective and trade-offs

The evaluator minimises:

```
F(x) = 100,000 · H(x) + Σ w_i · s_i(x)
```

`H(x)` is the count of hard-violation units. A conflict of `k` placements on one resource contributes `k − 1` violations. The dominant hard weight guarantees that any feasible schedule outranks any infeasible one.

Soft weights are configured in `models.py` (`DEFAULT_RULES`). The current terms include gaps (20), consecutive hours (8), teacher preferences (10), room switches (12), teacher balance (12), last-slot theory (6), extra days (40), fairness (25), room fit (1), excess gaps (150), fragmentation (40), room stability (8), teacher idle periods (6) and teacher campus visits (10). Studio priorities scale these weights; mandatory rules are unaffected. `s4_course_spread` is scored separately; `s10_student_pref` is declared but not yet scored.

The department's conflicts are managed as follows:

| Conflict | Mechanism |
|---|---|
| Student gaps vs teacher preferences | Weighted `s1`/`s12` vs `s3`; preset modes |
| Compact students vs balanced teachers | `s1`/`s13` vs `s6`; preset modes |
| Speed vs quality | Offline time budget; multiple seeds; keep best verified |
| Feasibility vs every preference | 100,000 hard weight; verifier acceptance |
| Room utilisation vs convenience | `s11` room fit / `s5` stability vs `s1` compactness |

The final trade-off is a coordinator/advisor decision, not a hidden solver choice.

---

## 3. Architecture

### 3.1 Module map

| Module | Responsibility |
|---|---|
| `models.py` | Canonical entities, JSON persistence, `DEFAULT_RULES` |
| `patterns.py` | Active-day mask per section before slot search |
| `context.py` | Legal domains, greedy construction, full and incremental evaluation |
| `search.py` | Tabu repair, LNS improvement, optional SA, orchestration |
| `verifier.py` | Independent hard-constraint audit |
| `validation.py` | Structural input validation |
| `metrics.py` | Section, teacher, room and fairness reports |
| `baseline.py` | Reconstruct the current/manual timetable |
| `scenarios.py` | Change-resilience experiments |
| `benchmark.py` | Equal-budget comparison harness (development tool) |
| `synthetic.py` | Simpler dataset adapter |
| `cli.py` | Import, solve, verify, baseline, export, scenarios, benchmark |
| `studio_server.py` | Local-only `/api/solve` bridge for the studio |

The `PHASE NN / 20` comments in source files are historical build markers. They do not describe product phases.

### 3.2 Data flow

```
orarium.dataset.v1 (department data)
        │
        ▼
studio validation + capacity precheck
        │
        ▼
canonical Problem (JSON or Python object)
        │
        ▼
patterns.py — active-day masks (set to 5 for this deployment)
        │
        ▼
context.py — domains → greedy construction → objective
        │
        ▼
search.py — Tabu repair → LNS improvement (SA optional)
        │
        ▼
verifier.py — independent hard-constraint audit
        │
        ▼
metrics.py → studio / CLI / CSV + JSON
```

### 3.3 Design principles

1. **Canonical model.** Every input path produces the same `Problem`; the solver has no department-specific names or counts.
2. **Separation of powers.** `search.py` proposes, `verifier.py` disposes. The verifier never reads the solver's score.
3. **Data-driven domains.** Adding a room, teacher, section, or availability window changes the domains without solver code changes.
4. **Determinism.** Seeded randomness and JSON artifacts make runs reproducible.
5. **Zero runtime dependencies.** The core is standard library only; pytest is a test extra.
6. **One deployment.** The product optimises for this department, not for general benchmark performance.

---

## 4. Canonical model

| Entity | Key fields |
|---|---|
| `TimeGrid` | `days`, `slots`, `lab_windows`, `blocked` |
| `SlotWindow` | `day`, `slots`, `reason` |
| `Room` | `room_id`, `name`, `type`, `category`, `capacity`, `features`, `building`, `active`, `unavailable` |
| `Teacher` | `teacher_id`, `name`, `role`, `max_weekly_hours`, `max_daily_hours`, `available_windows`, `unavailable`, `fixed_busy`, `preferences`, `qualified_courses` |
| `Section` | `section_id`, `program`, `semester`, `label`, `student_count`, `target_days`, `active_days`, `preferred_days`, `in_scope` |
| `Course` | `course_id`, `code`, `title`, `credit_hours`, `course_type`, `block_pattern`, `required_room_type`, `required_room_ids`, `required_features`, `excluded_room_ids`, `lab_category`, `mode` |
| `Offering` | `offering_id`, `course_id`, `section_ids`, `teacher_id`, `block_pattern`, `student_count`, `fixed_time`, `elective_group`, `shared_group`, `original_placements` |
| `Problem` | `problem_id`, `time_grid`, `rooms`, `teachers`, `sections`, `courses`, `offerings`, `rules`, `source` |
| `Placement` | `offering_id`, `block_index`, `day`, `start_slot`, `slots`, `room_id`, `duration` |
| `Schedule` | `problem_id`, `placements`, `solver`, `metrics` |

`Problem` and `Schedule` implement `to_dict` / `from_dict` and `save` / `load`. Every artifact is UTF-8 JSON and reproducible.

---

## 5. Department input and configuration

### 5.1 Primary input: `orarium.dataset.v1`

The studio dataset is the product input. (The Studio compiles its own engine problem in `frontend/js/store.mjs`; priority multipliers are applied only there.) Its shape is documented in [`frontend/README.md`](frontend/README.md) and [`dataset/README.md`](dataset/README.md). The adapter is `examples/studio_dataset_to_problem.py`.

The adapter maps:

- hard teacher unavailability and fixed busy windows,
- visiting-faculty campus windows,
- soft teacher preferences,
- room locks and required features,
- pinned offerings,
- shared/combined offerings,
- per-offering block patterns.

Co-teachers and `mustPrecede` annotations are recorded as diagnostics in `Problem.source`; the core model uses one primary teacher and does not yet enforce precedence.

### 5.2 Deployment checklist

The approved default week is Monday–Friday, nine hourly periods from 8:30 AM to 5:30 PM (45 a week); four teaching days are a soft section preference.

| Setting | Value |
|---|---|
| Days | Monday–Friday |
| Slots/day | 9 hourly periods, 8:30 AM–5:30 PM (45/week) |
| Lab windows | Default `[0, 1, 2]`, `[3, 4, 5]`, `[6, 7, 8]`; editable |
| Blocked windows | None assumed; enter Friday prayer and CSP/events |
| `Section.target_days` | 4 |
| `max_days_per_section` | 4 |
| `hard_4day` | `False` (soft preference with five-day fallback) |
| `hard_distinct_course_days` | `True` in Studio-compiled problems (to be confirmed) |
| `Course.required_room_type` | Set on every course |
| `Offering.student_count` | Set on shared electives |
| Teacher windows | Set for every part-time/committed teacher |
| Time limit | 120–300 s per run; 10 seeds for validation |

### 5.3 Development adapters (not product targets)

`examples/ccp_dataset_to_problem.py` remains for engineering regression. The ITC-2007 and HSTT adapters, comparative benchmarks and research code are archived under `extra/`. They are outside the department workflow. Their simplifications (for example, HSTT multi-teacher/multi-room events reduced to the first resource) mean their results must not be presented as product claims.

---

## 6. Domain construction

`EngineContext.__init__` precomputes:

- blocked slots,
- teacher busy sets and availability windows,
- room busy sets,
- section active days and sizes,
- offering blocks.

For each block `b`:

```
Dom(b) = { (d, s₀, ρ) :
    ρ ∈ room_candidates(b),
    d ∈ ⋂ active_days(section),
    [s₀, s₀ + duration_b) ⊆ S,
    no slot in [s₀, s₀ + duration_b) is blocked,
    theory ∧ last-slot-forbidden ⇒ last slot ∉ slots,
    teacher_b available on all slots,
    ρ available on all slots }
```

Room candidates are filtered by type, capacity ≥ enrollment, required/excluded room IDs, required features, and modality. Three-hour labs only start at lab-window boundaries. Physical courses require a room; online courses use `None`.

`precheck()` reports block count, empty domains, average/minimum domain size, and teacher overload. An empty domain is a precise infeasibility diagnosis, but it is not an aggregate capacity check — see Section 11.

---

## 7. Greedy construction

Offerings are sorted by difficulty:

```
(lab? 0:1, multi-section? 0:1, locked? 0:1,
 min_domain_size, −Σ durations, offering_id)
```

so labs, shared classes, and room-locked courses are placed first.

For each candidate placement the context scores:

```
score = 10,000 · conflicts
      + 0.2 · (capacity − enrollment)
      + 18 · [last slot ∧ theory]
      + 1.5 · section_day_load
      + 1.0 · teacher_day_load
      + 0.35 · global_day_load
      − 30 · adjacency
      − 8 · same_day
      + 80 · gap_bad
      + U[0, 1.5)
```

Blocks are placed largest-first with recursive backtracking (`top_k = 8`), retried across seeded restarts. Construction minimises conflicts but does not forbid them; Tabu repair is responsible for reaching feasibility.

---

## 8. Evaluation

`evaluate(placements)` rebuilds occupancy maps and returns `EvalResult` with:

- `total`, `hard`, `soft`,
- component breakdown,
- violation list,
- per-section/teacher/room metrics,
- clashing keys and hot sets.

The evaluator covers the implemented hard rules and all soft terms. Hot sets drive the search:

| Set | Contents | Consumer |
|---|---|---|
| `clashing_keys` | blocks in hard overlaps | Tabu |
| `soft_hot` | blocks on section-days with gaps/fragmentation | Tabu |
| `hot_section_days` | `(section, day)` pairs with excess gaps/fragmentation | LNS destroy |

`evaluate_move()` and the reference-counted state updates provide delta scoring. `tests/test_incremental.py` asserts exact equality with full evaluation for every component, including studio preferences and section caps. Final results are rebuilt with a full evaluation.

---

## 9. Search

### 9.1 Tabu Search — feasibility repair

Defaults: 600 iterations, neighbourhood 12, tenure 20.

```
current ← copy(initial)
best ← current
while iterations < cap and time < deadline:
    hot ← clashing_keys ∪ soft_hot
    sample neighbourhood candidates (80% hot, 20% random)
    score each with evaluate_move()
    reject a tabu destination unless it beats the global best
    apply the best sampled move
    push the vacated position into the tabu queue
    update best if improved
```

Moves mix:

- single-block relocation (55%),
- pairwise swap of mutually legal placements (25%),
- bounded Kempe chain (20%).

The tabu list stores **vacated** positions, preventing `A → B → A` cycles. Aspiration permits a tabu move that improves the global best.

### 9.2 Large Neighbourhood Search — soft improvement

Defaults: 20,000 iterations, acceptance `Δ < 0 ∨ ξ < 0.02`.

```
current ← copy(input)
while iterations < cap and time < deadline:
    destroy a hot section-day, a random section-day, or 3 random offerings
    rebuild occupancy from surviving placements
    greedily re-place each destroyed offering
    evaluate and accept if better, or with 2% probability if feasible
    retain the best
```

The destroy operator targets exactly the section-days the objective flags. Repair reuses construction logic. If any re-placement fails, the neighbourhood is skipped.

### 9.3 Simulated Annealing — optional

SA is off by default in the library and CLI (`SolveOptions.use_sa = False`) and enabled by the Studio server. It accepts uphill moves with `exp(−Δ/T)`, starting at `T₀ = 80` and cooling by `0.997`.

### 9.4 Orchestration

`SolveOptions` defaults: 30 s, 2 restarts, 2 pattern variants, 600 Tabu iterations, 12 neighbourhood, 20,000 LNS iterations, 10 construction restarts.

For each variant/restart:

1. Assign active-day patterns (all days stay open; four days is a soft preference).
2. Build a fresh context; skip attempts with empty domains.
3. Construct a starting schedule.
4. Give Tabu 35% of the attempt budget; if hard remains, give it another 10%.
5. Give LNS the remainder (or 45% if SA is enabled).
6. Run SA only if enabled.
7. Keep the best attempt by `(hard, soft)`.
8. Restore the winning patterns on the returned problem.

`solve()` deep-copies the input, validates it, runs the attempts, rebuilds final metrics, runs `verify_summary()`, and sets `report["status"]` to `verified_feasible` only at zero hard violations. Before searching it pins any locked placements and checks necessary conditions (`diagnostics.py`). Failures raise `SolveFailure` with status `protected_illegal`, `proven_infeasible`, `timeout` or `search_incomplete`.

### 9.5 Selective regeneration

`regeneration.py` keeps every unselected or locked block fixed. A branch-and-bound search first minimises the number of changed blocks; if its node or time budget runs out, Tabu repair is used and the result is not claimed minimal. The complete result is independently verified, and the input is never modified.

---

## 10. Independent verification

`verify(problem, schedule)` builds a new `EngineContext` and audits the final placements without consulting `EvalResult`.

| Category | Checks |
|---|---|
| Structural | duplicate, missing, unknown `(offering, block)` keys |
| Geometry | duration, contiguity, slot range |
| Calendar | blocked slots, teacher availability/busy, room availability |
| Room | existence, type, capacity, locks, features, required room |
| Modality | three-hour lab window, missing room for physical courses |
| Resources | teacher / room / section overlaps |
| Curriculum | split-course distinct days, contact hours |
| Workload | teacher weekly cap, daily cap when configured |
| Policy | section day limit when `hard_4day` is enabled |

`verify_summary()` returns `{hard_violations, by_type, violations}`. A timetable is accepted only when this audit reports zero hard violations.

When `hard_gap_cap` is enabled the verifier reports `SECTION_GAP_CAP`. `tests/test_verifier_rules.py` checks that deliberate breaches are rejected.

---

## 11. Capacity and feasibility

The solver cannot fix an aggregate capacity shortage. Run these checks before a long solve.

### Theory rooms

```
supply = 8 lecture rooms × 45 periods = 360 room-hours/week
       − Friday prayer − CSP/events
demand = Σ theory contact hours across all offerings
```

If 16 sections each need 15 theory hours/week, demand is 240, or two thirds of the raw supply; blocked windows lower the supply.

### Labs

```
supply = 5 labs × 3 lab windows/day × 5 days = 75 three-hour sessions/week
demand = number of lab offerings
```

More than 75 lab sessions (fewer once windows are blocked) is infeasible with the current inventory.

### Sections and teachers

```
section supply = 16 × 45 = 720 section-hours/week
teacher supply = Σ available hours per teacher
```

Section capacity is usually comfortable. Specialised courses may have a teacher bottleneck even when total teacher hours look sufficient.

### Shared electives

A shared elective for three sections of 50 students needs a 150-seat room. Capacity must use total enrollment, not one section's size.

### Diagnostic reporting

The deployment should add an aggregate precheck that reports:

- theory demand vs lecture-room supply,
- lab demand vs lab-window supply,
- per-section demand vs available slots,
- per-teacher demand vs availability,
- shared-elective room capacity,
- blocked-window impact.

The current `precheck()` only detects empty domains. That is necessary but not sufficient.

---

## 12. Studio and local server

The studio is a dependency-free ES-module application. Run it with:

```bash
python3 run_frontend.py
```

The launcher serves `/frontend/` and the local solver endpoint at `http://127.0.0.1:8000`.

The studio provides:

- dataset editors (teachers, rooms, courses, sections, assignments),
- JSON import/merge/replace,
- validation and readiness checks,
- generate via the Python API or browser preview,
- section/teacher/room timetable views,
- violation panel,
- teacher-unavailability and room-closure repair,
- CSV/JSON export.

`studio_server.py` serves solve, pre-flight, verify, regenerate, version, backup and spreadsheet endpoints under `/api/`. Versions are stored in SQLite (`history.py`); `.xlsx` files are read and written with the standard library (`xlsx.py`). It is local-only:

- localhost / same-origin only,
- 8 MB maximum body (64 MB for backup restore),
- 1–300 s time limit,
- one solve at a time,
- no repository files outside `/frontend/`.

The browser preview scheduler (`frontend/js/scheduler.mjs`) is a fallback for an unreachable server. It is not the final verifier. Official timetables must come from the Python engine.

---

## 13. Reports, CLI, and exports

`metrics.py` builds section, teacher, room, and fairness reports plus a combined report with verification results, soft components, compactness, day compliance, and an optional baseline comparison.

CLI:

```bash
python -m orarium_engine.cli import-synthetic --input data.json --out problem.json
python -m orarium_engine.cli solve   --problem problem.json --out schedule.json --time 300
python -m orarium_engine.cli verify  --problem problem.json --schedule schedule.json
python -m orarium_engine.cli baseline --problem problem.json --out baseline.json
python -m orarium_engine.cli export  --problem problem.json --schedule schedule.json --outdir export/
```

`export` writes per-section CSV timetables and a `section_grids.json` index.

---

## 14. Testing and CI

**Python tests** cover:

- canonical JSON round-trip,
- construction and verification on a deterministic fixture,
- incremental/full evaluation parity on every soft component,
- university rules: fixed times, excluded rooms, capacity, nonzero slot IDs, teacher daily caps, undo semantics, deadlines, split-day policy,
- verifier parity,
- studio and CCP dataset adapters (archived adapters are tested in `extra/tests`),
- locks, selective regeneration, pre-flight proofs, verifier rejection cases, versions and spreadsheets,
- browser workflows (skipped without Playwright and Chrome/Chromium),
- the local HTTP bridge: verified response, cross-origin rejection, malformed input, infeasible capacity, path traversal.

**Frontend tests** (`node frontend/tests/engine.test.mjs`) cover normalisation, import detection, session expansion, hard-feasible preview generation, day/load limits, room locks, lunch preference, repair, offering binding, lab rules, payload compilation, API-response hardening, and CSV export.

CI runs:

```bash
ruff check orarium_engine tests
pytest -q
node frontend/tests/engine.test.mjs
```

There is no CI threshold yet for solution quality on the department dataset. That is part of the validation phase: 10 seeds, zero hard violations, stable soft score.

---

## 15. Known limitations

| Area | Limitation | Impact on this deployment |
|---|---|---|
| Building clustering | No building-switch soft term | Soft rule #5 is only partially covered by room switches |
| Student preferences | `s10_student_pref` is declared but unscored | Soft rule #10 needs a small implementation |
| Section-specific events | Only global blocked windows | CSP/events affecting some batches need an extension |
| Multi-block fixed times | `fixed_time` pins only the first block | Fine unless multiple blocks must be pinned |
| Co-teachers / precedence | Recorded as diagnostics, not enforced | Add only if the advisor requires team-taught or ordered courses |
| Data entry | Spreadsheet import covers allocations and availability only | Courses, teachers, rooms and sections need JSON or the editors |
| Pre-flight | Necessary conditions only | Some impossible inputs are reported only as incomplete search |
| Quality evidence | No 10-seed department statistics yet | Required before the pilot |
| SA | Optional, off by default | Keep as an experiment, not a product claim |

Public benchmark limitations (HSTT multi-resource reduction, ITC-2007 differences) are irrelevant to the department workflow and should not be presented as product performance.

---

## 16. Roadmap

See [`PRODUCT_ROADMAP.md`](PRODUCT_ROADMAP.md). The next steps are the department dataset, capacity audit, building and student preference terms, 10-seed validation, and the advisor pilot. No solver rewrite or new metaheuristic is planned.

---

## Appendix A — File index

```
orarium_engine/
  __init__.py      public API
  __main__.py      python -m entry point
  models.py        canonical domain model, DEFAULT_RULES
  patterns.py      active-day assignment
  context.py       domains, construction, objective
  search.py        Tabu, LNS, optional SA, orchestration
  verifier.py      independent hard-constraint audit
  diagnostics.py   pre-flight proofs and failure statuses
  regeneration.py  scoped, minimal-change regeneration
  history.py       versions, backup and restore
  xlsx.py          standard-library spreadsheet reader/writer
  validation.py    structural input validation
  metrics.py       report assembly
  baseline.py      current/manual timetable
  synthetic.py     simpler dataset adapter
  cli.py           command-line interface
  studio_server.py local studio solver bridge
examples/
  studio_dataset_to_problem.py   department studio dataset → canonical Problem
  ccp_dataset_to_problem.py      CCP JSON adapter (development)
frontend/                        Timetable Studio
dataset/                         seed and development datasets
extra/                           archived research and benchmark code
tests/                           Python regression suite
run_frontend.py                  local studio launcher
```

---

## Appendix B — Canonical JSON example

```json
{
  "problem_id": "dept-fall-2026",
  "time_grid": {
    "days": ["Mon", "Tue", "Wed", "Thu", "Fri"],
    "slots": [
      {"slot_id": 0, "start": "08:30", "end": "09:30"},
      {"slot_id": 1, "start": "09:30", "end": "10:30"}
    ],
    "lab_windows": [[0, 1, 2], [3, 4, 5], [6, 7, 8]],
    "blocked": [
      {"day": "Fri", "slots": [3], "reason": "Friday prayer"}
    ]
  },
  "rooms": [
    {"room_id": "R1", "name": "Lecture 1", "type": "lecture", "capacity": 50, "building": "Main"},
    {"room_id": "L1", "name": "Lab 1", "type": "lab", "capacity": 25, "features": ["computing"]}
  ],
  "teachers": [
    {
      "teacher_id": "T1",
      "name": "Teacher 1",
      "max_weekly_hours": 15,
      "unavailable": [{"day": "Mon", "slots": [0, 1], "reason": "PhD class"}],
      "preferences": {"avoid_slots": [0]}
    }
  ],
  "sections": [
    {"section_id": "S1", "program": "BSCS", "semester": 5, "label": "BSCS-5A", "student_count": 50, "target_days": 4}
  ],
  "courses": [
    {"course_id": "C1", "code": "CS 401", "title": "Machine Learning", "credit_hours": 3, "course_type": "theory", "block_pattern": [2, 1], "required_room_type": "lecture"}
  ],
  "offerings": [
    {"offering_id": "O1", "course_id": "C1", "section_ids": ["S1"], "teacher_id": "T1", "block_pattern": [2, 1]}
  ],
  "rules": {
    "hard_4day": false,
    "hard_distinct_course_days": true,
    "max_days_per_section": 4
  }
}
```

---

## Appendix C — Glossary

- **Block** — atomic meeting of an offering; `(offering_id, block_index)` plus duration.
- **Domain** — set of locally legal placements of one block.
- **Placement** — concrete `(day, start, slots, room)` assignment for a block.
- **Offering** — a course taught to one or more sections by one teacher.
- **Hard constraint** — rule that must hold; violation penalty 100,000.
- **Soft constraint** — weighted preference contributing to the objective.
- **Tabu tenure** — number of recent moves kept forbidden.
- **Aspiration** — override permitting a tabu move that improves the global best.
- **LNS** — Large Neighbourhood Search; destroy part of a solution and repair it.
- **Delta evaluation** — recomputing only the parts of the objective affected by a move.
- **Verified feasible** — the independent verifier reports zero hard violations.
