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

| Option | Effect |
|---|---|
| `--port 8899` | Serve on another port |
| `--no-browser` | Do not open a browser tab |
| `--host localhost` | Only localhost addresses are accepted |

Opening `frontend/index.html` directly from disk does not work; browsers block ES modules on `file://`.

## Configuration

### In the Studio

| Setting | Where | Default |
|---|---|---|
| Days, periods, lab windows, blocked periods | Generate → **Teaching hours** | Mon–Fri, 9 hourly periods 08:30–17:30, windows `[0,1,2]` `[3,4,5]` `[6,7,8]`, nothing blocked |
| Preferred / maximum section days | Generate → Day policy | 4 preferred; a fifth day is penalised, not forbidden |
| Section hours per day | Generate | 7 (mandatory) |
| Teacher hours per day | Dataset `constraints.maxTeacherDailyHours` and each teacher | 5 (mandatory); the lower limit applies |
| Idle gap target | Generate | 1 period |
| Separate course days | Generate | On |
| Lunch preference | Generate | Off |
| Priorities | Generate → Optimisation priorities | Balanced |
| Solver endpoint, time limit, seed | Generate / **Settings** | `/api/solve`, 1–300 s |

For official output use **Solver API** mode. **Local preview** is a browser heuristic that is not independently verified by the engine. A new dataset may start in preview mode.

### Engine rules

Problems built outside the Studio take `DEFAULT_RULES` from `orarium_engine/models.py`. See [SCHEDULING.md](SCHEDULING.md) for each rule and weight.

### Environment

| Variable | Effect |
|---|---|
| `XDG_DATA_HOME` | Base folder of the version database (default `~/.local/share`) |

There are no secrets, accounts or configuration files.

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
3. Back up regularly: term menu → **Versions and backup** → **Download backup**. Store the file elsewhere.

Do not expose the server to a network. It has no authentication, TLS or rate limiting and refuses non-localhost requests by design. A shared or hosted deployment would need those added first.

## Upgrading

Pull the new code and run `pip install -e .` again. The version database adds missing columns automatically. Download a backup before upgrading.

## Troubleshooting

| Symptom | Cause and action |
|---|---|
| "Could not reach the local solver service" | Start `run_frontend.py`; check the port |
| "A solve is already running" | Wait for the current run |
| "Proven infeasible" | Fix the listed data; more time will not help |
| "Search incomplete" or "Time limit reached" | Raise the limit, try another seed, or relax data |
| Studio shows old data | It is stored per browser and address; restore a version or import a file |
