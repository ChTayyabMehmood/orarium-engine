<!--
ORARIUM ENGINE  ·  PHASE 04 / 20  ·  Engine documentation

WHY THIS PHASE EXISTS
Give a reader the 60-second path: install, import, solve, verify.

DESIGN NOTES
- Documents the public API and the CLI contract that later versions must not break.
- Explains the two-layer design: generic core plus university-specific adapters.
-->

# Orarium Engine

A near-optimal university timetabling engine. It reads a real university
workbook (or a synthetic JSON dataset), normalises it into a canonical
problem, builds a compact weekly schedule with a hybrid metaheuristic, and
then **independently re-verifies every hard constraint**.

The engine is the core library. The product UI lives in a separate repository
and consumes this engine as a dependency.

## Why this engine exists

A university timetable is an NP-hard constraint problem. The manual Fall 2026
timetable had **26 hard violations**: a room double-booking, seven theory
classes placed in labs, eight sections meeting on five days, and nine uses of
blocked Wednesday/Friday windows. The engine produces a schedule with **0 hard
violations** and all 22 sections on at most four days, in roughly 60 seconds.

The architectural centrepiece is separation of powers: the search module
proposes a schedule, and a separate verifier re-derives the rules from the
final schedule. The solver's own score is never trusted.

## Install

```bash
pip install -e .
```

Python 3.10+. The solver itself uses only the standard library; pytest is
needed only for the test suite.

## Public API (v0.1.0 — frozen contract)

```python
from orarium_engine import Problem, solve, verify

problem = Problem.load("problem.json")
result = solve(problem, time_limit=60)
report = verify(problem, result.schedule)
assert report.hard_violations == 0
```

Only `Problem`, `solve`, `verify` and the CLI are public. Everything else is
internal and may change between releases.

## CLI

```bash
# Import the university workbook into the canonical problem
python -m orarium_engine.cli import-excel \
  --excel "Finalize Timetable Fall 2026.xlsx" \
  --out problem.json

# Solve and verify
python -m orarium_engine.cli solve \
  --problem problem.json --out schedule.json --time 60

# Independently verify an existing schedule
python -m orarium_engine.cli verify \
  --problem problem.json --schedule schedule.json

# Change-resilience scenarios and algorithm comparison
python -m orarium_engine.cli scenarios --problem problem.json
python -m orarium_engine.cli benchmark --problem problem.json
```

## Architecture (20 phases)

```
Phase 05-06  public API + canonical problem model
Phase 07-08  read-only workbook reader + university-specific adapter
Phase 09-10  four-day pattern layer + domains/construction/objective
Phase 11     hybrid search: greedy -> Tabu -> LNS -> SA
Phase 12     independent hard-constraint verifier
Phase 13-17  reports, scenarios, benchmark, baseline, synthetic adapter
Phase 18-19  CLI + module entry point
Phase 20     regression suite
```

The boundary between phases 08 and 09 is the one that matters: everything
before it understands university-specific input, everything after it is
generic scheduling machinery. Data-driven domains mean rooms, sections,
teachers, courses and the time grid can be added or removed without touching
solver code.

## Repository scope

This repository contains the engine only: solver core, adapters, CLI, tests
and documentation. Datasets, the read-only frontend console and the future
application belong to the product repository, which depends on this package.

## License

MIT — see [LICENSE](LICENSE).
