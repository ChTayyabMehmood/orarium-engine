# Vercel deployment

This document deploys Orarium to a single Vercel project: the existing Studio
(frontend) and the Python scheduling engine behind one authenticated FastAPI
function, with Neon PostgreSQL for persistence. The local launcher
(`python3 run_frontend.py`) keeps working unchanged and still uses SQLite.

> **Status.** The adapter, storage, authentication, migrations and tests are
> implemented and pass locally. A public Vercel deployment has **not** been
> created: the task forbids deploying without approval. Treat the platform
> measurements below as local simulation until a real deployment is exercised.

## Verified platform requirements (December 2026)

Checked against the current Vercel documentation:

| Requirement | Fact |
|---|---|
| Entry point | Vercel loads an ASGI `app` from `app.py`, `index.py`, `server.py`, `main.py`, `wsgi.py`, `asgi.py` (or `src/`/`app/`), or from `[tool.vercel].entrypoint`. This repo uses `app.py` plus `[tool.vercel].entrypoint = "app:app"`. |
| Python | 3.12 is the default; 3.13/3.14 are available. `.python-version` pins 3.12. |
| Bundle size | 500 MB uncompressed for the standard Python function (Large Functions beta raises it to 5 GB on Fluid compute). |
| Memory | Hobby: 2 GB maximum per function. |
| Duration | Hobby: 300 s default and maximum with Fluid compute. |
| Runtime | FastAPI apps become one Vercel Function; every request is routed to it. No automatic Python tree-shaking, so `excludeFiles` is required to keep private data and tests out of the bundle. |
| Request/response | 4.5 MB for ordinary function requests and responses. |
| Dependencies | Installed by Vercel with `uv` from `pyproject.toml`, `requirements.txt` or `Pipfile`. This repo ships `requirements.txt` for the function and keeps OR-Tools optional locally. |

OR-Tools ships a native Linux wheel (about 80 MB installed; with NumPy and
pandas it is roughly 200 MB of the bundle). The deployed bundle therefore stays
below the 500 MB standard limit, but this must be confirmed in the Vercel build
log on the first real deployment. If a future dependency pushes it over, enable
Large Functions (Fluid compute + Active CPU) rather than dropping CP-SAT.

## Architecture

```
Browser ── same-origin ──▶ Vercel Function (app.py → orarium_engine.cloud)
                              │  FastAPI routes, auth, CSRF, size limits
                              │  orarium_engine.api_core  (shared with local)
                              │  search / cpsat / regeneration / verifier
                              └─▶ Neon PostgreSQL (versions, settings,
                                     sessions, leases, rate limits)
```

* `frontend/` is served from `/frontend/` by the same function. Only that
  directory is mounted; datasets, backups, source and reports are not reachable.
* The local `http.server` (`orarium_engine.studio_server`) and the Vercel app
  share `orarium_engine.api_core`, so the API contract and the scheduling
  engine are identical. The only difference is transport, authentication and
  storage.
* `ORARIUM_DATABASE_URL` selects PostgreSQL; without it (local use) the engine
  keeps using SQLite and its JSON settings file.

## What is persisted where

| Data | Local | Vercel |
|---|---|---|
| Department datasets and timetable snapshots | `history.sqlite3` | `workspace` (current working copy) and `versions` (history) |
| Published timetable | `kind='published'` version | same |
| Solver mode and profile | `solver-settings.json` | `settings` table (`key='solver'`) |
| Coordinator sessions | not used | `sessions` table (hashed tokens) |
| Generation lease | in process | `leases` table (atomic, expiring) |
| Rate limits | not used | `rate_limits` table |

Locked sessions, coordinator settings and generation state travel inside the
dataset/schedule snapshots, as they do locally. The hosted `workspace` row has a
monotonic revision and every write supplies the revision it read; a stale
browser gets `409 workspace_conflict` rather than overwriting another device.
There is no separate JSON file or function-filesystem storage in the cloud.

## 1. Neon PostgreSQL

1. Create a project at <https://console.neon.tech> (free plan is enough for a
   single coordinator).
