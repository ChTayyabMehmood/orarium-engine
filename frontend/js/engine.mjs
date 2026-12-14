/* The bridge to the Python engine: problem compilation, verification,
 * generation, regeneration and publishing. */
import { blockedWindows, labWindows, patternFor, reconcile, sessionKey, simpleHash, slotId, blockId } from './model.mjs';
import { priorityWeights } from './priorities.mjs';
import { api, ApiError } from './api.mjs';
import { state, commit, timetable, solverMode } from './store.mjs';

export function compileEngineProblem(ds) {
  const grid = ds.timeGrid;
  const rules = ds.constraints;
  const courses = new Map(ds.courses.map((c) => [c.id, c]));
  const windows = (list) => (list || []).map((w) => ({ day: w.day, slots: w.slots, reason: w.reason || '' }));
  const weights = priorityWeights(rules.priorities);
  const lunch = rules.lunchSlot ?? slotId(grid.slots.find((s) => s.start === '12:30') || grid.slots[Math.min(4, grid.slots.length - 1)] || {});
  return {
    problem_id: `studio-${simpleHash(JSON.stringify(ds.meta.term + ds.meta.name))}`,
    time_grid: {
      days: [...grid.days],
      slots: grid.slots.map((s) => ({ slot_id: slotId(s), start: s.start, end: s.end })),
      lab_windows: labWindows(grid),
      blocked: blockedWindows(grid),
    },
    rooms: ds.rooms.map((r) => ({
      room_id: r.id, name: r.name, type: r.type, category: r.category || (r.type === 'lab' ? 'computing' : 'standard'),
      capacity: Number(r.capacity) || 0, features: r.features || [], building: r.building || '', active: true,
      unavailable: windows(r.unavailable),
    })),
    teachers: ds.teachers.map((t) => {
      const soft = t.soft || {};
      return {
        teacher_id: t.id, name: t.name, role: t.role === 'visiting' ? 'VFM' : 'PFM',
        max_weekly_hours: Number(t.maxWeeklyHours) || 15,
        max_consecutive_hours: t.maxConsecutiveHours == null ? null : Number(t.maxConsecutiveHours), max_daily_hours: Number(t.maxDailyHours) || 5,
        available_windows: windows(t.availableWindows), unavailable: windows(t.hardUnavailable),
        fixed_busy: [],
        preferences: {
          avoid_days: soft.avoidDays || [],
          prefer_days: soft.preferDays || [],
          avoid_slots: [...(soft.avoidSlots || []), ...(soft.avoidEarly ? [slotId(grid.slots[0])] : []), ...(soft.avoidLate ? [slotId(grid.slots.at(-1))] : [])],
          lab_unavailable_days: t.labUnavailableDays || [],
          avoid_lab_days: soft.avoidLabDays || [],
          ...(soft.preferredSlots?.length ? { preferred_slots: soft.preferredSlots } : {}),
          ...(t.theoryUnavailableDays?.length ? { theory_unavailable_days: t.theoryUnavailableDays } : {}),
          ...(soft.avoidTheoryDays?.length ? { avoid_theory_days: soft.avoidTheoryDays } : {}),
          ...(t.typeUnavailable ? { type_unavailable: t.typeUnavailable } : {}),
          ...(soft.typeAvoid ? { type_avoid: soft.typeAvoid } : {}),
          ...(soft.typePrefer ? { type_prefer: soft.typePrefer } : {}),
          ...(soft.minimizeVisits ? { minimize_visits: true } : {}),
        },
        qualified_courses: t.qualifiedCourses || [],
      };
    }),
    sections: ds.sections.map((s) => ({
      section_id: s.id, program: s.program, semester: Number(s.semester ?? 1), label: s.label,
      student_count: Number(s.strength) || 0, target_days: Math.min(Number(s.targetDays) || 4, Number(rules.maxDaysPerSection) || 4),
      active_days: [], preferred_days: [], in_scope: true,
    })),
    courses: ds.courses.map((c) => ({
      course_id: c.id, code: c.code, title: c.title, credit_hours: Number(c.creditHours ?? c.contactHours ?? 0),
      course_type: c.type === 'lab' ? 'lab' : 'theory', block_pattern: patternFor(c, {}),
      required_room_type: c.requiredRoomType, required_room_ids: c.roomLock || [], required_features: c.requiredFeatures || [],
      required_weekly_slots: Number(c.contactHours) || null,
      excluded_room_ids: [], lab_category: c.labCategory || '', mode: c.mode === 'online' ? 'online' : 'physical',
    })),
    offerings: ds.assignments.map((a) => ({
      offering_id: a.id, course_id: a.courseId, section_ids: a.sectionIds, teacher_id: a.teacherId,
      block_pattern: patternFor(courses.get(a.courseId) || {}, a), elective_group: a.electiveGroup || '',
      student_count: a.studentCount ?? null, required_room_ids: a.roomLock || [],
      fixed_time: a.pinned ? [a.pinned.day, Number(a.pinned.slot)] : [],
      shared_group: a.shared ? a.id : '', original_placements: [], out_of_scope: false,
    })),
    rules: {
      ...(weights ? { weights } : {}),
      max_days_per_section: Number(rules.maxDaysPerSection) || 4,
      min_days_per_section: Number(rules.minDaysPerSection) || 1,
      hard_4day: Boolean(rules.hardFourDay),
      hard_teacher_weekly_cap: rules.hardWeeklyCap !== false,
      hard_teacher_daily_cap: rules.hardDailyCap !== false,
      max_daily_hours: Number(rules.maxTeacherDailyHours) || 5,
      max_section_daily_slots: Number(rules.maxDailyHours) || 7,
      slot8_theory_allowed: rules.allowLastSlotTheory !== false,
      avoid_slot8_theory: true,
      gap_target_slots: Number(rules.gapTarget ?? 1),
      student_gap_target: Number(rules.studentGapTarget ?? 2),
      hard_gap_cap: Boolean(rules.hardGapCap),
      hard_distinct_course_days: rules.hardCourseSpread !== false,
      lunch_preference_slot: rules.protectLunch && grid.slots.length ? lunch : null,
      short_day_hours: Number(rules.shortDayHours ?? 4),
      early_start_slot: Number(rules.earlyStartSlot ?? 1),
    },
  };
}

