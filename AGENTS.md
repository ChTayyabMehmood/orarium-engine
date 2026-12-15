# Orarium — agent onboarding

Orarium builds one department's weekly timetable. A browser Studio collects the
data and edits the result; a local Python engine solves, verifies, explains and
repairs. It runs on a single trusted computer and is prepared for academic
submission. **Preserve what works: this is a finished prototype, not a product
under development.**

## Purpose and scope

- One department, one coordinator, one week at a time. Courses, sections,
  teachers, rooms and finalized teaching allocations are the input.
- The engine's only judge of timetable rules is `orarium_engine/verifier.py`.
  A timetable is published only after that independent check passes.
- Preferences are soft and scored; mandatory rules are hard and configurable.
- Not a multi-user or multi-tenant service, and not a general scheduler. A
  single-coordinator Vercel deployment is supported through `cloud.py`; local
  operation remains the default.

## Repository structure

```
orarium_engine/   Python engine: models, validation, diagnostics, patterns,
                  context, search, regeneration, editing, verifier, history,
                  xlsx, studio_server, cli, cpsat (optional OR-Tools backend),
                  solver_config (engine modes, profiles, capability matrix),
                  api_core (shared request logic), cloud (FastAPI/Vercel),
                  store (SQLite/PostgreSQL), auth (coordinator sessions).
                  No third-party runtime imports except the optional ortools,
                  fastapi and psycopg in the cloud adapter.
frontend/         Browser Studio: plain ES modules, no build step, no framework.
examples/         Studio dataset -> engine problem converter (command line).
tests/            Python and browser tests; tests/fixtures/ holds synthetic data.
docs/             Developer and operator documentation (read the ones below).
extra/            Archived research (GA/SA experiments), benchmarks, adapters,
                  historical datasets/docs/tests. NEVER imported by production.
run_frontend.py   Starts the Studio and the local HTTP API.
pyproject.toml    Package, optional test/browser/research/dev/solver deps.
```

## Essential documentation

| Document | What it tells you |
|---|---|
| `README.md` | Quick start, feature list, checks |
| `docs/ARCHITECTURE.md` | Components, module map, invariants, how to extend |
| `docs/SCHEDULING.md` | Constraints, weights, algorithms, failure statuses |
| `docs/SETUP.md` | Installation for Linux and Windows, configuration, CLI |
| `docs/DEPLOYMENT_VERCEL.md` | FastAPI/Vercel adapter, Neon, authentication, environment variables, deployment checklist |
| `docs/CLOUD_BENCHMARK.md` | Cloud-profile mode benchmarks (generated from JSON evidence) |
| `docs/DATA.md` | Dataset schema, storage, spreadsheets, sample data |
| `docs/API.md` | HTTP endpoints, Python and command-line entry points |
| `docs/TESTING.md` | Test suites and CI |
| `docs/LIMITATIONS.md` | Known gaps and pending department decisions |
| `docs/ASSIGNMENT_3.md` | Handover workflow and experiment reproduction |

`DESIGN.md`, `PRODUCT_PLAN.md` and `IMPLEMENTATION_CHECKLIST.md` are planning
history; `extra/docs/` holds superseded documents.

## Install and test

```bash
python3 -m venv .venv && . .venv/bin/activate      # Windows: python -m venv .venv; .venv\Scripts\activate
pip install -e ".[dev]"
ruff check orarium_engine tests examples run_frontend.py extra
pytest -q
node frontend/tests/engine.test.mjs
node frontend/tests/persistence.test.mjs
node frontend/tests/quick-json.test.mjs
node frontend/tests/workspace-sync.test.mjs
python3 run_frontend.py                            # Studio at http://127.0.0.1:8000/frontend/
```

Browser workflows need Playwright plus Chromium (`python -m playwright install
--with-deps chromium`); without them they skip. CI sets
`ORARIUM_REQUIRE_BROWSER=1` so a missing browser fails there. Research scripts
need `pip install -e ".[research]"` (NumPy, Matplotlib, python-docx); the
hybrid benchmark and CP-SAT tests need `".[solver]"` (OR-Tools) and skip without
it.

## Architectural invariants

1. **The verifier is independent.** It never reads the solver's score. A new
   mandatory rule is not done until `verifier.py` checks it and a
   `tests/test_verifier_rules.py` case proves it.
2. **Full and incremental scoring agree.** Every scoring term exists in
   `EngineContext.evaluate()` and in the incremental state. `tests/test_parity.py`
   guards this; keep it green.
3. **Changes are copy-on-write.** Generation, regeneration and edits build a
   candidate; the user's work is replaced only after verification passes.
4. **Invalid work can be corrected but not published.** Manual edits may not
   introduce a new violation; export and publish require a clean verifier run.
5. **Never lose allocations.** Imports and restores reject input that would
   drop teaching assignments.
6. **No runtime dependencies.** Production code imports only the standard
   library, and never imports `extra/`.
7. **Local only by default.** `studio_server.py` refuses non-localhost hosts and
   cross-origin posts. The Vercel adapter (`cloud.py`) is the only public path:
   it requires a coordinator session, CSRF token and PostgreSQL workspace, and
   fails closed in production when credentials are missing. Never expose the
   local server.
