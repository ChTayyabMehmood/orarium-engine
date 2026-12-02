# Orarium — Product Roadmap

> Archived planning document. Current status is in `docs/LIMITATIONS.md` and `IMPLEMENTATION_CHECKLIST.md`.

**Goal:** deliver one verified weekly timetable generator for one university department.  
**Status:** engine and studio built; department dataset, capacity audit, deployment configuration, and pilot remain.  
**Product definition:** [`PRODUCT.md`](../../docs/PRODUCT.md)  
**Progress (2026-12-03):** the capacity report, spreadsheet import of allocations and availability, priority presets, version comparison and repair preview below are implemented. Measured results and open policy questions are in [`ACCEPTANCE.md`](../../docs/ACCEPTANCE.md).

This roadmap replaces the earlier general-purpose plan. No new metaheuristic, GA, CP-SAT, multi-tenant API, or public benchmark campaign is planned.

---

## Phase 0 — Lock the product scope

**Status: Done**

- Define the product as a single-department deployment.
- Document the department's hard and soft constraints.
- Document the target dataset (101 courses, 16 sections, 35 teachers, 8 lecture rooms, 5 labs, 45 periods).
- Rewrite README, technical documentation, frontend guide, and dataset guide around this scope.
- Explicitly defer GA, CP-SAT, public benchmarks, and multi-university support.

**Acceptance:** all repository documentation describes one department, not a general engine.

---

## Phase 1 — Department dataset and capacity audit

**Status: Next**

### Work

1. Collect the department's real data:
   - 101+ courses with credit hours and lecture/lab type,
   - 16+ sections with strengths (25/50),
   - 35+ teachers with availability, commitments, and preferences,
   - 8 lecture rooms and 5 labs with capacity/type/building,
   - Monday–Friday × 9 hourly periods (8:30 AM–5:30 PM), lab windows, any Friday prayer or CSP/event blocks.
2. Create a CSV/JSON collection template aligned with `orarium.dataset.v1`.
3. Build the department dataset and load it into the studio.
4. Add an aggregate capacity checker:
   - theory demand vs 8 lecture rooms × 45 periods,
   - lab sessions vs 5 labs × 15 windows,
   - section hours vs 45 periods,
   - teacher demand vs availability,
   - shared-elective room capacity.
5. Fix data-quality errors before solving.

### Acceptance

- The dataset validates.
- The capacity report states whether the instance is feasible, tight, or infeasible.
- Any infeasibility is explained by entity and rule, not discovered after a long solve.

### Why this is first

With 8 lecture rooms restricted to lectures, theory supply is at most 360 room-hours/week. If the department's theory demand is at or above that, no solver can produce a legal timetable. The capacity audit must come before algorithm tuning.

---

## Phase 2 — Deployment configuration and hard-rule fidelity

**Status: Next**

### Work

1. Keep the approved default: four teaching days as a soft section preference, five allowed. **Done.**
2. Use nine hourly periods; approve lab windows (default `[0,1,2]`, `[3,4,5]`, `[6,7,8]`) and enter Friday prayer and CSP/event blocks.
3. Set `required_room_type` on every course; reject missing values.
4. Confirm whether a split course's sessions must fall on different days (the Studio currently requires it).
5. Enter explicit enrollment on shared electives.
6. Enter hard unavailable windows for part-time teachers, admin duties, MS/PhD classes, and consultancy.
7. Decide with the advisor whether weekly/daily teacher caps are hard or soft.
8. Add verification tests for every department hard rule.

### Acceptance

- A deliberately invalid schedule is caught for every hard rule.
- The five-day fallback is covered by a regression test.
- Shared-elective capacity uses total enrollment.
- No lecture can be placed in a lab.

---

## Phase 3 — Soft-rule completeness and trade-off control

**Status: Planned**

### Work

1. Add building clustering using `Room.building` (soft term).
2. Implement `s10_student_pref` using section preferred days/avoid slots.
3. Add section-specific blocked windows for CSP/events if the advisor requires them.
4. Support multi-block fixed times if the department pins more than the first block.
5. Add three weight presets:
   - Balanced,
   - Student-first,
   - Teacher-first.
6. Add a simple comparison view: hard violations, soft score, gaps, room switches, teacher balance.
7. Document the chosen trade-off in the generated report.

### Acceptance

- The three presets produce visibly different, explainable timetables.
- Building movement is measurable.
- Student preferences are reflected without breaking hard rules.
- The coordinator can explain why a timetable was chosen.

---

## Phase 4 — Validation and advisor pilot

**Status: Planned**

### Work

1. Run **10 seeds** at 120–300 s on the department dataset.
2. Record:
   - hard violations per seed,
   - soft score,
   - gaps,
   - room/building switches,
   - teacher balance,
   - runtime,
   - contact-hour compliance,
   - lab compliance.
3. Fix data and configuration issues until 10/10 seeds are verified.
4. Review a sample week with the advisor.
5. Resolve the advisor's additional rules and re-run.
6. Add a CI threshold or release checklist for the department instance.

### Acceptance

- 10/10 seeds reach zero hard violations.
- Every course receives 100% of contact hours.
- Every lab is three consecutive slots in a lab room.
- Friday prayer and CSP/events are respected.
- The advisor signs off on the rule interpretation.

---

## Phase 5 — Studio workflow hardening

**Status: Partly done**

### Work

1. Add CSV/Excel import for dataset preparation (JSON-only is impractical for 101 courses).
2. Add a visible capacity report before generation.
3. Add a verification badge and run summary to the result view.
4. Keep the repair flow for teacher absence and room closure.
5. Add export of the verified timetable and a run record (dataset signature, seed, time limit, verifier result).
6. Confirm the studio works on the department's computer and browser.

### Acceptance

- The coordinator can go from CSV files to a verified timetable without hand-editing JSON.
- A repair preserves unaffected sessions and re-verifies the result.
- Exported files match the reviewed timetable.

---

## Phase 6 — Handover

**Status: Planned**

### Work

1. Final report: problem, constraints, data, method, verification, results, trade-offs, limitations.
2. Demo script and screenshots.
3. Dataset documentation and anonymisation note.
4. Runbook: how to update the dataset, generate, verify, repair, export.
5. Contribution statement if required.

### Acceptance

- A new operator can reproduce the timetable from the saved dataset and seed.
- The report distinguishes verified facts from soft-quality observations.

---

## Deferred / not planned

| Item | Reason |
|---|---|
| Genetic algorithm | The current Tabu + LNS reaches the department's needs; no evidence it is required |
| CP-SAT baseline | Useful for research, not needed for one deployment |
| Public benchmark campaign (ITC/HSTT) | Outside the product scope; adapters remain engineering tools only |
| Multi-tenant SaaS | One department, one deployment |
| Public cloud API | Local trusted operation is sufficient |
| Real-time drag-and-drop optimisation | The repair workflow covers operational changes |
| Global optimality claim | The problem is NP-hard; the product claims verified feasibility, not optimality |

---

## Immediate next action

**Start Phase 1:** build the department dataset and the capacity checker. Until the capacity arithmetic is known, solver quality cannot be assessed honestly.

If the capacity check passes, proceed to Phase 2 configuration and Phase 3 soft-rule completion. If it fails, adjust the room inventory or offerings with the advisor before any further solver work.
