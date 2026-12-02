/* Application state, persistence, validation, import normalisation and the
 * solve-request/engine-problem compilers. */

import { patternFor, scheduleStats, validateSessions } from './scheduler.mjs';
import { priorityWeights } from './priorities.mjs';

export const STORAGE_KEY = 'orarium.studio.v1';
export const SCHEMA = 'orarium.dataset.v1';

export const DEFAULT_TIME_GRID = {
  days: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'],
  slots: [
    { slot_id: 0, start: '08:30', end: '09:30' },
    { slot_id: 1, start: '09:30', end: '10:30' },
    { slot_id: 2, start: '10:30', end: '11:30' },
    { slot_id: 3, start: '11:30', end: '12:30' },
    { slot_id: 4, start: '12:30', end: '13:30' },
    { slot_id: 5, start: '13:30', end: '14:30' },
    { slot_id: 6, start: '14:30', end: '15:30' },
    { slot_id: 7, start: '15:30', end: '16:30' },
    { slot_id: 8, start: '16:30', end: '17:30' },
  ],
  labWindows: [[0, 1, 2], [3, 4, 5], [6, 7, 8]],
  blocked: [],
};

export const DEFAULT_CONSTRAINTS = {
  maxDaysPerSection: 4,
  minDaysPerSection: 4,
  maxDailyHours: 7,
  maxTeacherDailyHours: 5,
  gapTarget: 1,
  enforceFourDay: false,
  protectLunch: false,
  hardCourseSpread: true,
  solver: { mode: 'mock', endpoint: '/api/solve', timeLimitSec: 30, seed: 42 },
};

export const ds = () => state.dataset;
export const state = {
  dataset: null,
  schedule: null,
  settings: { mode: 'api', endpoint: '/api/solve', token: '', timeLimitSec: 30, seed: 42, fallbackMock: false },
  source: 'seed',
  loadedAt: null,
};

export const KINDS = {
  teachers: { label: 'Teacher', plural: 'Teachers', prefix: 'T' },
  rooms: { label: 'Room', plural: 'Rooms', prefix: 'R' },
  courses: { label: 'Course', plural: 'Courses', prefix: 'C' },
  sections: { label: 'Section', plural: 'Sections', prefix: 'S' },
  assignments: { label: 'Assignment', plural: 'Assignments', prefix: 'A' },
};

/* ------------------------------------------------------------------ */
/* Utilities                                                           */
/* ------------------------------------------------------------------ */
export const arr = (v) => (Array.isArray(v) ? v : v == null || v === '' ? [] : [v]);
export const clone = (v) => (typeof structuredClone === 'function' ? structuredClone(v) : JSON.parse(JSON.stringify(v)));
const str = (v) => (v == null ? '' : String(v).trim());
const pick = (o, ...keys) => {
  for (const k of keys) {
    if (o && o[k] !== undefined && o[k] !== null && o[k] !== '') return o[k];
  }
  return undefined;
};
const num = (v, fallback = 0) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : fallback;
};

export function simpleHash(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(36);
}

export function slug(text, prefix = 'X') {
  const s = str(text).toUpperCase().replace(/[^A-Z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  return s ? `${prefix}-${s}` : `${prefix}-${Math.random().toString(36).slice(2, 7).toUpperCase()}`;
}

export function makeId(kind, text, existing = []) {
  const prefix = KINDS[kind]?.prefix || 'X';
  const base = slug(text, prefix);
  const used = new Set(existing);
  if (!used.has(base)) return base;
  let i = 2;
  while (used.has(`${base}-${i}`)) i++;
  return `${base}-${i}`;
}

export const slotId = (s) => Number(s.id ?? s.slot_id ?? 0);
export const slotTime = (grid, id) => {
  const s = grid.slots.find((x) => slotId(x) === Number(id));
  return s || { start: '—', end: '—' };
};
export const labWindows = (grid) => (grid.labWindows || grid.lab_windows || []).map((w) => arr(w).map(Number));
export const blockedWindows = (grid) => (grid.blocked || []).map((w) => ({ day: w.day, slots: arr(w.slots).map(Number), reason: w.reason || '' }));

export function datasetSignature(ds = state.dataset) {
  if (!ds) return '';
  return simpleHash(JSON.stringify({
    teachers: ds.teachers, rooms: ds.rooms, courses: ds.courses,
    sections: ds.sections, assignments: ds.assignments.map((assignment) => {
      // Empty allocation restrictions have the same meaning as older saved
      // datasets that predate this field; keep their timetable signatures valid.
      if (assignment.roomLock?.length) return assignment;
      const { roomLock, ...legacyAssignment } = assignment;
      return legacyAssignment;
    }),
    constraints: ds.constraints, timeGrid: ds.timeGrid,
  }));
}

export function isScheduleStale() {
  if (!state.schedule) return true;
  return state.schedule.datasetSignature !== datasetSignature();
}

/* ------------------------------------------------------------------ */
/* Loading / persistence                                               */
/* ------------------------------------------------------------------ */
/* The newest server-side snapshot, used when this browser has no saved work. */
async function latestSavedVersion() {
  try {
    const listing = await fetch('/api/versions', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null));
    const newest = listing?.versions?.[0];
    if (!newest) return null;
    const snapshot = await fetch(`/api/versions/${newest.id}`, { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null));
    return snapshot?.dataset ? { ...snapshot, savedAt: newest.created } : null;
  } catch {
    return null;
  }
}

export async function loadState({ recover = true } = {}) {
  let saved = null;
  try {
    saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
  } catch {
    saved = null;
  }
  let recovered = false;
  if (!saved?.dataset && recover) {
    saved = await latestSavedVersion();
    recovered = Boolean(saved);
  }
  if (saved?.dataset) {
    // Saved state may come from an older build where lab sessions were split
    // or contact hours differed. Re-normalise on load so historical data is
    // healed instead of blocking a fresh run.
    state.dataset = normalizeDataset(saved.dataset);
    state.schedule = saved.schedule || null;
    if (state.schedule) state.schedule.violations = validateSessions(state.dataset, state.schedule.sessions || [], state.dataset.constraints).violations;
    state.settings = { ...state.settings, ...(saved.settings || {}) };
    state.source = recovered ? 'recovered' : 'local';
    state.loadedAt = saved.savedAt || null;
    if (state.schedule && !state.schedule.datasetSignature) {
      state.schedule.datasetSignature = datasetSignature();
    }
    if (recovered) persist();
    return state;
  }
  const [dataset, schedule] = await Promise.all([
    fetch('data/seed.json', { cache: 'no-store' }).then((r) => {
      if (!r.ok) throw new Error(`seed dataset: HTTP ${r.status}`);
      return r.json();
    }),
    fetch('data/seed-schedule.json', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).catch(() => null),
  ]);
  state.dataset = normalizeDataset(dataset);
  state.schedule = schedule ? { ...schedule, datasetSignature: datasetSignature() } : null;
  if (state.schedule) state.schedule.violations = validateSessions(state.dataset, state.schedule.sessions || [], state.dataset.constraints).violations;
  state.source = 'seed';
  state.loadedAt = new Date().toISOString();
  persist();
  return state;
}

let persistTimer = null;
const persistListeners = new Set();
export const onPersist = (listener) => persistListeners.add(listener);

export function persist() {
  if (!state.dataset) return;
  persistListeners.forEach((listener) => listener());
  clearTimeout(persistTimer);
  persistTimer = setTimeout(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({
        dataset: state.dataset,
        schedule: state.schedule,
        settings: state.settings,
        savedAt: new Date().toISOString(),
      }));
    } catch (err) {
      console.warn('Could not persist studio state', err);
    }
  }, 160);
}

