# Orarium implementation checklist

Last updated 2026-12-03. Keep existing uncommitted user changes intact. Mark an item complete only after implementation and verification.

## Immediate next action

Commit, push and verify CI. Real department data and advisor acceptance are handled separately and are listed in [ACCEPTANCE_NOTES.md](ACCEPTANCE_NOTES.md).

## Approved default week (2026-12-03)

Monday–Friday, nine hourly periods from 8:30 AM to 5:30 PM, with four teaching days as a soft section preference.

## What is left

The unticked items below are the remaining work. Ticked items further down were verified on demo, seed or synthetic data only.

### Release

- [ ] Commit and push this work (needs the owner's decision: the working tree also holds earlier uncommitted changes; leave `ai resposne` out).
- [ ] Confirm CI passes after the push. CI does not install Playwright, so the 3 browser workflows are skipped there.

### Needs the department or advisor

- [ ] Confirm teacher caps, lab windows, blocked periods, lunch, distinct-day and last-period rules.
- [ ] Supply actual enrollment, room capacities, teaching allocations and teacher availability.
- [ ] Load the real dataset, clear all pre-flight findings and run several seeds.
- [ ] Advisor reviews a sample week and accepts it.

### Checks not yet done

- [ ] Open an exported workbook and import a user-made `.xlsx` in Microsoft Excel or LibreOffice (tested only with the project's own reader and writer).
- [ ] Try the Studio and print/PDF on the department's computer, browser and printer (tested only in headless Chrome/Chromium).

### Not built (optional; not to be implemented now)

- [ ] Spreadsheet import for courses, teachers, rooms and sections (only allocations and availability today).
- [ ] Section-specific events, co-teachers and course precedence.
- [ ] Building-clustering and student-preference scoring.


## Scope decision (2026-12-02)

React migration and GA-versus-SA comparative research are removed from the product scope. Preserve the existing frontend and production algorithms, including production simulated annealing. Archive research, experiments and benchmark-specific code under `extra/`; no new research experiments are required.

## Latest checkpoint (2026-12-03)

- Verified: 100 Python tests (including 3 browser workflows, none skipped), 5 archived `extra/` tests, 36 frontend checks, `ruff check orarium_engine tests examples`, and a `run_frontend.py` startup check. Nothing is committed yet.
- Added failure statuses and pre-flight proofs, locks in generation, minimal-change selective regeneration, repair through the Python engine, type-specific faculty availability and preferences, idle-time and campus-visit scoring, priority presets and quality measures, CSV/Excel import and Excel export, print/PDF, automatic saves, version comparison, backup/restore, and a room-closure editor.
- Pre-flight now checks that whole sessions pack into each day. This showed that the 26-section synthetic fixture is infeasible as stored (one teacher: 18 lab hours, at most 15 usable). The bundled seed (CSC/CSL 341 capacity) and `synthetic_timetable_dataset.clean.json` (BSCS 3A) are also infeasible as stored. No stored data was altered.
- The week shape was approved; conflicting 5 × 6 and five-day statements were corrected in all documents. Priority-control and quality-table fonts were tidied and `run_frontend.py` made executable.
- Department-scale measurements, the pre-ITC comparison and open policy questions are recorded in [ACCEPTANCE_NOTES.md](ACCEPTANCE_NOTES.md).

## Earlier checkpoint (2026-12-02)

Historical record. Its "pending" and "remaining" notes and test counts are superseded by the 2026-12-03 checkpoint and "What is left".

- Scope updated: retained the existing frontend, moved standalone research, comparative benchmarks, change/scale experiments, ITC/HSTT adapters and their tests under `extra/`, and removed their production CLI imports. Production simulated annealing remains in the solver. Production CLI and archived commands import successfully; no production source imports `extra/`.
- Added a Studio teaching-hours editor for working days, one-hour periods, approved three-period lab windows and explicit mandatory blocks. It rejects malformed windows and incompatible existing availability. Browser tested invalid lab-window feedback, saving a synthetic blocked window, payload conversion and an independently verified solve.
- Latest verification: 61 Python tests and 32 frontend checks passed.
- Added assignment CSV template and import with quoted-field parsing, required fields, duplicate IDs, attendance checks and relationship validation. Existing patterns are retained when updating an allocation without a new pattern. Browser verified a synthetic CSV upload and merge; Excel and faculty-availability import are still pending.
- Removed repair's unsafe full-re-solve fallback. A scope guard compares protected placement identities and values, and the complete candidate must pass Python verification before data or timetable changes are saved. Browser tested a room closure: one affected session moved, the other stayed fixed, and the result showed engine verification. Repair still refuses any timetable with explicit locks; failed-repair browser coverage remains pending.
- Added manual session editing with a whole-department Python verification endpoint, lock exclusion, a change preview and guarded save. Browser testing on the isolated example rejected and displayed a conflicting edit, then retried, previewed and saved a valid move while the other placement stayed unchanged. Fixed previously hidden modal errors and retry buttons. Multi-section, lab and locked-session manual-edit browser cases remain pending.
- Previous sessions implemented GA/SA research and recorded synthetic experiments. These are historical work to preserve under `extra/`, not product requirements.
- Latest backend suite: 61 tests passed; latest frontend suite: 31 checks passed.
- Added faculty lab-only mandatory unavailable days and preferred avoidance days in Studio, both schedulers, Python conversion, and independent verification; full and incremental scoring agree in regression tests. Browser verified saving and reopening both settings. Lab-specific time windows, theory-specific preferences and an end-to-end solve with these settings remain to verify or implement.
- Latest full test run: 57 Python tests and 29 frontend checks passed. Synthetic import now rejects missing session patterns and preserves explicit enrollment and room restrictions; inactive rooms are independently reported as such.
- The 26-section synthetic Studio fixture (52 allocations, 105 blocks) produced an independently verified schedule with zero hard violations in 8.03 seconds using seed 42 and an 8-second budget. A room restriction forced a single-block allocation to change; selective regeneration finished in 0.51 seconds with one changed placement, zero hard violations, all other placements including an explicit lock unchanged, and the original input unchanged. A separate test correctly rejected a scope that left an illegal block of the same allocation protected. This is synthetic data, not advisor acceptance.
- Fixed four-day soft preference in synthetic and Studio Python import paths, preserved allocation room restrictions and contact patterns in Studio conversion, rejected empty scheduled offerings, and corrected lunch preference conversion. Assignment editing preserves existing block patterns. Generation retains the previous timetable if a candidate is incomplete or invalid; API response coverage now checks block identities, and regeneration independently checks protected placements.
- After these changes: 53 Python tests and 28 frontend checks passed. Browser verification with a synthetic allocation selected a room in Studio, generated both required blocks in that room through the Python API, and previewed section regeneration with a lock; the preview passed and made no changes. Failure preservation and forced changes through the browser remain unverified.
- Browser verified with the built-in isolated example: Python generation placed both required blocks with zero reported conflicts; section and teacher scope selectors chose both matching blocks; a selected locked block survived a no-change regeneration; a named SQLite snapshot restored the dataset, schedule and lock after a server restart and browser reload. This small example does not establish department-scale correctness or prove a changed placement.
- The bundled seed's CSC 341 and CSL 341 shared assignments each have combined section strength 75; eligible rooms have placeholder capacities of 50, and its historical schedule places both in undersized rooms. Actual enrollment and resource capacities need confirmation; no capacity or enrollment was altered.
- Added allocation-specific eligible-room lists to Studio, normalization, Python payloads, solver domains and independent verifier, plus browser preview and validation. Course and allocation restrictions intersect; incompatible or unknown rooms are rejected. Browser checked editor feedback and saving; full browser-to-solver verification remains pending.
- Current automated results: 50 Python tests passed; 27 frontend checks passed.
- Existing unrelated uncommitted user changes must remain untouched; the working branch is `codex/university-studio-hardening`.
- Implementation checkpoint `024e588` pushed to origin; browser restart verification was completed afterward.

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
- [ ] Commit and push verified milestones while preserving unrelated user changes (see "What is left").
