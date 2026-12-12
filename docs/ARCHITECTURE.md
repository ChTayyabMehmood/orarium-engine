# Architecture

## Components

```
 Browser (frontend/)                     Local Python process (orarium_engine/)
 ┌──────────────────────────┐   HTTP     ┌─────────────────────────────────────┐
 │ views, editing, export   │  JSON on   │ studio_server                       │
 │ store: state and undo    │ 127.0.0.1  │   ├─ diagnostics  (pre-flight)      │
 │ engine: compile problem ─┼───────────▶│   ├─ search       (generate)        │
 │                          │◀───────────┼   ├─ regeneration (change a part)   │
 │ localStorage             │            │   ├─ editing      (explain, move)   │
 └──────────────────────────┘            │   ├─ verifier     (accept/reject)   │
                                         │   ├─ history      (SQLite versions) │
                                         │   └─ xlsx         (spreadsheets)    │
                                         └─────────────────────────────────────┘
```

The browser owns the working dataset. **The engine is the only judge of timetable rules**: the browser has no scheduler and no rule checker of its own, only simple form checks. The server is stateless for scheduling; each request carries the full problem. Only saved versions persist on the server side.

## Data flow

1. `compileEngineProblem()` in `frontend/js/engine.mjs` turns the Studio dataset into an engine `Problem`.
2. Generation: `POST /api/solve` validates it, checks necessary conditions, searches, and verifies the result.
3. After every change the Studio calls `POST /api/check`; the status shown (valid, problems, published) comes from that answer.
4. Moving a class asks `POST /api/options` for legal places. Rearranging asks `POST /api/regenerate`.
5. A change is applied through `store.commit()`, which makes it undoable.
6. `POST /api/publish` verifies the stored placements again before saving a published version.

## Engine modules

| Module | Responsibility |
|---|---|
| `models.py` | Data classes (`Problem`, `Schedule`, …) and `DEFAULT_RULES` |
| `validation.py` | Structural input checks |
| `diagnostics.py` | Pre-flight proofs, failure statuses, `SolveFailure`, capacity report |
| `patterns.py` | Active-day masks per section (used only when the day limit is hard) |
| `context.py` | Blocks, legal domains, locking, greedy construction, scoring (full and incremental) |
| `search.py` | Tabu search, large neighbourhood search, simulated annealing, early-start polish |
| `regeneration.py` | Scoped regeneration that minimises changed placements |
| `editing.py` | Plain-language findings, affected classes, newly introduced violations, legal places |
| `cpsat.py` | Optional OR-Tools CP-SAT feasibility and maximum-coverage backend |
| `verifier.py` | Independent mandatory-rule audit; `verify_partial` separates conflicts from missing blocks |
| `history.py` | Versions, backup and restore in SQLite |
| `xlsx.py` | Standard-library `.xlsx` reader and writer |
| `studio_server.py` | Local HTTP API and static files |
| `cli.py` | Command-line interface |
| `synthetic.py`, `baseline.py`, `metrics.py` | Older JSON importer, existing-timetable baseline, CLI reports |

## Studio modules

| File | Responsibility |
|---|---|
| `index.html`, `styles.css`, `app.js` | Shell, styling, routing, undo, autosave |
| `js/model.mjs` | Dataset defaults, normalisation, teaching blocks, form-level checks |
| `js/store.mjs` | State, `localStorage`, `commit()` and undo |
| `js/engine.mjs` | Problem compiler, verification, generation, regeneration, publishing |
| `js/api.mjs` | Server calls and failure labels |
| `js/availability.mjs` | Paintable weeks to and from dataset fields |
| `js/quality.mjs`, `js/priorities.mjs` | Quality report and comparison; priority presets |
| `js/quick-json.mjs` | Validate and merge JSON records |
| `js/workbook.mjs`, `js/csv.mjs` | Spreadsheet and CSV utilities; structural checks |
| `js/exports.mjs` | Excel sheets and print grids |
| `js/ui.mjs` | Escaping, icons, drawers, modals, toasts |
| `js/views/` | One module per page, plus `forms`, `import`, `generate`, `editing`, `publish`, `week-grid`, `common` |
| `data/` | Fictional sample department and its verified timetable |
| `vendor/` | Self-hosted fonts and icons |

A view is `render(root, params, rerender)`. Every render receives a new root element, so listeners never accumulate. State that must survive a render lives in the view module.

## Design rules to keep

- **The verifier is independent.** It never reads the solver's score. A new mandatory rule is not done until `verifier.py` checks it.
- **Full and incremental scoring must agree.** Every scoring term exists in both `evaluate()` and the incremental state in `context.py`.
- **Changes are copy-on-write.** Generation and rearranging build a candidate; the user's work is replaced only after it passes.
- **Invalid work can be corrected but not published.** A manual change may not introduce a new violation; export and publish require none.
- **Never lose allocations.** Imports and restores reject input that would drop teaching assignments.
- **No runtime dependencies**, and production code never imports `extra/`.
- **Local only.** The server refuses non-localhost hosts and cross-origin posts.

## Hybrid solver

`search.solve()` can use CP-SAT (Google OR-Tools, optional `solver` extra) to find a feasible starting timetable quickly, then polish it with the custom Tabu/LNS/SA search. The CP-SAT model reuses the engine's placement domains and adds only cross-placement mandatory rules, including the hard section gap cap; every candidate is re-checked by the independent verifier, and a valid incumbent is never discarded. CP-SAT is skipped when OR-Tools is absent, with `use_cpsat=False` / `ORARIUM_DISABLE_CPSAT=1`, or at department scale below a 20 s limit; a custom-search reserve is kept back on longer runs so a CP-SAT timeout cannot starve the fallback. If the whole week cannot be scheduled, the same CP-SAT model runs in maximum-coverage mode (or the custom incumbent is reduced to a conflict-free subset) to return an incomplete draft with per-block explanations; see [SCHEDULING.md](SCHEDULING.md#partial-scheduling). The benchmark in `extra/research/hybrid_benchmark.py` compares custom-only, CP-SAT-only and hybrid runs on identical datasets, budgets and seeds, and records verifier findings, coverage, CPU/memory, time-to-first and closure-repair cost.

## Extending

**A new mandatory rule**
1. Add the data to `models.py` and check its shape in `validation.py`.
2. Restrict domains or count violations in `context.py` (full and incremental).
3. Re-check it independently in `verifier.py`; add a sentence in `editing.describe` and a case in `tests/test_verifier_rules.py`.
4. Add a pre-flight proof in `diagnostics.py` only if the condition is strictly necessary.
5. Compile it in `js/engine.mjs` and add a control in `js/views/settings.mjs` or the relevant form.
6. If the command-line converter should carry it, update `examples/studio_dataset_to_problem.py`.

**A new soft preference:** add a weight to `DEFAULT_RULES`, score it in both evaluators, add it to `js/priorities.mjs` (a test keeps the numbers equal) and, if measurable, to `js/quality.mjs`.

**A new endpoint:** add the route in `studio_server.py`, a test, and document it in [API.md](API.md).

## Known structural debt

`context.py` (about 1,350 lines) is large; split it along the scoring boundaries when next changing it. The mapping from Studio dataset to engine problem exists in `js/engine.mjs` and, for the command line, in `examples/studio_dataset_to_problem.py`; `tests/test_allocation_integrity.py` compares them.
