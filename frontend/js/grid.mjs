/* Parse advisor-edited working days, teaching periods and mandatory blocks. */
export function parseTeachingGrid({ daysText, periodsText, labsText, blockedText }) {
  const days = daysText.split(',').map((s) => s.trim()).filter(Boolean);
  if (!days.length || new Set(days).size !== days.length) throw new Error('Enter unique working days separated by commas.');
  const lines = periodsText.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  if (!lines.length) throw new Error('Enter at least one teaching period.');
  const minutes = (value) => Number(value.slice(0, 2)) * 60 + Number(value.slice(3));
  let previous = -1;
  const slots = lines.map((line, i) => {
    const match = line.match(/^(\d{2}:\d{2})\s*-\s*(\d{2}:\d{2})$/);
    if (!match || [match[1], match[2]].some((s) => Number(s.slice(0, 2)) > 23 || Number(s.slice(3)) > 59)) throw new Error(`Period ${i + 1}: use HH:MM-HH:MM.`);
    const start = minutes(match[1]), end = minutes(match[2]);
    if (end - start !== 60 || (previous >= 0 && start !== previous)) throw new Error(`Period ${i + 1} must be one hour and start when the preceding period ends. Use blocked windows for breaks.`);
    previous = end;
    return { slot_id: i, start: match[1], end: match[2] };
  });
  const indices = (text, label) => {
    const parts = text.split('|').map((s) => s.trim());
    if (!parts.length || parts.some((s) => !/^\d+$/.test(s))) throw new Error(`${label}: enter period numbers separated by |.`);
    const ids = parts.map((s) => Number(s) - 1);
    if (new Set(ids).size !== ids.length || ids.some((id) => id < 0 || id >= slots.length)) throw new Error(`${label}: period numbers must be unique and within the grid.`);
    return ids;
  };
  const labWindows = labsText.split(/\r?\n/).map((s) => s.trim()).filter(Boolean).map((line, i) => {
    const ids = indices(line, `Lab window ${i + 1}`);
    if (ids.length !== 3 || ids.some((id, j) => j > 0 && (id !== ids[j - 1] + 1 || slots[ids[j - 1]].end !== slots[id].start))) throw new Error(`Lab window ${i + 1}: select three consecutive, continuous periods.`);
    return ids;
  });
  if (!labWindows.length) throw new Error('Enter at least one approved lab window.');
  if (new Set(labWindows.map((x) => x.join('|'))).size !== labWindows.length) throw new Error('Lab windows must be unique.');
  const blocked = blockedText.split(/\r?\n/).map((s) => s.trim()).filter(Boolean).map((line, i) => {
    const [day, rawSlots, ...reasonParts] = line.split(',').map((s) => s.trim());
    if (!days.includes(day) || !rawSlots) throw new Error(`Blocked window ${i + 1}: use day,periods,reason.`);
    return { day, slots: indices(rawSlots, `Blocked window ${i + 1}`), reason: reasonParts.join(', ') };
  });
  return { days, slots, labWindows, blocked };
}
