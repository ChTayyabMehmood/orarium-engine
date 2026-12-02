# Orarium — Timetable Studio

The operator interface for the department's timetable. The studio is where the coordinator loads the department dataset, validates it, generates the verified timetable with the Python engine, reviews it by section/teacher/room, repairs operational changes, and exports it.

This is a **single-department product**. The studio is not a general-purpose scheduling frontend.

No build step. No framework. Serve the folder and open it.

---

## Run

From the project root:

```bash
python3 run_frontend.py
```

The launcher serves the studio and the local Python solver API at:

```
http://127.0.0.1:8000/frontend/
```

Options: `--port 8899` and `--no-browser`.

Serving over HTTP matters: the studio uses ES modules and `fetch()`, which browsers block from `file://` URLs. If you double-click `frontend/index.html`, the app shows a message telling you to run the launcher.

The bundled seed loads on first visit and is persisted in `localStorage`. Use **Studio & dataset → Reset to demo seed** to restore it.

> The bundled seed is a demo. Load the department dataset before generating an official timetable.

---

## Operator workflow

1. **Load data** — **Studio & dataset → Load my data (replace all)**, or import allocations and teacher availability from CSV or `.xlsx` using the downloadable templates. Import problems are listed by row.
2. **Validate** — fix blocking errors on the Overview page.
3. **Check feasibility** — on **Generate**, review proven obstacles and room-hour load.
4. **Generate** — choose **Solver API**, set priorities, a seed and a time limit (up to 300 s).
5. **Review** — inspect the timetable by Section, Teacher, and Room, and the quality measures.
6. **Change** — lock sessions; regenerate a selection of sections, teachers or sessions; edit one session; or repair a teacher absence or room closure. Each change is previewed.
7. **Export** — Excel, CSV, print/PDF, full studio JSON, and the solve payload for the record.
8. **Keep versions** — **Versions and backup** in the term menu: save, compare, restore, start a new semester, download or restore a backup.

The browser preview scheduler is only a fallback for an unreachable server. Official output must come from the Python solver and its independent verifier.

---

## What is included

| Area | Capability |
|---|---|
| **Overview** | Readiness checks, weekly load, protected windows, issue ledger, latest run summary, program composition |
| **Teachers** | Add/edit name, role, weekly/daily caps, hard-unavailable day/slot grid, lab-only and theory-only unavailable days and periods, soft off-days, preferred days, avoid-early/late, avoid-slot grid, minimise campus visits |
| **Rooms & labs** | Add/edit type, capacity, building, equipment features, closed periods; utilization from the current schedule |
| **Teaching hours** | Working days, periods, approved lab windows, blocked periods |
| **Courses** | Add/edit code, title, contact hours, lecture/lab type, online/physical delivery, required room features, room lock |
| **Sections** | Add/edit batch label, program, semester, strength, target days |
| **Assignments** | Course → teacher → one or many sections; duplicate detection; capacity checks; shared classes; lecture and lab as separate assignments |
| **Quick JSON** | Paste or upload a full dataset, or a single entity array; auto-detect, preview, merge by ID or replace |
| **Generate** | Run the bundled Python solver, or choose the browser preview scheduler |
| **Timetable** | Weekly grid by Section, Teacher or Room; lab blocks span their full window; protected breaks; stale/unplaced/conflict state |
| **Change** | Locks, selective regeneration, validated manual edits, teacher-unavailability and room-closure repair; protected sessions never move and there is no full re-solve fallback |
| **Versions** | Automatic saves, named versions per semester, comparison, restore, backup file |
| **Export** | Excel workbook, CSV (one row per section-session), print/PDF, full studio JSON, solve payload JSON |

---

## Deployment settings

The approved default week is Monday–Friday, nine hourly periods from 8:30 AM to 5:30 PM (45 a week); four teaching days are a soft section preference. A new dataset starts with it.

| Setting | Default |
|---|---|
| Days | Mon–Fri |
| Periods/day | 9 hourly, 08:30–17:30 |
| Lab windows | `[0, 1, 2]`, `[3, 4, 5]`, `[6, 7, 8]` (editable) |
| Blocked | None assumed; enter Friday prayer, CSP/events |
| Section teaching days | 4 preferred, 5 allowed |
| Split-course sessions | On different days (to be confirmed) |
| Course room type | Required on every course |
| Shared elective enrollment | Explicit total |

The bundled seed and synthetic fixture list each hourly period as 55 minutes of class (for example 08:30–09:25).

---

## Seed data

`data/seed.json` is derived from a real Fall 2026 workbook: 22 sections, 78 teachers, 16 rooms/labs, 86 courses, and 180 assignments (245 atomic session blocks).

