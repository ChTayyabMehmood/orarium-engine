/* Lightweight executable checks for the browser-side scheduler and data layer.
 * Run with: node frontend/tests/engine.test.mjs */

import assert from 'node:assert/strict';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { expandSessions, generateSchedule, repairSchedule, repairBlockedLocks, repairPreservesScope, validateSessions, patternFor } from '../js/scheduler.mjs';
import { parseAssignmentCSV, parseCSVRows, applyAvailabilityRows, AVAILABILITY_HEADERS } from '../js/csv.mjs';
import { priorityWeights, activePreset, PRIORITY_PRESETS } from '../js/priorities.mjs';
import { qualityMetrics, compareSnapshots } from '../js/quality.mjs';
import { workbookSheets, timetableGrids } from '../js/exports.mjs';
import { acceptCandidate, changedSessions, keyText } from '../js/schedule-ops.mjs';
import { parseTeachingGrid } from '../js/grid.mjs';
import {
  normalizeDataset, normalizeCourse, detectImportKind, compileEngineProblem, compileSolveRequest, exportCSV,
  normalizeScheduleResponse, validateDataset, datasetSignature, importJSON, state, DEFAULT_TIME_GRID,
} from '../js/store.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const seed = JSON.parse(fs.readFileSync(join(here, '..', 'data', 'seed.json'), 'utf8'));
const ds = normalizeDataset(seed);
// The seed has no enrollment counts for shared electives. For the generation
// fixture, use explicit test-only estimates; real users must enter actual counts.
ds.assignments.filter((a) => a.sectionIds.length > 1).forEach((a) => {
  a.studentCount = Math.max(...a.sectionIds.map((sid) => ds.sections.find((s) => s.id === sid).strength));
});

const tests = [];
const test = (name, fn) => tests.push({ name, fn });

test('assignment CSV handles quoted fields and reports invalid rows', () => {
  const input = 'id,courseId,teacherId,sectionIds,studentCount,roomLock\r\nA1,"CS, 101",T1,S1|S2,35,R1|R2\r\n';
  const [row] = parseAssignmentCSV(input);
  assert.equal(row.courseId, 'CS, 101');
  assert.deepEqual(row.sectionIds, ['S1', 'S2']);
  assert.deepEqual(row.roomLock, ['R1', 'R2']);
  assert.throws(() => parseAssignmentCSV(input + 'A1,C,T,S,3,R\n'), /duplicate assignment ID/);
  assert.throws(() => parseAssignmentCSV('id,courseId,teacherId,sectionIds\nA1,"unfinished,T,S'), /Unclosed/);
  assert.throws(() => parseAssignmentCSV('id,courseId,teacherId,sectionIds,studentCount\nA1,C,T,S,0'), /positive/);
});

test('assignment CSV merge rejects broken relationships without changing state', () => {
  globalThis.localStorage ||= { setItem() {} };
  const previous = state.dataset;
  state.dataset = structuredClone(ds);
  const assignment = state.dataset.assignments[0];
  const course = state.dataset.courses.find((c) => c.id === assignment.courseId);
  assignment.blockPattern = patternFor(course, assignment);
  const line = `${assignment.id},${assignment.courseId},${assignment.teacherId},${assignment.sectionIds.join('|')},,\n`;
  const rows = parseAssignmentCSV(`id,courseId,teacherId,sectionIds,studentCount,roomLock\n${line}`);
  assert.equal(importJSON(rows, 'assignments', 'merge').ok, true);
  assert.deepEqual(state.dataset.assignments.find((a) => a.id === assignment.id).blockPattern, assignment.blockPattern);
  const before = JSON.stringify(state.dataset);
  rows[0].teacherId = 'missing';
  assert.equal(importJSON(rows, 'assignments', 'merge').ok, false);
  assert.equal(JSON.stringify(state.dataset), before);
  state.dataset = previous;
});

test('default teaching periods are one hour with no assumed blocked windows', () => {
  assert.deepEqual(DEFAULT_TIME_GRID.blocked, []);
  assert.equal(DEFAULT_TIME_GRID.slots[0].start, '08:30');
  assert.equal(DEFAULT_TIME_GRID.slots.at(-1).end, '17:30');
  for (const slot of DEFAULT_TIME_GRID.slots) {
    const minutes = (value) => Number(value.slice(0, 2)) * 60 + Number(value.slice(3, 5));
    assert.equal(minutes(slot.end) - minutes(slot.start), 60);
  }
});

