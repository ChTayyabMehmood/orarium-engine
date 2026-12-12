/* Executable checks for the Studio's data layer.
 * Run with: node frontend/tests/engine.test.mjs */

import assert from 'node:assert/strict';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { DEFAULT_TIME_GRID, DEFAULT_CONSTRAINTS, normalizeDataset, normalizeCourse, normalizeSchedule, patternFor, expandSessions, reconcile, validateDataset } from '../js/model.mjs';
import { state, commit, undo, removeEntities } from '../js/store.mjs';
import { compileEngineProblem, assertKept, changedSessions } from '../js/engine.mjs';
import { parseAssignmentCSV, parseCSVRows, applyAvailabilityRows, toCSV, AVAILABILITY_HEADERS } from '../js/csv.mjs';
import { priorityWeights, activePreset, PRIORITY_PRESETS } from '../js/priorities.mjs';
import { qualityMetrics, qualityReport, compareSnapshots } from '../js/quality.mjs';
import { teacherPaint, paintTeacher, openPeriods, cellKey, applyTimePreset } from '../js/availability.mjs';
import { dataSheets, readDataWorkbook } from '../js/workbook.mjs';
import { workbookSheets, tablesFor, sessionRows } from '../js/exports.mjs';

globalThis.localStorage ||= { setItem() {}, getItem: () => null };

const here = dirname(fileURLToPath(import.meta.url));
const load = (name) => JSON.parse(fs.readFileSync(join(here, '..', 'data', name), 'utf8'));
const seed = load('seed.json');
const ds = normalizeDataset(seed);
const schedule = load('seed-schedule.json');
const sample = () => reconcile(ds, schedule);

const tests = [];
const test = (name, fn) => tests.push({ name, fn });

test('default teaching periods are one hour with no assumed closures', () => {
  assert.deepEqual(DEFAULT_TIME_GRID.blocked, []);
  assert.equal(DEFAULT_TIME_GRID.slots[0].start, '08:30');
  assert.equal(DEFAULT_TIME_GRID.slots.at(-1).end, '17:30');
  assert.deepEqual([DEFAULT_CONSTRAINTS.shortDayHours, DEFAULT_CONSTRAINTS.earlyStartSlot], [4, 1]);
});

test('morning wishes preserve hard blocks and round-trip through the typed workbook', () => {
  const teacher = { id: 'T', name: 'Test', typeUnavailable: { lab: [{ day: 'Mon', slots: [0] }] } };
  const paint = teacherPaint(DEFAULT_TIME_GRID, teacher, 'lab');
  applyTimePreset(DEFAULT_TIME_GRID, paint, 'prefer-mornings');
  applyTimePreset(DEFAULT_TIME_GRID, paint, 'avoid-late');
  assert.equal(paint.get('Mon|0'), 'cannot');
  assert.equal(paint.get('Mon|1'), 'prefer');
  assert.equal(paint.get('Mon|8'), 'avoid');
  assert.equal(paint.get('Mon|5'), undefined);
  const adjusted = paintTeacher(DEFAULT_TIME_GRID, teacher, paint, 'lab');
  assert.equal(teacherPaint(DEFAULT_TIME_GRID, adjusted, 'theory').size, 0);
  const data = normalizeDataset({ teachers: [adjusted] });
  const sheet = dataSheets(data).find((s) => s.name === 'Availability');
  const [read] = applyAvailabilityRows(data, sheet.rows);
  assert.deepEqual(read.soft.typePrefer, adjusted.soft.typePrefer);
  assert.deepEqual(compileEngineProblem(data).teachers[0].preferences.type_prefer, adjusted.soft.typePrefer);
});

test('older datasets lose developer settings on load', () => {
  const old = normalizeDataset({ ...seed, constraints: { solver: { mode: 'mock' }, enforceFourDay: true } });
  assert.ok(!('solver' in old.constraints) && !('enforceFourDay' in old.constraints));
  assert.equal(old.constraints.hardFourDay, false);
});

