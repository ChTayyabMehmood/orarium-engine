# Limitations, pending requirements and future work

## Known limitations

| Area | Limitation |
|---|---|
| Acceptance | One real official Fall 2026 workbook was converted and improved in a before/after study; no signed departmental acceptance yet |
| Deployment | One local coordinator; no accounts or concurrent editing; one solve at a time. The cloud adapter is implemented and tested locally, but no public Vercel deployment has been performed |
| Cloud measurement | Vercel resource figures are simulated with the cloud profile (one CP-SAT worker, 240 s cap); peak RSS and bundle size must be confirmed in a real deployment |
| Cloud bundle | The function includes OR-Tools, NumPy and pandas (~230 MB estimated). The 500 MB standard limit is comfortable today; a future dependency could require Large Functions |
| Cloud backups | Vercel's 4.5 MB request limit bounds backup *restore* in the cloud to files that fit the 4 MB application limit; export drops automatic snapshots first and marks the result `truncated`. Large histories need the CLI against Neon |
| Cloud filesystem | The serverless filesystem is ephemeral; only SQLite local runs use files. Vercel always uses PostgreSQL |
| Teaching | Teachers are not assigned automatically: allocations are input. One teacher per allocation; no course precedence |
| Pre-flight | Checks necessary conditions only; some impossible data is reported just as incomplete search |
| Optimality | The custom engine and hybrid results are feasible and improved, not proven optimal. Only `cpsat` mode (and the CP-SAT step of `hybrid`) can prove optimality, and only for the modelled objective; the report says `optimal` only then. Large instances often use a fifth day |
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
| CP-SAT | Optional (`solver` extra). The complete optimizer models every mandatory rule plus every soft term except `s6_teacher_balance` (integer teacher-day balance, reported as unmodelled and left to the custom engine). It is selected only in `hybrid`/`cpsat` modes. At department scale the model build can take several seconds and a first solution 10–20 s; a custom-search reserve is kept so a CP-SAT timeout cannot starve the fallback, and the 20 s floor still applies in hybrid. A *proven infeasible* report requires a pre-flight proof or an optimal maximum-coverage model below full coverage. Without OR-Tools only `custom` mode runs, and a CP-SAT-only request returns `solver_unavailable` |
| Engine modes | The two Settings toggles select Hybrid, CP-SAT-only or Custom-only; both off is refused. The mode is stored in the browser and in `solver-settings.json`, and travels in backups |
| Partial drafts | When the whole week cannot be scheduled, the engine returns a conflict-free incomplete draft with per-block explanations. Its coverage is only proven optimal when the report says so; otherwise it is the best found within the budget, and the week may still be completable with more time or data changes. |

## Independent audit

The remote `audit/independent-review` branch carries `ORARIUM_AUDIT.md`, an
independent review of this codebase. Its confirmed findings were used to
tighten data integrity, scripting safety and the Studio workflows: overlapping
or non-consecutive slot clocks are rejected, exact IDs win over aliases, partial
imports and workbook updates preserve restrictions, deleting the last allowed
room is refused, the CLI verifies before export and exits non-zero otherwise,
backups keep published status, workbooks over 50 sheets are refused, historical
weeks render with their archived grid and labels, Studio and CLI priority
weights agree, Generate stages speed/priorities until a timetable is accepted,
edit hints no longer report unfinished blocks as new conflicts, malformed saved
timetables are dropped instead of breaking startup, and the assignment report
derives its numbers from the evidence files. The hybrid benchmark can retain
every per-seed schedule and verifier finding (`--keep-raw`) and always records
the commit, host, dataset/problem SHA-256 and budgets. The audit table's own
status column predates these fixes; re-check a row against the current commit
before treating it as open.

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
