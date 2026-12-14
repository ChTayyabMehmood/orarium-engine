# University Final Timetable

Balanced optimized timetable for the real university dataset.

- **Result:** 72 weekly student gaps (baseline 77), 7 five-day sections (baseline 7, limit 7), 248 classes, 489 contact hours.
- **Verification:** 0 hard violations, 0 teacher preference violations, 0 physical PL1/SL2 room alias conflicts.
- **Source dataset:** `univeristy_real_datasets.json` was not modified.

## Files

| File | Purpose |
|---|---|
| `University_Final_Timetable.xlsx` | Complete timetable workbook: Summary, Comparison, Section/Teacher/Room timetables, All Classes, Sections, Teachers, Rooms. |
| `orarium_final_timetable.json` | Importable Orarium saved dataset (`{dataset, schedule}`). Use **Import → JSON dataset or updates**. |
| `original_vs_optimized_comparison.md` | Readable original vs optimized comparison. |
| `original_vs_optimized_comparison.json` | Structured comparison and verification results. |

## Verification summary

- Independent verifier: 0 violations.
- All 248 blocks placed; all 489 contact hours preserved.
- All strict teacher and room availability constraints preserved; all 23 sections, 75 teachers and 19 rooms included.
- Visiting-teacher wish misses: 0. Regular-teacher preference violations: 0.
