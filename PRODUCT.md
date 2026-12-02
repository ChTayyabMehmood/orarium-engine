# Orarium — Product Definition

**Status:** engine and studio built; department dataset, capacity audit, and pilot pending.  
**Deployment scope:** one university department.  
**Not:** a general-purpose timetabling engine, a multi-university SaaS product, or a public benchmark solver.

---

## 1. What Orarium is

Orarium generates the weekly timetable for **one university department**. The department enters its own courses, sections, teachers, rooms, availability, and rules; Orarium produces a complete weekly schedule, independently verifies every hard constraint, and lets the timetable coordinator review, repair, and export it.

The bundled seed represents a Department of Computer Science timetable. The deployment can be renamed for the actual department; the product is intentionally built for that one deployment, not for arbitrary universities.

### The product in one sentence

> A trusted weekly timetable generator for one department: hard rules are verified independently, soft preferences are balanced explicitly, and the coordinator can see and repair every change.

---

## 2. Who uses it

| User | Job |
|---|---|
| Timetable coordinator | Collect data, generate, review, repair, export |
| Department head / advisor | Confirm rules, approve the final timetable |
| Teachers | Read their weekly schedule and availability |
| Students / batch representatives | Read section timetables and raise conflicts |

The primary operator is the timetable coordinator. The system assists judgement; it does not replace the advisor's approval.

---

## 3. Deployment scope

| Item | Target |
|---|---|
| Universities | One |
| Departments | One |
| Campuses | As configured (the seed includes a main campus and visiting-faculty windows) |
| Terms | One term at a time, regenerated when data changes |
| Users | Department staff on a trusted local computer |
| Output | One verified weekly timetable per term |

There is no multi-tenant organisation model, no public cloud API, and no cross-university data model.

---

## 4. What the product must do

1. Accept the department's real, imperfect data.
2. Detect missing or contradictory data **before** a long solve.
3. Generate a complete weekly timetable.
4. Independently verify every hard constraint.
5. Explain what was violated and why, if generation fails.
6. Let the coordinator inspect by section, teacher, and room.
7. Let the coordinator repair a teacher absence or room closure without rebuilding everything.
8. Export the timetable for publication and record the run reproducibly.

---

## 5. Hard constraints

These must never be violated in a final timetable.

| # | Rule | How Orarium handles it |
|---|---|---|
| 1 | A teacher cannot teach two classes at the same time. | Teacher occupancy check in construction, evaluator, and verifier. |
| 2 | A room cannot host two classes at the same time. | Room occupancy check in construction, evaluator, and verifier. |
| 3 | A teacher may have commitments from admin work, MS/PhD classes, or industry consultancy. | Encode fixed commitments as hard unavailable windows; encode preferences as soft avoid-slots/days. |
| 4 | A section (batch) cannot attend two classes at the same time. | Section occupancy check in construction, evaluator, and verifier. |
| 5 | Room capacity must be at least the section size (25/50). | Room candidates are filtered by capacity; shared electives use explicit total enrollment. |
| 6 | Lab courses must be placed in lab rooms; lectures must not occupy labs. | Every course must declare `required_room_type`; domain construction and verifier enforce it. |
| 7 | Teachers must only be assigned in their available slots. | Hard availability windows and busy windows restrict domains and are verified. |
| 8 | Every course must receive its required weekly contact hours. | Block patterns plus a contact-hour audit in the verifier. |
| 9 | Lab sessions of 3 credit hours must be scheduled as consecutive slots. | Labs are one 3-slot block and may only start at a configured lab-window boundary. |
| 10 | Any other rule from the advisor. | Treated as a discovery backlog: each new hard rule needs domain, evaluator, and verifier support. |

### Hard-rule data requirements

- Every physical course must have `required_room_type` set to `lecture` or `lab`.
- Every part-time teacher and every teacher with admin/MS/PhD/consultancy commitments must have explicit unavailable windows.
- Every shared elective must carry the expected total enrollment, not just the size of one section.
- The Friday prayer window and any CSP/event windows must be entered as blocked windows.

