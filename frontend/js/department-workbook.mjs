/* Import programme worksheets headed Course Code / Course Title / Mon–Fri. */
import { DEFAULT_TIME_GRID, blockId, normalizeDataset, patternFor } from './model.mjs';

const { days, slots } = DEFAULT_TIME_GRID;
const clean = (value) => String(value ?? '').replace(/\s+/g, ' ').trim();
const key = (value) => clean(value).toUpperCase().replace(/\s/g, '');
const graduate = new Set(['MSAI', 'PHDCS']);
const knownLabs = new Set(['PL1', 'PL2', 'SL1', 'SL2', 'NW-L', 'E-L']);
const visiting = (value) => /^(V|VFM|VISITING)$/i.test(value);
const teacherName = (value) => clean(value).replace(/\s*\((?:P|V)FM\)$/i, '');
const teacherKey = (value) => teacherName(value).toLowerCase().replace(/[.]/g, '').replace(/\s+/g, ' ');
const roomAlias = (value) => key(value).replace(/^FT-(\d+)$/, 'FT$1');

function clock(hour, minute) {
  const h = Number(hour);
  return (h < 8 ? h + 12 : h) * 60 + Number(minute);
}

function parsePlacement(raw, day) {
  const match = clean(raw).match(/^(\d{1,2}):(\d{2})\s*[-–—]+\s*(\d{1,2}):(\d{2})\s*\(?\s*([^()]*)\)?$/);
  if (!match || !clean(match[5])) return null;
  const [, h1, m1, h2, m2, room] = match;
  const start = clock(h1, m1), finish = clock(h2, m2) + (Number(m2) === 25 ? 5 : 0);
  const startSlot = (start - 510) / 60, duration = (finish - start) / 60;
  if (m1 !== '30' || ![25, 30].includes(Number(m2)) || !Number.isInteger(startSlot)
      || !Number.isInteger(duration) || duration <= 0) return null;
  return { day, startSlot, duration, roomId: key(room) === 'ONLINE' ? null : roomAlias(room) };
}

function columns(row) {
  const headers = row.map((value) => clean(value).toLowerCase());
  const result = {
    code: headers.indexOf('course code'), title: headers.indexOf('course title'),
    credit: headers.indexOf('cr. hrs'), teacher: headers.indexOf('resource person'),
    role: headers.indexOf('status'), type: headers.findIndex((v) => v === 'type' || v === 'course/lab'),
    days: days.map((day) => headers.indexOf(day.toLowerCase())),
  };
  return [result.code, result.title, result.credit, result.teacher, ...result.days].every((v) => v >= 0) ? result : null;
}

