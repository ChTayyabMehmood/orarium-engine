# Orarium: product and UI/UX plan

**Status: approved and built** (stages 1–5). Stage 6, acceptance on real data, needs the department. The review below describes the application *before* the redesign.

Decisions taken: one departmental coordinator; short days are four hours or fewer and should start by 9:30, for student sections, with four-day weeks taking priority; the browser scheduler is removed; English only; a general export layout until departmental samples arrive.

## 1. Verdict

The engine is strong. The Studio is a developer's tool wearing a nice design. It is organised around **data tables and solver settings**, but a timetable advisor works around **tasks**: collect availability, generate, adjust, publish.

The goal: **an advisor can do a whole semester without ever seeing the words solver, API, JSON, seed or payload.**

## 2. What the review found

Reviewed: all eight pages, the main dialogs, a phone-width view, the relevant code, and the bundled demo data.

| # | Finding | Why it matters |
|---|---|---|
| 1 | On the bundled demo, **Edit session, Repair and Regenerate selection all refuse to open**. Edit and Repair need a violation-free timetable; Regenerate says the teaching allocations changed. | The tools are unavailable exactly when something needs fixing. |
| 2 | **Classes in the timetable cannot be clicked.** Editing starts from a toolbar button and a long drop-down. | The most natural action does nothing. |
| 3 | Locking exists only inside the regeneration dialog, as a checkbox in a flat list of every session (245 here). Locks are hard to see. | Locking is a core requirement and is almost hidden. |
| 4 | The teacher form has **6 time grids, 6 rows of day buttons and 3 switches**. Grids need one click per hour; no dragging. | Entering availability for 35–78 teachers is the slowest job in the app. |
| 5 | **Nothing prefers early classes on short days.** The only time-of-day preferences are per teacher, and "theory in the last period". | One of your requirements is missing from the engine. |
| 6 | Solver mode, endpoint, token, seed and raw request tabs are on the main screens. Settings are split between the Generate page and a Settings dialog. | Confusing, and easy to break. |
| 7 | There is a second, weaker scheduler in the browser, and the demo timetable comes from it (2 conflicts). | A user can mistake a preview for a real timetable. Rules are maintained twice. |
| 8 | Quality is shown as bare totals ("Extra rooms per section-day: 133"). | No target, no meaning, no way to see who is affected. |
| 9 | Teaching hours, lab windows and closed periods are typed as formatted text. | Error-prone. |
| 10 | Spreadsheet import covers only allocations and availability. Teachers, courses, rooms and sections need forms or JSON. | First-time setup is painful. |
| 11 | There is no undo. | Users become afraid to try changes. |
| 12 | Headings, descriptions, statistics cards and banners push the real content down; readiness is shown several times. | Looks busy, works slowly. |

### Evidence for finding 5

A "short day" here means a section has 4 or fewer class hours that day.

| Timetable | Short days | Start 10:30 or later | Start 12:30 or later |
|---|---:|---:|---:|
| Bundled demo (browser preview) | 22 | 11 | 9 |
| Test run of the real engine, 75 s | 39 | 23 | 16 |

The test run used enlarged rooms (the demo data is otherwise impossible) and still had one daily-limit violation, so read the numbers as indicative. The pattern is clear in both: about half of short days start late.

## 3. New structure

Eight menu pages become **five**, plus Settings.

| Page | Purpose | Replaces |
|---|---|---|
| **Home** | "What do I do next?": problems to fix, timetable status, shortcuts | Overview |
| **Data** | Tabs: Teachers, Courses, Sections, Rooms, Allocations | Five pages |
| **Availability** | Paint when teachers and rooms are free | Hidden inside forms |
| **Timetable** | Generate, view, edit, lock, regenerate, export | Generate and Timetable |
| **History** | Versions, compare, restore, backup | Buried dialog |
| **Settings** | Week, closed periods, rules, priorities | Settings, Teaching hours, parts of Generate |

Generate moves into Timetable because it is one button, not a destination. Availability gets its own page because it is the largest recurring job.

## 4. Improvements by area

### 4.1 Academic data

- **One Excel workbook for everything**: download template, fill, upload, see errors by row, apply.
- Add and edit directly in the table for common fields; keep the side panel for details.
- Select several rows and change them together (capacity, daily limit, active).
- Row quick actions: *Edit*, *Availability*, *View timetable*, *Mark absent*.
- Allocations viewable **grouped by section or by teacher**, with weekly hours totals.
- "New semester": copy teachers, rooms and courses; start allocations empty or copied.

### 4.2 Availability

One screen: list on the left, one large week grid on the right.

- Choose a brush: **Cannot teach**, **Prefer not**, **Prefer**, **Clear**.
- Drag to paint. Click a day or an hour heading to fill the whole line.
- A switch for *All classes / Labs only / Theory only* replaces the extra grids.
- Shortcuts: "Mornings only", "Not Friday", "Copy from another teacher".
- Live warning: "Needs 12 hours, only 9 available".
- Department view showing hours when few teachers or rooms are free.
- The same grid for rooms and for department-wide closed periods.
- Saves automatically, with undo.

### 4.3 Optimisation

- **New preference: short days start early.** Proposed default: on days with 4 hours or fewer, penalise each hour the first class starts after 9:30. It is a wish, never a mandatory rule, with Off / Normal / High.
- Limit to expect: not every short day can start early, because rooms and teachers are shared. The quality report will show how many did.
- Keep the three presets in plain words: *Balanced*, *Students first*, *Teachers first*. Individual weights go under Advanced.
- Explain compromises: which sections need a fifth day, which wishes were not met.
- Make the Studio and engine use one set of default weights.
- Later: generate 2–3 options and compare them side by side.

