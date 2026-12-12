/* Advisor-adjustable priorities: multipliers of the engine's default soft
 * weights (DEFAULT_RULES in orarium_engine/models.py; a test keeps them equal).
 * Mandatory rules are never affected. */
export const PRIORITY_ITEMS = [
  { key: 'fourDay', label: 'Four-day weeks for students', weights: { s8_extra_day: 40, s15_min_days: 20 } },
  { key: 'gaps', label: 'Compact student days', weights: { s1_gap: 20, s12_gap_excess: 150, s13_fragmentation: 40, s20_weekly_gap_excess: 300 } },
  { key: 'earlyStart', label: 'Early start on short days', weights: { s19_early_start: 6 } },
  { key: 'preferences', label: 'Teacher time and day wishes', weights: { s3_teacher_pref: 10 } },
  { key: 'visiting', label: 'Visiting teacher wishes (protected)', weights: { s3_visiting_pref: 500 } },
  { key: 'idle', label: 'Fewer idle periods for teachers', weights: { s17_teacher_idle: 6 } },
  { key: 'visits', label: 'Fewer campus visits for teachers', weights: { s18_teacher_visits: 10 } },
  { key: 'balance', label: 'Balanced days, no long runs', weights: { s2_consecutive: 8, s6_teacher_balance: 12, s9_fairness: 25 } },
  { key: 'spread', label: 'Spread a course across the week', weights: { s4_course_spread: 8 } },
  { key: 'rooms', label: 'Stable, well-sized rooms', weights: { s5_room_switch: 12, s11_room_fit: 1, s14_room_stability: 8 } },
  { key: 'lastSlot', label: 'Avoid theory in the last period', weights: { s7_last_slot_theory: 6 } },
  { key: 'lunch', label: 'Lunch break (when switched on)', weights: { s16_lunch: 40 } },
];

export const PRIORITY_LEVELS = [[0, 'Off'], [0.5, 'Low'], [1, 'Normal'], [3, 'High']];

export const PRIORITY_PRESETS = {
  balanced: { label: 'Balanced', hint: 'A fair compromise for students and teachers.', values: {} },
  students: { label: 'Students first', hint: 'Compact, early, four-day student weeks.', values: { gaps: 3, fourDay: 3, earlyStart: 3, preferences: 0.5, idle: 0.5, visits: 0.5, lunch: 3 } },
  teachers: { label: 'Teachers first', hint: 'Teacher wishes, fewer idle hours and visits.', values: { preferences: 3, idle: 3, visits: 3, balance: 3, gaps: 0.5, earlyStart: 0.5 } },
};

export const priorityValue = (priorities, key) => {
  const value = Number(priorities?.[key] ?? 1);
  return Number.isFinite(value) && value >= 0 ? value : 1;
};

export function priorityWeights(priorities) {
  if (!PRIORITY_ITEMS.some((item) => priorityValue(priorities, item.key) !== 1)) return null;
  return Object.fromEntries(PRIORITY_ITEMS.flatMap((item) => Object.entries(item.weights)
    .map(([name, base]) => [name, Math.round(base * priorityValue(priorities, item.key))])));
}

export function activePreset(priorities) {
  return Object.entries(PRIORITY_PRESETS).find(([, preset]) => PRIORITY_ITEMS
    .every((item) => priorityValue(priorities, item.key) === (preset.values[item.key] ?? 1)))?.[0] || 'custom';
}
