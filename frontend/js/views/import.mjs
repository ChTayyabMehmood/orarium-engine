/* JSON data entry and semester controls. */
import { normalizeDataset, slotId } from '../model.mjs';
import { state, ds, commit, demoWork, replaceWork } from '../store.mjs';
import { structuralProblems, emptyDataset } from '../workbook.mjs';
import { $, esc, attr, icon, openModal, closeOverlay, confirmDialog, downloadFile, toast } from '../ui.mjs';
import { safetyCopy, saveVersion } from './history.mjs';
import { prepareQuickJson } from '../quick-json.mjs';
import { readSheets, buildWorkbook, XLSX_TYPE } from '../api.mjs';
import { importDepartmentWorkbook } from '../department-workbook.mjs';
import { dataSheets, readDataWorkbook } from '../workbook.mjs';

const fileName = (suffix) => `orarium-${(ds().meta.term || 'data').toLowerCase().replace(/[^a-z0-9]+/g, '-')}${suffix}`;

function exampleFor(grid) {
  const day = grid.days[0], ids = grid.slots.map(slotId);
  return {
    sections: [{ id: 'BSCS-1A', label: 'BSCS 1A', program: 'BSCS', semester: 1, strength: 40, targetDays: 4 }],
    teachers: [{ id: 'T-1', name: 'Teacher 1', role: 'regular', maxWeeklyHours: 15, maxDailyHours: 5,
      availableWindows: [{ day, slots: ids.slice(0, 3) }], hardUnavailable: [{ day, slots: ids.slice(2, 3), reason: 'Meeting' }] }],
    rooms: [{ id: 'R-1', name: 'Room 1', type: 'lecture', capacity: 50, features: [], unavailable: [] }],
    courses: [{ id: 'CS-101', code: 'CS 101', title: 'Introduction to Computing', type: 'lecture', contactHours: 2, mode: 'physical', requiredFeatures: [] }],
    assignments: [{ id: 'A-1', courseId: 'CS-101', teacherId: 'T-1', sectionIds: ['BSCS-1A'], blockPattern: [2] }],
  };
}

const GUIDE = [
  ['sections', 'id, label; optional: program, semester, strength, targetDays'],
  ['teachers', 'id, name; optional: role, maxWeeklyHours, maxDailyHours, availableWindows, hardUnavailable, typeUnavailable, soft'],
  ['rooms', 'id, name, type, capacity; optional: building, features, category, unavailable'],
  ['courses', 'id, code, type, contactHours; optional: title, creditHours, mode, requiredFeatures, roomLock, labCategory'],
  ['assignments', 'id, courseId, teacherId, sectionIds; optional: studentCount, roomLock, blockPattern, pinned, electiveGroup, notes'],
];