### 4.4 Generating and changing

**Generate** is one panel: problems found (each with a *Fix* link) → priority preset → time (*Quick* / *Thorough*) → **Generate**. Checks run automatically. Show elapsed time while working.

**Click any class** to open its actions:

| Action | Behaviour |
|---|---|
| Lock / Unlock | A padlock appears on the class |
| Move | Legal places turn green; blocked ones show the reason on hover |
| Change room | Only suitable free rooms listed |
| Find another time | The engine moves this class, changing as little as possible |

- Select several classes, a day, a section or a teacher → **Rearrange selection** or **Lock selection**.
- **Teacher absent / room closed** replaces "Repair": pick who and when, preview the moves, accept.
- Every change shows a before/after preview on the grid, and can be **undone**.
- Editing stays available when there are problems. A change is allowed if it adds no new violation.
- After data changes: **Place new classes** and keep everything else where it is.
- Drag and drop comes after click-to-move works well.

### 4.5 Quality report

Replace bare totals with a short report card.

| Question | Shows |
|---|---|
| Is it valid? | Pass, or a list of problems with links |
| Do students get compact days? | Gaps, long gaps, sections on 5 days |
| Do short days start early? | New measure |
| Are teachers treated well? | Unmet wishes, idle hours, campus days |
| Are rooms used well? | Use per room, room changes |

Each line: a plain sentence, good/fair/poor against a target the advisor can set, and the list of affected people. Clicking one opens that timetable. No single magic score, because it hides the compromises.

### 4.6 History, import and export

- Automatic version before every generate, import, repair and restore.
- Mark one version **Published**; show whether the current work differs from it.
- Compare versions by highlighting moved classes on the grid.
- One **Export** button: Excel or PDF; by section, teacher, room or department master sheet.
- Better Excel layout (column widths, colours, merged lab blocks). It still needs a check in real Excel.
- JSON stays only as the backup file.

### 4.7 Look and behaviour

- Keep the visual identity (colours, fonts). Remove large banners, marketing sentences and small decorative labels.
- Compact page headers, so the table or grid appears at the top.
- One main button per screen.
- Plain words: "Allocations", "Cannot teach", "Rearrange".
- Phone: reading timetables only. Editing is designed for a laptop.

## 5. What to remove

| Remove | Instead |
|---|---|
| Browser preview scheduler | The Python engine only |
| Solver mode, endpoint, token, fallback switch | Nothing |
| Solve request and Engine problem tabs | Nothing |
| Seed and exact seconds on the main screen | Quick / Thorough; seed under Advanced |
| Readiness percentage | A list of problems to fix |
| CSV and JSON export buttons on the toolbar | One Export button |
| "Quick JSON" | "Import" |
| Separate "Edit session" and "Repair" buttons | Click a class; "Teacher absent / room closed" |
| Demo data that may contain real names | Clearly fictional sample data that generates successfully |

## 6. Technical plan

The stack stays: Python engine, local server, plain JavaScript modules, no build step, no framework.

- Split `app.js` (about 2,400 lines) into one file per page plus shared parts (week grid, availability grid, dialogs, table). Aim for under about 400 lines each.
- The server becomes the only judge of rules. The browser keeps simple form checks.

| Needs engine or server work | Size |
|---|---|
| Early-start preference (scoring in both full and incremental paths, tests) | Medium |
| "Where can this class go?" request for green and red cells | Small–medium |
| Editing and rearranging a timetable that already has violations | Medium |
| Placing only new classes after data changes | Medium–large |
| Per-section and per-teacher quality details | Small |

Everything else is frontend only.

## 7. Delivery order

Each stage leaves a working, tested app.

| Stage | Content | Size |
|---|---|---|
| 1. Clean up | Remove preview and developer settings, new menu, split `app.js`, fictional sample data | Medium |
| 2. Availability | Paint grid, department view, closed periods | Medium |
| 3. Timetable editing | Click a class, lock, move, rearrange, absent/closed, undo | Large |
| 4. Quality | Early-start preference, report card, option comparison | Medium–large |
| 5. Data and publishing | Full Excel workbook, bulk edit, History page, export | Medium–large |
| 6. Acceptance | Real data, Excel and print checks, advisor trial | Needs the department |

Stages 2 and 3 give the biggest benefit. **Real department data should be requested now**, not at stage 6: it may change priorities.

### How we will know it worked

A new advisor, using only the screen, can:

1. Enter one teacher's weekly availability in under 30 seconds.
2. Load a department from one workbook and see every error by row.
3. Generate a timetable in no more than three clicks from Home.
4. Lock a class, move another and undo, without opening a manual.
5. Handle a sick teacher in under two minutes.
6. Say which sections have poor days, and why.

## 8. Deliberately not doing

Logins and online hosting, a mobile editing app, a React rewrite, an AI chat assistant, dark mode, student self-service, and new search algorithms.

## 9. Decisions needed from you

| # | Question | My recommendation |
|---|---|---|
| 1 | One coordinator on one computer? | Yes. Several online users is a separate, larger project |
| 2 | What is a short day, and what is "early"? | 4 hours or fewer; start by 9:30 |
| 3 | Should early starts apply to students only, or teachers too? | Students; teachers already have their own wishes |
| 4 | Which matters more: four days, or short days starting early? | Four days first |
| 5 | Remove the browser preview completely? | Yes |
| 6 | Interface language | English only |
| 7 | Is there a department timetable format that Excel/PDF must match? | Please share a sample |
| 8 | Is there a deadline? | If tight, do stages 1–3 and the early-start preference |