export const toPlacement = (s) => ({
  offering_id: s.offeringId || s.assignmentId, block_index: Number(s.blockIndex), day: s.day,
  start_slot: Number(s.startSlot), slots: s.slots.map(Number), room_id: s.roomId || null, duration: Number(s.duration),
});
export const blockKey = (s) => [s.offeringId || s.assignmentId, Number(s.blockIndex)];
const scheduleFor = (problem, sessions) => ({ problem_id: problem.problem_id, placements: sessions.map(toPlacement) });

export function sessionsFromPlacements(placements) {
  return placements.map((p) => ({
    id: blockId(p.offering_id, p.block_index), offeringId: p.offering_id, assignmentId: p.offering_id,
    blockIndex: p.block_index, day: p.day, startSlot: p.start_slot, slots: p.slots, duration: p.duration, roomId: p.room_id,
  }));
}

/* Engine placements carry only times and rooms; add the class details back. */
const detailed = (dataset, placements) => reconcile(dataset, { sessions: sessionsFromPlacements(placements) }).sessions;

export const samePlacement = (a, b) => a.day === b.day && Number(a.startSlot) === Number(b.startSlot)
  && (a.roomId || null) === (b.roomId || null) && Number(a.duration) === Number(b.duration);

export function changedSessions(before, after) {
  const old = new Map(before.map((s) => [sessionKey(s), s]));
  return after.filter((s) => !old.has(sessionKey(s)) || !samePlacement(old.get(sessionKey(s)), s))
    .map((s) => ({ before: old.get(sessionKey(s)) || null, after: s }));
}

/* Refuse a result that moved anything it was told to keep. */
export function assertKept(before, after, kept) {
  const next = new Map(after.map((s) => [sessionKey(s), s]));
  if (next.size !== after.length) throw new ApiError('The proposed timetable repeats a class. Nothing was changed.', 'incomplete_result');
  const old = new Map(before.map((s) => [sessionKey(s), s]));
  for (const key of kept) {
    if (!old.has(key)) continue;
    if (!next.has(key) || !samePlacement(old.get(key), next.get(key))) {
      throw new ApiError('A locked or unselected class changed. Nothing was changed.', 'incomplete_result');
    }
  }
}

