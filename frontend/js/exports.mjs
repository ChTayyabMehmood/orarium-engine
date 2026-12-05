/* Readable timetable layouts shared by the Excel export and the print view. */
import { slotId } from './model.mjs';
import { qualityMetrics, QUALITY_LABELS } from './quality.mjs';

export const VIEWS = {
  section: { list: 'sections', title: 'Sections', label: 'Section', has: (s, id) => (s.sectionIds || []).includes(id) },
  teacher: { list: 'teachers', title: 'Teachers', label: 'Teacher', has: (s, id) => s.teacherId === id },
  room: { list: 'rooms', title: 'Rooms', label: 'Room', has: (s, id) => s.roomId === id },
};

function lookups(dataset) {
  const courses = new Map(dataset.courses.map((c) => [c.id, c]));
  const teachers = new Map(dataset.teachers.map((t) => [t.id, t]));
  const sections = new Map(dataset.sections.map((s) => [s.id, s]));
  const rooms = new Map(dataset.rooms.map((r) => [r.id, r]));
  return {
    course: (id) => courses.get(id) || { code: id, title: '' },
    teacher: (id) => teachers.get(id)?.name || id,
    section: (id) => sections.get(id)?.label || id,
    program: (id) => sections.get(id)?.program || '',
    room: (id) => (id ? rooms.get(id)?.name || id : 'Online'),
  };
}

const describe = (names, s, mode) => [
  names.course(s.courseId).code,
  mode === 'section' ? names.course(s.courseId).title : null,
  mode !== 'teacher' ? names.teacher(s.teacherId) : null,
  mode !== 'section' ? (s.sectionIds || []).map(names.section).join(', ') : null,
  mode !== 'room' ? names.room(s.roomId) : null,
].filter(Boolean).join('\n');

/* One weekly grid per entity. A cell is null when the class above covers it. */
export function timetableGrids(dataset, sessions, mode, ids = null) {
  const { list, has } = VIEWS[mode];
  const grid = dataset.timeGrid;
  const names = lookups(dataset);
  return dataset[list].filter((e) => (ids ? ids.includes(e.id) : sessions.some((s) => has(s, e.id)))).map((entity) => {
    const own = sessions.filter((s) => has(s, entity.id));
    const rows = grid.slots.map((slot) => ({
      time: `${slot.start}–${slot.end}`,
      cells: grid.days.map((day) => {
        const id = slotId(slot);
        const here = own.filter((s) => s.day === day && s.slots.includes(id));
        if (here.length) {
          const only = here.length === 1 ? here[0] : null;
          if (only && only.startSlot !== id) return null;
          return { text: here.map((s) => describe(names, s, mode)).join('\n— and —\n'), span: only ? only.slots.length : 1,
            style: names.course(here[0].courseId).type === 'lab' ? 'lab' : 'lecture' };
        }
        const closed = (grid.blocked || []).find((w) => w.day === day && w.slots.includes(id));
        return closed ? { text: closed.reason || 'Closed', span: 1, style: 'closed' } : { text: '', span: 1, style: 'free' };
      }),
    }));
    return { title: entity.label || entity.name || entity.id, corner: 'Time', columns: grid.days, rows };
  });
}

/* The department master: one table per day, rooms against periods. */
export function departmentGrids(dataset, sessions) {
  const grid = dataset.timeGrid;
  const names = lookups(dataset);
  const online = sessions.some((s) => !s.roomId);
  const rooms = [...dataset.rooms.map((r) => r.id), ...(online ? [null] : [])];
  return grid.days.map((day) => ({
    title: `Department · ${day}`, corner: 'Room', columns: grid.slots.map((s) => `${s.start}–${s.end}`),
    rows: rooms.map((roomId) => ({
      time: names.room(roomId),
      cells: grid.slots.map((slot) => {
        const id = slotId(slot);
        const here = sessions.filter((s) => s.day === day && (s.roomId || null) === roomId && s.slots.includes(id));
        if (here.length) {
          const only = here.length === 1 ? here[0] : null;
          if (only && only.startSlot !== id) return null;
          return { text: here.map((s) => `${names.course(s.courseId).code}\n${s.sectionIds.map(names.section).join(', ')}\n${names.teacher(s.teacherId)}`).join('\n— and —\n'),
            span: only ? only.slots.length : 1, style: names.course(here[0].courseId).type === 'lab' ? 'lab' : 'lecture' };
        }
        const closed = (grid.blocked || []).find((w) => w.day === day && w.slots.includes(id));
        return closed ? { text: closed.reason || 'Closed', span: 1, style: 'closed' } : { text: '', span: 1, style: 'free' };
      }),
    })),
  }));
}