If these fields are missing, the engine cannot enforce the rule. The product must reject or flag the dataset rather than silently guess.

---

## 6. Soft constraints

These are penalised, not forbidden.

| # | Rule | Orarium term / status |
|---|---|---|
| 1 | Minimise gaps in each section's day. | `s1_gap`, `s12_gap_excess` |
| 2 | Avoid more than 3 consecutive lectures for a teacher or section. | `s2_consecutive` |
| 3 | Honour teacher time preferences (e.g. no early morning). | `s3_teacher_pref`; avoid-slots and avoid-days |
| 4 | Spread a course's sessions across different days. | `s4_course_spread`; the Studio currently also requires distinct days for split courses (to be confirmed) |
| 5 | Keep a batch's classes in a small number of rooms and buildings. | Room switches (`s5`, `s14`) supported; building clustering is planned |
| 6 | Balance each teacher's daily workload. | `s6_teacher_balance` |
| 7 | Avoid theory courses in the last slot when possible. | `s7_last_slot_theory` |
| 8 | Respect the Friday prayer break. | Blocked window; hard calendar rule once entered |
| 9 | Accommodate CSP hours and weekly events. | Global blocked windows supported; section-specific events are planned |
| 10 | Accommodate student demands submitted to the department. | `Section.preferred_days` exists; a scored student-preference term is planned |

Sections also prefer a **four-day teaching week**, with a five-day fallback (`s8_extra_day`, `s15_min_days`). This is never a hard rule.

---

## 7. Conflicting objectives

The product must make these trade-offs visible rather than hide them behind one score.

| Conflict | Product policy |
|---|---|
| Minimising student gaps vs. honouring teacher preferences | Both are weighted soft terms; preset modes (Balanced / Student-first / Teacher-first) expose the choice. |
| Compact student days vs. balanced teacher workload | `s1`/`s13` vs. `s6`; compare presets before approving. |
| Fast generation vs. timetable quality | Offline generation, 5–10 minutes acceptable; run multiple seeds and keep the best verified result. |
| Full feasibility vs. every soft preference | Hard violations cost 100,000; feasibility always wins. Soft preferences are best-effort. |
| Room utilisation vs. student convenience | Room-fit and room-stability terms vs. gap/compactness terms; coordinator chooses the preset. |

The final decision belongs to the timetable coordinator and advisor. Orarium reports the trade-off; it does not pretend there is one perfect timetable.

---

## 8. Dataset requirements

The department must provide at least:

| Entity | Minimum | Notes |
|---|---:|---|
| Courses | 101 | Course catalogue with credit hours and lecture/lab type |
| Sections / batches | 16 | Program, semester, strength (typically 25 or 50) |
| Teachers | 35 | Availability, commitments, preferences, weekly/daily caps |
| Lecture rooms | 8 | Capacity and building |
| Labs | 5 | Capacity, equipment/features |
| Time slots | 45/week | Monday–Friday × 9 hourly periods (8:30 AM–5:30 PM), with lab windows and any blocked breaks; four section days preferred (soft) |

### Important modelling rule

A **course** is catalogue content only. A teaching **offering** binds a course, a teacher, and one or more sections. Do not create 101 × 16 offerings. Create offerings only for the course-section-teacher combinations that are actually taught.

### Imperfect data is expected

| Imperfection | Handling |
|---|---|
| Missing teacher preferences | Leave optional; use department defaults; flag in validation |
| Uneven teacher loads | Weekly/daily caps and balance penalty |
| Shared electives across batches | One offering with multiple sections and explicit total enrollment |
| Part-time teachers | Lower weekly cap plus explicit available windows |
| Rooms of different capacities | Capacity filter; shared electives need large enough rooms |
| Missing room features | Validation warning; required features are enforced only when declared |
| Incomplete meeting patterns | Normalise to a valid block pattern; reject impossible contact hours |

