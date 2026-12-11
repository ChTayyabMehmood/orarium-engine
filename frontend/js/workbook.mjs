/* One Excel workbook for the whole department: export it, edit it, load it. */
import { KINDS, normalizeCourse, normalizeDataset, normalizeRoom, normalizeSection, normalizeTeacher, slotId, validateDataset } from './model.mjs';
import { applyAvailabilityRows, rowsToAssignments, ASSIGNMENT_HEADERS, AVAILABILITY_HEADERS } from './csv.mjs';
import { teacherPaint } from './availability.mjs';

const split = (text) => String(text || '').split('|').map((s) => s.trim()).filter(Boolean);

const TABLES = {
  teachers: { name: 'Teachers', headers: ['id', 'name', 'role', 'maxWeeklyHours', 'maxDailyHours', 'maxConsecutiveHours'], required: ['id', 'name'],
    numbers: ['maxWeeklyHours', 'maxDailyHours', 'maxConsecutiveHours'], choices: { role: ['regular', 'visiting'] },
    row: (t) => [t.id, t.name, t.role, t.maxWeeklyHours, t.maxDailyHours, t.maxConsecutiveHours ?? ''], build: (r) => r, normalize: normalizeTeacher },
  rooms: { name: 'Rooms', headers: ['id', 'name', 'type', 'capacity', 'building', 'features'], required: ['id', 'name', 'type', 'capacity'],
    numbers: ['capacity'], choices: { type: ['lecture', 'lab'] },
    row: (r) => [r.id, r.name, r.type, r.capacity, r.building || '', (r.features || []).join('|')],
    build: (r) => ({ ...r, ...(r.features !== undefined ? { features: split(r.features) } : {}) }), normalize: normalizeRoom },
  courses: { name: 'Courses', headers: ['id', 'code', 'title', 'type', 'creditHours', 'contactHours', 'requiredFeatures', 'roomLock', 'mode'], required: ['id', 'code', 'type'],
    numbers: ['creditHours', 'contactHours'], choices: { type: ['lecture', 'lab'], mode: ['physical', 'online'] },
    row: (c) => [c.id, c.code, c.title, c.type, c.creditHours, c.contactHours, (c.requiredFeatures || []).join('|'), (c.roomLock || []).join('|'), c.mode],
    build: (r) => ({ ...r, ...(r.requiredFeatures !== undefined ? { requiredFeatures: split(r.requiredFeatures) } : {}),
      ...(r.roomLock !== undefined ? { roomLock: split(r.roomLock) } : {}) }), normalize: normalizeCourse },
  sections: { name: 'Sections', headers: ['id', 'label', 'program', 'semester', 'strength', 'targetDays'], required: ['id', 'label', 'strength'],
    numbers: ['semester', 'strength', 'targetDays'], choices: {},
    row: (s) => [s.id, s.label, s.program, s.semester, s.strength, s.targetDays], build: (r) => r, normalize: normalizeSection },
};

function availabilityRows(dataset) {
  const grid = dataset.timeGrid;
  const rows = [];
  const kinds = { cannot: 'unavailable', avoid: 'avoid', prefer: 'prefer' };
  for (const teacher of dataset.teachers) {
    for (const scope of ['all', 'lab', 'theory']) {
      const paint = teacherPaint(grid, teacher, scope);
      for (const [state, kind] of Object.entries(kinds)) {
        for (const day of grid.days) {
          const periods = grid.slots.map((s, i) => (paint.get(`${day}|${slotId(s)}`) === state ? i + 1 : null)).filter(Boolean);
          if (periods.length) rows.push([teacher.id, kind, scope, day, periods.join('|'), '']);
        }
      }
    }
  }
  return rows;
}