2. Copy the **pooled** connection string. It looks like:
   `postgresql://USER:PASSWORD@ep-xxx-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require`
   The `-pooler` host is the PgBouncer endpoint; use it for serverless.
3. Nothing else is required: the app creates its tables idempotently on the
   first request. The reviewed DDL is in
   [`orarium_engine/migrations/001_init.sql`](../orarium_engine/migrations/001_init.sql)
   if the department prefers to apply it manually:

   ```bash
   psql "$ORARIUM_DATABASE_URL" -f orarium_engine/migrations/001_init.sql
   ```

4. Verify the connection locally before deploying:

   ```bash
   ORARIUM_DATABASE_URL='postgresql://...' \
   python -c "from orarium_engine import store; s=store.get_store(); print(s.backend, len(s.list_versions()))"
   ```

## 2. Coordinator credentials

Generate the password hash and session secret locally. The plain password is
never stored:

```bash
python -m orarium_engine.auth_hash
# ORARIUM_COORDINATOR_PASSWORD_HASH=scrypt$16384$8$1$...
# ORARIUM_SESSION_SECRET=<64 hex characters>
```

Keep both values for the next step. `ORARIUM_COORDINATOR_PASSWORD_HASH` is a
memory-hard scrypt hash; `ORARIUM_SESSION_SECRET` signs the HttpOnly session
cookie.

## 3. Environment variables

Set these in **Vercel → Project → Settings → Environment Variables**
(Production and Preview as appropriate):

| Variable | Required | Example / meaning |
|---|---|---|
| `ORARIUM_ENVIRONMENT` | yes | `production` (authentication mandatory, fail closed) |
| `ORARIUM_DATABASE_URL` | yes | Neon **pooled** connection string |
| `ORARIUM_REQUIRE_POSTGRES` | optional | `1` to refuse function-filesystem storage (Vercel sets `VERCEL=1`, which has the same effect) |
| `ORARIUM_COORDINATOR_PASSWORD_HASH` | yes | output of `python -m orarium_engine.auth_hash` |
| `ORARIUM_SESSION_SECRET` | yes | output of the same command |
| `ORARIUM_MAX_FUNCTION_SECONDS` | recommended | `300` (Hobby with Fluid compute) |
| `ORARIUM_DEFAULT_PROFILE` | recommended | `cloud` (one CP-SAT worker, strict budget, no polish) |
| `ORARIUM_CPSAT_WORKERS` | recommended | `1` |
| `ORARIUM_CPSAT_MAX_MEMORY_MB` | optional | `1200` (leaves headroom under 2 GB) |

Local-only variables (`ORARIUM_DATA_DIR`, `ORARIUM_COORDINATOR_PASSWORD`) must
not be set on Vercel. `.env.example` is the template.

The initial cloud default is **Hybrid**; the coordinator can change CP-SAT /
Custom toggles in Settings after signing in.

## 4. Deploy with GitHub integration

1. Push the branch to GitHub:
   ```bash
   git push -u origin feature/vercel-deployment
   ```
2. In Vercel, **Add New → Project** and import the repository.
3. Framework preset: **FastAPI** (auto-detected). Root directory: repository
   root. Do not add a build command; Vercel installs `requirements.txt` and
   loads `app.py`.
4. Add the environment variables from step 3 before the first deployment so the
   app never runs unauthenticated in production.
5. In **Project → Settings → Functions → Advanced Settings**, set the function
   memory to **2048 MB** (Hobby maximum) and confirm the maximum duration is
   **300 s**. With Fluid compute, memory is configured there rather than in
   `vercel.json`; `maxDuration` is already set in `vercel.json`.
6. Deploy. The first build log should show the Python dependencies and the
   function bundle size; confirm it is below 500 MB.
7. Open the deployment URL. The Studio loads at `/frontend/` and shows the
   coordinator sign-in form. Sign in with the password you hashed.
8. Health check: `GET /api/health` returns `deployment: "cloud"`,
   `storage: "postgres"`, `ortools: true/false`.

Subsequent pushes to the branch create Preview deployments; merge to the
production branch only after the checklist below passes.

## 5. Deploy with the Vercel CLI

