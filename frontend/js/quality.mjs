/* Measurable timetable quality, the advisor's report card and version
 * comparison. Pure functions. */
import { sessionKey, slotId } from './model.mjs';
import { teacherPaint, cellKey } from './availability.mjs';

export const QUALITY_LABELS = {
  sectionsOverTarget: 'Sections above preferred days',
  weeklyGaps: 'Worst student gaps in a week',
  studentIdle: 'Student idle periods',
  longGaps: 'Long student gaps',
  lateShortDays: 'Short days starting late',
  preferenceMisses: 'Classes against a teacher wish',
  teacherIdle: 'Teacher idle periods',
  teacherDays: 'Teacher campus days',
  roomChanges: 'Extra rooms per section-day',
  lastPeriodTheory: 'Theory classes in the last period',
};

export function analyse(dataset, sessions = []) {
  const grid = dataset.timeGrid;
  const rules = dataset.constraints || {};
  const slots = grid.slots.map(slotId).sort((a, b) => a - b);
  const blocked = new Set((grid.blocked || []).flatMap((w) => w.slots.map((s) => cellKey(w.day, s))));
  const lastSlot = slots.at(-1);
  const shortHours = Number(rules.shortDayHours ?? 4);
  const earlySlot = Number(rules.earlyStartSlot ?? slots[Math.min(1, slots.length - 1)]);
  const gapTarget = Number(rules.gapTarget ?? 1);
  const courses = new Map(dataset.courses.map((c) => [c.id, c]));
  const teachers = new Map(dataset.teachers.map((t) => [t.id, t]));
  const paints = new Map();
  const paint = (teacher, scope) => {
    const key = `${teacher.id}|${scope}`;
    if (!paints.has(key)) paints.set(key, teacherPaint(grid, teacher, scope));
    return paints.get(key);
  };
  const group = (map, key, create) => { if (!map.has(key)) map.set(key, create()); return map.get(key); };
  const sectionDay = new Map(), teacherDay = new Map(), sectionRooms = new Map(), sectionDays = new Map(), roomHours = new Map();
  const misses = new Map();
  let preferenceMisses = 0, lastPeriodTheory = 0;

  for (const s of sessions) {
    const lab = courses.get(s.courseId)?.type === 'lab';
    for (const sid of s.sectionIds || []) {
      const key = JSON.stringify([sid, s.day]);
      s.slots.forEach((slot) => group(sectionDay, key, () => new Set()).add(slot));
      if (s.roomId && !lab) group(sectionRooms, key, () => new Set()).add(s.roomId);
      group(sectionDays, sid, () => new Set()).add(s.day);
    }
    s.slots.forEach((slot) => group(teacherDay, JSON.stringify([s.teacherId, s.day]), () => new Set()).add(slot));
    if (s.roomId) roomHours.set(s.roomId, (roomHours.get(s.roomId) || 0) + s.slots.length);
    if (!lab && s.slots.includes(lastSlot)) lastPeriodTheory++;
    const teacher = teachers.get(s.teacherId);
    if (!teacher) continue;
    const all = paint(teacher, 'all');
    const typed = paint(teacher, lab ? 'lab' : 'theory');
    const wantsOnly = [...all.values()].includes('prefer');
    const wantsType = [...typed.values()].includes('prefer');
    const against = s.slots.some((slot) => {
      const key = cellKey(s.day, slot);
      const missesPreferred = wantsType ? typed.get(key) !== 'prefer' : wantsOnly && all.get(key) !== 'prefer';
      return all.get(key) === 'avoid' || typed.get(key) === 'avoid' || missesPreferred;
    });
    if (against) {
      preferenceMisses++;
      misses.set(teacher.id, (misses.get(teacher.id) || 0) + 1);
    }
  }

  const idleRuns = (day, set) => {
    const runs = [];
    let run = 0;
    for (let s = Math.min(...set) + 1; s <= Math.max(...set); s++) {
      if (!set.has(s) && !blocked.has(cellKey(day, s))) run++;
      else if (run) { runs.push(run); run = 0; }
    }
    return runs;
  };
  let studentIdle = 0, teacherIdle = 0, shortDays = 0;
  const longGaps = [], lateShort = [], idleByTeacher = new Map(), weeklyGaps = new Map();
  sectionDay.forEach((set, key) => {
    const [sid, day] = JSON.parse(key);
    const runs = idleRuns(day, set);
    const gaps = runs.reduce((a, b) => a + b, 0);
    studentIdle += gaps;
    weeklyGaps.set(sid, (weeklyGaps.get(sid) || 0) + gaps);
    if (runs.some((r) => r > gapTarget)) longGaps.push({ sectionId: sid, day, gap: Math.max(...runs) });
    if (set.size <= shortHours) {
      shortDays++;
      const first = Math.min(...set);
      if (slots.some((s) => s >= earlySlot && s < first && !blocked.has(cellKey(day, s)))) {
        lateShort.push({ sectionId: sid, day, start: first, hours: set.size });
      }
    }
  });
  teacherDay.forEach((set, key) => {
    const [tid, day] = JSON.parse(key);
    const idle = idleRuns(day, set).reduce((a, b) => a + b, 0);
    teacherIdle += idle;
    if (idle) idleByTeacher.set(tid, (idleByTeacher.get(tid) || 0) + idle);
  });
  const overTarget = dataset.sections.map((s) => ({
    sectionId: s.id, days: sectionDays.get(s.id)?.size || 0,
    target: Math.min(Number(s.targetDays) || 4, Number(rules.maxDaysPerSection) || 4),
  })).filter((s) => s.days > s.target);
  const open = grid.days.length * slots.length - blocked.size;
  const rooms = dataset.rooms.map((r) => {
    const closed = (r.unavailable || []).flatMap((w) => w.slots.map((s) => cellKey(w.day, s))).filter((k) => !blocked.has(k)).length;
    return { roomId: r.id, used: roomHours.get(r.id) || 0, open: Math.max(0, open - closed) };
  });
  return {
    totals: {
      sectionsOverTarget: overTarget.length, studentIdle, longGaps: longGaps.length, lateShortDays: lateShort.length,
      weeklyGaps: Math.max(0, ...weeklyGaps.values()),
      preferenceMisses, teacherIdle, teacherDays: teacherDay.size,
      roomChanges: [...sectionRooms.values()].reduce((n, set) => n + set.size - 1, 0), lastPeriodTheory,
    },
    overTarget, longGaps, lateShort, shortDays, misses, idleByTeacher, rooms, lastPeriodTheory, weeklyGaps,
    teachingTeachers: new Set([...teacherDay.keys()].map((k) => JSON.parse(k)[0])).size,
  };
}

