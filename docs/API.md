# API

## HTTP (local server)

Base address `http://127.0.0.1:8000`. Requests must come from localhost; `POST` requires `Content-Type: application/json` and, if an `Origin` is sent, the same origin. Bodies are limited to 8 MB (64 MB for backup restore). There is no authentication.

| Method and path | Request | Success response |
|---|---|---|
| `GET /api/health` | — | `{"status": "ok", "service", "checkout", "solver": "cpsat-hybrid" or "custom-only", "ortools": true/false}` |
| `POST /api/preflight` | `{"problem"}` | `{"status", "issues", "capacity", "blocks"}` |
| `POST /api/solve` | `{"schema": "orarium.solve.request.v1", "problem", "options", "locked"?}` | `{"schedule", "report"}`; `{"schedule", "report", "partial": true}` for an incomplete draft |
| `POST /api/regenerate` | `{"schema": "orarium.regenerate.request.v1", "problem", "schedule", "selected", "locked"?, "avoid"?, "options"}` | `{"schedule", "report"}` |
| `POST /api/diagnose` | `{"schema": "orarium.diagnose.request.v1", "problem", "schedule"}` | `{"missing_blocks", "proven_infeasible", "unresolved", "proofs"?}` |
| `POST /api/check` | `{"problem", "schedule", "baseline"?}` | `{"hard_violations", "violations", "broken", "introduced"?}` |
| `POST /api/options` | `{"problem", "schedule", "block"}` | `{"duration", "current", "cells": [{"day","start","rooms","reasons"}]}` |
| `POST /api/publish` | `{"name", "problem", "snapshot": {"dataset","schedule"}}` | `201 {"id"}`; `422` if anything breaks a rule |
| `POST /api/verify` | `{"schema": "orarium.verify.request.v1", "problem", "schedule"}` | `{"verification"}` |
| `GET /api/versions` | — | `{"versions": [{"id","name","created","kind","semester"}]}` |
| `GET /api/versions/{id}` | — | the stored snapshot |
| `POST /api/versions` | `{"name", "snapshot": {"dataset","schedule"}, "kind"?: "manual" or "auto"}` | `201 {"id"}` |
| `GET /api/backup` | — | `{"schema": "orarium.backup.v1", "versions": [...]}` |
| `POST /api/backup` | a backup file | `{"added", "skipped"}` |
| `POST /api/xlsx/read` | `{"content": base64}` | `{"sheets": [{"name","rows"}]}` |
| `POST /api/xlsx/write` | `{"sheets": [{"name","rows", …layout}]}` | `{"content": base64}` |

Details:

- `options`: `timeLimitSec` (1–300, default 30), `seed` (default 42).
- `locked` for **solve** is a list of placements to keep: `{"offering_id","block_index","day","start_slot","slots","room_id","duration"}`.
- `selected` and `locked` for **regenerate** are lists of `[offering_id, block_index]`.
- The schedule sent to **regenerate** may omit blocks; every omitted block must be selected and unlocked.
- `avoid` lists selected blocks that must leave their current day and start.
- A regeneration report includes `changed`, `added`, `minimal_change_proven` and `verification`.
- **diagnose** recomputes the omissions of a current problem/schedule pair without solving. It is the source the Problems tab uses after reload; each unresolved entry has the teacher, course, sections, duration, usable days, eligible rooms and suggested actions. `proven_infeasible` is true only for a real proof, not a search timeout.
- **check** accepts an invalid timetable. With `baseline`, `introduced` lists findings that are new or worse in `schedule`. Each finding has a plain-language `message`; `broken` lists `[offering_id, block_index]` that take part.
- Optional workbook layout keys: `headerRows`, `styles` (cell to `title`, `head`, `time`, `lecture`, `lab`, `free` or `closed`), `widths`, `merges`, `pageBreaks`, `freeze`, `landscape`.
- **publish** verifies the placements in `snapshot.schedule.sessions` against `problem`, whose offerings must match the snapshot's allocations.

### Incomplete drafts

`POST /api/solve` also succeeds (200) with `"partial": true` when the engine
placed only part of the week but every placed class is conflict-free. Then:

- `report.status` is `partial_draft` and `report.partial` is true.
- `report.coverage` has `placed_blocks`, `total_blocks`, `placed_hours`,
  `optimal` (the coverage was proven best) and `complete_problem_infeasible`.
- `report.proven_infeasible` is true only when the complete problem is proven
  impossible; a timeout never sets it.
- `report.unresolved` lists each omitted teaching block with its course,
  sections, teacher, duration, usable days, eligible rooms, conflicting placed
  classes, `proven` facts, `suspected` bottlenecks and suggested `actions`.
- The schedule is **not** a final timetable: it has missing blocks and the
  Studio refuses to publish or export it as complete. It is loaded only after
  the operator accepts it, and only with confirmation when a complete
  timetable would be replaced.

A response with actual conflicts among placed sessions is still a `422`.

### Errors

```json
{ "error": "Human-readable message", "status": "proven_infeasible", "issues": [] }
```

| HTTP | When |
|---|---|
| 400 | Malformed request (`invalid_input`) |
| 403 | Not localhost or cross-origin |
| 404 | Unknown route or version |
| 415 | Not JSON |
| 422 | Solve or data failure; see `status` in [SCHEDULING.md](SCHEDULING.md) |
| 503 | Another solve is running |

Malformed version, backup and spreadsheet requests are also reported as errors with a message.

## Python

```python
from orarium_engine import Problem, SolveOptions, solve, verify_summary

problem = Problem.load("problem.json")
result = solve(problem, SolveOptions(seed=42, time_limit_sec=120, use_sa=True))
assert result.report["status"] == "verified_feasible"
assert verify_summary(result.problem, result.schedule)["hard_violations"] == 0
```

`solve` raises `orarium_engine.diagnostics.SolveFailure` (with `.status` and `.issues`) when it cannot start or finish a schedule. Other entry points: `diagnostics.preflight`, `regeneration.regenerate`, `editing.check`, `editing.placement_options`, `validate_problem`, `verify`.

## Command line

See [SETUP.md](SETUP.md#command-line).
