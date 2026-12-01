# Orarium Engine

[![CI](https://github.com/ChTayyabMehmood/orarium-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/ChTayyabMehmood/orarium-engine/actions/workflows/ci.yml)

A near-optimal university timetabling engine: it normalises messy input into a canonical problem, builds a compact weekly schedule with a hybrid Tabu + LNS + SA metaheuristic, and independently re-verifies every hard constraint. The solver uses only the Python standard library; the workbook is never modified.

## Quickstart

```bash
pip install -e .
python -m orarium_engine.cli import-real --excel "Finalize Timetable Fall 2026.xlsx" --out problem.json
python -m orarium_engine.cli solve --problem problem.json --out schedule.json --time 60
python -m orarium_engine.cli verify --problem problem.json --schedule schedule.json
```

Or from Python:

```python
from orarium_engine import Problem, solve, verify
problem = Problem.load("problem.json")
result = solve(problem, time_limit_sec=60)
assert verify(problem, result.schedule)["hard_violations"] == 0
```

## Architecture

```
  Excel / JSON / Python object
            │
            ▼
  xlsx.py → importer.py / synthetic.py     (normalise into canonical Problem)
            │
            ▼
  patterns.py                              (≤4 active days per section)
            │
            ▼
  context.py                               (legal domains → greedy construction → objective)
            │
            ▼
  search.py                                (Tabu repair → LNS polish → SA diversify)
            │
            ▼
  verifier.py                              (independent hard-constraint audit)
            │
            ▼
  metrics.py → CLI / CSV export
```

The boundary between the adapters and the generic core is deliberate: only the adapters know university-specific names, rooms and policies. Search and judgement are separate programs — `verifier.py` re-derives every hard rule from the final schedule and never trusts the solver's own score.

## Public API (v0.1.0 — frozen)

Only `Problem`, `solve`, `verify`, the model types and the CLI are public. Everything else is internal.

```python
from orarium_engine import Problem, solve, verify, SolveOptions
result = solve(problem, SolveOptions(seed=42, time_limit_sec=60, use_sa=True))
report = verify(problem, result.schedule)   # {"hard_violations": 0, "by_type": {}, ...}
```

## Benchmarks

Measured in this repository with fixed seeds (all runs independently verified):

| Instance | Blocks | Initial cost | Final cost | Hard violations | Runtime |
|---|---:|---:|---:|---:|---:|
| Spreadsheet-free demo (`demo_problem.json`) | 6 | 188 | 100 | 0 | 0.2 s |
| Synthetic regression problem | 11 | 698 | 432 | 0 | 0.55 s |

Documented reference from the project tests (workbook not committed here): 22 sections, 180 offerings, 244 blocks; the manual baseline has 26 hard violations and the engine reaches 0 with all sections on ≤4 days in roughly 60 s.

Compare methods under an equal budget with:

```bash
python -m orarium_engine.cli benchmark --problem problem.json --seconds 12
```

## CLI

```bash
python -m orarium_engine.cli import-real    --excel workbook.xlsx --out problem.json
python -m orarium_engine.cli import-synthetic --input data.json --out problem.json
python -m orarium_engine.cli solve          --problem problem.json --out schedule.json --time 60
python -m orarium_engine.cli verify         --problem problem.json --schedule schedule.json
python -m orarium_engine.cli baseline       --problem problem.json --out baseline.json
python -m orarium_engine.cli export         --problem problem.json --schedule schedule.json --outdir export/
python -m orarium_engine.cli scenarios      --problem problem.json
python -m orarium_engine.cli benchmark      --problem problem.json
python -m orarium_engine.cli run-real       --excel workbook.xlsx --outdir engine_output
```

## Documentation and visualisation

- [`TECHNICAL_DOCUMENTATION.md`](TECHNICAL_DOCUMENTATION.md) — formal problem definition, algorithms, complexity and roadmap.
- [`simulation.html`](simulation.html) — standalone animated walkthrough of the whole pipeline on a 3-teacher / 3-course / 4-section example.

## Development

```bash
pip install -e ".[test]" ruff
ruff check orarium_engine tests
pytest -q
```

Tests that need the private university workbook or the 105-course dataset are skipped automatically when those files are absent.

## Repository scope

This repository contains the engine only: solver, adapters, CLI and tests. Datasets and the product UI belong to a separate repository that depends on this package.

## License

MIT — see [LICENSE](LICENSE).
