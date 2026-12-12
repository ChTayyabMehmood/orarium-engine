# Limitations, pending requirements and future work

## Known limitations

| Area | Limitation |
|---|---|
| Acceptance | Verified on fictional and synthetic data only |
| Deployment | One local coordinator; no accounts or concurrent editing; one solve at a time |
| Teaching | Teachers are not assigned automatically: allocations are input. One teacher per allocation; no course precedence |
| Pre-flight | Checks necessary conditions only; some impossible data is reported just as incomplete search |
| Optimality | Results are feasible and improved, not proven optimal; large instances often use a fifth day |
| Early starts | A preference; shared teachers and rooms can force late short days |
| Reproducibility | Results depend on seed, time limit and machine speed |
| Find another time | Only classes sharing the teacher or a section may shift to make room |
| Fixed times | Only the first block of an allocation can be pinned |
| Events | Closed periods apply to everyone; no section-specific events |
| Buildings | Room changes are scored; travel between buildings is not |
| Periods | The Studio edits one-hour back-to-back periods; other timings are kept from imported data but cannot be edited there |
| Workbook | Room and department closures are painted in the Studio, not imported |
| Phone | Reading only; editing is designed for a laptop or desktop |
| Language | English only |
| Duplication | The Studio-to-engine mapping is implemented in JavaScript and, for the command line, in Python |
| Server | The library returns schedules with violations marked in the report; callers must check |
| CP-SAT | Optional (`solver` extra) and used for feasibility only; it optimises no soft objective. It is skipped for the hard gap-cap policy (not modelled), and its infeasibility proof is only trusted with the soft four-day policy. Without OR-Tools the engine is custom-only. |
| Partial drafts | When the whole week cannot be scheduled, the engine returns a conflict-free incomplete draft with per-block explanations. Its coverage is only proven optimal when the report says so; otherwise it is the best found within the budget, and the week may still be completable with more time or data changes. |

## Independent audit

The remote `audit/independent-review` branch carries `ORARIUM_AUDIT.md`, an
independent review of this codebase. Its confirmed findings were used to
tighten data integrity and scripting safety: overlapping or non-consecutive
slot clocks are now rejected, exact IDs win over aliases, partial imports and
workbook updates preserve restrictions, deleting the last allowed room is
refused, the CLI exits non-zero for rejected schedules, backups keep published
status, workbooks over 50 sheets are refused, and the assignment report derives
its numbers from the evidence files.

The audit's scheduling-engine findings were **intentionally left open** until
after submission, as were the lower-severity items (historical grids rendered
with the active dataset's labels, Studio-to-engine priority parity, edit-hint
noise on unfinished blocks, and dialog/settings staging). See `ORARIUM_AUDIT.md`
for reproductions and the fix order.

## Pending from the department

| Question | Current behaviour |
|---|---|
| Are teacher weekly and daily caps mandatory? | Yes (switchable) |
| Which lab windows are approved? Which periods are closed? Is there a lunch rule? | Three default windows; nothing closed; lunch preference off |
| Must a course's sessions fall on different days? | Yes (switchable) |
| May theory use the last period? | Yes, with a penalty (switchable) |
| Should periods read as 60 minutes? | Yes, 08:30–09:30 etc. |
| What layout must the exported timetable follow? | A general readable layout until samples are supplied |
| Are section-specific events, co-teachers or precedence needed? | Not supported |

Real acceptance also needs actual enrollment, room capacities, allocations and teacher availability, a clean pre-flight, runs on several seeds and the advisor's sign-off. See [ACCEPTANCE.md](ACCEPTANCE.md).

## Possible future work

Only if the department asks for it:

1. Export layouts that match departmental samples.
2. Automatic assignment of teachers to courses.
3. Section-specific events, co-teachers and precedence.
4. Building-movement scoring.
5. Accounts and hosting, if several people must use it.
6. Splitting `context.py`, and generating the command-line conversion from one source.