---

## 9. Capacity reality check

Before solving, compare demand with supply. With the stated inventory:

### Theory rooms

```
8 lecture rooms × 45 periods/week = 360 theory room-hours/week
```

Blocked windows such as Friday prayer and CSP/events reduce this. If 16 sections each need 15 theory hours/week, demand is **240**, or two thirds of the raw supply.

### Labs

```
5 labs × 3 lab windows/day × 5 days = 75 three-hour lab sessions/week
```

If the department needs more than 75 lab sessions (fewer once windows are blocked), the instance is infeasible with the current inventory.

### Sections and teachers

```
16 sections × 45 periods = 720 section-hours/week (576 within four days)
35 teachers × available hours = teacher supply
```

Section capacity is usually comfortable. Teacher supply may be tight for specialised courses with few qualified teachers.

### Shared electives

A shared elective for three sections of 50 students needs a **150-seat room**, not a 50-seat room. Enter the real total enrollment.

**If the capacity check fails, no metaheuristic can fix it.** The correct response is to add rooms, reduce offerings, relax a rule, or split the elective.

---

## 10. Definition of done

The product is done for this deployment when:

1. The department dataset is loaded and validated.
2. The capacity precheck reports a feasible or explicitly explained instance.
3. **10 out of 10 seeds** reach **zero hard violations** within 5–10 minutes each.
4. Every course receives 100% of its required contact hours.
5. Every lab is three consecutive slots in a lab room.
6. Friday prayer and CSP/event windows are respected.
7. The advisor reviews a sample week and confirms the rule interpretation.
8. Soft quality is stable across seeds, and the chosen trade-off is documented.
9. The coordinator can generate, inspect, repair, and export from the studio.
10. The run is reproducible from the saved dataset, seed, and time limit.

---

## 11. Explicit non-goals

Orarium is **not** trying to be:

- a general-purpose timetabling engine for arbitrary universities;
- a multi-tenant or multi-campus SaaS platform;
- a public API service;
- a competitive solver for ITC-2007, HSTT, or other public benchmarks;
- a genetic-algorithm or CP-SAT research platform;
- a globally optimal scheduler (the problem is NP-hard);
- a real-time drag-and-drop optimiser;
- a mobile app.

The public benchmark adapters in `examples/` remain as engineering regression tools. They are not product targets and their results are not marketing claims.

---

## 12. Current status

| Area | Status |
|---|---|
| Canonical model, domain construction, greedy construction | Done |
| Tabu repair and LNS improvement | Done |
| Independent verifier | Done |
| Studio, local solver API, repair preview, export | Done |
| Bundled demo seed | Done — demo only, not the department dataset |
| Department dataset (101/16/35/13) | **Next** |
| Capacity precheck | Done — in the Studio before generation |
| Approved week: 5 days × 9 periods, soft four-day preference | Done — Studio default |
| Building clustering soft term | Planned |
| Student-preference soft term | Planned |
| Section-specific CSP/event windows | Partial — global blocked windows only |
| 10-seed validation and advisor pilot | Planned |
| CSV/Excel import for allocations and availability; Excel export | Done |
| Pre-flight diagnostics, locks, selective regeneration, versions and backup | Done |

---

## 13. Documentation map

| Document | Purpose |
|---|---|
| [`README.md`](README.md) | Product overview, quickstart, current status |
| [`TECHNICAL_DOCUMENTATION.md`](TECHNICAL_DOCUMENTATION.md) | Formal model, algorithms, configuration, limitations |
| [`PRODUCT_ROADMAP.md`](PRODUCT_ROADMAP.md) | Phased plan to reach the definition of done |
| [`frontend/README.md`](frontend/README.md) | Studio workflow and solver contract |
| [`dataset/README.md`](dataset/README.md) | Dataset collection requirements and data-quality checklist |
| [`ACCEPTANCE_NOTES.md`](ACCEPTANCE_NOTES.md) | Measured results and open policy questions |
