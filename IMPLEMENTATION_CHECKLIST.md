# Orarium implementation checklist

Last updated 2026-12-02. Keep existing uncommitted user changes intact. Mark an item complete only after implementation and verification.

## Immediate next action

Continue the Studio migration and advisor workflows: implement validated manual edits and strict failure-preserving browser tests, editable grid and lab windows, bulk import/export and persistence improvements. Continue research with substantive budgets, scaling, sensitivity and error analysis. Perform dependency analysis before isolating benchmark code.

## Latest checkpoint (2026-12-02)

- Added assignment CSV template and import with quoted-field parsing, required fields, duplicate IDs, attendance checks and relationship validation. Existing patterns are retained when updating an allocation without a new pattern. Browser verified a synthetic CSV upload and merge; Excel and faculty-availability import are still pending.
- Removed repair's unsafe full-re-solve fallback. A scope guard compares protected placement identities and values, and the complete candidate must pass Python verification before data or timetable changes are saved. Browser tested a room closure: one affected session moved, the other stayed fixed, and the result showed engine verification. Repair still refuses any timetable with explicit locks; failed-repair browser coverage remains pending.
- Added manual session editing with a whole-department Python verification endpoint, lock exclusion, a change preview and guarded save. Browser testing on the isolated example rejected and displayed a conflicting edit, then retried, previewed and saved a valid move while the other placement stayed unchanged. Fixed previously hidden modal errors and retry buttons. Multi-section, lab and locked-session manual-edit browser cases remain pending.
- Added separate seeded GA and simulated annealing research runners with a shared production objective, independent verification, convergence records, runtime, JSON export and mean/sample standard deviation. A 10-seed smoke experiment on the 26-section synthetic fixture produced ten verified feasible runs per method at 20 evaluations each; details and limits are in `research/README.md`. This is not a substantive comparison or completed scalability/sensitivity study.
- A further 10-seed 500-evaluation comparison and 100-evaluation sweeps at 6, 13 and 26 sections and mutation rates 0, 0.08 and 0.3 are documented with actual results in `research/`. Results show no mutation-rate effect at this budget and no improvement in best scores on the 26-section fixture; broader datasets and investigation of search quality remain pending.
- A follow-up GA population seeded near the constructive solution changed the 500-evaluation best score on only one of ten seeds; the measured result and baseline version are recorded in `research/README.md`. More diverse data and budgets remain necessary.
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

- [ ] Compare pre-ITC departmental behavior with current code and recover proven behavior without reverting useful fixes.
- [ ] Verify finalized course, teacher, section and workload allocations are preserved end to end.
- [ ] Configure working days, nine one-hour periods and approved exceptions through Studio without inventing breaks.
- [ ] Verify configurable theory patterns, contact hours and both chronological orders.
- [ ] Verify three-hour labs, editable approved windows and all resource restrictions including offering-specific restrictions.
- [ ] Verify capacity, mandatory availability, room and section overlaps, global and resource blocks, complete contact hours and independent verification.
- [ ] Verify the soft four-day target and five-day fallback at realistic department scale.
- [ ] Implement and verify faculty preferences, including course-type-specific availability/preferences, idle time and campus visits.
- [ ] Implement advisor-adjustable meaningful optimization priorities and quality metrics.
- [ ] Improve pre-flight diagnostics and distinguish invalid input, timeout, incomplete result and proven infeasibility.

## Schedule workflows

- [ ] Support selection by one or more sections, teachers or sessions with affected-scope preview.
- [ ] Enforce locks and preserve every out-of-scope placement in generation, manual edits and repair.
- [ ] Minimize changed placements, independently verify the complete result, and preserve the original on failure.
- [ ] Implement validated manual edits and change previews.
- [ ] Test successful and impossible selective regeneration with locked and shared sessions.
- [ ] Add durable semester management, automatic persistence, version comparison, backup and restore.
- [ ] Verify saved versions and restore through the browser and across server restarts.

## Studio and data

- [ ] Migrate Studio to React while retaining existing visual identity, forms, utilities and behavior.
- [ ] Provide editable faculty availability, resource restrictions, policies and lab windows.
- [ ] Add meaningful progress, validation, loading, error and empty states.
- [ ] Complete Excel/CSV teaching allocation and availability import with templates and diagnostics.
- [ ] Complete Excel timetable export and reliable print/PDF workflows.
- [ ] Verify dataset compatibility, reject lost allocations, and preserve actual attendance and contact hours.

## Research and cleanup

- [ ] Analyze dependencies and move meaningful ITC, HSTT and other out-of-scope functionality into `extra/` without production dependencies.
- [ ] Implement separate custom GA and retain standalone SA with shared model, constraints and feasibility handling.
- [ ] Add reproducible convergence, runtime, hard/soft metrics, comparisons, scaling, sensitivity, ten-seed statistics and export.
- [ ] Update active documentation and startup instructions.

## Final verification

- [ ] Run complete backend, frontend and integration suites and frontend build.
- [ ] Exercise the complete advisor workflow in a browser, including version restore and strict regeneration.
- [ ] Run realistic department-scale generation and report measured results and constraints.
- [ ] Record unconfirmed university policies and actual-data acceptance requirements.
- [ ] Commit and push verified milestones while preserving unrelated user changes.
