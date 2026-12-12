/* The one generation panel: problems, priorities, time, Generate. */
import { ds, state, timetable, updateSettings } from '../store.mjs';
import { preflight, solve, setSessions, engineMode } from '../engine.mjs';
import { PRIORITY_PRESETS, activePreset } from '../priorities.mjs';
import { qualityReport } from '../quality.mjs';
import { $, esc, icon, plural, openModal, closeOverlay, confirmDialog, toast } from '../ui.mjs';
import { dataIssues, issueList, readable, failureText, diagnosticList } from './common.mjs';
import { safetyCopy } from './history.mjs';

function draftHTML(result) {
  const coverage = result.coverage || {};
  const unresolved = result.unresolved || [];
  const lines = diagnosticList(unresolved, 6);
  return `<div class="alert is-warn" role="status"><b>An incomplete timetable was found.</b>
    <p>${esc(String(coverage.placed_blocks ?? ''))} of ${esc(String(coverage.total_blocks ?? ''))} teaching blocks were placed${coverage.optimal ? ' (the best possible coverage was proven)' : ''}${result.provenInfeasible ? '. A complete timetable is proven impossible for this data' : ''}.
    The placed classes break no rule, but the week is not complete and cannot be published until the remaining classes are placed.</p>
    ${lines ? `<div class="draft-evidence">${lines}</div>` : ''}
    ${unresolved.length > 6 ? `<p class="muted">…and ${unresolved.length - 6} more. After loading the draft, open the Problems tab to inspect every unresolved class and try a targeted repair.</p>` : ''}
    <button type="button" class="btn btn-primary btn-sm" data-use-draft>Use as draft</button></div>`;
}

function engineIssues(result) {
  return result.issues.map((i) => ({ level: 'error', title: readable(i.message),
    href: /teacher|TEACHER/.test(`${i.code} ${i.message}`) ? '#/availability/teachers' : /room|lab/i.test(i.message) ? '#/data/rooms' : '#/data/allocations' }));
}

function comparisonHTML(options, data = ds()) {
  const compact = (sessions) => qualityReport(data, sessions);
  return `<h3>Choose a timetable</h3><table class="table"><thead><tr><th>Question</th>${options.map((_, i) => `<th>Option ${i + 1}</th>`).join('')}</tr></thead>
    <tbody>${compact(options[0]).map((line, row) => `<tr><td>${esc(line.question)}</td>${options.map((o) => { const x = compact(o)[row]; return `<td><span class="chip is-${x.rating === 'good' ? 'good' : x.rating === 'fair' ? 'warn' : 'bad'}">${esc(x.value)}${['fiveDay', 'lateShort', 'wishes'].includes(x.key) ? '%' : ''}</span></td>`; }).join('')}</tr>`).join('')}
    <tr><td></td>${options.map((_, i) => `<td><button type="button" class="btn btn-primary btn-sm" data-use="${i}">Use option ${i + 1}</button></td>`).join('')}</tr></tbody></table>
    <p class="muted">Lower numbers are better.</p>`;
}