export function resetState() {
  localStorage.removeItem(STORAGE_KEY);
  state.dataset = null;
  state.schedule = null;
  state.settings = { mode: 'api', endpoint: '/api/solve', token: '', timeLimitSec: 30, seed: 42, fallbackMock: false };
  state.source = 'seed';
  return loadState({ recover: false });
}

export function clearDataset() {
  state.dataset = normalizeDataset({
    schema: SCHEMA,
    meta: { name: 'Untitled term', term: '', institution: '' },
    timeGrid: clone(DEFAULT_TIME_GRID),
    teachers: [], rooms: [], courses: [], sections: [], assignments: [],
    constraints: clone(DEFAULT_CONSTRAINTS),
  });
  state.schedule = null;
  state.source = 'empty';
  state.loadedAt = new Date().toISOString();
  persist();
}

export function markDirty() {
  persist();
}

/* ------------------------------------------------------------------ */
/* Dataset normalisation                                               */
/* ------------------------------------------------------------------ */
export function normalizeDataset(raw) {
  const src = raw?.dataset || raw?.data || raw || {};
  const timeGrid = normalizeTimeGrid(src.timeGrid || src.time_grid || src.grid || DEFAULT_TIME_GRID);
  const teachers = arr(src.teachers).map(normalizeTeacher).filter((t) => t.name || t.id);
  const rooms = arr(src.rooms || src.labs).map(normalizeRoom).filter((r) => r.name || r.id);
  const courses = arr(src.courses).map(normalizeCourse).filter((c) => c.code || c.id);
  const sections = arr(src.sections || src.batches).map(normalizeSection).filter((s) => s.label || s.id);
  const assignments = arr(src.assignments || src.offerings).map(normalizeAssignment);
  const ds = {
    schema: SCHEMA,
    meta: {
      name: src.meta?.name || src.name || '',
      institution: src.meta?.institution || src.institution || '',
      term: src.meta?.term || src.term || '',
      source: src.meta?.source || src.source || '',
      notes: src.meta?.notes || '',
      updatedAt: new Date().toISOString(),
    },
    timeGrid,
    teachers, rooms, courses, sections, assignments,
    constraints: { ...DEFAULT_CONSTRAINTS, ...(src.constraints || {}), solver: { ...DEFAULT_CONSTRAINTS.solver, ...(src.constraints?.solver || src.solver || {}) } },
  };
  // Resolve assignment references by id, code, label or name after the entity lists are normalised.
  const courseBy = indexBy(ds.courses, ['id', 'code', 'title']);
  const teacherBy = indexBy(ds.teachers, ['id', 'name']);
  const sectionBy = indexBy(ds.sections, ['id', 'label']);
  ds.assignments = ds.assignments.map((a) => {
    const course = courseBy.get(String(a.courseId)) || courseBy.get(String(a.courseId).toUpperCase());
    const teacher = teacherBy.get(String(a.teacherId)) || teacherBy.get(String(a.teacherId).toLowerCase());
    const sectionIds = arr(a.sectionIds).map((s) => sectionBy.get(String(s))?.id || sectionBy.get(String(s).toUpperCase())?.id || String(s));
    const offeringId = str(a.offeringId) || str(a.id) || `A-${simpleHash(`${course?.id || a.courseId}|${a.teacherId}|${sectionIds.join(',')}`).toUpperCase()}`;
    return {
      ...a,
      id: offeringId,
      offeringId,
      courseId: course?.id || str(a.courseId),
      teacherId: teacher?.id || str(a.teacherId),
      sectionIds: [...new Set(sectionIds.filter(Boolean))],
      kind: a.kind || course?.type || 'lecture',
      blockPattern: course?.type === 'lab' ? [3] : a.blockPattern || [],
    };
  });
  return ds;
}

function indexBy(items, fields) {
  const map = new Map();
  // First match wins. IDs are inserted before codes/titles, and a shorter
  // course ID such as "SEN 320" must not be overwritten by "SEN 320 (Lab)".
  items.forEach((item) => fields.forEach((f) => {
    if (item[f] != null && item[f] !== '' && !map.has(String(item[f]))) map.set(String(item[f]), item);
  }));
  return map;
}

function normalizeTimeGrid(grid) {
  const slots = arr(grid.slots).map((s, i) => ({ slot_id: slotId(s) || i, start: str(s.start) || '—', end: str(s.end) || '—' }));
  return {
    days: arr(grid.days).length ? arr(grid.days).map(String) : [...DEFAULT_TIME_GRID.days],
    slots: slots.length ? slots : clone(DEFAULT_TIME_GRID.slots),
    labWindows: labWindows(grid).length ? labWindows(grid) : clone(DEFAULT_TIME_GRID.labWindows),
    blocked: blockedWindows(grid),
  };
}

function normalizeWindow(w) {
  if (!w || !w.day) return null;
  const slots = arr(w.slots ?? w.slot ?? w.periods).map(Number).filter((n) => Number.isFinite(n));
  return { day: String(w.day), slots: slots.length ? slots : [0, 1, 2, 3, 4, 5, 6, 7, 8], reason: str(w.reason || w.label || w.note || '') };
}

const TYPE_SCOPES = ['lab', 'theory'];
function normalizeTypeWindows(value) {
  const out = Object.fromEntries(TYPE_SCOPES
    .map((scope) => [scope, arr(value?.[scope]).map(normalizeWindow).filter(Boolean)])
    .filter(([, windows]) => windows.length));
  return Object.keys(out).length ? out : null;
}

