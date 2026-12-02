# Orarium

[![CI](https://github.com/ChTayyabMehmood/orarium-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/ChTayyabMehmood/orarium-engine/actions/workflows/ci.yml)

**A weekly timetable generator for one university department.** Orarium takes the department's courses, sections, teachers, rooms, availability, and rules, builds a complete weekly schedule, and independently re-verifies every hard constraint before the timetable is accepted.

> **Scope:** one department, one deployment. Orarium is not a general-purpose timetabling engine, a multi-university SaaS product, or a public benchmark solver. See [`PRODUCT.md`](PRODUCT.md).

---

## The product

The department's timetable coordinator needs a complete, legal weekly timetable from real, imperfect data. Orarium provides one workflow:

```
collect data → pre-flight → generate → verify → review → regenerate / repair → export
```

The final timetable is produced by the Python engine, not by the browser preview. The browser studio is the operator interface: data entry, import, validation, generation, section/teacher/room views, repair, and export.

### Target deployment

| Item | Target |
|---|---|
| Deployment | One university department |
| Courses | 101+ catalogue entries |
| Sections / batches | 16+ |
| Teachers | 35+ |
| Rooms | 8 lecture rooms + 5 labs |
| Time grid | Monday–Friday × 9 hourly periods, 8:30 AM–5:30 PM = 45 periods/week |
| Section week | Four teaching days preferred (soft); five allowed |
| Output | One verified weekly timetable per term |

The bundled seed is a demo dataset. Replace it with the department's real dataset before generating an official timetable.

---

## Quickstart

### Use the studio (recommended)

```bash
python3 -m venv .venv && . .venv/bin/activate   # Python 3.10 or newer
pip install -e .
python3 run_frontend.py
```

Then open <http://127.0.0.1:8000/frontend/>. The launcher serves the studio and a local-only Python solver endpoint.

In the studio:

1. Open **Studio & dataset → Load my data (replace all)** and load the department dataset.
2. Fix any validation errors on the **Overview** page.
3. Open **Generate**, run **Check feasibility**, choose **Solver API**, set priorities, a seed and a time limit (up to 300 s), and generate.
4. Review the **Timetable** by section, teacher, or room. Lock sessions that must not move.
5. Use selective regeneration, manual edits or **Repair** for changes. Each is previewed and verified; a failure leaves the timetable as it was.
6. Export Excel, CSV, JSON or print/PDF. Save and compare versions, and download a backup, from **Versions and backup** in the term menu.

The browser preview scheduler runs only when the solver API is unreachable and nothing is locked. It is not the final verifier. Official output must come from the Python solver API.

Saved versions are kept in `~/.local/share/orarium/` (or under `$XDG_DATA_HOME`).

### Use the command line

```bash
# Convert the studio dataset to the canonical problem
python examples/studio_dataset_to_problem.py department.json --out problem.json

# Solve and verify
python -m orarium_engine.cli solve --problem problem.json --out schedule.json --time 300
python -m orarium_engine.cli verify --problem problem.json --schedule schedule.json
```

Or from Python:

```python
from orarium_engine import Problem, SolveOptions, solve, verify_summary

problem = Problem.load("problem.json")
result = solve(problem, SolveOptions(seed=42, time_limit_sec=300))
assert result.report["status"] == "verified_feasible"
assert verify_summary(problem, result.schedule)["hard_violations"] == 0
```

---

## What the engine guarantees

- **Every hard rule is re-derived independently.** `solve()` does not trust its own score; `verify_summary()` audits the final schedule and the run is only labelled `verified_feasible` at zero hard violations.
- **The input is not mutated.** Pattern selection and search work on a deep copy.
- **Runs are reproducible.** Seeds, time limits, and JSON artifacts are recorded.
- **Failures are classified.** Invalid input, proven infeasibility, illegal locks, timeout and incomplete search are reported separately. Passing pre-flight does not prove that a timetable exists.
- **Soft preferences are weighed, not silently ignored.** Gaps, consecutive hours, teacher preferences, course spread, room stability, workload balance, last-slot theory, and fairness all contribute to the objective.

### Default search

The production path is **greedy construction → Tabu repair → LNS improvement**, followed by simulated annealing in the Studio server. The library and CLI leave simulated annealing off unless requested. The deployment does not need GA, CP-SAT, or additional algorithms.

---

## Hard constraints

The full rule set and product policy are in [`PRODUCT.md`](PRODUCT.md). In summary:

1. No teacher teaches two classes at once.
2. No room hosts two classes at once.
3. Teacher admin/MS-PhD/consultancy commitments are hard unavailable windows; preferences are soft.
4. No section attends two classes at once.
5. Room capacity is at least the section size (25/50); shared electives use total enrollment.
6. Labs go in labs; lectures never occupy labs.
7. Teachers are assigned only in available slots.
8. Every course receives its required weekly contact hours.
9. Three-credit labs are one consecutive three-slot block.
10. Additional advisor rules are handled through the discovery backlog.

**Soft:** four teaching days per section, gaps, more than three consecutive hours, teacher time preferences, course spread across days, room/building stability, teacher daily balance, theory in the last period, and student demands. Blocked windows such as Friday prayer or CSP/events are mandatory once entered.

---

## Architecture

```
department dataset (orarium.dataset.v1)
              │
              ▼
      studio validation + capacity precheck
              │
              ▼
      canonical Problem (JSON / Python object)
              │
              ▼
      day patterns (configured to the department's week)
              │
              ▼
      legal domains → greedy construction
              │
              ▼
      Tabu repair → LNS improvement
              │
              ▼
      independent verifier (verify_summary)
              │
              ▼
      studio review / repair / CSV + JSON export
```

Search and judgement are separate modules. `verifier.py` rebuilds the rules from the final schedule and never reads the solver's score. That separation is the core trust guarantee of the product.

---

## Deployment configuration

The approved default week is Monday–Friday, nine hourly periods from 8:30 AM to 5:30 PM (45 a week); four teaching days are a soft section preference. A new Studio dataset already uses it, with lab windows `[0, 1, 2]`, `[3, 4, 5]` and `[6, 7, 8]`.

Before generating an official timetable:

- Adjust lab windows if the department approves different ones.
- Add Friday prayer, CSP/event or other breaks as blocked windows; none is assumed.
- Set `required_room_type` on every course.
- Enter explicit `student_count` on shared electives.
- Enter hard unavailable windows for part-time teachers and staff with admin/MS/PhD/consultancy commitments.
- Run **Check feasibility**: 8 lecture rooms × 45 periods = 360 theory room-hours/week before blocked windows.

The Studio currently requires a split course's sessions to fall on different days; confirm this with the advisor.

---

## Dataset

The department dataset must contain at least 101 courses, 16 sections, 35 teachers, 8 lecture rooms, 5 labs, and the 45-period week. See [`dataset/README.md`](dataset/README.md) for the collection checklist and the `orarium.dataset.v1` shape.

Important modelling rule: a **course** is catalogue content; an **offering** binds a course, a teacher, and one or more sections. Create offerings only for the course-section-teacher combinations actually taught.

The bundled files in `dataset/` and `frontend/data/seed.json` are seed/demo or historical engineering data. They are not the official department dataset.

---

## Current status

| Area | Status |
|---|---|
| Canonical model, domains, greedy construction | Done |
| Tabu repair + LNS improvement | Done |
| Independent verifier + regression tests | Done |
| Studio, local solver API, repair, export | Done |
| Department dataset (101/16/35/13) | **Next** |
| Approved week: 5 days × 9 periods, soft four-day preference | Done — Studio default |
| Building clustering + student preference terms | Planned |
| 10-seed validation and advisor pilot | Planned |
| Pre-flight diagnostics and capacity report | Done |
| Locks, selective regeneration, manual edits | Done |
| Versions, comparison, backup and restore | Done |
| CSV/Excel import (allocations, availability) and Excel export | Done |
| Advisor acceptance on real data | **Next** — see [`ACCEPTANCE_NOTES.md`](ACCEPTANCE_NOTES.md) |

The engine is ready to be fitted to the department. The remaining work is the department dataset, advisor acceptance and, only if needed, further soft terms — not a solver rewrite.

---

## Documentation

- [`PRODUCT.md`](PRODUCT.md) — product definition, users, constraints, dataset, success criteria, non-goals.
- [`TECHNICAL_DOCUMENTATION.md`](TECHNICAL_DOCUMENTATION.md) — formal model, algorithms, configuration, verification, limitations.
- [`PRODUCT_ROADMAP.md`](PRODUCT_ROADMAP.md) — focused plan to reach the definition of done.
- [`frontend/README.md`](frontend/README.md) — studio workflow and solver contract.
- [`dataset/README.md`](dataset/README.md) — dataset requirements and data-quality checklist.
- [`ACCEPTANCE_NOTES.md`](ACCEPTANCE_NOTES.md) — measured results, unconfirmed policies, real-data requirements.

---

## Development

```bash
pip install -e ".[test]" ruff
ruff check orarium_engine tests
pytest -q          # browser tests also need `pip install playwright` and Chrome/Chromium; otherwise skipped
node frontend/tests/engine.test.mjs
```

CI runs `ruff`, the Python test suite, and the frontend checks on every push.

`examples/` holds the Studio and CCP JSON converters. Research, comparative benchmarks and the ITC-2007/HSTT adapters are archived in [`extra/`](extra/README.md); production code does not import them.

---

## Non-goals

Orarium does not aim to be a general-purpose scheduler, a multi-tenant service, a public API, a competitive benchmark solver, or a globally optimal optimiser. The product exists to produce and verify **this department's** weekly timetable.

---

## License

MIT — see [`LICENSE`](LICENSE).