test('teaching grid parses approved windows and rejects invalid periods', () => {
  const input = { daysText: 'Mon,Tue,Fri', periodsText: '08:30-09:30\n09:30-10:30\n10:30-11:30', labsText: '1|2|3', blockedText: 'Fri,2|3,Prayer' };
  const grid = parseTeachingGrid(input);
  assert.deepEqual(grid.labWindows, [[0, 1, 2]]);
  assert.deepEqual(grid.blocked, [{day:'Fri', slots:[1,2], reason:'Prayer'}]);
  assert.throws(() => parseTeachingGrid({...input, periodsText:'08:30-09:00'}), /one hour/);
  assert.throws(() => parseTeachingGrid({...input, periodsText:'08:30-09:30\n10:00-11:00'}), /preceding period/);
  assert.throws(() => parseTeachingGrid({...input, labsText:'1|3|2'}), /consecutive/);
  assert.throws(() => parseTeachingGrid({...input, blockedText:'Wed,1,Meeting'}), /Blocked window/);
});

test('normalizer keeps SEN 320 theory and lab identities separate', () => {
  const theory = ds.assignments.find((a) => a.id === 'OFF-BSCS-S8A-SEN320');
  const lab = ds.assignments.find((a) => a.id === 'OFF-BSCS-S6A-SEN320(Lab)');
  assert.equal(theory.courseId, 'SEN 320');
  assert.ok(lab, 'expected a separate SEN 320 lab assignment');
  assert.equal(lab.courseId, 'SEN 320 (Lab)');
});

test('normalizer expands to the expected session count', () => {
  assert.equal(ds.assignments.length, 180);
  assert.equal(expandSessions(ds).length, 245);
});

test('import detection distinguishes a single entity list from a full dataset', () => {
  assert.equal(detectImportKind({ teachers: [{ id: 'T1', name: 'A', role: 'regular' }] }), 'teachers');
  assert.equal(detectImportKind({ rooms: [{ id: 'R1', name: 'R1', type: 'lab', capacity: 30 }] }), 'rooms');
  assert.equal(detectImportKind({ courses: [{ id: 'C1', code: 'CS 1', contactHours: 3, type: 'lecture' }] }), 'courses');
  assert.equal(detectImportKind(seed), 'full');
});

test('normalization keeps incomplete assignments visible as validation errors', () => {
  const data = structuredClone(seed);
  data.assignments.push({ id: 'broken', courseId: 'CSC 113', sectionIds: [] });
  const normalized = normalizeDataset(data);
  assert.ok(normalized.assignments.some((a) => a.id === 'broken'));
  assert.ok(validateDataset(normalized).errors.some((error) => error.message.includes('missing teacher')));
  assert.ok(validateDataset(normalized).errors.some((error) => error.message.includes('no sections')));
});

test('engine problem preserves the full block count and room locks', () => {
  const engine = compileEngineProblem(ds);
  assert.equal(engine.offerings.length, 180);
  assert.equal(engine.offerings.reduce((n, o) => n + o.block_pattern.length, 0), 245);
  const hardware = engine.courses.filter((c) => ['GSL 113', 'CEL 122'].includes(c.code));
  assert.ok(hardware.length >= 2);
  assert.ok(hardware.every((c) => c.required_room_ids.includes('E-L')));
});

test('solve request is complete and uses the configured seed', () => {
  const request = compileSolveRequest(ds, { mode: 'mock', timeLimitSec: 45, seed: 7 });
  assert.equal(request.schema, 'orarium.solve.request.v1');
  assert.equal(request.assignments.length, 180);
  assert.equal(request.options.seed, 7);
  assert.equal(request.options.timeLimitSec, 45);
});

test('shared attendance is preserved for the engine and checked against room capacity', () => {
  const shared = ds.assignments.find((a) => a.sectionIds.length > 1);
  const engine = compileEngineProblem(ds);
  assert.equal(engine.offerings.find((o) => o.offering_id === shared.id).student_count, shared.studentCount);
  const copy = structuredClone(ds);
  const target = copy.assignments.find((a) => a.id === shared.id);
  target.studentCount = 10000;
  assert.ok(validateDataset(copy).errors.some((e) => e.message.includes('No eligible room')));
});

