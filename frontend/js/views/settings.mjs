/* Institutional policy: the working week, mandatory rules, wishes and targets. */
import { slotId } from '../model.mjs';
import { ds, state, commit, updateSettings } from '../store.mjs';
import { PRIORITY_ITEMS, PRIORITY_LEVELS, PRIORITY_PRESETS, priorityValue, activePreset } from '../priorities.mjs';
import { $, $$, esc, attr, on, options, pageHeader, confirmDialog, toast, formError } from '../ui.mjs';

const WEEK = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const clock = (minutes) => `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`;
const minutes = (text) => { const [h, m] = String(text).split(':').map(Number); return h * 60 + (m || 0); };

/* One-hour periods running back to back. */
export function buildSlots(start, count) {
  const first = minutes(start);
  if (!Number.isFinite(first) || !Number.isInteger(count) || count < 1 || first + count * 60 > 24 * 60) throw new Error('The periods must fit inside one day.');
  return Array.from({ length: count }, (_, i) => ({ slot_id: i, start: clock(first + i * 60), end: clock(first + (i + 1) * 60) }));
}

/* A changed week drops availability that points at removed days or periods. */
export function applyWeek(dataset, grid) {
  const days = new Set(grid.days);
  const slots = new Set(grid.slots.map(slotId));
  const windows = (list) => (list || []).map((w) => ({ ...w, slots: w.slots.filter((s) => slots.has(s)) })).filter((w) => days.has(w.day) && w.slots.length);
  const some = (list) => (list || []).filter((d) => days.has(d));
  const ids = (list) => (list || []).filter((s) => slots.has(Number(s)));
  const pinned = dataset.assignments.filter((a) => a.pinned && (!days.has(a.pinned.day) || !slots.has(Number(a.pinned.slot))));
  if (pinned.length) throw new Error(`${pinned.length} allocation(s) have a fixed time outside the new week: ${pinned.slice(0, 3).map((a) => a.id).join(', ')}. Change them first.`);
  dataset.teachers.forEach((t) => {
    for (const key of ['hardUnavailable', 'availableWindows']) {
      const before = t[key]?.length;
      if (t[key]) t[key] = windows(t[key]);
      if (key === 'availableWindows' && before && !t[key].length) throw new Error(`${t.name} would have no available time left. Change their availability first.`);
    }
    if (t.labUnavailableDays) t.labUnavailableDays = some(t.labUnavailableDays);
    if (t.theoryUnavailableDays) t.theoryUnavailableDays = some(t.theoryUnavailableDays);
    for (const key of ['avoidDays', 'preferDays', 'avoidLabDays', 'avoidTheoryDays']) if (t.soft?.[key]) t.soft[key] = some(t.soft[key]);
    for (const key of ['avoidSlots', 'preferredSlots']) {
      const values = t.soft?.[key];
      if (values) t.soft[key] = [...ids(values.filter((v) => typeof v === 'number')), ...windows(values.filter((v) => typeof v === 'object'))];
    }
    for (const holder of [t.typeUnavailable, t.soft?.typeAvoid]) {
      Object.keys(holder || {}).forEach((scope) => { holder[scope] = windows(holder[scope]); });
    }
  });
  dataset.rooms.forEach((r) => { r.unavailable = windows(r.unavailable); });
  const limit = grid.days.length;
  dataset.constraints.maxDaysPerSection = Math.min(Number(dataset.constraints.maxDaysPerSection) || 4, limit);
  dataset.constraints.minDaysPerSection = Math.min(Number(dataset.constraints.minDaysPerSection) || 1, dataset.constraints.maxDaysPerSection);
  dataset.timeGrid = { ...grid, blocked: windows(grid.blocked) };
}

const check = (name, label, value, help = '') => `<label class="check"><input type="checkbox" name="${name}" ${value ? 'checked' : ''} /> <span><b>${esc(label)}</b>${help ? `<small>${esc(help)}</small>` : ''}</span></label>`;
const num = (name, label, value, min, max) => `<div class="field"><label for="s-${name}">${esc(label)}</label><input id="s-${name}" name="${name}" type="number" min="${min}" max="${max}" value="${attr(value)}" required /></div>`;

