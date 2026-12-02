/* Measurable timetable quality and version comparison. Pure functions. */
const slotNumber = (s) => Number(s.slot_id ?? s.id);

export const QUALITY_LABELS = {
  studentIdle: 'Student idle periods',
  sectionsOverTarget: 'Sections above preferred days',
  teacherIdle: 'Teacher idle periods',
  teacherDays: 'Teacher campus days',
  preferenceMisses: 'Sessions against a teacher preference',
  roomChanges: 'Extra rooms per section-day',
  lastPeriodTheory: 'Theory sessions in the last period',
};

export function qualityMetrics(dataset, sessions = []) {
  const blocked = new Set((dataset.timeGrid.blocked || []).flatMap((w) => w.slots.map((s) => `${w.day}|${s}`)));
  const lastSlot = Math.max(...dataset.timeGrid.slots.map(slotNumber));
  const courses = new Map(dataset.courses.map((c) => [c.id, c]));
  const teachers = new Map(dataset.teachers.map((t) => [t.id, t]));
  const group = (map, key, create) => { if (!map.has(key)) map.set(key, create()); return map.get(key); };
  const sectionDay = new Map(), teacherDay = new Map(), sectionRooms = new Map(), sectionDays = new Map();
  let preferenceMisses = 0, lastPeriodTheory = 0;
  for (const s of sessions) {
    const lab = courses.get(s.courseId)?.type === 'lab';
    for (const sid of s.sectionIds || []) {
      const k = JSON.stringify([sid, s.day]);
      s.slots.forEach((slot) => group(sectionDay, k, () => new Set()).add(slot));
      if (s.roomId) group(sectionRooms, k, () => new Set()).add(s.roomId);
      group(sectionDays, sid, () => new Set()).add(s.day);
    }
    s.slots.forEach((slot) => group(teacherDay, JSON.stringify([s.teacherId, s.day]), () => new Set()).add(slot));
    if (!lab && s.slots.includes(lastSlot)) lastPeriodTheory++;
    const soft = teachers.get(s.teacherId)?.soft || {};
    const type = lab ? 'lab' : 'theory';
    const hits = (windows) => (windows || []).some((w) => w.day === s.day && w.slots.some((x) => s.slots.includes(x)));
    if ((soft.avoidDays || []).includes(s.day)
      || ((soft.preferDays || []).length && !soft.preferDays.includes(s.day))
      || ((lab ? soft.avoidLabDays : soft.avoidTheoryDays) || []).includes(s.day)
      || (soft.avoidEarly && s.slots.includes(slotNumber(dataset.timeGrid.slots[0])))
      || (soft.avoidLate && s.slots.includes(lastSlot))
      || hits(soft.avoidSlots) || hits(soft.typeAvoid?.[type])) preferenceMisses++;
  }
  const idle = (map) => [...map.entries()].reduce((total, [k, slots]) => {
    const day = JSON.parse(k)[1];
    for (let s = Math.min(...slots) + 1; s < Math.max(...slots); s++) if (!slots.has(s) && !blocked.has(`${day}|${s}`)) total++;
    return total;
  }, 0);
  return {
    studentIdle: idle(sectionDay),
    sectionsOverTarget: dataset.sections.filter((s) => (sectionDays.get(s.id)?.size || 0)
      > Math.min(Number(s.targetDays) || 4, Number(dataset.constraints?.maxDaysPerSection) || 4)).length,
    teacherIdle: idle(teacherDay),
    teacherDays: teacherDay.size,
    preferenceMisses,
    roomChanges: [...sectionRooms.values()].reduce((n, rooms) => n + rooms.size - 1, 0),
    lastPeriodTheory,
  };
}

const blockKey = (s) => JSON.stringify([s.offeringId || s.assignmentId, Number(s.blockIndex)]);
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
  const before = new Map((a.schedule?.sessions || []).map((s) => [blockKey(s), s]));
  const after = new Map((b.schedule?.sessions || []).map((s) => [blockKey(s), s]));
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
