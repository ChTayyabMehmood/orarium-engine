/* Teaching-allocation and faculty-availability import from CSV or Excel rows. */
export const ASSIGNMENT_HEADERS = ['id', 'courseId', 'teacherId', 'sectionIds', 'studentCount', 'roomLock', 'blockPattern'];
export const AVAILABILITY_HEADERS = ['teacherId', 'kind', 'appliesTo', 'day', 'periods', 'reason'];

export const ASSIGNMENT_TEMPLATE_ROWS = [ASSIGNMENT_HEADERS, ['A-001', 'CS-101', 'T-001', 'BSCS-1A|BSCS-1B', '60', 'R-101|R-102', '2+1']];
export const AVAILABILITY_TEMPLATE_ROWS = [AVAILABILITY_HEADERS,
  ['T-001', 'unavailable', 'all', 'Mon', '1|2', 'Committee'],
  ['T-001', 'avoid', 'lab', 'Fri', 'all', 'Prefers no Friday labs']];

export const toCSV = (rows) => rows.map((row) => row.map((cell) => {
  let text = String(cell ?? '');
  if (/^[\s]*[=+@-]/.test(text)) text = `'${text}`;
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}).join(',')).join('\n');

export const ASSIGNMENT_TEMPLATE = `${toCSV(ASSIGNMENT_TEMPLATE_ROWS)}\n`;
export const AVAILABILITY_TEMPLATE = `${toCSV(AVAILABILITY_TEMPLATE_ROWS)}\n`;

/* RFC-style quoted fields. Blank lines are skipped. */
export function parseCSVRows(text) {
  const rows = [];
  let row = [], cell = '', quoted = false, closed = false;
  text = String(text).replace(/^﻿/, '');
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') { quoted = false; closed = true; }
      else cell += c;
    } else if (c === '"' && !cell && !closed) quoted = true;
    else if (c === '"') throw new Error('Unexpected quote in CSV field.');
    else if (c === ',') { row.push(cell); cell = ''; closed = false; }
    else if (c === '\r' || c === '\n') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(cell); if (row.some((x) => x.trim())) rows.push(row);
      row = []; cell = ''; closed = false;
    } else if (closed && !/\s/.test(c)) throw new Error('Unexpected text after a quoted CSV field.');
    else if (!closed) cell += c;
  }
  if (quoted) throw new Error('Unclosed quoted CSV field.');
  row.push(cell); if (row.some((x) => x.trim())) rows.push(row);
  return rows;
}

/* Turn a header row plus data rows into records, keeping source row numbers. */
function records(rows, required, allowed, what) {
  const filled = rows.map((fields, i) => ({ fields: fields.map((x) => String(x ?? '').trim()), line: i + 1 }))
    .filter((r) => r.fields.some(Boolean));
  if (filled.length < 2) throw new Error(`The file must contain a header and at least one ${what}.`);
  const header = filled.shift().fields;
  while (header.length && !header[header.length - 1]) header.pop();
  const missing = required.filter((x) => !header.includes(x));
  const unknown = header.filter((x) => !allowed.includes(x));
  if (new Set(header).size !== header.length || missing.length) throw new Error(`The file requires unique headers: ${required.join(', ')}.`);
  if (unknown.length) throw new Error(`Unknown column(s): ${unknown.join(', ') || '(blank)'}. Allowed: ${allowed.join(', ')}.`);
  return filled.map(({ fields, line }) => {
    if (fields.slice(header.length).some(Boolean)) throw new Error(`Row ${line}: expected ${header.length} fields.`);
    return { line, item: Object.fromEntries(header.map((h, j) => [h, fields[j] || ''])) };
  });
}

const list = (value) => value.split('|').map((s) => s.trim()).filter(Boolean);

function fail(problems) {
  if (!problems.length) return;
  const more = problems.length > 8 ? ` …and ${problems.length - 8} more.` : '';
  const error = new Error(`${problems.slice(0, 8).join(' ')}${more} Nothing was imported.`);
  error.problems = problems;
  throw error;
}

