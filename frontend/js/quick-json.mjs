/* Validate and merge an atomic partial import without discarding existing work. */
import { normalizeSection, normalizeTeacher, normalizeRoom, normalizeCourse, normalizeAssignment, slotId } from './model.mjs';
import { structuralProblems } from './workbook.mjs';

const FIELDS = {
  sections: ['id', 'label', 'program', 'semester', 'strength', 'targetDays'],
  teachers: ['id', 'name', 'role', 'maxWeeklyHours', 'maxDailyHours', 'maxConsecutiveHours', 'availableWindows', 'hardUnavailable', 'typeUnavailable', 'soft'],
  rooms: ['id', 'name', 'type', 'capacity', 'building', 'features', 'category', 'unavailable'],
  courses: ['id', 'code', 'title', 'type', 'contactHours', 'creditHours', 'mode', 'requiredFeatures', 'roomLock', 'labCategory'],
  assignments: ['id', 'courseId', 'teacherId', 'sectionIds', 'studentCount', 'roomLock', 'blockPattern', 'pinned', 'electiveGroup', 'notes'],
};
const NORMALIZE = { sections: normalizeSection, teachers: normalizeTeacher, rooms: normalizeRoom, courses: normalizeCourse, assignments: normalizeAssignment };
const REQUIRED = { sections: ['label'], teachers: ['name'], rooms: ['name', 'type', 'capacity'], courses: ['code', 'type', 'contactHours'], assignments: ['courseId', 'teacherId', 'sectionIds'] };
const isObject = (value) => value && typeof value === 'object' && !Array.isArray(value);
const bad = (where, message) => { throw new Error(`${where}: ${message}`); };
const knownFields = (where, obj, keys) => {
  if (!isObject(obj)) bad(where, 'must be an object.');
  const unknown = Object.keys(obj).filter((key) => !keys.includes(key));
  if (unknown.length) bad(where, `unknown fields ${unknown.join(', ')}.`);
};

