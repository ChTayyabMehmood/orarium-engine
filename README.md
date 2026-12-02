# Orarium

[![CI](https://github.com/ChTayyabMehmood/orarium-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/ChTayyabMehmood/orarium-engine/actions/workflows/ci.yml)

A weekly timetable generator for one university department. A coordinator enters courses, sections, teachers, rooms and rules in a browser Studio; a Python engine builds the week; an independent verifier re-checks every mandatory rule before the result is accepted.

It runs on one trusted local computer. It is not a multi-user service, and it has not yet been accepted on real department data.

## Quick start

Requires Python 3.10 or newer. Node 20 or newer is needed only for tests.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
python3 run_frontend.py
```

The Studio opens at <http://127.0.0.1:8000/frontend/> with a demo dataset. To produce a timetable from your own data, follow the [user guide](docs/USER_GUIDE.md).

> The bundled demo dataset cannot be scheduled as stored: two shared classes have 75 students and eligible rooms hold 50. The Studio's feasibility check reports this. See [acceptance notes](docs/ACCEPTANCE.md).

## Default week

Monday–Friday, nine hourly periods from 8:30 AM to 5:30 PM. Sections prefer four teaching days; a fifth is allowed. Lab windows, closed periods and priorities are editable.

## What it does

- Generates a complete weekly timetable and verifies it independently.
- Says why generation failed: invalid input, proven infeasible, illegal lock, timeout or incomplete search.
- Locks sessions, regenerates a selection with as few moves as possible, validates manual edits and repairs closures or absences. A failed change leaves the timetable untouched.
- Saves versions per semester, compares and restores them, and writes backup files.
- Imports allocations and teacher availability from CSV or `.xlsx`; exports Excel, CSV, JSON and print/PDF.

## Folder structure

```
orarium_engine/   Python engine, verifier, local server, CLI (no third-party dependencies)
frontend/         Browser Studio: plain ES modules, no build step
examples/         Studio dataset → engine problem converter
tests/            Python and browser tests; tests/fixtures/ holds synthetic data
docs/             Developer and operator documentation
extra/            Archived research, benchmarks, legacy adapters and documents
run_frontend.py   Starts the Studio and the local solver
```

## Documentation

| Document | Read it for |
|---|---|
| [User guide](docs/USER_GUIDE.md) | Operating the Studio from data entry to export |
| [Setup and deployment](docs/SETUP.md) | Installation, configuration, command line, backups |
| [Architecture](docs/ARCHITECTURE.md) | Components, module map, how to extend the system |
| [Scheduling](docs/SCHEDULING.md) | Constraints, algorithms, verification, failure reasons |
| [Data and storage](docs/DATA.md) | Dataset format, spreadsheet templates, database |
| [API](docs/API.md) | HTTP endpoints, Python and command-line interfaces |
| [Testing](docs/TESTING.md) | Test suites and continuous integration |
| [Limitations and next steps](docs/LIMITATIONS.md) | Known gaps, pending department decisions, future work |
| [Acceptance notes](docs/ACCEPTANCE.md) | Measured results and requirements for real acceptance |
| [Product scope](docs/PRODUCT.md) | Users, purpose and non-goals |

## Checks

```bash
pip install -e ".[test]" "ruff==0.17.6"
ruff check orarium_engine tests examples run_frontend.py
pytest -q
node frontend/tests/engine.test.mjs
```

## License

MIT — see [LICENSE](LICENSE).
