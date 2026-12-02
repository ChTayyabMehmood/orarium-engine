# User guide

For the timetable coordinator. Start the Studio with `python3 run_frontend.py`.

## 1. Load your data

- **Studio & dataset** (term menu) → **Load my data (replace all)** loads a JSON dataset, or
- **Delete all data** and enter teachers, rooms, courses, sections and assignments in their pages.
- **Quick JSON / Import data** also reads CSV or Excel files of teaching allocations and teacher availability. Download the templates there. Errors list the row to fix.

Check actual student numbers, especially for shared classes, and actual room capacities.

## 2. Set the week

**Generate → Teaching hours**: confirm days, periods and approved lab windows, and add closed periods such as prayer or events. The default is Monday–Friday, nine hourly periods from 8:30 AM to 5:30 PM, with nothing closed.

## 3. Record availability

- **Teachers:** unavailable periods are mandatory; "avoid" and "prefer" settings are wishes. Lab-only and theory-only limits are supported.
- **Rooms:** mark closed periods in the room editor.
- **Assignments:** optionally restrict rooms, or set the weekly session pattern (it must add up to the contact hours).

Fix any problems listed on **Overview**.

## 4. Generate

1. On **Generate**, choose **Solver API**.
2. Press **Check feasibility**. Fix anything listed as an obstacle.
3. Choose a priority preset (Balanced, Student-first, Teacher-first) or adjust individual priorities.
4. Set a time limit (allow a few minutes for a large department) and generate.

If it fails, the message says whether the data is wrong, no timetable can exist, or the search simply ran out. Your previous timetable is kept.

## 5. Review

Open **Timetable** and view by section, teacher or room. The run summary shows quality measures (lower is better), including sections that needed a fifth day.

## 6. Change without starting over

| Need | Action |
|---|---|
| Keep sessions where they are | **Regenerate selection** → tick Lock → save locks |
| Move part of the week | **Regenerate selection** → choose sections, teachers or sessions → preview → apply |
| Move one session | **Edit session** → preview → save |
| Teacher absent or room closed | **Re-schedule / repair** → review moved sessions → apply |

Only selected, unlocked sessions can move. If it cannot be done, widen the selection or remove locks; nothing changes until you apply. After editing data, use **Regenerate selection**; broken sessions are pre-selected.

## 7. Publish

On **Timetable**: **Excel**, **CSV**, **JSON**, or print (choose by section, teacher or room, then print or save as PDF).

## 8. Versions and backup

Term menu → **Versions and backup**:

- save a named version (work is also saved automatically),
- start a new semester,
- compare two versions,
- restore one (the current work is saved first),
- download a backup file, or restore one.

Download a backup after each approved timetable and keep it somewhere else.

## Before publishing officially

Use only Solver API results, check that no violations or unplaced sessions are shown, and have the advisor review the week.
