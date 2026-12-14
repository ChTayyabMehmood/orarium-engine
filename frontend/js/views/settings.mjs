/* Basic department settings. */
import { slotId } from '../model.mjs';
import { ds, state, commit, updateSettings, solverMode, solverSettingsFrom, SOLVER_MODES } from '../store.mjs';
import { api } from '../api.mjs';
import { PRIORITY_ITEMS, PRIORITY_LEVELS, PRIORITY_PRESETS, priorityValue, activePreset } from '../priorities.mjs';
import { $, $$, esc, attr, icon, on, options, pageHeader, confirmDialog, toast, formError } from '../ui.mjs';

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
    for (const holder of [t.typeUnavailable, t.soft?.typeAvoid, t.soft?.typePrefer]) {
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
  const labStarts = new Set((grid.labWindows || []).map((w) => grid.slots.findIndex((slot) => slotId(slot) === w[0])));
  const labBoxes = (slots, chosen) => slots.slice(0, Math.max(0, slots.length - 2)).map((s, i) => `<label class="check"><input type="checkbox" name="lab" value="${i}" ${chosen.has(i) ? 'checked' : ''} /> ${esc(s.start)}–${esc(slots[i + 2].end)}</label>`).join('');

  const preset = activePreset(c.priorities);
  root.innerHTML = `${pageHeader({ title: 'Settings', body: 'Set up your department details and basic timetable rules.', actions: '<button class="btn btn-primary" type="submit" form="settingsForm">Save settings</button>' })}
    <form id="settingsForm" class="settings" novalidate>
      <section class="panel">
        <h2>Department</h2>
        <div class="field-grid">
          <div class="field"><label for="s-institution">Department name</label><input id="s-institution" name="institution" value="${attr(data.meta.institution)}" placeholder="e.g. Computer Science" /></div>
          <div class="field"><label for="s-term">Semester / term</label><input id="s-term" name="term" value="${attr(data.meta.term)}" placeholder="e.g. Fall 2026" /></div>
        </div>
      </section>

      <section class="panel" id="solverSection">
        <h2>Scheduling Engine</h2>
        <p class="muted">Choose which engines may run. Every result is checked by the same independent verifier.</p>
        ${check('cpsatEnabled', 'Enable Google CP-SAT', state.settings.cpsatEnabled !== false, 'Exact constraint optimizer. Needs the optional OR-Tools extra.')}
        ${check('customEnabled', 'Enable Orarium Custom Engine', state.settings.customEnabled !== false, 'Greedy construction, Tabu, LNS, simulated annealing and Kempe chains. Works without OR-Tools.')}
        <div class="alert" id="solverSummary" role="status" aria-live="polite">
          <b>Active mode: <span id="solverModeName">${esc(SOLVER_MODES[solverMode(state.settings) || 'hybrid'].label)}</span></b>
          <p id="solverModeHelp"></p>
          <p>OR-Tools CP-SAT: <span id="ortoolsState">Checking…</span></p>
        </div>
        <div class="field-grid">
          <div class="field"><label for="s-engineProfile">Resource profile</label><select id="s-engineProfile" name="engineProfile">
            <option value="local" ${state.settings.profile !== 'cloud' ? 'selected' : ''}>Local — full hybrid, configurable</option>
            <option value="cloud" ${state.settings.profile === 'cloud' ? 'selected' : ''}>Cloud — 1 worker, strict budget</option>
          </select></div>
          <div class="field"><label for="s-engineWorkers">CP-SAT workers (0 = automatic)</label><input id="s-engineWorkers" name="engineWorkers" type="number" min="0" max="64" value="${attr(state.settings.workers ?? 0)}" /></div>
          ${num('timeBudgetSec', 'Time budget cap (seconds)', state.settings.timeBudgetSec ?? 120, 5, 300)}
        </div>
        <p class="muted" id="profileHelp"></p>
      </section>

      <section class="panel">
        <h2>Working week</h2>
        <div class="field"><label>Teaching days</label><div class="check-grid">${WEEK.map((d) => `<label class="check"><input type="checkbox" name="day" value="${d}" ${grid.days.includes(d) ? 'checked' : ''} /> ${d}</label>`).join('')}</div></div>
        <div class="field-grid">
          <div class="field"><label for="s-start">First class starts</label><input id="s-start" name="start" type="time" value="${attr(grid.slots[0]?.start || '08:30')}" required /></div>
          ${num('count', 'Periods per day (1 hour each)', grid.slots.length, 3, 14)}
        </div>
        <div class="field"><label>Allowed lab start times (3-hour labs)</label><div class="check-grid" id="labWindows">${labBoxes(grid.slots, labStarts)}</div></div>
        <div class="toolbar"><a class="btn btn-ghost" href="#/availability/department">${icon('calendar-check')} Edit protected periods</a></div>
      </section>

      <section class="panel">
        <h2>Basic rules</h2>
        <p class="muted">These rules are used when generating the timetable.</p>
        <div class="field-grid">
          ${num('maxDailyHours', 'Max class hours per section in a day', c.maxDailyHours, 3, 14)}
          ${num('maxTeacherDailyHours', 'Max teaching hours per teacher in a day', c.maxTeacherDailyHours, 1, 14)}
          ${num('maxDaysPerSection', 'Preferred max teaching days per section', c.maxDaysPerSection, 1, 7)}
        </div>
        ${check('hardDailyCap', "Enforce teachers' daily hour limit", c.hardDailyCap)}
        ${check('hardWeeklyCap', "Enforce teachers' weekly hour limit", c.hardWeeklyCap)}
        ${check('allowLastSlotTheory', 'Allow theory classes in the last period', c.allowLastSlotTheory)}
        ${check('protectLunch', 'Try to keep lunch period free', c.protectLunch)}
        <div class="field-grid" style="margin-top:12px">
          <div class="field"><label for="s-lunch">Lunch period</label><select id="s-lunch" name="lunchSlot">${options(grid.slots, c.lunchSlot ?? grid.slots.find((s) => s.start === '12:30')?.slot_id ?? grid.slots[Math.min(4, grid.slots.length - 1)]?.slot_id, slotId, (s) => `${s.start}–${s.end}`)}</select></div>
        </div>
      </section>

      <details class="panel settings-advanced"><summary><b>Advanced scheduling settings</b></summary>
        <div class="settings-advanced-content">
        <section class="panel"><h2>Additional scheduling rules</h2>
          <div class="field-grid three">${num('minDaysPerSection', 'Preferred minimum teaching days', c.minDaysPerSection, 1, 7)}
          ${num('gapTarget', 'Acceptable gap (periods)', c.gapTarget, 0, 6)}
          ${num('studentGapTarget', 'Target student gaps per section each week', c.studentGapTarget, 0, 30)}
          ${num('shortDayHours', 'A short day has at most this many hours', c.shortDayHours, 1, 10)}
          <div class="field"><label for="s-early">A short day should start by</label><select id="s-early" name="earlyStartSlot">${options(grid.slots, c.earlyStartSlot, slotId, (s) => s.start)}</select></div></div>
          ${check('hardCourseSpread', 'Weekly classes of one course on different days', c.hardCourseSpread)}
          ${check('hardFourDay', 'Enforce the maximum teaching days', c.hardFourDay)}
          ${check('hardGapCap', 'Enforce the maximum gap', c.hardGapCap)}</section>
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
        </div>
      </details>

      <div class="form-error" id="formError" role="alert"></div>
      <button class="btn btn-primary" type="submit">Save settings</button>
    </form>

    <section class="panel">
      <h2>Saved versions and backups</h2>
      <p class="muted">Open an earlier timetable, download a backup, or import a backup file.</p>
      <div class="toolbar"><a class="btn btn-ghost" href="#/history">${icon('clock-counter-clockwise')} Open history</a></div>
    </section>`;

  const form = $('#settingsForm', root);
  const slotsFromForm = () => {
    const start = form.elements.start.value;
    const count = Number(form.elements.count.value);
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

  /* Scheduling engine controls: two toggles, live mode summary, profile rules. */
  const engine = { ortools: null };
  const cpsatBox = form.elements.cpsatEnabled;
  const customBox = form.elements.customEnabled;
  const profileSelect = form.elements.engineProfile;
  const workersInput = form.elements.engineWorkers;
  const summary = $('#solverSummary', root);
  const modeName = $('#solverModeName', root);
  const modeHelp = $('#solverModeHelp', root);
  const ortoolsState = $('#ortoolsState', root);
  const profileHelp = $('#profileHelp', root);
  const modeDescriptions = {
    hybrid: 'CP-SAT finds and optimizes a complete timetable, then the custom engine improves it within the remaining budget. The best verified result is kept.',
    cpsat: 'Only CP-SAT runs. No custom search or polishing is used; a proven optimal result is reported as optimal.',
    custom: 'Only the Orarium custom engine runs. This mode works without OR-Tools.',
  };
  const syncEngineUi = () => {
    const mode = solverMode({ cpsatEnabled: cpsatBox.checked, customEnabled: customBox.checked });
    const profile = profileSelect.value;
    if (profile === 'cloud') {
      if (workersInput.dataset.forced !== '1') workersInput.dataset.previous = workersInput.value;
      workersInput.value = '1';
      workersInput.disabled = true;
    } else {
      workersInput.disabled = false;
      if (workersInput.dataset.forced === '1') workersInput.value = workersInput.dataset.previous || '0';
    }
    workersInput.dataset.forced = profile === 'cloud' ? '1' : '0';
    if (!mode) {
      summary.className = 'alert is-bad';
      modeName.textContent = 'Invalid selection';
      modeHelp.textContent = 'Enable at least one scheduling engine. Both engines cannot be switched off at the same time.';
    } else {
      summary.className = engine.ortools === false ? 'alert is-warn' : 'alert';
      modeName.textContent = SOLVER_MODES[mode].label;
      modeHelp.textContent = modeDescriptions[mode];
    }
    profileHelp.textContent = profile === 'cloud'
      ? 'Cloud profile: one CP-SAT worker, a strict time budget, and no speculative custom polishing after CP-SAT.'
      : 'Local profile: configurable workers and a configurable time budget, with full hybrid optimization.';
  };
  [cpsatBox, customBox].forEach((box) => box.addEventListener('change', syncEngineUi));
  profileSelect.addEventListener('change', syncEngineUi);
  workersInput.addEventListener('input', syncEngineUi);
  syncEngineUi();

  api('/api/health', undefined, { timeoutMs: 4000 }).then((health) => {
    if (!form.isConnected) return;
    engine.ortools = Boolean(health.ortools);
    const remote = health.settings;
    if (engine.ortools) {
      ortoolsState.textContent = 'Available';
    } else {
      ortoolsState.textContent = 'Not installed — CP-SAT is unavailable';
      cpsatBox.checked = false;
      cpsatBox.disabled = true;
      customBox.checked = true;
      const label = cpsatBox.closest('label');
      if (label) label.title = 'Install the optional solver extra to enable CP-SAT.';
    }
    if (remote && typeof remote.cpsatEnabled === 'boolean') {
      cpsatBox.checked = Boolean(remote.cpsatEnabled) && engine.ortools;
      customBox.checked = Boolean(remote.customEnabled) || !engine.ortools;
      if (remote.profile === 'cloud' || remote.profile === 'local') profileSelect.value = remote.profile;
      if (remote.workers != null && profileSelect.value !== 'cloud') workersInput.value = String(remote.workers);
      if (remote.timeBudgetSec != null && form.elements.timeBudgetSec) {
        form.elements.timeBudgetSec.value = String(remote.timeBudgetSec);
      }
    }
    syncEngineUi();
  }).catch(() => {
    if (!form.isConnected) return;
    ortoolsState.textContent = 'Solver service unavailable';
    summary.className = 'alert is-warn';
  });

  const solverSettingsPayload = () => {
    const payload = {
      cpsatEnabled: cpsatBox.checked,
      customEnabled: customBox.checked,
      profile: profileSelect.value,
      workers: profileSelect.value === 'cloud' ? 1
        : Math.max(0, Math.floor(Number(form.elements.engineWorkers.value) || 0)),
      timeBudgetSec: Number(form.elements.timeBudgetSec.value) || 120,
      seed: Number(state.settings.seed),
    };
    payload.mode = solverMode(payload);
    return payload;
  };
  /* The server keeps the selection too, so a browser clear or restart keeps
   * the same engine. A rejected selection never reaches localStorage. */
  const saveSolverSettings = async () => {
    const payload = solverSettingsPayload();
    try {
      const saved = await api('/api/settings', { settings: payload });
      return { ...payload, ...solverSettingsFrom(saved) };
    } catch (error) {
      throw new Error(error.message || 'The scheduling engine settings could not be saved.');
    }
  };

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const f = new FormData(form);
    try {
      const bad = $$('input[type="number"]', form).find((x) => !x.checkValidity() || x.value === '');
      if (bad) { bad.focus(); throw new Error(`Check the value of “${bad.closest('.field').querySelector('label').textContent}”.`); }
      const value = (name) => Number(f.get(name));
      const engineModeChosen = solverMode({ cpsatEnabled: cpsatBox.checked, customEnabled: customBox.checked });
      if (!engineModeChosen) throw new Error('Enable at least one scheduling engine (Google CP-SAT, the Orarium custom engine, or both).');
      if (engineModeChosen !== 'custom' && engine.ortools === false) throw new Error('Google CP-SAT needs OR-Tools, which is not installed. Enable the Orarium custom engine or install the solver extra.');
      const days = f.getAll('day').map(String);
      if (!days.length) throw new Error('Choose at least one teaching day.');
      const maxDays = Math.min(value('maxDaysPerSection'), days.length);
      if (value('minDaysPerSection') > maxDays) throw new Error('The minimum teaching days cannot exceed the maximum.');
      const slots = slotsFromForm();
      const labWindows = f.getAll('lab').map(Number).map((i) => [0, 1, 2].map((k) => slotId(slots[i + k])));
      if (!labWindows.length && data.assignments.some((a) => data.courses.find((x) => x.id === a.courseId)?.type === 'lab')) throw new Error('Choose at least one lab start time.');
      const weekChanged = JSON.stringify([days, slots]) !== JSON.stringify([grid.days, grid.slots]);
      if (weekChanged && !await confirmDialog({ title: 'Change the working week?', message: 'Availability for removed days or periods will be removed. You can undo this.', confirmLabel: 'Change week', kind: 'primary' })) return;
      const priorities = Object.fromEntries($$('[data-priority]', form).map((s) => [s.dataset.priority, Number(s.value)]).filter(([, v]) => v !== 1));
      const chosenSlot = (name) => slots.some((slot) => slotId(slot) === value(name)) ? value(name) : slotId(slots.at(-1));
      const savedSolver = await saveSolverSettings();
      const changed = commit('Change settings', () => {
        const next = ds();
        Object.assign(next.meta, { institution: String(f.get('institution')).trim(), term: String(f.get('term')).trim() });
        next.meta.name = [next.meta.institution, next.meta.term].filter(Boolean).join(' — ');
        Object.assign(next.constraints, {
          maxDailyHours: value('maxDailyHours'),
          maxTeacherDailyHours: value('maxTeacherDailyHours'),
          maxDaysPerSection: maxDays,
          minDaysPerSection: value('minDaysPerSection'),
          gapTarget: value('gapTarget'),
          studentGapTarget: value('studentGapTarget'),
          shortDayHours: value('shortDayHours'),
          earlyStartSlot: chosenSlot('earlyStartSlot'),
          hardDailyCap: f.has('hardDailyCap'),
          hardWeeklyCap: f.has('hardWeeklyCap'),
          allowLastSlotTheory: f.has('allowLastSlotTheory'),
          protectLunch: f.has('protectLunch'),
          lunchSlot: chosenSlot('lunchSlot'),
          hardCourseSpread: f.has('hardCourseSpread'),
          hardFourDay: f.has('hardFourDay'),
          hardGapCap: f.has('hardGapCap'),
          priorities,
          targets: Object.fromEntries(Object.keys(next.constraints.targets).map((key) => [key, value(`t-${key}`)])),
        });
        applyWeek(next, { days: WEEK.filter((d) => days.includes(d)).concat(days.filter((d) => !WEEK.includes(d))), slots: structuredClone(slots), labWindows, blocked: next.timeGrid.blocked });
      });
      updateSettings({ quickSec: value('quickSec'), thoroughSec: value('thoroughSec'),
                       seed: value('seed'), ...solverSettingsFrom(savedSolver) });
      toast('Settings saved', 'success');
      if (!changed) rerender();
    } catch (error) { formError(error.message); }
  });

}
