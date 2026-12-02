# Limitations, pending requirements and future work

## Known limitations

| Area | Limitation |
|---|---|
| Acceptance | Verified on demo and synthetic data only |
| Deployment | One local user; no authentication or concurrent editing; one solve at a time |
| Pre-flight | Checks necessary conditions only; some impossible data is reported just as incomplete search |
| Optimality | Results are feasible and improved, not proven optimal; large instances often use the five-day fallback |
| Reproducibility | Results depend on seed, time limit and machine speed |
| Browser preview | A heuristic fallback; not authoritative and does not apply priority weights |
| Fixed times | Only the first block of an allocation can be pinned |
| Teaching | One teacher per allocation; no course precedence |
| Events | Blocked periods apply to everyone; no section-specific events |
| Buildings | Room changes are scored; travel between buildings is not |
| Students | Section preferred days are stored but not scored (`s10_student_pref`) |
| Import | Spreadsheets cover allocations and availability only |
| Duplication | The Studio-to-engine mapping is implemented in JavaScript and, for the command line, in Python |
| Server | The library returns schedules with violations marked in the report; callers must check |

## Pending from the department

| Question | Current behaviour |
|---|---|
| Are teacher weekly and daily caps mandatory? | Yes in the Studio |
| Which lab windows are approved? Which periods are closed? Is there a lunch rule? | Three default windows; nothing closed; lunch preference off |
| Must a course's sessions fall on different days? | Yes (can be switched off) |
| May theory use the last period? | Yes, with a penalty |
| Should periods read as 60 minutes? | The Studio default is 08:30–09:30 etc.; the demo and fixture list 55-minute classes |
| Are section-specific events, co-teachers or precedence needed? | Not supported |

Real acceptance also needs actual enrollment, room capacities, allocations and teacher availability, a clean pre-flight, runs on several seeds and the advisor's sign-off. See [ACCEPTANCE.md](ACCEPTANCE.md).

## Possible future work

Only if the department asks for it:

1. Spreadsheet import for courses, teachers, rooms and sections.
2. Section-specific events, co-teachers and precedence.
3. Building-movement and student-preference scoring.
4. Authentication and hosting, if several people must use it.
5. Splitting `frontend/app.js` and `context.py`, and generating the command-line conversion from one source.
