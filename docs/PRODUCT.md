# Product scope

Orarium produces the weekly timetable for **one university department**: mandatory rules are verified independently, preferences are balanced explicitly, and the coordinator can see and control every change.

## Users

| User | Need |
|---|---|
| One departmental timetable coordinator (operator) | Collect data, generate, review, change, publish |
| Department head or advisor | Confirm rules and approve the timetable |
| Teachers and students | Read their timetables |

## Target size

| Item | Expected |
|---|---|
| Courses | 101 or more |
| Sections | 16 or more |
| Teachers | 35 or more |
| Rooms | 8 lecture rooms and 5 labs |
| Week | Monday–Friday, nine hourly periods 8:30 AM–5:30 PM; four section days preferred |

Raw supply at that inventory is 360 lecture room-hours and 75 three-hour lab sessions a week, less closed periods.

## Done means

1. Real data loads and passes pre-flight.
2. Repeated seeds give verified timetables with all contact hours.
3. The coordinator can generate, change, publish and back up without editing files.
4. The advisor confirms the rules and accepts a sample week.

Items 1, 2 and 4 are open: real data has not been supplied.

## Not goals

A general-purpose scheduler for any institution, a multi-tenant service, a benchmark competitor, a research platform, a mobile application, or a guarantee of the best possible timetable. A single-coordinator hosted deployment for demonstration is supported; multi-tenant administration is not.
