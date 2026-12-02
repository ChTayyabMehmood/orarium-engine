/* Timetable grids shared by the Excel export and the print view. */
import { qualityMetrics, QUALITY_LABELS } from './quality.mjs';

const slotNumber = (s) => Number(s.slot_id ?? s.id);
const MODES = {
  section: { list: 'sections', title: 'By section', has: (s, id) => (s.sectionIds || []).includes(id) },
  teacher: { list: 'teachers', title: 'By teacher', has: (s, id) => s.teacherId === id },
  room: { list: 'rooms', title: 'By room', has: (s, id) => s.roomId === id },
};

/* One weekly grid per entity: rows are periods, columns are days. */
export function timetableGrids(dataset, sessions, mode, ids = null) {
  const { list, has } = MODES[mode];
  const grid = dataset.timeGrid;
  const courses = new Map(dataset.courses.map((c) => [c.id, c]));
  const teachers = new Map(dataset.teachers.map((t) => [t.id, t]));
  const sections = new Map(dataset.sections.map((s) => [s.id, s]));
  const describe = (s) => [
    courses.get(s.courseId)?.code || s.courseId,
    mode !== 'teacher' ? teachers.get(s.teacherId)?.name || s.teacherId : null,
    mode !== 'section' ? (s.sectionIds || []).map((id) => sections.get(id)?.label || id).join(', ') : null,
    mode !== 'room' ? s.roomId || 'Online' : null,
  ].filter(Boolean).join('\n');
  return dataset[list].filter((e) => (ids ? ids.includes(e.id) : sessions.some((s) => has(s, e.id)))).map((entity) => {
    const own = sessions.filter((s) => has(s, entity.id));
    const rows = grid.slots.map((slot) => [`${slot.start}-${slot.end}`, ...grid.days.map((day) => {
      const id = slotNumber(slot);
      const here = own.filter((s) => s.day === day && s.slots.includes(id));
      if (here.length) return here.map(describe).join('\n---\n');
      const closed = (grid.blocked || []).find((w) => w.day === day && w.slots.includes(id));
      return closed ? closed.reason || 'Blocked' : '';
    })]);
    return { title: entity.label || entity.name || entity.id, header: ['Time', ...grid.days], rows };
  });
}

export function sessionRows(dataset, sessions) {
  const courses = new Map(dataset.courses.map((c) => [c.id, c]));
  const teachers = new Map(dataset.teachers.map((t) => [t.id, t]));
  const sections = new Map(dataset.sections.map((s) => [s.id, s]));
  const slot = (id) => dataset.timeGrid.slots.find((s) => slotNumber(s) === Number(id)) || { start: '', end: '' };
  const days = dataset.timeGrid.days;
  const rows = [...sessions].sort((a, b) => days.indexOf(a.day) - days.indexOf(b.day) || a.startSlot - b.startSlot)
    .flatMap((s) => (s.sectionIds?.length ? s.sectionIds : ['']).map((sid) => {
      const course = courses.get(s.courseId) || {};
      return [sections.get(sid)?.label || sid, sections.get(sid)?.program || '', course.code || s.courseId, course.title || '',
        teachers.get(s.teacherId)?.name || s.teacherId, s.roomId || 'ONLINE', s.day, slot(s.startSlot).start,
        slot(s.startSlot + s.duration - 1).end, s.duration, course.type || s.kind, s.offeringId || s.assignmentId];
    }));
  return [['Section', 'Program', 'Course code', 'Course title', 'Teacher', 'Room', 'Day', 'Start', 'End', 'Duration (h)', 'Type', 'Assignment ID'], ...rows];
}

export function workbookSheets(dataset, schedule) {
  const sessions = schedule.sessions || [];
  const sheets = [{ name: 'Sessions', rows: sessionRows(dataset, sessions), headerRows: [0] }];
  for (const [mode, { title }] of Object.entries(MODES)) {
    const rows = [], headerRows = [];
    for (const table of timetableGrids(dataset, sessions, mode)) {
      headerRows.push(rows.length, rows.length + 1);
      rows.push([table.title], table.header, ...table.rows, []);
    }
    if (rows.length) sheets.push({ name: title, rows, headerRows });
  }
  const metrics = qualityMetrics(dataset, sessions);
  sheets.push({ name: 'Summary', headerRows: [0], rows: [['Measure', 'Value'],
    ['Term', dataset.meta?.term || ''], ['Generated', schedule.generatedAt || ''],
    ['Independently verified by the engine', schedule.verification && !schedule.verification.hard_violations ? 'yes' : 'no'],
    ['Session blocks', sessions.length],
    ...Object.entries(metrics).map(([key, value]) => [QUALITY_LABELS[key], value])] });
  return sheets;
}