export const qualityMetrics = (dataset, sessions = []) => analyse(dataset, sessions).totals;

const rate = (value, target, slack) => (value <= target ? 'good' : value <= target * 1.5 + slack ? 'fair' : 'poor');
const percent = (part, whole) => (whole ? Math.round((part / whole) * 100) : 0);

/* Each line answers one question and names who is affected. Targets are the
 * advisor's own, from the dataset settings. */
export function qualityReport(dataset, sessions) {
  const a = analyse(dataset, sessions);
  const targets = dataset.constraints?.targets || {};
  const section = (id) => dataset.sections.find((s) => s.id === id)?.label || id;
  const teacher = (id) => dataset.teachers.find((t) => t.id === id)?.name || id;
  const time = (slot) => dataset.timeGrid.slots.find((s) => slotId(s) === slot)?.start || slot;
  const top = (map, text) => [...map].sort((x, y) => y[1] - x[1]).map(([id, n]) => ({ view: 'teacher', id, label: teacher(id), detail: text(n) }));
  const line = (key, question, value, target, slack, summary, rows) => ({ key, question, value, target, summary, rows, rating: rate(value, target, slack) });
  const over = percent(a.overTarget.length, dataset.sections.length);
  const late = percent(a.lateShort.length, a.shortDays);
  const wishes = percent(a.totals.preferenceMisses, sessions.length);
  const idle = a.teachingTeachers ? Math.round((a.totals.teacherIdle / a.teachingTeachers) * 10) / 10 : 0;
  const gapTarget = Number(dataset.constraints?.studentGapTarget ?? 2);
  const weekly = [...a.weeklyGaps].sort((x, y) => y[1] - x[1]);
  const overWeekly = weekly.filter(([, n]) => n > gapTarget);
  const worstWeekly = weekly.length ? weekly[0][1] : 0;
  return [
    line('fiveDay', 'Do students keep their preferred number of days?', over, targets.fiveDay ?? 20, 10,
      `${a.overTarget.length} of ${dataset.sections.length} sections need more days than preferred (${over}%).`,
      a.overTarget.map((s) => ({ view: 'section', id: s.sectionId, label: section(s.sectionId), detail: `${s.days} days, prefers ${s.target}` }))),
    line('longGaps', 'Are student days compact?', a.longGaps.length, targets.longGaps ?? 0, 3,
      `${a.longGaps.length} section days have a long gap; ${a.totals.studentIdle} idle periods in all.`,
      a.longGaps.map((g) => ({ view: 'section', id: g.sectionId, label: section(g.sectionId), detail: `${g.day}: ${g.gap} idle periods in a row` }))),
    line('weeklyGaps', `Does each student week stay near ${gapTarget} gap${gapTarget === 1 ? '' : 's'}?`, worstWeekly, gapTarget, 2,
      `${overWeekly.length} of ${dataset.sections.length} sections are above the ${gapTarget}-gap weekly target; ${weekly.reduce((n, [, gaps]) => n + gaps, 0)} gaps in all.`,
      overWeekly.map(([sid, n]) => ({ view: 'section', id: sid, label: section(sid), detail: `${n} gaps this week, target ${gapTarget}` }))),
    line('lateShort', 'Do short days start early?', late, targets.lateShort ?? 25, 10,
      a.shortDays ? `${a.shortDays - a.lateShort.length} of ${a.shortDays} short days start early; ${a.lateShort.length} start late (${late}%).` : 'There are no short days.',
      a.lateShort.map((d) => ({ view: 'section', id: d.sectionId, label: section(d.sectionId), detail: `${d.day}: ${d.hours} h starting ${time(d.start)}` }))),
    line('wishes', 'Are teacher wishes met?', wishes, targets.wishes ?? 10, 5,
      `${a.totals.preferenceMisses} classes go against a teacher wish (${wishes}%).`, top(a.misses, (n) => `${n} classes against wishes`)),
    line('idle', 'Do teachers wait between classes?', idle, targets.idle ?? 2, 1,
      `${idle} idle periods a week for the average teacher; ${a.totals.teacherDays} campus days in all.`, top(a.idleByTeacher, (n) => `${n} idle periods`)),
    line('lastPeriod', 'Is theory kept out of the last period?', a.lastPeriodTheory, targets.lastPeriod ?? 10, 5,
      `${a.lastPeriodTheory} theory classes use the last period.`, []),
  ];
}

