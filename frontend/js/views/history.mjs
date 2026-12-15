/* Saved versions: automatic copies, publishing history, compare and restore. */
import { normalizeDataset, reconcile, simpleHash } from '../model.mjs';
import { state, ds, timetable, commit, saveWorkspace } from '../store.mjs';
import { api } from '../api.mjs';
import { compareSnapshots, QUALITY_LABELS } from '../quality.mjs';
import { $, esc, attr, icon, on, options, plural, pageHeader, emptyState, openModal, closeOverlay, confirmDialog, downloadFile, toast, formError } from '../ui.mjs';
import { classTitle, when, where, labelOf } from './common.mjs';
import { weekGrid } from './week-grid.mjs';

const snapshot = () => structuredClone({ dataset: ds(), schedule: state.schedule });
export const saveVersion = (name, kind = 'manual', value = snapshot()) => api('/api/versions', { name, kind, snapshot: value });
const defaultName = () => ds().meta.term || ds().meta.name || 'Timetable';

/* A safety copy before anything that replaces much work. */
export const safetyCopy = (reason) => saveVersion(`Before ${reason} · ${defaultName()}`, 'auto')
  .catch((error) => toast('No safety copy could be saved', 'error', error.message));

/* Keep a rolling server-side copy of saved work. Failures are reported once. */
export function createAutosave(delayMs = 2500) {
  let timer = null, last = '', warned = false;
  const run = async () => {
    if (state.workspaceConflict) return;
    const value = snapshot();
    const mark = simpleHash(JSON.stringify([{ ...value.dataset, meta: { ...value.dataset.meta, updatedAt: '' } }, value.schedule]));
    if (mark === last) return;
    try {
      if (state.workspaceAvailable) {
        await saveWorkspace(`Auto · ${defaultName()}`);
      } else {
        await saveVersion(`Auto · ${defaultName()}`, 'auto', value);
      }
      last = mark; warned = false;
    } catch (error) {
      if (error.status === 'workspace_conflict') {
        state.workspaceConflict = error.details;
        globalThis.dispatchEvent?.(new CustomEvent('orarium:workspace-conflict', { detail: error.details }));
        warned = true;
        return;
      }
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
  commit('Restore version', () => {
    state.dataset = dataset;
    state.schedule = value.schedule || null;
  });
}

const view = { versions: null, error: '', comparison: null, section: '' };

function comparisonHTML() {
  const { result, b } = view.comparison;
  const names = { assignments: 'Allocations', teachers: 'Teachers', rooms: 'Rooms', courses: 'Courses', sections: 'Sections' };
  const data = Object.entries(result.data).map(([kind, c]) => {
    const parts = Object.entries(c).filter(([, ids]) => ids.length).map(([what, ids]) => `${ids.length} ${what} (${ids.slice(0, 4).join(', ')}${ids.length > 4 ? ', …' : ''})`);
    return parts.length ? `<li><b>${names[kind]}:</b> ${esc(parts.join(' · '))}</li>` : '';
  }).join('');
  const { before, after } = result.quality;
  const sessions = b.schedule ? reconcile(b.dataset, b.schedule).sessions : [];
  const sections = b.dataset.sections.filter((s) => sessions.some((x) => x.sectionIds?.includes(s.id)));
  const changedIds = new Set([...result.moved.map((m) => m.after.id), ...result.added.map((s) => s.id)]);
  const moved = new Set(result.moved.flatMap((m) => m.after.sectionIds || []));
  const chosen = sections.some((s) => s.id === view.section) ? view.section : (sections.find((s) => moved.has(s.id)) || sections[0])?.id;
  const sameGrid = !result.gridChanged;
  return `<section class="panel compare">
    <h2>Comparison</h2>
    <p><b>${plural(result.moved.length, 'class', 'classes')}</b> moved · <b>${result.added.length}</b> added · <b>${result.removed.length}</b> removed${result.gridChanged ? ' · teaching hours changed' : ''}${result.rulesChanged ? ' · rules or priorities changed' : ''}</p>
    ${data ? `<ul class="plain">${data}</ul>` : '<p class="muted">No differences in academic data.</p>'}
    <table class="table"><thead><tr><th>Quality measure (lower is better)</th><th>First</th><th>Second</th></tr></thead>
      <tbody>${Object.entries(QUALITY_LABELS).map(([key, label]) => `<tr><td>${esc(label)}</td><td>${before ? before[key] : '—'}</td><td>${after ? after[key] : '—'}</td></tr>`).join('')}</tbody></table>
    ${result.moved.length ? `<details><summary>Moved classes</summary><ul class="plain">${result.moved.slice(0, 60).map((m) => `<li>${esc(classTitle(m.after, b.dataset))}: ${esc(when(m.before, b.dataset))}, ${esc(where(m.before, b.dataset))} → ${esc(when(m.after, b.dataset))}, ${esc(where(m.after, b.dataset))}</li>`).join('')}</ul></details>` : ''}
    ${chosen && sameGrid ? `<div class="toolbar"><label for="compareSection">Show the second version for section</label><select id="compareSection">${options(sections, chosen, (s) => s.id, (s) => s.label)}</select><span class="muted">Changed classes are outlined.</span></div>
      ${weekGrid({ sessions: sessions.filter((s) => s.sectionIds.includes(chosen)), mode: 'section', moved: changedIds, readonly: true, dataset: b.dataset })}` : ''}
  </section>`;
}

export async function loadVersions(rerender) {
  try {
    view.versions = (await api('/api/versions')).versions;
    view.error = '';
  } catch (error) {
    view.versions = [];
    view.error = error.message;
  }
  rerender();
}

export function render(root, params, rerender) {
  if (view.versions === null) { loadVersions(rerender); }
  const versions = view.versions || [];
  const list = options(versions, null, (v) => v.id, (v) => `${v.name} · ${v.created}`);
  const semesters = [...new Set(versions.map((v) => v.semester || 'No semester'))];
  const kind = { manual: ['saved', 'info'], auto: ['automatic', 'muted'], published: ['published', 'good'] };
  root.innerHTML = `${pageHeader({ title: 'History', body: 'Versions are stored in the connected Orarium database. Download a backup after every published timetable.',
    actions: `<button class="btn btn-ghost" type="button" data-new-semester>${icon('calendar-plus')} New semester</button>
      <button class="btn btn-ghost" type="button" data-backup>${icon('download-simple')} Download backup</button>
      <button class="btn btn-ghost" type="button" data-pick-backup>${icon('upload-simple')} Restore backup</button><input type="file" accept=".json,application/json" data-upload hidden />` })}
    <div class="panel"><div class="toolbar"><label for="versionName">Save the current work as</label><input id="versionName" value="${attr(defaultName())}" /><button class="btn btn-primary" type="button" data-save>Save version</button></div></div>
    ${view.error ? `<p class="alert is-bad">${esc(view.error)}</p>` : ''}
    ${versions.length ? `<div class="panel"><div class="toolbar"><label for="compareA">Compare</label><select id="compareA">${list}</select><label for="compareB">with</label><select id="compareB"><option value="current">Current work</option>${list}</select><button class="btn btn-ghost" type="button" data-compare>Compare</button></div></div>` : ''}
    <div id="compareOutput" aria-live="polite">${view.comparison ? comparisonHTML() : ''}</div>
    ${versions.length ? semesters.map((semester) => `<section class="panel"><h2>${esc(semester)}</h2><ul class="rows">${versions.filter((v) => (v.semester || 'No semester') === semester).map((v) => `<li class="row" data-version="${v.id}"><div><b>${esc(v.name)}</b><small>${esc(v.created)} UTC</small></div><span class="chip is-${kind[v.kind]?.[1] || 'muted'}">${kind[v.kind]?.[0] || v.kind}</span><button class="btn btn-ghost btn-sm" type="button" data-restore="${v.id}">Restore</button></li>`).join('')}</ul></section>`).join('')
    : view.versions ? emptyState({ icon: 'clock-counter-clockwise', title: 'No versions yet', body: 'Versions appear here as you work.' }) : '<p class="muted">Loading versions…</p>'}`;

  const run = (handler) => async (...args) => {
    try { await handler(...args); } catch (error) { toast('That did not work', 'error', error.message); }
  };
  const load = (id) => (id === 'current' ? Promise.resolve({ ...snapshot(), schedule: state.schedule ? { ...state.schedule, sessions: timetable().sessions } : null }) : api(`/api/versions/${id}`));
  on(root, 'click', '[data-save]', run(async () => {
    await saveVersion($('#versionName', root).value);
    toast('Version saved', 'success'); await loadVersions(rerender);
  }));
  on(root, 'click', '[data-compare]', run(async () => {
    const [a, b] = await Promise.all([load($('#compareA', root).value), load($('#compareB', root).value)]);
    view.comparison = { result: compareSnapshots(a, b), b };
    rerender();
  }));
  on(root, 'change', '#compareSection', (el) => { view.section = el.value; rerender(); });
  on(root, 'click', '[data-restore]', run(async (button) => {
    const value = await api(`/api/versions/${button.dataset.restore}`);
    if (!await confirmDialog({ title: 'Restore this version?', message: 'Your current work is saved as a version first.', confirmLabel: 'Restore', kind: 'primary' })) return;
    await saveVersion(`Before restore · ${defaultName()}`);
    restoreSnapshot(value);
    toast('Version restored', 'success'); await loadVersions(rerender);
  }));
  on(root, 'click', '[data-backup]', run(async () => {
    const backup = await api('/api/backup');
    downloadFile(`orarium-backup-${new Date().toISOString().slice(0, 10)}.json`, JSON.stringify(backup));
    toast('Backup downloaded', 'success', plural(backup.versions.length, 'version'));
  }));
  on(root, 'click', '[data-pick-backup]', () => root.querySelector('[data-upload]')?.click());
  on(root, 'change', '[data-upload]', run(async (el) => {
    const file = el.files?.[0];
    if (!file) return;
    let parsed;
    try { parsed = JSON.parse(await file.text()); } catch { throw new Error('The backup file is not valid JSON.'); }
    const result = await api('/api/backup', parsed, { timeoutMs: 120000 });
    toast('Backup restored', 'success', `${result.added} versions added, ${result.skipped} already present`);
    await loadVersions(rerender);
  }));
  on(root, 'click', '[data-new-semester]', () => newSemester(rerender));
}

function newSemester(rerender) {
  openModal({
    title: 'New semester',
    body: `<div class="form"><p>The current semester is saved first. Teachers, rooms, courses, sections and settings are kept.</p>
      <div class="field"><label for="semesterName">Name of the new semester</label><input id="semesterName" placeholder="Spring 2027" /></div>
      <label class="check"><input type="checkbox" id="keepAllocations" checked /> Copy the teaching allocations of ${esc(ds().meta.term || 'this semester')}</label>
      <div class="form-error" id="formError" role="alert"></div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" data-create>Start semester</button>',
    onMount: (panel) => panel.querySelector('[data-create]').addEventListener('click', async () => {
      const term = $('#semesterName', panel).value.trim();
      const keep = $('#keepAllocations', panel).checked;
      if (!term) { formError('Enter a name.'); return; }
      try { await saveVersion(`${ds().meta.term || defaultName()} · final`); } catch (error) { formError(`The current semester could not be saved: ${error.message}`); return; }
      commit('New semester', () => {
        ds().meta.term = term;
        ds().meta.name = `${ds().meta.institution || 'Timetable'} — ${term}`;
        if (!keep) ds().assignments = [];
        ds().teacherRequests = [];
        state.schedule = null;
      });
      try { await saveVersion(`Opened · ${term}`, 'auto'); }
      catch (error) { toast('Server backup is unavailable', 'error', error.message); }
      closeOverlay(); toast('New semester started', 'success', keep ? 'Allocations were copied.' : `Add allocations for ${labelOf('sections', ds().sections[0]?.id) || 'your sections'} and others.`);
      await loadVersions(rerender);
    }),
  });
}

/* Leaving the page forgets the loaded list, so it is fresh next time. */
export const leave = () => { view.versions = null; view.comparison = null; };