8. **Preserve data.** Partial imports and workbook updates must not silently
   drop room locks, equipment requirements or explicit attendance.
9. **CP-SAT is an accelerator, never a second rulebook.** `cpsat.py` builds on
   the same `EngineContext` placement domains and only adds cross-placement
   mandatory rules plus the engine's own weighted soft score. Every candidate
   still passes the independent verifier. A new mandatory rule is not done
   until `verifier.py`, `context.py` AND `cpsat.py` (or the CP-SAT applicability
   gate) cover it.
10. **Partial drafts are never final.** An incomplete draft must have zero
    `conflict_violations` (`verifier.verify_partial`), must list every omitted
    block, must never be publishable or exportable as a complete timetable, and
    must never replace a complete timetable without explicit operator
    acceptance. `proven_infeasible` is set only by a real proof, never a
    timeout; a suspected bottleneck is never presented as proven.

## Conventions

- Plain Python 3.10+ with type hints; plain ES modules on the frontend.
- The browser owns the local editing copy; hosted mode also persists the current
  workspace in PostgreSQL with revision checks. The engine is the only rule
  checker. Do not add timetable rule checks to `frontend/js/*`.
- Tests must not touch the operator's real history: `tests/conftest.py`
  redirects `XDG_DATA_HOME`. Keep it that way.
- Solver tests are time-bounded; use the small `tests/factories.py` problem
  (or `make_problem()` in `tests/test_parity.py`) unless a test needs more.
- Run `ruff check orarium_engine tests examples run_frontend.py extra` and the
  three Node scripts before pushing.

## Production and research boundaries

- `extra/` is archive: research experiments, ITC-2007/HSTT/CCP adapters,
  benchmarks, superseded docs and datasets. Production must never import it.
- `extra/research/assignment_benchmark.py` reproduces the Assignment 3
  experiments; `make_assignment_report.py` derives every number from the JSON
  evidence files it is given — never hard-code experiment outcomes there.
- Preserve the GA/SA experiments, benchmarks, charts and evidence: they are
  required for academic submission.

## Known limitations

Full list: `docs/LIMITATIONS.md` and the independent `ORARIUM_AUDIT.md` on the
remote `audit/independent-review` branch. The main ones:

- One real official Fall 2026 workbook has a before/after study; there is still no
  signed departmental acceptance or complete real availability data.
- Search results depend on seed, time limit and machine speed; "search
  incomplete" is not proof of infeasibility. A *proven infeasible* report
  requires an optimal maximum-coverage CP-SAT model below full coverage.
- Teachers are not auto-assigned; one teacher per allocation; no precedence.
- One solve at a time; phone view is read-only; English only.
- CP-SAT (optional `solver` extra) is selected by the Settings engine mode
  (`hybrid`, `cpsat` or `custom`). In `hybrid` it optimizes a complete
  timetable and the custom engine polishes it; in `cpsat` only CP-SAT runs; in
  `custom` OR-Tools is never imported. The complete optimizer models every
  mandatory rule and every soft term except `s6_teacher_balance` (reported as
  unmodelled). The hard gap-cap policy (`hard_gap_cap`) is modelled with
  section-day occupancy windows, so the applicability gate is open for every
  supported policy. At department scale CP-SAT starts from a 20 s floor in
  hybrid and a custom-search reserve is kept back so a CP-SAT timeout cannot
  starve the fallback. Without the extra only `custom` runs; a CP-SAT-only
  request fails with `solver_unavailable`. Repair uses the same mode dispatch
  (`cpsat.solve_repair` minimizes changed placements first).
- The Assignment 3 experiments use the custom GA/SA code and the original
  custom solver; CP-SAT results are never presented as assignment evidence.

## Changing the scheduling logic

The engine is tuned and the assignment is submitted. **Do not change
`context.py`, `search.py`, `regeneration.py`, `cpsat.py` or the rule defaults
without an explicit request.** If a change is requested:

1. Add the data to `models.py`, validate it in `validation.py`.
2. Restrict domains or count violations in `context.py` (full AND incremental).
3. Re-check it independently in `verifier.py`; add an `editing.describe`
   sentence and a `tests/test_verifier_rules.py` case.
4. Add a necessary-condition proof in `diagnostics.py` only if justified.
5. If a mandatory rule affects *placement legality*, mirror it in `cpsat.py`
   (cross-placement rules or ordering constraints such as the section gap cap).
   If an exact model is impossible, close the `cpsat.applicable()` gate for that
   policy rather than letting CP-SAT return a candidate the verifier rejects.
   Extend `tests/test_cpsat.py` so the model and verifier still agree.
6. Compile it in `frontend/js/engine.mjs` and expose a control in the Studio.
7. Update `examples/studio_dataset_to_problem.py` and `docs/SCHEDULING.md`.
8. Prove full/incremental parity and run the whole suite.

See `docs/ARCHITECTURE.md#extending` for the same checklist in prose.
