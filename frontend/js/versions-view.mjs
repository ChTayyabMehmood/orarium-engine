/* Version history: semesters, comparison, restore, backup. */
import { state, ds, persist, normalizeDataset, scheduleViolations, datasetSignature } from './store.mjs';
import { api } from './api.mjs';
import { compareSnapshots, QUALITY_LABELS } from './quality.mjs';
import { $, esc, attr, openModal, closeOverlay, confirmDialog, downloadFile, toast } from './ui.mjs';

const snapshot = () => structuredClone({ dataset: ds(), schedule: state.schedule });
export const saveVersion = (name, kind = 'manual', value = snapshot()) => api('/api/versions', { name, kind, snapshot: value });
const defaultName = () => ds().meta.name || ds().meta.term || 'Timetable';

/* Keep a rolling server-side copy of saved work, so a cleared browser or a new
 * machine profile can recover it. Failures are reported once, never silently. */
export function createAutosave(delayMs = 2500) {
  let timer = null, last = '', warned = false;
  const run = async () => {
    const value = snapshot();
    const mark = JSON.stringify([datasetSignature(value.dataset), value.dataset.meta?.name, value.dataset.meta?.term,
      value.schedule?.generatedAt, value.schedule?.sessions, value.schedule?.lockedSessions]);
    if (mark === last) return;
    try {
      await saveVersion(`Auto · ${value.dataset.meta?.term || value.dataset.meta?.name || 'work'}`, 'auto', value);
      last = mark; warned = false;
    } catch (error) {
      if (!warned) toast('Automatic backup is unavailable', 'error', error.message);
      warned = true;
    }
  };
  return () => { clearTimeout(timer); timer = setTimeout(run, delayMs); };
}

export function restoreSnapshot(value) {
  if (!value?.dataset || !Array.isArray(value.dataset.assignments)) throw new Error('This version has no readable dataset.');
  const dataset = normalizeDataset(value.dataset);
  if (dataset.assignments.length !== value.dataset.assignments.length) throw new Error('Restoring would lose teaching allocations; nothing was changed.');
  state.dataset = dataset;
  state.schedule = value.schedule || null;
  if (state.schedule) state.schedule.violations = scheduleViolations();
  persist();
}

function comparisonHTML(result) {
  const names = { assignments: 'Assignments', teachers: 'Teachers', rooms: 'Rooms', courses: 'Courses', sections: 'Sections' };
  const data = Object.entries(result.data).map(([kind, c]) => {
    const parts = Object.entries(c).filter(([, ids]) => ids.length).map(([what, ids]) => `${ids.length} ${what} (${ids.slice(0, 4).join(', ')}${ids.length > 4 ? ', …' : ''})`);
    return parts.length ? `<li><b>${names[kind]}:</b> ${esc(parts.join(' · '))}</li>` : '';
  }).join('');
  const describe = (s) => `${s.day} P${Number(s.startSlot) + 1} · ${s.roomId || 'Online'}`;
  const moved = result.moved.slice(0, 40).map((m) => `<li>${esc(m.after.courseId)} · ${esc((m.after.sectionIds || []).join(', '))}: ${esc(describe(m.before))} → ${esc(describe(m.after))}</li>`).join('');
  const { before, after } = result.quality;
  return `<div class="compare-result">
    <p><b>${result.moved.length}</b> sessions moved · <b>${result.added.length}</b> added · <b>${result.removed.length}</b> removed${result.gridChanged ? ' · teaching hours changed' : ''}${result.rulesChanged ? ' · rules or priorities changed' : ''}</p>
    ${data ? `<ul>${data}</ul>` : '<p class="muted">No differences in entities or allocations.</p>'}
    <table class="data-table compare-table"><thead><tr><th>Quality measure (lower is better)</th><th>First</th><th>Second</th></tr></thead>
      <tbody>${Object.entries(QUALITY_LABELS).map(([key, label]) => `<tr><td>${esc(label)}</td><td>${before ? before[key] : '—'}</td><td>${after ? after[key] : '—'}</td></tr>`).join('')}</tbody></table>
    ${moved ? `<details><summary>Moved sessions</summary><ul>${moved}</ul></details>` : ''}
  </div>`;
}

