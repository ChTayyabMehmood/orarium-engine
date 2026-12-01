# Orarium Engine

[![CI](https://github.com/ChTayyabMehmood/orarium-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/ChTayyabMehmood/orarium-engine/actions/workflows/ci.yml)

A near-optimal university timetabling engine: **JSON in, JSON out**. It reads a canonical problem, builds a compact weekly schedule with a hybrid Tabu + LNS + SA metaheuristic, and independently re-verifies every hard constraint. Pure standard library, zero runtime dependencies.

## Quickstart

```bash
pip install -e .
python -m orarium_engine.cli import-synthetic --input data.json --out problem.json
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
  canonical Problem JSON  (or a Python Problem object)
             │
             ▼
  synthetic.py            (optional: simpler dataset → canonical Problem)
             │
             ▼
  patterns.py             (≤4 active days per section)
             │
             ▼
  context.py              (legal domains → greedy construction → objective)
             │
             ▼
  search.py               (Tabu repair → LNS polish → SA diversify)
             │
             ▼
  verifier.py             (independent hard-constraint audit)
             │
             ▼
  metrics.py → CLI / CSV + JSON export
```

Search and judgement are separate programs: `verifier.py` re-derives every hard rule from the final schedule and never trusts the solver's own score.

## Public API (v0.1.0 — frozen)

Only `Problem`, `solve`, `verify`, the model types and the CLI are public. Everything else is internal.

```python
from orarium_engine import Problem, solve, verify, SolveOptions
result = solve(problem, SolveOptions(seed=42, time_limit_sec=60, use_sa=True))
report = verify(problem, result.schedule)   # {"hard_violations": 0, "by_type": {}, ...}
```

## Input format

`Problem.load()` expects the canonical JSON produced by `Problem.save()`. A `synthetic.py` adapter is also available for simpler dataset files:

```json
{
  "metadata": {"dataset_name": "my-instance"},
  "time_grid": {"days": ["Mon"], "slots": [{"slot_id": 0, "start": "08:30", "end": "09:25"}],
                "lab_windows": [[0]], "blocked_windows": []},
  "rooms": [{"room_id": "R1", "type": "lecture", "capacity": 50}],
  "teachers": [{"teacher_id": "T1", "max_weekly_hours": 15}],
  "sections": [{"section_id": "S1", "program": "BSCS", "semester": 1,
                "student_count": 30, "target_days": 4}],
  "courses": [{"course_id": "C1", "block_pattern": [2], "required_room_type": "lecture"}],
  "offerings": [{"offering_id": "O1", "course_id": "C1", "section_id": "S1",
                 "teacher_id": "T1", "block_pattern": [2]}]
}
```

## Benchmarks

Measured with a fixed seed on the deterministic in-memory regression problem (independently verified):

| Instance | Blocks | Initial cost | Final cost | Hard violations | Runtime |
|---|---:|---:|---:|---:|---:|
| Regression fixture (`tests/factories.py`) | 11 | 698 | 432 | 0 | 0.55 s |

Compare methods under an equal budget with:

```bash
python -m orarium_engine.cli benchmark --problem problem.json --seconds 12
```

## CLI

```bash
python -m orarium_engine.cli import-synthetic --input data.json --out problem.json
python -m orarium_engine.cli solve          --problem problem.json --out schedule.json --time 60
python -m orarium_engine.cli verify         --problem problem.json --schedule schedule.json
python -m orarium_engine.cli baseline       --problem problem.json --out baseline.json
python -m orarium_engine.cli export         --problem problem.json --schedule schedule.json --outdir export/
python -m orarium_engine.cli scenarios      --problem problem.json
python -m orarium_engine.cli benchmark      --problem problem.json
```

## Documentation

- [`TECHNICAL_DOCUMENTATION.md`](TECHNICAL_DOCUMENTATION.md) — formal problem definition, algorithms, complexity and roadmap.

## Development

```bash
pip install -e ".[test]" ruff
ruff check orarium_engine tests
pytest -q
```

All 14 tests run without any external dataset; CI runs them on every push.

## Repository scope

This repository contains the engine only: canonical model, adapters, solver, verifier, CLI and tests. Datasets and the product UI belong to separate repositories that depend on this package.

## License

MIT — see [LICENSE](LICENSE).