function scanSheets(sheets, issues) {
  const rows = [], sections = [], skippedSheets = [];
  for (const sheet of sheets) {
    const program = clean(sheet.name).toUpperCase();
    if (graduate.has(program.replace(/[\s-]/g, ''))) { skippedSheets.push(program); continue; }
    const headerRow = sheet.rows.findIndex((row) => columns(row));
    if (headerRow < 0) { skippedSheets.push(program); continue; }
    const col = columns(sheet.rows[headerRow]);
    let typeColumn = col.type;
    let section = null;
    sheet.rows.slice(headerRow + 1).forEach((row, i) => {
      const source = `${sheet.name} row ${headerRow + i + 2}`;
      const title = clean(row[col.title]), code = clean(row[col.code]);
      const group = title.match(/^Semester[\s-]*(\d+)\s*([A-Z])\b/i);
      if (group) {
        const header = row.findIndex((value) => /^(type|course\/lab)$/i.test(clean(value)));
        if (header >= 0) typeColumn = header;
        const [, year, letter] = group;
        const semester = Number(year), suffix = letter.toUpperCase();
        section = { id: `${program}-${semester}${suffix}`, label: `${program} ${semester}${suffix}`,
          program, semester, strength: 40, targetDays: semester >= 7 ? 3 : 4 };
        if (sections.some((s) => s.id === section.id)) throw new Error(`${source} repeats section ${section.label}.`);
        sections.push(section);
        return;
      }
      if (!code || /^course code$/i.test(code)) {
        if (title && !/^total credit hours/i.test(title)) issues.push(`${source}: ${title}`);
        return;
      }
      const name = clean(row[col.teacher]);
      const creditValue = clean(row[col.credit]), credit = Number(creditValue);
      if (!section || !title || !name || !creditValue || !Number.isInteger(credit) || credit < 0) {
        throw new Error(`${source}: review the section, course, credit hours and resource person for ${code}.`);
      }
      const type = clean(row[typeColumn]).toLowerCase() || (/^(AIL|CEL|CSL|GSL|ITL|SEL)\s*\d/i.test(code) ? 'lab' : 'course');
      const placements = [];
      col.days.forEach((index, j) => {
        const value = clean(row[index]);
        if (!value) return;
        const adjusted = value.replace(/(-\s*\d{1,2}):24(?=\s*\()/, '$1:25');
        if (adjusted !== value) issues.push(`${source}: ${days[j]} end minute :24 was read as :25. Confirm the original time.`);
        const placement = parsePlacement(adjusted, days[j]);
        if (placement) placements.push(placement);
        else issues.push(`${source}: ${days[j]} placement “${value}” could not be read.`);
      });
      rows.push({ section, source, code, title, credit, name, type, role: clean(row[col.role]), placements });
    });
  }
  return { rows, sections, skippedSheets };
}

export function importDepartmentWorkbook(sheets, { term, institution }) {
  const issues = [];
  const { rows, sections, skippedSheets } = scanSheets(sheets, issues);
  if (!rows.length) throw new Error('No programme sheets with course allocations and Monday–Friday columns were found.');
  const teachers = new Map(), courses = new Map(), assignments = new Map();
  const roomIds = new Set(), labs = new Set(knownLabs);
  const drafts = [], weeklyLoad = new Map();

  for (const row of rows) {
    for (const p of row.placements) {
      if (p.roomId) roomIds.add(p.roomId);
      if (p.roomId && row.type === 'lab' && p.duration === 3) labs.add(p.roomId);
    }
  }

  for (const row of rows) {
    const { source, code, title, credit, name, placements } = row;
    if (!placements.length && (/\b(FYP|PROJECT)\b/i.test(`${code} ${title}`) || ['project', 'i', 'ii'].includes(row.type))) {
      issues.push(`${source}: ${code} ${title} has no timetabled hours and is held for coordinator review.`);
      continue;
    }
    const teacherId = teacherKey(name);
    if (!teachers.has(teacherId)) teachers.set(teacherId, { id: `T${teachers.size + 1}`, name: teacherName(name), role: 'regular',
      maxDailyHours: 7 });
    const teacher = teachers.get(teacherId);
    if (visiting(row.role) || /\(VFM\)$/i.test(name)) teacher.role = 'visiting';

    const observed = placements.reduce((total, p) => total + p.duration, 0);
    const isLab = row.type === 'lab' && !(credit === 0 && observed === 1 && !/\blab\b/i.test(title));
    if (row.type === 'lab' && !isLab) issues.push(`${source}: ${code} is marked Lab but shows one theory hour in a classroom. Review its type.`);
    const online = placements.length > 0 && placements.every((p) => p.roomId === null);
    if (placements.some((p) => p.roomId === null) && !online) issues.push(`${source}: ${code} mixes online and room placements. Review its delivery mode.`);
    const contactHours = isLab ? 3 : credit <= 1 ? observed || 1 : credit;
    if (credit === 0 || (!isLab && observed !== contactHours) || (!isLab && credit === 1 && contactHours > 1)) {
      issues.push(`${source}: ${code} has ${credit} credit(s) and ${observed} observed hours. The draft requires ${contactHours} contact hours.`);
    }
    const specialized = isLab && (/physics|electronics|circuit/i.test(title) || placements.some((p) => p.roomId === 'E-L'));
    const type = isLab ? 'lab' : 'lecture';
    const courseKey = JSON.stringify([key(code), type, credit, contactHours, online, specialized]);
    if (!courses.has(courseKey)) courses.set(courseKey, { id: `C${courses.size + 1}`, code, title, type,
      mode: online ? 'online' : 'physical', creditHours: credit, contactHours,
      requiredFeatures: isLab ? [specialized ? 'electronics' : 'computing'] : [] });
    const course = courses.get(courseKey);
    for (const p of placements.filter((p) => p.startSlot < 0 || p.startSlot + p.duration > slots.length)) {
      issues.push(`${source}: ${code} has a ${p.day} placement outside the daytime grid. Its allocation is kept.`);
    }
    const actualPattern = placements.map((p) => p.duration);
    const pattern = patternFor(course);
    if (!isLab && credit === 3 && actualPattern.join('+') === '1+2') pattern.reverse();
    if (!isLab && credit < 3 && contactHours === 3 && actualPattern.join('+') === '3') pattern.splice(0, pattern.length, 3);
    const signature = JSON.stringify([course.id, teacher.id, placements.length ? placements : source]);
    const joined = assignments.get(signature);
    if (joined) {
      if (joined.sectionIds.includes(row.section.id)) throw new Error(`${source}: ${code} repeats in ${row.section.label}.`);
      joined.sectionIds.push(row.section.id);
      joined.notes += `; ${source}`;
      issues.push(`${joined.notes}: identical ${code} allocations were joined as a shared class. Confirm enrollment.`);
      continue;
    }
    const id = `A${assignments.size + 1}`;
    assignments.set(signature, { id, courseId: course.id, teacherId: teacher.id, sectionIds: [row.section.id],
      blockPattern: pattern, notes: source });
    weeklyLoad.set(teacher.id, (weeklyLoad.get(teacher.id) || 0) + contactHours);
    const unused = [...placements];
    for (const [blockIndex, duration] of pattern.entries()) {
      const index = unused.findIndex((p) => p.duration === duration);
      if (index < 0) continue;
      const [p] = unused.splice(index, 1);
      if (p.startSlot < 0 || p.startSlot + duration > slots.length) continue;
      if (p.roomId && labs.has(p.roomId) !== isLab) {
        issues.push(`${source}: ${code} was assigned to ${p.roomId} of the wrong type in the source.`);
      }
      drafts.push({ ...p, id: blockId(id, blockIndex), offeringId: id, blockIndex,
        slots: Array.from({ length: duration }, (_, offset) => p.startSlot + offset) });
    }
    if (unused.length) issues.push(`${source}: ${code} has historical periods that do not match its required session pattern.`);
  }
  const rooms = Array.from(roomIds).sort().map((id) => ({ id, name: id, capacity: 80,
    type: labs.has(id) ? 'lab' : 'lecture', features: labs.has(id) ? [id === 'E-L' ? 'electronics' : 'computing'] : [] }));
  const review = { sourceRows: rows.length, historicalSessions: drafts.length, skippedSheets, issues };
  const dataset = normalizeDataset({
    meta: { name: `${institution} — ${term}`, term, institution, source: 'department-workbook', importReview: review,
      notes: 'Working assumptions for missing scheduling inputs. Confirm them with the department before publication.' },
    timeGrid: DEFAULT_TIME_GRID,
    constraints: { minDaysPerSection: 1, maxDaysPerSection: 5, maxTeacherDailyHours: 7, hardCourseSpread: false },
    sections, rooms, teachers: Array.from(teachers.values()).map((t) => ({ ...t, maxWeeklyHours: Math.max(15, weeklyLoad.get(t.id)) })),
    courses: Array.from(courses.values()), assignments: Array.from(assignments.values()),
  });
  return { dataset, schedule: { schema: 'orarium.schedule.v1', sessions: drafts, lockedSessions: [] }, review };
}