export function normalizeTeacher(t = {}) {
  const name = str(pick(t, 'name', 'fullName', 'full_name', 'teacherName', 'teacher_name'));
  const id = str(pick(t, 'id', 'teacherId', 'teacher_id', 'code')) || slug(name, 'T');
  const roleRaw = str(pick(t, 'role', 'type', 'employment')).toLowerCase();
  const role = /visit|vfm|adjunct|part/.test(roleRaw) ? 'visiting' : 'regular';
  const softRaw = t.soft || t.preferences || {};
  const typeUnavailable = normalizeTypeWindows(t.typeUnavailable || t.type_unavailable);
  const typeAvoid = normalizeTypeWindows(softRaw.typeAvoid || softRaw.type_avoid);
  const theoryOff = arr(t.theoryUnavailableDays || t.theory_unavailable_days).map(String);
  const theoryAvoid = arr(softRaw.avoidTheoryDays || softRaw.avoid_theory_days).map(String);
  return {
    id,
    name: name || id,
    role,
    ...(typeUnavailable ? { typeUnavailable } : {}),
    ...(theoryOff.length ? { theoryUnavailableDays: theoryOff } : {}),
    maxWeeklyHours: num(pick(t, 'maxWeeklyHours', 'max_weekly_hours', 'weeklyHours', 'cap'), role === 'visiting' ? 8 : 15),
    maxDailyHours: num(pick(t, 'maxDailyHours', 'max_daily_hours', 'dailyHours'), 5),
    availableWindows: arr(pick(t, 'availableWindows', 'available_windows')).map(normalizeWindow).filter(Boolean),
    hardUnavailable: arr(pick(t, 'hardUnavailable', 'unavailable', 'busy', 'hard_unavailable')).map(normalizeWindow).filter(Boolean),
    ...(arr(t.labUnavailableDays || t.lab_unavailable_days).length ? { labUnavailableDays: arr(t.labUnavailableDays || t.lab_unavailable_days).map(String) } : {}),
    soft: {
      avoidDays: arr(softRaw.avoidDays || softRaw.avoid_days).map(String),
      preferDays: arr(softRaw.preferDays || softRaw.preferredDays || softRaw.prefer_days).map(String),
      avoidSlots: arr(softRaw.avoidSlots || softRaw.avoid_slots).map(normalizeWindow).filter(Boolean),
      avoidEarly: Boolean(softRaw.avoidEarly ?? softRaw.avoid_early),
      avoidLate: Boolean(softRaw.avoidLate ?? softRaw.avoid_late),
      ...(arr(softRaw.avoidLabDays || softRaw.avoid_lab_days).length ? { avoidLabDays: arr(softRaw.avoidLabDays || softRaw.avoid_lab_days).map(String) } : {}),
      ...(typeAvoid ? { typeAvoid } : {}),
      ...(theoryAvoid.length ? { avoidTheoryDays: theoryAvoid } : {}),
      ...(softRaw.minimizeVisits ? { minimizeVisits: true } : {}),
    },
    qualifiedCourses: arr(t.qualifiedCourses || t.qualified_courses).map(String),
  };
}

export function normalizeRoom(r = {}) {
  const name = str(pick(r, 'name', 'roomName', 'room_name', 'label'));
  const id = str(pick(r, 'id', 'roomId', 'room_id', 'code')) || slug(name, 'R');
  const typeRaw = str(pick(r, 'type', 'roomType', 'room_type', 'kind')).toLowerCase();
  const category = str(r.category || '').toLowerCase();
  const type = typeRaw.includes('lab') || category.includes('lab') || category === 'computing' || category === 'electronics' ? 'lab' : 'lecture';
  return {
    id,
    name: name || id,
    type,
    capacity: num(pick(r, 'capacity', 'seats', 'studentCount', 'student_count'), 50),
    features: arr(r.features).map(String),
    category: category || (type === 'lab' ? 'computing' : 'standard'),
    building: str(r.building || ''),
    unavailable: arr(pick(r, 'unavailable', 'busy', 'closures')).map(normalizeWindow).filter(Boolean),
  };
}

export function normalizeCourse(c = {}) {
  const code = str(pick(c, 'code', 'courseCode', 'course_code', 'courseId', 'course_id'));
  const title = str(pick(c, 'title', 'name', 'courseTitle', 'course_title'));
  const id = str(pick(c, 'id', 'courseId', 'course_id')) || code || slug(title, 'C');
  const typeRaw = str(pick(c, 'type', 'courseType', 'course_type', 'kind')).toLowerCase();
  const type = typeRaw.includes('lab') || typeRaw.includes('practical') ? 'lab' : 'lecture';
  // A course is content only. It never carries a teacher or a time/room.
  // Lab contact hours are a fixed university rule: exactly one 3-hour block.
  const hours = type === 'lab' ? 3 : num(pick(c, 'contactHours', 'contact_hours', 'weeklyHours', 'weekly_hours', 'hours'), 3);
  const modeRaw = str(c.mode || '').toLowerCase();
  const requiredRoomType = type === 'lab' ? 'lab' : (modeRaw === 'online' ? 'none' : 'lecture');
  return {
    id,
    code: code || id,
    title,
    contactHours: hours,
    creditHours: num(c.creditHours ?? c.credit_hours, hours),
    type,
    requiredRoomType: str(c.requiredRoomType || c.required_room_type) || requiredRoomType,
    requiredFeatures: arr(c.requiredFeatures || c.required_features).map(String),
    roomLock: arr(pick(c, 'roomLock', 'roomLocks', 'requiredRoomIds', 'required_room_ids')).map(String),
    mode: modeRaw === 'online' ? 'online' : 'physical',
    labCategory: str(c.labCategory || c.lab_category || ''),
  };
}

export function normalizeSection(s = {}) {
  const label = str(pick(s, 'label', 'name', 'sectionName', 'section_name'));
  const id = str(pick(s, 'id', 'sectionId', 'section_id')) || slug(label, 'S');
  const program = str(s.program || label.split(/[\s-]/)[0] || '');
  const semRaw = s.semester ?? s.sem ?? (label.match(/(\d+)/) || [])[1];
  return {
    id,
    label: label || id,
    program,
    semester: num(semRaw, 1),
    strength: num(pick(s, 'strength', 'studentCount', 'student_count', 'size', 'students'), 50),
    targetDays: num(s.targetDays ?? s.target_days, 4),
  };
}

export function normalizeAssignment(a = {}) {
  const sectionIds = arr(pick(a, 'sectionIds', 'sections', 'section_ids', 'section')).map(String);
  const offeringId = str(pick(a, 'offeringId', 'offering_id', 'id', 'assignmentId', 'assignment_id'));
  return {
    id: offeringId,
    offeringId,
    courseId: str(pick(a, 'courseId', 'course', 'course_id', 'courseCode')),
    teacherId: str(pick(a, 'teacherId', 'teacher', 'teacher_id', 'teacherName')),
    sectionIds,
    studentCount: pick(a, 'studentCount', 'student_count') == null ? null : num(pick(a, 'studentCount', 'student_count')),
    roomLock: arr(pick(a, 'roomLock', 'requiredRoomIds', 'required_room_ids')).map(String),
    coTeacherIds: arr(a.coTeacherIds || a.co_teacher_ids).map(String),
    mustPrecede: a.mustPrecede || a.must_precede || null,
    pinned: a.pinned || (a.fixed_time?.length === 2 ? { day: a.fixed_time[0], slot: a.fixed_time[1] } : null),
    kind: str(a.kind || a.type || ''),
    blockPattern: arr(a.blockPattern || a.block_pattern).map(Number).filter(Boolean),
    shared: sectionIds.length > 1,
    electiveGroup: str(a.electiveGroup || a.elective_group || ''),
    notes: str(a.notes || ''),
  };
}

/* ------------------------------------------------------------------ */
/* Mutations                                                           */
/* ------------------------------------------------------------------ */
export function upsertEntity(kind, entity) {
  const list = state.dataset[kind];
  const idx = list.findIndex((x) => x.id === entity.id);
  if (idx >= 0) list[idx] = { ...list[idx], ...entity };
  else list.push(entity);
  state.dataset.meta.updatedAt = new Date().toISOString();
  markDirty();
  return entity;
}

export function deleteEntity(kind, id) {
  state.dataset[kind] = state.dataset[kind].filter((x) => x.id !== id);
  if (kind === 'courses') state.dataset.assignments = state.dataset.assignments.filter((a) => a.courseId !== id);
  if (kind === 'teachers') state.dataset.assignments = state.dataset.assignments.filter((a) => a.teacherId !== id);
  if (kind === 'sections') {
    state.dataset.assignments = state.dataset.assignments
      .map((a) => ({ ...a, sectionIds: a.sectionIds.filter((s) => s !== id), shared: a.sectionIds.filter((s) => s !== id).length > 1 }))
      .filter((a) => a.sectionIds.length);
  }
  markDirty();
}