export function prepareQuickJson(data, input) {
  knownFields('JSON', input, Object.keys(FIELDS));
  const next = structuredClone(data);
  const counts = Object.fromEntries(Object.keys(FIELDS).map((key) => [key, 0]));
  const validSlots = new Set(data.timeGrid.slots.map(slotId));
  const windows = (where, list) => {
    if (!Array.isArray(list)) bad(where, 'must be an array of time windows.');
    list.forEach((window) => {
      knownFields(where, window, ['day', 'slots', 'reason']);
      if (!data.timeGrid.days.includes(window.day) || !Array.isArray(window.slots) || !window.slots.length || window.slots.some((s) => !Number.isInteger(s) || !validSlots.has(s)) || ('reason' in window && typeof window.reason !== 'string')) bad(where, 'needs a valid day and a non-empty array of slot IDs from the current week.');
    });
  };
  const strings = (where, list, nonempty = false) => {
    if (!Array.isArray(list) || (nonempty && !list.length) || list.some((s) => typeof s !== 'string' || !s.trim())) bad(where, 'must be an array of non-empty strings.');
    if (new Set(list).size !== list.length) bad(where, 'contains duplicate entries.');
  };
  const scopes = (where, value) => {
    knownFields(where, value, ['lab', 'theory']);
    Object.entries(value).forEach(([scope, list]) => windows(`${where}.${scope}`, list));
  };
  for (const kind of Object.keys(FIELDS)) {
    if (!(kind in input)) continue;
    if (!Array.isArray(input[kind])) bad(kind, 'must be an array.');
    const seen = new Set();
    for (const [index, row] of input[kind].entries()) {
      const where = `${kind}[${index + 1}]`;
      knownFields(where, row, FIELDS[kind]);
      if (typeof row.id !== 'string' || !row.id.trim() || row.id !== row.id.trim()) bad(where, 'provide an ID without surrounding spaces.');
      if (seen.has(row.id)) bad(where, `duplicate ID ${row.id}.`);
      seen.add(row.id);
      const pos = next[kind].findIndex((item) => item.id === row.id);
      const old = pos < 0 ? null : next[kind][pos];
      if (!old) REQUIRED[kind].forEach((key) => { if (!(key in row)) bad(where, `new records need a ${key}.`); });
      for (const key of ['semester', 'strength', 'targetDays', 'maxWeeklyHours', 'maxDailyHours', 'maxConsecutiveHours', 'capacity', 'contactHours', 'creditHours', 'studentCount']) {
        if (key in row && row[key] !== null && (!Number.isInteger(row[key]) || row[key] < 1)) bad(where, `${key} must be a positive whole number.`);
        if (key in row && row[key] === null && key !== 'studentCount') bad(where, `${key} must be a positive whole number.`);
      }
      for (const key of ['label', 'name', 'program', 'code', 'courseId', 'teacherId']) {
        if (key in row && (typeof row[key] !== 'string' || !row[key].trim())) bad(where, `${key} must be non-empty text.`);
      }
      for (const key of ['title', 'building', 'category', 'labCategory', 'electiveGroup', 'notes']) {
        if (key in row && typeof row[key] !== 'string') bad(where, `${key} must be text.`);
      }
      const choices = { role: ['regular', 'visiting'], type: kind === 'courses' ? ['lecture', 'lab'] : ['lecture', 'lab'], mode: ['physical', 'online'] };
      for (const [key, values] of Object.entries(choices)) if (key in row && !values.includes(row[key])) bad(where, `${key} must be ${values.join(' or ')}.`);
      for (const key of ['features', 'requiredFeatures', 'roomLock', 'sectionIds']) if (key in row) strings(`${where}.${key}`, row[key], key === 'sectionIds');
      for (const key of ['availableWindows', 'hardUnavailable', 'unavailable']) if (key in row) windows(`${where}.${key}`, row[key]);
      if ('typeUnavailable' in row) scopes(`${where}.typeUnavailable`, row.typeUnavailable);
      if ('soft' in row) {
        knownFields(`${where}.soft`, row.soft, ['avoidSlots', 'preferredSlots', 'typeAvoid', 'typePrefer']);
        for (const key of ['avoidSlots', 'preferredSlots']) if (key in row.soft) windows(`${where}.soft.${key}`, row.soft[key]);
        for (const key of ['typeAvoid', 'typePrefer']) if (key in row.soft) scopes(`${where}.soft.${key}`, row.soft[key]);
      }
      if ('blockPattern' in row && (!Array.isArray(row.blockPattern) || row.blockPattern.some((v) => !Number.isInteger(v) || v < 1))) bad(where, 'blockPattern must be an array of positive whole numbers.');
      if ('pinned' in row && row.pinned !== null) {
        knownFields(`${where}.pinned`, row.pinned, ['day', 'slot']);
        if (!data.timeGrid.days.includes(row.pinned.day) || !validSlots.has(row.pinned.slot)) bad(where, 'pinned needs a valid day and slot ID.');
      }
      const combined = { ...old, ...row, ...(row.soft ? { soft: { ...old?.soft, ...row.soft } } : {}) };
      if (kind === 'courses' && ('type' in row || 'mode' in row)) delete combined.requiredRoomType;
      if (kind === 'courses' && combined.type === 'lab' && combined.contactHours !== 3) bad(where, 'labs must have 3 contact hours.');
      const value = NORMALIZE[kind](combined);
      if (pos < 0) next[kind].push(value); else next[kind][pos] = value;
      counts[kind]++;
    }
  }
  if (!Object.values(counts).some(Boolean)) throw new Error('Add at least one record.');
  for (const row of input.courses || []) {
    for (const id of row.roomLock || []) if (!next.rooms.some((room) => room.id === id)) bad(`courses ${row.id}`, `unknown room ID ${id}.`);
  }
  for (const row of input.assignments || []) {
    const assignment = next.assignments.find((item) => item.id === row.id);
    const course = next.courses.find((item) => item.id === assignment.courseId);
    if (!course) bad(`assignments ${row.id}`, `unknown course ID ${assignment.courseId}.`);
    if (!next.teachers.some((teacher) => teacher.id === assignment.teacherId)) bad(`assignments ${row.id}`, `unknown teacher ID ${assignment.teacherId}.`);
    for (const id of assignment.sectionIds) if (!next.sections.some((section) => section.id === id)) bad(`assignments ${row.id}`, `unknown section ID ${id}.`);
    for (const id of assignment.roomLock) if (!next.rooms.some((room) => room.id === id)) bad(`assignments ${row.id}`, `unknown room ID ${id}.`);
    if (assignment.blockPattern.length && assignment.blockPattern.reduce((a, b) => a + b, 0) !== course.contactHours) bad(`assignments ${row.id}`, 'blockPattern must total the course contact hours.');
    if (course.type === 'lab' && assignment.blockPattern.length && (assignment.blockPattern.length !== 1 || assignment.blockPattern[0] !== 3)) bad(`assignments ${row.id}`, 'labs require one 3-hour block.');
  }
  const baseline = new Set(structuralProblems(data));
  const introduced = structuralProblems(next).filter((problem) => !baseline.has(problem));
  if (introduced.length) throw new Error(introduced.join(' '));
  return { dataset: next, counts };
}
