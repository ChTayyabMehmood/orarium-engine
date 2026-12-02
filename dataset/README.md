# Department Dataset

This folder holds the data used by Orarium. The product is built for **one university department**, so the important dataset is that department's own timetable data — not a public benchmark collection.

---

## Target dataset

The department must provide at least:

| Entity | Minimum | Required fields |
|---|---:|---|
| Courses | 101 | code, title, credit hours, lecture/lab type, required room type |
| Sections / batches | 16 | program, semester, label, strength (25/50) |
| Teachers | 35 | name, role, weekly/daily caps, availability, commitments, preferences |
| Lecture rooms | 8 | name, capacity, building |
| Labs | 5 | name, capacity, features/equipment, building |
| Time slots | 45/week | Monday–Friday × 9 hourly periods (8:30 AM–5:30 PM), lab windows, blocked windows |

### Offerings, not a course × section matrix

A **course** is catalogue content. An **offering** binds a course, a teacher, and one or more sections. Create offerings only for the course-section-teacher combinations actually taught. Do not create 101 × 16 offerings.

Example:

- `CS 401 Machine Learning` is one course.
- `CS 401` taught by Teacher A to BSCS-5A is one offering.
- `CS 401` taught by Teacher B to BSCS-7A is a different offering.

Shared electives are one offering with several `section_ids` and an explicit total `student_count`.

---

## Current files

| File | Status | Purpose |
|---|---|---|
| `dataset.json` | Demo | Small studio seed/demo dataset |
| `dataset_1_constraints.json` | Development | Historical synthetic 105-course instance |
| `dataset_2_constraints.json` | Development | Second synthetic instance |
| `synthetic_timetable_dataset.clean.json` | Development | Combined synthetic dataset |
| `../frontend/data/seed.json` | Demo | Studio seed (22 sections, 78 teachers, 16 rooms/labs) |
| `../orarium-synthetic-fall2026-26sections.json` | Stress test | 26-section engineering stress instance |

**None of these is the official department dataset.** They are seed, demo, or historical engineering data. Replace them with the department's collected data before generating an official timetable.

`dataset/README.md` (this file) should be updated with the department dataset's provenance, anonymisation note, and term once it is collected.

---

## Collection checklist

### Courses

- [ ] Every course has a unique code and title.
- [ ] Credit hours match the required weekly contact hours.
- [ ] Lecture and lab are separate courses or separate offerings.
- [ ] `required_room_type` is `lecture` or `lab` on every course.
- [ ] Lab courses use a 3-hour block pattern.
- [ ] Room locks/features are recorded only where genuinely required.

### Sections

- [ ] Every batch has a program, semester, label, and strength.
- [ ] Strengths are the real expected enrollment (25/50 or actual).
- [ ] Shared electives record the combined attendance.

### Teachers

- [ ] Every teacher has a weekly and daily cap.
- [ ] Part-time teachers have explicit available windows.
- [ ] Admin duties, MS/PhD classes, and consultancy are recorded as hard unavailable windows.
- [ ] Preferences (avoid early, avoid late, avoid days/slots) are recorded as soft.
- [ ] A teacher is not assigned to a course they are not qualified to teach.

### Rooms

- [ ] Every room has a type (`lecture` or `lab`), capacity, and building.
- [ ] Lab equipment/features are recorded.
- [ ] Room capacity covers the largest section or shared elective assigned to it.

### Time grid

- [ ] Monday–Friday, 9 hourly periods from 8:30 AM to 5:30 PM (45/week).
- [ ] Four teaching days per section is a preference, not a rule.
- [ ] Approved lab windows are confirmed (default `[0, 1, 2]`, `[3, 4, 5]`, `[6, 7, 8]`).
- [ ] Friday prayer is a blocked window.
- [ ] CSP/event windows are blocked.
- [ ] Slot start/end times match the department's actual bell schedule.

---

## Capacity check before solving

The solver cannot fix an aggregate shortage. Compute these first:

```
Theory supply  = 8 lecture rooms × 45 periods = 360 room-hours/week
                 − Friday prayer − CSP/events
Theory demand  = Σ theory contact hours across all offerings

Lab supply     = 5 labs × 3 windows/day × 5 days = 75 three-hour sessions/week
Lab demand     = number of lab offerings

Section supply = 16 sections × 45 periods = 720 section-hours/week
Teacher supply = Σ available hours per teacher
```

If theory demand is at or above 360 (less blocked windows), the instance is at best exactly full and at worst infeasible. If lab demand is above 75, it is infeasible with the current inventory. Shared electives must fit the largest room, not a 50-seat room.

Report the result to the advisor before a long solve.

---

## Data-quality rules

The engine should reject or flag these rather than guess:

- a physical course without `required_room_type`;
- a teacher with a part-time role but no availability windows;
- a shared elective with no total enrollment;
- a lab offering that is not exactly one 3-hour block;
- a room with no capacity or type;
- a section with no strength;
- a time grid with no lab windows when labs exist;
- a blocked window outside the configured days/slots;
- a course whose block pattern does not sum to its required contact hours.

---

## Building the dataset

The canonical input is `orarium.dataset.v1`, documented in [`../frontend/README.md`](../frontend/README.md). The studio can import it directly, or you can convert it to the canonical engine problem:

```bash
python examples/studio_dataset_to_problem.py department.json --out problem.json
python -m orarium_engine.cli solve --problem problem.json --out schedule.json --time 300
python -m orarium_engine.cli verify --problem problem.json --schedule schedule.json
```

The studio provides CSV and Excel templates for teaching allocations and teacher availability. Courses, teachers, rooms and sections are prepared as JSON or in the studio editors.

`synthetic_timetable_dataset.clean.json` is infeasible as stored (section BSCS 3A needs 18 hours, its teachers' windows allow 15); see [`../ACCEPTANCE_NOTES.md`](../ACCEPTANCE_NOTES.md).

---

## Anonymisation and privacy

The product runs locally. Do not publish teacher names, personal availability, or student counts without permission. For reports and screenshots, anonymise names and replace enrollment numbers with representative values.