export function upsertAssignment(assignment) {
  const normalized = { ...assignment, offeringId: assignment.offeringId || assignment.id };
  const existingIdx = state.dataset.assignments.findIndex((a) => a.id === normalized.id);
  if (existingIdx >= 0) state.dataset.assignments[existingIdx] = normalized;
  else state.dataset.assignments.push(normalized);
  markDirty();
}

export function deleteAssignment(id) {
  state.dataset.assignments = state.dataset.assignments.filter((a) => a.id !== id);
  markDirty();
}

export function setSchedule(schedule) {
  state.schedule = { ...schedule, datasetSignature: datasetSignature(), schema: 'orarium.schedule.v1' };
  persist();
}

export function updateSettings(patch) {
  state.settings = { ...state.settings, ...patch };
  persist();
}

export function updateConstraints(patch) {
  state.dataset.constraints = { ...state.dataset.constraints, ...patch, solver: { ...state.dataset.constraints.solver, ...(patch.solver || {}) } };
  persist();
}

/* ------------------------------------------------------------------ */
/* Derived data / validation                                           */
/* ------------------------------------------------------------------ */
export function assignedHoursByTeacher(ds = state.dataset) {
  const map = new Map();
  ds.assignments.forEach((a) => {
    const course = ds.courses.find((c) => c.id === a.courseId);
    map.set(a.teacherId, (map.get(a.teacherId) || 0) + (course?.contactHours || 0));
  });
  return map;
}

export function assignedHoursBySection(ds = state.dataset) {
  const map = new Map();
  ds.assignments.forEach((a) => {
    const course = ds.courses.find((c) => c.id === a.courseId);
    a.sectionIds.forEach((sid) => map.set(sid, (map.get(sid) || 0) + (course?.contactHours || 0)));
  });
  return map;
}

export function assignmentCountByCourse(ds = state.dataset) {
  const map = new Map();
  ds.assignments.forEach((a) => map.set(a.courseId, (map.get(a.courseId) || 0) + 1));
  return map;
}

export function roomCandidatesFor(ds, course, sectionIds, studentCount = null, roomLock = []) {
  if (!course || course.mode === 'online' || course.requiredRoomType === 'none') return [null];
  const strength = studentCount ?? sectionIds.reduce((sum, sid) => sum + (ds.sections.find((s) => s.id === sid)?.strength || 0), 0);
  return ds.rooms.filter((r) => r.type === course.requiredRoomType
    && Number(r.capacity) >= strength
    && (!(course.roomLock || []).length || course.roomLock.includes(r.id))
    && (!roomLock.length || roomLock.includes(r.id))
    && (course.requiredFeatures || []).every((f) => (r.features || []).includes(f)));
}