test('allocation room restrictions survive normalization and constrain preview and engine', () => {
  const copy = structuredClone(ds);
  const assignment = copy.assignments.find((a) => a.sectionIds.length === 1 && copy.courses.find((c) => c.id === a.courseId).type === 'lecture');
  const allowed = copy.rooms.find((r) => r.type === 'lecture' && r.capacity >= copy.sections.find((s) => s.id === assignment.sectionIds[0]).strength);
  const other = copy.rooms.find((r) => r.type === 'lecture' && r.id !== allowed.id);
  assignment.roomLock = [allowed.id];
  const normalized = normalizeDataset(copy);
  assert.deepEqual(normalized.assignments.find((a) => a.id === assignment.id).roomLock, [allowed.id]);
  assert.deepEqual(compileEngineProblem(normalized).offerings.find((o) => o.offering_id === assignment.id).required_room_ids, [allowed.id]);
  const session = expandSessions(normalized).find((s) => s.assignmentId === assignment.id);
  Object.assign(session, { day: 'Tue', startSlot: 0, slots: Array.from({ length: session.duration }, (_, i) => i), roomId: other.id });
  assert.ok(validateSessions(normalized, [session], normalized.constraints).violations.some((v) => v.type === 'OFFERING_ROOM_LOCK'));
});

test('empty allocation room restrictions preserve older timetable signatures', () => {
  const legacy = structuredClone(ds);
  legacy.assignments.forEach((a) => delete a.roomLock);
  const normalized = normalizeDataset(legacy);
  assert.equal(datasetSignature(legacy), datasetSignature(normalized));
  normalized.assignments[0].roomLock = [normalized.rooms[0].id];
  assert.notEqual(datasetSignature(legacy), datasetSignature(normalized));
});

test('pinned sessions are preserved and unsupported constraints are reported', () => {
  const copy = structuredClone(ds);
  const assignment = copy.assignments[0];
  assignment.pinned = { day: 'Mon', slot: 0 };
  assert.deepEqual(compileEngineProblem(copy).offerings[0].fixed_time, ['Mon', 0]);
  const session = expandSessions(copy).find((s) => s.assignmentId === assignment.id && s.blockIndex === 0);
  session.day = 'Tue'; session.startSlot = 0; session.slots = Array.from({ length: session.duration }, (_, i) => i);
  assert.ok(validateSessions(copy, [session], copy.constraints).violations.some((v) => v.type === 'FIXED_TIME'));
  assignment.coTeacherIds = ['another'];
  assert.ok(validateDataset(copy).errors.some((e) => e.message.includes('Co-teachers')));
});

test('imported teacher availability reaches both preview validation and Python payload', () => {
  const copy = structuredClone(ds);
  const teacher = copy.teachers[0];
  teacher.availableWindows = [{ day: 'Tue', slots: [0, 1], reason: 'Campus' }];
  const expected = expandSessions(copy).find((s) => s.teacherId === teacher.id);
  assert.ok(expected);
  expected.day = 'Mon'; expected.startSlot = 0;
  expected.slots = Array.from({ length: expected.duration }, (_, i) => i);
  assert.ok(validateSessions(copy, [expected], copy.constraints).violations.some((v) => v.type === 'TEACHER_UNAVAILABLE'));
  assert.deepEqual(compileEngineProblem(copy).teachers.find((t) => t.teacher_id === teacher.id).available_windows[0].slots, [0, 1]);
});

test('lab-only days reach the engine and preview validation without blocking theory', () => {
  const copy = structuredClone(ds);
  const assignment = copy.assignments.find((a) => copy.courses.find((c) => c.id === a.courseId).type === 'lab');
  const teacher = copy.teachers.find((t) => t.id === assignment.teacherId);
  teacher.labUnavailableDays = ['Mon'];
  teacher.soft.avoidLabDays = ['Tue'];
  const normalized = normalizeDataset(copy);
  const payload = compileEngineProblem(normalized).teachers.find((t) => t.teacher_id === teacher.id);
  assert.deepEqual(payload.preferences.lab_unavailable_days, ['Mon']);
  assert.deepEqual(payload.preferences.avoid_lab_days, ['Tue']);
  const session = expandSessions(normalized).find((s) => s.assignmentId === assignment.id);
  Object.assign(session, { day: 'Mon', startSlot: 0, slots: [0, 1, 2], roomId: normalized.rooms.find((r) => r.type === 'lab').id });
  assert.ok(validateSessions(normalized, [session], normalized.constraints).violations.some((v) => v.type === 'TEACHER_LAB_UNAVAILABLE'));
});

