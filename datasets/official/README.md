# Official BS(CS&IT) Fall 2026 timetable

This folder contains a real departmental timetable and the reproducible
conversion used for the before/after study.

## Source and files

| File | Contents |
|---|---|
| `BS-CS-IT-Timetable-Fall-2026.xlsx` | Source workbook (BSCS, BSIT, BSAI, MSAI and PhD CS sheets) |
| `BS-CS-Timetable-Fall-2026.xlsx` | Earlier BSCS-only copy supplied separately; the combined workbook is the conversion source |
| `bs-cs-it-fall-2026.json` | Converted Studio dataset for the 23 day-programme sections |
| `bs-cs-it-fall-2026-original.json` | The workbook timetable as an Orarium schedule |
| `bs-cs-it-fall-2026-manifest.json` | Source SHA-256, counts and conversion assumptions |
| `bs-cs-it-fall-2026-analysis.json` | Before/after metrics with visiting classes protected |
| `bs-cs-it-fall-2026-unprotected.json` | Same run without the visiting-class protection |

Source SHA-256: `5511f29af49d3ca77a12fb06c99b1c454e9142023098a4bc8f28ef3528685867`
(23 sections, 86 teachers including 35 visiting, 17 rooms, 87 course variants,
182 allocations and 247 teaching blocks).

## Reproduce

```bash
pip install -e ".[workbook,solver]"
python3 tools/import_official_timetable.py \
  datasets/official/BS-CS-IT-Timetable-Fall-2026.xlsx \
  --out datasets/official/bs-cs-it-fall-2026.json
python3 tools/benchmark_official_timetable.py --seconds 30 --seed 42
python3 tools/benchmark_official_timetable.py --seconds 30 --seed 42 \
  --no-visiting-locks --out datasets/official/bs-cs-it-fall-2026-unprotected.json
```

Import `bs-cs-it-fall-2026.json` through **Import → JSON dataset or updates**
to open it in the Studio.

## Result (30 s, seed 42)

| Measure | Original workbook | Orarium, visiting classes protected |
|---|---:|---:|
| Hard verifier findings | 0 | **0** |
| Student gaps, all sections | 77 | **7** |
| Sections above the 2-gap weekly target | 16 / 23 | **0 / 23** |
| Worst section-week | 6 gaps | **2 gaps** |
| Visiting-teacher wish misses | 0 | **0** |
| Soft score | 77,391 | **24,862** |
| Classes moved | — | 172 |
| Visiting classes locked in place | — | 72 |
| First feasible / total time | — | 7.6 s / 23.9 s |
| Algorithm | — | CP-SAT then custom polish |

Without the protection checkbox, the engine reaches **3 gaps** but breaks
**78 visiting-teacher wish units** (soft 141,477). That is the trade-off the
new Generate option controls: student compactness can improve, but visiting
teachers are protected first.

The original workbook had 77 gaps across 23 sections (3.3 per section on
average); the optimized week reaches the requested 1–2 gaps per section, and
most sections have zero.

## Conversion assumptions

- Room capacities, section strengths and availability outside the timetable
  were not in the workbook; the dataset uses 50 students, 120-seat rooms and no
  external unavailability.
- The workbook uses programming/electronics labs for lectures too, so room
  type is not enforced in this dataset; actual room names are preserved.
- A few lab rows are split across days; Orarium requires a lab to be one
  three-period block, so those rows are represented as lecture-pattern
  offerings that still carry the original times.
- Visiting teachers are those marked `V`/`VFM` in the workbook. Their current
  teaching days and times are used as their preferences. The Generate panel
  keeps their current classes in place by default.
- The MSAI and PhD CS evening sheets run outside the nine-period 08:30–17:30
  grid and are not part of the 23-section day dataset.

This is real department data. Confirm permission before publishing the
workbook or the converted teacher names outside the department.