export function validateDataset(ds = state.dataset) {
  const errors = [];
  const warnings = [];
  if (!ds) return { errors: [{ message: 'No dataset loaded.' }], warnings, checks: [], counts: {} };
  const err = (message, detail = '') => errors.push({ message, detail });
  const warn = (message, detail = '') => warnings.push({ message, detail });

  for (const kind of ['teachers', 'rooms', 'courses', 'sections']) {
    const seen = new Set();
    ds[kind].forEach((x) => {
      if (!x.id) err(`${KINDS[kind].label} is missing an ID`, x.name || x.code || x.label || '');
      else if (seen.has(x.id)) err(`Duplicate ${KINDS[kind].label.toLowerCase()} ID`, x.id);
      seen.add(x.id);
    });
  }
  if (!ds.teachers.length) err('Add at least one teacher.');
  if (!ds.rooms.length) err('Add at least one room or lab.');
  if (!ds.courses.length) err('Add at least one course.');
  if (!ds.sections.length) err('Add at least one section.');
  if (!ds.assignments.length) err('Add at least one course assignment.');
  if (!ds.timeGrid.days.length || new Set(ds.timeGrid.days).size !== ds.timeGrid.days.length) err('Time grid must have unique teaching days');
  const slotIds = ds.timeGrid.slots.map(slotId);
  if (!slotIds.length || new Set(slotIds).size !== slotIds.length || slotIds.some((id) => !Number.isInteger(id) || id < 0)) err('Time grid must have unique non-negative slot IDs');
  if (Number(ds.constraints.minDaysPerSection) > Number(ds.constraints.maxDaysPerSection)) err('Minimum section days cannot exceed maximum days');

  const teacherIds = new Set(ds.teachers.map((t) => t.id));
  const courseIds = new Set(ds.courses.map((c) => c.id));
  const sectionIds = new Set(ds.sections.map((s) => s.id));
  const roomIds = new Set(ds.rooms.map((r) => r.id));
  const pairs = new Map();
  const assignmentIds = new Set();

  ds.assignments.forEach((a) => {
    if (!a.id || assignmentIds.has(a.id)) err('Duplicate or missing assignment ID', a.id);
    assignmentIds.add(a.id);
    if (a.studentCount != null && (!Number.isInteger(a.studentCount) || a.studentCount < 1)) err('Assignment attendance must be a positive whole number', a.id);
    if ((a.roomLock || []).some((id) => !roomIds.has(id))) err('Assignment references a missing eligible room', a.id);
    if (a.coTeacherIds?.length) err('Co-teachers are not yet supported by the solver', a.id);
    if (a.mustPrecede) err('Course precedence is not yet supported by the solver', a.id);
    if (a.pinned && (!ds.timeGrid.days.includes(a.pinned.day) || !ds.timeGrid.slots.some((slot) => slotId(slot) === Number(a.pinned.slot)))) err('Assignment has an invalid pinned time', a.id);
    if (!courseIds.has(a.courseId)) err('Assignment references a missing course', a.courseId);
    if (!teacherIds.has(a.teacherId)) err('Assignment references a missing teacher', a.teacherId);
    if (!a.sectionIds.length) err('Assignment has no sections', a.id);
    a.sectionIds.forEach((sid) => {
      if (!sectionIds.has(sid)) err('Assignment references a missing section', sid);
      const pair = `${a.courseId}|${sid}`;
      if (pairs.has(pair)) err('Course is assigned twice to the same section', `${a.courseId} · ${sid}`);
      pairs.set(pair, a.id);
    });
    const course = ds.courses.find((c) => c.id === a.courseId);
    if (course) {
      const need = a.studentCount ?? a.sectionIds.reduce((sum, sid) => sum + (ds.sections.find((s) => s.id === sid)?.strength || 0), 0);
      const candidates = roomCandidatesFor(ds, course, a.sectionIds, a.studentCount, a.roomLock || []);
      if (!candidates.length) err('No eligible room can host this assignment', `${course.code} · strength ${need}`);
      if (course.requiredRoomType !== 'none' && course.mode !== 'online') {
        const maxCap = Math.max(0, ...ds.rooms.filter((r) => r.type === course.requiredRoomType).map((r) => Number(r.capacity) || 0));
        if (maxCap < need) warn('Section strength exceeds every eligible room', `${course.code} · ${need} students · largest room ${maxCap}`);
      }
    }
    if (a.blockPattern?.length && a.blockPattern.reduce((x, y) => x + y, 0) !== (course?.contactHours || 0)) {
      err('Assignment block pattern does not match the course contact hours', `${course?.code || a.courseId}`);
    }
    if (course?.type === 'lab' && a.blockPattern?.length && (a.blockPattern.length !== 1 || a.blockPattern[0] !== 3)) {
      warn('Lab assignment pattern was normalised to one 3-hour block', `${course.code} · ${a.id}`);
    }
  });

  const teacherLoads = assignedHoursByTeacher(ds);
  const sectionLoads = assignedHoursBySection(ds);
  const maxDaily = Number(ds.constraints.maxDailyHours) || 7;
  const maxDays = Number(ds.constraints.maxDaysPerSection) || 4;
  ds.teachers.forEach((t) => {
    const load = teacherLoads.get(t.id) || 0;
    if (load > Number(t.maxWeeklyHours || 0)) warn('Teacher load exceeds the weekly cap', `${t.name} · ${load}h / ${t.maxWeeklyHours}h`);
    if (t.role === 'regular' && load === 0) warn('Regular teacher has no assignments', t.name);
    for (const window of [...(t.availableWindows || []), ...(t.hardUnavailable || [])]) {
      if (!ds.timeGrid.days.includes(window.day) || window.slots.some((slot) => !slotIds.includes(slot))) err('Teacher availability uses an unknown day or slot', t.name);
    }
    for (const window of t.soft?.avoidSlots || []) {
      if (!ds.timeGrid.days.includes(window.day) || window.slots.some((slot) => !slotIds.includes(slot))) err('Teacher preference uses an unknown day or slot', t.name);
    }
    if ([...(t.labUnavailableDays || []), ...(t.soft?.avoidLabDays || [])].some((day) => !ds.timeGrid.days.includes(day))) err('Teacher lab preference uses an unknown day', t.name);
    if ([...(t.theoryUnavailableDays || []), ...(t.soft?.avoidTheoryDays || [])].some((day) => !ds.timeGrid.days.includes(day))) err('Teacher theory preference uses an unknown day', t.name);
    for (const window of [t.typeUnavailable, t.soft?.typeAvoid].flatMap((by) => Object.values(by || {}).flat())) {
      if (!ds.timeGrid.days.includes(window.day) || window.slots.some((slot) => !slotIds.includes(slot))) err('Teacher availability uses an unknown day or slot', t.name);
    }
  });
  ds.sections.forEach((s) => {
    const load = sectionLoads.get(s.id) || 0;
    if (!load) warn('Section has no assignments', s.label);
    if (load > maxDays * maxDaily) warn('Section load cannot fit inside the day policy', `${s.label} · ${load}h > ${maxDays}×${maxDaily}h`);
  });
  ds.rooms.forEach((r) => {
    if (Number(r.capacity) <= 0) err('Room capacity must be greater than zero', r.name);
    if (r.type === 'lab' && !r.features.length) warn('Lab has no features; lab courses may not find a match', r.name);
    for (const window of r.unavailable || []) {
      if (!ds.timeGrid.days.includes(window.day) || window.slots.some((slot) => !slotIds.includes(slot))) err('Room availability uses an unknown day or slot', r.name);
    }
  });
  ds.courses.forEach((c) => {
    if (c.type === 'lab') {
      if (Number(c.contactHours) !== 3) warn('Lab contact hours were normalised to 3', c.code);
      if (c.requiredRoomType !== 'lab') warn('Lab room requirement was normalised', c.code);
    }
    if (c.requiredFeatures.some((f) => !ds.rooms.some((r) => (r.features || []).includes(f)))) {
      warn('No room has the required feature for this course', `${c.code} · ${c.requiredFeatures.join(', ')}`);
    }
  });
  (ds.timeGrid.blocked || []).forEach((w) => {
    if (!ds.timeGrid.days.includes(w.day)) err('Blocked window uses an unknown day', w.day);
  });

  const checks = [
    { id: 'entities', label: 'Core entities', ok: ds.teachers.length > 0 && ds.rooms.length > 0 && ds.courses.length > 0 && ds.sections.length > 0, detail: `${ds.teachers.length} teachers · ${ds.rooms.length} rooms · ${ds.courses.length} courses · ${ds.sections.length} sections`, route: 'teachers' },
    { id: 'assignments', label: 'Course assignments', ok: ds.assignments.length > 0 && !errors.some((e) => e.message.includes('Assignment') || e.message.includes('assigned twice')), detail: `${ds.assignments.length} assignments`, route: 'assignments' },
    { id: 'capacity', label: 'Room capacity coverage', ok: !errors.some((e) => e.message.includes('eligible room')) && !warnings.some((w) => w.message.includes('exceeds every eligible room')), detail: 'Rooms must fit the expected attendance for each assignment', route: 'rooms' },
    { id: 'teacher-load', label: 'Teacher load caps', ok: !warnings.some((w) => w.message.includes('weekly cap')), detail: 'Assigned hours stay within weekly caps', route: 'teachers' },
    { id: 'timetable', label: 'Timetable generated', ok: Boolean(state.schedule) && !isScheduleStale(), detail: state.schedule ? (isScheduleStale() ? 'Data changed since the last run' : 'Schedule is current') : 'No schedule yet', route: 'generate' },
    { id: 'conflicts', label: 'Hard constraints & coverage', ok: Boolean(state.schedule) && !isScheduleStale() && (state.schedule.violations || []).length === 0 && (state.schedule.unassigned || []).length === 0, detail: state.schedule ? (isScheduleStale() ? 'Run checks again after dataset changes' : `${(state.schedule.violations || []).length} hard conflicts · ${(state.schedule.unassigned || []).length} unplaced`) : 'Run the scheduler to check', route: 'timetable' },
  ];
  const ready = checks.filter((c) => c.ok).length;
  return {
    errors, warnings, checks,
    counts: { teachers: ds.teachers.length, rooms: ds.rooms.length, courses: ds.courses.length, sections: ds.sections.length, assignments: ds.assignments.length },
    readiness: Math.round((ready / checks.length) * 100),
    teacherLoads, sectionLoads,
  };
}

export function scheduleViolations() {
  if (!state.schedule || !state.dataset) return [];
  return validateSessions(state.dataset, state.schedule.sessions || [], state.dataset.constraints).violations;
}

export function scheduleSummary() {
  if (!state.schedule) return null;
  return scheduleStats(state.dataset, state.schedule.sessions || [], state.schedule.unassigned || [], state.dataset.constraints);
}

