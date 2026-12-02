# Architecture

## Components

```
 Browser (frontend/)                     Local Python process (orarium_engine/)
 ┌──────────────────────────┐   HTTP     ┌─────────────────────────────────────┐
 │ editors, import/export   │  JSON on   │ studio_server                       │
 │ store: state, validation │ 127.0.0.1  │   ├─ diagnostics  (pre-flight)      │
 │ compileEngineProblem() ──┼───────────▶│   ├─ search       (generate)        │
 │ normalizeScheduleResponse│◀───────────┼   ├─ regeneration (change a part)   │
 │ localStorage             │            │   ├─ verifier     (accept/reject)   │
 └──────────────────────────┘            │   ├─ history      (SQLite versions) │
                                         │   └─ xlsx         (spreadsheets)    │
                                         └─────────────────────────────────────┘
```

The browser owns the working dataset. The server is stateless for solving: each request carries the full problem. Only saved versions persist on the server side.

## Generation data flow

1. `compileEngineProblem()` in `frontend/js/store.mjs` turns the Studio dataset into an engine `Problem`.
2. `POST /api/solve` validates it (`validation.py`) and checks necessary conditions (`diagnostics.py`).
3. `search.solve()` builds domains (`context.py`), constructs a schedule and improves it.
4. `verifier.verify_summary()` re-derives the mandatory rules. Any violation rejects the result.
5. The Studio normalises the placements, checks them again in the browser, and only then replaces the current timetable.

## Engine modules

| Module | Responsibility |
|---|---|
| `models.py` | Data classes (`Problem`, `Schedule`, …) and `DEFAULT_RULES` |
| `validation.py` | Structural input checks |
| `diagnostics.py` | Pre-flight proofs, failure statuses, `SolveFailure`, capacity report |
| `patterns.py` | Active-day masks per section (used only when the day limit is hard) |
| `context.py` | Blocks, legal domains, locking, greedy construction, scoring (full and incremental) |
| `search.py` | Tabu search, large neighbourhood search, simulated annealing, orchestration |
| `regeneration.py` | Scoped regeneration that minimises changed placements |
| `verifier.py` | Independent mandatory-rule audit |
| `history.py` | Versions, backup and restore in SQLite |
| `xlsx.py` | Standard-library `.xlsx` reader and writer |
| `studio_server.py` | Local HTTP API and static files |
| `cli.py` | Command-line interface |
| `synthetic.py` | Importer for the older synthetic JSON format |
| `baseline.py`, `metrics.py` | Existing-timetable baseline and CLI run reports |

## Studio modules

| File | Responsibility |
|---|---|
| `index.html`, `styles.css` | Shell and styling |
| `app.js` | Views, forms, dialogs and user actions |
| `js/store.mjs` | State, `localStorage`, normalisation, validation, engine compiler |
| `js/scheduler.mjs` | Browser preview scheduler and browser-side validation |
| `js/api.mjs` | Server calls and failure labels |
| `js/schedule-ops.mjs` | Locks, selective regeneration, protection of unchanged sessions |
| `js/versions-view.mjs` | Version history, autosave, backup |
| `js/csv.mjs`, `js/grid.mjs` | Spreadsheet import; teaching-hours editing |
| `js/exports.mjs` | Excel sheets and print grids |
| `js/priorities.mjs`, `js/quality.mjs` | Priority presets; quality measures and comparison |
| `js/ui.mjs` | Escaping, icons, drawers, modals, toasts |
| `data/` | Demo seed and a stored preview schedule |
| `vendor/` | Self-hosted fonts and icons |

## Design rules to keep

- **The verifier is independent.** It never reads the solver's score. A new mandatory rule is not done until `verifier.py` checks it.
- **Full and incremental scoring must agree.** Every scoring term exists in both `evaluate()` and the incremental state in `context.py`; `tests/test_incremental.py` and `tests/test_parity.py` guard this.
- **Changes are copy-on-write.** Generation, edits and repair build a candidate and replace saved state only after it passes.
- **Never lose allocations.** Imports and restores reject input that would drop teaching assignments.
- **No runtime dependencies**, and production code never imports `extra/`.
- **Local only.** The server refuses non-localhost hosts and cross-origin posts.

## Extending

**A new mandatory rule**
1. Add the data to `models.py` and check its shape in `validation.py`.
2. Restrict domains or count violations in `context.py` (full and incremental).
3. Re-check it independently in `verifier.py`; add a rejection case to `tests/test_verifier_rules.py`.
4. Add a pre-flight proof in `diagnostics.py` only if the condition is strictly necessary.
5. Expose it in `store.mjs` (normalise, validate, compile) and an editor in `app.js`.
6. If the command-line converter should carry it, update `examples/studio_dataset_to_problem.py`.

**A new soft preference:** add a weight to `DEFAULT_RULES`, score it in both evaluators, and add it to a group in `js/priorities.mjs` and, if measurable, `js/quality.mjs`.

**A new endpoint:** add the route in `studio_server.py`, a test in `tests/test_studio_server.py` or `tests/test_workflows.py`, and document it in [API.md](API.md).

## Known structural debt

`frontend/app.js` (about 2,400 lines) and `context.py` (about 1,300 lines) are large. Split them along the existing view and scoring boundaries when next changing those areas; a rewrite is not needed.

The mapping from Studio dataset to engine problem exists twice: `compileEngineProblem()` (used by the Studio) and the Python converter in `examples/`. `tests/test_allocation_integrity.py` compares their mandatory rules and domains on a fixture. Priority multipliers are applied only by the Studio.