`data/seed-schedule.json` is a historical local-preview run of that dataset. It is re-checked when loaded, including shared-attendance capacity rules.

Room capacities and section sizes in the seed are placeholder/editable. Shared electives do not have verified enrollment counts. Enter the real room capacities and expected attendance before solving. When attendance is blank, the total size of all selected sections is used.

---

## Dataset shape

The canonical input is `orarium.dataset.v1`:

```json
{
  "schema": "orarium.dataset.v1",
  "meta": {
    "name": "Department Timetable — Fall 2026",
    "institution": "Department of Computer Science",
    "term": "Fall 2026"
  },
  "timeGrid": {
    "days": ["Mon", "Tue", "Wed", "Thu", "Fri"],
    "slots": [
      { "slot_id": 0, "start": "08:30", "end": "09:30" }
    ],
    "labWindows": [[0, 1, 2], [3, 4, 5], [6, 7, 8]],
    "blocked": [
      { "day": "Fri", "slots": [3], "reason": "Friday prayer" }
    ]
  },
  "teachers": [
    {
      "id": "T-1",
      "name": "Teacher 1",
      "role": "regular",
      "maxWeeklyHours": 15,
      "maxDailyHours": 5,
      "hardUnavailable": [{ "day": "Mon", "slots": [0, 1], "reason": "PhD class" }],
      "soft": {
        "avoidDays": ["Fri"],
        "preferDays": ["Tue"],
        "avoidEarly": true,
        "avoidLate": false,
        "avoidSlots": [{ "day": "Wed", "slots": [5] }]
      }
    }
  ],
  "rooms": [
    { "id": "B-101", "name": "B-101", "type": "lecture", "capacity": 50, "features": [], "building": "Main" },
    { "id": "LAB-AI", "name": "AI Lab", "type": "lab", "capacity": 25, "features": ["computing"], "building": "Main" }
  ],
  "courses": [
    {
      "id": "CS-401",
      "code": "CS 401",
      "title": "Machine Learning",
      "contactHours": 3,
      "type": "lecture",
      "requiredRoomType": "lecture",
      "requiredFeatures": [],
      "roomLock": [],
      "mode": "physical"
    }
  ],
  "sections": [
    { "id": "BSCS-5A", "label": "BSCS-5A", "program": "BSCS", "semester": 5, "strength": 50 }
  ],
  "assignments": [
    {
      "id": "A-ML-5A",
      "offeringId": "A-ML-5A",
      "courseId": "CS-401",
      "teacherId": "T-1",
      "sectionIds": ["BSCS-5A"]
    }
  ],
  "constraints": {
    "maxDaysPerSection": 4,
    "minDaysPerSection": 4,
    "maxDailyHours": 7,
    "maxTeacherDailyHours": 5,
    "gapTarget": 1,
    "protectLunch": false
  }
}
```

### Offering-level binding

A course is **content only**: code, title, contact hours, and room requirements. It never carries a teacher, a day, or a time. Each teaching offering — stored as an `assignment` with an `offeringId`/`id` — binds a **section**, **course**, and **teacher**. The schedule session references that offering, so the teacher and time move with it.

- *Design and Analysis of Algorithms* → `BSCS-5B` + one teacher = one offering.
- The same course → `BSCS-7A` + a different teacher = a different offering.
- A shared class selects several sections in one offering; it occupies all of them.
- A lecture and its lab are separate offerings.

The independent validator checks that every scheduled session still matches its offering's course, teacher, and section list. A session with a mismatched teacher is reported as `OFFERING_TEACHER_MISMATCH`.

### Fixed lab blocks

Every lab course is a **single, unbreakable 3-hour block**:

- `patternFor()` returns `[3]` for a lab.
- Lab normalisation forces `contactHours = 3` and `requiredRoomType = "lab"`.
- The scheduler only starts labs at a lab-window boundary and keeps the three slots contiguous.
- `validateSessions()` rejects `LAB_DURATION`, `LAB_WINDOW`, and `NON_CONTIGUOUS` findings.
- Dataset validation rejects a lab assignment whose pattern is not exactly one 3-hour block.

---

## Solver API contract

**Generate** compiles an `orarium.solve.request.v1` payload:

```json
{
  "schema": "orarium.solve.request.v1",
  "requestId": "req-...",
  "problem": {
    "problem_id": "...",
    "time_grid": {},
    "rooms": [],
    "teachers": [],
    "sections": [],
    "courses": [],
    "offerings": [],
    "rules": {}
  },
  "meta": { "term": "Fall 2026" },
  "timeGrid": { "days": [], "slots": [], "labWindows": [], "blocked": [] },
  "teachers": [],
  "rooms": [],
  "courses": [],
  "sections": [],
  "assignments": [],
  "constraints": {},
  "options": { "mode": "api", "timeLimitSec": 300, "seed": 42 }
}
```

