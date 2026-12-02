/* Loading and saving the academic data as files. */
import { normalizeDataset } from '../model.mjs';
import { state, ds, commit, demoWork, replaceWork } from '../store.mjs';
import { readSheets, buildWorkbook, XLSX_TYPE } from '../api.mjs';
import { parseCSVRows, rowsToAssignments, applyAvailabilityRows, sheetWithHeaders } from '../csv.mjs';
import { dataSheets, readDataWorkbook, mergeAllocations, structuralProblems, emptyDataset, kindName } from '../workbook.mjs';
import { $, esc, attr, icon, plural, openModal, closeOverlay, confirmDialog, downloadFile, toast, formError } from '../ui.mjs';
import { safetyCopy } from './history.mjs';

const fileName = (suffix) => `orarium-${(ds().meta.term || 'data').toLowerCase().replace(/[^a-z0-9]+/g, '-')}${suffix}`;

export async function downloadWorkbook() {
  try {
    downloadFile(fileName('-data.xlsx'), await buildWorkbook(dataSheets(ds())), XLSX_TYPE);
  } catch (error) { toast('Could not create the workbook', 'error', error.message); }
}

/* Turn a chosen file into a candidate: {problems, summary, apply}. */
async function readFile(file, mode) {
  const name = file.name.toLowerCase();
  if (name.endsWith('.json')) {
    const raw = JSON.parse(await file.text());
    const source = raw.dataset || raw;
    if (!['teachers', 'rooms', 'courses', 'sections', 'assignments'].every((k) => Array.isArray(source[k]))) throw new Error('A JSON file must be a complete dataset.');
    const dataset = normalizeDataset(source);
    const problems = structuralProblems(dataset);
    return { problems, summary: `Complete dataset: ${plural(dataset.assignments.length, 'allocation')}. It replaces all current data.`,
      apply: () => replaceWork(dataset, raw.schedule || null, 'Load dataset') };
  }
  const sheets = name.endsWith('.csv') ? null : await readSheets(file);
  const isData = sheets?.some((s) => /^(teachers|rooms|courses|sections|allocations|availability)$/i.test(s.name.trim()));
  if (isData) {
    const result = readDataWorkbook(sheets, ds(), mode);
    return { problems: result.problems,
      summary: Object.entries(result.counts).map(([k, n]) => `${n} ${k === 'availability' ? 'teachers with availability' : kindName(k).toLowerCase()}`).join(' · '),
      apply: () => commit('Import workbook', () => { state.dataset = result.dataset; if (mode === 'replace') state.schedule = null; }) };
  }
  const rows = sheets ? (() => {
    try { return sheetWithHeaders(sheets, ['courseId', 'sectionIds']); } catch { return sheetWithHeaders(sheets, ['teacherId', 'periods']); }
  })() : parseCSVRows(await file.text());
  const header = (rows.find((r) => r.some((c) => String(c).trim())) || []).map((c) => String(c).trim());
  const next = structuredClone(ds());
  if (header.includes('periods')) {
    const teachers = applyAvailabilityRows(next, rows);
    teachers.forEach((t) => { next.teachers[next.teachers.findIndex((x) => x.id === t.id)] = t; });
    return { problems: [], summary: `Availability for ${plural(teachers.length, 'teacher')}.`, apply: () => commit('Import availability', () => { state.dataset = next; }) };
  }
  const incoming = rowsToAssignments(rows);
  const problems = [];
  mergeAllocations(next, incoming, problems);
  if (!problems.length) problems.push(...structuralProblems(next));
  return { problems, summary: `${plural(incoming.length, 'allocation')} to add or update.`, apply: () => commit('Import allocations', () => { state.dataset = normalizeDataset(next); }) };
}

