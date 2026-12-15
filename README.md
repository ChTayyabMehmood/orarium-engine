# Orarium

[![CI](https://github.com/ChTayyabMehmood/orarium-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/ChTayyabMehmood/orarium-engine/actions/workflows/ci.yml)

A weekly timetable generator for one university department. A coordinator enters courses, sections, teachers, rooms and rules in a browser Studio; a Python engine builds the week; an independent verifier re-checks every mandatory rule before the result is accepted.

It runs on one trusted local computer by default. An authenticated single-coordinator Vercel deployment (FastAPI + Neon PostgreSQL) is also implemented; see [DEPLOYMENT_VERCEL.md](docs/DEPLOYMENT_VERCEL.md). It is not a multi-user service, and it has not yet been accepted on real department data.

## Scheduling engine modes

Settings → **Scheduling Engine** has two toggles that select how the week is
built:

- **Hybrid** (default) — Google OR-Tools CP-SAT optimizes a complete timetable,
  then the Orarium custom engine polishes it with the remaining budget. The best
  independently verified result is kept.
- **CP-SAT only** — CP-SAT alone; no custom search. It optimizes the engine's
  own weighted score and reports `optimal` only with a real proof.
- **Orarium custom engine only** — greedy construction, Tabu, LNS, simulated
  annealing and Kempe chains. This mode works with no OR-Tools installed.

The CP-SAT toggle needs `pip install -e ".[solver]"`; it is disabled when the
extra is missing. The active mode, OR-Tools availability and a cloud/local
resource profile are shown in Settings and travel with every solve. Manual
editing, selective repair, locks, undo, exports and publishing work in all
three modes because every candidate still passes the same independent verifier.
See [SCHEDULING.md](docs/SCHEDULING.md) and the evidence in
[`tools/benchmark_solver_modes/`](tools/benchmark_solver_modes/).

## Quick start

Requires Python 3.10 or newer. Node 20 or newer is needed only for tests.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
python3 run_frontend.py
```

The Studio opens at <http://127.0.0.1:8000/frontend/> with a fictional sample department and its timetable. To use your own data, follow the [user guide](docs/USER_GUIDE.md).

## Hosted deployment

The same Studio and engine can run as one authenticated Vercel project with
Neon PostgreSQL, while the local launcher keeps using SQLite. `app.py` exposes
the FastAPI adapter (`orarium_engine.cloud`) and shares all request logic with
the local server; set `ORARIUM_DATABASE_URL`, a coordinator password hash and a
session secret to enable the cloud shape. See
[DEPLOYMENT_VERCEL.md](docs/DEPLOYMENT_VERCEL.md) for the exact environment
variables and the Neon/Vercel steps.

> A public deployment has not been created from this repository yet; the
> deployment adapter, storage, authentication and tests are complete and pass
> locally.

## Student gaps and visiting teachers

The generator treats 1–2 student gaps per section per week as the target
(`student_gap_target`, default 2) and penalises every gap above it. The
Timetable header shows the selected section's weekly gap count, and the Quality
report lists every section above the target. Visiting teachers' wishes carry a
50× higher soft weight than regular teachers' wishes, and the Generate panel
keeps their current classes in place by default.

The official BS(CS&IT) Fall 2026 workbook in
[`datasets/official/`](datasets/official/README.md) is the real-data study: the
original timetable had 77 student gaps; the generated week had 7, with no
section above the 2-gap target, zero hard violations and zero visiting-teacher
wish misses.

## Assignment 3 handover

Load `datasets/assignment-3.json` through **Import → JSON dataset or updates**. Follow the [Assignment 3 guide](docs/ASSIGNMENT_3.md) for the recorded workflow, evidence reproduction, and the dataset assumptions. Use **University timetable workbook** to import department sheets locally. The workbook review identifies source rows that require coordinator confirmation before publication.

## Quick add

Open **Data → Quick add JSON** to add teachers, sections, courses, rooms, or allocations. The dialog offers an example and a downloadable schema for the current working week. Existing IDs update records. New records need the fields listed in the field guide.

## Default week

Monday–Friday, nine hourly periods from 8:30 AM to 5:30 PM. Sections prefer four teaching days (a fifth is allowed), and days of four hours or fewer prefer to start by 9:30. All policies are editable.

## What it does

- Imports all department data from JSON, with a built-in reference and validation.
- Records exact availability and preferences for all classes, theory or labs, with morning and late-period shortcuts.
- Gives faculty a local timetable and request inbox with coordinator review and teacher-only exports. See the [teacher workflow](docs/TEACHER_WORKFLOW.md).
- Generates a complete timetable for all sections together and verifies it independently; says why when it cannot.
- Lets the coordinator click a class to lock, move or change its room, rearrange a selection, and handle an absent teacher or closed room, with preview and undo.
- Reports quality as plain questions with the affected sections and teachers.
- Publishes only valid timetables; exports Excel and print/PDF by department, section, teacher or room.
- Keeps versions per semester, compares and restores them, and writes backup files.

## Folder structure

```
app.py            Vercel FastAPI entrypoint (imports orarium_engine.cloud)
orarium_engine/   Python engine, verifier, local server, FastAPI adapter, storage
frontend/         Browser Studio: plain ES modules, no build step
examples/         Studio dataset → engine problem converter
tests/            Python and browser tests; tests/fixtures/ holds synthetic data
docs/             Developer and operator documentation
extra/            Archived research, benchmarks, legacy adapters and documents
run_frontend.py   Starts the Studio and the local solver
vercel.json       Function duration, bundle excludes and security headers
requirements.txt  Runtime dependencies for the Vercel function
```

## Documentation

| Document | Read it for |
|---|---|
| [User guide](docs/USER_GUIDE.md) | Operating the Studio from data entry to export |
| [Setup and deployment](docs/SETUP.md) | Installation, configuration, command line, backups |
| [Vercel deployment](docs/DEPLOYMENT_VERCEL.md) | FastAPI adapter, Neon, Vercel, environment variables, security |
| [Architecture](docs/ARCHITECTURE.md) | Components, module map, how to extend the system |
| [Scheduling](docs/SCHEDULING.md) | Constraints, algorithms, verification, failure reasons |
| [Data and storage](docs/DATA.md) | Dataset format and database |
| [JSON import reference](docs/JSON_IMPORT.md) | Fields, examples and teacher availability |
| [API](docs/API.md) | HTTP endpoints, Python and command-line interfaces |
| [Testing](docs/TESTING.md) | Test suites and continuous integration |
| [Limitations and next steps](docs/LIMITATIONS.md) | Known gaps, pending department decisions, future work |
| [Acceptance notes](docs/ACCEPTANCE.md) | Measured results and requirements for real acceptance |
| [Product scope](docs/PRODUCT.md) | Users, purpose and non-goals |
| [Product plan](PRODUCT_PLAN.md) | The approved redesign and its reasons |

## Checks

```bash
pip install -e ".[dev]"
ruff check orarium_engine tests examples run_frontend.py extra tools app.py
pytest -q
node frontend/tests/engine.test.mjs
node frontend/tests/persistence.test.mjs
node frontend/tests/quick-json.test.mjs
node frontend/tests/solver-settings.test.mjs
node frontend/tests/cloud-session.test.mjs
```

`.[research]` adds NumPy, Matplotlib and python-docx for the assignment figures
and the editable report. Agents working on the codebase should read
[AGENTS.md](AGENTS.md) first.

## License

MIT — see [LICENSE](LICENSE).
