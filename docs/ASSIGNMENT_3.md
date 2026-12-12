# Assignment 3 handover

Orarium schedules one department and independently verifies every accepted timetable. The downloadable assignment dataset uses anonymized or synthetic records. The private timetable workbook and local history are excluded from the assignment archive.

## Run the Studio

1. From the extracted source folder, run `python3 run_frontend.py`. Python 3.10 or later is required. Open the loopback URL printed by the launcher.
2. Select **Import → JSON dataset or updates**. Choose `extra/datasets/assignment-3.json`, select **Check JSON**, then **Apply changes**.
3. Choose **Generate timetable**. Use **Thorough** on the full dataset, or set a 90–120 second budget under **Settings → Generation**.
4. Inspect **Timetable → Problems** and **Quality**. Use the section, teacher, or room selector to review the schedule.
5. To reproduce a scoped repair, lock an unaffected class, clear the selection, and choose **Teacher absent / room closed**. Select a single occupied room period, preview the repair, and accept it if the proposed change is suitable.
6. Use **Export** to download the Excel timetable. History contains local versions, backups, and restore controls.

## Reproduce experiments

The research CLI uses the same canonical rules and evaluates two implemented algorithms. The workflow requires no third-party optimization solver.

The Assignment 3 experiments and the editable report use the **custom-only**
solver and the custom GA/SA implementations exactly as submitted. The optional
CP-SAT backend (`pip install -e ".[solver]"`) is a separate acceleration
feature and is never presented as assignment evidence.

```sh
python3 -m extra.research.assignment_benchmark --out evidence --keep-raw
python3 -m orarium_engine verify --problem evidence/problem.json --schedule evidence/baseline-schedule.json
```

Every run writes `run.json` with the dataset SHA-256, generated problem
SHA-256, git commit, host, seed and all budgets, so a reported number can be
traced to its inputs. The default run includes a verified production baseline,
cold sweeps at 8, 15, and 23 sections, mutation ablation at 0, 0.08 and 0.30,
and a quality-improvement trial from an independently verified perturbed
timetable. The cold and sensitivity trials use 300 objective evaluations per
run. The perturbed-start trial uses 500. Each condition uses ten seeds per
method, 42 through 51. `--keep-raw` retains every per-seed schedule and
individual verifier finding; without it the summary counts are kept. The
baseline's wall-clock budget defaults to 90 seconds; pass
`--baseline-limit SECONDS` to reproduce a different run and record that value
in `run.json`. Runtime varies with the computer and concurrent load.

Generate the plots and the editable report with Python, NumPy, Matplotlib and python-docx:

```sh
pip install -e '.[research]'
python3 -m extra.research.assignment_charts evidence --out figures
python3 -m extra.research.make_assignment_report evidence figures captures --out report.docx
```

Run the whole software verification suite with:

```sh
pip install -e '.[dev]'
python3 -m playwright install chromium
python3 -m pytest -q
node frontend/tests/engine.test.mjs
node frontend/tests/persistence.test.mjs
node frontend/tests/quick-json.test.mjs
```

The screen recording can be repeated with Playwright, Chromium and FFmpeg:

```sh
python3 -m extra.research.record_assignment_demo --out demo
```

## Assignment and department data

The benchmark contains 23 sections, 101 courses, 85 faculty records, 191 teaching allocations, 10 classrooms, and 6 labs. Teaching workload and relationships were derived from the undergraduate workbook. Eight supplementary courses were added. Enrollment, seats, protected periods, and some staff restrictions are assumptions. See the dataset description that accompanies the assignment package.

For operational use, import the workbook locally and resolve its review findings. Confirm enrollment, room capacity and equipment, hard faculty availability and limits, and all protected periods. Verify the time policy for after-hours or graduate teaching with the department. The Studio requires confirmation of the imported inputs before publication.

## Source map

- `orarium_engine/context.py`, `search.py`, and `verifier.py` implement domains, the production search, and independent validation.
- `orarium_engine/regeneration.py` handles scoped repair and protects fixed placements.
- `frontend/js/department-workbook.mjs` reads the university layout.
- `extra/research/algorithms.py` implements the experimental GA and SA.
- `extra/research/assignment_benchmark.py` reproduces the reported experiments.
