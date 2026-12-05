/* Publishing, Excel export and printing. Only verified timetables leave. */
import { ds, state, timetable } from '../store.mjs';
import { timetableStatus, refreshCheck, publish } from '../engine.mjs';
import { VIEWS, tablesFor, workbookSheets, heading } from '../exports.mjs';
import { buildWorkbook, XLSX_TYPE } from '../api.mjs';
import { $, $$, esc, attr, icon, options, openModal, closeOverlay, downloadFile, toast, formError } from '../ui.mjs';
import { failureText } from './common.mjs';
import { reviewSummary } from './import.mjs';

/* Returns 'Published' or 'Draft', or throws when the timetable may not leave. */
async function exportStatus() {
  if (!state.schedule) throw new Error('Generate a timetable first.');
  await refreshCheck();
  if (timetable().missing.length) throw new Error('Some classes are not placed yet. Place them first.');
  const status = timetableStatus();
  if (status === 'unavailable') throw new Error('The timetable cannot be checked because the local server is not answering.');
  if (status === 'problems') throw new Error('The timetable has problems. Correct them before exporting.');
  if (status === 'published') return 'Published';
  if (status === 'draft' || status === 'changed') return 'Draft';
  throw new Error('The timetable is still being checked. Try again.');
}

function printable(table, subtitle, across) {
  return `<section class="print-page"><h2>${esc(table.title)}</h2><p>${esc(subtitle)}</p><table><thead><tr><th>${esc(table.corner)}</th>${table.columns.map((c) => `<th>${esc(c)}</th>`).join('')}</tr></thead>
    <tbody>${table.rows.map((row) => `<tr><th>${esc(row.time)}</th>${row.cells.map((cell) => (cell ? `<td class="is-${cell.style}" ${cell.span > 1 ? `${across ? 'colspan' : 'rowspan'}="${cell.span}"` : ''}>${esc(cell.text).replace(/\n/g, '<br>')}</td>` : '')).join('')}</tr>`).join('')}</tbody></table></section>`;
}

function print(view, ids, status) {
  $('#printRoot')?.remove();
  const tables = tablesFor(ds(), timetable().sessions, view, ids);
  if (!tables.length) { toast('Nothing to print', 'info'); return; }
  const root = document.createElement('div');
  root.id = 'printRoot';
  root.innerHTML = tables.map((t) => printable(t, heading(ds(), status), view === 'department')).join('');
  document.body.appendChild(root);
  window.print();
}

export function openExport(preset = null) {
  const scope = preset?.onlyEntity ? preset : null;
  const kinds = [['department', 'Department master (rooms by day)'], ['section', 'Sections'], ['teacher', 'Teachers'], ['room', 'Rooms']]
    .filter(([view]) => !scope || view === scope.view);
  openModal({
    title: 'Export timetable',
    body: `<div class="form"><div id="exportState" role="status"><p class="muted">Checking the timetable…</p></div>
      <fieldset class="field"><legend>Excel workbook</legend><div class="check-grid">${kinds.map(([v, l]) => `<label class="check"><input type="checkbox" name="views" value="${v}" checked /> ${l}</label>`).join('')}</div><button type="button" class="btn btn-primary" data-excel disabled>${icon('file-xls')} Download Excel</button></fieldset>
      <fieldset class="field"><legend>Print or save as PDF</legend><div class="field-grid"><div class="field"><label for="printView">Layout</label><select id="printView">${kinds.map(([v, l]) => `<option value="${v}" ${preset?.view === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div><div class="field"><label for="printEntity">Which</label><select id="printEntity"></select></div></div><button type="button" class="btn btn-ghost" data-print disabled>${icon('printer')} Print / PDF</button><small>Each timetable starts on its own landscape page.</small></fieldset>
      <div class="form-error" id="formError" role="alert"></div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Close</button>',
    onMount: (panel) => {
      const view = $('#printView', panel), entity = $('#printEntity', panel);
      const fill = () => {
        const kind = VIEWS[view.value];
        entity.disabled = !kind || Boolean(scope);
        entity.innerHTML = kind ? `<option value="">All ${kind.title.toLowerCase()}</option>${options(ds()[kind.list], preset?.view === view.value ? preset.id : '', (x) => x.id, (x) => x.label || x.name)}` : '<option value="">All days</option>';
      };
      view.addEventListener('change', fill); fill();
      let status = null;
      exportStatus().then((value) => {
        if (!panel.isConnected) return;
        status = value;
        $('#exportState', panel).innerHTML = `<p>${icon('check-circle')} The timetable is valid. Files will be labelled <b>${value}</b>.</p>`;
        $$('[data-excel], [data-print]', panel).forEach((b) => { b.disabled = false; });
      }).catch((error) => {
        if (panel.isConnected) $('#exportState', panel).innerHTML = `<div class="alert is-bad">${esc(error.message)}</div>`;
      });
      panel.querySelector('[data-excel]').addEventListener('click', async () => {
        const views = $$('input[name="views"]:checked', panel).map((x) => x.value);
        if (!views.length) { formError('Choose at least one layout.'); return; }
        try {
          status = await exportStatus();
          const sheets = workbookSheets(ds(), { ...state.schedule, sessions: timetable().sessions }, { views, status, scope });
          const name = `timetable-${(ds().meta.term || 'term').toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${status.toLowerCase()}.xlsx`;
          downloadFile(name, await buildWorkbook(sheets), XLSX_TYPE);
          toast('Excel workbook downloaded', 'success');
        } catch (error) { formError(failureText(error)); }
      });
      panel.querySelector('[data-print]').addEventListener('click', async () => {
        try {
          status = await exportStatus();
          const chosen = view.value, id = entity.value;
          closeOverlay();
          print(chosen, id ? [id] : null, status);
        } catch (error) { formError(failureText(error)); }
      });
    },
  });
}

export function openPublish() {
  const name = [ds().meta.term, 'timetable'].filter(Boolean).join(' ');
  const sourceReview = ds().meta.importReview;
  openModal({
    title: 'Publish timetable',
    body: `<div class="form"><p>Publishing saves a permanent version after the engine checks every mandatory rule once more.</p>
      ${sourceReview ? `<div class="alert is-warn">${reviewSummary(sourceReview)}</div>
        <label class="check"><input type="checkbox" id="publishReview" /> I reviewed the workbook findings and verified enrollment, room capacities and equipment, faculty availability and limits, and protected periods for this timetable.</label>` : ''}
      <div class="field"><label for="publishName">Version name</label><input id="publishName" value="${attr(name)}" /></div>
      <div class="form-error" id="formError" role="alert"></div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" data-publish>Publish</button>',
    onMount: (panel) => panel.querySelector('[data-publish]').addEventListener('click', async (event) => {
      const value = $('#publishName', panel).value.trim();
      if (!value) { formError('Enter a name.'); return; }
      const reviewed = $('#publishReview', panel)?.checked === true;
      if (sourceReview && !reviewed) { formError('Confirm the department inputs before publishing.'); return; }
      const button = event.currentTarget;
      button.disabled = true;
      try {
        await publish(value, reviewed);
        closeOverlay();
        toast('Timetable published', 'success', value, { label: 'Export', run: () => openExport() });
      } catch (error) {
        formError(failureText(error)); button.disabled = false;
      }
    }),
  });
}