export function dataSheets(dataset) {
  const sheet = (name, headers, rows) => ({ name, rows: [headers, ...rows], headerRows: [0], freeze: 1,
    styles: Object.fromEntries(headers.map((_, i) => [`${String.fromCharCode(65 + i)}1`, 'head'])) });
  return [
    ...Object.entries(TABLES).map(([kind, t]) => sheet(t.name, t.headers, dataset[kind].map(t.row))),
    sheet('Allocations', ASSIGNMENT_HEADERS, dataset.assignments.map((a) => [a.id, a.courseId, a.teacherId, a.sectionIds.join('|'), a.studentCount ?? '', (a.roomLock || []).join('|'), (a.blockPattern || []).join('+')])),
    sheet('Availability', AVAILABILITY_HEADERS, availabilityRows(dataset)),
    sheet('Periods', ['period', 'time'], dataset.timeGrid.slots.map((s, i) => [i + 1, `${s.start}-${s.end}`])),
    { name: 'Help', headerRows: [0], widths: [22, 80], rows: [['Topic', 'How to fill it'],
      ['Several values', 'Separate them with | (for example S1|S2).'],
      ['IDs', 'Keep IDs unchanged to update a record. Allocations refer to course, teacher and section IDs.'],
      ['Availability', 'kind: unavailable, avoid or prefer. appliesTo: all, lab or theory. periods: numbers from the Periods sheet, or all.'],
      ['Session pattern', 'For example 2+1; it must add up to the contact hours.']] },
  ];
}

const filled = (rows) => rows.filter((r) => r.some((c) => String(c ?? '').trim()));

/* Read a workbook into a candidate dataset. Every problem is reported with its
 * sheet and row, and a candidate is returned only when there are none. */
export function readDataWorkbook(sheets, dataset, mode = 'merge') {
  const problems = [];
  const counts = {};
  const next = structuredClone(dataset);
  const find = (name) => sheets.find((s) => s.name.trim().toLowerCase() === name.toLowerCase());
  if (!sheets.some((s) => ['teachers', 'rooms', 'courses', 'sections', 'allocations', 'availability'].includes(s.name.trim().toLowerCase()))) {
    return { problems: ['The workbook needs sheets named Teachers, Rooms, Courses, Sections, Allocations or Availability.'], counts };
  }
  for (const [kind, table] of Object.entries(TABLES)) {
    const sheet = find(table.name);
    if (mode === 'replace') next[kind] = [];
    if (!sheet || filled(sheet.rows).length < 2) continue;
    const rows = sheet.rows.map((cells, i) => ({ line: i + 1, cells: cells.map((c) => String(c ?? '').trim()) })).filter((r) => r.cells.some(Boolean));
    const header = rows.shift().cells.filter(Boolean);
    const absent = table.required.filter((h) => !header.includes(h));
    const unknown = header.filter((h) => !table.headers.includes(h));
    if (absent.length || unknown.length) {
      problems.push(`${table.name}: ${absent.length ? `missing column(s) ${absent.join(', ')}.` : `unknown column(s) ${unknown.join(', ')}.`}`);
      continue;
    }
    const seen = new Set();
    for (const { line, cells } of rows) {
      const record = Object.fromEntries(header.map((h, i) => [h, cells[i] || '']));
      const before = problems.length;
      const bad = (text) => problems.push(`${table.name} row ${line}: ${text}`);
      table.required.forEach((h) => { if (!record[h]) bad(`${h} is required.`); });
      table.numbers.forEach((h) => { if (record[h] && !(Number.isInteger(Number(record[h])) && Number(record[h]) >= (h === 'creditHours' || h === 'semester' ? 0 : 1))) bad(`${h} must be a positive whole number.`); });
      Object.entries(table.choices).forEach(([h, values]) => { if (record[h] && !values.includes(record[h].toLowerCase())) bad(`${h} must be ${values.join(' or ')}.`); });
      if (seen.has(record.id)) bad(`repeated id ${record.id}.`);
      seen.add(record.id);
      if (problems.length > before) continue;
      const given = Object.fromEntries(Object.entries(record).filter(([, v]) => v !== ''));
      const index = next[kind].findIndex((x) => x.id === record.id);
      const base = index >= 0 ? next[kind][index] : mode === 'replace' ? dataset[kind].find((x) => x.id === record.id) : null;
      const entity = table.normalize({ ...(base || {}), ...table.build(given) });
      // Availability and wishes are not columns here, so they are carried over.
      const merged = base ? { ...base, ...entity, ...(kind === 'teachers' ? { soft: base.soft, availableWindows: base.availableWindows, hardUnavailable: base.hardUnavailable } : {}),
        ...(kind === 'rooms' ? { unavailable: base.unavailable } : {}) } : entity;
      if (index >= 0) next[kind][index] = merged;
      else next[kind].push(merged);
      counts[kind] = (counts[kind] || 0) + 1;
    }
  }

  const allocations = find('Allocations');
  if (mode === 'replace') next.assignments = [];
  if (allocations && filled(allocations.rows).length > 1) {
    try {
      const incoming = rowsToAssignments(allocations.rows);
      mergeAllocations(next, incoming, problems);
      counts.assignments = incoming.length;
    } catch (error) {
      (error.problems || [error.message]).forEach((p) => problems.push(`Allocations: ${p}`));
    }
  }

  const availability = find('Availability');
  if (availability && filled(availability.rows).length > 1) {
    try {
      const teachers = applyAvailabilityRows(next, availability.rows);
      teachers.forEach((t) => { next.teachers[next.teachers.findIndex((x) => x.id === t.id)] = t; });
      counts.availability = teachers.length;
    } catch (error) {
      (error.problems || [error.message]).forEach((p) => problems.push(`Availability: ${p}`));
    }
  }
  if (!problems.length) problems.push(...structuralProblems(next));
  return problems.length ? { problems, counts } : { problems, counts, dataset: normalizeDataset(next) };
}

