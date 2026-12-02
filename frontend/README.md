# ORARIUM — Timetable Studio

A complete, dependency-free frontend for building a university timetable from
teachers, rooms, courses, sections and course assignments — then generating,
reviewing, repairing and exporting the weekly schedule.

No build step. No framework. Serve the folder and open it.

## Run

From the project root, use the launcher:

```bash
python3 run_frontend.py
```

It starts a local server and Python solver API, prints the address and opens the studio at
`http://127.0.0.1:8000/frontend/`. Options: `--port 8899` and `--no-browser`.

Serving over HTTP matters: the studio uses ES modules and `fetch()`, which
browsers block from `file://` URLs. If you double-click `frontend/index.html`,
the app now shows a clear message telling you to run the launcher. The
equivalent manual command is `python3 -m http.server 8000`.

The seed files are loaded from `frontend/data/` on first visit and then persisted
in `localStorage`. Use **Studio & dataset → Reset to demo seed** in the sidebar
footer to restore the original seed.

## What is included

| Area | Capability |
|---|---|
| **Overview** | Readiness checks, weekly load, protected windows, issue ledger, latest run summary, program composition |
| **Teachers** | Add/edit name, role, weekly/daily caps, hard-unavailable day/slot grid, soft off-days, preferred days, avoid-early/late, avoid-slot grid |
| **Rooms & labs** | Add/edit type, capacity, building, equipment features; utilization from the current schedule |
| **Courses** | Add/edit code, title, contact hours, lecture/lab type, online/physical delivery, required room features, room lock |
| **Sections** | Add/edit batch label, program, semester, strength, target days |
| **Assignments** | Course → teacher → one or many sections; duplicate detection; capacity checks; shared classes; lecture and lab as separate assignments |
| **Quick JSON** | Paste or upload a full dataset, or a single entity array; auto-detect, preview, merge by ID or replace |
| **Generate** | Run the bundled Python solver, or choose the browser preview scheduler |
| **Timetable** | Weekly grid by Section, Teacher or Room; lab blocks span their full window; protected breaks; stale/unplaced/conflict state |
| **Repair** | Teacher unavailability or room closure; moves affected sessions, persists the constraint, falls back to a full re-solve if a local move is impossible |
| **Export** | CSV (one row per section-session), full studio JSON, solve payload JSON |

## Accessibility & responsive behaviour

- Mobile (≤720px) uses a 16px body scale, 44px minimum touch targets, 12px minimum labels and WCAG AA contrast tokens (`--coral: #c2410c`, `--muted-2: #475569`).
- Wide data tables become labelled card lists on mobile; the timetable becomes a day-by-day agenda with day tabs, so there is no horizontal page scroll.
- Table headers on Teachers, Courses and Assignments are sortable (`aria-sort` + keyboard-accessible buttons).
- Search filtering is debounced (180ms) and preserves focus/caret.
- A skip link, `:focus-visible` rings, icon `aria-label`s, overlay focus trap and `prefers-reduced-motion` support are in place.

## Seed data

`data/seed.json` is derived from the real `Finalize Timetable Fall 2026.xlsx`
workbook: 22 sections, 78 teachers, 16 rooms/labs, 86 courses and 180
assignments (245 atomic session blocks).

`data/seed-schedule.json` is a historical local-preview run of that dataset.
It is checked again when loaded, including the current shared-attendance
capacity rules. The workbook's
`SEN 320` theory/lab code collision and the `GSL 113` / `CEL 122` electronics
room lock are preserved.

Room capacities and section sizes in the seed are editable placeholders.
Shared electives do not have verified enrollment counts. Enter the real room
capacities and expected attendance for each shared assignment before solving.
When attendance is blank, the total size of all selected sections is used.

## JSON dataset shape

The canonical dataset is intentionally small and backend-agnostic:

```json
{
  "schema": "orarium.dataset.v1",
  "meta": {
    "name": "Fall 2026 — University Timetable",
    "institution": "Department of Computer Science",
    "term": "Fall 2026"
  },
  "timeGrid": {
    "days": ["Mon", "Tue", "Wed", "Thu", "Fri"],
    "slots": [
      { "slot_id": 0, "start": "08:30", "end": "09:25" }
    ],
    "labWindows": [[0, 1, 2], [3, 4, 5], [6, 7, 8]],
    "blocked": [
      { "day": "Fri", "slots": [5], "reason": "Friday Jummah prayer" }
    ]
  },
  "teachers": [
    {
      "id": "T-HAMID-ALI",
      "name": "Sir Hamid Ali",
      "role": "regular",
      "maxWeeklyHours": 15,
      "maxDailyHours": 5,
      "hardUnavailable": [{ "day": "Mon", "slots": [0, 1], "reason": "Other campus duty" }],
      "soft": {
        "avoidDays": ["Fri"],
        "preferDays": ["Tue"],
        "avoidEarly": true,
        "avoidLate": false,
        "avoidSlots": [{ "day": "Wed", "slots": [8] }]
      }
    }
  ],
  "rooms": [
    { "id": "B-101", "name": "B-101", "type": "lecture", "capacity": 60, "features": [], "building": "Main" },
    { "id": "LAB-AI", "name": "AI Lab", "type": "lab", "capacity": 40, "features": ["computing"] }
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
    { "id": "BSCS-5B", "label": "BSCS-5B", "program": "BSCS", "semester": 5, "strength": 45 }
  ],
  "assignments": [
    { "id": "A-ML-5B", "offeringId": "A-ML-5B", "courseId": "CS-401", "teacherId": "T-HAMID-ALI", "sectionIds": ["BSCS-5B"] }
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

A course is **content only**: code, title, contact hours and room requirements.
It never carries a teacher, a day or a time. Each teaching offering — stored as
an `assignment` with an `offeringId`/`id` — binds a **Section**, **Course** and
**Teacher**. The schedule session references that offering, so the teacher and
the time move with the offering:

- *Design and Analysis of Algorithms* → `BSCS-5B` + **Sundas Agarshas** = one offering.
- The same course → `BSCS-7A` + **Usman** = a different offering, different teacher,
  different time. Both can exist simultaneously.
- One teacher can be assigned to multiple sections in one offering, or to the
  lecture and its lab as two separate offerings.
- A shared class selects several sections in one offering; it occupies all of them.

The independent validator checks that every scheduled session still matches its
offering's course, teacher and section list. A session with a mismatched teacher
is reported as `OFFERING_TEACHER_MISMATCH` rather than silently accepted.

### Fixed lab blocks

Every lab course is a **single, unbreakable 3-hour block**:

- `patternFor()` always returns `[3]` for a lab, ignoring imported block-pattern
  overrides and contact-hour values.
- Lab normalisation forces `contactHours = 3` and `requiredRoomType = "lab"`.
- The scheduler only starts labs at a lab-window boundary and keeps the three
  slots contiguous.
- `validateSessions()` rejects `LAB_DURATION`, `LAB_WINDOW` and `NON_CONTIGUOUS`
  findings, and dataset validation rejects a lab assignment whose pattern is not
  exactly one 3-hour block.
- Solve request and engine payloads emit `[3]` for lab offerings/courses.

The Quick JSON importer accepts this shape, a full array for one entity type,
and common aliases (`teacher_id`, `room_id`, `weeklyHours`, `studentCount`,
`sections`, etc.). Full imports can merge by ID or replace the studio. Import is
atomic: if reference resolution fails, nothing is committed.

## Solver API contract

`Generate` compiles a `orarium.solve.request.v1` payload:

```json
{
  "schema": "orarium.solve.request.v1",
  "requestId": "req-…",
  "problem": { "problem_id": "…", "time_grid": {}, "rooms": [], "teachers": [], "sections": [], "courses": [], "offerings": [], "rules": {} },
  "meta": { "term": "Fall 2026" },
  "timeGrid": { "days": [], "slots": [], "labWindows": [], "blocked": [] },
  "teachers": [],
  "rooms": [],
  "courses": [],
  "sections": [],
  "assignments": [],
  "constraints": {},
  "options": { "mode": "api", "timeLimitSec": 30, "seed": 42 }
}
```

The bundled `/api/solve` endpoint uses the canonical `problem` field and runs
Tabu, LNS and SA. It returns a schedule only when the Python verifier reports
no hard violations. The UI also accepts compatible external responses:

```json
{ "sessions": [ { "id": "…", "assignmentId": "…", "day": "Mon", "startSlot": 0, "duration": 2, "roomId": "B-101" } ] }
```

or an engine-style `placements` array:

```json
{ "placements": [ { "offering_id": "A-ML-5B", "block_index": 0, "day": "Mon", "start_slot": 0, "duration": 2, "room_id": "B-101" } ] }
```

If the endpoint is unavailable and **Fallback to local** is enabled, the studio
generates with the browser preview scheduler and says so in the toast.

The **Engine problem** tab compiles the same dataset into the canonical
`tt_engine` `Problem` shape (`problem_id`, `time_grid`, `rooms`, `teachers`,
`sections`, `courses`, `offerings`, `rules`), ready for the bundled Python
engine or an adapter. Room locks are emitted as `required_room_ids`.

Repair currently runs in the browser. It keeps unaffected sessions fixed first;
if local repair cannot place every affected session, it can try a full browser
re-solve and reports how many sessions changed. If no complete valid repair is
found, the original schedule and availability remain unchanged.

## Local preview scheduler

`js/scheduler.mjs` is a deterministic, dependency-free heuristic:

- hard teacher, room and section clashes
- hard teacher availability + persisted repair windows
- room type, capacity, features and room locks
- 3-hour lab windows and blocked breaks
- per-section max days, daily load cap, teacher caps
- soft compactness, teacher preferences, small-room fit and optional lunch preference
- local repair that keeps unaffected sessions fixed
- independent post-run validation (`validateSessions`)

It is a preview, not a proof of optimality. The real solver remains the
backend engine.

## Checks

```bash
node frontend/tests/engine.test.mjs
```

The suite covers normalizer identity, import detection, 245-block expansion,
hard-feasible generation, day/load limits, room locks, lunch preference,
room-closure repair, offering-level teacher/section binding, fixed 3-hour lab
blocks, payload patterns, authoritative API normalisation and CSV output (17 checks).

The Python engine regression suite is separate:

```bash
python3 -m pytest tests/test_engine.py -q
```

## Files

| File | Purpose |
|---|---|
| `index.html` | App shell, rail, topbar, overlays |
| `styles.css` | Design system, responsive grid, timetable, print |
| `app.js` | Views, forms, import/export, API/repair flows |
| `js/store.mjs` | State, persistence, validation, import normalization, payload compilers |
| `js/scheduler.mjs` | Browser preview scheduler, repair and independent validation |
| `js/ui.mjs` | Escaping, icons, overlays, drawers, toasts |
| `data/seed.json` | Real-workbook seed dataset |
| `data/seed-schedule.json` | Preview schedule for first load |
| `vendor/` | Self-hosted Manrope, IBM Plex Mono and Phosphor icons |

## Known assumptions

- Room capacities and section strengths are placeholders until the department
  supplies real numbers.
- Visiting-faculty availability is inferred from the current workbook days.
- The local preview does not prove optimality; it is a fast, verifiable baseline.
- Solver tokens are stored in `localStorage` on this device and are omitted from
  exported JSON.
- The browser scheduler is single-threaded; very large datasets should use the
  backend solver.