/* ------------------------------------------------------------------ */
/* Verification of the current timetable                               */
/* ------------------------------------------------------------------ */
export function currentKey() {
  if (!state.schedule) return '';
  return simpleHash(JSON.stringify([compileEngineProblem(state.dataset), timetable().sessions.map(toPlacement)]));
}

/* Name the solver the running Python service will use and the active profile.
 * Kept separate from the checks so an unavailable service cannot hide the
 * pre-flight explanation. */
export async function engineHealth() {
  try {
    return await api('/api/health', undefined, { timeoutMs: 4000 });
  } catch {
    return null;
  }
}

export async function engineMode() {
  const health = await engineHealth();
  if (!health) return 'Solver mode unavailable';
  const mode = health.modeLabel || health.mode || health.solver || 'Custom engine';
  const profile = health.profile === 'cloud' ? 'Cloud profile' : 'Local profile';
  const workers = Number(health.workers) > 0 ? ` · ${health.workers} worker${health.workers === 1 ? '' : 's'}` : '';
  if (health.modeReady === false) return `${mode} — unavailable (OR-Tools not installed)`;
  return `${mode} · ${profile}${workers}`;
}

/* Engine controls travel with every solve so a stale browser cannot silently
 * run a different mode than the one shown in Settings. */
export function engineControls() {
  const mode = solverMode(state.settings);
  return {
    ...(mode ? { mode } : {}),
    profile: state.settings.profile || 'local',
    workers: Number(state.settings.workers) || 0,
  };
}

export async function verifyTimetable(dataset, sessions, baseline = null) {
  const problem = compileEngineProblem(dataset);
  return api('/api/check', { problem, schedule: scheduleFor(problem, sessions),
    ...(baseline ? { baseline: scheduleFor(problem, baseline) } : {}) });
}

let pending = null;
/* Re-verify whenever the data or the timetable changes. */
export async function refreshCheck() {
  const key = currentKey();
  if (!key) { state.check = null; return null; }
  if (state.check?.key === key && state.check.status === 'done') return state.check;
  if (pending?.key === key) return pending.promise;
  state.check = { key, status: 'running', violations: [], broken: new Set() };
  const promise = (async () => {
    try {
      const result = await verifyTimetable(state.dataset, timetable().sessions);
      const done = { key, status: 'done', violations: result.violations, count: result.hard_violations,
        broken: new Set(result.broken.map(([o, i]) => blockId(o, i))) };
      if (currentKey() === key) state.check = done;
      return done;
    } catch (error) {
      const failed = { key, status: 'failed', error: error.message, violations: [], broken: new Set() };
      if (currentKey() === key) state.check = failed;
      return failed;
    } finally {
      if (pending?.key === key) pending = null;
    }
  })();
  pending = { key, promise };
  return promise;
}

/* none | checking | unavailable | problems | draft | published | changed */
export function timetableStatus() {
  if (!state.schedule) return 'none';
  const check = state.check;
  if (!check || check.status === 'running' || check.key !== currentKey()) return 'checking';
  if (check.status === 'failed') return 'unavailable';
  if (check.count) return 'problems';
  const published = state.schedule.published;
  if (!published) return 'draft';
  return published.mark === check.key ? 'published' : 'changed';
}

/* ------------------------------------------------------------------ */
/* Generation                                                          */
/* ------------------------------------------------------------------ */
export const timeLimit = () => Number(state.settings.speed === 'thorough' ? state.settings.thoroughSec : state.settings.quickSec) || 30;

export const preflight = (dataset) => api('/api/preflight', { problem: compileEngineProblem(dataset) }, { timeoutMs: 120000 });

/* Per-block evidence for the classes a partial draft or manual edit left out. */
export const diagnose = (dataset, sessions) => {
  const problem = compileEngineProblem(dataset);
  return api('/api/diagnose', {
    schema: 'orarium.diagnose.request.v1', problem, schedule: scheduleFor(problem, sessions),
  }, { timeoutMs: 120000 });
};

/* Solve the whole week. Locked classes keep their place. Returns
 * { sessions, partial, unresolved }: a partial draft is conflict-free but
 * incomplete and can never be published as a final timetable. */
