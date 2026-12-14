/* The Studio dataset: defaults, normalisation, teaching blocks and the quick
 * form checks. Mandatory timetable rules are verified by the Python engine. */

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
  minDaysPerSection: 1,
  maxDailyHours: 7,
  maxTeacherDailyHours: 5,
  gapTarget: 1,
  studentGapTarget: 2,
  hardWeeklyCap: true,
  hardDailyCap: true,
  hardCourseSpread: false,
  hardFourDay: false,
  hardGapCap: false,
  allowLastSlotTheory: true,
  protectLunch: false,
  lunchSlot: null,
  shortDayHours: 4,
  earlyStartSlot: 1,
  priorities: {},
  targets: { fiveDay: 20, longGaps: 0, lateShort: 25, wishes: 10, idle: 2, lastPeriod: 10 },
};

export function normalizeConstraints(raw = {}) {
  // Older datasets carried solver settings and a four-day flag that was never mandatory.
  const { solver, enforceFourDay, ...kept } = raw;
  return { ...DEFAULT_CONSTRAINTS, ...kept, priorities: { ...(kept.priorities || {}) },
    targets: { ...DEFAULT_CONSTRAINTS.targets, ...(kept.targets || {}) } };
}

export const KINDS = {
  teachers: { label: 'Teacher', plural: 'Teachers', prefix: 'T' },
  rooms: { label: 'Room', plural: 'Rooms', prefix: 'R' },
  courses: { label: 'Course', plural: 'Courses', prefix: 'C' },
  sections: { label: 'Section', plural: 'Sections', prefix: 'S' },
  assignments: { label: 'Allocation', plural: 'Allocations', prefix: 'A' },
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
      ...(src.meta?.importReview ? { importReview: clone(src.meta.importReview) } : {}),
      updatedAt: new Date().toISOString(),
    },
    timeGrid,
    teachers, rooms, courses, sections, assignments,
    teacherRequests: arr(src.teacherRequests).filter((r) => r && typeof r.id === 'string'
      && ['pending', 'approved', 'declined'].includes(r.status) && typeof r.teacherId === 'string'
      && (['time', 'room'].includes(r.kind) || (r.kind === 'availability' && Array.isArray(r.changes)))).map(clone),
    constraints: normalizeConstraints(src.constraints),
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
  // Field-major order: every exact ID is inserted before codes/titles/names.
  // This prevents a later record whose name is another record's ID from
  // stealing a fixed teacher or course reference during normalisation.
  fields.forEach((f) => items.forEach((item) => {
    if (item[f] != null && item[f] !== '' && !map.has(String(item[f]))) map.set(String(item[f]), item);
  }));
  return map;
}

