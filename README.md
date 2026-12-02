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
from orarium_engine import Problem, solve, verify_summary
problem = Problem.load("problem.json")
result = solve(problem, time_limit_sec=60)
assert verify_summary(problem, result.schedule)["hard_violations"] == 0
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
from orarium_engine import Problem, solve, verify_summary, SolveOptions
result = solve(problem, SolveOptions(seed=42, time_limit_sec=60, use_sa=True))
report = verify_summary(problem, result.schedule)   # {"hard_violations": 0, "by_type": {}, ...}
```

`result.report["status"]` is `verified_feasible` only when the verifier finds
no hard violations; otherwise it is `violations`. The full verification summary
is in `result.report["verification"]`. Use `validate_problem(problem)` to
check structural input before solving. For a shared offering, capacity defaults
to the sum of its section sizes; set `student_count` on the offering when the
actual enrollment differs (for example, an elective shared across sections).
Teacher daily limits apply when `hard_teacher_daily_cap` is enabled; each
teacher's own cap and the configured global cap both apply.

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

### Public benchmark: HSTT Australia BGHS98

The [`examples/hstt_xml_to_json.py`](examples/hstt_xml_to_json.py) adapter converts the
[ITC-style High School Timetabling XML](https://www.utwente.nl/en/eemcs/dmmp/hstt/datasets/Australia/BGHS98/AustraliaBGHS98.xml)
into the canonical JSON format (it can also download the URL directly):

```bash
python examples/hstt_xml_to_json.py \
  https://www.utwente.nl/en/eemcs/dmmp/hstt/datasets/Australia/BGHS98/AustraliaBGHS98.xml \
  --out bghs98.json
python -m orarium_engine.cli solve --problem bghs98.json --out bghs98_schedule.json --time 120
python -m orarium_engine.cli verify --problem bghs98.json --schedule bghs98_schedule.json
```

| Instance | Blocks | Initial hard | Final hard | Soft | Runtime | Verified |
|---|---:|---:|---:|---:|---:|---|
| AU-BG-98 (BGHS98) | 777 | 76 | 39 | 8 899 | 180 s | 39 section overlaps |
| ITC-2007 ToyExample | 13 | — | 0 | 180 | 16 s | 0 |
| ITC-2007 comp01 | 106 | — | 0 | 7 740 | 60 s | 0 |
| ITC-2007 comp13 | 230 | — | 0 | 18 916 | 90 s | 0 |
| ITC-2007 comp05 | 149 | 28 | 8 | 44 249 | 120 s | 2 section overlaps + 6 split-day violations |

The benchmark exposed a fairness-metric O(sections²) bottleneck; after caching
per-section-day statistics, delta evaluation dropped from 5.6 ms to 0.8 ms on
this instance (full evaluation: 23.8 ms), a **30× speedup**. Tabu now mixes
single-block moves with pairwise swaps and bounded Kempe chains, and greedy
restarts prioritise offerings that previously failed; together these reduced
verified hard violations from 43 to 39 at the same instance.

**Known adapter limitations:** events with multiple teachers/rooms are reduced to
their first resource, split events are approximated with 2-hour blocks, and
workload/spread preferences are not modelled. The engine therefore does not yet
reach zero hard violations on this full benchmark; it is a stress test, not a
claimed optimal result.

### ITC-2007 curriculum timetabling

[`examples/ctt_to_json.py`](examples/ctt_to_json.py) converts the standard
`.ctt` format from [Docheinstein/itc2007-cct](https://github.com/Docheinstein/itc2007-cct/tree/master/datasets):

```bash
python examples/ctt_to_json.py comp01.ctt --out comp01.json
python -m orarium_engine.cli solve --problem comp01.json --out comp01_schedule.json --time 60
python -m orarium_engine.cli verify --problem comp01.json --schedule comp01_schedule.json
```

Courses in a curriculum become conflicting sections, the assigned teacher comes
from the file, unavailability constraints become `Course.unavailable_slots`, and
long courses are split across their minimum number of distinct days.
`comp01`, `comp13` and the toy instance verify with **0 hard violations**;
`comp05` needs a more flexible initial construction for its 3-day courses.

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

## Timetable Studio (web GUI)

A self-contained HTML/CSS/JS frontend lives in [`frontend/`](frontend/) — copied from the
CCP assignment workspace. It provides dataset editors, teacher/room/course/section views,
assignment binding, a local preview scheduler, per-section/teacher/room grids, CSV/JSON
export, and a **Repair** flow for teacher unavailability or room closure.

```bash
python3 run_frontend.py           # http://127.0.0.1:8000/frontend/
node frontend/tests/engine.test.mjs
```

**Studio & dataset → Load my data (replace all)** opens a JSON file picker, deletes the
bundled demo seed and loads your file in its place, clearing the old timetable. It uses
`importJSON(raw, 'full', 'replace')`, so only full studio datasets are accepted.

**Studio & dataset → Delete all data** clears every teacher, room, course, section,
assignment and the generated timetable in one confirmed action, leaving an empty studio
ready for a fresh dataset (default time grid and constraints are kept).

The launcher serves the frontend and a local-only Python solver endpoint. New
Studio sessions default to the API; existing saved settings are preserved. The
browser scheduler remains available as a preview and for local repair. The
local service is designed for a single trusted computer, not public deployment.

## Datasets

Anonymized, deterministic JSON datasets are in [`dataset/`](dataset/), including the
105-course synthetic university instances used in the CCP assignment. The raw
assignment schema is converted to canonical `Problem` JSON first:

```bash
python examples/ccp_dataset_to_problem.py dataset/dataset_1_constraints.json \
  --out dataset_1_problem.json
