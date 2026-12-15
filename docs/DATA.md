# Data and storage

## Where data lives

| Data | Location | Notes |
|---|---|---|
| Working dataset, timetable, generation settings | Browser `localStorage`, key `orarium.studio.v1`; hosted workspace is revisioned in the database | Local copy is per browser; the hosted working dataset is shared across the coordinator's devices |
| Saved and automatic versions | SQLite, `~/.local/share/orarium/history.sqlite3` (or under `$XDG_DATA_HOME`) | Shared by all browsers on the computer |
| Cloud versions, settings, sessions and leases | PostgreSQL (Neon) when `ORARIUM_DATABASE_URL` is set | Shared by every Vercel instance; see [DEPLOYMENT_VERCEL.md](DEPLOYMENT_VERCEL.md) |
| Backup files | Wherever the operator saves them | JSON, schema `orarium.backup.v1` |

The Studio prefers the newest hosted workspace when it is available and keeps a
browser copy for offline/local recovery. Hosted writes use an expected revision;
a stale browser receives a conflict instead of overwriting newer work. If
`localStorage` is empty, the Studio recovers the latest hosted workspace or
saved version.

## Database

Local deployments use SQLite tables for versions, settings, sessions, leases,
rate limits and the current workspace. The cloud deployment stores the same
records in PostgreSQL; `orarium_engine/migrations/001_init.sql` is the reviewed
DDL and the app applies it idempotently.

```sql
CREATE TABLE versions (
  id       INTEGER PRIMARY KEY,
  name     TEXT NOT NULL,
  created  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  payload  TEXT NOT NULL,                    -- JSON {"dataset": …, "schedule": … | null}
  kind     TEXT NOT NULL DEFAULT 'manual',   -- 'manual', 'auto' or 'published'
  semester TEXT NOT NULL DEFAULT ''          -- dataset.meta.term
);
```

Automatic versions are de-duplicated and only the newest 40 are kept. Manual and published versions are never pruned. Restoring a backup only adds entries and validates the whole file first. The hosted adapter accepts backup restores up to its 4 MB request limit; larger files must be split or restored through the database/CLI.

## Studio dataset (`orarium.dataset.v1`)

```json
{
  "schema": "orarium.dataset.v1",
  "meta": { "name": "Fall timetable", "institution": "Department", "term": "Fall 2026" },
  "timeGrid": {
    "days": ["Mon", "Tue", "Wed", "Thu", "Fri"],
    "slots": [{ "slot_id": 0, "start": "08:30", "end": "09:30" }],
    "labWindows": [[0, 1, 2], [3, 4, 5], [6, 7, 8]],
    "blocked": [{ "day": "Fri", "slots": [5], "reason": "Friday prayer" }]
  },
  "teachers": [{
    "id": "T-1", "name": "Teacher 1", "role": "regular",
    "maxWeeklyHours": 15, "maxDailyHours": 5,
    "availableWindows": [],
    "hardUnavailable": [{ "day": "Mon", "slots": [0, 1], "reason": "PhD class" }],
    "labUnavailableDays": [], "theoryUnavailableDays": [],
    "typeUnavailable": { "lab": [{ "day": "Tue", "slots": [0] }] },
    "soft": {
      "avoidDays": ["Fri"], "preferDays": [], "avoidEarly": true, "avoidLate": false,
      "avoidSlots": [{ "day": "Wed", "slots": [5] }],
      "preferredSlots": [{ "day": "Mon", "slots": [1, 2] }],
      "avoidLabDays": [], "avoidTheoryDays": [],
      "typeAvoid": { "theory": [{ "day": "Thu", "slots": [8] }] },
      "minimizeVisits": false
    }
  }],
  "rooms": [{ "id": "B-101", "name": "B-101", "type": "lecture", "capacity": 50, "features": [], "building": "Main", "unavailable": [] }],
  "courses": [{ "id": "CS-401", "code": "CS 401", "title": "Machine Learning", "contactHours": 3, "type": "lecture", "requiredRoomType": "lecture", "requiredFeatures": [], "roomLock": [], "mode": "physical" }],
  "sections": [{ "id": "BSCS-5A", "label": "BSCS-5A", "program": "BSCS", "semester": 5, "strength": 50, "targetDays": 4 }],
  "assignments": [{ "id": "A-1", "courseId": "CS-401", "teacherId": "T-1", "sectionIds": ["BSCS-5A"], "studentCount": null, "roomLock": [], "blockPattern": [2, 1] }],
  "constraints": { "maxDaysPerSection": 4, "minDaysPerSection": 4, "maxDailyHours": 7, "maxTeacherDailyHours": 5, "gapTarget": 1, "protectLunch": false, "lunchSlot": null, "shortDayHours": 4, "earlyStartSlot": 1,
    "hardWeeklyCap": true, "hardDailyCap": true, "hardCourseSpread": true, "hardFourDay": false, "hardGapCap": false, "allowLastSlotTheory": true,
    "priorities": {}, "targets": { "fiveDay": 20, "longGaps": 0, "lateShort": 25, "wishes": 10, "idle": 2, "lastPeriod": 10 } }
}
```

