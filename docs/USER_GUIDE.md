# User guide

For the timetable coordinator. Start the Studio with `python3 run_frontend.py` and keep that window open.

The sidebar has **Home**, **Data**, **Allocations**, **Timetable** and **Settings**. Home shows what to do next. The semester menu provides access to saved versions and backups. **Undo** (top right, or Ctrl+Z) reverses your last changes.

A new installation opens with a fictional sample department, so you can try everything. To use your own data, follow step 1.

For teacher setup, morning preferences, local requests, exports, and locked repairs, follow the [teacher workflow](TEACHER_WORKFLOW.md).

## 1. Load your data

One term holds the whole department: every program and section is scheduled together.

**With JSON:** open **Data → Quick add JSON**, paste JSON or select a `.json` file, choose **Check JSON**, then **Apply changes**. Copy or download the example and schema in the dialog. The example covers sections, teachers, rooms, courses and assignments. See the full [JSON import reference](JSON_IMPORT.md).

An **assignment** links a teacher, course and one or more sections. Include teacher availability in each teacher record; the scheduler uses it for that teacher's assigned classes. Existing IDs are updated, new IDs are added, and other data is retained. Importing a complete saved dataset is a replacement and the preview makes this clear.

**By hand:** the **Data** page has a tab for each kind of record. Numbers can be changed directly in the table; select several rows to change or delete them together. Allocations can be grouped by section or teacher to see weekly hours.

The semester menu (under the logo) can copy an example, download the current dataset, or **Start fresh with empty data**. Fresh start replaces the current records and timetable after confirmation; it first saves a version, and stops if that backup fails. The sample is under **Start another dataset**.

## 2. Set the rules

On **Settings**: working days, first class time and number of one-hour periods, lab start times, mandatory rules, the student week (preferred days, short days, lunch), priorities and quality targets. The default is Monday–Friday, nine periods from 8:30 AM to 5:30 PM.

## 3. Record availability

In **Data → Teachers**, add or edit a teacher and set availability in the teacher form. You can also open a teacher's availability from their row; pick a brush and drag over the week.

| Brush | Meaning |
|---|---|
| Cannot | Mandatory: never scheduled there |
| Prefer not | A wish to avoid |
| Prefer | A wish for these periods |
| Clear | Free |

Click a day or time heading to fill the whole line. **Applies to** limits a grid to labs or theory. Shortcuts: *Mornings only*, *Clear this grid*, *Copy from* another teacher. The list warns when a teacher has less open time than allocated hours.

**Rooms** and **Department** work the same way. Department closures (prayer, events) apply to everyone; the table below shows when few teachers or rooms are free.

## 4. Generate

On **Home** or **Timetable** press **Generate**. The panel lists data problems with a **Fix** link and checks that a timetable is possible. Choose:

- **Priority:** Balanced, Students first or Teachers first.
- **Time:** First valid, Quick or Thorough.
- Optionally **3 options** to compare side by side.

Locked classes stay in place. Visiting teachers' current classes are kept in
place by default; uncheck that option only if they may be moved (their wishes
still carry a much higher soft weight than regular teachers' wishes). A version
of the previous work is saved first. If generation fails, the message says why
and your timetable is unchanged.

If the whole week cannot be scheduled, the panel offers an **incomplete draft**: the classes that were placed break no rule, but some could not be placed and the draft cannot be published until they are. The panel lists each unresolved class with why it could not be placed and what to try, and you choose whether to use it. If you already have a complete timetable, the Studio asks before replacing it.

## 5. Review

**Timetable → Week** shows one section, teacher or room. **Quality** answers questions such as *Do short days start early?* with Good, Fair or Poor and lists who is affected; click a name to open that timetable.

A short day (four hours or fewer) should start by 9:30. This is a wish: a four-day week is more important, and a shared teacher or room can make a late start unavoidable.

## 6. Change the timetable

Click a class:

| Action | Result |
|---|---|
| **Lock** | It cannot be moved until unlocked |
| **Move** | Green times are possible; point at a red time to see why not |
| **Change room** | Lists suitable rooms that are free |
| **Find another time** | The class gets a new time; others shift only if needed |

Select several classes with Ctrl-click or Shift-click, by clicking a day name, or with **Select all shown**, then **Rearrange selection** or lock them. Preview the changes before accepting.

**Teacher absent / room closed:** choose who and when, preview the moves, accept. The unavailable time is recorded; remove it on Availability when it is over.

**New allocations after generation:** the timetable shows them as *not placed*. **Place them** keeps the existing classes where they are.

**Problems:** if data changes break the timetable, the **Problems** tab explains each one. Correct classes by hand or press **Fix automatically**. A change is allowed only if it creates no new problem.

If something cannot be done, the program says so and changes nothing. Select more classes or remove locks.

## 7. Publish and share

**Publish** saves a permanent version after the engine checks every mandatory rule. A timetable with problems or unplaced classes cannot be published or exported.

**Export** gives:

- an Excel workbook with a department master sheet, timetables by section, teacher and room, a class list and a summary;
- print or **Save as PDF** by department, section, teacher or room.

Files are labelled *Draft* or *Published*. On a phone the timetable is read-only; make changes on a computer.

## 8. History, backup and new semester

**History** lists versions (saved automatically and by you). You can compare two, restore one, download a backup file and restore it, or start a **New semester** (the current one is saved first; allocations can be copied or emptied).

Download a backup after every published timetable and keep it somewhere else.