test('same-day course sessions can be configured as a preference', () => {
  const offering = ds.assignments.find((a) => patternFor(ds.courses.find((c) => c.id === a.courseId), a).length > 1);
  const sessions = expandSessions(ds).filter((s) => s.assignmentId === offering.id).slice(0, 2);
  sessions.forEach((s, i) => {
    s.day = 'Tue'; s.startSlot = i * 3; s.slots = Array.from({ length: s.duration }, (_, n) => s.startSlot + n);
  });
  assert.ok(validateSessions(ds, sessions, { ...ds.constraints, hardCourseSpread: true }).violations.some((v) => v.type === 'SPLIT_DAYS'));
  assert.ok(!validateSessions(ds, sessions, { ...ds.constraints, hardCourseSpread: false }).violations.some((v) => v.type === 'SPLIT_DAYS'));
});

const generated = generateSchedule(ds, { ...ds.constraints, seed: 42, restarts: 8 });

test('local scheduler places every session with no hard violations', () => {
  assert.equal(generated.sessions.length, 245);
  assert.equal(generated.unassigned.length, 0);
  assert.equal(generated.violations.length, 0);
});

test('local scheduler respects day limits and daily section load', () => {
  const sectionDays = new Map();
  const sectionDayHours = new Map();
  generated.sessions.forEach((s) => {
    s.sectionIds.forEach((sid) => {
      if (!sectionDays.has(sid)) sectionDays.set(sid, new Set());
      sectionDays.get(sid).add(s.day);
      const k = `${sid}|${s.day}`;
      sectionDayHours.set(k, (sectionDayHours.get(k) || 0) + s.duration);
    });
  });
  for (const days of sectionDays.values()) assert.ok(days.size <= ds.constraints.maxDaysPerSection);
  for (const hours of sectionDayHours.values()) assert.ok(hours <= ds.constraints.maxDailyHours);
});

test('local scheduler keeps hardware labs in E-L', () => {
  const hardware = generated.sessions.filter((s) => ['GSL 113', 'CEL 122'].includes(s.courseId));
  assert.ok(hardware.length > 0);
  assert.ok(hardware.every((s) => s.roomId === 'E-L'));
});

test('lunch preference reduces lunch crossings without losing sessions', () => {
  const lunch = generateSchedule(ds, { ...ds.constraints, seed: 42, restarts: 8, protectLunch: true });
  assert.equal(lunch.sessions.length, 245);
  assert.equal(lunch.unassigned.length, 0);
  assert.equal(lunch.violations.length, 0);
  const normalCrossings = generated.sessions.filter((s) => s.slots.includes(4)).length;
  const lunchCrossings = lunch.sessions.filter((s) => s.slots.includes(4)).length;
  assert.ok(lunchCrossings < normalCrossings, `${lunchCrossings} should be less than ${normalCrossings}`);
});

test('room-closure repair moves affected sessions out of the room', () => {
  const disruption = {
    type: 'room', id: 'F2', day: 'Tue', slots: [0, 1, 2, 3, 4, 5, 6, 7, 8], reason: 'maintenance',
  };
  const repaired = repairSchedule(ds, generated, disruption);
  assert.ok(repaired.moved.length > 0);
  assert.equal(repaired.unassigned.length, 0);
  assert.equal(repaired.violations.length, 0);
  assert.equal(repaired.sessions.filter((s) => s.roomId === 'F2' && s.day === 'Tue').length, 0);
  assert.ok(repairPreservesScope(generated.sessions, repaired.sessions, disruption));
  const affected = generated.sessions.find((s) => s.roomId === 'F2' && s.day === 'Tue');
  const protectedSession = generated.sessions.find((s) => s.id !== affected.id && !(s.roomId === 'F2' && s.day === 'Tue'));
  assert.equal(repairBlockedLocks({ ...generated, lockedSessions: [affected.id, protectedSession.id] }, disruption).length, 1);
  assert.equal(repairBlockedLocks({ ...generated, lockedSessions: [protectedSession.id] }, disruption).length, 0);
  const altered = structuredClone(repaired.sessions);
  const protectedCopy = altered.find((s) => s.id === protectedSession.id);
  protectedCopy.day = protectedCopy.day === 'Mon' ? 'Wed' : 'Mon';
  assert.equal(repairPreservesScope(generated.sessions, altered, disruption), false);
});