test('an exact ID is never replaced by another record name or code', () => {
  const data = normalizeDataset({
    teachers: [{ id: 'T1', name: 'T2' }, { id: 'T2', name: 'Second' }],
    courses: [{ id: 'C1', code: 'C2', type: 'lecture', contactHours: 1 },
      { id: 'C2', code: 'Z', type: 'lecture', contactHours: 1 }],
    sections: [{ id: 'S', label: 'S' }],
    assignments: [{ id: 'A', courseId: 'C2', teacherId: 'T2', sectionIds: ['S'] }],
  });
  assert.equal(data.assignments[0].teacherId, 'T2');
  assert.equal(data.assignments[0].courseId, 'C2');
});

test('an explicit empty lab-window list is preserved', () => {
  const empty = normalizeDataset({ timeGrid: { days: ['Mon'], slots: DEFAULT_TIME_GRID.slots, labWindows: [] } });
  assert.deepEqual(empty.timeGrid.labWindows, []);
  const legacy = normalizeDataset({ timeGrid: { days: ['Mon'], slots: DEFAULT_TIME_GRID.slots } });
  assert.deepEqual(legacy.timeGrid.labWindows, DEFAULT_TIME_GRID.labWindows);
});

test('a malformed saved timetable is dropped instead of breaking startup', () => {
  assert.equal(normalizeSchedule({ sessions: {} }), null);
  const { missing } = reconcile(ds, { sessions: {} });
  assert.equal(missing.length, expandSessions(ds).length);
});

test('partial workbook updates keep room, equipment and attendance restrictions', () => {
  const data = normalizeDataset({
    timeGrid: { days: ['Mon'], slots: [{ slot_id: 0, start: '08:00', end: '09:00' }] },
    sections: [{ id: 'S', label: 'S' }],
    teachers: [{ id: 'T', name: 'T' }],
    rooms: [{ id: 'R1', name: 'R1', type: 'lab', capacity: 40 },
      { id: 'R2', name: 'R2', type: 'lab', capacity: 40 }],
    courses: [{ id: 'C', code: 'C', type: 'lab', contactHours: 3,
      requiredFeatures: ['computing'], roomLock: ['R1'] }],
    assignments: [{ id: 'A', courseId: 'C', teacherId: 'T', sectionIds: ['S'],
      studentCount: 45, roomLock: ['R1'] }],
  });
  const result = readDataWorkbook([
    { name: 'Courses', rows: [['id', 'code', 'type'], ['C', 'C', 'lab']] },
    { name: 'Allocations', rows: [['id', 'courseId', 'teacherId', 'sectionIds'], ['A', 'C', 'T', 'S']] },
  ], data);
  assert.deepEqual(result.problems, []);
  assert.deepEqual(result.dataset.courses[0].requiredFeatures, ['computing']);
  assert.deepEqual(result.dataset.courses[0].roomLock, ['R1']);
  assert.equal(result.dataset.assignments[0].studentCount, 45);
  assert.deepEqual(result.dataset.assignments[0].roomLock, ['R1']);
});

test('deleting the last allowed room is refused', () => {
  state.dataset = normalizeDataset({
    timeGrid: { days: ['Mon'], slots: [{ slot_id: 0, start: '08:00', end: '09:00' }] },
    sections: [{ id: 'S', label: 'S' }],
    teachers: [{ id: 'T', name: 'T' }],
    rooms: [{ id: 'R1', name: 'R1', type: 'lecture', capacity: 40 },
      { id: 'R2', name: 'R2', type: 'lecture', capacity: 40 }],
    courses: [{ id: 'C', code: 'C', type: 'lecture', contactHours: 1, roomLock: ['R1'] }],
    assignments: [{ id: 'A', courseId: 'C', teacherId: 'T', sectionIds: ['S'] }],
  });
  state.schedule = null;
  assert.throws(() => removeEntities('rooms', ['R1']), /last allowed room/);
  assert.ok(state.dataset.rooms.some((room) => room.id === 'R1'));
});

test('the sample data is complete, clean and fully scheduled', () => {
  assert.deepEqual(validateDataset(ds).errors, []);
  const { sessions, missing } = sample();
  assert.equal(missing.length, 0);
  assert.equal(sessions.length, expandSessions(ds).length);
  assert.ok(ds.teachers.every((t) => t.name.includes('(sample)')), 'sample names must be obviously fictional');
});