python -m orarium_engine.cli solve --problem dataset_1_problem.json \
  --out dataset_1_schedule.json --time 60
python -m orarium_engine.cli verify --problem dataset_1_problem.json \
  --schedule dataset_1_schedule.json
```

Measured (seed 42, 60 s, 165 blocks, 18 sections, 105 courses, 40 teachers, 9 halls + 5 labs):

| Dataset | Hard violations | Soft penalty | Verified |
|---|---:|---:|---|
| Dataset 1 — Main Campus | 0 | 3 426 | 0 |
| Dataset 2 — Extended Campus | 0 | 3 307 | 0 |

So the engine **does generate a complete, independently verified weekly timetable**
from the assignment data once it is converted to canonical JSON.

### Studio dataset (`orarium.dataset.v1`)

`examples/studio_dataset_to_problem.py` converts the richer studio schema — hard
unavailability, VFM campus windows, teacher soft preferences, room locks, pinned
offerings, shared/combined sections — to canonical JSON:

```bash
python examples/studio_dataset_to_problem.py orarium-synthetic-fall2026-26sections.json \
  --out stress_problem.json
python -m orarium_engine.cli solve --problem stress_problem.json \
  --out stress_schedule.json --time 90
python -m orarium_engine.cli verify --problem stress_problem.json \
  --schedule stress_schedule.json
```

Historical result before the latest capacity and verification changes on the 26-section stress instance (105 blocks, 15 teachers, 12 rooms):
**hard = 0, soft = 2 159, verified = 0**, runtime 50.8 s. Co-teacher and
`mustPrecede` annotations are recorded as diagnostics in `Problem.source` but are
not enforced by the current core model.

## Documentation

- [`TECHNICAL_DOCUMENTATION.md`](TECHNICAL_DOCUMENTATION.md) — formal problem definition, algorithms, complexity and roadmap.

## Development

```bash
pip install -e ".[test]" ruff
ruff check orarium_engine tests
pytest -q
```

CI runs the Python tests and the frontend checks on every push.

## Repository scope

This repository contains the canonical engine, adapters, verifier, CLI, local
Studio, example datasets, and tests.

## License

MIT — see [LICENSE](LICENSE).