export async function openVersionHistory(onChange) {
  let versions;
  try { ({ versions } = await api('/api/versions')); }
  catch (error) { toast('Version history unavailable', 'error', error.message); return; }
  const semesters = new Map();
  versions.forEach((v) => {
    const key = v.semester || 'No semester';
    if (!semesters.has(key)) semesters.set(key, []);
    semesters.get(key).push(v);
  });
  const options = versions.map((v) => `<option value="${v.id}">${esc(v.name)} · ${esc(v.created)}</option>`).join('');
  openModal({
    title: 'Versions and backup', kicker: 'History', wide: true,
    body: `<div class="form">
      <div class="field"><label for="versionName">Name for the current work</label><input id="versionName" value="${attr(defaultName())}" /></div>
      <div class="inline-actions"><button type="button" class="btn btn-primary btn-sm" data-save-version>Save current version</button>
        <button type="button" class="btn btn-ghost btn-sm" data-new-semester>Start new semester</button>
        <button type="button" class="btn btn-ghost btn-sm" data-download-backup>Download backup</button>
        <label class="btn btn-ghost btn-sm">Restore backup file<input type="file" accept=".json,application/json" data-upload-backup hidden /></label></div>
      <div class="field-grid"><div class="field"><label for="compareA">Compare first</label><select id="compareA">${options}</select></div>
        <div class="field"><label for="compareB">with second</label><select id="compareB"><option value="current">Current work</option>${options}</select></div></div>
      <button type="button" class="btn btn-ghost btn-sm" data-compare ${versions.length ? '' : 'disabled'}>Compare</button>
      <div id="compareOutput" aria-live="polite"></div>
      ${[...semesters.entries()].map(([semester, list]) => `<h3 class="version-semester">${esc(semester)}</h3><div class="panel-list">${list.map((v) => `<div class="panel-list-row"><div><b>${esc(v.name)}</b><small>${esc(v.created)} UTC · ${v.kind === 'auto' ? 'automatic' : 'saved'}</small></div><button type="button" class="btn btn-ghost btn-sm" data-restore-version="${v.id}">Restore</button></div>`).join('')}</div>`).join('') || '<p class="modal-copy">No saved versions yet.</p>'}
      <div class="form-error" id="formError"></div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Close</button>',
    onMount: (panel) => {
      const fail = (error) => { const el = panel.querySelector('#formError'); el.textContent = error.message; el.classList.add('is-visible'); el.scrollIntoView({ block: 'nearest' }); };
      const on = (selector, event, handler) => panel.querySelectorAll(selector).forEach((el) => el.addEventListener(event, async (e) => {
        panel.querySelector('#formError').classList.remove('is-visible');
        try { await handler(el, e); } catch (error) { fail(error); }
      }));
      const load = (id) => (id === 'current' ? Promise.resolve(snapshot()) : api(`/api/versions/${id}`));
      on('[data-save-version]', 'click', async () => {
        await saveVersion(panel.querySelector('#versionName').value);
        closeOverlay(); toast('Version saved', 'success');
      });
      on('[data-compare]', 'click', async () => {
        const [a, b] = await Promise.all([load(panel.querySelector('#compareA').value), load(panel.querySelector('#compareB').value)]);
        panel.querySelector('#compareOutput').innerHTML = comparisonHTML(compareSnapshots(a, b));
      });
      on('[data-restore-version]', 'click', async (button) => {
        const value = await api(`/api/versions/${button.dataset.restoreVersion}`);
        if (!await confirmDialog({ title: 'Restore this version?', message: 'Your current work is saved as a version first.', confirmLabel: 'Restore', kind: 'primary' })) return;
        try {
          await saveVersion(`Before restore · ${defaultName()}`);
          restoreSnapshot(value);
          onChange(); toast('Version restored', 'success');
        } catch (error) { toast('Restore failed', 'error', error.message); }
      });
      on('[data-new-semester]', 'click', async () => {
        const term = window.prompt('Name of the new semester (the current one is saved first):', '');
        if (!term?.trim()) return;
        await saveVersion(`${ds().meta.term || defaultName()} · final`);
        ds().meta.term = term.trim();
        ds().meta.name = `${ds().meta.institution || 'Timetable'} — ${term.trim()}`;
        state.schedule = null;
        persist(); closeOverlay(); onChange(); toast('New semester started', 'success', 'Allocations were carried over; generate a new timetable.');
      });
      on('[data-download-backup]', 'click', async () => {
        const backup = await api('/api/backup');
        downloadFile(`orarium-backup-${new Date().toISOString().slice(0, 10)}.json`, JSON.stringify(backup));
        toast('Backup downloaded', 'success', `${backup.versions.length} versions`);
      });
      on('[data-upload-backup]', 'change', async (input) => {
        const file = input.files?.[0];
        if (!file) return;
        let parsed;
        try { parsed = JSON.parse(await file.text()); } catch { throw new Error('The backup file is not valid JSON.'); }
        const result = await api('/api/backup', parsed, { timeoutMs: 120000 });
        closeOverlay(); toast('Backup restored', 'success', `${result.added} versions added, ${result.skipped} already present`);
        openVersionHistory(onChange);
      });
    },
  });
}
