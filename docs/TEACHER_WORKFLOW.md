# Teacher setup, preferences, and repairs

Orarium runs on the coordinator’s Studio computer. The Faculty page is a local timetable and request inbox. Use the department’s normal process to collect teacher input if instructors cannot access that computer.

## Add a teacher

1. Open **Data → Teachers → Add teacher**. Enter the name and choose **Regular** for permanent faculty or **Visiting** for visiting faculty. An ID is generated if the ID field is blank.
2. Enter the **weekly**, **daily**, and optional **consecutive** teaching-hour limits. A three-hour lab requires at least three consecutive hours. The department-wide daily ceiling in **Settings** also applies when daily limits are enforced.
3. Open the teacher’s **Availability** from the row actions or from **Faculty → Edit availability**. Choose the class type and paint the relevant days and periods.
4. Go to **Data → Allocations** to add a teaching assignment or edit an existing allocation. Select the course, teacher, and section or shared sections. The solver uses these finalized allocations.
5. Open **Faculty** to check the allocated and placed hours. Use **Generate → First valid** when you need the earliest complete, verified result the search finds. **Quick** and **Thorough** also spend part of the budget improving timetable quality.

Adding a teacher creates a staff record. Teaching hours appear after you assign courses and place the required sessions.

## Set exact availability and wishes

| Control | Effect |
| --- | --- |
| Cannot | Excludes that period from the selected class type |
| Prefer | Reduces the soft penalty for using marked periods |
| Prefer not | Increases the soft penalty if the timetable uses a marked period |
| Clear | Removes the mark in the current grid |
| Prefer mornings | Marks teaching periods ending by 12:30 as a preference |
| Avoid last period | Adds a soft penalty for the last configured period |
| Mornings only (hard) | Blocks teaching periods that end after 12:30 |
| Try harder to reduce campus visits | Adds weight to reducing teaching days for that teacher |

Use **All classes**, **Theory only**, or **Labs only**. A broad hard restriction still applies when you add a type-specific wish. Preferred periods for one class type take precedence over general preferred periods for that class type. Click or drag individual periods. Click a day or hour heading when the same mark applies across that row or column. The shortcuts leave existing hard blocks in place.

## Requests and exports

In **Faculty**, select a teacher to view the weekly timetable, classes, allotted hours, teaching days, idle periods, and late theory classes. Use **Export timetable** for that teacher’s Excel file or print/PDF.

Use **Request availability changes** to stage exact periods for one class type. Use **Request change** beside a class to ask for another time or, for physical classes, another room. Requests appear in **Faculty → Requests** as pending. The coordinator can decline them, approve a class change after selecting a verified placement, or approve an availability change. If a new hard restriction affects a class, availability approval runs a scoped repair and shows the changes before acceptance. Pending requests do not modify the timetable.

## Lock and repair

1. In **Timetable**, select a class and choose **Lock**. To lock several, use Ctrl-click or Shift-click to select them and choose **Lock selection**.
2. For a teacher absence, open **Faculty → Repair teacher absence** or **Timetable → Teacher absent / room closed**. Select the exact affected periods. The same dialog supports room closures.
3. Select **Preview changes**. The engine may move only the affected, unlocked classes and must verify the whole week. If an affected class is locked, review that lock before trying again.
4. Accept the preview when it works. If the selected scope is impossible or the search expires, the original timetable and restriction remain as they were. A successful repair records the availability change and moves together, so one undo reverses both.

For a single class, select **Find another time** or **Change room**. For a teacher or section, open its timetable, use **Select all shown**, and choose **Rearrange selection**. Locks and the original values of unselected classes are protected. Full generation keeps locks by default, with a separate explicit option to release them.