/* ------------------------------------------------------------------ */
/* JSON import                                                         */
/* ------------------------------------------------------------------ */
export function detectImportKind(raw) {
  const src = raw?.dataset || raw?.data || raw;
  if (!src || typeof src !== 'object') return 'unknown';
  if (Array.isArray(src)) {
    const first = src[0] || {};
    if (first.hardUnavailable || first.maxWeeklyHours || first.max_weekly_hours || (first.role && first.name)) return 'teachers';
    if (first.capacity || first.seats || first.roomType || first.room_type || (first.type && ['lecture', 'lab'].includes(String(first.type).toLowerCase()) && (first.features || first.building))) return 'rooms';
    if (first.contactHours || first.contact_hours || first.weeklyHours || first.courseCode || (first.code && (first.title || first.type))) return 'courses';
    if (first.strength || first.studentCount || first.program) return 'sections';
    if (first.courseId || first.course_id || first.sectionIds || first.section_ids) return 'assignments';
    return 'unknown';
  }
  const arrays = ['teachers', 'rooms', 'courses', 'sections', 'assignments']
    .filter((k) => Array.isArray(src[k]));
  if (Array.isArray(src.labs)) return 'rooms';
  if (src.timeGrid || src.time_grid || src.constraints || src.meta || src.schema) return 'full';
  if (arrays.length === 1) return arrays[0];
  if (arrays.length > 1) return 'full';
  if (Array.isArray(src.offerings)) return 'full';
  if (src.kind || src.type) return String(src.kind || src.type).toLowerCase();
  return 'unknown';
}

export function importJSON(raw, kind = 'auto', mode = 'merge') {
  const detected = kind === 'auto' ? detectImportKind(raw) : kind;
  const src = raw?.dataset || raw?.data || raw;
  const errors = [];
  let incoming = {};
  const listFor = (field) => {
    if (Array.isArray(src)) return src;
    if (Array.isArray(src[field])) return src[field];
    if (field === 'rooms' && Array.isArray(src.labs)) return src.labs;
    return [];
  };
  try {
    if (detected === 'full') {
      const ds = normalizeDataset(src);
      incoming = { teachers: ds.teachers, rooms: ds.rooms, courses: ds.courses, sections: ds.sections, assignments: ds.assignments, timeGrid: ds.timeGrid, constraints: ds.constraints, meta: ds.meta };
    } else if (detected === 'teachers') incoming.teachers = listFor('teachers').map(normalizeTeacher);
    else if (detected === 'rooms' || detected === 'labs') incoming.rooms = listFor('rooms').map(normalizeRoom);
    else if (detected === 'courses') incoming.courses = listFor('courses').map(normalizeCourse);
    else if (detected === 'sections' || detected === 'batches') incoming.sections = listFor('sections').map(normalizeSection);
    else if (detected === 'assignments' || detected === 'offerings') incoming.assignments = listFor('assignments').map(normalizeAssignment);
    else errors.push('Could not detect the JSON shape. Choose an import type explicitly.');
  } catch (err) {
    errors.push(err.message || 'Invalid JSON payload.');
  }
  if (errors.length) return { ok: false, errors, detected, incoming: {} };
  if (mode === 'replace' && detected !== 'full') {
    return { ok: false, errors: ['Replace mode is only available for a full dataset. Use Merge by ID for a single entity list.'], detected, incoming: {} };
  }
  const importedIds = (incoming.assignments || []).map((a) => a.id).filter(Boolean);
  if (new Set(importedIds).size !== importedIds.length) {
    return { ok: false, errors: ['The import contains duplicate assignment IDs.'], detected, incoming: {} };
  }

  const snapshot = clone(state.dataset);
  const scheduleSnapshot = state.schedule;

  if (mode === 'replace' && detected === 'full') {
    const candidate = normalizeDataset(src);
    const invalid = validateDataset(candidate).errors.filter((issue) =>
      issue.message.startsWith('Assignment references') || issue.message.startsWith('Assignment has no sections') || issue.message.startsWith('Duplicate'));
    if (invalid.length) return { ok: false, errors: invalid.map((issue) => `${issue.message}: ${issue.detail}`), detected, incoming: {} };
    state.dataset = candidate;
    state.schedule = null;
    persist();
    return { ok: true, detected, counts: countsOf(incoming), replaced: true };
  }

  // Merge by ID, with course/teacher/section references resolved after insert.
  for (const key of ['teachers', 'rooms', 'courses', 'sections']) {
    const list = incoming[key] || [];
    list.forEach((entity) => {
      const idx = state.dataset[key].findIndex((x) => x.id === entity.id);
      if (idx >= 0) state.dataset[key][idx] = { ...state.dataset[key][idx], ...entity };
      else state.dataset[key].push(entity);
    });
  }
  const courseBy = indexBy(state.dataset.courses, ['id', 'code', 'title']);
  const teacherBy = indexBy(state.dataset.teachers, ['id', 'name']);
  const sectionBy = indexBy(state.dataset.sections, ['id', 'label']);
  (incoming.assignments || []).forEach((a) => {
    const course = courseBy.get(a.courseId) || courseBy.get(String(a.courseId).toUpperCase());
    const teacher = teacherBy.get(a.teacherId) || teacherBy.get(String(a.teacherId).toLowerCase());
    const sectionIds = a.sectionIds.map((s) => sectionBy.get(s) || sectionBy.get(String(s).toUpperCase())).filter(Boolean).map((s) => s.id);
    if (!course || !teacher || !sectionIds.length || sectionIds.length !== a.sectionIds.length) {
      errors.push(`Could not resolve assignment ${a.id || a.courseId}.`);
      return;
    }
    const offeringId = a.offeringId || a.id || `A-${simpleHash(`${course.id}|${teacher.id}|${sectionIds.join(',')}`).toUpperCase()}`;
    const idx = state.dataset.assignments.findIndex((x) => x.id === offeringId);
    const previous = idx >= 0 ? state.dataset.assignments[idx] : null;
    const normalized = {
      ...a, id: offeringId, offeringId, courseId: course.id, teacherId: teacher.id,
      sectionIds, shared: sectionIds.length > 1,
      blockPattern: course.type === 'lab' ? [3] : (a.blockPattern?.length ? a.blockPattern : (previous?.courseId === course.id ? previous.blockPattern || [] : [])),
    };
    if (idx >= 0) state.dataset.assignments[idx] = normalized;
    else state.dataset.assignments.push(normalized);
  });
  if (incoming.timeGrid && detected === 'full') state.dataset.timeGrid = incoming.timeGrid;
  if (incoming.constraints && detected === 'full') state.dataset.constraints = { ...state.dataset.constraints, ...incoming.constraints };
  if (incoming.meta && detected === 'full') {
    const cleanMeta = Object.fromEntries(Object.entries(incoming.meta).filter(([k, v]) => v && k !== 'updatedAt'));
    state.dataset.meta = { ...state.dataset.meta, ...cleanMeta };
  }
  const relationshipErrors = validateDataset(state.dataset).errors.filter((issue) =>
    issue.message === 'Course is assigned twice to the same section' ||
    issue.message === 'Assignment references a missing eligible room' ||
    issue.message === 'Assignment block pattern does not match the course contact hours');
  errors.push(...relationshipErrors.map((issue) => `${issue.message}: ${issue.detail}`));
  if (errors.length) {
    state.dataset = snapshot;
    state.schedule = scheduleSnapshot;
    persist();
    return { ok: false, errors, detected, counts: countsOf(incoming), replaced: false };
  }
  state.dataset.meta.updatedAt = new Date().toISOString();
  persist();
  return { ok: errors.length === 0, errors, detected, counts: countsOf(incoming), replaced: false };
}

function countsOf(incoming) {
  return Object.fromEntries(Object.entries(incoming).filter(([, v]) => Array.isArray(v)).map(([k, v]) => [k, v.length]));
}

