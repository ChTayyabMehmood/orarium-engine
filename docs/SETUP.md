# Setup, configuration and deployment

## Requirements

| Tool | Needed for |
|---|---|
| Python 3.10+ (CI uses 3.12) | Engine, server, command line |
| A current Chrome, Chromium or similar browser | Studio |
| Node 20+ | Tests only |
| `playwright` Python package plus Chrome/Chromium | Browser tests only |

The application has no third-party runtime dependencies.

## Install and run

```bash
git clone https://github.com/ChTayyabMehmood/orarium-engine.git
cd orarium-engine
python3 -m venv .venv && . .venv/bin/activate    # Debian/Ubuntu may need: apt install python3-venv
pip install -e .
python3 run_frontend.py
```

Windows (PowerShell) uses the same steps with `py` or `python` instead of
`python3` and activates the environment with `.venv\Scripts\Activate.ps1`.
The launcher and engine are cross-platform; the Studio opens in the default
browser.

Optional groups: `pip install -e ".[test]"` (pytest), `".[browser]"`
(Playwright for browser tests), `".[solver]"` (Google OR-Tools CP-SAT, which
enables the Hybrid and CP-SAT-only scheduling modes), `".[research]"` (NumPy,
Matplotlib and python-docx for assignment figures and the editable report), or
`".[dev]"` (all of the above plus ruff). The official workbook converter needs
`".[workbook]"` (openpyxl). The application itself has no third-party runtime
dependencies; without `.[solver]` the Orarium custom engine runs alone and every
mode still produces a verified timetable. The launcher prints the active mode,
the Generate panel shows it, and `GET /api/health` returns `"solver":
"cpsat-hybrid"` or `"solver": "custom-only"` with an `ortools` boolean plus the
selected `mode`, `profile` and `workers`.

| Option | Effect |
|---|---|
| `--port 8899` | Serve on another port |
| `--no-browser` | Do not open a browser tab |
| `--host localhost` | Only localhost addresses are accepted |

Opening `frontend/index.html` directly from disk does not work; browsers block ES modules on `file://`.
The command starts both the frontend and the Python API; no separate backend command is needed. Keep the terminal running. Static servers such as Live Server do not provide the API. If an older server is already running, stop it and restart this command.
If this checkout is already running on the selected port, the launcher opens the existing Studio instead of starting another server. If an unrelated service occupies the port, the launcher reports that it is unavailable.

## Configuration

### In the Studio

| Setting | Where | Default |
|---|---|---|
| Days, periods, lab start times | **Settings → Working week** | Mon–Fri, 9 hourly periods 08:30–17:30, labs start 08:30, 11:30 or 14:30 |
| Closed periods | **Availability → Department** | None |
| Section and teacher hours per day, other mandatory rules | **Settings → Mandatory rules** | 7 and 5 |
| Preferred days, short days, early start, gaps, lunch | **Settings → Student week** | 4 days; days of 4 hours or fewer start by 09:30; lunch off |
| Priorities | **Settings → Priorities**, or the Generate panel | Balanced |
| Scheduling engine (CP-SAT, custom, both) and resource profile | **Settings → Scheduling Engine** | Hybrid; Local profile |
| Quality targets | **Settings → Quality targets** | See the page |
| Generation time and seed | **Settings → Generation** | Quick 30 s, Thorough 120 s |

The engine selection is stored in the browser and in `solver-settings.json`
(next to the version database) so it survives restarts, and it is included in
downloaded backups. The `cloud` profile forces one CP-SAT worker, caps the run
at `timeBudgetSec` (default 240 s) and skips custom polishing; the `local`
profile allows configurable workers and the full hybrid.

### Engine rules

Problems built outside the Studio take `DEFAULT_RULES` from `orarium_engine/models.py`. See [SCHEDULING.md](SCHEDULING.md) for each rule and weight.

### Environment

| Variable | Effect |
|---|---|
| `XDG_DATA_HOME` | Base folder of the version database and `solver-settings.json` when the engine/CLI runs directly (default `~/.local/share`) |
| `ORARIUM_DATA_DIR` | Explicit folder for the version database and `solver-settings.json` (overrides `XDG_DATA_HOME`) |
| `ORARIUM_DATABASE_URL` | Use PostgreSQL (Neon) instead of SQLite. Required on Vercel. |
| `ORARIUM_REQUIRE_POSTGRES` | `1` refuses SQLite on a hosted deployment (Vercel sets `VERCEL=1`, same effect) |
| `ORARIUM_ENVIRONMENT` | `production` makes coordinator authentication mandatory and fails closed |
| `ORARIUM_COORDINATOR_PASSWORD_HASH` | scrypt hash from `python -m orarium_engine.auth_hash` |
| `ORARIUM_SESSION_SECRET` | Signs the session cookie (32+ random bytes) |
| `ORARIUM_MAX_FUNCTION_SECONDS` | Hard function ceiling for the cloud budget margin (default 300) |
| `ORARIUM_DEFAULT_PROFILE` | Profile used until the coordinator saves one: `cloud` on Vercel, `local` otherwise |
| `ORARIUM_DISABLE_CPSAT=1` | Never use OR-Tools in this process, whatever mode is selected |
| `ORARIUM_CPSAT_WORKERS` | Default CP-SAT worker count when a run does not set one |
| `ORARIUM_CPSAT_MAX_MEMORY_MB` | Cap CP-SAT memory (useful on a cloud host); unset means no cap |

When started through `run_frontend.py`, the version database lives in the
repository's `.orarium/` folder instead, which is excluded from Git. The only
configuration file the local engine writes is `solver-settings.json` (the
selected engine mode and resource profile); there are no secrets or accounts.
The hosted deployment stores versions, settings, sessions and leases in
PostgreSQL and is documented in [DEPLOYMENT_VERCEL.md](DEPLOYMENT_VERCEL.md).

## Command line

```bash
# Studio dataset → engine problem
python3 examples/studio_dataset_to_problem.py department.json --out problem.json

python3 -m orarium_engine solve  --problem problem.json --out schedule.json --time 120 --sa
python3 -m orarium_engine verify --problem problem.json --schedule schedule.json
python3 -m orarium_engine export --problem problem.json --schedule schedule.json --outdir export/
```

After `pip install`, `orarium-engine` is the same command. Other subcommands: `import-synthetic` (older synthetic format) and `baseline` (verify a timetable stored in `original_placements`). `solve --help` lists search options.

## Deployment

The supported deployment is a single trusted computer:

1. Install as above and start `python3 run_frontend.py`.
2. Keep the terminal open while working. Only one solve runs at a time.
3. Back up regularly: **History → Download backup**. Store the file elsewhere.

Do not expose the server to a network. It has no authentication, TLS or rate limiting and refuses non-localhost requests by design. A shared or hosted deployment would need those added first.

## Upgrading

Pull the new code and run `pip install -e .` again. The version database adds missing columns automatically. Download a backup before upgrading.

## Troubleshooting

| Symptom | Cause and action |
|---|---|
| "Could not reach the local solver service" | Start `run_frontend.py`; check the port |
| API returns 404 or POST returns 501 | An old or static-only server may be serving the page. Stop it, run `python3 run_frontend.py`, and open the URL it prints. If port 8000 is occupied, use `python3 run_frontend.py --port 8001` |
| "A solve is already running" | Wait for the current run |
| "Proven infeasible" | Fix the listed data; more time will not help |
| "Cannot check: server unavailable" | Restart `run_frontend.py` |
| "Search incomplete" or "Time limit reached" | Choose Thorough, try another seed, or relax data |
| Studio shows old data | It is stored per browser and address; restore a version on History or import a file |
