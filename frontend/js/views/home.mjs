/* "What do I do next?" */
import { ds, state, timetable } from '../store.mjs';
import { timetableStatus } from '../engine.mjs';
import { esc, icon, on, plural, pageHeader } from '../ui.mjs';
import { dataIssues, issueList, statusChip, placedSummary, readable } from './common.mjs';
import { openGenerate } from './generate.mjs';
import { openExport, openPublish } from './publish.mjs';
import { openImport, reviewSummary } from './import.mjs';

function nextStep(status, errors, missing) {
  if (!ds().assignments.length) return ['Add your data', 'Start by adding sections, courses, teachers, rooms, and class allocations.', 'data', 'Go to Data'];
  if (errors) return ['Fix data issues', 'Some data needs attention before a timetable can be generated.', 'data', 'Review data'];
  if (status === 'none') return ['Generate a timetable', 'Your data is ready. Generate the first timetable.', 'generate', 'Generate timetable'];
  if (status === 'problems') return ['Fix timetable conflicts', 'Some classes conflict. Open the timetable to review and fix them.', 'problems', 'Open timetable'];
  if (missing) return ['Place remaining classes', `${plural(missing, 'class is', 'classes are')} not placed yet. Open the timetable to place them.`, 'timetable', 'Open timetable'];
  if (status === 'draft' || status === 'changed') return ['Review and publish', 'The timetable looks valid. Review it, then publish when ready.', 'publish', 'Publish timetable'];
  if (status === 'published') return ['Timetable is ready', 'Your timetable is published. You can export or make changes if needed.', 'export', 'Export timetable'];
  if (status === 'unavailable') return ['Timetable check unavailable', 'Open the timetable for verification details.', 'problems', 'Show details'];
  return ['Checking timetable', 'Please wait a moment.', null];
}

export function render(root) {
  const data = ds();
  const status = timetableStatus();
  const { sessions, missing } = timetable();
  const { errors, warnings } = dataIssues();
  const [title, body, action, label] = nextStep(status, errors.length, missing.length);
  const problems = status === 'problems'
    ? state.check.violations.slice(0, 4).map((v) => ({ level: 'error', title: readable(v.message), href: '#/timetable/problems', action: 'Show' })) : [];

  root.innerHTML = `${pageHeader({ title: data.meta.term || 'Home', body: data.meta.institution || 'Set up your department timetable in a few simple steps.' })}
    <section class="panel next-step">
      <div>
        <p class="eyebrow">Next step</p>
        <h2>${esc(title)}</h2>
        <p>${esc(body)}</p>
      </div>
      ${action ? `<button type="button" class="btn btn-primary" data-next="${action}">${esc(label)}</button>` : ''}
    </section>

    <div class="columns">
      <section class="panel">
        <h2>Timetable status</h2>
        <p>${statusChip()} ${state.schedule ? esc(placedSummary()) : 'No timetable generated yet.'}</p>
        ${state.schedule?.published ? `<p class="muted">Last published: ${esc(new Date(state.schedule.published.at).toLocaleString('en-GB'))}</p>` : ''}
        ${problems.length ? issueList(problems) : ''}
        <div class="toolbar">
          <a class="btn btn-ghost" href="#/timetable">${icon('calendar-dots')} Open timetable</a>
          ${data.assignments.length ? `<button type="button" class="btn btn-ghost" data-next="generate">${icon('magic-wand')} Generate</button>` : ''}
          ${state.schedule ? `<button type="button" class="btn btn-ghost" data-next="export">${icon('export')} Export</button>` : ''}
        </div>
      </section>

      <section class="panel">
        <h2>Data overview</h2>
        ${errors.length || warnings.length
          ? issueList([...errors.slice(0, 4), ...warnings.slice(0, 2)], 6)
          : `<p class="muted">${icon('check-circle')} Your data looks good.</p>`}
        <p class="counts">${[['teachers', 'teacher'], ['courses', 'course'], ['sections', 'section'], ['rooms', 'room'], ['assignments', 'allocation']].map(([k, n]) => `<a href="#/data/${k === 'assignments' ? 'allocations' : k}">${plural(data[k].length, n)}</a>`).join(' · ')}</p>
        <div class="toolbar">
          <a class="btn btn-ghost" href="#/data">${icon('tree-structure')} Open data</a>
          <button type="button" class="btn btn-ghost" data-next="import">${icon('upload-simple')} Import</button>
          ${data.assignments.length ? '' : '<a class="btn btn-ghost" href="#/history">Open saved versions</a>'}
        </div>
      </section>
    </div>
    ${data.meta.importReview ? `<details class="panel"><summary><b>University workbook review</b></summary>${reviewSummary(data.meta.importReview)}</details>` : ''}`;

  on(root, 'click', '[data-next]', (button) => {
    const next = button.dataset.next;
    if (next === 'generate') openGenerate();
    else if (next === 'import') openImport();
    else if (next === 'publish') openPublish();
    else if (next === 'export') openExport();
    else if (next === 'data') location.hash = '#/data';
    else location.hash = next === 'problems' ? '#/timetable/problems' : '#/timetable';
  });
}