export function roomUsage(dataset, sessions) {
  const name = (id) => dataset.rooms.find((r) => r.id === id)?.name || id;
  return analyse(dataset, sessions).rooms
    .map((r) => ({ ...r, name: name(r.roomId), percent: percent(r.used, r.open) }))
    .sort((x, y) => y.percent - x.percent);
}

const canonical = (value) => JSON.stringify(value, (_, v) => (v && typeof v === 'object' && !Array.isArray(v)
  ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => a.localeCompare(b))) : v));

function listChanges(before = [], after = []) {
  const old = new Map(before.map((x) => [x.id, x]));
  const next = new Map(after.map((x) => [x.id, x]));
  return {
    added: after.filter((x) => !old.has(x.id)).map((x) => x.id),
    removed: before.filter((x) => !next.has(x.id)).map((x) => x.id),
    changed: after.filter((x) => old.has(x.id) && canonical(old.get(x.id)) !== canonical(x)).map((x) => x.id),
  };
}

/* Differences going from snapshot a to snapshot b ({dataset, schedule}). */
export function compareSnapshots(a, b) {
  const data = Object.fromEntries(['assignments', 'teachers', 'rooms', 'courses', 'sections']
    .map((kind) => [kind, listChanges(a.dataset[kind], b.dataset[kind])]));
  const before = new Map((a.schedule?.sessions || []).map((s) => [sessionKey(s), s]));
  const after = new Map((b.schedule?.sessions || []).map((s) => [sessionKey(s), s]));
  const moved = [], added = [], removed = [];
  after.forEach((s, key) => {
    const old = before.get(key);
    if (!old) added.push(s);
    else if (old.day !== s.day || Number(old.startSlot) !== Number(s.startSlot) || old.roomId !== s.roomId || Number(old.duration) !== Number(s.duration)) moved.push({ before: old, after: s });
  });
  before.forEach((s, key) => { if (!after.has(key)) removed.push(s); });
  return {
    data,
    gridChanged: canonical(a.dataset.timeGrid) !== canonical(b.dataset.timeGrid),
    rulesChanged: canonical(a.dataset.constraints) !== canonical(b.dataset.constraints),
    moved, added, removed,
    quality: {
      before: a.schedule ? qualityMetrics(a.dataset, a.schedule.sessions || []) : null,
      after: b.schedule ? qualityMetrics(b.dataset, b.schedule.sessions || []) : null,
    },
  };
}