test('incomplete allocations stay visible as errors', () => {
  const data = structuredClone(seed);
  data.assignments.push({ id: 'broken', courseId: seed.courses[0].id, sectionIds: [] });
  const errors = validateDataset(normalizeDataset(data)).errors.map((e) => e.message).join(' ');
  assert.match(errors, /missing teacher/);
  assert.match(errors, /no sections/);
});

test('lab courses are always one 3-hour block', () => {
  const lab = normalizeCourse({ id: 'L1', code: 'L1', type: 'lab', contactHours: 2 });
  assert.equal(lab.contactHours, 3);
  assert.deepEqual(patternFor(lab, { blockPattern: [2, 1] }), [3]);
});

test('the engine problem keeps allocations, restrictions, pins and attendance', () => {
  const copy = structuredClone(ds);
  const a = copy.assignments.find((x) => copy.courses.find((c) => c.id === x.courseId).type === 'lecture');
  Object.assign(a, { roomLock: ['R-101'], studentCount: 31, pinned: { day: 'Mon', slot: 0 } });
  const problem = compileEngineProblem(copy);
  assert.equal(problem.offerings.length, copy.assignments.length);
  const offering = problem.offerings.find((o) => o.offering_id === a.id);
  assert.deepEqual([offering.required_room_ids, offering.student_count, offering.fixed_time], [['R-101'], 31, ['Mon', 0]]);
  assert.deepEqual([problem.rules.short_day_hours, problem.rules.early_start_slot], [4, 1]);
  assert.equal(problem.rules.student_gap_target, 2);
});

test('priorities become engine weights and teacher fields reach the engine', () => {
  assert.equal(priorityWeights({}), null);
  assert.equal(activePreset(PRIORITY_PRESETS.students.values), 'students');
  assert.equal(priorityWeights({ gaps: 0 }).s1_gap, 0);
  assert.equal(priorityWeights({ gaps: 0.5 }).s20_weekly_gap_excess, 150);
  assert.equal(priorityWeights({ visiting: 2 }).s3_visiting_pref, 1000);
  assert.equal(priorityWeights({ earlyStart: 3 }).s19_early_start, 18);
  const copy = structuredClone(ds);
  copy.constraints.priorities = { idle: 3 };
  const t = copy.teachers[0];
  Object.assign(t, { theoryUnavailableDays: ['Mon'], typeUnavailable: { lab: [{ day: 'Tue', slots: [1] }] }, soft: { minimizeVisits: true, preferredSlots: [{ day: 'Wed', slots: [0] }] } });
  const problem = compileEngineProblem(normalizeDataset(copy));
  const prefs = problem.teachers.find((x) => x.teacher_id === t.id).preferences;
  assert.deepEqual(prefs.theory_unavailable_days, ['Mon']);
  assert.equal(prefs.type_unavailable.lab[0].day, 'Tue');
  assert.equal(prefs.minimize_visits, true);
  assert.equal(prefs.preferred_slots[0].day, 'Wed');
  assert.equal(problem.rules.weights.s17_teacher_idle, 18);
});

test('painting availability folds older day settings into one week', () => {
  const teacher = { id: 'T', availableWindows: [{ day: 'Mon', slots: [0, 1, 2] }], soft: { avoidDays: ['Mon'], avoidLate: true } };
  const paint = teacherPaint(ds.timeGrid, teacher);
  assert.equal(paint.get(cellKey('Tue', 0)), 'cannot');
  assert.equal(paint.get(cellKey('Mon', 0)), 'avoid');
  paint.set(cellKey('Tue', 0), 'prefer');
  paint.delete(cellKey('Mon', 1));
  const next = paintTeacher(ds.timeGrid, teacher, paint);
  assert.deepEqual(next.availableWindows, []);
  assert.deepEqual([...teacherPaint(ds.timeGrid, next)].sort(), [...paint].sort());
  const closed = ds.timeGrid.blocked.reduce((n, w) => n + w.slots.length, 0);
  assert.equal(openPeriods(ds.timeGrid, { soft: {} }), ds.timeGrid.days.length * ds.timeGrid.slots.length - closed);
});