export function mergeAllocations(dataset, incoming, problems) {
  const by = (list, fields) => (value) => list.find((x) => fields.some((f) => String(x[f]) === String(value)));
  const course = by(dataset.courses, ['id', 'code']), teacher = by(dataset.teachers, ['id', 'name']), section = by(dataset.sections, ['id', 'label']);
  for (const a of incoming) {
    const c = course(a.courseId), t = teacher(a.teacherId), sections = a.sectionIds.map(section);
    const unknown = [!c && `course ${a.courseId}`, !t && `teacher ${a.teacherId}`, sections.some((s) => !s) && `section in ${a.sectionIds.join('|')}`].filter(Boolean);
    if (unknown.length) { problems.push(`Allocation ${a.id}: unknown ${unknown.join(', ')}.`); continue; }
    const index = dataset.assignments.findIndex((x) => x.id === a.id);
    const old = index >= 0 ? dataset.assignments[index] : null;
    const value = { ...(old || {}), ...a, offeringId: a.id, courseId: c.id, teacherId: t.id, sectionIds: sections.map((s) => s.id), shared: sections.length > 1,
      blockPattern: c.type === 'lab' ? [3] : a.blockPattern?.length ? a.blockPattern : old?.courseId === c.id ? old.blockPattern || [] : [] };
    if (index >= 0) dataset.assignments[index] = value;
    else dataset.assignments.push(value);
  }
}

/* Problems that would corrupt relationships; the rest is shown after import. */
export function structuralProblems(dataset) {
  const structural = /missing course|missing teacher|missing section|missing eligible room|assigned twice|Duplicate|has no sections|block pattern does not match/;
  return validateDataset(dataset).errors.filter((e) => structural.test(e.message)).map((e) => `${e.message}: ${e.detail}`);
}

export const emptyDataset = (like) => normalizeDataset({
  meta: { ...like.meta, name: like.meta.term || 'New timetable' }, timeGrid: like.timeGrid, constraints: like.constraints,
  teachers: [], rooms: [], courses: [], sections: [], assignments: [],
});

export const kindName = (kind) => KINDS[kind]?.plural || kind;
