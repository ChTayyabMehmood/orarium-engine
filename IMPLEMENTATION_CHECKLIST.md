# Orarium implementation checklist

Last updated 2026-12-02. Keep existing uncommitted user changes intact. Mark an item complete only after implementation and verification.

## Immediate next action

Verify the new section and teacher scope selector with a feasible isolated dataset in the browser, then test locks, protected placements and failed regeneration at department scale. The bundled demo currently has two room-capacity findings.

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