export function openQuickJson() {
  const grid = ds().timeGrid, example = exampleFor(grid);
  let candidate = null, revision = 0;
  const describe = (counts) => Object.entries(counts).map(([kind, count]) => `${count} ${kind}`).join(' · ');
  const prepare = (raw) => {
    if (raw?.dataset) {
      const source = raw.dataset;
      if (!['teachers', 'rooms', 'courses', 'sections', 'assignments'].every((key) => Array.isArray(source[key]))) throw new Error('A saved dataset must contain all five record arrays.');
      const dataset = normalizeDataset(source), problems = structuralProblems(dataset);
      if (problems.length) throw new Error(problems.join(' '));
      return { dataset, schedule: raw.schedule || null, replace: true, summary: 'Complete saved dataset: replaces current records and timetable.' };
    }
    const result = prepareQuickJson(ds(), raw);
    return { ...result, replace: false, summary: `Add or update: ${describe(result.counts)}. Existing records and timetable are kept.` };
  };
  openModal({ title: 'Import JSON data', wide: true,
    body: `<div class="json-import form">
      <p>Import the whole department or update only selected records. Match existing records by ID; omitted records and fields stay unchanged. A saved dataset downloaded from the semester menu replaces the current dataset and timetable.</p>
      <div class="json-guide"><div class="json-guide-head"><div><span class="json-kicker">DATA REFERENCE</span><h3>Build your JSON</h3></div><span class="chip">5 record types</span></div>
      <p>Use arrays named below. New records require the fields before “optional”. IDs must be unique within each array.</p>
      <dl>${GUIDE.map(([name, fields]) => `<div><dt><code>${esc(name)}</code></dt><dd>${esc(fields)}</dd></div>`).join('')}</dl>
      <p><b>Connect teaching:</b> an assignment links one <code>teacherId</code> and <code>courseId</code> to one or more <code>sectionIds</code>. IDs must exist in this import or your current data. Teachers are assigned by you.</p>
      <p><b>Teacher time:</b> <code>availableWindows</code> permits only listed slots across the entire week; <code>hardUnavailable</code> blocks slots even inside those windows. Empty availableWindows means unrestricted. Each supplied list replaces its previous list; omitted lists stay unchanged.</p>
      <p><b>Windows:</b> <code>{"day":"Mon","slots":[0,1],"reason":"optional"}</code>. Current days: ${esc(grid.days.join(', '))}. Slot IDs: ${esc(grid.slots.map((s) => `${slotId(s)} = ${s.start}–${s.end}`).join(', '))}.</p>
      <details><summary>More field rules</summary><p>Roles: regular or visiting. Room and course types: lecture or lab; lab courses have 3 contact hours. Course mode: physical or online. Features, roomLock and sectionIds are arrays of IDs or names. Optional studentCount overrides total section strength. blockPattern is an array of positive hours that totals contactHours. pinned is {"day":"Mon","slot":0} for the first block.</p>
      <p>Teacher typeUnavailable and soft.typeAvoid accept {"lab":[windows],"theory":[windows]}. soft.avoidSlots and soft.preferredSlots are window arrays. Room unavailable is a window array. Availability is mandatory; soft preferences are wishes.</p></details></div>
      <div class="toolbar"><button type="button" class="btn btn-ghost" data-example>Insert example</button><button type="button" class="btn btn-ghost" data-download>Download example JSON</button></div>
      <div class="field"><label for="quickFile">Choose a JSON file (optional)</label><input id="quickFile" type="file" accept=".json,application/json" /></div>
      <div class="field"><label for="quickText">Paste or edit JSON</label><textarea id="quickText" rows="14" spellcheck="false" placeholder="Paste JSON here or insert the example"></textarea></div>
      <div id="quickPreview" aria-live="polite"></div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-ghost" data-preview>Check JSON</button><button class="btn btn-primary" data-apply disabled>Apply changes</button>',
    onMount: (panel) => {
      const input = $('#quickText', panel), preview = $('#quickPreview', panel), apply = panel.querySelector('[data-apply]');
      const invalidate = () => { revision++; candidate = null; apply.disabled = true; preview.innerHTML = ''; };
      input.addEventListener('input', invalidate);
      panel.querySelector('[data-example]').addEventListener('click', () => { input.value = JSON.stringify(example, null, 2); invalidate(); });
      panel.querySelector('[data-download]').addEventListener('click', () => downloadFile('orarium-data-example.json', JSON.stringify(example, null, 2), 'application/json'));
      $('#quickFile', panel).addEventListener('change', async (event) => {
        invalidate();
        const file = event.target.files[0], at = revision;
        try {
          if (file && !file.name.toLowerCase().endsWith('.json')) throw new Error('Choose a .json file.');
          const value = file ? await file.text() : '';
          if (at === revision) input.value = value;
        } catch (error) { if (at === revision) preview.innerHTML = `<div class="alert is-bad" role="alert">${esc(error.message)}</div>`; }
      });
      panel.querySelector('[data-preview]').addEventListener('click', () => {
        invalidate();
        try {
          candidate = prepare(JSON.parse(input.value));
          preview.innerHTML = `<div class="alert ${candidate.replace ? 'is-warn' : 'is-good'}"><b>Ready to import.</b><p>${esc(candidate.summary)}</p><p>Review the IDs and teacher time windows. The timetable will be checked after applying.</p></div>`;
          apply.disabled = false;
        } catch (error) { preview.innerHTML = `<div class="alert is-bad" role="alert">${esc(error.message)} Nothing was changed.</div>`; }
      });
      apply.addEventListener('click', async () => {
        if (!candidate) return;
        apply.disabled = true;
        await safetyCopy('JSON import');
        if (!panel.isConnected || !candidate) return;
        try { candidate = prepare(JSON.parse(input.value)); }
        catch (error) { preview.textContent = `${error.message} Nothing was changed.`; return; }
        const result = candidate;
        if (result.replace) replaceWork(result.dataset, result.schedule, 'Import saved dataset');
        else commit('Import JSON data', () => { state.dataset = result.dataset; });
        closeOverlay();
        toast('JSON data applied', 'success', result.summary);
      });
    } });
}

export function reviewSummary(review) {
  if (!review) return '';
  return `<p>${esc(review.sourceRows)} source rows and ${esc(review.historicalSessions)} historical sessions were read. ${review.skippedSheets.length ? `Sheets outside this import: ${esc(review.skippedSheets.join(', '))}.` : ''}</p>
    <p>Draft assumptions: 40 students per section, 80 seats per room, provisional faculty limits, unrestricted availability, and no protected periods. Review teaching allocations, visiting faculty, shared classes, and the lab inventory.</p>
    <details><summary>Workbook findings (${review.issues.length})</summary><ul class="plain rows">${review.issues.map((line) => `<li>${esc(line)}</li>`).join('')}</ul></details>`;
}

function openExcelImport(department) {
  let candidate = null, revision = 0;
  const summary = (data) => `${data.sections.length} sections · ${data.teachers.length} faculty · ${data.courses.length} courses · ${data.rooms.length} rooms · ${data.assignments.length} allocations`;
  openModal({
    title: department ? 'Import university timetable' : 'Update records from Excel',
    wide: true,
    body: `<div class="form">
      <p>${department ? 'Read the Fall 2026 timetable or another workbook with the same programme-sheet layout. This opens a new working dataset and keeps a copy of the current semester in History.' : 'Use the Studio workbook to add or update records by ID. Existing records and timetable placements are retained.'}</p>
      <div class="field"><label for="departmentWorkbook">Excel workbook</label><input id="departmentWorkbook" type="file" accept=".xlsx" /></div>
      ${department ? `<div class="field-grid"><div class="field"><label for="sourceTerm">Semester</label><input id="sourceTerm" value="Fall 2026" /></div>
      <div class="field"><label for="sourceInstitution">Campus or department</label><input id="sourceInstitution" value="Bahria University Lahore" /></div></div>` : ''}
      <div id="workbookPreview" aria-live="polite"></div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-ghost" data-preview>Check workbook</button><button class="btn btn-primary" data-apply disabled>Import workbook</button>',
    onMount: (panel) => {
      const preview = $('#workbookPreview', panel);
      const apply = $('[data-apply]', panel);
      const check = $('[data-preview]', panel);
      const invalidate = () => { revision++; candidate = null; apply.disabled = true; preview.innerHTML = ''; };
      panel.querySelectorAll('input').forEach((input) => input.addEventListener('input', invalidate));
      check.addEventListener('click', async () => {
        invalidate();
        const at = revision;
        const file = $('#departmentWorkbook', panel).files[0];
        check.disabled = true;
        try {
          if (!file || !/\.xlsx$/i.test(file.name)) throw new Error('Choose an .xlsx workbook.');
          const term = $('#sourceTerm', panel)?.value.trim(), institution = $('#sourceInstitution', panel)?.value.trim();
          if (department && (!term || !institution)) throw new Error('Enter the semester and campus or department.');
          preview.textContent = 'Reading workbook…';
          const sheets = await readSheets(file);
          if (!panel.isConnected || at !== revision) return;
          const result = department ? importDepartmentWorkbook(sheets, { term, institution }) : readDataWorkbook(sheets, ds());
          const problems = result.problems || structuralProblems(result.dataset);
          if (problems.length) throw new Error(problems.slice(0, 12).join(' '));
          candidate = result;
          preview.innerHTML = `<div class="alert ${department ? 'is-warn' : 'is-good'}"><b>${esc(summary(result.dataset))}</b>${reviewSummary(result.review)}</div>`;
          apply.disabled = false;
        } catch (error) {
          if (panel.isConnected && at === revision) preview.innerHTML = `<div class="alert is-bad" role="alert">${esc(error.message)}</div>`;
        } finally {
          if (panel.isConnected) check.disabled = false;
        }
      });
      apply.addEventListener('click', async () => {
        const result = candidate;
        if (!result) return;
        apply.disabled = true;
        try {
          if (department) await saveVersion(`Before university workbook import · ${ds().meta.term || 'Timetable'}`, 'auto');
          if (!panel.isConnected || result !== candidate) return;
          if (department) replaceWork(result.dataset, result.schedule, 'Import university workbook');
          else commit('Import Excel records', () => { state.dataset = result.dataset; });
          closeOverlay();
          toast(department ? 'University workbook imported' : 'Excel records applied', 'success');
          if (department) location.hash = '#/home';
        } catch (error) {
          if (!panel.isConnected) return;
          preview.innerHTML = `<div class="alert is-bad" role="alert">${esc(error.message)}</div>`;
          apply.disabled = false;
        }
      });
    },
  });
}

export function openImport() {
  openModal({
    title: 'Import data',
    body: `<div class="form"><div class="menu">
      <button type="button" class="btn btn-primary" data-import-source>${icon('file-xls')} University timetable workbook</button>
      <button type="button" class="btn btn-ghost" data-import-excel>${icon('file-xls')} Studio records workbook</button>
      <button type="button" class="btn btn-ghost" data-import-json>${icon('code')} JSON dataset or updates</button>
      <button type="button" class="btn btn-ghost" data-import-template>${icon('download-simple')} Download Studio records workbook</button>
    </div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Close</button>',
    onMount: (panel) => {
      $('[data-import-source]', panel).addEventListener('click', () => openExcelImport(true));
      $('[data-import-excel]', panel).addEventListener('click', () => openExcelImport(false));
      $('[data-import-json]', panel).addEventListener('click', openQuickJson);
      $('[data-import-template]', panel).addEventListener('click', async () => {
        try {
          downloadFile(fileName('-records.xlsx'), await buildWorkbook(dataSheets(ds())), XLSX_TYPE);
        } catch (error) { toast('Could not download records', 'error', error.message); }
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
