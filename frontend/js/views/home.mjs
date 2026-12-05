/* "What do I do next?" */
import { ds, state, timetable } from '../store.mjs';
import { timetableStatus } from '../engine.mjs';
import { qualityReport } from '../quality.mjs';
import { esc, icon, on, plural, pageHeader } from '../ui.mjs';
import { dataIssues, issueList, statusChip, placedSummary, readable } from './common.mjs';
import { openGenerate } from './generate.mjs';
import { openExport, openPublish } from './publish.mjs';
import { openImport, reviewSummary } from './import.mjs';
import { openAbsence } from './editing.mjs';

function nextStep(status, errors, missing) {
  if (!ds().assignments.length) return ['Add your academic data', 'Import JSON or add teachers, courses, sections, rooms and allocations.', 'import', 'Import data'];
  if (errors) return ['Fix the data problems', 'The timetable cannot be generated until these are corrected.', null];
  if (status === 'none') return ['Generate the first timetable', 'The data passes the basic checks.', 'generate', 'Generate timetable'];
  if (status === 'problems') return ['Correct the timetable', 'Move the marked classes, or rearrange them automatically.', 'problems', 'Show problems'];
  if (missing) return ['Place the new classes', `${plural(missing, 'class', 'classes')} not yet placed. Everything else can stay where it is.`, 'timetable', 'Open timetable'];
  if (status === 'draft' || status === 'changed') return ['Review and publish', 'The timetable is valid. Check the quality report, then publish.', 'publish', 'Publish'];
  if (status === 'published') return ['Share the timetable', 'The published timetable is up to date.', 'export', 'Export'];
  return ['Checking the timetable', 'This takes a moment.', null];
}

export function render(root) {
  const data = ds();
  const status = timetableStatus();
  const { sessions, missing } = timetable();
  const { errors, warnings } = dataIssues();
  const [title, body, action, label] = nextStep(status, errors.length, missing.length);
  const problems = status === 'problems'
    ? state.check.violations.slice(0, 5).map((v) => ({ level: 'error', title: readable(v.message), href: '#/timetable/problems', action: 'Show' })) : [];
  const report = state.schedule && sessions.length ? qualityReport(data, sessions) : [];
  const word = { good: ['Good', 'good'], fair: ['Fair', 'warn'], poor: ['Poor', 'bad'] };
  root.innerHTML = `${pageHeader({ title: data.meta.term || 'Home', body: data.meta.institution || '', actions: '<button type="button" class="btn btn-ghost" data-next="import">Import data</button>' })}
    <section class="panel next-step"><div><h2>${esc(title)}</h2><p>${esc(body)}</p></div>${action ? `<button type="button" class="btn btn-primary" data-next="${action}">${esc(label)}</button>` : ''}</section>
    ${data.meta.importReview ? `<section class="panel"><h2>University workbook review</h2>${reviewSummary(data.meta.importReview)}</section>` : ''}
    <div class="columns">
      <section class="panel"><h2>Timetable</h2><p>${statusChip()} ${state.schedule ? esc(placedSummary()) : ''}</p>
        ${state.schedule?.published ? `<p class="muted">Last published: ${esc(state.schedule.published.name)} · ${esc(new Date(state.schedule.published.at).toLocaleString('en-GB'))}</p>` : ''}
        ${problems.length ? issueList(problems) : ''}
        <div class="toolbar">
          <a class="btn btn-ghost" href="#/timetable">${icon('calendar-dots')} Open</a>
          ${ds().assignments.length ? `<button type="button" class="btn btn-ghost" data-next="generate">${icon('magic-wand')} Generate</button>` : ''}
          ${state.schedule ? `<button type="button" class="btn btn-ghost" data-next="export">${icon('export')} Export</button><button type="button" class="btn btn-ghost" data-next="absence">${icon('user-minus')} Teacher absent</button>` : ''}
        </div></section>
      <section class="panel"><h2>Data checks</h2>
        ${errors.length || warnings.length ? issueList([...errors, ...warnings], 6) : `<p>${icon('check-circle')} No problems found in the data.</p>`}
        <p class="counts">${[['teachers', 'teacher'], ['courses', 'course'], ['sections', 'section'], ['rooms', 'room'], ['assignments', 'allocation']].map(([k, n]) => `<a href="#/data/${k === 'assignments' ? 'allocations' : k}">${plural(data[k].length, n)}</a>`).join(' · ')}</p></section>
    </div>
    ${report.length ? `<section class="panel"><h2>Quality</h2><ul class="rows">${report.map((line) => `<li class="row"><div><b>${esc(line.question)}</b><small>${esc(line.summary)}</small></div><span class="chip is-${word[line.rating][1]}">${word[line.rating][0]}</span></li>`).join('')}</ul><a class="btn btn-ghost btn-sm" href="#/timetable/quality">See who is affected</a></section>` : ''}`;
  on(root, 'click', '[data-next]', (button) => {
    const next = button.dataset.next;
    if (next === 'generate') openGenerate();
    else if (next === 'import') openImport();
    else if (next === 'publish') openPublish();
    else if (next === 'export') openExport();
    else if (next === 'absence') openAbsence('teacher');
    else location.hash = next === 'problems' ? '#/timetable/problems' : '#/timetable';
  });
}