test('teacher and time belong to the offering, not the course', () => {
  const course = ds.courses.find((c) => c.code === 'CSC 113');
  assert.ok(course);
  for (const field of ['teacherId', 'teacher', 'day', 'slots', 'roomId', 'startSlot']) {
    assert.ok(!(field in course), `course must not own ${field}`);
  }
  const offerings = ds.assignments.filter((a) => a.courseId === course.id);
  assert.ok(offerings.length >= 2, 'expected the same course taught to multiple sections');
  const teachers = new Set(offerings.map((a) => a.teacherId));
  assert.ok(teachers.size >= 2, 'expected different teachers for the same course');
  const sessions = generated.sessions.filter((s) => s.courseId === course.id);
  assert.ok(sessions.length >= 2);
  for (const s of sessions) {
    const offering = offerings.find((a) => a.id === s.assignmentId);
    assert.ok(offering, 'session must reference an offering');
    assert.equal(s.offeringId, offering.offeringId);
    assert.equal(s.teacherId, offering.teacherId);
    assert.deepEqual([...s.sectionIds].sort(), [...offering.sectionIds].sort());
  }
});

test('validator rejects a session whose teacher no longer matches its offering', () => {
  const original = generated.sessions.find((s) => s.courseId === 'CSC 113');
  const bad = structuredClone(original);
  bad.id = `${original.id}-BAD`;
  bad.teacherId = ds.teachers.find((t) => t.id !== bad.teacherId).id;
  const violations = validateSessions(ds, [original, bad], ds.constraints).violations;
  assert.ok(violations.some((v) => v.type === 'OFFERING_TEACHER_MISMATCH'));
});

test('lab courses are normalised and expanded to one fixed 3-hour block', () => {
  const normalized = normalizeCourse({ id: 'L1', code: 'CSL 999', title: 'Lab', type: 'lab', contactHours: 2 });
  assert.equal(normalized.contactHours, 3);
  assert.equal(normalized.requiredRoomType, 'lab');
  assert.deepEqual(patternFor(normalized, { blockPattern: [2, 1] }), [3]);
  const labSessions = generated.sessions.filter((s) => ds.courses.find((c) => c.id === s.courseId)?.type === 'lab');
  assert.ok(labSessions.length > 0);
  for (const s of labSessions) {
    assert.equal(s.duration, 3);
    assert.equal(s.slots.length, 3);
    assert.deepEqual(s.slots, [s.startSlot, s.startSlot + 1, s.startSlot + 2]);
    assert.ok(labWindows(ds.timeGrid).some((w) => w[0] === s.startSlot));
    assert.equal(ds.rooms.find((r) => r.id === s.roomId)?.type, 'lab');
  }
});

function labWindows(grid) {
  return (grid.labWindows || grid.lab_windows || []).map((w) => w.map(Number));
}

test('validator rejects split, short or off-window lab blocks', () => {
  const original = generated.sessions.find((s) => ds.courses.find((c) => c.id === s.courseId)?.type === 'lab');
  const short = structuredClone(original);
  short.id = `${original.id}-SHORT`;
  short.duration = 2;
  short.slots = [short.startSlot, short.startSlot + 1];
  const split = structuredClone(original);
  split.id = `${original.id}-SPLIT`;
  split.slots = [split.startSlot, split.startSlot + 2, split.startSlot + 3];
  const offWindow = structuredClone(original);
  offWindow.id = `${original.id}-OFFWINDOW`;
  offWindow.startSlot = 4;
  offWindow.slots = [4, 5, 6];
  const violations = validateSessions(ds, [short, split, offWindow], ds.constraints).violations;
  assert.ok(violations.some((v) => v.type === 'LAB_DURATION'));
  assert.ok(violations.some((v) => v.type === 'NON_CONTIGUOUS'));
  assert.ok(violations.some((v) => v.type === 'LAB_WINDOW'));
});

