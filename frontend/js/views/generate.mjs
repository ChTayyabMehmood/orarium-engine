/* The one generation panel: problems, priorities, time, Generate. */
import { ds, state, timetable, commit, updateSettings } from '../store.mjs';
import { preflight, solve, setSessions, timeLimit } from '../engine.mjs';
import { PRIORITY_PRESETS, activePreset } from '../priorities.mjs';
import { qualityReport } from '../quality.mjs';
import { $, esc, icon, plural, openModal, closeOverlay, toast } from '../ui.mjs';
import { dataIssues, issueList, readable, failureText } from './common.mjs';
import { safetyCopy } from './history.mjs';

const compact = (sessions) => qualityReport(ds(), sessions);

function engineIssues(result) {
  return result.issues.map((i) => ({ level: 'error', title: readable(i.message),
    href: /teacher|TEACHER/.test(`${i.code} ${i.message}`) ? '#/availability/teachers' : /room|lab/i.test(i.message) ? '#/data/rooms' : '#/data/allocations' }));
}

function comparisonHTML(options) {
  return `<h3>Choose a timetable</h3><table class="table"><thead><tr><th>Question</th>${options.map((_, i) => `<th>Option ${i + 1}</th>`).join('')}</tr></thead>
    <tbody>${compact(options[0]).map((line, row) => `<tr><td>${esc(line.question)}</td>${options.map((o) => { const x = compact(o)[row]; return `<td><span class="chip is-${x.rating === 'good' ? 'good' : x.rating === 'fair' ? 'warn' : 'bad'}">${esc(x.value)}${['fiveDay', 'lateShort', 'wishes'].includes(x.key) ? '%' : ''}</span></td>`; }).join('')}</tr>`).join('')}
    <tr><td></td>${options.map((_, i) => `<td><button type="button" class="btn btn-primary btn-sm" data-use="${i}">Use option ${i + 1}</button></td>`).join('')}</tr></tbody></table>
    <p class="muted">Lower numbers are better.</p>`;
}