export function render(root, params, rerender) {
  const data = ds();
  const c = data.constraints;
  const grid = data.timeGrid;
  const labStarts = new Set((grid.labWindows || []).map((w) => w[0]));
  const labBoxes = (slots, chosen) => slots.slice(0, Math.max(0, slots.length - 2)).map((s, i) => `<label class="check"><input type="checkbox" name="lab" value="${i}" ${chosen.has(slotId(s)) ? 'checked' : ''} /> ${esc(s.start)}–${esc(slots[i + 2].end)}</label>`).join('');
  const preset = activePreset(c.priorities);
  root.innerHTML = `${pageHeader({ title: 'Settings', body: 'Department policy. Closed periods are set on the Availability page.', actions: '<button class="btn btn-primary" type="submit" form="settingsForm">Save settings</button>' })}
    <form id="settingsForm" class="settings" novalidate>
      <section class="panel"><h2>Department</h2><div class="field-grid"><div class="field"><label for="s-institution">Department</label><input id="s-institution" name="institution" value="${attr(data.meta.institution)}" /></div><div class="field"><label for="s-term">Semester</label><input id="s-term" name="term" value="${attr(data.meta.term)}" /></div></div></section>
      <section class="panel"><h2>Working week</h2>
        <div class="field"><label>Teaching days</label><div class="check-grid">${WEEK.map((d) => `<label class="check"><input type="checkbox" name="day" value="${d}" ${grid.days.includes(d) ? 'checked' : ''} /> ${d}</label>`).join('')}</div></div>
        <div class="field-grid"><div class="field"><label for="s-start">First class starts</label><input id="s-start" name="start" type="time" value="${attr(grid.slots[0]?.start || '08:30')}" required /></div>${num('count', 'One-hour periods per day', grid.slots.length, 3, 14)}</div>
        <div class="field"><label>Times when a three-hour lab may start</label><div class="check-grid" id="labWindows">${labBoxes(grid.slots, labStarts)}</div></div></section>
      <section class="panel"><h2>Mandatory rules</h2><p class="muted">A timetable that breaks one of these cannot be published. Clashes, room size, equipment and availability are always mandatory.</p>
        <div class="field-grid">${num('maxDailyHours', 'Most class hours a section may have in a day', c.maxDailyHours, 3, 14)}${num('maxTeacherDailyHours', 'Most hours any teacher may teach in a day', c.maxTeacherDailyHours, 1, 14)}</div>
        ${check('hardDailyCap', "Enforce teachers' daily limits", c.hardDailyCap)}
        ${check('hardWeeklyCap', "Enforce teachers' weekly limits", c.hardWeeklyCap)}
        ${check('hardCourseSpread', 'Weekly classes of one course on different days', c.hardCourseSpread)}
        ${check('hardFourDay', 'No section may exceed the maximum teaching days', c.hardFourDay, 'Off: the day count is a strong wish.')}
        ${check('hardGapCap', 'No section may have a gap longer than allowed', c.hardGapCap)}
        ${check('allowLastSlotTheory', 'Theory may use the last period', c.allowLastSlotTheory, 'Off: forbidden.')}</section>
      <section class="panel"><h2>Student week</h2>
        <div class="field-grid three">${num('maxDaysPerSection', 'Preferred maximum teaching days', c.maxDaysPerSection, 1, 7)}${num('minDaysPerSection', 'Preferred minimum teaching days', c.minDaysPerSection, 1, 7)}${num('gapTarget', 'Acceptable gap (periods)', c.gapTarget, 0, 6)}
          ${num('shortDayHours', 'A short day has at most this many hours', c.shortDayHours, 1, 10)}
          <div class="field"><label for="s-early">A short day should start by</label><select id="s-early" name="earlyStartSlot">${options(grid.slots, c.earlyStartSlot, slotId, (s) => s.start)}</select></div>
          <div class="field"><label for="s-lunch">Lunch period</label><select id="s-lunch" name="lunchSlot">${options(grid.slots, c.lunchSlot ?? grid.slots.find((s) => s.start === '12:30')?.slot_id ?? grid.slots[Math.min(4, grid.slots.length - 1)]?.slot_id, slotId, (s) => `${s.start}–${s.end}`)}</select></div></div>
        ${check('protectLunch', 'Try to keep the lunch period free', c.protectLunch)}</section>
      <section class="panel"><h2>Priorities</h2><p class="muted">How hard the engine tries for each wish. Mandatory rules are never affected.</p>
        <div class="seg" role="group" aria-label="Preset">${Object.entries(PRIORITY_PRESETS).map(([key, p]) => `<button type="button" data-preset="${key}" class="${preset === key ? 'is-active' : ''}">${esc(p.label)}</button>`).join('')}</div>
        <details ${preset === 'custom' ? 'open' : ''}><summary>Advanced: individual wishes</summary><div class="priority-list">${PRIORITY_ITEMS.map((item) => {
    const value = priorityValue(c.priorities, item.key);
    const levels = PRIORITY_LEVELS.some(([v]) => v === value) ? PRIORITY_LEVELS : [...PRIORITY_LEVELS, [value, `×${value}`]];
    return `<div class="priority"><label for="p-${item.key}">${esc(item.label)}</label><select id="p-${item.key}" data-priority="${item.key}">${options(levels, value, (x) => x[0], (x) => x[1])}</select></div>`;
  }).join('')}</div></details></section>
      <section class="panel"><h2>Quality targets</h2><p class="muted">The quality report rates results against these.</p>
        <div class="field-grid three">${num('t-fiveDay', 'Sections above preferred days, at most (%)', c.targets.fiveDay, 0, 100)}${num('t-longGaps', 'Section days with a long gap, at most', c.targets.longGaps, 0, 999)}${num('t-lateShort', 'Short days starting late, at most (%)', c.targets.lateShort, 0, 100)}
          ${num('t-wishes', 'Classes against a teacher wish, at most (%)', c.targets.wishes, 0, 100)}${num('t-idle', 'Idle periods per teacher, at most', c.targets.idle, 0, 20)}${num('t-lastPeriod', 'Theory classes in the last period, at most', c.targets.lastPeriod, 0, 999)}</div></section>
      <section class="panel"><h2>Generation</h2><div class="field-grid">${num('quickSec', 'Quick: seconds', state.settings.quickSec, 5, 300)}${num('thoroughSec', 'Thorough: seconds', state.settings.thoroughSec, 10, 300)}</div>
        <details><summary>Advanced</summary>${num('seed', 'Random seed (same seed and data give a similar search)', state.settings.seed, 0, 999999999)}</details></section>
      <div class="form-error" id="formError" role="alert"></div>
      <button class="btn btn-primary" type="submit">Save settings</button>
    </form>`;

  const form = $('#settingsForm', root);
  const slotsFromForm = () => {
    const start = form.elements.start.value;
    const count = Number(form.elements.count.value);
    // Unusual period times from an imported dataset are kept unless changed here.
    return start === grid.slots[0]?.start && count === grid.slots.length ? grid.slots : buildSlots(start, count);
  };
  on(root, 'change', '[name="start"], [name="count"]', () => {
    try {
      const chosen = new Set($$('input[name="lab"]:checked', form).map((x) => Number(x.value)));
      $('#labWindows', form).innerHTML = labBoxes(slotsFromForm(), chosen);
    } catch (error) { formError(error.message); }
  });
  on(root, 'click', '[data-preset]', (button) => {
    $$('[data-preset]', root).forEach((b) => b.classList.toggle('is-active', b === button));
    const values = PRIORITY_PRESETS[button.dataset.preset].values;
    $$('[data-priority]', root).forEach((s) => { s.value = String(values[s.dataset.priority] ?? 1); });
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const f = new FormData(form);
    try {
      const bad = $$('input[type="number"]', form).find((x) => !x.checkValidity() || x.value === '');
      if (bad) { bad.focus(); throw new Error(`Check the value of “${bad.closest('.field').querySelector('label').textContent}”.`); }
      const value = (name) => Number(f.get(name));
      const days = f.getAll('day').map(String);
      if (!days.length) throw new Error('Choose at least one teaching day.');
      if (value('minDaysPerSection') > value('maxDaysPerSection')) throw new Error('The minimum teaching days cannot exceed the maximum.');
      if (value('maxDaysPerSection') > days.length) throw new Error('The maximum teaching days cannot exceed the working days.');
      const slots = slotsFromForm();
      const labWindows = f.getAll('lab').map(Number).map((i) => [0, 1, 2].map((k) => slotId(slots[i + k])));
      if (!labWindows.length && data.assignments.some((a) => data.courses.find((x) => x.id === a.courseId)?.type === 'lab')) throw new Error('Choose at least one lab start time.');
      const weekChanged = JSON.stringify([days, slots]) !== JSON.stringify([grid.days, grid.slots]);
      if (weekChanged && !await confirmDialog({ title: 'Change the working week?', message: 'Availability for removed days or periods is dropped, and classes there will need new times. You can undo this.', confirmLabel: 'Change week', kind: 'primary' })) return;
      const priorities = Object.fromEntries($$('[data-priority]', form).map((s) => [s.dataset.priority, Number(s.value)]).filter(([, v]) => v !== 1));
      updateSettings({ quickSec: value('quickSec'), thoroughSec: value('thoroughSec'), seed: value('seed') });
      const changed = commit('Change settings', () => {
        const next = ds();
        Object.assign(next.meta, { institution: String(f.get('institution')).trim(), term: String(f.get('term')).trim() });
        next.meta.name = [next.meta.institution, next.meta.term].filter(Boolean).join(' — ');
        Object.assign(next.constraints, {
          maxDailyHours: value('maxDailyHours'), maxTeacherDailyHours: value('maxTeacherDailyHours'),
          maxDaysPerSection: value('maxDaysPerSection'), minDaysPerSection: value('minDaysPerSection'), gapTarget: value('gapTarget'),
          shortDayHours: value('shortDayHours'), earlyStartSlot: value('earlyStartSlot'), lunchSlot: value('lunchSlot'),
          hardDailyCap: f.has('hardDailyCap'), hardWeeklyCap: f.has('hardWeeklyCap'), hardCourseSpread: f.has('hardCourseSpread'),
          hardFourDay: f.has('hardFourDay'), hardGapCap: f.has('hardGapCap'), allowLastSlotTheory: f.has('allowLastSlotTheory'),
          protectLunch: f.has('protectLunch'), priorities,
          targets: Object.fromEntries(Object.keys(next.constraints.targets).map((key) => [key, value(`t-${key}`)])),
        });
        applyWeek(next, { days: WEEK.filter((d) => days.includes(d)).concat(days.filter((d) => !WEEK.includes(d))), slots: structuredClone(slots), labWindows, blocked: next.timeGrid.blocked });
      });
      toast('Settings saved', 'success');
      if (!changed) rerender();
    } catch (error) { formError(error.message); }
  });
}