The bundled `/api/solve` endpoint uses the canonical `problem` field and runs the Python engine. It returns a schedule only after the independent verifier reports zero hard violations.

The UI also accepts compatible external responses:

```json
{
  "sessions": [
    {
      "id": "...",
      "assignmentId": "...",
      "day": "Mon",
      "startSlot": 0,
      "duration": 2,
      "roomId": "B-101"
    }
  ]
}
```

or engine-style `placements`:

```json
{
  "placements": [
    {
      "offering_id": "A-ML-5A",
      "block_index": 0,
      "day": "Mon",
      "start_slot": 0,
      "duration": 2,
      "room_id": "B-101"
    }
  ]
}
```

If the endpoint is unreachable, **Fallback to local** is enabled and no session is locked, the studio generates with the browser preview scheduler and says so. That is a preview, not a verified final timetable. A failed solve never replaces the current timetable.

A solve request may carry `locked` placements that must be kept. Errors return `{ "error", "status", "issues" }`, where `status` is `invalid_input`, `proven_infeasible`, `protected_illegal`, `timeout` or `search_incomplete`.

Other local endpoints: `/api/preflight`, `/api/verify`, `/api/regenerate`, `/api/versions`, `/api/backup`, `/api/xlsx/read` and `/api/xlsx/write`.

The **Engine problem** tab compiles the same dataset into the canonical `Problem` shape (`problem_id`, `time_grid`, `rooms`, `teachers`, `sections`, `courses`, `offerings`, `rules`). Room locks are emitted as `required_room_ids`.

Selective regeneration, manual edits and repair run through the Python engine and verifier. If the selected sessions cannot be placed without moving a protected one, the original timetable and data stay unchanged; widen the selection or unlock sessions and try again.

---

## Local preview scheduler

`js/scheduler.mjs` is a deterministic, dependency-free heuristic:

- hard teacher, room, and section clashes,
- hard teacher availability and persisted repair windows,
- room type, capacity, features, and room locks,
- 3-hour lab windows and blocked breaks,
- per-section max days, daily load cap, teacher caps,
- soft compactness, teacher preferences, small-room fit, and optional lunch preference,
- local repair that keeps unaffected sessions fixed,
- independent post-run validation (`validateSessions`).

It is a preview, not a proof of feasibility or optimality. The Python engine and verifier remain authoritative.

---

## Checks

```bash
node frontend/tests/engine.test.mjs
```

The suite covers normalisation, import detection, 245-block expansion, hard-feasible preview generation, day/load limits, room locks, lunch preference, room-closure repair, offering-level binding, fixed 3-hour lab blocks, payload patterns, authoritative API normalisation, and CSV output.

The Python engine suite is separate:

```bash
python3 -m pytest -q
```

Browser workflow tests in `tests/test_browser.py` need Playwright and Chrome/Chromium and are skipped without them.

---

## Files

| File | Purpose |
|---|---|
| `index.html` | App shell, rail, topbar, overlays |
| `styles.css` | Design system, responsive grid, timetable, print |
| `app.js` | Views, forms, import/export, API/repair flows |
| `js/store.mjs` | State, persistence, validation, import normalization, payload compilers |
| `js/scheduler.mjs` | Browser preview scheduler and browser-side validation |
| `js/api.mjs`, `js/schedule-ops.mjs` | Server calls; locked and selective changes |
| `js/csv.mjs`, `js/exports.mjs` | Spreadsheet import; Excel and print layouts |
| `js/priorities.mjs`, `js/quality.mjs` | Optimization priorities; quality measures and comparison |
| `js/versions-view.mjs` | Versions, automatic save, backup and restore |
| `js/ui.mjs` | Escaping, icons, overlays, drawers, toasts |
| `data/seed.json` | Demo seed dataset |
| `data/seed-schedule.json` | Preview schedule for first load |
| `vendor/` | Self-hosted Manrope, IBM Plex Mono, and Phosphor icons |

---

## Known assumptions

- Room capacities and section strengths in the demo seed are placeholders until the department supplies real numbers.
- Shared electives need explicit total enrollment.
- Lab windows, Friday prayer and CSP/events must be confirmed and entered for the department.
- The local preview does not prove feasibility or optimality.
- Solver tokens are stored in `localStorage` on this device and are omitted from exported JSON.
- The browser scheduler is single-threaded; use the Python backend for the official timetable.
