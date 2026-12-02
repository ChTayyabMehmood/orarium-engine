# API

## HTTP (local server)

Base address `http://127.0.0.1:8000`. Requests must come from localhost; `POST` requires `Content-Type: application/json` and, if an `Origin` is sent, the same origin. Bodies are limited to 8 MB (64 MB for backup restore). There is no authentication.

| Method and path | Request | Success response |
|---|---|---|
| `GET /api/health` | — | `{"status": "ok"}` |
| `POST /api/preflight` | `{"problem"}` | `{"status", "issues", "capacity", "blocks"}` |
| `POST /api/solve` | `{"schema": "orarium.solve.request.v1", "problem", "options", "locked"?}` | `{"schedule", "report"}` |
| `POST /api/regenerate` | `{"schema": "orarium.regenerate.request.v1", "problem", "schedule", "selected", "locked"?, "options"}` | `{"schedule", "report"}` |
| `POST /api/verify` | `{"schema": "orarium.verify.request.v1", "problem", "schedule"}` | `{"verification"}` |
| `GET /api/versions` | — | `{"versions": [{"id","name","created","kind","semester"}]}` |
| `GET /api/versions/{id}` | — | the stored snapshot |
| `POST /api/versions` | `{"name", "snapshot": {"dataset","schedule"}, "kind"?}` | `201 {"id"}` |
| `GET /api/backup` | — | `{"schema": "orarium.backup.v1", "versions": [...]}` |
| `POST /api/backup` | a backup file | `{"added", "skipped"}` |
| `POST /api/xlsx/read` | `{"content": base64}` | `{"sheets": [{"name","rows"}]}` |
| `POST /api/xlsx/write` | `{"sheets": [{"name","rows","headerRows"?}]}` | `{"content": base64}` |

Details:

- `options`: `timeLimitSec` (1–300, default 30), `seed` (default 42).
- `locked` for **solve** is a list of placements to keep: `{"offering_id","block_index","day","start_slot","slots","room_id","duration"}`.
- `selected` and `locked` for **regenerate** are lists of `[offering_id, block_index]`.
- A regeneration report includes `changed`, `minimal_change_proven` and `verification`.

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

### External solvers

The Studio can post the same solve request to another endpoint and accepts `sessions` or `placements` in reply. Every block must be returned once, and an offering's teacher and sections cannot be reassigned. An optional bearer token is sent; the bundled server ignores it.

## Python

```python
from orarium_engine import Problem, SolveOptions, solve, verify_summary

problem = Problem.load("problem.json")
result = solve(problem, SolveOptions(seed=42, time_limit_sec=120, use_sa=True))
assert result.report["status"] == "verified_feasible"
assert verify_summary(result.problem, result.schedule)["hard_violations"] == 0
```

`solve` raises `orarium_engine.diagnostics.SolveFailure` (with `.status` and `.issues`) when it cannot start or finish a schedule. Other entry points: `diagnostics.preflight`, `regeneration.regenerate`, `validate_problem`, `verify`.

## Command line

See [SETUP.md](SETUP.md#command-line).
