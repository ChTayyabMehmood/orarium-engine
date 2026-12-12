# Datasets

| Folder / file | Kind | Purpose |
|---|---|---|
| `orarium-synthetic-dataset.json` | Synthetic | 22-section regression workload used by the hybrid benchmark |
| `sample-27-sections.json` | Synthetic | 27-section, 299-block Studio workload |
| `assignment-3.json` | Synthetic | Anonymized Assignment 3 comparison fixture |
| `legacy-*.json` | Legacy | Historical development fixtures |
| `official/` | Real | Official BS(CS&IT) Fall 2026 timetable workbook, converted dataset, original schedule and before/after study |

The production and test code read these files from this top-level folder. The
old `extra/datasets/` location is gone; `extra/` now contains only archived
research code.

See [`official/README.md`](official/README.md) for the real-data study.