export const tablesFor = (dataset, sessions, view, ids = null) => (view === 'department'
  ? departmentGrids(dataset, sessions) : timetableGrids(dataset, sessions, view, ids));

const column = (index) => (index < 26 ? '' : String.fromCharCode(64 + Math.floor(index / 26))) + String.fromCharCode(65 + (index % 26));

function gridSheet(name, tables, subtitle, across) {
  const rows = [], styles = {}, merges = [], pageBreaks = [];
  const width = Math.max(...tables.map((t) => t.columns.length)) + 1;
  tables.forEach((table, number) => {
    if (number) pageBreaks.push(rows.length);
    for (const [text, style] of [[table.title, 'title'], [subtitle, null]]) {
      const line = rows.length + 1;
      if (style) styles[`A${line}`] = style;
      merges.push(`A${line}:${column(width - 1)}${line}`);
      rows.push([text]);
    }
    const header = rows.length + 1;
    rows.push([table.corner, ...table.columns]);
    rows.at(-1).forEach((_, i) => { styles[`${column(i)}${header}`] = 'head'; });
    const first = rows.length + 1;
    table.rows.forEach((row) => {
      rows.push([row.time, ...row.cells.map((cell) => cell?.text || '')]);
      styles[`A${rows.length}`] = 'time';
    });
    table.rows.forEach((row, r) => row.cells.forEach((cell, c) => {
      if (!cell) return;
      // Periods run down a weekly grid and across the department master.
      const span = across ? 1 : cell.span;
      for (let k = 0; k < span; k++) styles[`${column(c + 1)}${first + r + k}`] = cell.style;
      if (span > 1) merges.push(`${column(c + 1)}${first + r}:${column(c + 1)}${first + r + span - 1}`);
    }));
    if (across) {
      table.rows.forEach((row, r) => row.cells.forEach((cell, c) => {
        if (!cell || cell.span < 2) return;
        for (let k = 0; k < cell.span; k++) styles[`${column(c + 1 + k)}${first + r}`] = cell.style;
        merges.push(`${column(c + 1)}${first + r}:${column(c + cell.span)}${first + r}`);
      }));
    }
    rows.push([]);
  });
  return { name, rows, styles, merges, pageBreaks, headerRows: [], landscape: true, widths: [14, ...Array(width - 1).fill(across ? 18 : 28)] };
}

export function sessionRows(dataset, sessions) {
  const names = lookups(dataset);
  const slot = (id) => dataset.timeGrid.slots.find((s) => slotId(s) === Number(id)) || { start: '', end: '' };
  const days = dataset.timeGrid.days;
  const rows = [...sessions].sort((a, b) => days.indexOf(a.day) - days.indexOf(b.day) || a.startSlot - b.startSlot)
    .flatMap((s) => s.sectionIds.map((sid) => {
      const course = names.course(s.courseId);
      return [names.section(sid), names.program(sid), course.code, course.title || '', names.teacher(s.teacherId), names.room(s.roomId),
        s.day, slot(s.startSlot).start, slot(s.startSlot + s.duration - 1).end, s.duration, course.type || '', s.offeringId];
    }));
  return [['Section', 'Program', 'Course code', 'Course title', 'Teacher', 'Room', 'Day', 'Start', 'End', 'Duration (h)', 'Type', 'Allocation ID'], ...rows];
}

export const heading = (dataset, status) => [dataset.meta?.institution, dataset.meta?.term, status].filter(Boolean).join(' · ');

export function workbookSheets(dataset, schedule, { views = ['department', 'section', 'teacher', 'room'], status = 'Draft', scope = null } = {}) {
  const sessions = (schedule.sessions || []).filter((s) => !scope || VIEWS[scope.view].has(s, scope.id));
  const subtitle = heading(dataset, status);
  const sheets = views.map((view) => {
    const tables = tablesFor(dataset, sessions, view, scope?.view === view ? [scope.id] : null);
    return tables.length ? gridSheet(view === 'department' ? 'Department' : VIEWS[view].title, tables, subtitle, view === 'department') : null;
  }).filter(Boolean);
  const list = sessionRows(dataset, sessions);
  const head = (rows) => Object.fromEntries(rows[0].map((_, i) => [`${column(i)}1`, 'head']));
  const summary = [['Measure', 'Value'], ['Term', dataset.meta?.term || ''], ['Status', status], ['Class blocks', sessions.length],
    ...Object.entries(qualityMetrics(dataset, sessions)).map(([key, value]) => [QUALITY_LABELS[key], value])];
  sheets.push({ name: 'Class list', rows: list, headerRows: [0], styles: head(list), freeze: 1, landscape: true });
  sheets.push({ name: 'Summary', rows: summary, headerRows: [0], styles: head(summary), widths: [36, 28] });
  return sheets;
}
