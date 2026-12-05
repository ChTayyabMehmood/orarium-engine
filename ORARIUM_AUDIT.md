# Orarium independent audit

**Pinned baseline:** [`3a2989a8a7d0fd7a6eac3d0777eb6a6e0ad9111f`](https://github.com/ChTayyabMehmood/orarium-engine/commit/3a2989a8a7d0fd7a6eac3d0777eb6a6e0ad9111f), branch `main` at capture.  
**Status:** Initial inspection batch, not a complete audit or a release sign-off. Application files, tests, configurations and existing documentation were not modified.

## Progress and evidence

- 134 tracked files inventoried; 20 fully inspected in this checkpoint (4303 physical lines); 6 third-party assets excluded. Fetching a file or executing a test is not counted as a full review.
- Isolated synthetic engine checks reproduced the engine findings below. Isolated Node checks reproduced the import and normalization findings. No institutional schedules or production records were changed. Existing automated suite is being run separately.
- Formal review of assignment evidence, operations, all screens and all workflows is still in progress. See the explicit checklist below.

## Confirmed findings

| ID | Severity | Location | Problem | Evidence | Impact | Recommendation | Status |
|---|---|---|---|---|---|---|---|
| OR-001 | High | `orarium_engine/regeneration.py:53–74,148–160,201–205` | Exact repair charges moves for a new block against an invented original, unlike the existing-move objective it reports. | Two one-slot blocks sharing resources fit two slots; the new block took slot 0, existing moved to slot 1 and minimality was reported. Independent verifier accepted the reverse placement with zero existing moves. | Avoidable changes can be certified minimal. | Count only baseline placements in the exact solver's move objective; regress the two-slot case. | Open |
| OR-002 | High | `orarium_engine/models.py:28–45`; `validation.py:15–30`; `verifier.py:129–143` | Canonical validation and verification allow different slot IDs with overlapping clock intervals. | A synthetic week with slots 08:30–09:45 and 09:30–10:30 accepted a shared teacher, section and room with zero verifier violations. | A verified schedule can contain simultaneous classes. | Validate ordered, non-overlapping clock intervals before constructing placements, and add a verifier regression. | Open |
| OR-003 | High | `orarium_engine/search.py:704–730`; `cli.py:50–66` | CLI solve saves a violating incumbent and reports success; verify does not give a failing process exit for violations. | With a normal three-slot day, two fixed classes and a hard no-gap rule, isolated CLI code reported `Solved test: hard=1`, called its writers (mocked), and returned normally. | Scripts can treat rejected schedules as final. This does not establish a Studio publish bypass. | Return a nonzero failure and reserve opted-in diagnostic output for infeasible incumbents. | Open |
| OR-004 | High | `frontend/js/model.mjs:137–165` | Alias lookup can supersede an exact ID during normalization. | An isolated Node fixture resolved explicit teacher ID T2 to the earlier T1 whose name was T2. | Fixed teacher assignments can silently shift on import or reload. | Resolve canonical IDs before aliases; report ambiguous matches. | Open |
| OR-005 | High | `frontend/js/workbook.mjs:18–21,84–92` | A permissible partial Courses workbook clears omitted room and equipment constraints. | An isolated Node fixture with only ID/code/type imported without problems, changing the allowlist from R1 to R1/R2 and clearing its equipment condition. | Later generation can place teaching in an unsuitable lab. | Preserve absent fields on updates, distinguish explicit clears, and preview removed restrictions. | Open |
| OR-006 | Medium | `orarium_engine/baseline.py:11–18`; `validation.py:115–118` | Baseline logic sorts block lengths instead of preserving valid canonical order. | A valid [1,2] theory split became two verifier DURATION_MISMATCH findings. | Correct existing timetables can be rejected or misread. | Preserve declared order and cover [1,2] in a baseline round-trip. | Open |
| OR-007 | Medium | `orarium_engine/context.py:143–146,676–681,1195–1198` | Full scoring counts split-day hard violations for unscheduled offerings ignored by the incremental scorer and verifier. | Same benign fixture produced full hard=2, incremental hard=0 and verifier hard=0. | A valid partial/scoped candidate can be misranked or ruled infeasible. | Align the evaluated offering set and add a parity test. | Open |
| OR-008 | Medium | `orarium_engine/search.py:561–598`; `context.py:128–131,308–312` | Preflight honors a section's active-day mask before search clears it for a soft-only policy. | With hard four-day disabled, a supplied Mon mask and a fixed Tue block returned proven infeasible even though the independent verifier accepted Tue. | An allowable schedule can be incorrectly ruled impossible. | Normalize active days for the selected policy before preflight. | Open |
| OR-009 | Medium | `orarium_engine/editing.py:16,86–106,184–214` | Legal-placement hints can treat unfinished siblings or improved hour coverage as new hard errors. | An empty schedule with one [2,1] split offered zero cells; adding the first block created an introduced coverage message even though it made progress. | Partial scheduling cannot always be repaired one block at a time. | Compare missing coverage monotonically and exclude unchanged sibling findings. | Open |
| OR-010 | Medium | `orarium_engine/validation.py:19–22`; `context.py:733–768,1144–1170`; `verifier.py:182–198` | Accepted noncontiguous slot IDs create phantom gaps. | With only declared slots 0 and 2, the verifier counted nonexistent slot 1 under a hard zero-gap cap. | Valid canonical inputs can fail without an explanation of numbering requirements. | Evaluate gaps from ordered declared slots or reject noncontiguous IDs clearly. | Open |
| OR-011 | High | `extra/research/make_assignment_report.py:117,185,214,224–225` | Report prose hardcodes experiment outcomes instead of deriving them from the supplied results. | Static inspection shows prose assertions for failed runs, scores and improvement percentages separate from data-driven tables. | A regenerated academic report can contradict its evidence. | Derive each statement from the same raw results and check consistency before submission. | Open |

## Risks and pending checks

- Historical comparison may render saved snapshots against the active grid. Verify in an isolated browser before calling the workflow complete.
- Assess dependency-free CI coverage, especially whether Chromium actually runs rather than skipping, and compare independently measured runs with tracked claims.
- Confirm real section strengths, eligible room/lab capacities, finalized allocations, passing-break treatment, visiting availability and coordinator policy. The pinned acceptance notes explicitly limit their measured evidence to synthetic or fictional inputs.

## Provisional readiness

| Question | Current judgment |
|---|---|
| Academic submission | Not cleared. Custom GA/SA work exists, but the supplied report generator can contradict measurements; verify raw paired runs, statistical summaries and handoff artifacts. |
| Engine reliability | Not cleared for unattended decisions. Exact repair's minimality and canonical clock-overlap handling have reproducible correctness failures. |
| Frontend | Not yet fully verified. Import and normalization integrity issues are confirmed. |
| Sir Haroon / real university use | Not ready for operational adoption. Suitable only for a supervised local prototype until high findings and real-data acceptance are addressed. |

## File-by-file checklist

| Tracked path | State |
|---|---|
| `.github/workflows/ci.yml` | Reviewed (21 lines) |
| `.gitignore` | Pending full inspection |
| `DESIGN.md` | Pending full inspection |
| `IMPLEMENTATION_CHECKLIST.md` | Pending full inspection |
| `LICENSE` | Pending full inspection |
| `PRODUCT_PLAN.md` | Pending full inspection |
| `README.md` | Reviewed (86 lines) |
| `docs/ACCEPTANCE.md` | Reviewed (60 lines) |
| `docs/API.md` | Pending full inspection |
| `docs/ARCHITECTURE.md` | Pending full inspection |
| `docs/ASSIGNMENT_3.md` | Pending full inspection |
| `docs/DATA.md` | Pending full inspection |
| `docs/JSON_IMPORT.md` | Pending full inspection |
| `docs/LIMITATIONS.md` | Reviewed (48 lines) |
| `docs/PRODUCT.md` | Pending full inspection |
| `docs/SCHEDULING.md` | Pending full inspection |
| `docs/SETUP.md` | Pending full inspection |
| `docs/TEACHER_WORKFLOW.md` | Pending full inspection |
| `docs/TESTING.md` | Reviewed (35 lines) |
| `docs/USER_GUIDE.md` | Pending full inspection |
| `examples/studio_dataset_to_problem.py` | Pending full inspection |
| `extra/README.md` | Pending full inspection |
| `extra/__init__.py` | Pending full inspection |
| `extra/adapters/__init__.py` | Pending full inspection |
| `extra/adapters/ccp_dataset_to_problem.py` | Pending full inspection |
| `extra/benchmarks/__init__.py` | Pending full inspection |
| `extra/benchmarks/comparison.py` | Pending full inspection |
| `extra/benchmarks/ctt_to_json.py` | Pending full inspection |
| `extra/benchmarks/hstt_xml_to_json.py` | Pending full inspection |
| `extra/benchmarks/scenarios.py` | Pending full inspection |
| `extra/datasets/assignment-3.json` | Pending full inspection |
| `extra/datasets/dataset.json` | Pending full inspection |
| `extra/datasets/dataset_1_constraints.json` | Pending full inspection |
| `extra/datasets/dataset_2_constraints.json` | Pending full inspection |
| `extra/docs/CHECKLIST_HISTORY.md` | Pending full inspection |
| `extra/docs/PRODUCT_ROADMAP.md` | Pending full inspection |
| `extra/research/README.md` | Pending full inspection |
| `extra/research/__init__.py` | Pending full inspection |
| `extra/research/algorithms.py` | Pending full inspection |
| `extra/research/assignment_benchmark.py` | Pending full inspection |
| `extra/research/assignment_charts.py` | Pending full inspection |
| `extra/research/assignment_dataset.mjs` | Pending full inspection |
| `extra/research/compare.py` | Pending full inspection |
| `extra/research/make_assignment_report.py` | Pending full inspection |
| `extra/research/record_assignment_demo.py` | Pending full inspection |
| `extra/research/results/synthetic-sweep-2026-12-02.json` | Pending full inspection |
| `extra/research/sweep.py` | Pending full inspection |
| `extra/tests/__init__.py` | Pending full inspection |
| `extra/tests/test_ccp_dataset.py` | Pending full inspection |
| `extra/tests/test_ctt.py` | Pending full inspection |
| `extra/tests/test_hstt.py` | Pending full inspection |
| `extra/tests/test_research.py` | Pending full inspection |
| `frontend/README.md` | Pending full inspection |
| `frontend/app.js` | Pending full inspection |
| `frontend/data/seed-schedule.json` | Pending full inspection |
| `frontend/data/seed.json` | Pending full inspection |
| `frontend/index.html` | Pending full inspection |
| `frontend/js/api.mjs` | Pending full inspection |
| `frontend/js/availability.mjs` | Pending full inspection |
| `frontend/js/csv.mjs` | Pending full inspection |
| `frontend/js/department-workbook.mjs` | Pending full inspection |
| `frontend/js/engine.mjs` | Pending full inspection |
| `frontend/js/exports.mjs` | Pending full inspection |
| `frontend/js/model.mjs` | Pending full inspection |
| `frontend/js/priorities.mjs` | Pending full inspection |
| `frontend/js/quality.mjs` | Pending full inspection |
| `frontend/js/quick-json.mjs` | Pending full inspection |
| `frontend/js/store.mjs` | Pending full inspection |
| `frontend/js/ui.mjs` | Pending full inspection |
| `frontend/js/views/availability.mjs` | Pending full inspection |
| `frontend/js/views/common.mjs` | Pending full inspection |
| `frontend/js/views/data.mjs` | Pending full inspection |
| `frontend/js/views/editing.mjs` | Pending full inspection |
| `frontend/js/views/faculty.mjs` | Pending full inspection |
| `frontend/js/views/forms.mjs` | Pending full inspection |
| `frontend/js/views/generate.mjs` | Pending full inspection |
| `frontend/js/views/history.mjs` | Pending full inspection |
| `frontend/js/views/home.mjs` | Pending full inspection |
| `frontend/js/views/import.mjs` | Pending full inspection |
| `frontend/js/views/publish.mjs` | Pending full inspection |
| `frontend/js/views/settings.mjs` | Pending full inspection |
| `frontend/js/views/timetable.mjs` | Pending full inspection |
| `frontend/js/views/week-grid.mjs` | Pending full inspection |
| `frontend/js/workbook.mjs` | Pending full inspection |
| `frontend/styles.css` | Pending full inspection |
| `frontend/tests/engine.test.mjs` | Pending full inspection |
| `frontend/tests/persistence.test.mjs` | Pending full inspection |
| `frontend/tests/quick-json.test.mjs` | Pending full inspection |
| `frontend/vendor/fonts/ibm-plex-mono-latin-400-normal.woff2` | Excluded: vendored asset |
| `frontend/vendor/fonts/ibm-plex-mono-latin-500-normal.woff2` | Excluded: vendored asset |
| `frontend/vendor/fonts/ibm-plex-mono-latin-600-normal.woff2` | Excluded: vendored asset |
| `frontend/vendor/fonts/manrope-latin-wght-normal.woff2` | Excluded: vendored asset |
| `frontend/vendor/phosphor/Phosphor.woff2` | Excluded: vendored asset |
| `frontend/vendor/phosphor/style.css` | Excluded: vendored asset |
| `orarium_engine/__init__.py` | Reviewed (39 lines) |
| `orarium_engine/__main__.py` | Reviewed (4 lines) |
| `orarium_engine/baseline.py` | Reviewed (34 lines) |
| `orarium_engine/cli.py` | Reviewed (192 lines) |
| `orarium_engine/context.py` | Reviewed (1352 lines) |
| `orarium_engine/diagnostics.py` | Reviewed (203 lines) |
| `orarium_engine/editing.py` | Reviewed (216 lines) |
| `orarium_engine/history.py` | Pending full inspection |
| `orarium_engine/metrics.py` | Reviewed (139 lines) |
| `orarium_engine/models.py` | Reviewed (310 lines) |
| `orarium_engine/patterns.py` | Reviewed (167 lines) |
| `orarium_engine/regeneration.py` | Reviewed (205 lines) |
| `orarium_engine/search.py` | Reviewed (730 lines) |
| `orarium_engine/studio_dataset.py` | Pending full inspection |
| `orarium_engine/studio_server.py` | Pending full inspection |
| `orarium_engine/synthetic.py` | Reviewed (107 lines) |
| `orarium_engine/validation.py` | Reviewed (129 lines) |
| `orarium_engine/verifier.py` | Reviewed (226 lines) |
| `orarium_engine/xlsx.py` | Pending full inspection |
| `pyproject.toml` | Pending full inspection |
| `run_frontend.py` | Pending full inspection |
| `tests/__init__.py` | Pending full inspection |
| `tests/conftest.py` | Pending full inspection |
| `tests/factories.py` | Pending full inspection |
| `tests/fixtures/studio-26-sections.json` | Pending full inspection |
| `tests/fixtures/synthetic-18-sections.json` | Pending full inspection |
| `tests/test_allocation_integrity.py` | Pending full inspection |
| `tests/test_browser.py` | Pending full inspection |
| `tests/test_editing.py` | Pending full inspection |
| `tests/test_engine.py` | Pending full inspection |
| `tests/test_history.py` | Pending full inspection |
| `tests/test_incremental.py` | Pending full inspection |
| `tests/test_launcher.py` | Pending full inspection |
| `tests/test_parity.py` | Pending full inspection |
| `tests/test_regeneration.py` | Pending full inspection |
| `tests/test_studio_dataset.py` | Pending full inspection |
| `tests/test_studio_server.py` | Pending full inspection |
| `tests/test_university_rules.py` | Pending full inspection |
| `tests/test_verifier_rules.py` | Pending full inspection |
| `tests/test_workflows.py` | Pending full inspection |