export function openGenerate() {
  const { errors, warnings } = dataIssues();
  const locked = () => { const t = timetable(); return t.sessions.filter((s) => t.locked.has(s.id)); };
  const visiting = () => {
    const ids = new Set(ds().teachers.filter((t) => t.role === 'visiting').map((t) => t.id));
    return timetable().sessions.filter((s) => ids.has(s.teacherId));
  };
  const preset = activePreset(ds().constraints.priorities);
  let running = false, clock = null;
  openModal({
    title: state.schedule ? 'Generate a new timetable' : 'Generate timetable', wide: true,
    body: `<div class="form">
      <div id="genChecks">${errors.length ? issueList(errors, 8) : '<p class="muted" role="status">Checking whether a timetable is possible…</p>'}</div>
      <p class="muted" id="genEngine" role="status"></p>
      ${warnings.length ? `<details><summary>${plural(warnings.length, 'warning')}</summary>${issueList(warnings, 20)}</details>` : ''}
      <details><summary><b>Scheduling priorities</b></summary><fieldset class="field"><legend class="sr-only">Priority</legend><div class="choices">${Object.entries(PRIORITY_PRESETS).map(([key, p]) => `<label class="choice"><input type="radio" name="preset" value="${key}" ${preset === key ? 'checked' : ''} /> <b>${esc(p.label)}</b><small>${esc(p.hint)}</small></label>`).join('')}
        ${preset === 'custom' ? '<label class="choice"><input type="radio" name="preset" value="custom" checked /> <b>Your own</b><small>The weights set in Settings.</small></label>' : ''}</div></fieldset></details>
      <fieldset class="field"><legend>Generation mode</legend><div class="choices">
        <label class="choice"><input type="radio" name="speed" value="first" ${state.settings.speed === 'first' ? 'checked' : ''} /> <b>First valid</b><small>Stop as soon as a complete week passes verification. Limit ${state.settings.quickSec} seconds.</small></label>
        <label class="choice"><input type="radio" name="speed" value="quick" ${!['first', 'thorough'].includes(state.settings.speed) ? 'checked' : ''} /> <b>Quick</b><small>Search and improve within about ${state.settings.quickSec} seconds.</small></label>
        <label class="choice"><input type="radio" name="speed" value="thorough" ${state.settings.speed === 'thorough' ? 'checked' : ''} /> <b>Thorough</b><small>About ${state.settings.thoroughSec} seconds, usually better</small></label></div></fieldset>
      ${locked().length ? `<label class="check"><input type="checkbox" id="keepLocks" checked /> Keep the ${plural(locked().length, 'locked class', 'locked classes')} in place</label>` : ''}
      ${visiting().length ? `<label class="check"><input type="checkbox" id="keepVisiting" checked /> Keep the ${plural(visiting().length, 'class', 'classes')} taught by visiting teachers in place</label>` : ''}
      <details><summary>More options</summary><label class="check"><input type="checkbox" id="threeOptions" /> Generate 3 options for comparison</label></details>
      <div id="genOutput" aria-live="polite"></div></div>`,
    footer: `<button class="btn btn-ghost" data-close-overlay>Close</button><button class="btn btn-primary" data-run ${errors.length ? 'disabled' : ''}>${icon('magic-wand')} Generate</button>`,
    onClose: () => clearInterval(clock),
    onMount: (panel) => {
      const run = panel.querySelector('[data-run]');
      const checks = $('#genChecks', panel);
      const output = $('#genOutput', panel);
      engineMode().then((mode) => {
        const line = $('#genEngine', panel);
        if (line?.isConnected) line.textContent = `Solver: ${mode}`;
      });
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

      const accept = async (sessions, keep, draft = null, pending = null) => {
        const current = timetable();
        if (draft?.partial && current.sessions.length && !current.missing.length
            && !await confirmDialog({ title: 'Replace your complete timetable?',
              message: 'The new timetable is an incomplete draft. Your current timetable is complete and verified. Replace it anyway? You can undo this.',
              confirmLabel: 'Use draft', kind: 'danger' })) return;
        await safetyCopy('generate');
        setSessions(draft?.partial ? 'Generate incomplete draft' : 'Generate timetable', sessions, {
          locked: keep.map((s) => s.id), generated: true,
          draft: draft?.partial ? { unresolved: draft.unresolved, coverage: draft.coverage,
            provenInfeasible: draft.provenInfeasible } : null,
          // The speed and priorities that shaped this timetable become the
          // saved settings only when the operator accepts the result.
          mutate: pending ? () => {
            if (pending.priorities) ds().constraints.priorities = pending.priorities;
            updateSettings({ speed: pending.speed });
          } : undefined,
        });
        closeOverlay();
        location.hash = '#/timetable';
        if (draft?.partial) toast('Incomplete draft loaded', 'info', 'Some classes are not placed. Fix them in the Problems tab; it cannot be published yet.');
        else toast('Timetable generated', 'success', 'It passed every mandatory rule.');
      };

      run.addEventListener('click', async () => {
        if (running) return;
        running = true; run.disabled = true;
        const chosen = panel.querySelector('input[name="preset"]:checked')?.value;
        const speed = panel.querySelector('input[name="speed"]:checked').value;
        const pending = {
          speed,
          priorities: chosen && chosen !== 'custom' ? { ...PRIORITY_PRESETS[chosen].values } : null,
        };
        const keepLocked = $('#keepLocks', panel)?.checked ? locked() : [];
        const keepVisiting = $('#keepVisiting', panel)?.checked ? visiting() : [];
        const keep = [...new Map([...keepLocked, ...keepVisiting]
          .map((s) => [s.id, s])).values()];
        const count = $('#threeOptions', panel).checked ? 3 : 1;
        // Preview and search with the chosen policy, but keep the saved dataset
        // untouched until the operator accepts a timetable.
        const dataset = structuredClone(ds());
        if (pending.priorities) dataset.constraints.priorities = pending.priorities;
        const seconds = Number(speed === 'thorough' ? state.settings.thoroughSec : state.settings.quickSec) || 30;
        const mark = JSON.stringify([ds(), state.schedule]);
        const found = [];
        let attempt = 1;
        const started = Date.now();
        const tick = () => {
          output.innerHTML = `<div class="progress"><span class="spinner" aria-hidden="true"></span><b>Working${count > 1 ? ` on option ${attempt} of ${count}` : ''}…</b> ${Math.round((Date.now() - started) / 1000)} s (limit about ${seconds * count} s)</div>`;
        };
        tick(); clock = setInterval(tick, 1000);
        try {
          for (; attempt <= count; attempt++) {
            found.push(await solve(dataset, { locked: keep, seed: Number(state.settings.seed) + (attempt - 1) * 101,
              firstValid: speed === 'first', seconds }));
            if (!panel.isConnected) return;
          }
          if (JSON.stringify([ds(), state.schedule]) !== mark) throw new Error('The data changed while working. Generate again.');
          if (count === 1) {
            const result = found[0];
            if (result.partial) {
              output.innerHTML = draftHTML(result);
              output.querySelector('[data-use-draft]').addEventListener('click', () => accept(result.sessions, keep, result, pending));
              return;
            }
            await accept(result.sessions, keep, null, pending);
            return;
          }
          output.innerHTML = comparisonHTML(found.map((f) => f.sessions), dataset);
          output.querySelectorAll('[data-use]').forEach((b) => b.addEventListener('click', () => {
            const result = found[Number(b.dataset.use)];
            accept(result.sessions, keep, result, pending);
          }));
        } catch (error) {
          if (found.length) {
            output.innerHTML = `<div class="alert is-warn">${esc(failureText(error))}</div>${comparisonHTML(found.map((f) => f.sessions), dataset)}`;
            output.querySelectorAll('[data-use]').forEach((b) => b.addEventListener('click', () => {
              const result = found[Number(b.dataset.use)];
              accept(result.sessions, keep, result, pending);
            }));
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
