# JSON import reference

In the Studio, open **Data → Quick add JSON**. Download the current-week JSON schema or the example from the dialog. Paste JSON or choose a `.json` file, then select **Check JSON** and **Apply changes**. The dialog shows the current days and slot IDs, and provides a downloadable example. All five arrays below are optional, but at least one must contain a record.

```json
{
  "sections": [{"id":"S1","label":"BSCS 1A","program":"BSCS","semester":1,"strength":40,"targetDays":4}],
  "teachers": [{"id":"T1","name":"Teacher 1","role":"regular","maxWeeklyHours":15,"maxDailyHours":5,
    "availableWindows":[{"day":"Mon","slots":[0,1,2]}],
    "hardUnavailable":[{"day":"Mon","slots":[2],"reason":"Meeting"}]}],
  "rooms": [{"id":"R1","name":"Room 1","type":"lecture","capacity":50,"features":[]}],
  "courses": [{"id":"C1","code":"CS 101","title":"Computing","type":"lecture","contactHours":2,"mode":"physical"}],
  "assignments": [{"id":"A1","courseId":"C1","teacherId":"T1","sectionIds":["S1"],"blockPattern":[2]}]
}
```

IDs are non-empty, case-sensitive strings and must be unique within each array. A matching ID updates that record; a new ID adds it. Unspecified records and fields are preserved. New records require the fields marked required below. Rejecting an invalid import leaves all work unchanged. Existing timetable placements are kept and checked again after import; use Undo to reverse the import.

| Array | Required on new records | Optional fields |
|---|---|---|
| `sections` | `id`, `label` | `program`, `semester`, `strength`, `targetDays` |
| `teachers` | `id`, `name` | `role`, `maxWeeklyHours`, `maxDailyHours`, `availableWindows`, `hardUnavailable`, `typeUnavailable`, `soft` |
| `rooms` | `id`, `name`, `type`, `capacity` | `building`, `features`, `category`, `unavailable` |
| `courses` | `id`, `code`, `type`, `contactHours` | `title`, `creditHours`, `mode`, `requiredFeatures`, `roomLock`, `labCategory` |
| `assignments` | `id`, `courseId`, `teacherId`, `sectionIds` | `studentCount`, `roomLock`, `blockPattern`, `pinned`, `electiveGroup`, `notes` |

Text fields contain strings. Numeric fields (`semester`, `strength`, `targetDays`, caps, `capacity`, `contactHours`, `creditHours`, and `studentCount`) are positive whole numbers; `studentCount` may also be `null` to use the combined section strengths. `role` is `regular` or `visiting`. Room and course `type` is `lecture` or `lab`. Course `mode` is `physical` or `online`. Labs must have three contact hours and one three-hour block.

`features` and `requiredFeatures` are arrays of feature names. `roomLock` is an array of room IDs. Assignment `sectionIds` is a non-empty array of section IDs. Each assignment's `courseId` and `teacherId` must match IDs in the current dataset or this import. One teacher is explicitly assigned per allocation; the system does not automatically choose teachers. Use one assignment with multiple section IDs for a shared class. `blockPattern` is an array of positive whole numbers totaling the course's contact hours, such as `[2, 1]`; omit it or use `[]` for the automatic pattern. `pinned` is `null` or `{"day":"Mon","slot":0}` and fixes the first block. IDs in references must match exactly.

## Availability and preferences

A window is `{"day":"Mon","slots":[0,1],"reason":"optional text"}`. Days and integer slot IDs must exist in the current working week, shown in the import dialog. Windows always apply to the weekly timetable, not a calendar date.

- `teachers[].availableWindows`: when non-empty, the teacher can teach **only** in the listed periods across the whole week. An empty array means no whitelist restriction.
- `teachers[].hardUnavailable`: periods the teacher cannot teach, even inside an available window.
- `teachers[].typeUnavailable`: object with `lab` and/or `theory` window arrays, for restrictions specific to a class type.
- `teachers[].soft`: object with optional `avoidSlots`, `preferredSlots` window arrays, and `typeAvoid`, an object with `lab` and/or `theory` window arrays. These are preferences, not mandatory restrictions.
- `rooms[].unavailable`: mandatory room-closure windows.

A supplied window array replaces that particular existing array; omit it to preserve it or use `[]` to clear it. Supplying `typeUnavailable`, `soft.typeAvoid`, or `soft.typePrefer` replaces the whole corresponding type object. The remaining `soft` fields are retained on updates. Department-wide closures and working-week settings are edited in the Studio.

## Complete saved dataset

The semester menu can download the current dataset and timetable as a JSON object with `dataset` and `schedule`. Importing this saved format **replaces** the current dataset and timetable after preview, rather than merging. Backups containing version history are restored from the History page.
