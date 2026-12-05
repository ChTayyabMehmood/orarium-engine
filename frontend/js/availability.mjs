/* One paintable week per teacher or room, translated to and from the dataset.
 * Cell states: "cannot" (mandatory), "avoid" and "prefer" (wishes). */
import { slotId } from './model.mjs';

export const cellKey = (day, slot) => `${day}|${Number(slot)}`;

const cells = (windows) => (windows || []).flatMap((w) => w.slots.map((s) => cellKey(w.day, s)));
const wholeDays = (grid, days) => (days || []).flatMap((day) => grid.slots.map((s) => cellKey(day, slotId(s))));

/* Group painted cells into windows, keeping the reason of an unchanged day. */
export function toWindows(grid, keys, old = []) {
  return grid.days.map((day) => {
    const slots = grid.slots.map(slotId).filter((s) => keys.has(cellKey(day, s)));
    if (!slots.length) return null;
    const same = (old || []).find((w) => w.day === day && [...w.slots].sort((a, b) => a - b).join() === slots.join());
    return { day, slots, reason: same?.reason || '' };
  }).filter(Boolean);
}

export function teacherPaint(grid, teacher, scope = 'all') {
  const soft = teacher.soft || {};
  const paint = new Map();
  const set = (keys, value) => keys.forEach((key) => paint.set(key, value));
  if (scope === 'all') {
    set(cells(soft.preferredSlots), 'prefer');
    set(wholeDays(grid, soft.preferDays), 'prefer');
    set(cells(soft.avoidSlots), 'avoid');
    set(wholeDays(grid, soft.avoidDays), 'avoid');
    if (soft.avoidEarly) set(grid.days.map((d) => cellKey(d, slotId(grid.slots[0]))), 'avoid');
    if (soft.avoidLate) set(grid.days.map((d) => cellKey(d, slotId(grid.slots.at(-1)))), 'avoid');
    set(cells(teacher.hardUnavailable), 'cannot');
    if (teacher.availableWindows?.length) {
      const allowed = new Set(cells(teacher.availableWindows));
      set(wholeDays(grid, grid.days).filter((key) => !allowed.has(key)), 'cannot');
    }
  } else {
    set(cells(soft.typePrefer?.[scope]), 'prefer');
    set(cells(soft.typeAvoid?.[scope]), 'avoid');
    set(wholeDays(grid, scope === 'lab' ? soft.avoidLabDays : soft.avoidTheoryDays), 'avoid');
    set(cells(teacher.typeUnavailable?.[scope]), 'cannot');
    set(wholeDays(grid, scope === 'lab' ? teacher.labUnavailableDays : teacher.theoryUnavailableDays), 'cannot');
  }
  return paint;
}

const only = (paint, value) => new Set([...paint].filter(([, v]) => v === value).map(([k]) => k));

export function paintTeacher(grid, teacher, paint, scope = 'all') {
  const next = structuredClone(teacher);
  next.soft ||= {};
  if (scope === 'all') {
    next.availableWindows = [];
    next.hardUnavailable = toWindows(grid, only(paint, 'cannot'), teacher.hardUnavailable);
    next.soft.avoidSlots = toWindows(grid, only(paint, 'avoid'), teacher.soft?.avoidSlots);
    next.soft.preferredSlots = toWindows(grid, only(paint, 'prefer'));
    Object.assign(next.soft, { avoidDays: [], preferDays: [], avoidEarly: false, avoidLate: false });
    return next;
  }
  const merge = (holder, name, windows) => {
    const value = { ...(holder[name] || {}), [scope]: windows };
    if (!windows.length) delete value[scope];
    if (Object.keys(value).length) holder[name] = value;
    else delete holder[name];
  };
  merge(next, 'typeUnavailable', toWindows(grid, only(paint, 'cannot'), teacher.typeUnavailable?.[scope]));
  merge(next.soft, 'typeAvoid', toWindows(grid, only(paint, 'avoid'), teacher.soft?.typeAvoid?.[scope]));
  merge(next.soft, 'typePrefer', toWindows(grid, only(paint, 'prefer'), teacher.soft?.typePrefer?.[scope]));
  delete next[scope === 'lab' ? 'labUnavailableDays' : 'theoryUnavailableDays'];
  delete next.soft[scope === 'lab' ? 'avoidLabDays' : 'avoidTheoryDays'];
  return next;
}

export const roomPaint = (room) => new Map(cells(room.unavailable).map((key) => [key, 'cannot']));
export const departmentPaint = (grid) => new Map(cells(grid.blocked).map((key) => [key, 'cannot']));

const blockedSet = (grid) => new Set(cells(grid.blocked));

/* A preference shortcut adds wishes while preserving recorded hard blocks. */
export function applyTimePreset(grid, paint, preset) {
  const blocked = blockedSet(grid);
  const matches = (slot) => {
    if (preset === 'prefer-mornings') return slot.end <= '12:30';
    if (preset === 'mornings-only') return slot.end > '12:30';
    return slotId(slot) === slotId(grid.slots.at(-1));
  };
  if (preset === 'clear') {
    // The closed cells are hidden in the painter. Keep their underlying rules.
    for (const key of paint.keys()) if (!blocked.has(key)) paint.delete(key);
    return;
  }
  const mark = { 'prefer-mornings': 'prefer', 'avoid-late': 'avoid', 'mornings-only': 'cannot' }[preset];
  if (!mark) return;
  for (const day of grid.days) for (const slot of grid.slots.filter(matches)) {
    const key = cellKey(day, slotId(slot));
    if (!blocked.has(key) && paint.get(key) !== 'cannot') paint.set(key, mark);
  }
}

/* Periods a teacher can actually be scheduled in. */
export function openPeriods(grid, teacher) {
  const paint = teacherPaint(grid, teacher);
  const blocked = blockedSet(grid);
  return wholeDays(grid, grid.days).filter((key) => !blocked.has(key) && paint.get(key) !== 'cannot').length;
}

/* For every period: how many teachers and rooms could be used. */
export function departmentSupply(dataset) {
  const grid = dataset.timeGrid;
  const blocked = blockedSet(grid);
  const teachers = dataset.teachers.map((t) => teacherPaint(grid, t));
  const rooms = dataset.rooms.map((r) => ({ type: r.type, paint: roomPaint(r) }));
  return new Map(wholeDays(grid, grid.days).map((key) => [key, blocked.has(key) ? null : {
    teachers: teachers.filter((p) => p.get(key) !== 'cannot').length,
    lecture: rooms.filter((r) => r.type !== 'lab' && !r.paint.has(key)).length,
    lab: rooms.filter((r) => r.type === 'lab' && !r.paint.has(key)).length,
  }]));
}