/* Every row must be valid: allocations are never silently dropped. */
export function rowsToAssignments(rows) {
  const required = ['id', 'courseId', 'teacherId', 'sectionIds'];
  const problems = [];
  const seen = new Set();
  const out = records(rows, required, ASSIGNMENT_HEADERS, 'assignment').map(({ line, item }) => {
    const bad = (text) => problems.push(`Row ${line}: ${text}`);
    if (required.some((h) => !item[h])) bad('id, course, teacher and section IDs are required.');
    if (seen.has(item.id)) bad(`duplicate assignment ID ${item.id}.`);
    seen.add(item.id);
    const sectionIds = list(item.sectionIds || '');
    if (item.sectionIds && (!sectionIds.length || new Set(sectionIds).size !== sectionIds.length)) bad('invalid or duplicate section IDs.');
    const studentCount = item.studentCount ? Number(item.studentCount) : null;
    if (studentCount !== null && (!Number.isInteger(studentCount) || studentCount < 1)) bad('attendance must be a positive whole number.');
    const blockPattern = item.blockPattern ? item.blockPattern.split(/[+|]/).map((x) => Number(x.trim())) : [];
    if (blockPattern.some((n) => !Number.isInteger(n) || n < 1)) bad('session pattern must look like 2+1.');
    return { id: item.id, courseId: item.courseId, teacherId: item.teacherId, sectionIds,
      ...(studentCount !== null ? { studentCount } : {}),
      ...(item.roomLock ? { roomLock: list(item.roomLock) } : {}),
      ...(blockPattern.length ? { blockPattern } : {}) };
  });
  fail(problems);
  return out;
}

export const parseAssignmentCSV = (text) => rowsToAssignments(parseCSVRows(text));

/* Returns teacher copies with the windows named in the file replaced. For each
 * teacher, every (kind, appliesTo) pair present in the file replaces that pair. */
export function applyAvailabilityRows(dataset, rows) {
  const problems = [];
  const grid = dataset.timeGrid;
  const slotIds = grid.slots.map((s) => Number(s.slot_id ?? s.id));
  const groups = new Map();
  records(rows, ['teacherId', 'kind', 'day', 'periods'], AVAILABILITY_HEADERS, 'availability row').forEach(({ line, item }) => {
    const bad = (text) => problems.push(`Row ${line}: ${text}`);
    const teacher = dataset.teachers.find((t) => t.id === item.teacherId || t.name === item.teacherId);
    const kind = item.kind.toLowerCase();
    const scope = (item.appliesTo || 'all').toLowerCase();
    const day = grid.days.find((d) => d.toLowerCase() === item.day.toLowerCase());
    if (!teacher) bad(`unknown teacher ${item.teacherId || '(blank)'}.`);
    if (!['unavailable', 'avoid', 'prefer'].includes(kind)) bad('kind must be unavailable, avoid or prefer.');
    if (!['all', 'lab', 'theory'].includes(scope)) bad('appliesTo must be all, lab or theory.');
    if (!day) bad(`unknown day ${item.day || '(blank)'}.`);
    const numbers = item.periods.toLowerCase() === 'all' ? slotIds.map((_, i) => i + 1) : list(item.periods).map(Number);
    if (!numbers.length || numbers.some((n) => !Number.isInteger(n) || n < 1 || n > slotIds.length)) bad(`periods must be "all" or numbers 1-${slotIds.length} separated by |.`);
    if (problems.length) return;
    const key = JSON.stringify([teacher.id, kind, scope]);
    if (!groups.has(key)) groups.set(key, new Map());
    const days = groups.get(key);
    const window = days.get(day) || { day, slots: [], reason: item.reason || '' };
    window.slots = [...new Set([...window.slots, ...numbers.map((n) => slotIds[n - 1])])].sort((a, b) => a - b);
    days.set(day, window);
  });
  fail(problems);
  const teachers = new Map();
  groups.forEach((days, key) => {
    const [id, kind, scope] = JSON.parse(key);
    if (!teachers.has(id)) teachers.set(id, structuredClone(dataset.teachers.find((t) => t.id === id)));
    const t = teachers.get(id);
    const windows = [...days.values()];
    t.soft ||= {};
    if (scope === 'all' && kind === 'unavailable') t.hardUnavailable = windows;
    else if (scope === 'all' && kind === 'prefer') t.soft.preferredSlots = windows;
    else if (scope === 'all') t.soft.avoidSlots = windows;
    else if (kind === 'unavailable') t.typeUnavailable = { ...(t.typeUnavailable || {}), [scope]: windows };
    else {
      const field = kind === 'prefer' ? 'typePrefer' : 'typeAvoid';
      t.soft[field] = { ...(t.soft[field] || {}), [scope]: windows };
    }
  });
  return [...teachers.values()];
}

/* Pick the worksheet whose first filled row carries the expected headers. */
export function sheetWithHeaders(sheets, required) {
  const found = sheets.find((s) => {
    const header = (s.rows.find((r) => r.some((c) => String(c).trim())) || []).map((c) => String(c).trim());
    return required.every((h) => header.includes(h));
  });
  if (!found) throw new Error(`No worksheet has the headers ${required.join(', ')}.`);
  return found.rows;
}
