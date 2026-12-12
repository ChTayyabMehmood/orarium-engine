# Orarium independent audit

**Pinned baseline:** [`3a2989a8a7d0fd7a6eac3d0777eb6a6e0ad9111f`](https://github.com/ChTayyabMehmood/orarium-engine/commit/3a2989a8a7d0fd7a6eac3d0777eb6a6e0ad9111f), branch `main` at capture.  
**Status:** Source inspection complete for the inventoried hand-written files; runtime coverage and submission evidence are stated separately. This is not a release sign-off. Application files, tests, configurations and existing documentation were not modified.

## Progress and evidence

- 134 tracked files inventoried; 120 fully inspected (17,236 physical lines, including the tracked experiment summary); six vendored assets and eight data files/fixtures excluded from line-review totals. The Assignment 3 fixture was parsed for compliance counts, not treated as code.
- Pinned source was materialized in a disposable workspace, checked against Git blob hashes, and run without changing the repository files. Isolated **119 Python non-browser tests passed**; all three Node scripts passed (20 engine checks plus autosave and Quick JSON scripts). The Chromium workflow result is stated below. Running existing tests does not certify every feature.
- Targeted benign checks: teacher absence and room closure each repaired one affected block with no changes to locked/unselected sessions; both correctly refused when only an unaffected class was selected. A shared 75-person allocation with only a 74-seat eligible room was proven infeasible. These are synthetic checks, not departmental acceptance.
- Linux x86_64 audit environment (AMD EPYC 9V74 host): Python 3.12.16, Node 24.22.3. Chromium version 158.0.8127.0. No advisor input, real classroom inventory, or production schedule was used.

## Confirmed findings

| ID | Severity | Location | Problem | Evidence | Impact | Recommendation | Status |
|---|---|---|---|---|---|---|---|
| OR-001 | High | `orarium_engine/regeneration.py:53–74,148–160,201–205` | Exact repair charges moves for a new block against an invented original, unlike the existing-move objective it reports. | Two one-slot blocks sharing resources fit two slots; the new block took slot 0, existing moved to slot 1 and minimality was reported. Independent verifier accepted the reverse placement with zero existing moves. | Avoidable changes can be certified minimal. | Count only baseline placements in the exact solver's move objective; regress the two-slot case. | Open |
| OR-002 | High | `orarium_engine/models.py:28–45`; `validation.py:15–30`; `verifier.py:129–143` | Canonical validation and verification allow different slot IDs with overlapping clock intervals. | A synthetic week with slots 08:30–09:45 and 09:30–10:30 accepted a shared teacher, section and room with zero verifier violations. | A verified schedule can contain simultaneous classes. | Validate ordered, non-overlapping clock intervals before constructing placements, and add a verifier regression. | Open |
| OR-003 | High | `orarium_engine/search.py:704–730`; `cli.py:50–66` | CLI solve saves a violating incumbent and reports success; verify does not give a failing process exit for violations. | With a normal three-slot day, two fixed classes and a hard no-gap rule, isolated CLI code reported `Solved test: hard=1`, called its writers (mocked), and returned normally. | Scripts can treat rejected schedules as final. This does not establish a Studio publish bypass. | Return a nonzero failure and reserve opted-in diagnostic output for infeasible incumbents. | Open |
| OR-004 | High | `frontend/js/model.mjs:137–165` | Alias lookup can supersede an exact ID during normalization. | An isolated Node fixture resolved explicit teacher ID T2 to the earlier T1 whose name was T2. | Fixed teacher assignments can silently shift on import or reload. | Resolve canonical IDs before aliases; report ambiguous matches. | Open |
| OR-005 | High | `frontend/js/workbook.mjs:14–21,84–92,134–145; frontend/js/csv.mjs:71–88` | Partial Courses and Allocations workbooks clear omitted room/equipment constraints and explicit headcounts. | An isolated Node fixture with only ID/code/type imported without problems, broadening R1 to R1/R2 and clearing equipment. A separate allowed partial allocation update changed a 45-person explicit headcount to inferred headcount and removed its room lock. | Later generation can place teaching in an unsuitable lab. | Preserve absent fields on updates, distinguish explicit clears, and preview removed restrictions. | Open |
| OR-006 | Medium | `orarium_engine/baseline.py:11–18`; `validation.py:115–118` | Baseline logic sorts block lengths instead of preserving valid canonical order. | A valid [1,2] theory split became two verifier DURATION_MISMATCH findings. | Correct existing timetables can be rejected or misread. | Preserve declared order and cover [1,2] in a baseline round-trip. | Open |
| OR-007 | Medium | `orarium_engine/context.py:143–146,676–681,1195–1198` | Full scoring counts split-day hard violations for unscheduled offerings ignored by the incremental scorer and verifier. | Same benign fixture produced full hard=2, incremental hard=0 and verifier hard=0. | A valid partial/scoped candidate can be misranked or ruled infeasible. | Align the evaluated offering set and add a parity test. | Open |
| OR-008 | High | `orarium_engine/search.py:561–598`; `context.py:128–131,308–312` | Preflight honors a section's active-day mask before search clears it for a soft-only policy. | With hard four-day disabled, a supplied Mon mask and a fixed Tue block returned proven infeasible even though the independent verifier accepted Tue. | An allowable schedule can be incorrectly ruled impossible. | Normalize active days for the selected policy before preflight. | Open |
| OR-009 | Medium | `orarium_engine/editing.py:16,86–106,184–214` | Legal-placement hints can treat unfinished siblings or improved hour coverage as new hard errors. | An empty schedule with one [2,1] split offered zero cells; adding the first block created an introduced coverage message even though it made progress. | Partial scheduling cannot always be repaired one block at a time. | Compare missing coverage monotonically and exclude unchanged sibling findings. | Open |
| OR-010 | Medium | `orarium_engine/validation.py:19–22`; `context.py:733–768,1144–1170`; `verifier.py:182–198` | Accepted noncontiguous slot IDs create phantom gaps. | With only declared slots 0 and 2, the verifier counted nonexistent slot 1 under a hard zero-gap cap. | Valid canonical inputs can fail without an explanation of numbering requirements. | Evaluate gaps from ordered declared slots or reject noncontiguous IDs clearly. | Open |
| OR-011 | High | `extra/research/make_assignment_report.py:117,185,214,224–225` | Report prose hardcodes experiment outcomes instead of deriving them from the supplied results. | The independently reproduced baseline soft cost was 17,078 versus hard-coded 17,197. Perturbed-run improvements were 10.65% (SA) and 0.20% (GA), versus hard-coded 9.8% and 0.15%. | A regenerated academic report can contradict its evidence. | Derive each statement from the same raw results and check consistency before submission. | Open |

| OR-012 | High | `frontend/js/store.mjs:119–122`; `views/data.mjs:132–136`; `js/engine.mjs:58–69` | Deleting the last allowed room silently removes the hard room restriction. | Node fixture changed allowed candidates from R1 to R2 after removing R1. Separate feature/category constraints were not altered. | An explicit specialized-room restriction becomes unrestricted. | Block deletion or require operator to explicitly resolve each dependent restriction. | Open |
| OR-013 | Medium | `frontend/js/views/history.mjs:57–70`; `week-grid.mjs:27–48`; `common.mjs:8–17` | Historical week rendering uses the active dataset. | Node showed the archived Monday class with active teacher/course names and 09:00 instead of its 08:30; switching active grid to Tue-only hid the class. | Historical comparison can misrepresent what was published. | Render each archived grid and labels using its own data or explicitly reconcile clocks. | Open |
| OR-014 | Medium | `frontend/js/views/import.mjs:70–76,122–132`; `store.mjs:89–93,145–161`; `model.mjs:378–380` | Schedule JSON shape is not validated before save. | The benign malformed shape `sessions: {}` passes the import shape check; actual reconciliation throws because it expects an array. Persistence/reload impact is source-traced. | A malformed local import can interrupt Studio startup. | Validate the full payload before persistence; recover gracefully on load. | Open |
| OR-015 | Medium | `frontend/js/views/generate.mjs:69–79,97–105` | Generate saves settings and priorities before candidate acceptance. | Code changes the working values before solving; failure/discard does not roll them back. | A retry can use weights the operator did not intend to keep. | Stage controls with the candidate, or explicitly label settings as persistent. | Open |
| OR-016 | Medium | `frontend/js/model.mjs:169–175`; `views/settings.mjs:167–168` | An explicitly empty lab-window list reloads as three defaults. | Node round-trip confirmed `[]` became three windows. | Saved policy can drift from explicit configuration. | Distinguish missing legacy values from an explicit empty list. | Open |
| OR-017 | Medium | `orarium_engine/history.py:84–89,113–123` | Backup deduplication ignores whether a version is published. | SQLite in-memory round-trip exported one manual and one published entry with identical timestamp/name/payload and restored only the manual entry. | A backup can lose published status. | Include kind or immutable identity in deduplication and test idempotent restores. | Open |
| OR-018 | Medium | `orarium_engine/xlsx.py:216–234` | Workbook reader silently truncates beyond 50 sheets. | In-memory 51-sheet XLSX read returned only sheets 1–50 without a diagnostic. | An operator may assume trailing departments/sheets were reviewed. | Reject or prominently report incomplete import. | Open |
| OR-019 | Medium | `orarium_engine/studio_dataset.py:159–181`; `frontend/js/engine.mjs:8–14,72–74` | Python conversion omits Studio priority weights. | Same seed with Early Start Off compiled to weight 0 in JS and 6 in Python. | CLI scoring does not faithfully reproduce a saved Studio run. | Align the mappings and regression-test parity with non-default priorities. | Open |
| OR-020 | Medium | `.github/workflows/ci.yml:12–18`; `tests/test_browser.py:20,80–86`; `docs/TESTING.md:31` | CI does not guarantee the browser workflows really run. | The workflow installs Playwright but doesn't provision a browser or make browser skips fail; a runner with Chrome can still run them. | A green run is not proof of browser coverage. | Install and verify a known browser in CI, and make missing browser fail CI. | Open |
| OR-021 | Low | `frontend/js/views/history.mjs:91–95` | Restore backup is a nonfocusable label for a hidden input. | Source inspection shows no keyboard entry point for this control; the existing test targets the hidden input directly. | Keyboard-only operators can miss restore. | Use a native keyboard-operable button or reachable file picker. | Open |
| OR-022 | Low | `docs/DATA.md:86–90`; `frontend/js/views/import.mjs:147–217` | Data guide describes JSON-only import despite two Excel import workflows. | Active Studio presents University Workbook and Studio Records spreadsheets. | Setup guidance can send users down the wrong path. | Update guide after fixing import integrity and distinguish formats. | Open |
| OR-023 | Medium | `extra/research/assignment_benchmark.py:42–55,95–104` | Raw per-seed placements/finding lists are removed from the default report, and the baseline depends on a wall-clock budget. | Final schedules and individual violations are dropped before output; two measured baseline soft costs differ across runs. | An examiner cannot verify per-seed schedules from the summary alone. | Deliver saved outputs with exact commit, host, data hash and options. | Open |

## Risks and pending checks

- Investigate generating or publishing while the working data changes. The generation chooser checks revision before showing results but acceptance awaits a backup without checking again (`views/generate.mjs:61–66,92–99`); server publication precedes the frontend stale-state check (`js/engine.mjs:249–258`). These timing paths have not been reproduced in a browser and are not classified as confirmed regressions.
- Phone timetable view is intentionally read-only (`docs/USER_GUIDE.md:88`); screen readers, touch editing, actual Excel/LibreOffice opening, physical printing and non-Chromium browsers are unverified. Inspect bundled asset terms/notices before distributing an archive; do not assume the project MIT license covers all assets. The data guide notes workbook-derived material remains in Git history; no history was published.
- Archived benchmarks are **not** Assignment 3 evidence. Isolated checks found legacy CTT orphan-section/enrollment loss (`extra/benchmarks/ctt_to_json.py:96–106,118–133`), HSTT caps raised to assigned hours (`hstt_xml_to_json.py:100–106,197–201`), scaling that drops availability, locks, headcounts and fixed time (`scenarios.py:56–98`), nonexistent sibling import (`:208–212`), and benchmark recommendation based on internal rather than verifier hard count (`comparison.py:40–48,126–133`).
- Confirm real section strengths, eligible room/lab capacities, finalized allocations, passing-break treatment, visiting availability, departmental workbook/exports and coordinator policy. The pinned acceptance notes limit measured evidence to synthetic or fictional input. Do not treat an earlier, different repository's workbook run as verification at this SHA.
- Coverage cautions: core test factory supplies duplicate wall clocks for some slot IDs (`tests/factories.py:17–20`); some checks of theory availability and imported blocked slots are vacuous (`tests/test_workflows.py:101–110`, `tests/test_studio_dataset.py:15–22`).

## Functional coverage and limits

| Area | Direct verification or existing exercise | Remaining limit |
|---|---|---|
| Constraints | Solver and independent verifier were inspected separately. Tests include teaching-hour coverage, same-slot teacher/room/section clashes, room capacities/features, exact faculty availability, lab windows and fixed positions. | Real clock overlap and sparse-slot findings override any universal hard-correctness claim. |
| Preference and optimization | Four-day policy and early-start terms reviewed in full/incremental scoring; existing tests exercise parity and compare preference behavior. | No claim of optimality or that five days always means a defect. Active-day false proof and score mismatch need regressions. |
| Repair | Existing browser and server tests plus targeted positive absence/closure/lock and impossible-scope runs. | New-block exact-search certificate failed; no acceptance of institution-sized repairs. |
| Studio workflows | Tested configured browser suite: home/generation, quick JSON, data editors, placement, undo, locks, absence/closure, availability, settings/priorities, history, publication, workbook import, export/print workflow, recovery and phone agenda. | Dynamic coverage is not exhaustive across every input/control; source review and isolated edge tests found several data-integrity defects. |
| Persistence and deployment | Existing temporary SQLite tests plus additional round-trip checks. Server boundary is local single operator; Studio blocks a known hard-invalid incumbent. | History-kind loss, third-party application compatibility, backups under production workload and coordinator acceptance remain open. |

## Assignment 3 compliance

| Requirement | Evidence at the pinned revision | Judgment |
|---|---|---|
| Dataset minimum | Handout: 101 courses, 16 sections, 35 faculty, 8 lecture rooms, 5 labs. Parsed fixture: 101 courses (eight explicitly synthetic), 23 sections, 85 faculty, 10 lecture rooms and 6 labs, 191 allocations, 258 blocks. All section strengths are 40 and room capacities 80; closures include illustrative values. | Numeric minimum met by fixture; do not claim verified department inventory. |
| Independent GA and SA | Separate algorithms use the same shared scheduling model and final independent verifier. Paired seeds use the same problem, initial state and objective-evaluation budget. | Implemented. This assignment code is separate from the production optimizer. |
| Ten seeds and scalability | Independent cold reproduction: seeds 42–51, 300 objective evaluations per algorithm/seed, 8/15/23 sections (95/180/258 blocks), all 60 runs remained infeasible. | Executed on audit Linux host. Valid evidence of failure at that budget, not acceptable timetable quality. |
| Measured cold comparison | At full scale, GA mean hard penalties 41.9 ± 4.41, SA 31.2 ± 3.74, independently verified 0/10 feasible for each. Smaller scopes: GA/SA hard means 11.5/3.6 and 31.0/16.9. | Objective hard totals are not identical to counts of verifier findings. Do not compare soft quality as though these schedules were feasible. |
| Feasible baseline | Independent engine baseline: 258 placements, zero verifier violations, soft cost 17,078 in 52.98 s on audit host. | Verified for fixture and one run only, not departmental performance. |
| Convergence, sensitivity, perturbation | Research scripts retain traces, three GA mutation settings and perturbation runs. The handout asks for at least one sensitivity/ablation; it doesn't require an SA cooling sweep if the GA mutation study is valid. | All 60 warm sensitivity runs and all 20 perturbed runs reproduced; see results below. |
| Reproducibility and report | Older tracked synthetic sweep is not the same as a current full-results bundle. The report contains hard-coded results (OR-011). | Block submission clearance until prose, tables and plots agree with preserved results. |
| Hand-in requirements | Original assignment requests a 10–15 page report, anonymized dataset and description, reproducible source, up to five-minute recorded demo with link, individual contributions, references, viva readiness and advisor consultation. | Actual final assets and sign-off were not supplied/verified in this audit. |

## Runtime scope and evidence

**Chromium browser workflows:** 17/17 passed on the complete hash-checked snapshot in 88.96 s. Non-browser: 119 passed in 57.30 s. Node: all three scripts passed. Both Python commands reported one dependency deprecation warning. Existing Chromium journeys are not exhaustive control, cross-browser or assistive-technology coverage.

**Research reproduction:** 140 runs using the pinned functions and one independently verified baseline. Fixture SHA-256: `ec894a5bc7862177a02debdc3a13bf7fc36b5c8711f36e70a683dbd3217c9245`. Baseline seed 42, 90 s limit, one restart, one pattern variant, SA enabled. For research, each method/setting used paired seeds 42–51, GA population 12, default mutation 0.08. Costs reported as mean ± sample SD as calculated by the benchmark. Controlled scope tests retain compatible allocations and the fixed resource pool, so this does not establish arbitrary department-scale behavior.

| Experiment | Objective evaluations per start | GA | SA |
|---|---:|---|---|
| Cold, 8 sections | 300 | 0/10 verified; hard 11.5 ± 2.88 | 0/10 verified; hard 3.6 ± 1.71 |
| Cold, 15 sections | 300 | 0/10 verified; hard 31.0 ± 2.54 | 0/10 verified; hard 16.9 ± 3.31 |
| Cold, 23 sections | 300 | 0/10 verified; hard 41.9 ± 4.41; 1.641 ± 0.151 s | 0/10 verified; hard 31.2 ± 3.74; 1.607 ± 0.029 s |
| Warm, verified baseline, each GA mutation 0 / 0.08 / 0.30 | 300 | 10/10 verified in each setting; soft 17,078 ± 0 | 10/10 verified in each setting; soft 17,078 ± 0 |
| Shared perturbed feasible start, initial soft 40,337 | 500 | 10/10 verified; soft 40,256.5 ± 175.10; 2.320 ± 0.090 s; 0.20% mean improvement | 10/10 verified; soft 36,040.2 ± 1,058.83; 2.282 ± 0.061 s; 10.65% mean improvement |

The perturbation used seed 241 and 2,400 candidate moves, keeping only hard-feasible moves with worse soft score and independently verifying the result again. In the cold 23-section run with seed 42, GA's verifier returned 31 findings, all section daily caps; SA returned 27, including 12 section daily caps. Cold starts did not establish either algorithm as a feasible standalone scheduler at this budget. The warm runs plateaued; the improvement comparison supports an SA advantage only for the tested feasible starting point, objective and budget. The audit did not generate or approve a final report or recorded demo.

The targeted engine/Node/SQLite/XLSX checks use ordinary synthetic inputs and never write to a real timetable. They supplement the existing tests; no source-level security vulnerability was reproduced and no external service was tested.

## Readiness verdict and fix order

| Question | Current judgment |
|---|---|
| Academic submission | Not cleared. Custom GA/SA work exists, but the supplied report generator can contradict measurements; verify raw paired runs, statistical summaries and handoff artifacts. |
| Engine reliability | Not cleared for unattended decisions. Exact repair's minimality and canonical clock-overlap handling have reproducible correctness failures. |
| Frontend | Not yet fully verified. Import and normalization integrity issues are confirmed. |
| Sir Haroon / real university use | Not ready for operational adoption. Suitable only for a supervised local prototype until high findings and real-data acceptance are addressed. |

Before departmental acceptance: (1) repair verification and exact-repair correctness, (2) prevent import/room edits from silently weakening constraints or changing assignments, (3) verify recovery and review/publish in the coordinator's tested workflow, and (4) validate official department inputs and several seeds with Sir Haroon. Before academic submission, prioritize the contradictory report prose, package the measured evidence and demo, and state where runs failed rather than hiding failure.

## File-by-file checklist

| Tracked path | State |
|---|---|
| `.github/workflows/ci.yml` | Reviewed (21 lines) |
| `.gitignore` | Reviewed (22 lines) |
| `DESIGN.md` | Reviewed (259 lines) |
| `IMPLEMENTATION_CHECKLIST.md` | Reviewed (125 lines) |
| `LICENSE` | Reviewed (21 lines) |
| `PRODUCT_PLAN.md` | Reviewed (214 lines) |
| `README.md` | Reviewed (86 lines) |
| `docs/ACCEPTANCE.md` | Reviewed (60 lines) |
| `docs/API.md` | Reviewed (69 lines) |
| `docs/ARCHITECTURE.md` | Reviewed (96 lines) |
| `docs/ASSIGNMENT_3.md` | Reviewed (60 lines) |
| `docs/DATA.md` | Reviewed (105 lines) |
| `docs/JSON_IMPORT.md` | Reviewed (45 lines) |
| `docs/LIMITATIONS.md` | Reviewed (48 lines) |
| `docs/PRODUCT.md` | Reviewed (36 lines) |
| `docs/SCHEDULING.md` | Reviewed (117 lines) |
| `docs/SETUP.md` | Reviewed (97 lines) |
| `docs/TEACHER_WORKFLOW.md` | Reviewed (43 lines) |
| `docs/TESTING.md` | Reviewed (35 lines) |
| `docs/USER_GUIDE.md` | Reviewed (94 lines) |
| `examples/studio_dataset_to_problem.py` | Reviewed (34 lines) |
| `extra/README.md` | Reviewed (14 lines) |
| `extra/__init__.py` | Reviewed (0 lines) |
| `extra/adapters/__init__.py` | Reviewed (0 lines) |
| `extra/adapters/ccp_dataset_to_problem.py` | Reviewed (131 lines) |
| `extra/benchmarks/__init__.py` | Reviewed (0 lines) |
| `extra/benchmarks/comparison.py` | Reviewed (134 lines) |
| `extra/benchmarks/ctt_to_json.py` | Reviewed (165 lines) |
| `extra/benchmarks/hstt_xml_to_json.py` | Reviewed (236 lines) |
| `extra/benchmarks/scenarios.py` | Reviewed (255 lines) |
| `extra/datasets/assignment-3.json` | Excluded: input data or fixture |
| `extra/datasets/dataset.json` | Excluded: input data or fixture |
| `extra/datasets/dataset_1_constraints.json` | Excluded: input data or fixture |
| `extra/datasets/dataset_2_constraints.json` | Excluded: input data or fixture |
| `extra/docs/CHECKLIST_HISTORY.md` | Reviewed (35 lines) |
| `extra/docs/PRODUCT_ROADMAP.md` | Reviewed (201 lines) |
| `extra/research/README.md` | Reviewed (21 lines) |
| `extra/research/__init__.py` | Reviewed (1 lines) |
| `extra/research/algorithms.py` | Reviewed (117 lines) |
| `extra/research/assignment_benchmark.py` | Reviewed (125 lines) |
| `extra/research/assignment_charts.py` | Reviewed (75 lines) |
| `extra/research/assignment_dataset.mjs` | Reviewed (43 lines) |
| `extra/research/compare.py` | Reviewed (58 lines) |
| `extra/research/make_assignment_report.py` | Reviewed (252 lines) |
| `extra/research/record_assignment_demo.py` | Reviewed (186 lines) |
| `extra/research/results/synthetic-sweep-2026-12-02.json` | Reviewed (228 lines) |
| `extra/research/sweep.py` | Reviewed (53 lines) |
| `extra/tests/__init__.py` | Reviewed (0 lines) |
| `extra/tests/test_ccp_dataset.py` | Reviewed (36 lines) |
| `extra/tests/test_ctt.py` | Reviewed (51 lines) |
| `extra/tests/test_hstt.py` | Reviewed (64 lines) |
| `extra/tests/test_research.py` | Reviewed (32 lines) |
| `frontend/README.md` | Reviewed (16 lines) |
| `frontend/app.js` | Reviewed (146 lines) |
| `frontend/data/seed-schedule.json` | Excluded: input data or fixture |
| `frontend/data/seed.json` | Excluded: input data or fixture |
| `frontend/index.html` | Reviewed (70 lines) |
| `frontend/js/api.mjs` | Reviewed (61 lines) |
| `frontend/js/availability.mjs` | Reviewed (117 lines) |
| `frontend/js/csv.mjs` | Reviewed (152 lines) |
| `frontend/js/department-workbook.mjs` | Reviewed (181 lines) |
| `frontend/js/engine.mjs` | Reviewed (259 lines) |
| `frontend/js/exports.mjs` | Reviewed (157 lines) |
| `frontend/js/model.mjs` | Reviewed (554 lines) |
| `frontend/js/priorities.mjs` | Reviewed (40 lines) |
| `frontend/js/quality.mjs` | Reviewed (199 lines) |
| `frontend/js/quick-json.mjs` | Reviewed (106 lines) |
| `frontend/js/store.mjs` | Reviewed (163 lines) |
| `frontend/js/ui.mjs` | Reviewed (212 lines) |
| `frontend/js/views/availability.mjs` | Reviewed (166 lines) |
| `frontend/js/views/common.mjs` | Reviewed (59 lines) |
| `frontend/js/views/data.mjs` | Reviewed (160 lines) |
| `frontend/js/views/editing.mjs` | Reviewed (144 lines) |
| `frontend/js/views/faculty.mjs` | Reviewed (243 lines) |
| `frontend/js/views/forms.mjs` | Reviewed (232 lines) |
| `frontend/js/views/generate.mjs` | Reviewed (110 lines) |
| `frontend/js/views/history.mjs` | Reviewed (169 lines) |
| `frontend/js/views/home.mjs` | Reviewed (78 lines) |
| `frontend/js/views/import.mjs` | Reviewed (269 lines) |
| `frontend/js/views/publish.mjs` | Reviewed (117 lines) |
| `frontend/js/views/settings.mjs` | Reviewed (204 lines) |
| `frontend/js/views/timetable.mjs` | Reviewed (270 lines) |
| `frontend/js/views/week-grid.mjs` | Reviewed (80 lines) |
| `frontend/js/workbook.mjs` | Reviewed (160 lines) |
| `frontend/styles.css` | Reviewed (416 lines) |
| `frontend/tests/engine.test.mjs` | Reviewed (264 lines) |
| `frontend/tests/persistence.test.mjs` | Reviewed (24 lines) |
| `frontend/tests/quick-json.test.mjs` | Reviewed (43 lines) |
| `frontend/vendor/fonts/ibm-plex-mono-latin-400-normal.woff2` | Excluded: third-party asset |
| `frontend/vendor/fonts/ibm-plex-mono-latin-500-normal.woff2` | Excluded: third-party asset |
| `frontend/vendor/fonts/ibm-plex-mono-latin-600-normal.woff2` | Excluded: third-party asset |
| `frontend/vendor/fonts/manrope-latin-wght-normal.woff2` | Excluded: third-party asset |
| `frontend/vendor/phosphor/Phosphor.woff2` | Excluded: third-party asset |
| `frontend/vendor/phosphor/style.css` | Excluded: third-party asset |
| `orarium_engine/__init__.py` | Reviewed (39 lines) |
| `orarium_engine/__main__.py` | Reviewed (4 lines) |
| `orarium_engine/baseline.py` | Reviewed (34 lines) |
| `orarium_engine/cli.py` | Reviewed (192 lines) |
| `orarium_engine/context.py` | Reviewed (1352 lines) |
| `orarium_engine/diagnostics.py` | Reviewed (203 lines) |
| `orarium_engine/editing.py` | Reviewed (216 lines) |
| `orarium_engine/history.py` | Reviewed (123 lines) |
| `orarium_engine/metrics.py` | Reviewed (139 lines) |
| `orarium_engine/models.py` | Reviewed (310 lines) |
| `orarium_engine/patterns.py` | Reviewed (167 lines) |
| `orarium_engine/regeneration.py` | Reviewed (205 lines) |
| `orarium_engine/search.py` | Reviewed (730 lines) |
| `orarium_engine/studio_dataset.py` | Reviewed (191 lines) |
| `orarium_engine/studio_server.py` | Reviewed (235 lines) |
| `orarium_engine/synthetic.py` | Reviewed (107 lines) |
| `orarium_engine/validation.py` | Reviewed (129 lines) |
| `orarium_engine/verifier.py` | Reviewed (226 lines) |
| `orarium_engine/xlsx.py` | Reviewed (267 lines) |
| `pyproject.toml` | Reviewed (33 lines) |
| `run_frontend.py` | Reviewed (80 lines) |
| `tests/__init__.py` | Reviewed (0 lines) |
| `tests/conftest.py` | Reviewed (28 lines) |
| `tests/factories.py` | Reviewed (54 lines) |
| `tests/fixtures/studio-26-sections.json` | Excluded: input data or fixture |
| `tests/fixtures/synthetic-18-sections.json` | Excluded: input data or fixture |
| `tests/test_allocation_integrity.py` | Reviewed (78 lines) |
| `tests/test_browser.py` | Reviewed (811 lines) |
| `tests/test_editing.py` | Reviewed (228 lines) |
| `tests/test_engine.py` | Reviewed (122 lines) |
| `tests/test_history.py` | Reviewed (13 lines) |
| `tests/test_incremental.py` | Reviewed (115 lines) |
| `tests/test_launcher.py` | Reviewed (41 lines) |
| `tests/test_parity.py` | Reviewed (98 lines) |
| `tests/test_regeneration.py` | Reviewed (84 lines) |
| `tests/test_studio_dataset.py` | Reviewed (69 lines) |
| `tests/test_studio_server.py` | Reviewed (145 lines) |
| `tests/test_university_rules.py` | Reviewed (185 lines) |
| `tests/test_verifier_rules.py` | Reviewed (98 lines) |
| `tests/test_workflows.py` | Reviewed (244 lines) |

## Follow-up: 2026-12-12 — main at `96850cf`

**Latest assessed main:** [`96850cfb59b41a5f7d6e29c438571557904012c6`](https://github.com/ChTayyabMehmood/orarium-engine/commit/96850cfb59b41a5f7d6e29c438571557904012c6). This delta is separate from the pinned audit above. `main` was one commit ahead of the original audit. Reviewed the changed validation, import, repair, CLI, test and report paths in an isolated, blob-hash-checked copy. No private workbook or operating History database was used.

### Original findings fixed or narrowed

- **Overlapping wall-clock periods now blocked.** A synthetic local Studio publication request with slots `08:00–09:00` and `08:30–10:00` returned HTTP 422 / `invalid_input`. The original valid request returned 201; changing the first slot to end at 08:55 also returned 201. The ordering hole below is separate.
- **New-block repair, declared block ordering, and scoring.** Regression tests confirmed a new block does not force an existing class to move, a legal `[1,2]` block pattern stays in order, and unscheduled offerings no longer skew full versus incremental scoring. The stale active-day mask no longer blocks the soft four-day policy in the new regression.
- **Data and backup protection.** Frontend checks confirmed partial workbook updates preserve room, equipment and headcount restrictions, an exact ID beats a name/code alias, and deleting the last allowed room is refused. An explicit empty lab-window list and startup with a malformed saved timetable are covered by frontend checks. XLSX files over 50 sheets are rejected, and backup restore preserves published and manual copies in the new tests.
- **CLI and assignment evidence.** `verify` now exits 1 on a saved schedule with hard violations and 0 on the passing test. The solve command now reports an independently rejected incumbent as unsuccessful while keeping the output for inspection. Report generation now reads baseline score, dataset totals and GA/SA changes from its input evidence; confirmed by source review, not by rerendering the final package or rerunning the 140 experiments. The default benchmark still strips individual violation details and final schedules, although the report text can be read as promising the detailed findings.

### Remaining gaps confirmed on this revision

1. **High: publication accepts periods in reversed clock order.** The new validator checks that IDs are consecutive and that intervals do not overlap after sorting by time; it does not ensure clock order follows slot-ID order. In the synthetic fixture, slot 0 was changed to `09:00–10:00` and slot 1 to `08:00–09:00`, without changing the placements. Validation returned no errors, the verifier reported zero hard findings, and the local Studio publish endpoint returned HTTP 201. CLI CSV export represented the two-slot class as `09:00–09:00`. Require ascending, non-overlapping clock intervals in the ID order used by placement logic; continue to allow passing gaps. Add a publication regression as well as validation coverage. This was an isolated fixture, not a finding about the department's workbook. See [validation](https://github.com/ChTayyabMehmood/orarium-engine/blob/96850cfb59b41a5f7d6e29c438571557904012c6/orarium_engine/validation.py#L19-L57).
2. **Empty canonical time grid raises an exception.** With an empty slots array, validation and direct verification raise `ValueError: min() iterable argument is empty`; CLI verification exits 1 with a traceback rather than a structured invalid-input result. Guard the consecutive-ID check when no slots exist.
3. **CLI export still bypasses verification.** On the overlapping-grid control, verification reported a hard finding but `export` exited 0 and wrote CSV files. This is separate from Studio publish and from the fixed CLI verification exit code; scripts must verify successfully before exporting.

### Evidence and readiness

- [GitHub CI run 56](https://github.com/ChTayyabMehmood/orarium-engine/actions/runs/48865885378) succeeded for this commit. Independent Linux/Python 3.12.16 checks: 129 non-browser Python tests passed; all 17 browser tests passed in a separate Chromium 147 run after replacing a missing browser binary in the isolated test environment; all three Node scripts passed (25 engine checks plus autosave and Quick JSON).
- The new synthetic Quick JSON dataset imports through the Studio merge/compiler: 22 sections, 42 teachers, 14 classrooms, 6 labs, 54 courses, 154 allocations and 239 blocks. Independent verification found **239 placements, 0 hard findings** on seed 42 with a 100-second first-valid budget (15.54 seconds observed on the audit host). A separate 35-second run with the same seed returned an incumbent with one verifier finding. Budget changes can change search behavior; one passing run establishes feasibility for this fixture, not reliability or runtime on the real timetable. Its 54 courses also do not replace the 101-course assignment benchmark.
- The submission build is better defended against several original failures. The clock-order publication gap, operational inputs, real-workload validation, and final report/video submission package are still not signed off. This review did not change source, tests, configs, or `main`.
