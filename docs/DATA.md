# Data and storage

## Where data lives

| Data | Location | Notes |
|---|---|---|
| Working dataset, timetable, solver settings | Browser `localStorage`, key `orarium.studio.v1` | Per browser and address |
| Saved and automatic versions | SQLite, `~/.local/share/orarium/history.sqlite3` (or under `$XDG_DATA_HOME`) | Shared by all browsers on the computer |
| Backup files | Wherever the operator saves them | JSON, schema `orarium.backup.v1` |

If `localStorage` is empty, the Studio recovers the latest saved version.

## Database

One table:

```sql
CREATE TABLE versions (
  id       INTEGER PRIMARY KEY,
  name     TEXT NOT NULL,
  created  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  payload  TEXT NOT NULL,                    -- JSON {"dataset": …, "schedule": … | null}
  kind     TEXT NOT NULL DEFAULT 'manual',   -- 'manual' or 'auto'
  semester TEXT NOT NULL DEFAULT ''          -- dataset.meta.term
);
```

Automatic versions are de-duplicated and only the newest 40 are kept. Manual versions are never pruned. Restoring a backup only adds entries and validates the whole file first.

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
      "avoidLabDays": [], "avoidTheoryDays": [],
      "typeAvoid": { "theory": [{ "day": "Thu", "slots": [8] }] },
      "minimizeVisits": false
    }
  }],
  "rooms": [{ "id": "B-101", "name": "B-101", "type": "lecture", "capacity": 50, "features": [], "building": "Main", "unavailable": [] }],
  "courses": [{ "id": "CS-401", "code": "CS 401", "title": "Machine Learning", "contactHours": 3, "type": "lecture", "requiredRoomType": "lecture", "requiredFeatures": [], "roomLock": [], "mode": "physical" }],
  "sections": [{ "id": "BSCS-5A", "label": "BSCS-5A", "program": "BSCS", "semester": 5, "strength": 50, "targetDays": 4 }],
  "assignments": [{ "id": "A-1", "courseId": "CS-401", "teacherId": "T-1", "sectionIds": ["BSCS-5A"], "studentCount": null, "roomLock": [], "blockPattern": [2, 1] }],
  "constraints": { "maxDaysPerSection": 4, "minDaysPerSection": 4, "maxDailyHours": 7, "maxTeacherDailyHours": 5, "gapTarget": 1, "protectLunch": false, "hardCourseSpread": true, "priorities": {} }
}
```

Rules:

- `slots` normally lists all nine periods; periods are zero-based.
- `roomLock` on a course and on an assignment are both applied.
- `studentCount` is the actual attendance of an allocation. When empty, the strengths of its sections are added.
- `pinned: {"day", "slot"}` on an assignment fixes its first block.
- A lecture and its lab are separate courses and assignments.

`frontend/js/store.mjs` is the authority: `normalizeDataset`, `validateDataset` and `compileEngineProblem`.

## Engine problem and schedule

`Problem` and `Schedule` are defined in `orarium_engine/models.py` and serialise with `to_dict()`. The Studio's **Generate → Engine problem** tab shows the compiled problem for the current data.

## Spreadsheet imports

Download templates from the import dialog. Errors are reported per row, and nothing is applied if any row fails.

**Teaching allocations:** `id, courseId, teacherId, sectionIds, studentCount, roomLock, blockPattern`. Separate lists with `|` (for example `BSCS-1A|BSCS-1B`) and write patterns as `2+1`. `id`, `courseId`, `teacherId` and `sectionIds` are required. Referenced courses, teachers, sections and rooms must already exist.

**Teacher availability:** `teacherId, kind, appliesTo, day, periods, reason`. `kind` is `unavailable` (mandatory) or `avoid` (preference); `appliesTo` is `all`, `lab` or `theory`; `periods` are one-based numbers separated by `|`, or `all`. Rows replace that teacher's entries of the same kind and scope.

Courses, teachers, rooms and sections are entered in the editors or imported as JSON.

`.xlsx` limits: 50 sheets, 20,000 rows, 200 columns, 32 MB unpacked.

## Sample data

| File | Contents | Status |
|---|---|---|
| `frontend/data/seed.json` | Demo: 22 sections, 78 teachers, 16 rooms, 180 assignments | Infeasible as stored (placeholder room capacities) |
| `frontend/data/seed-schedule.json` | Stored browser-preview run of the demo | Preview only |
| `tests/fixtures/studio-26-sections.json` | Synthetic Studio dataset, 105 blocks | Infeasible as stored (one teacher's daily cap) |
| `tests/fixtures/synthetic-18-sections.json` | Older synthetic format | Infeasible as stored (visiting-faculty windows) |

Details are in [ACCEPTANCE.md](ACCEPTANCE.md). None of these is real department data.

## Privacy

The demo seed was derived from a departmental workbook and may contain real names. Treat datasets, versions and backups as personal data: do not publish them without permission. `localStorage` also holds the optional solver token; exports omit it.
