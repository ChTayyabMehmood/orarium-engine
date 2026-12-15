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
                                         │   ├─ history      (SQLite/Neon workspace + versions)
                                         │   └─ xlsx         (spreadsheets)    │
                                         └─────────────────────────────────────┘
```

The browser owns the editing copy. **The engine is the only judge of timetable rules**: the browser has no scheduler and no rule checker of its own, only simple form checks. The server is stateless for scheduling; each request carries the full problem. Local browser recovery and, in hosted mode, the revisioned workspace persist the current copy; version history remains separate.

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
| `search.py` | Tabu search, large neighbourhood search, simulated annealing, early-start polish; mode dispatch (`hybrid`, `cpsat`, `custom`) |
| `regeneration.py` | Scoped regeneration that minimises changed placements (CP-SAT repair, then custom search) |
| `editing.py` | Plain-language findings, affected classes, newly introduced violations, legal places |
| `cpsat.py` | Optional OR-Tools CP-SAT backend: feasibility, maximum coverage, the complete weighted optimizer and scoped repair |
| `solver_config.py` | Engine toggles → mode, resource profiles, worker/budget rules, capability matrix, persisted settings |
| `verifier.py` | Independent mandatory-rule audit; `verify_partial` separates conflicts from missing blocks |
| `history.py` | Versions, backup and restore through the selected SQLite/PostgreSQL store |
| `xlsx.py` | Standard-library `.xlsx` reader and writer |
| `studio_server.py` | Local HTTP API and static files |
| `api_core.py` | Transport-independent request logic shared by the local server and FastAPI |
| `cloud.py` | Authenticated FastAPI adapter used by Vercel (auth, CSRF, size limits, security headers) |
| `store.py` | SQLite/PostgreSQL storage: workspace, versions, settings, sessions, leases, rate limits |
| `auth.py` | scrypt coordinator password, sessions, CSRF and fail-closed policy |
| `cli.py` | Command-line interface |
| `synthetic.py`, `baseline.py`, `metrics.py` | Older JSON importer, existing-timetable baseline, CLI reports |

## Studio modules

| File | Responsibility |
|---|---|
| `index.html`, `styles.css`, `app.js` | Shell, styling, routing, undo, autosave |
| `js/model.mjs` | Dataset defaults, normalisation, teaching blocks, form-level checks |
| `js/store.mjs` | State, browser recovery, revisioned hosted workspace sync, `localStorage`, `commit()` and undo |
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

## Deployment shape

Production is a single Vercel project: `app.py` exports the FastAPI `app` from
`orarium_engine.cloud`, which delegates every request to `orarium_engine.api_core`
(the same logic the local `studio_server` uses). The Studio is mounted from
`frontend/` only; private datasets, backups and source are excluded from the
bundle with `vercel.json` `excludeFiles` and `.vercelignore`.

Persistence is selected by environment: `ORARIUM_DATABASE_URL` enables
PostgreSQL (Neon), otherwise SQLite and the JSON settings file are used exactly
as before. Sessions, leases and rate limits are database-backed so they work
across serverless instances. See [DEPLOYMENT_VERCEL.md](DEPLOYMENT_VERCEL.md).

## Design rules to keep

- **The verifier is independent.** It never reads the solver's score. A new mandatory rule is not done until `verifier.py` checks it.
- **Full and incremental scoring must agree.** Every scoring term exists in both `evaluate()` and the incremental state in `context.py`.
- **Changes are copy-on-write.** Generation and rearranging build a candidate; the user's work is replaced only after it passes.
- **Invalid work can be corrected but not published.** A manual change may not introduce a new violation; export and publish require none.
- **Never lose allocations.** Imports and restores reject input that would drop teaching assignments.
- **No runtime dependencies**, and production code never imports `extra/`.
- **Local by default.** The local server refuses non-localhost hosts and cross-origin posts; hosted access goes only through the authenticated cloud adapter.

## Scheduling engine modes

The operator chooses two toggles in Settings (or `POST /api/settings`): **Google CP-SAT** and the **Orarium custom engine**. `solver_config.py` maps them to `hybrid`, `cpsat` or `custom` (both off is refused) and persists the choice in `solver-settings.json`, so it survives browser clears, server restarts and backups. `search.solve()` dispatches on the mode:

- `cpsat` — only `cpsat.solve_optimized()` (complete model: mandatory rules plus the modelled soft terms), never the custom search. An `optimal` status is a real CP-SAT proof for that objective.
- `custom` — only the greedy/Tabu/LNS/SA/Kempe pipeline; works with no OR-Tools installed.
- `hybrid` — CP-SAT optimizes, then the custom engine polishes with the remaining budget, unless CP-SAT already proved optimality for the same weighted objective or the `cloud` profile disables polishing. The best independently verified incumbent is always kept.

`regeneration.regenerate()` uses the same dispatch for repair: `cpsat.solve_repair()` minimises changed placements first (proving minimality when optimal), then the soft score, with protected sessions pinned.

Every mode ends in `verifier.py`, and every report carries `mode`, `solver_status` and (when CP-SAT ran) its objective, bound and modelled/unmodelled terms. `s6_teacher_balance` is the only soft term CP-SAT does not model; it is reported and left to the custom engine.

**Resource profiles** (`cloud`, `local`) are applied per request: cloud caps CP-SAT at one worker, a strict `timeBudgetSec` (default 240 s), a platform margin under `ORARIUM_MAX_FUNCTION_SECONDS` (Vercel Hobby: 300 s) and no custom polishing; local allows configurable workers and full hybrid. One solve runs at a time: locally an in-process lease, on Vercel an atomic database lease with an expiry so a dead instance cannot block the next request and a late worker cannot free a newer one.

`tools/benchmark_solver_modes.py` runs all three modes on identical data, seeds and budgets (small synthetic, Assignment 3, the official Fall 2026 workbook, a strict-policy variant, restricted faculty, capacity stress and a proven-infeasible case, in local and one-worker cloud profiles) and records placed classes, hard violations, gaps, sections above the two-gap target, day distribution, preference misses, time to first solution, total time, peak RSS, CPU, objective/bounds and repair time/moves. Its JSON and Markdown outputs are committed under `tools/benchmark_solver_modes/` as evidence for the recommended default.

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