```bash
npm i -g vercel
vercel login
vercel link                      # select/create the project
vercel env add ORARIUM_ENVIRONMENT production
vercel env add ORARIUM_DATABASE_URL production
vercel env add ORARIUM_COORDINATOR_PASSWORD_HASH production
vercel env add ORARIUM_SESSION_SECRET production
vercel env add ORARIUM_MAX_FUNCTION_SECONDS production
vercel env add ORARIUM_CPSAT_WORKERS production

vercel --prod                    # or: vercel deploy --prebuilt (CI)
```

`vercel dev` runs the same FastAPI app locally against SQLite unless
`ORARIUM_DATABASE_URL` is exported.

## 6. First-deployment checklist

- [ ] `GET /api/health` reports `deployment: "cloud"` and `storage: "postgres"`.
- [ ] `/api/versions` without a session returns `401`.
- [ ] Sign-in works; the Studio appears after reload.
- [ ] A small **Custom** generation completes and is verified.
- [ ] **CP-SAT** mode completes (confirms the OR-Tools wheel works on Vercel).
- [ ] Settings survive a redeploy (stored in Neon).
- [ ] History and backup restore survive a redeploy.
- [ ] The function bundle is under 500 MB in the build log.
- [ ] Peak memory stays under ~1.5 GB in the function metrics.
- [ ] A 120 s Thorough run finishes before the 300 s function limit.
- [ ] `/datasets/...`, `/orarium_engine/...`, `/.env` and `/requirements.txt`
      return 404.
- [ ] `POST /api/solve` without the CSRF header returns 403 (after sign-in).

## Resource envelope and budgets

Target envelope: 1 vCPU, 2 GB RAM, 300 s function, < 500 MB bundle.

Measured on this machine (Linux x86_64, Python 3.12) with
`tools/measure_cloud_bundle.py`; the result is committed as
`tools/cloud_bundle_measurement.json`:

| Component | Size |
|---|---|
| OR-Tools | 78.7 MB |
| pandas | 73.3 MB |
| NumPy | 38.9 MB |
| FastAPI/Starlette/Pydantic | 12.7 MB |
| psycopg | 2.9 MB |
| other runtime packages | 2.7 MB |
| app code + frontend | 1.6 MB |
| **Estimated bundle** | **≈211 MB (well under 500 MB)** |

The Vercel build log is authoritative; it also adds the Python runtime and
its bootstrap. OR-Tools needs NumPy and pandas at install time even though the
CP-SAT model itself does not use pandas, so they remain in the requirements.

### Cloud-profile benchmark

`tools/benchmark_solver_modes.py` was run with the cloud profile (one worker,
no polishing) at 30, 60 and 120 s on the synthetic, Assignment 3, official Fall
2026, strict-policy, restricted-faculty, capacity-stress and proven-infeasible
cases. Full tables are in [CLOUD_BENCHMARK.md](CLOUD_BENCHMARK.md); the
headline result is:

* **30 s:** Hybrid and Custom completed every feasible dataset (6/6) with zero
  hard violations; CP-SAT-only completed only the 11-block synthetic case.
  Hybrid mean student gaps 3.5, Custom 3.83.
* **60 s:** Hybrid and Custom both complete the department-scale cases;
  CP-SAT-only still times out there.
* **120 s:** Hybrid uses CP-SAT again (the large-instance probe is skipped only
  below 120 s). The official Fall 2026 case completed, while Assignment 3
  returned a conflict-free 257/258 partial draft in this run; Custom had the
  same coverage outcome. A budget is not a guarantee of completeness.
* Peak RSS is cumulative across rows in one benchmark process; a cold Hybrid
  row started at ~150 MB, while CP-SAT-only rows reached ~1.8 GB in the
  cumulative sample. `ORARIUM_CPSAT_MAX_MEMORY_MB=1200` bounds the solver on
  Vercel. These are local simulations, not Vercel measurements.

* CP-SAT uses one worker on the cloud profile; `ORARIUM_CPSAT_MAX_MEMORY_MB`
  can cap it further.
* Suggested budgets (the platform margin is applied server-side):
  First Valid 30 s, Quick 60 s, Thorough 120 s, Extended up to 240 s.