test('lab-only painting does not block theory', () => {
  const paint = new Map([[cellKey('Mon', 0), 'cannot']]);
  const next = paintTeacher(ds.timeGrid, { id: 'T', soft: {}, labUnavailableDays: ['Fri'] }, paint, 'lab');
  assert.equal(next.typeUnavailable.lab[0].day, 'Mon');
  assert.ok(!next.labUnavailableDays);
  assert.equal(teacherPaint(ds.timeGrid, next).size, 0);
});

test('allocation CSV handles quotes and reports every bad row', () => {
  const input = 'id,courseId,teacherId,sectionIds,studentCount,roomLock\r\nA1,"CS, 101",T1,S1|S2,35,R1|R2\r\n';
  const [row] = parseAssignmentCSV(input);
  assert.equal(row.courseId, 'CS, 101');
  assert.deepEqual(row.sectionIds, ['S1', 'S2']);
  assert.throws(() => parseAssignmentCSV(`${input}A1,C,T,S,3,R\n`), /duplicate assignment ID/);
  assert.throws(() => parseAssignmentCSV('id,courseId,teacherId,sectionIds\nA1,"unfinished,T,S'), /Unclosed/);
  assert.ok(toCSV([['=1+1']]).startsWith("'="));
});

test('availability rows apply type-specific windows and report every bad row', () => {
  const teacher = ds.teachers[0].id;
  const rows = [AVAILABILITY_HEADERS, [teacher, 'unavailable', 'lab', 'mon', '1|2', 'x'], [teacher, 'prefer', 'all', 'Tue', 'all', '']];
  const before = JSON.stringify(ds);
  const [updated] = applyAvailabilityRows(ds, rows);
  assert.deepEqual(updated.typeUnavailable.lab[0].slots, [0, 1]);
  assert.equal(updated.soft.preferredSlots[0].slots.length, ds.timeGrid.slots.length);
  assert.equal(JSON.stringify(ds), before);
  assert.throws(() => applyAvailabilityRows(ds, [AVAILABILITY_HEADERS, ['nobody', 'unavailable', 'all', 'Mon', '1', ''],
    [teacher, 'maybe', 'all', 'Mon', '99', '']]), (e) => /Row 2/.test(e.message) && /Row 3/.test(e.message));
  assert.deepEqual(parseCSVRows('a,b\n"1,5",2\n')[1], ['1,5', '2']);
});

test('the department workbook round-trips without changing the engine problem', () => {
  for (const mode of ['merge', 'replace']) {
    const result = readDataWorkbook(dataSheets(ds), ds, mode);
    assert.deepEqual(result.problems, []);
    const a = compileEngineProblem(ds), b = compileEngineProblem(result.dataset);
    assert.deepEqual(b.offerings, a.offerings);
    assert.deepEqual(b.courses, a.courses);
    assert.deepEqual(b.rooms, a.rooms);
    const cannot = (d) => d.teachers.map((t) => [...teacherPaint(d.timeGrid, t)].sort());
    assert.deepEqual(cannot(result.dataset), cannot(ds));
  }
});

test('workbook problems name the sheet and row and import nothing', () => {
  const sheets = dataSheets(ds);
  const rooms = sheets.find((s) => s.name === 'Rooms');
  rooms.rows[2][3] = 'many';
  const result = readDataWorkbook(sheets, ds);
  assert.ok(!result.dataset);
  assert.match(result.problems[0], /^Rooms row 3: capacity/);
  const allocations = dataSheets(ds);
  allocations.find((s) => s.name === 'Allocations').rows[1][2] = 'nobody';
  assert.match(readDataWorkbook(allocations, ds).problems.join(' '), /unknown teacher nobody/);
});

test('quality report names who is affected', () => {
  const { sessions } = sample();
  const report = qualityReport(ds, sessions);
  assert.deepEqual(report.map((l) => l.key), ['fiveDay', 'longGaps', 'weeklyGaps', 'lateShort', 'wishes', 'idle', 'lastPeriod']);
  assert.ok(qualityMetrics(ds, sessions).weeklyGaps >= 0);
  const gapLine = report.find((l) => l.key === 'weeklyGaps');
  assert.equal(gapLine.target, Number(ds.constraints.studentGapTarget));
  const bad = structuredClone(sessions);
  const target = bad[0];
  const section = target.sectionIds[0];
  const day = bad.filter((s) => s.sectionIds.includes(section) && s.day === target.day);
  // Push the whole of one short day to the afternoon.
  day.forEach((s, i) => { s.startSlot = 6 + i; s.slots = [6 + i]; s.duration = 1; });
  const late = qualityReport(ds, day).find((l) => l.key === 'lateShort');
  assert.equal(late.rows[0].id, section);
  assert.match(late.rows[0].detail, /starting 14:30/);
});