export async function solve(dataset, { locked = [], seed = state.settings.seed, seconds = timeLimit(), firstValid = false } = {}) {
  const problem = compileEngineProblem(dataset);
  const data = await api('/api/solve', {
    schema: 'orarium.solve.request.v1', problem, locked: locked.map(toPlacement),
    options: { timeLimitSec: seconds, seed: Number(seed), firstValid, ...engineControls() },
  }, { timeoutMs: seconds * 1000 + 30000 });
  const partial = Boolean(data.partial || data.report?.partial);
  if (!partial && data.report.verification.hard_violations) throw new ApiError('The result failed verification. Nothing was changed.', 'incomplete_result');
  const sessions = detailed(dataset, data.schedule.placements);
  assertKept(locked, sessions, locked.map(sessionKey));
  return { sessions, partial, unresolved: data.report?.unresolved || [], coverage: data.report?.coverage || null,
    provenInfeasible: Boolean(data.report?.proven_infeasible), report: data.report };
}

/* Re-place only `selected` blocks (and place missing ones); everything else stays. */
export async function regenerate(dataset, sessions, { selected, locked = [], missing = [], avoid = [], seconds = timeLimit() }) {
  const problem = compileEngineProblem(dataset);
  const lockedKeys = new Set(locked.map(sessionKey));
  const wanted = [...selected, ...missing].filter((s) => !lockedKeys.has(sessionKey(s)));
  const data = await api('/api/regenerate', {
    schema: 'orarium.regenerate.request.v1', problem, schedule: scheduleFor(problem, sessions),
    selected: wanted.map(blockKey), locked: locked.filter((s) => s.day != null).map(blockKey), avoid: avoid.map(blockKey),
    options: { timeLimitSec: seconds, seed: Number(state.settings.seed), ...engineControls() },
  }, { timeoutMs: seconds * 1000 + 30000 });
  if (data.report.verification.hard_violations) throw new ApiError('The result failed verification. Nothing was changed.', 'incomplete_result');
  const updated = detailed(dataset, data.schedule.placements);
  const movable = new Set(wanted.map(sessionKey));
  assertKept(sessions, updated, sessions.map(sessionKey).filter((key) => !movable.has(key)));
  return { sessions: updated, report: data.report };
}

export const placementOptions = (dataset, sessions, session) => {
  const problem = compileEngineProblem(dataset);
  return api('/api/options', { problem, schedule: scheduleFor(problem, sessions), block: blockKey(session) }, { timeoutMs: 60000 });
};

export function setSessions(label, sessions, { locked, generated = false, mutate, draft = null } = {}) {
  commit(label, () => {
    mutate?.();
    const previous = state.schedule || {};
    state.schedule = {
      schema: 'orarium.schedule.v1',
      generatedAt: generated || !previous.generatedAt ? new Date().toISOString() : previous.generatedAt,
      sessions,
      lockedSessions: [...(locked ?? timetable().locked)],
      published: previous.published || null,
      draft: draft ? {
        unresolved: draft.unresolved || [],
        coverage: draft.coverage || null,
        provenInfeasible: Boolean(draft.provenInfeasible),
        at: new Date().toISOString(),
      } : null,
    };
  });
}

export function setLocks(keys, on) {
  commit(on ? 'Lock classes' : 'Unlock classes', () => {
    const locks = new Set(timetable().locked);
    keys.forEach((key) => (on ? locks.add(key) : locks.delete(key)));
    state.schedule.lockedSessions = [...locks];
  });
}

export async function publish(name, sourceReviewed = false) {
  const dataset = structuredClone(state.dataset);
  const key = currentKey();
  const { sessions, missing, locked } = timetable();
  if (missing.length) throw new ApiError('Every class must be placed before publishing.', 'violations');
  const published = { name, at: new Date().toISOString(), mark: key, ...(sourceReviewed ? { sourceReviewed } : {}) };
  const schedule = { ...state.schedule, sessions, lockedSessions: [...locked], published };
  await api('/api/publish', { name, snapshot: { dataset, schedule } });
  if (currentKey() !== key) throw new ApiError('The data changed while publishing. Publish again.', 'violations');
  commit('Publish timetable', () => { state.schedule.published = published; });
}