test('solver payloads carry explicit offering IDs and 3-hour lab patterns', () => {
  const request = compileSolveRequest(ds, stateSettings());
  const engine = compileEngineProblem(ds);
  const labCourse = ds.courses.find((c) => c.type === 'lab');
  const labOffering = ds.assignments.find((a) => a.courseId === labCourse.id);
  const sentOffering = request.assignments.find((a) => a.id === labOffering.id);
  assert.equal(sentOffering.offeringId, labOffering.id);
  assert.deepEqual(sentOffering.blockPattern, [3]);
  assert.deepEqual(engine.courses.find((c) => c.course_id === labCourse.id).block_pattern, [3]);
  assert.deepEqual(engine.offerings.find((o) => o.offering_id === labOffering.id).block_pattern, [3]);
});

function stateSettings() {
  return { mode: 'mock', timeLimitSec: 30, seed: 42 };
}

test('stale saved lab data is healed on load instead of blocking generation', () => {
  const stale = structuredClone(seed);
  const labCourse = stale.courses.find((c) => c.type === 'lab');
  const labAssignment = stale.assignments.find((a) => a.courseId === labCourse.id);
  labCourse.contactHours = 2;
  labAssignment.blockPattern = [2, 1];
  const healed = normalizeDataset(stale);
  assert.equal(healed.courses.find((c) => c.id === labCourse.id).contactHours, 3);
  assert.deepEqual(healed.assignments.find((a) => a.id === labAssignment.id).blockPattern, [3]);
  const errors = validateDataset(healed).errors.map((e) => e.message);
  assert.ok(!errors.some((m) => m.includes('Lab assignment') || m.includes('Lab courses')));
});

test('API responses cannot reassign an offering’s teacher or sections', () => {
  const offering = ds.assignments.find((a) => a.courseId === 'CSC 113');
  const response = {
    sessions: [{
      id: 'API-1', offeringId: offering.id, assignmentId: offering.id,
      courseId: 'WRONG', teacherId: 'WRONG', sectionIds: ['WRONG'],
      day: 'Mon', startSlot: 0, duration: 3, slots: [0, 1, 2], roomId: null,
    }],
  };
  const normalized = normalizeScheduleResponse(response, ds, 'api');
  assert.equal(normalized.sessions[0].teacherId, offering.teacherId);
  assert.equal(normalized.sessions[0].courseId, offering.courseId);
  assert.deepEqual(normalized.sessions[0].sectionIds, offering.sectionIds);
  assert.ok(normalized.unassigned.length > 0, 'missing API sessions must be reported');
});

test('API response must preserve each unique block index', () => {
  const data = structuredClone(ds);
  const assignment = data.assignments.find((a) => patternFor(data.courses.find((c) => c.id === a.courseId), a).length > 1);
  data.assignments = [assignment];
  assignment.blockPattern = [1, 1];
  const session = expandSessions(data)[0];
  Object.assign(session, { day: 'Mon', startSlot: 0, slots: [0], roomId: data.rooms.find((r) => r.type === 'lecture').id });
  const duplicate = { ...session, id: 'duplicate', day: 'Tue' };
  const result = normalizeScheduleResponse({ sessions: [session, duplicate] }, data);
  assert.ok(result.violations.some((v) => v.type === 'UNEXPECTED_BLOCK'));
  assert.equal(result.unassigned.length, 1);
});

test('CSV export contains one row per section-session', () => {
  const csv = exportCSV(ds, {
    sessions: generated.sessions, violations: [], unassigned: [],
  });
  const lines = csv.split('\n');
  assert.ok(lines.length > generated.sessions.length);
  assert.equal(lines[0], 'Section,Program,Course code,Course title,Teacher,Room,Day,Start,End,Duration (h),Type');
});

test('CSV export neutralizes spreadsheet formulas in names', () => {
  const copy = structuredClone(ds);
  const first = generated.sessions[0];
  copy.teachers.find((t) => t.id === first.teacherId).name = '=1+1';
  assert.ok(exportCSV(copy, { sessions: [first] }).includes("'=1+1"));
});