* The server leaves 20 s under `ORARIUM_MAX_FUNCTION_SECONDS` for
  verification, storage and serialization. The engine always returns its best
  verified incumbent at its own deadline; there is no background thread that
  outlives the response.
* Peak RSS is measured with a sampling thread in
  `tools/benchmark_solver_modes.py`; the cloud-profile results are in
  `tools/benchmark_solver_modes/cloud-30|60|120/`.

## Import/export limits

Measured real payloads:

| Payload | Size |
|---|---|
| Sample dataset (`frontend/data/seed.json`) | 34 KB |
| Sample timetable (`seed-schedule.json`) | 27 KB |
| Official workbook (`.xlsx`, private, not deployed) | 276 KB |
| Exported timetable workbook | 103 KB |
| Full timetable JSON | 0.34 MB (≈0.45 MB as base64) |

Ordinary requests and responses fit comfortably in 4.5 MB. The cloud function
enforces a 4 MB JSON body limit. Backup restore is supported when the JSON file
fits that limit; backup download drops automatic snapshots first and marks the
result `truncated`. For very large histories, use the CLI against Neon or
object storage rather than a larger payload.

## Authentication and security

* scrypt password hash, HttpOnly + Secure + SameSite=Lax session cookie,
  per-session CSRF token required on every state-changing request.
* Every API route except `/api/health` and the auth routes requires a session.
* Login is rate limited per client IP; solve, regenerate and file endpoints are
  rate limited per session.
* Production fails closed: without a password hash and session secret, protected
  routes return 503 and sign-in is refused.
* Security headers (CSP, HSTS, nosniff, frame denial, Permissions-Policy) are
  applied by middleware and `vercel.json`.
* Safe errors: the API returns a machine-readable `status`; stack traces are
  logged server-side and never returned.
* Private datasets, reports, backups and source are excluded from the bundle
  and are never mounted as static files.

## Rolling back

Vercel keeps previous deployments; promote the last good one. Database schema
changes are additive and idempotent, so an older function can still read Neon.
The local install is unaffected.

## Remaining limitations and blockers

* No public deployment has been performed; all resource numbers are local
  simulations of the cloud profile. A public deployment needs explicit
  approval and a first build-log check of the bundle and OR-Tools wheel.
* CP-SAT-only still times out on department-scale data at short budgets; the
  benchmark evidence recommends Hybrid. Hybrid skips the CP-SAT probe above
  150 teaching blocks below 120 s because measured 30/60 s runs showed CP-SAT
  timing out there while the custom engine completed; at 120 s it uses both.
  Hybrid remains the initial cloud default as requested.
* `s6_teacher_balance` is not modelled by CP-SAT (reported as unmodelled).
* Cloud backup restore accepts files within the 4 MB request limit; export is
  compacted as described above. Large histories need the CLI against Neon.
* A single coordinator account only; no multi-tenant administration.
* Vercel's function filesystem is ephemeral. Never write runtime data there;
  the app only writes to the database (SQLite is local-only).
* PostgreSQL integration tests require `ORARIUM_TEST_DATABASE_URL`; they skip
  in the local suite, so the first Neon run should execute the checklist above.
* OR-Tools is a large native dependency. The estimated 211 MB bundle is safely
  below 500 MB, but only the first Vercel build proves the wheel installs and
  runs in that runtime.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `503` on every API call | Production with missing `ORARIUM_COORDINATOR_PASSWORD_HASH`/`ORARIUM_SESSION_SECRET`, or Neon unreachable |
| `401` after signing in | Cookie blocked (third-party/HTTPS) or the deployment URL changed; sign in again |
| `403` on save/generate | CSRF header missing; reload the page so the session token is fetched |
| `429` | Login or expensive-request rate limit; wait for the window |
| Function timeout (504) | Reduce the requested budget or `ORARIUM_MAX_FUNCTION_SECONDS`; see function logs |
| Bundle over 500 MB | Check the build log; enable Large Functions on Fluid compute or trim dependencies |
| OR-Tools unavailable | The `ortools` wheel failed to install; Custom mode still works, but CP-SAT/Hybrid need the wheel |