Rules:

- `slots` normally lists all nine periods; periods are zero-based.
- Painting availability stores `hardUnavailable`, `soft.avoidSlots` and `soft.preferredSlots`; older day-level fields are folded into them.
- A stored timetable (`orarium.schedule.v1`) has `sessions`, `lockedSessions`, `generatedAt` and, once published, `published`.
- `roomLock` on a course and on an assignment are both applied.
- `studentCount` is the actual attendance of an allocation. When empty, the strengths of its sections are added.
- `pinned: {"day", "slot"}` on an assignment fixes its first block.
- A lecture and its lab are separate courses and assignments.

`frontend/js/model.mjs` defines normalisation and form checks; `frontend/js/engine.mjs` compiles the engine problem.

## Engine problem and schedule

`Problem` and `Schedule` are defined in `orarium_engine/models.py` and serialise with `to_dict()`.

## Spreadsheets

### Imports

**Import → JSON dataset or updates** pastes or loads JSON: a partial quick-add
that merges by ID, or a complete saved dataset that replaces the working data.
The dialog contains an example, a schema download and a field guide; the
[JSON import reference](JSON_IMPORT.md) describes the supported format and
availability semantics.

**Import → University timetable workbook** reads programme-sheet workbooks such
as the Fall timetable; **Import → Studio records workbook** adds or updates
records by ID from the Studio's own Excel layout. Both preview findings first.
The spreadsheet and CSV utilities remain in the codebase and are covered by
tests.

Excel timetable export is always available for sharing.

## Sample data

| File | Contents | Status |
|---|---|---|
| `frontend/data/seed.json` | Fictional sample department: 12 sections, 28 teachers, 13 rooms, 71 allocations | Schedules successfully |
| `frontend/data/seed-schedule.json` | Engine timetable for the sample | Zero violations |
| `datasets/orarium-synthetic-dataset.json` | New synthetic department: 22 sections, 42 teachers, 20 rooms, 54 courses, 154 allocations, 239 blocks | Verified feasible on seeds 42, 1 and 7 |
| `datasets/official/bs-cs-it-fall-2026.json` | Official BS(CS&IT) Fall 2026 workbook, 23 day-programme sections, 247 blocks | Original timetable and optimized week both verify with zero hard violations; see [official study](../datasets/official/README.md) |
| `tests/fixtures/studio-26-sections.json` | Synthetic Studio dataset, 105 blocks | Infeasible as stored (one teacher's daily cap) |
| `tests/fixtures/synthetic-18-sections.json` | Older synthetic format | Infeasible as stored (visiting-faculty windows) |

Details are in [ACCEPTANCE.md](ACCEPTANCE.md). The official workbook is real department data;
the other datasets are synthetic or fictional.

## Privacy

Treat real datasets, versions and backups as personal data. The earlier demo dataset, derived from a departmental workbook, was removed from the application; it remains in the Git history of this repository.