export function examplePayload(kind = 'full') {
  const sample = {
    teachers: [{ id: 'T-HAMID-ALI', name: 'Sir Hamid Ali', role: 'regular', maxWeeklyHours: 15, hardUnavailable: [{ day: 'Fri', slots: [5], reason: 'Jummah' }], soft: { avoidEarly: true, avoidDays: ['Fri'] } }],
    rooms: [{ id: 'B-101', name: 'B-101', type: 'lecture', capacity: 60, features: [] }, { id: 'LAB-AI', name: 'AI Lab', type: 'lab', capacity: 40, features: ['computing'] }],
    courses: [{ id: 'CS-401', code: 'CS 401', title: 'Machine Learning', contactHours: 3, type: 'lecture', requiredRoomType: 'lecture' }, { id: 'CS-401L', code: 'CS 401L', title: 'Machine Learning Lab', contactHours: 3, type: 'lab', requiredRoomType: 'lab', requiredFeatures: ['computing'] }],
    sections: [{ id: 'BSCS-5B', label: 'BSCS-5B', program: 'BSCS', semester: 5, strength: 45 }],
    assignments: [{ id: 'A-ML-5B', courseId: 'CS-401', teacherId: 'T-HAMID-ALI', sectionIds: ['BSCS-5B'] }],
  };
  if (kind === 'full') return { schema: SCHEMA, meta: { name: 'Example term', term: 'Fall 2026' }, ...sample, timeGrid: DEFAULT_TIME_GRID, constraints: DEFAULT_CONSTRAINTS };
  return sample[kind] || sample.teachers;
}

/* ------------------------------------------------------------------ */
/* Solve request / engine problem                                      */
/* ------------------------------------------------------------------ */
export function compileSolveRequest(ds = state.dataset, settings = state.settings) {
  const grid = ds.timeGrid;
  const courseMap = new Map(ds.courses.map((c) => [c.id, c]));
  return {
    schema: 'orarium.solve.request.v1',
    requestId: `req-${Date.now().toString(36)}`,
    problem: compileEngineProblem(ds),
    meta: { ...ds.meta, generatedAt: new Date().toISOString() },
    timeGrid: {
      days: [...grid.days],
      slots: grid.slots.map((s) => ({ id: slotId(s), start: s.start, end: s.end })),
      labWindows: labWindows(grid),
      blocked: blockedWindows(grid),
    },
    teachers: ds.teachers,
    rooms: ds.rooms,
    courses: ds.courses,
    sections: ds.sections,
    // An offering is a (section, course, teacher) triple. It owns the teacher
    // and its session pattern; the course object never owns either.
    assignments: ds.assignments.map((a) => ({
      ...a,
      offeringId: a.offeringId || a.id,
      blockPattern: patternFor(courseMap.get(a.courseId) || {}, a),
    })),
    constraints: {
      maxDaysPerSection: ds.constraints.maxDaysPerSection,
      minDaysPerSection: ds.constraints.minDaysPerSection,
      maxDailyHours: ds.constraints.maxDailyHours,
      maxTeacherDailyHours: ds.constraints.maxTeacherDailyHours,
      gapTarget: ds.constraints.gapTarget,
      enforceFourDay: ds.constraints.enforceFourDay,
      hardCourseSpread: ds.constraints.hardCourseSpread !== false,
      protectLunch: ds.constraints.protectLunch,
    },
    options: {
      mode: settings.mode,
      timeLimitSec: Number(settings.timeLimitSec) || 30,
      seed: Number(settings.seed ?? 42),
      returnFormat: 'sessions',
    },
  };
}

export function compileEngineProblem(ds = state.dataset) {
  const grid = ds.timeGrid;
  const courseMap = new Map(ds.courses.map((c) => [c.id, c]));
  return {
    problem_id: `studio-${simpleHash(JSON.stringify(ds.meta.term + ds.meta.name))}`,
    time_grid: {
      days: [...grid.days],
      slots: grid.slots.map((s) => ({ slot_id: slotId(s), start: s.start, end: s.end })),
      lab_windows: labWindows(grid),
      blocked: blockedWindows(grid),
    },
    rooms: ds.rooms.map((r) => ({
      room_id: r.id, name: r.name, type: r.type, category: r.category || (r.type === 'lab' ? 'computing' : 'standard'),
      capacity: Number(r.capacity) || 0, features: r.features || [], building: r.building || '', active: true,
      unavailable: (r.unavailable || []).map((w) => ({ day: w.day, slots: w.slots, reason: w.reason || '' })),
    })),
    teachers: ds.teachers.map((t) => ({
      teacher_id: t.id, name: t.name, role: t.role === 'visiting' ? 'VFM' : 'PFM',
      max_weekly_hours: Number(t.maxWeeklyHours) || 15, max_daily_hours: Number(t.maxDailyHours) || 5,
      available_windows: (t.availableWindows || []).map((w) => ({ day: w.day, slots: w.slots, reason: w.reason || '' })), unavailable: (t.hardUnavailable || []).map((w) => ({ day: w.day, slots: w.slots, reason: w.reason || '' })),
      fixed_busy: [], preferences: {
        avoid_days: t.soft?.avoidDays || [],
        prefer_days: t.soft?.preferDays || [],
        avoid_slots: [...(t.soft?.avoidSlots || []), ...(t.soft?.avoidEarly ? [slotId(grid.slots[0])] : []), ...(t.soft?.avoidLate ? [slotId(grid.slots[grid.slots.length - 1])] : [])],
        avoid_early: Boolean(t.soft?.avoidEarly),
        avoid_late: Boolean(t.soft?.avoidLate),
        lab_unavailable_days: t.labUnavailableDays || [],
        avoid_lab_days: t.soft?.avoidLabDays || [],
        ...(t.theoryUnavailableDays?.length ? { theory_unavailable_days: t.theoryUnavailableDays } : {}),
        ...(t.soft?.avoidTheoryDays?.length ? { avoid_theory_days: t.soft.avoidTheoryDays } : {}),
        ...(t.typeUnavailable ? { type_unavailable: t.typeUnavailable } : {}),
        ...(t.soft?.typeAvoid ? { type_avoid: t.soft.typeAvoid } : {}),
        ...(t.soft?.minimizeVisits ? { minimize_visits: true } : {}),
      }, qualified_courses: t.qualifiedCourses || [],
    })),
    sections: ds.sections.map((s) => ({
      section_id: s.id, program: s.program, semester: Number(s.semester) || 1, label: s.label,
      student_count: Number(s.strength) || 0, target_days: Math.min(Number(s.targetDays) || 4, Number(ds.constraints.maxDaysPerSection) || 4),
      active_days: [], preferred_days: [], in_scope: true,
    })),
    courses: ds.courses.map((c) => ({
      course_id: c.id, code: c.code, title: c.title, credit_hours: Number(c.creditHours) || Number(c.contactHours) || 0,
      course_type: c.type === 'lab' ? 'lab' : 'theory', block_pattern: patternFor(c, {}),
      required_room_type: c.requiredRoomType, required_room_ids: c.roomLock || [], required_features: c.requiredFeatures || [],
      required_weekly_slots: Number(c.contactHours) || null,
      excluded_room_ids: [], lab_category: c.labCategory || '', mode: c.mode === 'online' ? 'online' : 'physical',
    })),
    offerings: ds.assignments.map((a) => ({
      offering_id: a.id, course_id: a.courseId, section_ids: a.sectionIds, teacher_id: a.teacherId,
      block_pattern: patternFor(courseMap.get(a.courseId) || {}, a), elective_group: a.electiveGroup || '',
      student_count: a.studentCount ?? null,
      required_room_ids: a.roomLock || [],
      fixed_time: a.pinned ? [a.pinned.day, Number(a.pinned.slot)] : [],
      shared_group: a.shared ? a.id : '', original_placements: [], out_of_scope: false,
    })),
    rules: {
      ...(priorityWeights(ds.constraints.priorities) ? { weights: priorityWeights(ds.constraints.priorities) } : {}),
      max_days_per_section: Number(ds.constraints.maxDaysPerSection) || 4,
      min_days_per_section: Number(ds.constraints.minDaysPerSection) || 1,
      hard_4day: false,
      hard_teacher_weekly_cap: true,
      hard_teacher_daily_cap: true,
      max_daily_hours: Number(ds.constraints.maxTeacherDailyHours) || 5,
      max_section_daily_slots: Number(ds.constraints.maxDailyHours) || 7,
      slot8_theory_allowed: true,
      avoid_slot8_theory: true,
      gap_target_slots: Number(ds.constraints.gapTarget ?? 1),
      hard_gap_cap: false,
      hard_distinct_course_days: ds.constraints.hardCourseSpread !== false,
      lunch_preference_slot: ds.constraints.protectLunch && grid.slots.length ? slotId(grid.slots.find((s) => s.start === '12:30') || grid.slots[Math.min(4, grid.slots.length - 1)]) : null,
    },
  };
}