export function openImport() {
  let candidate = null;
  let file = null;
  openModal({
    title: 'Import data', wide: true,
    body: `<div class="form">
      <p>The easiest way: <b>download the workbook</b>, fill it in Excel, and load it back. Allocation or availability CSV files and complete JSON datasets also work.</p>
      <div class="toolbar"><button type="button" class="btn btn-ghost" data-template>${icon('download-simple')} Download workbook</button></div>
      <div class="field"><label for="importMode">What should the file do?</label><select id="importMode"><option value="merge">Add new records and update existing ones</option><option value="replace">Replace all records with the workbook</option></select></div>
      <div class="field"><label for="importFile">File (.xlsx, .csv or .json)</label><input id="importFile" type="file" accept=".xlsx,.csv,.json" /></div>
      <div id="importPreview" aria-live="polite"></div>
      <div class="form-error" id="formError" role="alert"></div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" data-apply disabled>Import</button>',
    onMount: (panel) => {
      const preview = $('#importPreview', panel);
      const apply = panel.querySelector('[data-apply]');
      const load = async () => {
        candidate = null; apply.disabled = true; preview.innerHTML = '';
        if (!file) return;
        try {
          const result = await readFile(file, $('#importMode', panel).value);
          if (result.problems.length) {
            preview.innerHTML = `<div class="alert is-bad"><b>${plural(result.problems.length, 'problem')}. Nothing was imported.</b><ul>${result.problems.slice(0, 30).map((p) => `<li>${esc(p)}</li>`).join('')}</ul></div>`;
            return;
          }
          candidate = result; apply.disabled = false;
          preview.innerHTML = `<div class="alert is-good"><b>Ready to import</b><p>${esc(result.summary)}</p></div>`;
        } catch (error) {
          const problems = error.problems || [error.message];
          preview.innerHTML = `<div class="alert is-bad"><b>Could not read ${esc(file.name)}. Nothing was imported.</b><ul>${problems.slice(0, 30).map((p) => `<li>${esc(p)}</li>`).join('')}</ul></div>`;
        }
      };
      $('#importFile', panel).addEventListener('change', (e) => { file = e.target.files?.[0] || null; load(); });
      $('#importMode', panel).addEventListener('change', load);
      panel.querySelector('[data-template]').addEventListener('click', downloadWorkbook);
      apply.addEventListener('click', async () => {
        if (!candidate) return;
        apply.disabled = true;
        await safetyCopy('import');
        try { candidate.apply(); } catch (error) { formError(error.message); return; }
        closeOverlay();
        toast('Data imported', 'success', candidate.summary);
      });
    },
  });
}

export function openDatasetMenu() {
  const meta = ds().meta;
  openModal({
    title: 'Semester and data',
    body: `<div class="form">
      <div class="field"><label for="metaTerm">Semester</label><input id="metaTerm" value="${attr(meta.term)}" /></div>
      <div class="field"><label for="metaInstitution">Department</label><input id="metaInstitution" value="${attr(meta.institution)}" /></div>
      <div class="menu">
        <button type="button" class="btn btn-ghost" data-do="import">${icon('upload-simple')} Import data</button>
        <button type="button" class="btn btn-ghost" data-do="workbook">${icon('download-simple')} Download data workbook</button>
        <button type="button" class="btn btn-ghost" data-do="json">${icon('download-simple')} Download dataset (JSON)</button>
        <button type="button" class="btn btn-ghost" data-do="empty">${icon('file-plus')} Start with empty records</button>
        <button type="button" class="btn btn-ghost" data-do="demo">${icon('flask')} Load the sample department</button>
      </div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Close</button><button class="btn btn-primary" data-save>Save names</button>',
    onMount: (panel) => {
      panel.querySelector('[data-save]').addEventListener('click', () => {
        const term = $('#metaTerm', panel).value.trim(), institution = $('#metaInstitution', panel).value.trim();
        commit('Rename semester', () => Object.assign(ds().meta, { term, institution, name: [institution, term].filter(Boolean).join(' — ') }));
        closeOverlay();
      });
      panel.querySelectorAll('[data-do]').forEach((button) => button.addEventListener('click', async () => {
        const action = button.dataset.do;
        if (action === 'import') return openImport();
        if (action === 'workbook') return downloadWorkbook();
        if (action === 'json') return downloadFile(fileName('-dataset.json'), JSON.stringify({ dataset: ds(), schedule: state.schedule }, null, 2));
        const empty = action === 'empty';
        if (!await confirmDialog({ title: empty ? 'Start with empty records?' : 'Load the sample department?', message: 'The current data and timetable are replaced. A safety copy is saved first.', confirmLabel: 'Replace', kind: 'danger' })) return undefined;
        await safetyCopy(empty ? 'emptying' : 'loading the sample');
        try {
          if (empty) replaceWork(emptyDataset(ds()), null, 'Empty records');
          else { const demo = await demoWork(); replaceWork(demo.dataset, demo.schedule, 'Load sample'); }
          toast(empty ? 'Records emptied' : 'Sample department loaded', 'success');
        } catch (error) { toast('Could not replace the data', 'error', error.message); }
        return undefined;
      }));
    },
  });
}
