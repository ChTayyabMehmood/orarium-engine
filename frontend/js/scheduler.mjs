/* Deterministic in-browser fallback scheduler.
 *
 * This is intentionally a small, dependency-free heuristic: it respects the
 * hard constraints the UI can know about (teacher/room/section clashes, hard
 * availability, room type/capacity/features/locks, lab windows, blocked slots,
 * per-section day limits and daily load caps) and optimises for compact days,
 * teacher preferences and room fit. The real solver API can replace it without
 * changing the UI contract.
 */

export const DAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];

const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));

function hashSeed(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function mulberry32(seed) {
  let a = seed >>> 0;
  return function random() {
    a |= 0;
    a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function emptyState() {
  return {
    teacherBusy: new Map(),
    roomBusy: new Map(),
    sectionBusy: new Map(),
    sectionSlots: new Map(),
    sectionDays: new Map(),
    sectionDayHours: new Map(),
    teacherHours: new Map(),
    teacherDayHours: new Map(),
    assignmentDays: new Map(),
    dayLoad: new Map(),
  };
}

const key = (...parts) => parts.join('|');
const slotNumber = (slot) => Number(slot?.id ?? slot?.slot_id ?? 0);
const getSet = (map, k) => {
  if (!map.has(k)) map.set(k, new Set());
  return map.get(k);
};
const getMap = (map, k, initial = 0) => {
  if (!map.has(k)) map.set(k, initial);
  return map.get(k);
};

export function applySession(state, s) {
  s.slots.forEach((slot) => {
    state.teacherBusy.set(key(s.teacherId, s.day, slot), s.id);
    s.sectionIds.forEach((sid) => {
      state.sectionBusy.set(key(sid, s.day, slot), s.id);
      getSet(state.sectionSlots, key(sid, s.day)).add(slot);
      state.sectionDayHours.set(key(sid, s.day), getMap(state.sectionDayHours, key(sid, s.day)) + 1);
      getSet(state.sectionDays, sid).add(s.day);
    });
    if (s.roomId) state.roomBusy.set(key(s.roomId, s.day, slot), s.id);
  });
  state.teacherHours.set(s.teacherId, getMap(state.teacherHours, s.teacherId) + s.duration);
  state.teacherDayHours.set(key(s.teacherId, s.day), getMap(state.teacherDayHours, key(s.teacherId, s.day)) + s.duration);
  getSet(state.assignmentDays, s.assignmentId).add(s.day);
  state.dayLoad.set(s.day, getMap(state.dayLoad, s.day) + s.duration);
}

export function removeSession(state, s) {
  s.slots.forEach((slot) => {
    if (state.teacherBusy.get(key(s.teacherId, s.day, slot)) === s.id) state.teacherBusy.delete(key(s.teacherId, s.day, slot));
    s.sectionIds.forEach((sid) => {
      if (state.sectionBusy.get(key(sid, s.day, slot)) === s.id) state.sectionBusy.delete(key(sid, s.day, slot));
      const set = state.sectionSlots.get(key(sid, s.day));
      if (set) set.delete(slot);
      const hours = state.sectionDayHours.get(key(sid, s.day));
      if (hours != null) state.sectionDayHours.set(key(sid, s.day), Math.max(0, hours - 1));
    });
    if (s.roomId && state.roomBusy.get(key(s.roomId, s.day, slot)) === s.id) state.roomBusy.delete(key(s.roomId, s.day, slot));
  });
  state.teacherHours.set(s.teacherId, Math.max(0, getMap(state.teacherHours, s.teacherId) - s.duration));
  state.teacherDayHours.set(key(s.teacherId, s.day), Math.max(0, getMap(state.teacherDayHours, key(s.teacherId, s.day)) - s.duration));
  state.dayLoad.set(s.day, Math.max(0, getMap(state.dayLoad, s.day) - s.duration));
  // Day-set cleanup is deliberately conservative: a section keeps a day if
  // any other session still uses it. This is recomputed by validate() anyway.
}

function buildState(sessions) {
  const state = emptyState();
  sessions.forEach((s) => applySession(state, s));
  return state;
}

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
        id: `${a.id}::${blockIndex}`,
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

function hardTeacherSlots(dataset) {
  const map = new Map();
  dataset.teachers.forEach((t) => {
    if (t.availableWindows?.length) {
      const allowed = new Set(t.availableWindows.flatMap((w) => w.slots.map((slot) => key(w.day, slot))));
      dataset.timeGrid.days.forEach((day) => dataset.timeGrid.slots.forEach((slot) => {
        const id = slotNumber(slot);
        if (!allowed.has(key(day, id))) map.set(key(t.id, day, id), true);
      }));
    }
    (t.hardUnavailable || []).forEach((w) => {
      w.slots.forEach((slot) => map.set(key(t.id, w.day, slot), true));
    });
  });
  return map;
}

/* Restrictions that apply only to a teacher's labs or only to theory. */
function typeBlocked(teacher, kind, day, slots) {
  const scope = kind === 'lab' ? 'lab' : 'theory';
  if (((scope === 'lab' ? teacher?.labUnavailableDays : teacher?.theoryUnavailableDays) || []).includes(day)) return true;
  return (teacher?.typeUnavailable?.[scope] || []).some((w) => w.day === day && w.slots.some((s) => slots.includes(s)));
}

function hardRoomSlots(dataset) {
  const map = new Map();
  dataset.rooms.forEach((r) => {
    (r.unavailable || []).forEach((w) => {
      w.slots.forEach((slot) => map.set(key(r.id, w.day, slot), true));
    });
  });
  return map;
}

function blockedSlots(dataset) {
  const set = new Set();
  (dataset.timeGrid.blocked || []).forEach((w) => {
    (w.slots || []).forEach((slot) => set.add(key(w.day, slot)));
  });
  return set;
}

function roomCandidates(dataset, course, sectionIds, roomsById, sectionsById, studentCount = null, assignmentId = null) {
  if (course.mode === 'online' || course.requiredRoomType === 'none') return [null];
  const strength = studentCount ?? sectionIds.reduce((sum, sid) => sum + (sectionsById.get(sid)?.strength || 0), 0);
  const locked = Array.isArray(course.roomLock) ? course.roomLock : [];
  const offeringRooms = dataset.assignments.find((a) => a.id === assignmentId)?.roomLock || [];
  return dataset.rooms
    .filter((r) => {
      if (r.type !== course.requiredRoomType) return false;
      if (Number(r.capacity) < strength) return false;
      if (locked.length && !locked.includes(r.id)) return false;
      if (offeringRooms.length && !offeringRooms.includes(r.id)) return false;
      const features = course.requiredFeatures || [];
      if (features.some((f) => !(r.features || []).includes(f))) return false;
      return true;
    })
    .sort((a, b) => (a.capacity - b.capacity) || a.id.localeCompare(b.id));
}

function startSlotsFor(dataset, session) {
  const grid = dataset.timeGrid;
  const slots = grid.slots.map((s) => Number(s.slot_id));
  const maxStart = Math.max(...slots) - session.duration + 1;
  const starts = [];
  for (let start = Math.min(...slots); start <= maxStart; start++) starts.push(start);
  if (session.kind === 'lab' && session.duration === 3) {
    const windows = (grid.labWindows || grid.lab_windows || []).map((w) => Number(w[0]));
    return starts.filter((s) => windows.includes(s));
  }
  return starts;
}

function sectionDayGapPenalty(state, sectionIds, day, slots, blocked, gapTarget = 1) {
  let penalty = 0;
  let adjacency = 0;
  sectionIds.forEach((sid) => {
    const existing = state.sectionSlots.get(key(sid, day)) || new Set();
    if (!existing.size) return;
    const merged = new Set([...existing, ...slots]);
    const ordered = [...merged].sort((a, b) => a - b);
    for (let i = 1; i < ordered.length; i++) {
      const gap = ordered[i] - ordered[i - 1] - 1;
      if (gap > 0) {
        let real = 0;
        for (let s = ordered[i - 1] + 1; s < ordered[i]; s++) {
          if (!blocked.has(key(day, s))) real++;
        }
        if (real > 0) penalty += Math.max(0, real - gapTarget);
      }
    }
    slots.forEach((s) => {
      if (existing.has(s - 1) || existing.has(s + 1)) adjacency++;
    });
  });
  return { penalty, adjacency };
}

function softPenalty(teacher, day, startSlot, duration, kind) {
  let p = 0;
  const soft = teacher?.soft || {};
  if ((soft.avoidDays || []).includes(day)) p += 10;
  if ((soft.preferDays || []).includes(day)) p -= 4;
  if (((kind === 'lab' ? soft.avoidLabDays : soft.avoidTheoryDays) || []).includes(day)) p += 10;
  (soft.typeAvoid?.[kind === 'lab' ? 'lab' : 'theory'] || []).forEach((w) => {
    if (w.day === day && w.slots.some((s) => s >= startSlot && s < startSlot + duration)) p += 3;
  });
  if (soft.avoidEarly && startSlot === 0) p += 4;
  if (soft.avoidLate && startSlot + duration - 1 === 8) p += 4;
  (soft.avoidSlots || []).forEach((w) => {
    if (w.day === day && w.slots.some((s) => s >= startSlot && s < startSlot + duration)) p += 3;
  });
  return p;
}

function candidateScore(ctx, session, candidate, rng) {
  const { dataset, state, blocked, teachersById, sectionsById, options } = ctx;
  const { day, startSlot, room } = candidate;
  const slots = Array.from({ length: session.duration }, (_, i) => startSlot + i);
  const teacher = teachersById.get(session.teacherId);
  let score = 0;

  const maxDaily = Number(options.maxDailyHours) || 7;
  const minDays = Number(options.minDaysPerSection) || 4;
  const maxDays = Number(options.maxDaysPerSection) || 4;
  const gapTarget = Number.isFinite(Number(options.gapTarget)) ? Number(options.gapTarget) : 1;
  let sectionDayHours = 0;
  let newDays = 0;
  let totalDays = 0;
  session.sectionIds.forEach((sid) => {
    sectionDayHours += state.sectionDayHours.get(key(sid, day)) || 0;
    const days = state.sectionDays.get(sid) || new Set();
    totalDays += days.size;
    if (!days.has(day)) newDays++;
  });

  // Compactness: a one-slot gap is acceptable; longer gaps are penalised.
  const { penalty, adjacency } = sectionDayGapPenalty(state, session.sectionIds, day, slots, blocked, gapTarget);
  score += penalty * 26;
  score -= adjacency * 4;
  score += sectionDayHours * 0.5;
  score += (state.dayLoad.get(day) || 0) * 0.05;
  if (options.protectLunch && slots.includes(Number(options.lunchSlot ?? 4))) score += 40;

  // Spread sections across the target number of days, without opening more
  // than the configured maximum.
  const avgDays = totalDays / Math.max(1, session.sectionIds.length);
  if (newDays && avgDays < minDays) score -= 12;
  if (newDays && avgDays >= minDays) score += 4;
  if (newDays && avgDays >= maxDays) score += 1000;

  // Room fit: prefer the smallest room that still fits the largest section.
  if (room) score += (room.capacity - (session.studentCount ?? session.sectionIds.reduce((sum, sid) => sum + (sectionsById.get(sid)?.strength || 0), 0))) * 0.12;
  score += softPenalty(teacher, day, startSlot, session.duration, session.kind);
  score += (rng() - 0.5) * 2.2;
  return score;
}

function canPlace(ctx, session, candidate) {
  const { state, blocked, teacherBusy, roomBusy, teachersById, options } = ctx;
  const { day, startSlot, room } = candidate;
  const slots = Array.from({ length: session.duration }, (_, i) => startSlot + i);
  if (session.blockIndex === 0 && session.pinned && (day !== session.pinned.day || startSlot !== Number(session.pinned.slot))) return false;
  const teacher = teachersById.get(session.teacherId);
  if (typeBlocked(teacher, session.kind, day, slots)) return false;
  const maxDaily = Number(options.maxDailyHours) || 7;
  const maxTeacherDaily = Number(options.maxTeacherDailyHours) || 5;
  const validSlots = new Set(ctx.dataset.timeGrid.slots.map(slotNumber));

  if (slots.some((s) => !validSlots.has(s) || blocked.has(key(day, s)))) return false;
  if (slots.some((s) => {
    const k = key(session.teacherId, day, s);
    return teacherBusy.has(k) || state.teacherBusy.has(k);
  })) return false;
  if (room && slots.some((s) => {
    const k = key(room.id, day, s);
    return roomBusy.has(k) || state.roomBusy.has(k);
  })) return false;
  if (teacher && session.duration + (state.teacherHours.get(teacher.id) || 0) > (Number(teacher.maxWeeklyHours) || 15)) return false;
  if (session.duration + (state.teacherDayHours.get(key(session.teacherId, day)) || 0) > Math.min(maxTeacherDaily, Number(teacher?.maxDailyHours) || maxTeacherDaily)) return false;

  for (const sid of session.sectionIds) {
    if (slots.some((s) => state.sectionBusy.has(key(sid, day, s)))) return false;
    if (session.duration + (state.sectionDayHours.get(key(sid, day)) || 0) > maxDaily) return false;
  }

  if (session.patternLength > 1 && options.hardCourseSpread !== false) {
    const used = state.assignmentDays.get(session.assignmentId) || new Set();
    if (used.has(day)) return false;
  }
  return true;
}

function placeSession(ctx, session, rng) {
  const { dataset, teachersById, sectionsById, roomsById } = ctx;
  const course = ctx.coursesById.get(session.courseId);
  const teacher = teachersById.get(session.teacherId);
  if (!course || !teacher) return null;
  const rooms = roomCandidates(dataset, course, session.sectionIds, roomsById, sectionsById, session.studentCount, session.assignmentId);
  if (!rooms.length) return null;
  const starts = startSlotsFor(dataset, session);
  let best = null;
  let bestScore = Infinity;

  for (const day of dataset.timeGrid.days) {
    for (const startSlot of starts) {
      const slots = Array.from({ length: session.duration }, (_, i) => startSlot + i);
      for (const room of rooms) {
        const candidate = { day, startSlot, room };
        if (!canPlace(ctx, session, candidate)) continue;
        const score = candidateScore(ctx, session, candidate, rng);
        if (score < bestScore) {
          bestScore = score;
          best = { ...session, day, startSlot, slots, roomId: room ? room.id : null, softScore: score };
        }
      }
    }
  }
  return best;
}

function buildContext(dataset, options) {
  const coursesById = new Map(dataset.courses.map((c) => [c.id, c]));
  const teachersById = new Map(dataset.teachers.map((t) => [t.id, t]));
  const roomsById = new Map(dataset.rooms.map((r) => [r.id, r]));
  const sectionsById = new Map(dataset.sections.map((s) => [s.id, s]));
  return {
    dataset, options, coursesById, teachersById, roomsById, sectionsById,
    blocked: blockedSlots(dataset),
    teacherBusy: hardTeacherSlots(dataset),
    roomBusy: hardRoomSlots(dataset),
    state: emptyState(),
  };
}

function availableDayCount(ctx, session) {
  const starts = startSlotsFor(ctx.dataset, session);
  const days = ctx.dataset.timeGrid.days;
  let count = 0;
  for (const day of days) {
    const ok = starts.some((start) => {
      for (let i = 0; i < session.duration; i++) {
        const slot = start + i;
        if (ctx.blocked.has(key(day, slot))) return false;
        if (ctx.teacherBusy.has(key(session.teacherId, day, slot))) return false;
      }
      return true;
    });
    if (ok) count++;
  }
  return count;
}

function sessionDifficulty(ctx, session) {
  const course = ctx.coursesById.get(session.courseId);
  const rooms = roomCandidates(ctx.dataset, course, session.sectionIds, ctx.roomsById, ctx.sectionsById, session.studentCount, session.assignmentId);
  const availDays = availableDayCount(ctx, session);
  return [
    availDays,
    rooms.length,
    session.kind === 'lab' ? 0 : 1,
    -session.duration,
    session.patternLength > 1 ? 0 : 1,
    -Math.max(...session.sectionIds.map((sid) => ctx.sectionsById.get(sid)?.strength || 0)),
  ];
}

function compareDifficulty(a, b) {
  const da = a.difficulty, db = b.difficulty;
  for (let i = 0; i < da.length; i++) {
    if (da[i] !== db[i]) return da[i] - db[i];
  }
  return a.session.id.localeCompare(b.session.id);
}

function recomputeDays(state, sessions) {
  state.sectionDays = new Map();
  state.sectionDayHours = new Map();
  state.assignmentDays = new Map();
  sessions.forEach((s) => {
    s.sectionIds.forEach((sid) => {
      getSet(state.sectionDays, sid).add(s.day);
      state.sectionDayHours.set(key(sid, s.day), getMap(state.sectionDayHours, key(sid, s.day)) + s.duration);
    });
    getSet(state.assignmentDays, s.assignmentId).add(s.day);
  });
}

export function generateSchedule(dataset, options = {}) {
  const started = performance.now();
  const constraints = { ...(dataset.constraints || {}), ...options };
  const restarts = clamp(Number(constraints.restarts) || 7, 1, 20);
  const seed = Number(constraints.seed ?? 42);
  const baseSessions = expandSessions(dataset);
  let best = null;

  for (let attempt = 0; attempt < restarts; attempt++) {
    const rng = mulberry32(seed + attempt * 7919);
    const ctx = buildContext(dataset, constraints);
    const state = ctx.state;
    const ordered = baseSessions
      .map((s) => ({ session: { ...s }, difficulty: sessionDifficulty(ctx, s) }))
      .sort(compareDifficulty)
      .map((x) => x.session);
    const placed = [];
    const unassigned = [];

    for (const session of ordered) {
      const result = placeSession(ctx, session, rng);
      if (!result) {
        unassigned.push(session);
        continue;
      }
      applySession(state, result);
      placed.push(result);
    }

    const validation = validateSessions(dataset, placed, constraints);
    const soft = placed.reduce((n, s) => n + (Number(s.softScore) || 0), 0);
    const score = unassigned.length * 10000 + validation.violations.length * 5000 + soft;
    const candidate = {
      sessions: placed,
      unassigned,
      violations: validation.violations,
      stats: scheduleStats(dataset, placed, unassigned, constraints),
      softScore: Math.round(soft),
      attempt,
      score,
    };
    if (!best || candidate.score < best.score) best = candidate;
    if (best.unassigned.length === 0 && best.violations.length === 0 && best.softScore < 0) break;
  }

  best.elapsedMs = Math.round(performance.now() - started);
  best.generatedAt = new Date().toISOString();
  best.source = 'mock';
  return best;
}

export function repairBlockedLocks(schedule, disruption) {
  const locked = new Set(schedule.lockedSessions || []);
  const slots = new Set(disruption.slots || []);
  return (schedule.sessions || []).filter((s) => locked.has(s.id) && s.day === disruption.day &&
    s.slots.some((slot) => slots.has(slot)) &&
    (disruption.type === 'teacher' ? s.teacherId === disruption.id : s.roomId === disruption.id));
}

export function repairPreservesScope(original, proposed, disruption) {
  const slots = new Set(disruption.slots || []);
  const affected = (s) => s.day === disruption.day && s.slots.some((slot) => slots.has(slot)) &&
    (disruption.type === 'teacher' ? s.teacherId === disruption.id : s.roomId === disruption.id);
  const after = new Map(proposed.map((s) => [s.id, s]));
  if (after.size !== original.length || proposed.length !== original.length) return false;
  return original.every((old) => {
    const next = after.get(old.id);
    if (!next || old.assignmentId !== next.assignmentId || old.offeringId !== next.offeringId ||
        old.courseId !== next.courseId || old.teacherId !== next.teacherId || old.duration !== next.duration ||
        JSON.stringify(old.sectionIds) !== JSON.stringify(next.sectionIds)) return false;
    if (affected(old)) return true;
    return old.day === next.day && old.startSlot === next.startSlot && old.roomId === next.roomId &&
      JSON.stringify(old.slots) === JSON.stringify(next.slots);
  });
}

export function repairSchedule(dataset, schedule, disruption, options = {}) {
  const started = performance.now();
  const constraints = { ...(dataset.constraints || {}), ...options };
  const valid = (schedule?.sessions || []).filter((s) => s.day != null);
  const slots = disruption.slots?.length ? disruption.slots : dataset.timeGrid.slots.map((s) => Number(s.id ?? s.slot_id));
  const overlaps = (s) => s.slots.some((slot) => slots.includes(slot));
  const affected = valid.filter((s) => {
    if (disruption.type === 'teacher') {
      return s.teacherId === disruption.id && s.day === disruption.day && overlaps(s);
    }
    if (disruption.type === 'room') {
      return s.roomId === disruption.id && s.day === disruption.day && overlaps(s);
    }
    return false;
  });
  const affectedIds = new Set(affected.map((s) => s.id));
  const fixed = valid.filter((s) => !affectedIds.has(s.id));
  const ctx = buildContext(dataset, constraints);
  // Apply the disruption itself to the placement context. Without this, a
  // repaired session could be placed straight back into the closed room or
  // the teacher's newly unavailable slot.
  slots.forEach((slot) => {
    if (disruption.type === 'teacher') ctx.teacherBusy.set(key(disruption.id, disruption.day, slot), true);
    else if (disruption.type === 'room') ctx.roomBusy.set(key(disruption.id, disruption.day, slot), true);
  });
  fixed.forEach((s) => applySession(ctx.state, s));
  const rng = mulberry32(Number(constraints.seed ?? 42) + hashSeed(disruption.id + disruption.day));
  const moved = [];
  const unassigned = [];
  affected
    .sort((a, b) => b.duration - a.duration)
    .forEach((s) => {
      const result = placeSession(ctx, s, rng);
      if (!result) {
        unassigned.push(s);
        return;
      }
      applySession(ctx.state, result);
      moved.push(result);
    });
  const sessions = [...fixed, ...moved];
  const validation = validateSessions(dataset, sessions, constraints);
  const stats = scheduleStats(dataset, sessions, unassigned, constraints);
  return {
    sessions,
    moved,
    removed: affected.length,
    unassigned,
    violations: validation.violations,
    stats,
    elapsedMs: Math.round(performance.now() - started),
    generatedAt: new Date().toISOString(),
    source: 'repair',
  };
}

export function validateSessions(dataset, sessions, options = {}) {
  const violations = [];
  const courses = new Map(dataset.courses.map((c) => [c.id, c]));
  const teachers = new Map(dataset.teachers.map((t) => [t.id, t]));
  const rooms = new Map(dataset.rooms.map((r) => [r.id, r]));
  const sections = new Map(dataset.sections.map((s) => [s.id, s]));
  const offerings = new Map(dataset.assignments.map((a) => [a.id, a]));
  const blocked = blockedSlots(dataset);
  const teacherHard = hardTeacherSlots(dataset);
  const roomHard = hardRoomSlots(dataset);
  const teacherOcc = new Map();
  const roomOcc = new Map();
  const sectionOcc = new Map();
  const sectionDays = new Map();
  const sectionDayHours = new Map();
  const teacherHours = new Map();
  const teacherDayHours = new Map();
  const offeringDays = new Map();
  const maxDaily = Number(options.maxDailyHours || dataset.constraints?.maxDailyHours || 7);
  const maxTeacherDaily = Number(options.maxTeacherDailyHours || dataset.constraints?.maxTeacherDailyHours || 5);
  const gridSlotIds = dataset.timeGrid.slots.map((s) => Number(s.id ?? s.slot_id));
  const validSlots = new Set(gridSlotIds);

  sessions.forEach((s) => {
    const course = courses.get(s.courseId);
    const teacher = teachers.get(s.teacherId);
    const room = s.roomId ? rooms.get(s.roomId) : null;
    if (!course) { violations.push({ type: 'UNKNOWN_COURSE', session: s.id }); return; }
    if (!teacher) { violations.push({ type: 'UNKNOWN_TEACHER', session: s.id }); return; }
    if (s.day == null || !s.slots?.length) { violations.push({ type: 'UNSCHEDULED', session: s.id }); return; }
    if (!dataset.timeGrid.days.includes(s.day)) violations.push({ type: 'DAY_RANGE', session: s.id, day: s.day });
    if (s.slots.length !== s.duration) violations.push({ type: 'DURATION_MISMATCH', session: s.id });

    // The teacher and the section list belong to the offering, never to the
    // course or to a free-floating session.
    const offering = offerings.get(s.offeringId || s.assignmentId);
    if (!offering) violations.push({ type: 'OFFERING_MISSING', session: s.id, offeringId: s.offeringId || s.assignmentId });
    else {
      if (offering.courseId !== s.courseId) violations.push({ type: 'OFFERING_COURSE_MISMATCH', session: s.id });
      if (offering.teacherId !== s.teacherId) violations.push({ type: 'OFFERING_TEACHER_MISMATCH', session: s.id, teacher: s.teacherId });
      const a = [...offering.sectionIds].sort().join(',');
      const b = [...(s.sectionIds || [])].sort().join(',');
      if (a !== b) violations.push({ type: 'OFFERING_SECTION_MISMATCH', session: s.id, sections: b });
      if (s.blockIndex === 0 && offering.pinned && (s.day !== offering.pinned.day || Number(s.startSlot) !== Number(offering.pinned.slot))) violations.push({ type: 'FIXED_TIME', session: s.id });
      const dayKey = key(offering.id, s.day);
      offeringDays.set(dayKey, (offeringDays.get(dayKey) || 0) + 1);
    }
    if (s.slots.some((slot, i) => slot !== Number(s.startSlot) + i)) {
      violations.push({ type: 'NON_CONTIGUOUS', session: s.id, day: s.day, slots: s.slots });
    }
    if (typeBlocked(teacher, course.type, s.day, s.slots)) violations.push({ type: course.type === 'lab' ? 'TEACHER_LAB_UNAVAILABLE' : 'TEACHER_THEORY_UNAVAILABLE', session: s.id, teacher: s.teacherId, day: s.day });
    if (course.type === 'lab') {
      if (s.duration !== 3 || s.slots.length !== 3) {
        violations.push({ type: 'LAB_DURATION', session: s.id, duration: s.duration });
      }
      const ok = (dataset.timeGrid.labWindows || dataset.timeGrid.lab_windows || []).some((w) => Number(w[0]) === Number(s.startSlot));
      if (!ok) violations.push({ type: 'LAB_WINDOW', session: s.id, day: s.day, startSlot: s.startSlot });
    }

    s.slots.forEach((slot) => {
      if (!validSlots.has(slot)) violations.push({ type: 'SLOT_RANGE', session: s.id, day: s.day, slot });
      if (blocked.has(key(s.day, slot))) violations.push({ type: 'BLOCKED', session: s.id, day: s.day, slot });
      if (teacherHard.has(key(s.teacherId, s.day, slot))) violations.push({ type: 'TEACHER_UNAVAILABLE', session: s.id, teacher: s.teacherId, day: s.day });
      const tk = key(s.teacherId, s.day, slot);
      if (teacherOcc.has(tk)) violations.push({ type: 'TEACHER_CLASH', teacher: s.teacherId, day: s.day, slot });
      teacherOcc.set(tk, s.id);
      if (room) {
        if (roomHard.has(key(room.id, s.day, slot))) violations.push({ type: 'ROOM_UNAVAILABLE', session: s.id, room: room.id });
        const rk = key(room.id, s.day, slot);
        if (roomOcc.has(rk)) violations.push({ type: 'ROOM_CLASH', room: room.id, day: s.day, slot });
        roomOcc.set(rk, s.id);
      }
      s.sectionIds.forEach((sid) => {
        const sk = key(sid, s.day, slot);
        if (sectionOcc.has(sk)) violations.push({ type: 'SECTION_CLASH', section: sid, day: s.day, slot });
        sectionOcc.set(sk, s.id);
      });
    });
    if (course.mode !== 'online' && course.requiredRoomType !== 'none') {
      if (!room) violations.push({ type: 'MISSING_ROOM', session: s.id });
      else {
        if (room.type !== course.requiredRoomType) violations.push({ type: 'ROOM_TYPE', session: s.id, room: room.id });
        const strength = offering?.studentCount ?? s.sectionIds.reduce((sum, sid) => sum + (sections.get(sid)?.strength || 0), 0);
        if (Number(room.capacity) < strength) violations.push({ type: 'ROOM_CAPACITY', session: s.id, room: room.id });
        if ((course.roomLock || []).length && !course.roomLock.includes(room.id)) violations.push({ type: 'ROOM_LOCK', session: s.id, room: room.id });
        if ((offering?.roomLock || []).length && !offering.roomLock.includes(room.id)) violations.push({ type: 'OFFERING_ROOM_LOCK', session: s.id, room: room.id });
        if ((course.requiredFeatures || []).some((f) => !(room.features || []).includes(f))) violations.push({ type: 'ROOM_FEATURE', session: s.id, room: room.id });
      }
    }
    if (teacherHours.get(s.teacherId) == null) teacherHours.set(s.teacherId, 0);
    teacherHours.set(s.teacherId, teacherHours.get(s.teacherId) + s.duration);
    const tdk = key(s.teacherId, s.day);
    teacherDayHours.set(tdk, (teacherDayHours.get(tdk) || 0) + s.duration);
    s.sectionIds.forEach((sid) => {
      const dk = key(sid, s.day);
      sectionDays.set(dk, true);
      sectionDayHours.set(dk, (sectionDayHours.get(dk) || 0) + 1);
    });
  });

  // Aggregate day counts per section.
  if (options.hardCourseSpread !== false) {
    offeringDays.forEach((count, dayKey) => {
      if (count > 1) violations.push({ type: 'SPLIT_DAYS', key: dayKey });
    });
  }
  const sectionDayCount = new Map();
  sectionDays.forEach((_, k) => {
    const [sid] = k.split('|');
    sectionDayCount.set(sid, (sectionDayCount.get(sid) || 0) + 1);
  });
  sectionDayHours.forEach((hours, k) => {
    if (hours > maxDaily) violations.push({ type: 'SECTION_DAILY_LOAD', key: k, hours, maxDaily });
  });
  teacherHours.forEach((hours, tid) => {
    const teacher = teachers.get(tid);
    if (teacher && hours > (Number(teacher.maxWeeklyHours) || 15)) {
      violations.push({ type: 'TEACHER_WEEKLY_CAP', teacher: tid, hours, cap: teacher.maxWeeklyHours });
    }
  });
  teacherDayHours.forEach((hours, k) => {
    const tid = k.split('|')[0];
    const cap = Math.min(maxTeacherDaily, Number(teachers.get(tid)?.maxDailyHours) || maxTeacherDaily);
    if (hours > cap) violations.push({ type: 'TEACHER_DAILY_LOAD', key: k, hours, maxTeacherDaily: cap });
  });

  return { violations, sectionDayCount };
}

export function scheduleStats(dataset, sessions, unassigned = [], options = {}) {
  const courses = new Map(dataset.courses.map((c) => [c.id, c]));
  const sections = new Map(dataset.sections.map((s) => [s.id, s]));
  const teachers = new Map(dataset.teachers.map((t) => [t.id, t]));
  const blocked = blockedSlots(dataset);
  const dayMap = new Map();
  const sectionDays = new Map();
  const sectionDaySlots = new Map();
  const roomSwitches = new Map();
  const sectionDayRooms = new Map();
  let contactHours = 0;
  let labBlocks = 0;
  let maxDailyLoad = 0;
  let gaps = 0;
  let maxGap = 0;

  sessions.forEach((s) => {
    contactHours += s.duration;
    if (courses.get(s.courseId)?.type === 'lab') labBlocks++;
    s.slots.forEach((slot) => {
      const dk = key(s.day, slot);
      dayMap.set(dk, true);
      if (s.roomId) {
        const rk = key(s.sectionIds.join(','), s.day);
        sectionDayRooms.set(rk, sectionDayRooms.get(rk) || new Set());
        sectionDayRooms.get(rk).add(s.roomId);
      }
    });
    s.sectionIds.forEach((sid) => {
      const dk = key(sid, s.day);
      getSet(sectionDays, sid).add(s.day);
      if (!sectionDaySlots.has(dk)) sectionDaySlots.set(dk, new Set());
      s.slots.forEach((slot) => sectionDaySlots.get(dk).add(slot));
    });
  });

  sectionDaySlots.forEach((slots, dk) => {
    const [sid, day] = dk.split('|');
    const ordered = [...slots].sort((a, b) => a - b);
    maxDailyLoad = Math.max(maxDailyLoad, ordered.length);
    for (let i = 1; i < ordered.length; i++) {
      const diff = ordered[i] - ordered[i - 1] - 1;
      if (diff > 0) {
        let real = 0;
        for (let s = ordered[i - 1] + 1; s < ordered[i]; s++) {
          if (!blocked.has(key(day, s))) real++;
        }
        gaps += real;
        maxGap = Math.max(maxGap, real);
      }
    }
  });
  sectionDayRooms.forEach((rooms) => {
    if (rooms.size > 1) roomSwitches.set('total', (roomSwitches.get('total') || 0) + rooms.size - 1);
  });

  const usedDays = [...sectionDays.values()].reduce((n, set) => n + set.size, 0);
  return {
    sessions: sessions.length,
    unassigned: unassigned.length,
    contactHours,
    labBlocks,
    sections: dataset.sections.length,
    teachers: dataset.teachers.length,
    rooms: dataset.rooms.length,
    daysUsed: usedDays,
    activeDays: sectionDays.size,
    gaps,
    maxGap,
    maxDailyLoad,
    roomSwitches: roomSwitches.get('total') || 0,
    utilization: Math.round((sessions.length / Math.max(1, dataset.rooms.length * dataset.timeGrid.days.length * dataset.timeGrid.slots.length)) * 1000) / 10,
    totalSections: sections.size,
    totalTeachers: teachers.size,
  };
}

export function sessionLabel(dataset, session) {
  const course = dataset.courses.find((c) => c.id === session.courseId);
  return course ? course.code : session.courseId;
}