export function normalizeScheduleResponse(data, ds = state.dataset, source = 'api') {
  const raw = data?.schedule || data || {};
  const assignmentMap = new Map(ds.assignments.map((a) => [a.id, a]));
  let sessions = raw.sessions || data?.sessions || [];
  const placements = raw.placements || data?.placements || [];
  if (!sessions.length && placements.length) {
    sessions = placements.map((p, i) => {
      const a = assignmentMap.get(p.offering_id || p.assignmentId || p.assignment_id);
      const course = a ? ds.courses.find((c) => c.id === a.courseId) : null;
      const start = Number(p.start_slot ?? p.startSlot ?? (p.slots?.[0] ?? 0));
      const duration = Number(p.duration ?? (p.slots?.length || 1));
      return {
        id: p.id || `${p.offering_id || p.assignmentId}::${p.block_index ?? i}`,
        assignmentId: p.offering_id || p.assignmentId || p.assignment_id,
        blockIndex: p.block_index ?? p.blockIndex ?? i,
        offeringId: p.offering_id || p.offeringId || p.assignmentId || p.assignment_id,
        courseId: a?.courseId || p.course_id || p.courseId,
        sectionIds: a?.sectionIds || p.section_ids || p.sectionIds || [],
        teacherId: a?.teacherId || p.teacher_id || p.teacherId,
        kind: course?.type || p.kind || 'lecture',
        day: p.day,
        startSlot: start,
        slots: p.slots || Array.from({ length: duration }, (_, k) => start + k),
        duration,
        roomId: p.room_id ?? p.roomId ?? null,
      };
    });
  }
  sessions = sessions.map((s, i) => {
    const normalized = {
      ...s,
      id: s.id || `S-${i}`,
      assignmentId: s.assignmentId || s.offeringId,
      offeringId: s.offeringId || s.assignmentId,
      slots: s.slots || Array.from({ length: Number(s.duration) || 1 }, (_, k) => Number(s.startSlot) + k),
      duration: Number(s.duration) || (s.slots?.length || 1),
      startSlot: Number(s.startSlot ?? s.start_slot ?? (s.slots?.[0] ?? 0)),
      roomId: s.roomId ?? s.room_id ?? null,
    };
    const offering = assignmentMap.get(normalized.offeringId);
    // The dataset is authoritative for who teaches whom. A solver response can
    // never reassign a session's teacher, course or sections.
    return offering
      ? { ...normalized, courseId: offering.courseId, teacherId: offering.teacherId, sectionIds: [...offering.sectionIds] }
      : normalized;
  });
  const violations = validateSessions(ds, sessions, ds.constraints).violations;
  if ((data?.report?.verification?.hard_violations || 0) > 0) {
    violations.push({ type: 'ENGINE_VERIFICATION', count: data.report.verification.hard_violations });
  }
  // Session identity matters for locking and selective regeneration. Compare
  // by offering and block index, not merely by a multiset of durations.
  const remaining = new Map();
  ds.assignments.forEach((a) => {
    const course = ds.courses.find((c) => c.id === a.courseId);
    if (course) remaining.set(a.id, [...patternFor(course, a)]);
  });
  sessions.forEach((session) => {
    const expected = remaining.get(session.offeringId || session.assignmentId);
    const index = Number(session.blockIndex);
    if (!Number.isInteger(index) || index < 0 || !expected || expected[index] !== session.duration) {
      violations.push({ type: 'UNEXPECTED_BLOCK', session: session.id });
    } else expected[index] = null;
  });
  const missing = [];
  remaining.forEach((durations, offeringId) => durations.forEach((duration, i) => {
    if (duration !== null) missing.push({ id: `${offeringId}::${i}`, assignmentId: offeringId, duration });
  }));
  return {
    schema: 'orarium.schedule.v1',
    generatedAt: raw.generatedAt || new Date().toISOString(),
    source,
    solver: raw.solver || data?.solver || {},
    stats: raw.stats || scheduleStats(ds, sessions, missing, ds.constraints),
    unassigned: missing,
    violations,
    verification: data?.report?.verification || null,
    sessions,
  };
}

export function exportCSV(ds = state.dataset, schedule = state.schedule) {
  if (!schedule) return '';
  const rows = [['Section', 'Program', 'Course code', 'Course title', 'Teacher', 'Room', 'Day', 'Start', 'End', 'Duration (h)', 'Type']];
  const sectionMap = new Map(ds.sections.map((s) => [s.id, s]));
  const courseMap = new Map(ds.courses.map((c) => [c.id, c]));
  const teacherMap = new Map(ds.teachers.map((t) => [t.id, t]));
  (schedule.sessions || []).forEach((s) => {
    const course = courseMap.get(s.courseId) || {};
    const teacher = teacherMap.get(s.teacherId) || {};
    const start = slotTime(ds.timeGrid, s.startSlot);
    const end = slotTime(ds.timeGrid, s.startSlot + s.duration - 1);
    const sectionList = s.sectionIds?.length ? s.sectionIds : ['—'];
    sectionList.forEach((sid) => {
      const section = sectionMap.get(sid) || {};
      rows.push([
        section.label || sid, section.program || '', course.code || s.courseId, course.title || '', teacher.name || s.teacherId,
        s.roomId || 'ONLINE', s.day, start.start, end.end, s.duration, course.type || s.kind,
      ]);
    });
  });
  return rows.map((row) => row.map((cell) => {
    let text = String(cell ?? '');
    if (/^[\s]*[=+@-]/.test(text)) text = `'${text}`;
    return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  }).join(',')).join('\n');
}
