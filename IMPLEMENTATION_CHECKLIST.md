# Orarium implementation checklist

Last updated 2026-12-03. Mark an item complete only after implementation and verification. Ticked items were verified on demo, seed or synthetic data only.

New to the project? Start with [README.md](README.md). Earlier checkpoints are archived in [extra/docs/CHECKLIST_HISTORY.md](extra/docs/CHECKLIST_HISTORY.md).

## Faculty workflow update

- [x] Add permanent or visiting faculty with individual weekly, daily and consecutive limits.
- [x] Set exact availability, morning preferences and late-period avoidance, including theory-only and lab-only rules.
- [x] Show faculty timetable, workload, teacher-only export and a local request inbox.
- [x] Review session and availability requests before changing the timetable, with scoped repair when required.
- [x] Preserve locked and unaffected classes in repair and provide a first-valid generation mode.

## Approved decisions

- Default week: Monday–Friday, nine hourly periods from 8:30 AM to 5:30 PM; four teaching days are a soft section preference.
- Keep the technology stack and production search algorithms, including simulated annealing. No React migration and no GA-versus-SA research; archived work stays under `extra/`.
- Product overhaul ([PRODUCT_PLAN.md](PRODUCT_PLAN.md)): one departmental coordinator; English only; remove the browser scheduler.
- Days with four or fewer teaching hours should start early for student sections, more strongly for one or two hours. Four-day weeks take priority over early starts.
- Invalid timetables may be edited to correct them but never published. Institutional policies stay configurable.

## What is left

### Needs the department or advisor

- [ ] Confirm teacher caps, lab windows, blocked periods, lunch, distinct-day and last-period rules.
- [ ] Supply actual enrollment, room capacities, teaching allocations and teacher availability.
- [ ] Load the real dataset, clear all pre-flight findings and run several seeds.
- [ ] Advisor reviews a sample week and accepts it.

### Checks not yet done

- [ ] Open an exported workbook and import a user-made `.xlsx` in Microsoft Excel or LibreOffice.
- [ ] Try the Studio and print/PDF on the department's computer, browser and printer.
- [ ] Match the export layout to departmental samples when supplied.
- [ ] Time a first-time coordinator on the tasks in [PRODUCT_PLAN.md](PRODUCT_PLAN.md#how-we-will-know-it-worked).

### Optional, deliberately not built

See [docs/LIMITATIONS.md](docs/LIMITATIONS.md#possible-future-work).

## Product overhaul

### Engine and server
- [x] Early-start preference for short section days, never worth an extra teaching day.
- [x] One set of default weights for Studio and engine.
- [x] Preferred teaching periods for teachers.
- [x] Server explains problems, marks affected classes and lists where a class can move.
- [x] Corrective editing of invalid timetables; place new classes without moving the rest.
- [x] Publishing only after independent verification.
- [x] Readable Excel layout.

### Studio
- [x] Remove the browser scheduler and developer settings; split the code into modules.
- [x] New navigation: Home, Data, Availability, Timetable, History, Settings.
- [x] Availability painting for teachers, rooms and department closures, with a department view.
- [x] Data tables with inline and bulk editing; one Excel workbook import and export.
- [x] Click a class to lock, move, change room or rearrange; multi-select; teacher absent or room closed; undo.
- [x] Generation panel with automatic checks, presets, progress and option comparison.
- [x] Quality report with affected sections, teachers and rooms.
- [x] History page with publish, compare, restore, backup and new semester.
- [x] Export and print by section, teacher, room and department.
- [x] Fictional demo data that generates successfully.

### Verification and handover
- [x] Python, frontend and browser tests cover the new workflows.
- [x] Documentation matches the new application.
- [x] CI passes on the pushed work.

The checklist sections below record earlier milestones; browser-preview and screen names in them describe the previous interface.

## Departmental model and optimizer

- [x] Compare pre-ITC departmental behavior with current code and recover proven behavior without reverting useful fixes.
- [x] Verify finalized course, teacher, section and workload allocations are preserved end to end.
- [x] Configure working days, nine one-hour periods and approved exceptions through Studio without inventing breaks.
- [x] Verify configurable theory patterns, contact hours and both chronological orders.
- [x] Verify three-hour labs, editable approved windows and all resource restrictions including offering-specific restrictions.
- [x] Verify capacity, mandatory availability, room and section overlaps, global and resource blocks, complete contact hours and independent verification.
- [x] Verify the soft four-day target and five-day fallback at realistic department scale.
- [x] Implement and verify faculty preferences, including course-type-specific availability/preferences, idle time and campus visits.
- [x] Implement advisor-adjustable meaningful optimization priorities and quality metrics.
- [x] Improve pre-flight diagnostics and distinguish invalid input, timeout, incomplete result and proven infeasibility.

## Schedule workflows

- [x] Support selection by one or more sections, teachers or sessions with affected-scope preview.
- [x] Enforce locks and preserve every out-of-scope placement in generation, manual edits and repair.
- [x] Minimize changed placements, independently verify the complete result, and preserve the original on failure.
- [x] Implement validated manual edits and change previews.
- [x] Test successful and impossible selective regeneration with locked and shared sessions.
- [x] Add durable semester management, automatic persistence, version comparison, backup and restore.
- [x] Verify saved versions and restore through the browser and across server restarts.

## Studio and data

- [x] Retain and improve the existing Studio without a frontend rewrite.
- [x] Provide editable faculty availability, resource restrictions, policies and lab windows.
- [x] Add meaningful progress, validation, loading, error and empty states.
- [x] Complete Excel/CSV teaching allocation and availability import with templates and diagnostics.
- [x] Complete Excel timetable export and reliable print/PDF workflows.
- [x] Verify dataset compatibility, reject lost allocations, and preserve actual attendance and contact hours.

## Out-of-scope code and documentation

- [x] Move assignment research, experiments, ITC/HSTT adapters and benchmark-specific functionality into `extra/`, preserving production algorithms and eliminating production dependencies on `extra/`.
- [x] Update active documentation and startup instructions.

## Final verification

- [x] Run complete backend, frontend and integration suites and verify the existing frontend starts correctly.
- [x] Exercise the complete advisor workflow in a browser, including version restore and strict regeneration.
- [x] Run realistic department-scale generation and report measured results and constraints.
- [x] Record unconfirmed university policies and actual-data acceptance requirements.
- [x] Commit and push verified milestones while preserving unrelated user changes.

## Developer handover

- [x] Separate production files from legacy, experimental and research material under `extra/`.
- [x] Remove unused browser repair code, other unused functions and build-phase comment banners.
- [x] Write architecture, setup, data, scheduling, API, user, testing and limitation documents.
- [x] Fix the command-line converter (room closures crashed it; teacher daily and section limits differed from the Studio).
- [x] CI passes on the pushed handover, including the browser workflows (102 Python tests, 36 frontend checks).
- [x] Fix dialogs ignoring input that arrived before their first frame (found by CI, reproduced and covered by a test).