test('availability rows apply type-specific windows and report every bad row', () => {
  const teacher = ds.teachers[0].id;
  const rows = [AVAILABILITY_HEADERS, [teacher, 'unavailable', 'lab', 'mon', '1|2', 'x'], [teacher, 'avoid', 'theory', 'Tue', 'all', '']];
  const before = JSON.stringify(ds);
  const [updated] = applyAvailabilityRows(ds, rows);
  const first = Number(ds.timeGrid.slots[0].slot_id ?? ds.timeGrid.slots[0].id);
  assert.deepEqual(updated.typeUnavailable.lab[0].slots, [first, first + 1]);
  assert.equal(updated.soft.typeAvoid.theory[0].slots.length, ds.timeGrid.slots.length);
  assert.equal(JSON.stringify(ds), before);
  assert.throws(() => applyAvailabilityRows(ds, [AVAILABILITY_HEADERS, ['nobody', 'unavailable', 'all', 'Mon', '1', ''],
    [teacher, 'maybe', 'all', 'Mon', '99', '']]), (e) => /Row 2/.test(e.message) && /Row 3/.test(e.message));
  assert.deepEqual(parseCSVRows('a,b\n"1,5",2\n')[1], ['1,5', '2']);
});

test('priorities become engine weights and teacher availability fields reach the engine', () => {
  assert.equal(priorityWeights({}), null);
  assert.equal(activePreset(PRIORITY_PRESETS.students.values), 'students');
  assert.equal(priorityWeights({ gaps: 0 }).s1_gap, 0);
  const copy = structuredClone(ds);
  copy.constraints.priorities = { idle: 3 };
  Object.assign(copy.teachers[0], { theoryUnavailableDays: ['Mon'], typeUnavailable: { lab: [{ day: 'Tue', slots: [1] }] } });
  copy.teachers[0].soft = { ...copy.teachers[0].soft, minimizeVisits: true, avoidTheoryDays: ['Wed'] };
  const problem = compileEngineProblem(normalizeDataset(copy));
  const prefs = problem.teachers.find((t) => t.teacher_id === copy.teachers[0].id).preferences;
  assert.deepEqual(prefs.theory_unavailable_days, ['Mon']);
  assert.deepEqual(prefs.avoid_theory_days, ['Wed']);
  assert.equal(prefs.type_unavailable.lab[0].day, 'Tue');
  assert.equal(prefs.minimize_visits, true);
  assert.equal(problem.rules.weights.s17_teacher_idle, 18);
});

test('quality metrics, comparison and workbook sheets describe the same timetable', () => {
  const schedule = { sessions: generated.sessions };
  const moved = structuredClone(schedule);
  moved.sessions[0].roomId = 'elsewhere';
  const diff = compareSnapshots({ dataset: ds, schedule }, { dataset: ds, schedule: moved });
  assert.equal(diff.moved.length, 1);
  assert.equal(diff.added.length + diff.removed.length, 0);
  assert.ok(qualityMetrics(ds, schedule.sessions).teacherDays > 0);
  const sheets = workbookSheets(ds, schedule);
  assert.deepEqual(sheets.map((x) => x.name), ['Sessions', 'By section', 'By teacher', 'By room', 'Summary']);
  const rows = generated.sessions.reduce((n, x) => n + x.sectionIds.length, 0);
  assert.equal(sheets[0].rows.length, rows + 1);
  assert.equal(timetableGrids(ds, schedule.sessions, 'teacher')[0].rows.length, ds.timeGrid.slots.length);
});

test('a candidate that moves a protected session or loses completeness is refused', () => {
  const original = { sessions: generated.sessions, lockedSessions: [generated.sessions[0].id] };
  const candidate = () => ({ sessions: structuredClone(generated.sessions), violations: [], unassigned: [] });
  assert.equal(changedSessions(original, acceptCandidate(original, candidate(), original.sessions)).length, 0);
  const moved = candidate();
  moved.sessions[0].roomId = 'elsewhere';
  assert.throws(() => acceptCandidate(original, moved, [original.sessions[0]]), /original timetable was kept/);
  assert.throws(() => acceptCandidate(original, { ...candidate(), unassigned: [{}] }, []), /original timetable was kept/);
  assert.ok(keyText(original.sessions[0]));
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
if (failed) process.exit(1);