test('comparison and exports describe the same timetable', () => {
  const { sessions } = sample();
  const moved = structuredClone(sessions);
  moved[0].roomId = 'elsewhere';
  const diff = compareSnapshots({ dataset: ds, schedule: { sessions } }, { dataset: ds, schedule: { sessions: moved } });
  assert.equal(diff.moved.length, 1);
  assert.equal(diff.added.length + diff.removed.length, 0);
  assert.ok(qualityMetrics(ds, sessions).teacherDays > 0);
  const sheets = workbookSheets(ds, { sessions }, { status: 'Published' });
  assert.deepEqual(sheets.map((x) => x.name), ['Department', 'Sections', 'Teachers', 'Rooms', 'Class list', 'Summary']);
  assert.equal(sessionRows(ds, sessions).length, sessions.reduce((n, x) => n + x.sectionIds.length, 0) + 1);
  assert.equal(tablesFor(ds, sessions, 'section').length, ds.sections.length);
  assert.equal(tablesFor(ds, sessions, 'department').length, ds.timeGrid.days.length);
  assert.match(sheets[0].rows[1][0], /Published/);
});

test('merged cells in the exports cover exactly the hours of the classes', () => {
  const { sessions } = sample();
  const section = ds.sections[0].id;
  const [table] = tablesFor(ds, sessions, 'section', [section]);
  const hours = table.rows.flatMap((r) => r.cells).filter((c) => c && ['lecture', 'lab'].includes(c.style)).reduce((n, c) => n + c.span, 0);
  assert.equal(hours, sessions.filter((s) => s.sectionIds.includes(section)).reduce((n, s) => n + s.duration, 0));
});

test('a result that moves a kept class or repeats one is refused', () => {
  const { sessions } = sample();
  const moved = structuredClone(sessions);
  moved[0].roomId = 'elsewhere';
  assert.equal(changedSessions(sessions, moved).length, 1);
  assert.throws(() => assertKept(sessions, moved, [sessions[0].id]), /Nothing was changed/);
  assert.throws(() => assertKept(sessions, [...sessions, sessions[0]], []), /Nothing was changed/);
  assertKept(sessions, moved, [sessions[1].id]);
});

test('a timetable saved by an earlier version still opens', () => {
  const old = { sessions: schedule.sessions.map(({ offeringId, blockIndex, ...rest }) => rest) };
  const { sessions, missing, removed } = reconcile(ds, old);
  assert.deepEqual([sessions.length, missing.length, removed], [schedule.sessions.length, 0, 0]);
});

test('every change can be undone, and a failed change leaves nothing behind', () => {
  state.dataset = structuredClone(ds);
  state.schedule = structuredClone(schedule);
  const before = state.dataset.assignments.length;
  assert.equal(commit('nothing', () => {}), false);
  assert.throws(() => commit('bad', () => { state.dataset.assignments = []; throw new Error('stop'); }), /stop/);
  assert.equal(state.dataset.assignments.length, before);
  removeEntities('sections', [ds.sections[0].id]);
  assert.ok(state.dataset.assignments.length < before);
  assert.ok(reconcile(state.dataset, state.schedule).removed > 0);
  undo();
  assert.equal(state.dataset.assignments.length, before);
});

let failed = 0;
for (const { name, fn } of tests) {
  try {
    fn();
    console.log(`  ✓ ${name}`);
  } catch (err) {
    failed++;
    console.error(`  ✗ ${name}`);
    console.error(err);
  }
}
console.log(`\n${tests.length - failed}/${tests.length} frontend checks passed`);
// The store saves on a short timer; end here so nothing keeps Node open.
process.exit(failed ? 1 : 0);
