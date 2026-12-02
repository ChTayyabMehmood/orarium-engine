/* Advisor-adjustable optimisation priorities, expressed as multipliers of the
 * engine's default soft weights. Mandatory rules are never affected. */
export const PRIORITY_ITEMS = [
  { key: 'gaps', label: 'Compact student days', weights: { s1_gap: 15, s12_gap_excess: 120, s13_fragmentation: 60 } },
  { key: 'fourDay', label: 'Preferred section days', weights: { s8_extra_day: 40, s15_min_days: 20 } },
  { key: 'preferences', label: 'Teacher time and day preferences', weights: { s3_teacher_pref: 10 } },
  { key: 'idle', label: 'Teacher idle periods', weights: { s17_teacher_idle: 6 } },
  { key: 'visits', label: 'Teacher campus visits', weights: { s18_teacher_visits: 10 } },
  { key: 'balance', label: 'Balanced load and short runs', weights: { s2_consecutive: 20, s6_teacher_balance: 12, s9_fairness: 25 } },
  { key: 'spread', label: 'Spread course sessions', weights: { s4_course_spread: 8 } },
  { key: 'rooms', label: 'Room stability and fit', weights: { s5_room_switch: 8, s11_room_fit: 2, s14_room_stability: 8 } },
  { key: 'lastSlot', label: 'Avoid last-period theory', weights: { s7_last_slot_theory: 6 } },
  { key: 'lunch', label: 'Lunch break (when enabled)', weights: { s16_lunch: 40 } },
];

export const PRIORITY_LEVELS = [[0, 'Ignore'], [0.5, 'Low'], [1, 'Normal'], [3, 'High']];

export const PRIORITY_PRESETS = {
  balanced: { label: 'Balanced', values: {} },
  students: { label: 'Student-first', values: { gaps: 3, fourDay: 3, preferences: 0.5, idle: 0.5, visits: 0.5, lunch: 3 } },
  teachers: { label: 'Teacher-first', values: { preferences: 3, idle: 3, visits: 3, balance: 3, gaps: 0.5 } },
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