export function openGenerate() {
  const { errors, warnings } = dataIssues();
  const locked = () => { const t = timetable(); return t.sessions.filter((s) => t.locked.has(s.id)); };
  const preset = activePreset(ds().constraints.priorities);
  let running = false, clock = null;
  openModal({
    title: state.schedule ? 'Generate a new timetable' : 'Generate timetable', wide: true,
    body: `<div class="form">
      <div id="genChecks">${errors.length ? issueList(errors, 8) : '<p class="muted" role="status">Checking whether a timetable is possible…</p>'}</div>
      ${warnings.length ? `<details><summary>${plural(warnings.length, 'warning')}</summary>${issueList(warnings, 20)}</details>` : ''}
      <details><summary><b>Scheduling priorities</b></summary><fieldset class="field"><legend class="sr-only">Priority</legend><div class="choices">${Object.entries(PRIORITY_PRESETS).map(([key, p]) => `<label class="choice"><input type="radio" name="preset" value="${key}" ${preset === key ? 'checked' : ''} /> <b>${esc(p.label)}</b><small>${esc(p.hint)}</small></label>`).join('')}
        ${preset === 'custom' ? '<label class="choice"><input type="radio" name="preset" value="custom" checked /> <b>Your own</b><small>The weights set in Settings.</small></label>' : ''}</div></fieldset></details>
      <fieldset class="field"><legend>Generation mode</legend><div class="choices">
        <label class="choice"><input type="radio" name="speed" value="first" ${state.settings.speed === 'first' ? 'checked' : ''} /> <b>First valid</b><small>Stop as soon as a complete week passes verification. Limit ${state.settings.quickSec} seconds.</small></label>
        <label class="choice"><input type="radio" name="speed" value="quick" ${!['first', 'thorough'].includes(state.settings.speed) ? 'checked' : ''} /> <b>Quick</b><small>Search and improve within about ${state.settings.quickSec} seconds.</small></label>
        <label class="choice"><input type="radio" name="speed" value="thorough" ${state.settings.speed === 'thorough' ? 'checked' : ''} /> <b>Thorough</b><small>About ${state.settings.thoroughSec} seconds, usually better</small></label></div></fieldset>
      ${locked().length ? `<label class="check"><input type="checkbox" id="keepLocks" checked /> Keep the ${plural(locked().length, 'locked class', 'locked classes')} in place</label>` : ''}
      <details><summary>More options</summary><label class="check"><input type="checkbox" id="threeOptions" /> Generate 3 options for comparison</label></details>
      <div id="genOutput" aria-live="polite"></div></div>`,
    footer: `<button class="btn btn-ghost" data-close-overlay>Close</button><button class="btn btn-primary" data-run ${errors.length ? 'disabled' : ''}>${icon('magic-wand')} Generate</button>`,
    onClose: () => clearInterval(clock),
    onMount: (panel) => {
      const run = panel.querySelector('[data-run]');
      const checks = $('#genChecks', panel);
      const output = $('#genOutput', panel);
      if (!errors.length) {
        preflight(ds()).then((result) => {
          if (!panel.isConnected || !checks.isConnected) return;
          if (result.issues.length) {
            checks.innerHTML = `<div class="alert is-bad"><b>No timetable can satisfy the mandatory rules yet.</b></div>${issueList(engineIssues(result), 8)}`;
            run.disabled = true;
          } else checks.innerHTML = `<p>${icon('check-circle')} The checks found no reason why a timetable would be impossible.</p>`;
        }).catch((error) => { if (checks.isConnected) checks.innerHTML = `<div class="alert is-bad">${esc(failureText(error))}</div>`; });
      }
      panel.querySelectorAll('a[href^="#/"]').forEach((a) => a.addEventListener('click', closeOverlay));
      checks.addEventListener('click', (e) => { if (e.target.closest('a')) closeOverlay(); });

      const accept = async (sessions, keep) => {
        await safetyCopy('generate');
        setSessions('Generate timetable', sessions, { locked: keep.map((s) => s.id), generated: true });
        closeOverlay();
        location.hash = '#/timetable';
        toast('Timetable generated', 'success', 'It passed every mandatory rule.');
      };

      run.addEventListener('click', async () => {
        if (running) return;
        running = true; run.disabled = true;
        const chosen = panel.querySelector('input[name="preset"]:checked')?.value;
        const speed = panel.querySelector('input[name="speed"]:checked').value;
        updateSettings({ speed });
        if (chosen && chosen !== 'custom') commit('Change priority', () => { ds().constraints.priorities = { ...PRIORITY_PRESETS[chosen].values }; });
        const keep = $('#keepLocks', panel)?.checked ? locked() : [];
        const count = $('#threeOptions', panel).checked ? 3 : 1;
        const dataset = structuredClone(ds());
        const mark = JSON.stringify([dataset, state.schedule]);
        const found = [];
        let attempt = 1;
        const started = Date.now();
        const tick = () => {
          output.innerHTML = `<div class="progress"><span class="spinner" aria-hidden="true"></span><b>Working${count > 1 ? ` on option ${attempt} of ${count}` : ''}…</b> ${Math.round((Date.now() - started) / 1000)} s (limit about ${timeLimit() * count} s)</div>`;
        };
        tick(); clock = setInterval(tick, 1000);
        try {
          for (; attempt <= count; attempt++) {
            found.push(await solve(dataset, { locked: keep, seed: Number(state.settings.seed) + (attempt - 1) * 101, firstValid: speed === 'first' }));
            if (!panel.isConnected) return;
          }
          if (JSON.stringify([ds(), state.schedule]) !== mark) throw new Error('The data changed while working. Generate again.');
          if (count === 1) { await accept(found[0], keep); return; }
          output.innerHTML = comparisonHTML(found);
          output.querySelectorAll('[data-use]').forEach((b) => b.addEventListener('click', () => accept(found[Number(b.dataset.use)], keep)));
        } catch (error) {
          if (found.length) {
            output.innerHTML = `<div class="alert is-warn">${esc(failureText(error))}</div>${comparisonHTML(found)}`;
            output.querySelectorAll('[data-use]').forEach((b) => b.addEventListener('click', () => accept(found[Number(b.dataset.use)], keep)));
          } else {
            const list = (error.issues || []).filter((i) => i.message).slice(0, 8).map((i) => ({ level: 'error', title: readable(i.message) }));
            output.innerHTML = `<div class="alert is-bad" role="alert"><b>${esc(failureText(error))}</b><p>Your current timetable was not changed.</p></div>${list.length ? issueList(list) : ''}`;
          }
        } finally {
          clearInterval(clock); running = false; run.disabled = false;
        }
      });
    },
  });
}