function normalizeTimeGrid(grid) {
  const slots = arr(grid.slots).map((s, i) => ({ slot_id: slotId(s) || i, start: str(s.start) || '—', end: str(s.end) || '—' }));
  const explicitLabWindows = Array.isArray(grid.labWindows) || Array.isArray(grid.lab_windows);
  const windows = labWindows(grid);
  return {
    days: arr(grid.days).length ? arr(grid.days).map(String) : [...DEFAULT_TIME_GRID.days],
    slots: slots.length ? slots : clone(DEFAULT_TIME_GRID.slots),
    // An explicit empty list is a policy choice (no lab blocks); only a
    // missing legacy field falls back to the default windows.
    labWindows: explicitLabWindows ? windows : clone(DEFAULT_TIME_GRID.labWindows),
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
  const typePrefer = normalizeTypeWindows(softRaw.typePrefer || softRaw.type_prefer);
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
    maxConsecutiveHours: pick(t, 'maxConsecutiveHours', 'max_consecutive_hours') ?? null,
    availableWindows: arr(pick(t, 'availableWindows', 'available_windows')).map(normalizeWindow).filter(Boolean),
    hardUnavailable: arr(pick(t, 'hardUnavailable', 'unavailable', 'busy', 'hard_unavailable')).map(normalizeWindow).filter(Boolean),
    ...(arr(t.labUnavailableDays || t.lab_unavailable_days).length ? { labUnavailableDays: arr(t.labUnavailableDays || t.lab_unavailable_days).map(String) } : {}),
    soft: {
      avoidDays: arr(softRaw.avoidDays || softRaw.avoid_days).map(String),
      preferDays: arr(softRaw.preferDays || softRaw.preferredDays || softRaw.prefer_days).map(String),
      avoidSlots: arr(softRaw.avoidSlots || softRaw.avoid_slots).map(normalizeWindow).filter(Boolean),
      preferredSlots: arr(softRaw.preferredSlots || softRaw.preferred_slots).map(normalizeWindow).filter(Boolean),
      avoidEarly: Boolean(softRaw.avoidEarly ?? softRaw.avoid_early),
      avoidLate: Boolean(softRaw.avoidLate ?? softRaw.avoid_late),
      ...(arr(softRaw.avoidLabDays || softRaw.avoid_lab_days).length ? { avoidLabDays: arr(softRaw.avoidLabDays || softRaw.avoid_lab_days).map(String) } : {}),
      ...(typeAvoid ? { typeAvoid } : {}),
      ...(typePrefer ? { typePrefer } : {}),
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
/* Teaching blocks                                                     */
/* ------------------------------------------------------------------ */
export function patternFor(course, assignment = {}) {
  // A lab is always exactly one fixed 3-hour block. It is never derived from
  // contact hours and never split, regardless of an imported override.
  if (course.type === 'lab') return [3];
  if (Array.isArray(assignment.blockPattern) && assignment.blockPattern.length) {
    return assignment.blockPattern.filter((n) => Number(n) > 0).map(Number);
  }
  const hours = Math.max(1, Number(course.contactHours) || 2);
  if (hours <= 1) return [1];
  if (hours === 2) return [2];
  if (hours === 3) return [2, 1];
  if (hours === 4) return [2, 2];
  if (hours === 5) return [2, 2, 1];
  const out = [];
  let left = hours;
  while (left > 0) {
    const block = Math.min(2, left);
    out.push(block);
    left -= block;
  }
  return out;
}

export function expandSessions(dataset) {
  const courses = new Map(dataset.courses.map((c) => [c.id, c]));
  const sessions = [];
  dataset.assignments.forEach((a) => {
    const course = courses.get(a.courseId);
    if (!course) return;
    const pattern = patternFor(course, a);
    pattern.forEach((duration, blockIndex) => {
      sessions.push({
        id: blockId(a.id, blockIndex),
        assignmentId: a.id,
        offeringId: a.offeringId || a.id,
        courseId: a.courseId,
        sectionIds: [...a.sectionIds],
        studentCount: a.studentCount ?? null,
        pinned: a.pinned || null,
        teacherId: a.teacherId,
        kind: course.type,
        blockIndex,
        patternLength: pattern.length,
        duration,
        day: null,
        startSlot: null,
        slots: [],
        roomId: null,
      });
    });
  });
  return sessions;
}

export const blockId = (offeringId, index) => `${offeringId}::${Number(index)}`;
// Timetables saved by earlier versions carry the block number only in the ID.
export const sessionKey = (s) => blockId(s.offeringId || s.assignmentId, s.blockIndex ?? String(s.id).split('::')[1]);

/* Accept only the saved-timetable shape the Studio can reconcile. Malformed
 * local data must not interrupt startup; the caller can drop it or reject an
 * import with a clear message. */
export function normalizeSchedule(schedule) {
  if (!schedule || typeof schedule !== 'object' || !Array.isArray(schedule.sessions)) return null;
  return {
    ...schedule,
    sessions: schedule.sessions.filter((s) => s && typeof s === 'object'),
    lockedSessions: Array.isArray(schedule.lockedSessions)
      ? schedule.lockedSessions.filter((id) => typeof id === 'string') : [],
  };
}

/* Match a saved timetable to the current allocations. Teacher, course and
 * sections always come from the dataset; a block whose length changed or that
 * is new counts as not yet placed. */
export function reconcile(dataset, schedule) {
  const savedSessions = Array.isArray(schedule?.sessions) ? schedule.sessions : [];
  const saved = new Map(savedSessions.map((s) => [sessionKey(s), s]));
  const locks = new Set(Array.isArray(schedule?.lockedSessions) ? schedule.lockedSessions : []);
  const sessions = [], missing = [], locked = new Set();
  let used = 0;
  for (const block of expandSessions(dataset)) {
    const old = saved.get(block.id);
    if (old) used++;
    if (!old || Number(old.duration) !== block.duration || old.day == null) { missing.push(block); continue; }
    const start = Number(old.startSlot);
    sessions.push({ ...block, day: old.day, startSlot: start, roomId: old.roomId ?? null,
      slots: Array.from({ length: block.duration }, (_, i) => start + i) });
    if (locks.has(block.id) || locks.has(old.id)) locked.add(block.id);
  }
  return { sessions, missing, locked, removed: saved.size - used };
}

export function assignedHoursByTeacher(ds) {
  const map = new Map();
  ds.assignments.forEach((a) => {
    const course = ds.courses.find((c) => c.id === a.courseId);
    map.set(a.teacherId, (map.get(a.teacherId) || 0) + (course?.contactHours || 0));
  });
  return map;
}

export function assignedHoursBySection(ds) {
  const map = new Map();
  ds.assignments.forEach((a) => {
    const course = ds.courses.find((c) => c.id === a.courseId);
    a.sectionIds.forEach((sid) => map.set(sid, (map.get(sid) || 0) + (course?.contactHours || 0)));
  });
  return map;
}

export function assignmentCountByCourse(ds) {
  const map = new Map();
  ds.assignments.forEach((a) => map.set(a.courseId, (map.get(a.courseId) || 0) + 1));
  return map;
}

export function roomFitsRequirement(room, requiredRoomType) {
  if (!room || requiredRoomType === 'none') return true;
  if (room.type === requiredRoomType) return true;
  // A mixed-use lab can host theory; a lab course still requires a lab room.
  return requiredRoomType === 'lecture' && room.type === 'lab'
    && (room.features || []).includes('theory');
}

export function roomCandidatesFor(ds, course, sectionIds, studentCount = null, roomLock = []) {
  if (!course || course.mode === 'online' || course.requiredRoomType === 'none') return [null];
  const strength = studentCount ?? sectionIds.reduce((sum, sid) => sum + (ds.sections.find((s) => s.id === sid)?.strength || 0), 0);
  return ds.rooms.filter((r) => roomFitsRequirement(r, course.requiredRoomType)
    && Number(r.capacity) >= strength
    && (!(course.roomLock || []).length || course.roomLock.includes(r.id))
    && (!roomLock.length || roomLock.includes(r.id))
    && (course.requiredFeatures || []).every((f) => (r.features || []).includes(f)));
}

export function validateDataset(ds) {
  const errors = [];
  const warnings = [];
  if (!ds) return { errors: [{ message: 'No dataset loaded.' }], warnings };
  let area = 'allocations';
  const err = (message, detail = '') => errors.push({ message, detail, area });
  const warn = (message, detail = '') => warnings.push({ message, detail, area });

  for (const kind of ['teachers', 'rooms', 'courses', 'sections']) {
    area = kind;
    const seen = new Set();
    ds[kind].forEach((x) => {
      if (!x.id) err(`${KINDS[kind].label} is missing an ID`, x.name || x.code || x.label || '');
      else if (seen.has(x.id)) err(`Duplicate ${KINDS[kind].label.toLowerCase()} ID`, x.id);
      seen.add(x.id);
    });
  }
  for (const kind of ['teachers', 'rooms', 'courses', 'sections', 'assignments']) {
    area = kind === 'assignments' ? 'allocations' : kind;
    if (!ds[kind].length) err(`Add at least one ${KINDS[kind].label.toLowerCase()}.`);
  }
  area = 'settings';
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

  area = 'allocations';
  ds.assignments.forEach((a) => {
    if (!a.id || assignmentIds.has(a.id)) err('Duplicate or missing allocation ID', a.id);
    assignmentIds.add(a.id);
    if (a.studentCount != null && (!Number.isInteger(a.studentCount) || a.studentCount < 1)) err('Allocation attendance must be a positive whole number', a.id);
    if ((a.roomLock || []).some((id) => !roomIds.has(id))) err('Allocation references a missing eligible room', a.id);
    if (a.coTeacherIds?.length) err('Co-teachers are not yet supported by the solver', a.id);
    if (a.mustPrecede) err('Course precedence is not yet supported by the solver', a.id);
    if (a.pinned && (!ds.timeGrid.days.includes(a.pinned.day) || !ds.timeGrid.slots.some((slot) => slotId(slot) === Number(a.pinned.slot)))) err('Allocation has an invalid pinned time', a.id);
    if (!courseIds.has(a.courseId)) err('Allocation references a missing course', a.courseId);
    if (!teacherIds.has(a.teacherId)) err('Allocation references a missing teacher', a.teacherId);
    if (!a.sectionIds.length) err('Allocation has no sections', a.id);
    a.sectionIds.forEach((sid) => {
      if (!sectionIds.has(sid)) err('Allocation references a missing section', sid);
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
        const maxCap = Math.max(0, ...ds.rooms.filter((r) => roomFitsRequirement(r, course.requiredRoomType)).map((r) => Number(r.capacity) || 0));
        if (maxCap < need) warn('Section strength exceeds every eligible room', `${course.code} · ${need} students · largest room ${maxCap}`);
      }
    }
    if (a.blockPattern?.length && a.blockPattern.reduce((x, y) => x + y, 0) !== (course?.contactHours || 0)) {
      err('Allocation block pattern does not match the course contact hours', `${course?.code || a.courseId}`);
    }
    if (course?.type === 'lecture' && course.creditHours === 3 &&
        (course.contactHours !== 3 || !['2+1', '1+2'].includes(patternFor(course, a).join('+')))) {
      err('Three-credit theory requires a 2+1 or 1+2 session pattern', course.code);
    }
    if (course?.type === 'lab' && a.blockPattern?.length && (a.blockPattern.length !== 1 || a.blockPattern[0] !== 3)) {
      warn('Lab assignment pattern was normalised to one 3-hour block', `${course.code} · ${a.id}`);
    }
  });

  const teacherLoads = assignedHoursByTeacher(ds);
  const sectionLoads = assignedHoursBySection(ds);
  const maxDaily = Number(ds.constraints.maxDailyHours) || 7;
  const maxDays = Number(ds.constraints.maxDaysPerSection) || 4;
  area = 'teachers';
  ds.teachers.forEach((t) => {
    const load = teacherLoads.get(t.id) || 0;
    if (load > Number(t.maxWeeklyHours || 0)) warn('Teacher load exceeds the weekly cap', `${t.name} · ${load}h / ${t.maxWeeklyHours}h`);
    if (t.role === 'regular' && load === 0) warn('Regular teacher has no classes', t.name);
    for (const window of [...(t.availableWindows || []), ...(t.hardUnavailable || [])]) {
      if (!ds.timeGrid.days.includes(window.day) || window.slots.some((slot) => !slotIds.includes(slot))) err('Teacher availability uses an unknown day or slot', t.name);
    }
    for (const window of [...(t.soft?.avoidSlots || []), ...(t.soft?.preferredSlots || [])]) {
      if (!ds.timeGrid.days.includes(window.day) || window.slots.some((slot) => !slotIds.includes(slot))) err('Teacher preference uses an unknown day or slot', t.name);
    }
    if ([...(t.labUnavailableDays || []), ...(t.soft?.avoidLabDays || [])].some((day) => !ds.timeGrid.days.includes(day))) err('Teacher lab preference uses an unknown day', t.name);
    if ([...(t.theoryUnavailableDays || []), ...(t.soft?.avoidTheoryDays || [])].some((day) => !ds.timeGrid.days.includes(day))) err('Teacher theory preference uses an unknown day', t.name);
    for (const window of [t.typeUnavailable, t.soft?.typeAvoid].flatMap((by) => Object.values(by || {}).flat())) {
      if (!ds.timeGrid.days.includes(window.day) || window.slots.some((slot) => !slotIds.includes(slot))) err('Teacher availability uses an unknown day or slot', t.name);
    }
  });
  area = 'sections';
  ds.sections.forEach((s) => {
    const load = sectionLoads.get(s.id) || 0;
    if (!load) warn('Section has no classes', s.label);
    if (load > maxDays * maxDaily) warn('Section load cannot fit inside the day policy', `${s.label} · ${load}h > ${maxDays}×${maxDaily}h`);
  });
  area = 'rooms';
  const labFeaturesRequired = ds.courses.some((c) => c.type === 'lab'
    && (c.requiredFeatures || []).length > 0);
  ds.rooms.forEach((r) => {
    if (Number(r.capacity) <= 0) err('Room capacity must be greater than zero', r.name);
    if (labFeaturesRequired && r.type === 'lab' && !r.features.length) warn('Lab has no features; lab courses may not find a match', r.name);
    for (const window of r.unavailable || []) {
      if (!ds.timeGrid.days.includes(window.day) || window.slots.some((slot) => !slotIds.includes(slot))) err('Room availability uses an unknown day or slot', r.name);
    }
  });
  area = 'courses';
  ds.courses.forEach((c) => {
    if (c.type === 'lab') {
      if (Number(c.contactHours) !== 3) warn('Lab contact hours were normalised to 3', c.code);
      if (c.requiredRoomType !== 'lab') warn('Lab room requirement was normalised', c.code);
    }
    if (c.requiredFeatures.some((f) => !ds.rooms.some((r) => (r.features || []).includes(f)))) {
      warn('No room has the required feature for this course', `${c.code} · ${c.requiredFeatures.join(', ')}`);
    }
  });
  area = 'settings';
  (ds.timeGrid.blocked || []).forEach((w) => {
    if (!ds.timeGrid.days.includes(w.day)) err('Blocked window uses an unknown day', w.day);
  });

  return { errors, warnings };
}
