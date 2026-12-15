# Testing

```bash
pip install -e ".[dev]"                # pytest, playwright, ruff, research, ortools
ruff check orarium_engine tests examples run_frontend.py extra tools
pytest -q                                # production and archived tests
node frontend/tests/engine.test.mjs      # browser-side logic
node frontend/tests/persistence.test.mjs # autosave on page exit
node frontend/tests/quick-json.test.mjs  # partial JSON import and API errors
node frontend/tests/solver-settings.test.mjs  # engine toggles, modes and controls
node frontend/tests/cloud-session.test.mjs    # CSRF header and 401 reload event
node frontend/tests/workspace-sync.test.mjs   # revisioned hosted saves and stale-write rejection
```

Browser workflows need Playwright plus an installed Chrome or Chromium
(`python -m playwright install --with-deps chromium`); without them they are
skipped. Node-dependent Python tests are skipped without Node. A full run takes
a few minutes. Solver tests are time-bounded, so a very slow machine can make
them fail. CI installs Chromium and sets `ORARIUM_REQUIRE_BROWSER=1` so a green
run genuinely includes the browser suite.

The cloud adapter is tested with `pip install -e ".[cloud]"`. PostgreSQL cases
skip unless a disposable database is supplied:

```bash
ORARIUM_TEST_DATABASE_URL='postgresql://user:pw@host/test' pytest tests/test_store.py -q
```

`tests/test_cpsat.py` covers the optional CP-SAT backend (model correctness,
verifier parity, locks, availability, infeasibility proofs, timeout semantics
and the custom-only fallback). It is skipped when the `solver` extra is not
installed; the custom-only engine is covered by the rest of the suite.
`tests/test_solver_modes.py` covers mode selection and persistence, custom-only
without OR-Tools, CP-SAT-only, hybrid incumbent preservation, cross-mode hard
constraint agreement, `solver_status`, CP-SAT repair and backup restore of the
settings; `tests/test_solver_settings_api.py` covers the `/api/settings`
endpoint, the invalid "both off" selection and the cloud budget cap.
`tests/test_store.py`, `tests/test_auth.py` and `tests/test_cloud_api.py` cover
the Vercel adapter: SQLite/PostgreSQL storage, database leases (expiry and
token-checked release), coordinator authentication and CSRF, fail-closed
production, request-size limits, API compatibility and private-file
protection, revisioned workspace persistence and backup restore within the
request limit. PostgreSQL cases skip unless `ORARIUM_TEST_DATABASE_URL` is set.

| File | Covers |
|---|---|
| `tests/test_engine.py`, `test_university_rules.py` | Solving and departmental rules |
| `tests/test_solver_modes.py`, `test_solver_settings_api.py` | Engine modes, `/api/settings`, profiles, CP-SAT-only, custom-only, repair |
| `tests/test_cloud_api.py`, `test_store.py`, `test_auth.py` | FastAPI/Vercel compatibility, SQLite and PostgreSQL storage, leases, authentication, CSRF, private-file protection |
| `tests/test_verifier_rules.py` | The verifier rejects deliberate rule breaches |
| `tests/test_incremental.py`, `test_parity.py` | Incremental and full scoring agree |
| `tests/test_editing.py` | Early starts, explanations, legal places, missing and "another time" regeneration, publish refusal, workbook layout, shared weights |
| `tests/test_regeneration.py`, `test_workflows.py` | Locks, regeneration, pre-flight, versions, spreadsheets, API |
| `tests/test_cli.py` | Command-line `verify` and verify-before-`export` exit codes |
| `tests/test_studio_server.py`, `test_history.py` | HTTP service, `/api/diagnose`, version storage |
| `tests/test_allocation_integrity.py`, `test_studio_dataset.py` | Allocations survive compilation, conversion and solving |
| `tests/test_official_dataset.py`, `test_official_workbook.py` | Official-workbook conversion, original verification and before/after evidence |
| `tests/test_browser.py` | Generate, lock, move, undo, rearrange, correct and publish, absence and closure, data editing, availability painting, settings, workbook import, export, print, history, recovery, phone layout, incomplete-draft evidence across reload, and staged Generate settings |
| `frontend/tests/engine.test.mjs` | Normalisation, sample data, availability, imports, quality, exports, undo |
| `extra/tests/` | Archived research and adapters |

Tests redirect the version database to a temporary folder (`tests/conftest.py`), so they do not touch real saved work.

## Continuous integration

`.github/workflows/ci.yml` runs lint, all Python tests including the browser workflows, and the frontend checks on every push and pull request.

## Not covered by tests

Real department data; files opened in Microsoft Excel or LibreOffice; physical printing; browsers other than Chrome/Chromium; screen readers.
