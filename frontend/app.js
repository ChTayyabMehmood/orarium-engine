/* ORARIUM — Timetable Studio application shell and views.
 * Vanilla ES modules, no build step. */

import {
  state, loadState, resetState, clearDataset, persist, validateDataset, scheduleSummary,
  assignedHoursByTeacher, assignedHoursBySection, assignmentCountByCourse, roomCandidatesFor,
  upsertEntity, deleteEntity, upsertAssignment, setSchedule,
  updateSettings, updateConstraints, compileSolveRequest, compileEngineProblem,
  normalizeScheduleResponse, exportCSV, examplePayload, importJSON, detectImportKind,
  normalizeDataset,
  isScheduleStale, datasetSignature, makeId, slotId, slotTime, labWindows, blockedWindows, onPersist,
} from './js/store.mjs';
import { generateSchedule, repairBlockedLocks, expandSessions, validateSessions } from './js/scheduler.mjs';
import {
  parseCSVRows, rowsToAssignments, applyAvailabilityRows, sheetWithHeaders,
  ASSIGNMENT_TEMPLATE, ASSIGNMENT_TEMPLATE_ROWS, AVAILABILITY_TEMPLATE, AVAILABILITY_TEMPLATE_ROWS,
} from './js/csv.mjs';
import { api, STATUS_LABELS, readSheets, buildWorkbook, XLSX_TYPE } from './js/api.mjs';
import { acceptCandidate, changedSessions, lockedSessions, requestRegeneration, toPlacement, keyText } from './js/schedule-ops.mjs';
import { PRIORITY_ITEMS, PRIORITY_LEVELS, PRIORITY_PRESETS, priorityValue, activePreset } from './js/priorities.mjs';
import { qualityMetrics, QUALITY_LABELS } from './js/quality.mjs';
import { timetableGrids, workbookSheets } from './js/exports.mjs';
import { openVersionHistory, createAutosave } from './js/versions-view.mjs';
import { parseTeachingGrid } from './js/grid.mjs';
import {
  $, $$, esc, attr, icon, num, initials, colorFor, relativeTime, toast,
  openDrawer, openModal, closeOverlay, confirmDialog, downloadFile, copyText,
  typeChip, emptyState, pageHeader,
} from './js/ui.mjs';

const ROUTES = new Set(['overview', 'teachers', 'rooms', 'courses', 'sections', 'assignments', 'generate', 'timetable']);
const ROUTE_LABELS = {
  overview: 'Overview', teachers: 'Teachers', rooms: 'Rooms & labs', courses: 'Courses',
  sections: 'Sections', assignments: 'Assignments', generate: 'Generate', timetable: 'Timetable',
};

const ui = {
  route: null,
  focusKey: null,
  teachers: { q: '', role: 'all' },
  rooms: { q: '', type: 'all' },
  courses: { q: '', type: 'all' },
  sections: { q: '', program: 'all' },
  assignments: { q: '', section: 'all', teacher: 'all' },
  timetable: { mode: 'section', entity: { section: null, teacher: null, room: null }, day: null },
  sort: {
    teachers: { key: 'name', dir: 1 },
    courses: { key: 'code', dir: 1 },
    assignments: { key: 'course', dir: 1 },
  },
  filterTimer: null,
  focusCaret: null,
  generate: { payloadTab: 'run', running: false, result: null, log: [], source: null, failure: null, preflight: null, startedAt: 0 },
  import: { raw: '', kind: 'auto', mode: 'merge' },
};

const route = () => {
  const value = location.hash.replace(/^#\/?/, '').split('?')[0];
  return ROUTES.has(value) ? value : 'overview';
};
const go = (next) => {
  if (location.hash === `#/${next}`) render();
  else location.hash = `#/${next}`;
};
const ds = () => state.dataset;
const validation = () => validateDataset(ds());
const scheduleStatsFallback = () => scheduleSummary();
const programOf = (section) => section.program || section.label.split(/[\s-]/)[0] || 'Other';
const sourceLabel = (source) => ({ mock: 'Local preview', api: 'Solver API', repair: 'Repair run' }[source] || 'Local preview');
const assignmentCountFor = (sectionId) => ds().assignments.filter((a) => a.sectionIds.includes(sectionId)).length;
const statusLabel = (type) => ({
  TEACHER_CLASH: 'Teacher double-booked', ROOM_CLASH: 'Room double-booked', SECTION_CLASH: 'Section double-booked',
  BLOCKED: 'Blocked slot used', TEACHER_UNAVAILABLE: 'Teacher unavailable', ROOM_UNAVAILABLE: 'Room unavailable',
  ROOM_TYPE: 'Wrong room type', ROOM_CAPACITY: 'Room too small', ROOM_LOCK: 'Room lock ignored',
  ROOM_FEATURE: 'Missing room feature', LAB_WINDOW: 'Lab outside window', LAB_DURATION: 'Lab is not 3 hours',
  NON_CONTIGUOUS: 'Non-contiguous block', SECTION_DAYS: 'Too many section days',
  OFFERING_MISSING: 'Session has no offering', OFFERING_COURSE_MISMATCH: 'Offering course mismatch',
  OFFERING_TEACHER_MISMATCH: 'Offering teacher mismatch', OFFERING_SECTION_MISMATCH: 'Offering section mismatch',
  SECTION_DAILY_LOAD: 'Section day overloaded', TEACHER_WEEKLY_CAP: 'Teacher weekly cap', TEACHER_DAILY_LOAD: 'Teacher day overloaded',
  MISSING_ROOM: 'Missing room', UNSCHEDULED: 'Unscheduled session',
  TEACHER_LAB_UNAVAILABLE: 'Teacher unavailable for labs', TEACHER_THEORY_UNAVAILABLE: 'Teacher unavailable for theory',
  TEACHER_OVERLAP: 'Teacher double-booked', ROOM_OVERLAP: 'Room double-booked', SECTION_OVERLAP: 'Section double-booked',
}[type] || type.replaceAll('_', ' ').toLowerCase());

/* ------------------------------------------------------------------ */
/* Boot                                                                */
/* ------------------------------------------------------------------ */
async function boot() {
  if (location.protocol === 'file:') {
    $('#view').innerHTML = `<div class="view-anim">${pageHeader({
      kicker: 'Local file detected',
      title: 'The studio needs a local server',
      body: 'Browsers block ES modules and JSON fetches from file:// URLs. Start the included launcher, then open the address it prints.',
    })}<div class="alert is-warn">${icon('warning-circle')}<div><b>Run this from the project folder:</b><span><code>python3 run_frontend.py</code> — then open <code>http://127.0.0.1:8000/frontend/</code>.</span></div></div></div>`;
    return;
  }
  try {
    await loadState();
    onPersist(createAutosave());
    ensureScrim();
    wireGlobal();
    if (!location.hash) location.hash = '#/overview';
    render();
    if (state.source === 'recovered') toast('Restored your latest saved work', 'info', 'Recovered from the local version history.');
  } catch (err) {
    console.error(err);
    $('#view').innerHTML = `<div class="view-anim">${pageHeader({
      kicker: 'Startup error',
      title: 'Could not open the studio',
      body: 'The seed dataset could not be loaded. Serve this folder with a local web server, then refresh.',
    })}<div class="alert is-warn">${icon('warning-circle')}<div><b>${esc(err.message || 'Unknown error')}</b><span>Run <code>python3 -m http.server 8000</code> from the project root and open <code>/frontend/</code>.</span></div></div></div>`;
  }
}

function ensureScrim() {
  if ($('#railScrim')) return;
  const scrim = document.createElement('div');
  scrim.id = 'railScrim';
  scrim.className = 'rail-scrim';
  scrim.addEventListener('click', closeMobileNav);
  document.body.appendChild(scrim);
}

function wireGlobal() {
  window.addEventListener('hashchange', () => {
    closeOverlay();
    closeMobileNav();
    render();
    window.scrollTo({ top: 0, behavior: 'instant' });
  });

  $('#quickImportTop')?.addEventListener('click', openQuickImport);
  $('#quickImportRail')?.addEventListener('click', openQuickImport);
  $('#settingsRail')?.addEventListener('click', openSettings);
  $('#generateTop')?.addEventListener('click', () => go('generate'));
  $('#mobileMenu')?.addEventListener('click', toggleMobileNav);
  $('#termSwitch')?.addEventListener('click', openTermMenu);
  $('#profileBtn')?.addEventListener('click', openTermMenu);
  $$('.nav-item').forEach((a) => a.addEventListener('click', () => {
    if (window.innerWidth <= 1024) closeMobileNav();
  }));

  document.addEventListener('click', handleAction);
  document.addEventListener('input', handleFilterInput);
  document.addEventListener('change', handleChange);
}

function toggleMobileNav() {
  const rail = $('#rail');
  const open = !rail.classList.contains('is-open');
  rail.classList.toggle('is-open', open);
  $('#mobileMenu')?.setAttribute('aria-expanded', String(open));
  $('#railScrim')?.classList.toggle('is-visible', open);
  document.body.classList.toggle('nav-open', open);
}
function closeMobileNav() {
  $('#rail')?.classList.remove('is-open');
  $('#mobileMenu')?.setAttribute('aria-expanded', 'false');
  $('#railScrim')?.classList.remove('is-visible');
  document.body.classList.remove('nav-open');
}

/* ------------------------------------------------------------------ */
/* Shell                                                               */
/* ------------------------------------------------------------------ */
function updateShell() {
  const v = validation();
  const schedule = state.schedule;
  const scheduled = schedule?.sessions?.length || 0;
  $('#railTerm').textContent = ds().meta.term || 'Untitled term';
  $('#railInstitution').textContent = ds().meta.institution || 'Timetable studio';
  $('#crumbCurrent').textContent = ROUTE_LABELS[ui.route] || 'Overview';
  document.title = `${ROUTE_LABELS[ui.route] || 'Overview'} · ORARIUM`;

  $$('.nav-item').forEach((a) => a.classList.toggle('is-active', a.dataset.route === ui.route));
  const badge = (id, value) => { const el = $(id); if (el) el.textContent = value; };
  badge('#navOverviewBadge', `${v.readiness}%`);
  badge('#navTimetableBadge', schedule ? `${scheduled}` : '—');
  badge('#navAssignmentBadge', `${ds().assignments.length}`);
  badge('#navTeacherBadge', `${ds().teachers.length}`);
  badge('#navRoomBadge', `${ds().rooms.length}`);
  badge('#navCourseBadge', `${ds().courses.length}`);
  badge('#navSectionBadge', `${ds().sections.length}`);

  const ring = $('#railRing');
  if (ring) {
    ring.style.setProperty('--value', v.readiness);
    const value = ring.querySelector('span');
    if (value) value.textContent = `${v.readiness}`;
  }
  $('#railReadinessText').textContent = v.errors.length
    ? `${v.errors.length} blocking ${v.errors.length === 1 ? 'issue' : 'issues'}`
    : v.warnings.length ? `${v.warnings.length} advisory ${v.warnings.length === 1 ? 'note' : 'notes'}` : 'Ready to solve';
  $('#railReadinessText').title = v.errors.map((e) => e.message).concat(v.warnings.map((w) => w.message)).slice(0, 6).join('\n');

  const generateButton = $('#generateTop');
  if (generateButton) generateButton.classList.toggle('has-dot', isScheduleStale());
}

/* ------------------------------------------------------------------ */
/* Render                                                              */
/* ------------------------------------------------------------------ */
function render(options = {}) {
  const current = route();
  if (!ROUTES.has(current)) { go('overview'); return; }
  const changedRoute = ui.route !== current;
  ui.route = current;
  updateShell();
  const root = $('#view');
  const html = renderView(current);
  root.innerHTML = `<div class="view-anim">${html}</div>`;
  root.querySelector('.view-anim')?.classList.toggle('view-anim', !options.instant);
  if (options.focusKey) ui.focusKey = options.focusKey;
  if (ui.focusKey) {
    const el = document.querySelector(`[data-filter="${ui.focusKey}"]`);
    if (el) {
      el.focus();
      if (typeof el.setSelectionRange === 'function' && el.value) {
        const pos = ui.focusCaret == null ? el.value.length : Math.min(ui.focusCaret, el.value.length);
        try { el.setSelectionRange(pos, pos); } catch { /* select elements */ }
      }
    }
    ui.focusKey = null;
    ui.focusCaret = null;
  }
  if (changedRoute) window.scrollTo({ top: 0, behavior: options.instant ? 'instant' : 'smooth' });
}

function renderView(name) {
  switch (name) {
    case 'teachers': return renderTeachers();
    case 'rooms': return renderRooms();
    case 'courses': return renderCourses();
    case 'sections': return renderSections();
    case 'assignments': return renderAssignments();
    case 'generate': return renderGenerate();
    case 'timetable': return renderTimetable();
    default: return renderOverview();
  }
}

/* ------------------------------------------------------------------ */
/* Overview                                                            */
/* ------------------------------------------------------------------ */
function renderOverview() {
  const v = validation();
  const schedule = state.schedule;
  const sessions = schedule?.sessions || [];
  const stats = schedule?.stats || scheduleSummary() || { sessions: 0, gaps: 0, maxDailyLoad: 0, unassigned: 0 };
  const week = weekLoads(sessions);
  const maxWeek = Math.max(1, ...week.values());
  const dayEntries = [...week.entries()];
  const busiestDay = dayEntries.reduce((a, b) => (b[1] > a[1] ? b : a), dayEntries[0] || ['—', 0]);
  const quietestDay = dayEntries.reduce((a, b) => (b[1] < a[1] ? b : a), dayEntries[0] || ['—', 0]);
  const roomsUsed = new Set(sessions.map((s) => s.roomId).filter(Boolean)).size;
  const protectedWindows = (ds().timeGrid.blocked || []).map((w) => `${w.day} ${slotTime(ds().timeGrid, w.slots[0]).start}`).join(' · ');
  const issues = buildIssues(v, sessions);
  const programs = [...new Set(ds().sections.map(programOf))].sort();

  return `
    ${pageHeader({
      kicker: `${ds().meta.term || 'Term'} · ${ds().meta.institution || 'Timetable studio'}`,
      title: 'Timetable overview',
      body: 'Shape the term, check the data, then let the solver resolve rooms, teachers and sections into one weekly pattern.',
      meta: `<span>${ds().meta.name || 'Untitled dataset'}</span><span class="dot"></span><span>${sessions.length} scheduled blocks</span><span class="dot"></span><span>${relativeTime(schedule?.generatedAt)}</span>`,
      actions: `<button class="btn btn-ghost" type="button" data-action="open-quick-import">${icon('upload-simple')} Quick JSON</button>
        <button class="btn btn-primary" type="button" data-action="open-generate">${icon('magic-wand')} Generate timetable</button>`,
    })}

    <div class="kpi-grid">
      ${kpi('Sections', num(ds().sections.length), `${programs.length} programs · ${num(ds().sections.reduce((n, s) => n + Number(s.strength || 0), 0))} students`, 'stack')}
      ${kpi('Teachers', num(ds().teachers.length), `${ds().teachers.filter((t) => t.role === 'visiting').length} visiting · ${ds().teachers.filter((t) => t.role !== 'visiting').length} regular`, 'users-three')}
      ${kpi('Rooms & labs', num(ds().rooms.length), `${ds().rooms.filter((r) => r.type === 'lecture').length} lecture · ${ds().rooms.filter((r) => r.type === 'lab').length} lab`, 'door-open')}
      ${kpi('Assignments', num(ds().assignments.length), `${ds().courses.length} courses in the catalogue`, 'tree-structure')}
      ${kpi('Scheduled blocks', schedule ? num(sessions.length) : '—', schedule ? `${stats.contactHours || 0} contact hours` : 'No run yet', 'calendar-check', { accent: true })}
      ${kpi('Readiness', `${v.readiness}%`, v.errors.length ? `${v.errors.length} blocking issues` : 'Data is solve-ready', 'seal-check', { warning: v.errors.length > 0 })}
    </div>

    <div class="dash-grid">
      <div class="panel span-7">
        <div class="panel-head"><div><h3>Term readiness</h3><p>Six checks before the next solve.</p></div><span class="status-chip ${v.errors.length ? 'is-warn' : 'is-ok'}"><span class="status-dot"></span>${v.errors.length ? 'Needs attention' : 'Ready'}</span></div>
        <div class="panel-body">
          <div class="readiness-big">
            <div class="big-ring" style="--value:${v.readiness}"><span>${v.readiness}%</span></div>
            <div><b>${v.errors.length ? 'A few things need a look.' : 'Everything needed is in place.'}</b><p>${v.errors.length ? v.errors[0].message : 'Entities, assignments and room capacity have passed the structural checks.'}</p></div>
          </div>
          <div class="check-list">
            ${v.checks.map((c) => `<div class="check-row ${c.ok ? 'is-ok' : 'is-warn'}">
              <span class="check-mark">${icon(c.ok ? 'check' : 'warning')}</span>
              <div class="check-copy"><b>${esc(c.label)}</b><span>${esc(c.detail)}</span></div>
            </div>`).join('')}
          </div>
        </div>
      </div>

      <div class="panel span-5">
        <div class="panel-head"><div><h3>Weekly load</h3><p>Contact hours placed on each teaching day.</p></div><span class="mono muted">${schedule ? 'current run' : 'no run'}</span></div>
        <div class="panel-body">
          <div class="bars">
            ${ds().timeGrid.days.map((day) => {
              const h = week.get(day) || 0;
              return `<div class="bar-col"><b>${h ? `${h}h` : ''}</b><div class="bar-track"><div class="bar-fill" style="height:${Math.max(3, (h / maxWeek) * 100)}%"></div></div><small>${esc(day)}</small></div>`;
            }).join('')}
          </div>
          <div class="bars-legend"><span>${sessions.length ? `${sessions.length} blocks` : 'Generate to populate'}</span><span>${schedule ? `${stats.gaps ?? 0} idle slots` : '—'}</span></div>
          <div class="divider"></div>
          <div class="panel-list">
            <div class="panel-list-row"><span class="muted">Busiest day</span><b>${esc(busiestDay[0])} · ${num(busiestDay[1])}h</b></div>
            <div class="panel-list-row"><span class="muted">Quietest day</span><b>${esc(quietestDay[0])} · ${num(quietestDay[1])}h</b></div>
            <div class="panel-list-row"><span class="muted">Rooms in use</span><b>${num(roomsUsed)} / ${num(ds().rooms.length)}</b></div>
            <div class="panel-list-row"><span class="muted">Protected windows</span><b class="mono" style="font-size:9px">${esc(protectedWindows || 'none')}</b></div>
          </div>
        </div>
      </div>

      <div class="panel span-7">
        <div class="panel-head"><div><h3>Needs attention</h3><p>Structural issues and hard-constraint findings.</p></div><button class="link-btn" type="button" data-action="open-route" data-route="assignments">Review assignments ${icon('arrow-right')}</button></div>
        <div class="panel-body">
          ${issues.length ? `<div class="issue-list">${issues.slice(0, 7).map((issue) => `<div class="issue-item ${issue.level === 'error' ? 'is-error' : 'is-warn'}">${icon(issue.level === 'error' ? 'warning-circle' : 'warning')}<div><b>${esc(issue.title)}</b>${issue.detail ? `<span>${esc(issue.detail)}</span>` : ''}</div></div>`).join('')}</div>` : `<div class="alert is-ok">${icon('check-circle')}<div><b>No blockers found.</b><span>The dataset is ready for a solve run.</span></div></div>`}
        </div>
        ${issues.length > 7 ? `<div class="panel-foot"><span class="mono muted">${issues.length - 7} more issues in the dataset</span><button class="link-btn" type="button" data-action="open-route" data-route="teachers">Inspect entities</button></div>` : ''}
      </div>

      <div class="panel span-5">
        <div class="panel-head"><div><h3>Latest run</h3><p>${schedule ? `${sourceLabel(schedule.source)} · ${relativeTime(schedule.generatedAt)}` : 'No timetable generated yet.'}</p></div>${schedule ? `<span class="status-chip ${(schedule.violations || []).length || (schedule.unassigned || []).length || isScheduleStale() ? 'is-warn' : 'is-ok'}"><span class="status-dot"></span>${isScheduleStale() ? 'out of date' : (schedule.violations || []).length || (schedule.unassigned || []).length ? 'needs attention' : 'local checks passed'}</span>` : ''}</div>
        <div class="panel-body">
          ${schedule ? `
            <div class="run-stats">
              <div class="run-stat"><b>${num(sessions.length)}</b><span>blocks</span></div>
              <div class="run-stat"><b>${num(stats.contactHours || 0)}</b><span>hours</span></div>
              <div class="run-stat"><b>${num(stats.maxDailyLoad || 0)}</b><span>peak/day</span></div>
              <div class="run-stat"><b>${num(stats.gaps ?? 0)}</b><span>gaps</span></div>
              <div class="run-stat"><b>${num((schedule.violations || []).length)}</b><span>clashes</span></div>
            </div>
            <div class="inline-actions" style="margin-top:14px">
              <button class="btn btn-ink btn-sm" type="button" data-action="open-route" data-route="timetable">${icon('calendar-dots')} Open timetable</button>
              <button class="btn btn-ghost btn-sm" type="button" data-action="open-generate">${icon('arrows-clockwise')} Re-run</button>
            </div>
            ${isScheduleStale() ? `<div class="alert is-warn" style="margin-top:12px">${icon('warning')}<div><b>Dataset changed since this run.</b><span>Re-generate to verify the current entities.</span></div></div>` : ''}
          ` : emptyState({ icon: 'calendar-dots', title: 'No weekly pattern yet', body: 'The studio has the entities. Generate a timetable to resolve rooms, teachers and sections.', action: `<button class="btn btn-primary btn-sm" type="button" data-action="open-generate">${icon('magic-wand')} Generate timetable</button>` })}
        </div>
      </div>

      <div class="panel span-12">
        <div class="panel-head"><div><h3>Term composition</h3><p>Sections and assignments by program.</p></div><span class="mono muted">${ds().assignments.length} assignments total</span></div>
        <div class="panel-body">
          <div class="three-col">
            ${programs.map((program) => {
              const sections = ds().sections.filter((s) => programOf(s) === program);
              const assignments = ds().assignments.filter((a) => a.sectionIds.some((sid) => sections.some((s) => s.id === sid)));
              const hours = assignments.reduce((n, a) => n + (ds().courses.find((c) => c.id === a.courseId)?.contactHours || 0), 0);
              return `<div class="panel-list-row" style="border:1px solid var(--line);border-radius:9px;padding:12px;background:var(--paper-2)">
                <div><b>${esc(program)}</b><small>${sections.length} sections · ${assignments.length} assignments</small></div>
                <span class="chip is-cobalt">${hours}h</span>
              </div>`;
            }).join('') || '<span class="muted">No programs yet.</span>'}
          </div>
        </div>
      </div>
    </div>
  `;
}

function kpi(label, value, sub, glyph, opts = {}) {
  return `<div class="kpi ${opts.accent ? 'is-accent' : ''} ${opts.warning ? 'is-warning' : ''}">
    <div class="kpi-label">${esc(label)}</div>
    <div class="kpi-value">${esc(value)}</div>
    <div class="kpi-sub">${icon(glyph)} ${esc(sub)}</div>
  </div>`;
}

function sortHeader(view, key, label) {
  const s = ui.sort[view];
  const active = s.key === key;
  const aria = active ? (s.dir === 1 ? 'ascending' : 'descending') : 'none';
  return `<th aria-sort="${aria}"><button class="th-sort" type="button" data-action="sort-table" data-view="${view}" data-key="${key}" aria-label="Sort by ${attr(label)}">${esc(label)}${icon(active ? (s.dir === 1 ? 'caret-up' : 'caret-down') : 'caret-down')}</button></th>`;
}

function sortRows(rows, view, accessors) {
  const s = ui.sort[view];
  const get = accessors[s.key] || (() => '');
  return [...rows].sort((a, b) => {
    const av = get(a), bv = get(b);
    const an = Number(av), bn = Number(bv);
    const cmp = (av !== '' && bv !== '' && Number.isFinite(an) && Number.isFinite(bn))
      ? an - bn
      : String(av).localeCompare(String(bv));
    return cmp * s.dir;
  });
}

function weekLoads(sessions) {
  const map = new Map(ds().timeGrid.days.map((d) => [d, 0]));
  sessions.forEach((s) => { if (s.day) map.set(s.day, (map.get(s.day) || 0) + Number(s.duration || s.slots?.length || 0)); });
  return map;
}

function buildIssues(v, sessions) {
  const issues = [];
  v.errors.forEach((e) => issues.push({ level: 'error', title: e.message, detail: e.detail }));
  v.warnings.forEach((w) => issues.push({ level: 'warn', title: w.message, detail: w.detail }));
  if (state.schedule) {
    (state.schedule.violations || []).slice(0, 12).forEach((x) => issues.push({ level: 'error', title: statusLabel(x.type), detail: [x.teacher, x.room, x.section, x.day, x.key].filter(Boolean).join(' · ') }));
    if ((state.schedule.unassigned || []).length) issues.push({ level: 'error', title: `${state.schedule.unassigned.length} sessions could not be placed`, detail: 'Relax the day policy or repair the affected assignments.' });
    if (isScheduleStale()) issues.push({ level: 'warn', title: 'Schedule is out of date', detail: 'Entities changed after the last run.' });
  }
  return issues;
}

/* ------------------------------------------------------------------ */
/* Teachers                                                            */
/* ------------------------------------------------------------------ */
function renderTeachers() {
  const v = validation();
  const loads = assignedHoursByTeacher();
  const f = ui.teachers;
  const filtered = ds().teachers.filter((t) => {
    if (f.role !== 'all' && t.role !== f.role) return false;
    const hay = `${t.name} ${t.id} ${t.role}`.toLowerCase();
    return !f.q || hay.includes(f.q.toLowerCase());
  });
  const rows = sortRows(filtered, 'teachers', {
    name: (t) => t.name.toLowerCase(),
    role: (t) => t.role,
    load: (t) => loads.get(t.id) || 0,
    hard: (t) => (t.hardUnavailable || []).reduce((n, w) => n + w.slots.length, 0),
    prefs: (t) => Number(Boolean(t.soft?.avoidEarly)) + Number(Boolean(t.soft?.avoidLate)) + (t.soft?.avoidDays || []).length + (t.soft?.preferDays || []).length,
  });

  return `
    ${pageHeader({
      kicker: 'Entity management',
      title: 'Teachers',
      body: 'Set weekly caps, block hard-unavailable windows, and record soft preferences the solver can trade against.',
      meta: `<span>${ds().teachers.length} teachers</span><span class="dot"></span><span>${loads.size} with assignments</span><span class="dot"></span><span>${v.errors.length} blocking issues</span>`,
      actions: `<button class="btn btn-primary" type="button" data-action="add-teacher">${icon('plus')} Add teacher</button>`,
    })}
    <div class="filter-bar">
      <div class="search">${icon('magnifying-glass')}<input data-filter="teachers.q" value="${attr(f.q)}" placeholder="Search teachers by name or ID…" aria-label="Search teachers" /></div>
      <select data-filter="teachers.role" aria-label="Filter by role">
        <option value="all" ${f.role === 'all' ? 'selected' : ''}>All roles</option>
        <option value="regular" ${f.role === 'regular' ? 'selected' : ''}>Regular</option>
        <option value="visiting" ${f.role === 'visiting' ? 'selected' : ''}>Visiting</option>
      </select>
      <span class="filter-spacer"></span>
      <span class="result-count">${rows.length} shown</span>
    </div>
    <div class="panel table-panel">
      ${rows.length ? `<div class="table-wrap"><table class="data-table">
        <thead><tr>${sortHeader('teachers', 'name', 'Teacher')}${sortHeader('teachers', 'role', 'Role')}${sortHeader('teachers', 'load', 'Weekly load')}${sortHeader('teachers', 'hard', 'Hard blocks')}${sortHeader('teachers', 'prefs', 'Soft preferences')}<th aria-label="Actions"></th></tr></thead>
        <tbody>${rows.map((t) => {
          const load = loads.get(t.id) || 0;
          const pctLoad = Math.min(100, Math.round((load / Math.max(1, t.maxWeeklyHours)) * 100));
          const hardHours = (t.hardUnavailable || []).reduce((n, w) => n + w.slots.length, 0);
          const prefs = [];
          if (t.soft?.avoidEarly) prefs.push('no early');
          if (t.soft?.avoidLate) prefs.push('no late');
          (t.soft?.avoidDays || []).forEach((d) => prefs.push(`avoid ${d}`));
          (t.soft?.preferDays || []).forEach((d) => prefs.push(`prefer ${d}`));
          return `<tr>
            <td data-label="Teacher"><div class="cell-title"><span class="avatar-sm">${esc(initials(t.name))}</span><div><b>${esc(t.name)}</b><span class="mono">${esc(t.id)}</span></div></div></td>
            <td data-label="Role"><span class="role-chip">${esc(t.role)}</span></td>
            <td data-label="Weekly load"><div class="load-meta"><div class="load-bar ${load > t.maxWeeklyHours ? 'is-warn' : ''}"><span style="width:${pctLoad}%"></span></div><small>${load}/${t.maxWeeklyHours}h</small></div></td>
            <td data-label="Hard blocks">${hardHours ? `<span class="chip">${hardHours}h blocked</span>` : '<span class="muted mono" style="font-size:9px">open</span>'}</td>
            <td data-label="Soft preferences"><div class="chip-row">${prefs.slice(0, 4).map((p) => `<span class="chip">${esc(p)}</span>`).join('') || '<span class="muted mono" style="font-size:9px">none</span>'}${prefs.length > 4 ? `<span class="chip is-muted">+${prefs.length - 4}</span>` : ''}</div></td>
            <td class="is-actions"><div class="row-actions"><button class="icon-btn" type="button" data-action="edit-teacher" data-id="${attr(t.id)}" aria-label="Edit ${attr(t.name)}">${icon('pencil-simple')}</button><button class="icon-btn is-danger" type="button" data-action="delete-teacher" data-id="${attr(t.id)}" aria-label="Delete ${attr(t.name)}">${icon('trash')}</button></div></td>
          </tr>`;
        }).join('')}</tbody>
      </table></div>` : emptyState({ icon: 'users-three', title: 'No teachers match', body: 'Clear the filters or add a teacher to the dataset.', action: `<button class="btn btn-primary btn-sm" type="button" data-action="add-teacher">${icon('plus')} Add teacher</button>` })}
    </div>
  `;
}

/* ------------------------------------------------------------------ */
/* Rooms                                                               */
/* ------------------------------------------------------------------ */
function renderRooms() {
  const f = ui.rooms;
  const rooms = ds().rooms.filter((r) => {
    if (f.type !== 'all' && r.type !== f.type) return false;
    const hay = `${r.name} ${r.id} ${(r.features || []).join(' ')} ${r.building}`.toLowerCase();
    return !f.q || hay.includes(f.q.toLowerCase());
  }).sort((a, b) => a.type.localeCompare(b.type) || a.name.localeCompare(b.name));
  const used = new Map();
  (state.schedule?.sessions || []).forEach((s) => { if (s.roomId) used.set(s.roomId, (used.get(s.roomId) || 0) + Number(s.duration || 0)); });

  return `
    ${pageHeader({
      kicker: 'Entity management',
      title: 'Rooms & labs',
      body: 'Model every teaching space, its type, capacity and equipment. Capacity checks run against the largest section assigned to a course.',
      meta: `<span>${ds().rooms.length} spaces</span><span class="dot"></span><span>${ds().rooms.filter((r) => r.type === 'lecture').length} lecture rooms</span><span class="dot"></span><span>${ds().rooms.filter((r) => r.type === 'lab').length} labs</span>`,
      actions: `<button class="btn btn-primary" type="button" data-action="add-room">${icon('plus')} Add room</button>`,
    })}
    <div class="filter-bar">
      <div class="search">${icon('magnifying-glass')}<input data-filter="rooms.q" value="${attr(f.q)}" placeholder="Search rooms, features or buildings…" aria-label="Search rooms" /></div>
      <select data-filter="rooms.type" aria-label="Filter by room type">
        <option value="all" ${f.type === 'all' ? 'selected' : ''}>All types</option>
        <option value="lecture" ${f.type === 'lecture' ? 'selected' : ''}>Lecture rooms</option>
        <option value="lab" ${f.type === 'lab' ? 'selected' : ''}>Labs</option>
      </select>
      <span class="filter-spacer"></span>
      <span class="result-count">${rooms.length} shown</span>
    </div>
    ${rooms.length ? `<div class="room-grid" style="margin-top:10px">
      ${rooms.map((r) => `<article class="room-card">
        <div class="room-card-top">
          <div><h3>${esc(r.name)}</h3><div class="room-type">${typeChip(r.type)}</div></div>
          <div class="room-actions"><button class="icon-btn" type="button" data-action="edit-room" data-id="${attr(r.id)}" aria-label="Edit ${attr(r.name)}">${icon('pencil-simple')}</button><button class="icon-btn is-danger" type="button" data-action="delete-room" data-id="${attr(r.id)}" aria-label="Delete ${attr(r.name)}">${icon('trash')}</button></div>
        </div>
        <div class="room-metrics">
          <div><b>${num(r.capacity)}</b><small>seats</small></div>
          <div><b>${num(used.get(r.id) || 0)}h</b><small>scheduled</small></div>
          <div><b>${esc(r.building || 'Main')}</b><small>building</small></div>
        </div>
        <div class="room-features">${(r.features || []).length ? r.features.map((f) => `<span class="chip">${esc(f)}</span>`).join('') : '<span class="muted mono" style="font-size:8px">no equipment tags</span>'}</div>
        <div class="room-foot"><small class="mono">${esc(r.id)}</small><span class="mono muted" style="font-size:8px">${r.category || 'standard'}</span></div>
      </article>`).join('')}
    </div>` : emptyState({ icon: 'door-open', title: 'No spaces match', body: 'Add a lecture room or lab, or clear the filters.', action: `<button class="btn btn-primary btn-sm" type="button" data-action="add-room">${icon('plus')} Add room</button>` })}
  `;
}

/* ------------------------------------------------------------------ */
/* Courses                                                             */
/* ------------------------------------------------------------------ */
function renderCourses() {
  const f = ui.courses;
  const counts = assignmentCountByCourse();
  const filtered = ds().courses.filter((c) => {
    if (f.type !== 'all' && c.type !== f.type) return false;
    return !f.q || `${c.code} ${c.title} ${c.requiredRoomType}`.toLowerCase().includes(f.q.toLowerCase());
  });
  const rows = sortRows(filtered, 'courses', {
    code: (c) => c.code.toLowerCase(),
    type: (c) => c.type,
    hours: (c) => Number(c.contactHours) || 0,
    room: (c) => c.requiredRoomType,
    assignments: (c) => counts.get(c.id) || 0,
  });

  return `
    ${pageHeader({
      kicker: 'Entity management',
      title: 'Courses',
      body: 'Courses describe content only. Teachers, sections and weekly timings belong to each assignment (offering), never to the course itself.',
      meta: `<span>${ds().courses.length} courses</span><span class="dot"></span><span>${ds().courses.filter((c) => c.type === 'lab').length} labs</span><span class="dot"></span><span>${ds().courses.reduce((n, c) => n + Number(c.contactHours || 0), 0)} contact hours</span>`,
      actions: `<button class="btn btn-primary" type="button" data-action="add-course">${icon('plus')} Add course</button>`,
    })}
    <div class="filter-bar">
      <div class="search">${icon('magnifying-glass')}<input data-filter="courses.q" value="${attr(f.q)}" placeholder="Search courses by code or title…" aria-label="Search courses" /></div>
      <select data-filter="courses.type" aria-label="Filter by course type">
        <option value="all" ${f.type === 'all' ? 'selected' : ''}>All types</option>
        <option value="lecture" ${f.type === 'lecture' ? 'selected' : ''}>Lectures</option>
        <option value="lab" ${f.type === 'lab' ? 'selected' : ''}>Labs</option>
      </select>
      <span class="filter-spacer"></span>
      <span class="result-count">${rows.length} shown</span>
    </div>
    <div class="panel table-panel">
      ${rows.length ? `<div class="table-wrap"><table class="data-table">
        <thead><tr>${sortHeader('courses', 'code', 'Course')}${sortHeader('courses', 'type', 'Type')}${sortHeader('courses', 'hours', 'Contact')}${sortHeader('courses', 'room', 'Room requirement')}${sortHeader('courses', 'assignments', 'Assignments')}<th aria-label="Actions"></th></tr></thead>
        <tbody>${rows.map((c) => `<tr>
          <td data-label="Course"><div class="cell-title"><div><b>${esc(c.code)}</b><span>${esc(c.title || 'Untitled course')}</span></div></div></td>
          <td data-label="Type">${typeChip(c.type)}</td>
          <td data-label="Contact"><span class="num">${num(c.contactHours)}h</span></td>
          <td data-label="Room requirement"><span class="chip">${esc(c.requiredRoomType === 'none' ? 'online' : c.requiredRoomType)}</span>${(c.requiredFeatures || []).map((f) => `<span class="chip is-muted">${esc(f)}</span>`).join('')}${(c.roomLock || []).length ? `<span class="chip is-warn">locked ${c.roomLock.map(esc).join(', ')}</span>` : ''}</td>
          <td data-label="Assignments"><span class="num">${counts.get(c.id) || 0}</span></td>
          <td class="is-actions"><div class="row-actions"><button class="icon-btn" type="button" data-action="edit-course" data-id="${attr(c.id)}" aria-label="Edit ${attr(c.code)}">${icon('pencil-simple')}</button><button class="icon-btn is-danger" type="button" data-action="delete-course" data-id="${attr(c.id)}" aria-label="Delete ${attr(c.code)}">${icon('trash')}</button></div></td>
        </tr>`).join('')}</tbody>
      </table></div>` : emptyState({ icon: 'book-open-text', title: 'No courses match', body: 'Add a course to start building the catalogue.', action: `<button class="btn btn-primary btn-sm" type="button" data-action="add-course">${icon('plus')} Add course</button>` })}
    </div>
  `;
}

/* ------------------------------------------------------------------ */
/* Sections                                                            */
/* ------------------------------------------------------------------ */
function renderSections() {
  const f = ui.sections;
  const sections = ds().sections.filter((s) => {
    if (f.program !== 'all' && programOf(s) !== f.program) return false;
    return !f.q || `${s.label} ${s.id} ${s.program}`.toLowerCase().includes(f.q.toLowerCase());
  });
  const programs = [...new Set(ds().sections.map(programOf))].sort();
  const grouped = new Map();
  sections.forEach((s) => {
    const p = programOf(s);
    if (!grouped.has(p)) grouped.set(p, []);
    grouped.get(p).push(s);
  });
  const sectionHours = assignedHoursBySection();
  const daysUsed = new Map();
  (state.schedule?.sessions || []).forEach((s) => s.sectionIds.forEach((sid) => {
    if (!daysUsed.has(sid)) daysUsed.set(sid, new Set());
    daysUsed.get(sid).add(s.day);
  }));

  return `
    ${pageHeader({
      kicker: 'Entity management',
      title: 'Sections',
      body: 'Batches are independent of courses and teachers. Student strength is checked against room capacity for every assignment.',
      meta: `<span>${ds().sections.length} sections</span><span class="dot"></span><span>${programs.length} programs</span><span class="dot"></span><span>${ds().sections.reduce((n, s) => n + Number(s.strength || 0), 0)} students</span>`,
      actions: `<button class="btn btn-primary" type="button" data-action="add-section">${icon('plus')} Add section</button>`,
    })}
    <div class="filter-bar">
      <div class="search">${icon('magnifying-glass')}<input data-filter="sections.q" value="${attr(f.q)}" placeholder="Search sections by label or program…" aria-label="Search sections" /></div>
      <select data-filter="sections.program" aria-label="Filter by program">
        <option value="all" ${f.program === 'all' ? 'selected' : ''}>All programs</option>
        ${programs.map((p) => `<option value="${attr(p)}" ${f.program === p ? 'selected' : ''}>${esc(p)}</option>`).join('')}
      </select>
      <span class="filter-spacer"></span>
      <span class="result-count">${sections.length} shown</span>
    </div>
    ${sections.length ? [...grouped.entries()].map(([program, list]) => `
      <div class="program-block">
        <div class="program-head"><h3>${esc(program)}</h3><span>${list.length} ${list.length === 1 ? 'section' : 'sections'}</span></div>
        <div class="section-grid">
          ${list.sort((a, b) => a.label.localeCompare(b.label)).map((s) => `<article class="section-card">
            <div class="section-card-top"><div><h4>${esc(s.label)}</h4><div class="section-sub">${esc(s.id)} · sem ${esc(s.semester)}</div></div><button class="icon-btn" type="button" data-action="edit-section" data-id="${attr(s.id)}" aria-label="Edit ${attr(s.label)}">${icon('pencil-simple')}</button></div>
            <div class="section-stats">
              <div><b>${num(s.strength)}</b><small>students</small></div>
              <div><b>${num(sectionHours.get(s.id) || 0)}h</b><small>weekly</small></div>
              <div><b>${num(assignmentCountFor(s.id))}</b><small>courses</small></div>
              <div><b>${(daysUsed.get(s.id) || new Set()).size || '—'}</b><small>days</small></div>
            </div>
            <div class="section-card-foot"><small>${s.targetDays || 4}-day target</small><button class="icon-btn is-danger" type="button" data-action="delete-section" data-id="${attr(s.id)}" aria-label="Delete ${attr(s.label)}">${icon('trash')}</button></div>
          </article>`).join('')}
        </div>
      </div>`).join('') : emptyState({ icon: 'stack', title: 'No sections match', body: 'Add a section or clear the filters.', action: `<button class="btn btn-primary btn-sm" type="button" data-action="add-section">${icon('plus')} Add section</button>` })}
  `;
}

/* ------------------------------------------------------------------ */
/* Assignments                                                         */
/* ------------------------------------------------------------------ */
function renderAssignments() {
  const f = ui.assignments;
  const courseMap = new Map(ds().courses.map((c) => [c.id, c]));
  const teacherMap = new Map(ds().teachers.map((t) => [t.id, t]));
  const filtered = ds().assignments.filter((a) => {
    if (f.section !== 'all' && !a.sectionIds.includes(f.section)) return false;
    if (f.teacher !== 'all' && a.teacherId !== f.teacher) return false;
    if (!f.q) return true;
    const course = courseMap.get(a.courseId);
    const teacher = teacherMap.get(a.teacherId);
    return `${course?.code} ${course?.title} ${teacher?.name} ${a.id}`.toLowerCase().includes(f.q.toLowerCase());
  });
  const rows = sortRows(filtered, 'assignments', {
    course: (a) => (courseMap.get(a.courseId)?.code || a.courseId).toLowerCase(),
    teacher: (a) => (teacherMap.get(a.teacherId)?.name || a.teacherId).toLowerCase(),
    sections: (a) => a.sectionIds.length,
    type: (a) => courseMap.get(a.courseId)?.type || a.kind || '',
    hours: (a) => Number(courseMap.get(a.courseId)?.contactHours) || 0,
  });
  const pairCount = new Map();
  ds().assignments.forEach((a) => a.sectionIds.forEach((sid) => pairCount.set(`${a.courseId}|${sid}`, (pairCount.get(`${a.courseId}|${sid}`) || 0) + 1)));
  const teacherLoads = assignedHoursByTeacher();
  const summary = { shared: ds().assignments.filter((a) => a.sectionIds.length > 1).length, lecture: 0, lab: 0, warn: 0 };
  ds().assignments.forEach((a) => { const c = ds().courses.find((x) => x.id === a.courseId); if (c?.type === 'lab') summary.lab++; else summary.lecture++; });
  const assignmentIssues = (a) => {
    const warnings = [];
    const course = ds().courses.find((c) => c.id === a.courseId);
    const teacher = ds().teachers.find((t) => t.id === a.teacherId);
    if (!course || !teacher) return [{ level: 'error', text: 'Missing reference' }];
    if (a.sectionIds.some((sid) => (pairCount.get(`${a.courseId}|${sid}`) || 0) > 1)) warnings.push({ level: 'error', text: 'Duplicate course-section' });
    if (!roomCandidatesFor(ds(), course, a.sectionIds, a.studentCount).length) warnings.push({ level: 'error', text: 'No eligible room' });
    if ((teacherLoads.get(a.teacherId) || 0) > teacher.maxWeeklyHours) warnings.push({ level: 'warn', text: 'Teacher over cap' });
    return warnings;
  };
  ds().assignments.forEach((a) => { if (assignmentIssues(a).length) summary.warn++; });

  return `
    ${pageHeader({
      kicker: 'Course planning · (Section, Course, Teacher)',
      title: 'Assignments',
      body: 'Each offering binds a course to a teacher and one or more sections. The same course can run under different teachers for different batches; timings are stored on the offering’s scheduled sessions.',
      meta: `<span>${ds().assignments.length} assignments</span><span class="dot"></span><span>${summary.shared} shared classes</span><span class="dot"></span><span>${summary.warn} need attention</span>`,
      actions: `<button class="btn btn-ghost" type="button" data-action="open-quick-import">${icon('upload-simple')} Bulk import</button><button class="btn btn-primary" type="button" data-action="add-assignment">${icon('plus')} Add assignment</button>`,
    })}
    <div class="assignment-summary">
      <div><b>${ds().assignments.length}</b> <span>assignments</span></div><span class="sep"></span>
      <div><b>${summary.lecture}</b> <span>lecture</span></div><span class="sep"></span>
      <div><b>${summary.lab}</b> <span>lab</span></div><span class="sep"></span>
      <div><b>${summary.shared}</b> <span>shared across sections</span></div>
      ${summary.warn ? `<span class="sep"></span><span class="chip is-warn">${icon('warning')} ${summary.warn} need attention</span>` : ''}
    </div>
    <div class="filter-bar">
      <div class="search">${icon('magnifying-glass')}<input data-filter="assignments.q" value="${attr(f.q)}" placeholder="Search by course, teacher or assignment ID…" aria-label="Search assignments" /></div>
      <select data-filter="assignments.section" aria-label="Filter by section">
        <option value="all" ${f.section === 'all' ? 'selected' : ''}>All sections</option>
        ${ds().sections.map((s) => `<option value="${attr(s.id)}" ${f.section === s.id ? 'selected' : ''}>${esc(s.label)}</option>`).join('')}
      </select>
      <select data-filter="assignments.teacher" aria-label="Filter by teacher">
        <option value="all" ${f.teacher === 'all' ? 'selected' : ''}>All teachers</option>
        ${ds().teachers.map((t) => `<option value="${attr(t.id)}" ${f.teacher === t.id ? 'selected' : ''}>${esc(t.name)}</option>`).join('')}
      </select>
      <span class="filter-spacer"></span>
      <span class="result-count">${rows.length} shown</span>
    </div>
    <div class="panel table-panel">
      ${rows.length ? `<div class="table-wrap"><table class="data-table">
        <thead><tr>${sortHeader('assignments', 'course', 'Course')}${sortHeader('assignments', 'teacher', 'Teacher')}${sortHeader('assignments', 'sections', 'Sections')}${sortHeader('assignments', 'type', 'Type')}${sortHeader('assignments', 'hours', 'Hours')}<th>Checks</th><th aria-label="Actions"></th></tr></thead>
        <tbody>${rows.map((a) => {
          const course = ds().courses.find((c) => c.id === a.courseId) || {};
          const teacher = ds().teachers.find((t) => t.id === a.teacherId) || {};
          const issues = assignmentIssues(a);
          return `<tr class="${issues.some((i) => i.level === 'error') ? 'assignment-row is-warn' : ''}">
            <td data-label="Course"><div class="cell-title"><div><b>${esc(course.code || a.courseId)}</b><span>${esc(course.title || '')}</span></div></div></td>
            <td data-label="Teacher"><div class="cell-title"><span class="avatar-sm">${esc(initials(teacher.name))}</span><div><b>${esc(teacher.name || a.teacherId)}</b><span class="mono">${esc(teacher.role || '')}</span></div></div></td>
            <td data-label="Sections"><div class="assignment-sections">${a.sectionIds.map((sid) => { const s = ds().sections.find((x) => x.id === sid); return `<span class="chip">${esc(s?.label || sid)}</span>`; }).join('')}</div></td>
            <td data-label="Type">${typeChip(course.type || a.kind)}</td>
            <td data-label="Hours"><span class="num">${num(course.contactHours || 0)}h</span></td>
            <td data-label="Checks">${issues.length ? issues.map((i) => `<span class="chip ${i.level === 'error' ? 'is-warn' : ''}">${icon(i.level === 'error' ? 'warning-circle' : 'warning')} ${esc(i.text)}</span>`).join('') : `<span class="chip is-ok">${icon('check')} clear</span>`}</td>
            <td class="is-actions"><div class="row-actions"><button class="icon-btn" type="button" data-action="duplicate-assignment" data-id="${attr(a.id)}" aria-label="Duplicate assignment">${icon('copy')}</button><button class="icon-btn" type="button" data-action="edit-assignment" data-id="${attr(a.id)}" aria-label="Edit assignment">${icon('pencil-simple')}</button><button class="icon-btn is-danger" type="button" data-action="delete-assignment" data-id="${attr(a.id)}" aria-label="Delete assignment">${icon('trash')}</button></div></td>
          </tr>`;
        }).join('')}</tbody>
      </table></div>` : emptyState({ icon: 'tree-structure', title: 'No assignments match', body: 'Assign a course to a teacher and section, or bulk import a full dataset.', action: `<button class="btn btn-primary btn-sm" type="button" data-action="add-assignment">${icon('plus')} Add assignment</button>` })}
    </div>
  `;
}

/* ------------------------------------------------------------------ */
/* Generate                                                            */
/* ------------------------------------------------------------------ */
function renderGenerate() {
  const request = compileSolveRequest(ds(), state.settings);
  const engineProblem = compileEngineProblem(ds());
  const blocks = expandSessions(ds()).length;
  const v = validation();
  const tab = ui.generate.payloadTab;
  const result = ui.generate.result || state.schedule;
  const stats = result?.stats || null;
  const stale = isScheduleStale();
  const payload = tab === 'engine' ? engineProblem : request;

  return `
    ${pageHeader({
      kicker: 'Solver',
      title: 'Generate',
      body: 'Create a browser preview or connect a solver API to generate a timetable.',
      actions: `<button class="btn btn-ghost" type="button" data-action="open-quick-import">${icon('upload-simple')} Import data</button><button class="btn btn-ghost" type="button" data-action="edit-grid">${icon('clock')} Teaching hours</button><button class="btn btn-ghost" type="button" data-action="open-settings">${icon('gear')} Settings</button>`,
    })}
    <div class="generate-hero">
      <div>
        <p class="kicker">Weekly pattern · ${esc(ds().meta.term || 'Term')}</p>
        <h2>Turn the dataset into a week that works.</h2>
        <p>Every assignment, teacher window, room capacity and break is compiled into one request. The local preview scheduler runs in the browser; the same payload is ready for your solver API.</p>
        <div class="hero-actions">
          <button class="btn btn-signal" type="button" data-action="run-generate" ${ui.generate.running ? 'disabled' : ''}>${icon(ui.generate.running ? 'circle-notch' : 'magic-wand')} ${ui.generate.running ? 'Solving…' : 'Generate timetable'}</button>
          <button class="btn btn-ghost" style="color:var(--rail-ink);border-color:#4b473c" type="button" data-action="open-timetable">${icon('calendar-dots')} Open timetable</button>
        </div>
        <div class="hero-note">${icon('info')} ${state.settings.mode === 'api' ? `POST ${esc(state.settings.endpoint || '/api/solve')}` : 'Local preview · no network required'}</div>
      </div>
      <div class="hero-side">
        <div class="hero-stat"><span>Assignments</span><b>${num(ds().assignments.length)}</b></div>
        <div class="hero-stat"><span>Sessions to place</span><b>${num(blocks)}</b></div>
        <div class="hero-stat"><span>Readiness</span><b class="${v.errors.length ? '' : 'is-signal'}">${v.readiness}%</b></div>
        <div class="hero-stat"><span>Last run</span><b>${state.schedule ? relativeTime(state.schedule.generatedAt) : '—'}</b></div>
        ${stale && state.schedule ? `<div class="hero-note">${icon('warning')} Dataset changed since last run</div>` : ''}
      </div>
    </div>

    ${ui.generate.running ? `<div class="alert is-info solve-progress" role="status">${icon('circle-notch')}<div><b>Solving… <span id="solveElapsed">0</span> s of a ${esc(state.settings.timeLimitSec)} s search budget</b><span>The current timetable stays unchanged until a verified result is ready.</span></div></div>` : ''}
    ${renderFailure()}
    ${renderPreflight()}
    ${state.schedule?.lockedSessions?.length ? `<div class="alert is-info">${icon('lock')}<div><b>${state.schedule.lockedSessions.length} locked session(s) will be kept exactly where they are.</b><span>Locks require the Solver API. Manage them under Timetable → Regenerate selection.</span></div></div>` : ''}

    <div class="generate-grid">
      <section class="panel run-config">
        <h3>Run configuration</h3>
        <p>The local preview runs in your browser. API mode sends the request to a configured solver endpoint.</p>
        ${state.settings.mode === 'mock' ? '<div class="alert is-info"><div><b>Preview mode</b><span>This uses the browser scheduler. It does not run the Python hybrid engine.</span></div></div>' : '<div class="alert is-info"><div><b>Solver API</b><span>The local launcher provides the Python hybrid solver at /api/solve.</span></div></div>'}
        <div class="config-block">
          <div class="config-label"><span>Solver mode</span><span class="config-value">${state.settings.mode === 'api' ? 'API' : 'LOCAL'}</span></div>
          <div class="seg" role="group" aria-label="Solver mode">
            <button type="button" class="${state.settings.mode === 'mock' ? 'is-active' : ''}" data-action="solver-mode" data-mode="mock">Local preview</button>
            <button type="button" class="${state.settings.mode === 'api' ? 'is-active' : ''}" data-action="solver-mode" data-mode="api">Solver API</button>
          </div>
          ${state.settings.mode === 'api' ? `<div class="mini-field" style="margin-top:9px"><label for="solverEndpoint">Endpoint</label><input id="solverEndpoint" data-setting="endpoint" value="${attr(state.settings.endpoint)}" placeholder="/api/solve" /></div>` : ''}
        </div>
        <div class="config-block">
          <div class="config-label"><span>Search budget</span><span class="config-value">seed ${esc(state.settings.seed)}</span></div>
          <div class="config-row">
            <div class="mini-field"><label for="solverTime">Time limit (s)</label><input id="solverTime" type="number" min="5" max="300" data-setting="timeLimitSec" value="${esc(state.settings.timeLimitSec)}" /></div>
            <div class="mini-field"><label for="solverSeed">Seed</label><input id="solverSeed" type="number" data-setting="seed" value="${esc(state.settings.seed)}" /></div>
          </div>
          <div class="config-hint">The local scheduler is deterministic for a given seed and dataset.</div>
        </div>
        <div class="config-block">
          <div class="config-label"><span>Day policy</span><span class="config-value">${ds().constraints.minDaysPerSection}–${ds().constraints.maxDaysPerSection} days</span></div>
          <div class="config-row">
            <div class="mini-field"><label for="minDays">Preferred minimum days</label><input id="minDays" type="number" min="1" max="${ds().timeGrid.days.length}" data-constraint="minDaysPerSection" value="${esc(ds().constraints.minDaysPerSection)}" /></div>
            <div class="mini-field"><label for="maxDays">Max days</label><input id="maxDays" type="number" min="1" max="${ds().timeGrid.days.length}" data-constraint="maxDaysPerSection" value="${esc(ds().constraints.maxDaysPerSection)}" /></div>
          </div>
          <div class="config-row" style="margin-top:8px">
            <div class="mini-field"><label for="maxDaily">Max section hours/day</label><input id="maxDaily" type="number" min="3" max="9" data-constraint="maxDailyHours" value="${esc(ds().constraints.maxDailyHours)}" /></div>
            <div class="mini-field"><label for="gapTarget">Idle gap target</label><input id="gapTarget" type="number" min="0" max="4" data-constraint="gapTarget" value="${esc(ds().constraints.gapTarget)}" /></div>
          </div>
        </div>
        <div class="config-block">
          <div class="toggle-row">
            <div class="toggle-copy"><b>Prefer a lunch break</b><span>Penalise 12:30–13:25; 3-hour labs may still cross it.</span></div>
            <button class="toggle ${ds().constraints.protectLunch ? 'is-on' : ''}" type="button" data-action="toggle-lunch" aria-label="Toggle lunch protection" aria-pressed="${ds().constraints.protectLunch}"></button>
          </div>
          <div class="toggle-row">
            <div class="toggle-copy"><b>Separate course days</b><span>Require sessions of the same offering on different days.</span></div>
            <button class="toggle ${ds().constraints.hardCourseSpread !== false ? 'is-on' : ''}" type="button" data-action="toggle-course-spread" aria-label="Require separate course days" aria-pressed="${ds().constraints.hardCourseSpread !== false}"></button>
          </div>
          <div class="toggle-row">
            <div class="toggle-copy"><b>Fallback to local</b><span>Use the browser preview if the API fails.</span></div>
            <button class="toggle ${state.settings.fallbackMock ? 'is-on' : ''}" type="button" data-action="toggle-fallback" aria-label="Toggle mock fallback" aria-pressed="${state.settings.fallbackMock}"></button>
          </div>
        </div>
        ${renderPriorities()}
        <button class="btn btn-ghost btn-block" type="button" data-action="preflight">${icon('stethoscope')} Check feasibility</button>
        <div class="solver-status ${v.errors.length ? 'is-warn' : ''}">${icon(v.errors.length ? 'warning-circle' : 'check-circle')} ${v.errors.length ? `${v.errors.length} blocking issues must be fixed first` : 'Dataset is structurally ready'}</div>
        <button class="btn btn-primary btn-block" style="margin-top:12px" type="button" data-action="run-generate" ${ui.generate.running ? 'disabled' : ''}>${icon('magic-wand')} ${ui.generate.running ? 'Solving…' : 'Generate timetable'}</button>
      </section>

      <section class="panel payload-panel">
        <div class="payload-tabs">
          <button class="payload-tab ${tab === 'solve' ? 'is-active' : ''}" type="button" data-action="payload-tab" data-tab="solve">Solve request</button>
          <button class="payload-tab ${tab === 'engine' ? 'is-active' : ''}" type="button" data-action="payload-tab" data-tab="engine">Engine problem</button>
          <button class="payload-tab ${tab === 'run' ? 'is-active' : ''}" type="button" data-action="payload-tab" data-tab="run">Run summary</button>
          ${tab !== 'run' ? `<div class="payload-tools"><button class="icon-btn" type="button" data-action="copy-payload" title="Copy payload">${icon('copy')}</button><button class="icon-btn" type="button" data-action="download-payload" title="Download payload">${icon('download-simple')}</button></div>` : ''}
        </div>
        ${tab === 'run' ? renderRunSummary(result, stats, stale) : `<pre class="code-view">${esc(JSON.stringify(payload, null, 2))}</pre>
          <div class="payload-summary">
            <div class="payload-summary-grid">
              <div><b>${num(ds().teachers.length)}</b><span>teachers</span></div>
              <div><b>${num(ds().rooms.length)}</b><span>rooms</span></div>
              <div><b>${num(ds().courses.length)}</b><span>courses</span></div>
              <div><b>${num(ds().sections.length)}</b><span>sections</span></div>
              <div><b>${num(ds().assignments.length)}</b><span>assignments</span></div>
              <div><b>${num(Math.round(JSON.stringify(payload).length / 1024))}KB</b><span>payload</span></div>
            </div>
            <div class="meta-line" style="margin-top:10px">${icon('info')} ${tab === 'engine' ? 'Canonical problem format for the bundled Python engine.' : 'Generic solve request. POST it to your solver endpoint.'}</div>
          </div>`}
      </section>
    </div>
  `;
}

function renderFailure() {
  const failure = ui.generate.failure;
  if (!failure) return '';
  return `<div class="alert is-warn" role="alert">${icon('warning-circle')}<div><b>${esc(STATUS_LABELS[failure.status] || 'Generation failed')}</b><span>${esc(failure.message)}</span>${issueList(failure.issues)}<span>The previous timetable was not changed.</span></div></div>`;
}

const issueList = (issues = []) => (issues.length
  ? `<ul>${issues.slice(0, 10).map((i) => `<li>${esc(i.message || `${i.code} · ${i.offering || ''}`)}</li>`).join('')}${issues.length > 10 ? `<li>…and ${issues.length - 10} more</li>` : ''}</ul>` : '');

function renderPreflight() {
  const report = ui.generate.preflight;
  if (!report || report.signature !== datasetSignature(ds())) return '';
  const blocked = report.status !== 'no_obstacle_found';
  return `<div class="alert ${blocked ? 'is-warn' : 'is-ok'}" role="status">${icon(blocked ? 'warning-circle' : 'check-circle')}<div><b>${esc(STATUS_LABELS[report.status] || report.status)}</b><span>${blocked ? 'Fix these before generating.' : 'Necessary conditions pass. This does not guarantee that a timetable exists.'}</span>${issueList(report.issues)}
    ${report.capacity.map((row) => `<span>${esc(row.resource)}: ${num(row.demand)} needed of ${num(row.supply)} available across ${num(row.rooms)} rooms${row.load_percent == null ? '' : ` (${row.load_percent}% load)`}</span>`).join('')}</div></div>`;
}

function renderPriorities() {
  const priorities = ds().constraints.priorities || {};
  const preset = activePreset(priorities);
  return `<div class="config-block priorities"><div class="config-label"><span>Optimisation priorities</span><span class="config-value">${esc(PRIORITY_PRESETS[preset]?.label || 'Custom')}</span></div>
    <div class="seg" role="group" aria-label="Priority preset">${Object.entries(PRIORITY_PRESETS).map(([key, p]) => `<button type="button" class="${preset === key ? 'is-active' : ''}" data-action="priority-preset" data-preset="${key}">${esc(p.label)}</button>`).join('')}</div>
    <details><summary>Adjust individual priorities</summary>${PRIORITY_ITEMS.map((item) => `<div class="priority-row"><label for="pri-${item.key}">${esc(item.label)}</label><select id="pri-${item.key}" data-priority="${item.key}">${PRIORITY_LEVELS.map(([value, label]) => `<option value="${value}" ${priorityValue(priorities, item.key) === value ? 'selected' : ''}>${label}</option>`).join('')}</select></div>`).join('')}
    <small>Priorities only trade soft preferences against each other; mandatory rules never change. They apply to the Solver API.</small></details></div>`;
}

async function runPreflight() {
  try {
    const signature = datasetSignature(ds());
    ui.generate.preflight = { ...await api('/api/preflight', { problem: compileEngineProblem(ds()) }), signature };
    ui.generate.failure = null;
  } catch (error) { toast('Feasibility check failed', 'error', error.message); }
  render();
}

function renderRunSummary(result, stats, stale) {
  if (!result) {
    return `<div class="empty-state" style="padding:42px 24px">${icon('clipboard-text')}<h3>No run to summarise</h3><p>Generate a weekly pattern to see placement counts, idle gaps and hard-constraint checks.</p><button class="btn btn-primary btn-sm" type="button" data-action="run-generate">${icon('magic-wand')} Run solver</button></div>`;
  }
  const conflicts = (result.violations || []).length;
  return `<div class="payload-summary">
    <div class="run-stats">
      <div class="run-stat"><b>${num(stats?.sessions ?? result.sessions?.length ?? 0)}</b><span>placed</span></div>
      <div class="run-stat"><b>${num(stats?.contactHours ?? 0)}</b><span>hours</span></div>
      <div class="run-stat"><b>${num(stats?.gaps ?? 0)}</b><span>idle slots</span></div>
      <div class="run-stat"><b>${num(stats?.maxDailyLoad ?? 0)}</b><span>peak/day</span></div>
      <div class="run-stat"><b class="${conflicts ? 'muted' : ''}">${num(conflicts)}</b><span>conflicts</span></div>
    </div>
    ${stale ? `<div class="alert is-warn" style="margin-top:12px">${icon('warning')}<div><b>This run is stale.</b><span>Entities changed after it was generated.</span></div></div>` : ''}
    <div class="run-log">
      <p>${icon('check-circle')} <b>${esc(sourceLabel(result.source))}</b> · ${esc(relativeTime(result.generatedAt))}</p>
      <p>${icon('clock')} ${num(stats?.sections ?? ds().sections.length)} sections · ${num(stats?.labBlocks ?? 0)} lab blocks</p>
      <p>${icon('info')} ${conflicts ? `${conflicts} findings in the current pattern` : 'No conflicts found by the Studio checks'}</p>
      <p>${icon('warning')} ${num(result.unassigned?.length || 0)} unplaced sessions</p>
    </div>
    ${result.sessions?.length ? `<table class="data-table compare-table"><thead><tr><th>Quality measure (lower is better)</th><th>Value</th></tr></thead><tbody>${Object.entries(qualityMetrics(ds(), result.sessions)).map(([key, value]) => `<tr><td>${esc(QUALITY_LABELS[key])}</td><td>${num(value)}</td></tr>`).join('')}</tbody></table>` : ''}
    <div class="inline-actions" style="margin-top:12px">
      <button class="btn btn-ink btn-sm" type="button" data-action="open-timetable">${icon('calendar-dots')} Open timetable</button>
      <button class="btn btn-ghost btn-sm" type="button" data-action="run-generate">${icon('arrows-clockwise')} Run again</button>
    </div>
  </div>`;
}

/* ------------------------------------------------------------------ */
/* Timetable                                                           */
/* ------------------------------------------------------------------ */
function renderTimetable() {
  const schedule = state.schedule;
  const mode = ui.timetable.mode;
  const entities = mode === 'section' ? ds().sections : mode === 'teacher' ? ds().teachers : ds().rooms;
  if (!ui.timetable.entity[mode] && entities.length) {
    if (mode !== 'section' && schedule) {
      const counts = new Map();
      schedule.sessions.forEach((s) => {
        const id = mode === 'teacher' ? s.teacherId : s.roomId;
        if (id) counts.set(id, (counts.get(id) || 0) + 1);
      });
      const busiest = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
      if (busiest && entities.some((e) => e.id === busiest)) ui.timetable.entity[mode] = busiest;
    }
    if (!ui.timetable.entity[mode]) ui.timetable.entity[mode] = entities[0].id;
  }
  const selected = ui.timetable.entity[mode] || entities[0]?.id || '';
  if (selected && !entities.some((e) => e.id === selected)) ui.timetable.entity[mode] = entities[0]?.id || '';
  const entityId = ui.timetable.entity[mode] || entities[0]?.id || '';
  const filtered = filterSessions(schedule?.sessions || [], mode, entityId);
  const stats = selectedStats(filtered, mode, entityId);
  const conflicts = (schedule?.violations || []).length;
  const unplaced = schedule?.unassigned?.length || 0;
  const mobile = window.matchMedia('(max-width: 720px)').matches;

  return `
    ${pageHeader({
      kicker: 'Weekly pattern',
      title: 'Timetable',
      body: 'Read the same week from a section, teacher or room perspective. Lab blocks span their full three-hour window.',
      meta: `<span>${schedule ? `${schedule.sessions.length} blocks` : 'No run yet'}</span><span class="dot"></span><span>${schedule ? sourceLabel(schedule.source) : 'Generate to start'}</span><span class="dot"></span><span>${filtered.length} in this view</span>`,
      actions: `<button class="btn btn-ghost" type="button" data-action="version-history">${icon('clock-counter-clockwise')} Versions</button><button class="btn btn-ghost" type="button" data-action="export-xlsx">${icon('file-xls')} Excel</button><button class="btn btn-ghost" type="button" data-action="export-csv">${icon('file-csv')} CSV</button><button class="btn btn-ghost" type="button" data-action="export-json">${icon('file-js')} JSON</button><button class="btn btn-ghost" type="button" data-action="manual-edit">${icon('pencil-simple')} Edit session</button><button class="btn btn-ghost" type="button" data-action="selective-regenerate">${icon('arrows-clockwise')} Regenerate selection</button><button class="btn btn-primary" type="button" data-action="repair">${icon('wrench')} Re-schedule / repair</button>`,
    })}
    ${!schedule ? emptyState({ icon: 'calendar-dots', title: 'No timetable yet', body: 'Generate the weekly pattern first, then inspect it by section, teacher or room.', action: `<button class="btn btn-primary btn-sm" type="button" data-action="open-generate">${icon('magic-wand')} Generate timetable</button>` }) : `
      ${isScheduleStale() ? `<div class="alert is-warn" style="margin-bottom:10px">${icon('warning')}<div><b>This view is out of date.</b><span>The dataset changed after the last run. Re-generate before exporting.</span></div></div>` : ''}
      ${unplaced ? `<div class="alert is-warn" style="margin-bottom:10px">${icon('warning-circle')}<div><b>${unplaced} sessions could not be placed.</b><span>Relax the day policy or use repair to resolve the affected assignments.</span></div></div>` : ''}
      ${conflicts ? `<div class="alert is-warn" style="margin-bottom:10px">${icon('warning-circle')}<div><b>${conflicts} hard-constraint findings.</b><span>Open the breakdown below and repair the affected sessions.</span></div></div>` : ''}
      <div class="timetable-toolbar">
        <div class="view-switch" role="group" aria-label="Timetable perspective">
          ${['section', 'teacher', 'room'].map((m) => `<button type="button" class="${mode === m ? 'is-active' : ''}" data-action="timetable-mode" data-mode="${m}">${m === 'section' ? 'Section' : m === 'teacher' ? 'Teacher' : 'Room'}</button>`).join('')}
        </div>
        <div class="entity-picker">
          <label for="ttEntity">${mode === 'section' ? 'Section' : mode === 'teacher' ? 'Teacher' : 'Room'}</label>
          <select id="ttEntity" data-tt-entity>${entities.map((e) => `<option value="${attr(e.id)}" ${e.id === entityId ? 'selected' : ''}>${esc(e.label || e.name)}${mode === 'room' ? ` · ${e.type}` : ''}</option>`).join('')}</select>
        </div>
        <span class="toolbar-spacer"></span>
        <div class="toolbar-group">
          <span class="status-chip ${conflicts || unplaced || isScheduleStale() ? 'is-warn' : 'is-ok'}"><span class="status-dot"></span>${isScheduleStale() ? 'out of date' : conflicts || unplaced ? 'needs attention' : schedule.verification ? 'engine verified' : 'local checks passed'}</span>
          <button class="btn btn-ghost btn-sm" type="button" data-action="print">${icon('printer')} Print</button>
        </div>
      </div>
      <div class="week-strip">
        <div class="week-stat"><b>${num(stats.sessions)}</b><span>blocks</span></div>
        <div class="week-stat"><b>${num(stats.hours)}h</b><span>contact</span></div>
        <div class="week-stat"><b>${num(stats.days)}</b><span>days used</span></div>
        <div class="week-stat"><b>${num(stats.gaps)}</b><span>idle gaps</span></div>
        <div class="week-stat"><b>${num(stats.peak)}h</b><span>peak day</span></div>
        <div class="week-stat"><b>${num(schedule.unassigned?.length || 0)}</b><span>unplaced</span></div>
      </div>
      ${mobile ? renderDayAgenda(filtered, mode, schedule) : `
        ${filtered.length || mode ? renderWeekGrid(mode, filtered, schedule) : ''}
        <div class="week-legend">
          <span class="legend-item"><span class="legend-swatch"></span> Lecture</span>
          <span class="legend-item"><span class="legend-swatch is-lab"></span> Lab block</span>
          <span class="legend-item"><span class="legend-swatch is-blocked"></span> Protected break</span>
          <span class="legend-item" style="margin-left:auto">${icon('info')} One weekly pattern, repeated for the term</span>
        </div>`}
      ${conflicts ? renderViolationPanel(schedule.violations) : ''}
    `}
  `;
}

function renderDayAgenda(filtered, mode, schedule) {
  const grid = ds().timeGrid;
  const days = grid.days;
  const byDay = new Map(days.map((d) => [d, []]));
  filtered.forEach((s) => { if (byDay.has(s.day)) byDay.get(s.day).push(s); });
  const selected = ui.timetable.day && byDay.has(ui.timetable.day)
    ? ui.timetable.day
    : (days.find((d) => byDay.get(d).length) || days[0]);
  ui.timetable.day = selected;
  const courseMap = new Map(ds().courses.map((c) => [c.id, c]));
  const teacherMap = new Map(ds().teachers.map((t) => [t.id, t]));
  const sectionMap = new Map(ds().sections.map((s) => [s.id, s]));
  const items = byDay.get(selected).slice().sort((a, b) => Number(a.startSlot) - Number(b.startSlot));
  const blocked = new Set((grid.blocked || []).filter((w) => w.day === selected).flatMap((w) => w.slots.map(Number)));

  return `<div class="day-tabs" role="group" aria-label="Choose a day">${days.map((d) => `<button class="day-tab ${d === selected ? 'is-active' : ''}" type="button" data-action="tt-day" data-day="${attr(d)}" aria-pressed="${d === selected}">${esc(d)}<small style="display:block;font-size:10px;opacity:.72">${byDay.get(d).length}</small></button>`).join('')}</div>
    <div class="day-agenda">
      ${items.length ? items.map((s) => {
        const course = courseMap.get(s.courseId) || {};
        const teacher = teacherMap.get(s.teacherId) || {};
        const sections = (s.sectionIds || []).map((sid) => sectionMap.get(sid)?.label || sid).join(', ');
        const start = slotTime(grid, s.startSlot);
        const end = slotTime(grid, Number(s.startSlot) + Number(s.duration) - 1);
        const meta = mode === 'teacher' ? sections : [teacher.name, sections].filter(Boolean).join(' · ');
        return `<article class="agenda-item">
          <div class="agenda-time">${esc(start.start)}<small>${esc(end.end)}</small></div>
          <div class="agenda-main">
            <b>${esc(course.code || s.courseId)}</b>
            <span>${esc(course.title || '')}</span>
            <span>${esc(meta || '—')}</span>
            <div class="agenda-tags">${typeChip(course.type || s.kind)}<span class="chip">${esc(s.roomId || 'ONLINE')}</span>${(s.slots || []).some((x) => blocked.has(x)) ? '<span class="chip is-warn">protect</span>' : ''}</div>
          </div>
        </article>`;
      }).join('') : `<div class="agenda-empty">No classes on ${esc(selected)} for this ${esc(mode)}.</div>`}
    </div>`;
}

function filterSessions(sessions, mode, id) {
  if (!id) return [];
  if (mode === 'section') return sessions.filter((s) => (s.sectionIds || []).includes(id));
  if (mode === 'teacher') return sessions.filter((s) => s.teacherId === id);
  return sessions.filter((s) => s.roomId === id);
}

function selectedStats(sessions, mode, id) {
  const days = new Set();
  const daySlots = new Map();
  let hours = 0;
  sessions.forEach((s) => {
    hours += Number(s.duration || s.slots?.length || 0);
    days.add(s.day);
    const k = s.day;
    if (!daySlots.has(k)) daySlots.set(k, new Set());
    (s.slots || []).forEach((slot) => daySlots.get(k).add(slot));
  });
  let gaps = 0;
  let peak = 0;
  const blocked = new Set((ds().timeGrid.blocked || []).flatMap((w) => w.slots.map((x) => `${w.day}|${x}`)));
  daySlots.forEach((slots, day) => {
    const ordered = [...slots].sort((a, b) => a - b);
    peak = Math.max(peak, ordered.length);
    for (let i = 1; i < ordered.length; i++) {
      const diff = ordered[i] - ordered[i - 1] - 1;
      if (diff > 0) for (let s = ordered[i - 1] + 1; s < ordered[i]; s++) if (!blocked.has(`${day}|${s}`)) gaps++;
    }
  });
  return { sessions: sessions.length, hours, days: days.size, gaps, peak };
}

function renderWeekGrid(mode, sessions, schedule) {
  const grid = ds().timeGrid;
  const days = grid.days;
  const slots = grid.slots;
  const blocked = new Set((grid.blocked || []).flatMap((w) => w.slots.map((s) => `${w.day}|${s}`)));
  const daySessions = new Map();
  sessions.forEach((s) => { if (!daySessions.has(s.day)) daySessions.set(s.day, 0); daySessions.set(s.day, daySessions.get(s.day) + 1); });
  const clashIds = new Set((schedule?.violations || []).map((v) => v.session).filter(Boolean));

  let cells = '';
  days.forEach((day, di) => {
    slots.forEach((slot, si) => {
      const blockedWindow = (grid.blocked || []).find((w) => w.day === day && w.slots.includes(slotId(slot)));
      cells += `<div class="week-cell ${blockedWindow ? 'is-blocked' : ''}" style="grid-column:${di + 2};grid-row:${si + 2}">${blockedWindow ? `<span class="blocked-label">${esc(blockedWindow.reason || 'blocked')}</span>` : ''}</div>`;
    });
  });

  const cards = sessions.map((s) => {
    const course = ds().courses.find((c) => c.id === s.courseId) || {};
    const teacher = ds().teachers.find((t) => t.id === s.teacherId) || {};
    const sectionLabels = (s.sectionIds || []).map((sid) => ds().sections.find((x) => x.id === sid)?.label || sid);
    const di = days.indexOf(s.day);
    const startIndex = slots.findIndex((x) => slotId(x) === Number(s.startSlot));
    if (di < 0 || startIndex < 0) return '';
    const duration = Number(s.duration || s.slots?.length || 1);
    const tone = course.type === 'lab' ? 'is-lab' : course.mode === 'online' ? 'is-online' : `is-${colorFor(course.id || s.courseId)}`;
    const meta = mode === 'section'
      ? `<span>${esc(teacher.name || s.teacherId)}</span><span class="room">${esc(s.roomId || 'ONLINE')}</span>`
      : mode === 'teacher'
        ? `<span>${esc(sectionLabels.join(', '))}</span><span class="room">${esc(s.roomId || 'ONLINE')}</span>`
        : `<span>${esc(teacher.name || s.teacherId)}</span><span class="room">${esc(sectionLabels.join(', '))}</span>`;
    const tooltip = `${course.code || s.courseId} · ${course.title || ''}\n${teacher.name || s.teacherId} · ${sectionLabels.join(', ')}\n${s.day} ${slotTime(grid, s.startSlot).start}–${slotTime(grid, s.startSlot + duration - 1).end} · ${s.roomId || 'ONLINE'}`;
    return `<div class="session ${tone} is-dur-${Math.min(3, duration)} ${clashIds.has(s.id) ? 'is-clash' : ''}" style="grid-column:${di + 2};grid-row:${startIndex + 2} / span ${duration}" role="group" aria-label="${attr(tooltip.replace(/\n/g, ' · '))}" title="${attr(tooltip)}">
      <div class="session-code"><span class="type-dot"></span>${esc(course.code || s.courseId)}</div>
      <div class="session-title">${esc(course.title || '')}</div>
      <div class="session-meta">${meta}</div>
    </div>`;
  }).join('');

  return `<div class="week-shell"><div class="week-grid" style="grid-template-columns:74px repeat(${days.length},minmax(150px,1fr));grid-template-rows:40px repeat(${slots.length},63px)">
    <div class="week-corner"></div>
    ${days.map((day, di) => `<div class="week-day" style="grid-column:${di + 2};grid-row:1"><b>${esc(day)}</b><span>${daySessions.get(day) || 0}</span></div>`).join('')}
    ${slots.map((slot, si) => `<div class="week-time" style="grid-column:1;grid-row:${si + 2}">${esc(slot.start)}</div>`).join('')}
    ${cells}
    ${cards}
  </div></div>`;
}

function renderViolationPanel(violations) {
  if (!violations?.length) return '';
  return `<div class="panel" style="margin-top:12px"><div class="panel-head"><div><h3>Hard-constraint findings</h3><p>The verifier re-checks every placement after the solve.</p></div><button class="btn btn-ghost btn-sm" type="button" data-action="repair">${icon('wrench')} Repair</button></div><div class="panel-body"><div class="issue-list">${violations.slice(0, 8).map((v) => `<div class="issue-item is-error">${icon('warning-circle')}<div><b>${esc(statusLabel(v.type))}</b><span>${esc([v.teacher, v.room, v.section, v.day, v.key].filter(Boolean).join(' · '))}</span></div></div>`).join('')}</div></div></div>`;
}

/* ------------------------------------------------------------------ */
/* Drawers: teachers / rooms / courses / sections                       */
/* ------------------------------------------------------------------ */
function collectWindows(set) {
  const map = new Map();
  set.forEach((k) => {
    const [day, slot] = k.split('|');
    if (!map.has(day)) map.set(day, []);
    map.get(day).push(Number(slot));
  });
  return [...map.entries()].map(([day, slots]) => ({ day, slots: slots.sort((a, b) => a - b) }));
}

function slotGridHTML(selected, prefix, label = 'Toggle') {
  const days = ds().timeGrid.days;
  const slots = ds().timeGrid.slots;
  const columns = `42px repeat(${slots.length}, 1fr)`;
  return `<div class="slot-editor">
    <div class="slot-editor-head" style="grid-template-columns:${columns}"><span></span>${slots.map((s) => `<span>${esc(s.start)}</span>`).join('')}</div>
    ${days.map((day) => `<div class="slot-row" style="grid-template-columns:${columns}"><div class="slot-day">${esc(day)}</div>${slots.map((s) => {
      const on = selected.has(`${day}|${slotId(s)}`);
      return `<button type="button" class="slot-cell ${on ? 'is-on' : ''}" data-slot-prefix="${prefix}" data-day="${attr(day)}" data-slot="${slotId(s)}" aria-pressed="${on}" aria-label="${label} ${esc(day)} ${esc(s.start)} to ${esc(s.end)}" title="${label} ${day} ${esc(s.start)}–${esc(s.end)}"></button>`;
    }).join('')}</div>`).join('')}
    <div class="slot-editor-foot"><small>Click cells to toggle. Hover for the exact period.</small><button type="button" class="link-btn" data-clear-slots="${prefix}">Clear</button></div>
  </div>`;
}

function openTeacherDrawer(id) {
  const teacher = ds().teachers.find((t) => t.id === id);
  const editing = Boolean(teacher);
  const t = teacher || { name: '', role: 'regular', maxWeeklyHours: 15, maxDailyHours: 5, hardUnavailable: [], soft: {} };
  const hard = new Set((t.hardUnavailable || []).flatMap((w) => w.slots.map((s) => `${w.day}|${s}`)));
  if (t.availableWindows?.length) {
    const allowed = new Set(t.availableWindows.flatMap((w) => w.slots.map((s) => `${w.day}|${s}`)));
    ds().timeGrid.days.forEach((day) => ds().timeGrid.slots.forEach((slot) => {
      if (!allowed.has(`${day}|${slotId(slot)}`)) hard.add(`${day}|${slotId(slot)}`);
    }));
  }
  const softSlots = new Set((t.soft?.avoidSlots || []).flatMap((w) => w.slots.map((s) => `${w.day}|${s}`)));
  const avoidDays = new Set(t.soft?.avoidDays || []);
  const preferDays = new Set(t.soft?.preferDays || []);
  const labBlockedDays = new Set(t.labUnavailableDays || []);
  const labAvoidDays = new Set(t.soft?.avoidLabDays || []);
  const theoryBlockedDays = new Set(t.theoryUnavailableDays || []);
  const theoryAvoidDays = new Set(t.soft?.avoidTheoryDays || []);
  const cells = (windows) => new Set((windows || []).flatMap((w) => w.slots.map((s) => `${w.day}|${s}`)));
  const typed = {
    'lab-off': cells(t.typeUnavailable?.lab), 'theory-off': cells(t.typeUnavailable?.theory),
    'lab-pref': cells(t.soft?.typeAvoid?.lab), 'theory-pref': cells(t.soft?.typeAvoid?.theory),
  };
  const typedWindows = (a, b) => {
    const out = {};
    if (typed[a].size) out.lab = collectWindows(typed[a]);
    if (typed[b].size) out.theory = collectWindows(typed[b]);
    return Object.keys(out).length ? out : undefined;
  };
  const dayChips = (set, name, warn = false) => `<div class="day-chips">${ds().timeGrid.days.map((d) => `<button type="button" class="day-chip ${set.has(d) ? `is-on${warn ? ' is-warn' : ''}` : ''}" data-day-toggle="${name}" data-day="${attr(d)}" aria-pressed="${set.has(d)}">${esc(d)}</button>`).join('')}</div>`;
  let minimizeVisits = Boolean(t.soft?.minimizeVisits);
  let avoidEarly = Boolean(t.soft?.avoidEarly);
  let avoidLate = Boolean(t.soft?.avoidLate);

  openDrawer({
    title: editing ? 'Edit teacher' : 'Add teacher',
    kicker: 'Teacher record',
    wide: true,
    body: `<form id="overlayForm" class="form">
      <div class="form-section">
        <div class="field-grid">
          <div class="field"><label for="tName">Full name <span class="req">*</span></label><input id="tName" name="name" value="${attr(t.name)}" placeholder="e.g. Sir Hamid Ali" autocomplete="off" /></div>
          <div class="field"><label for="tId">Teacher ID</label><input id="tId" name="id" value="${attr(t.id || '')}" placeholder="auto from name" ${editing ? 'readonly' : ''} /></div>
        </div>
        <div class="field-grid three">
          <div class="field"><label for="tRole">Role</label><select id="tRole" name="role"><option value="regular" ${t.role !== 'visiting' ? 'selected' : ''}>Regular (PFM)</option><option value="visiting" ${t.role === 'visiting' ? 'selected' : ''}>Visiting (VFM)</option></select></div>
          <div class="field"><label for="tWeekly">Max weekly hours</label><input id="tWeekly" name="maxWeeklyHours" type="number" min="1" max="40" value="${attr(t.maxWeeklyHours)}" /></div>
          <div class="field"><label for="tDaily">Max daily hours</label><input id="tDaily" name="maxDailyHours" type="number" min="1" max="9" value="${attr(t.maxDailyHours)}" /></div>
        </div>
        <div class="form-help">${icon('info')} The solver treats these limits as hard occupancy rules. Soft preferences below are traded against compactness.</div>
      </div>
      <div class="form-section">
        <div class="form-section-head"><div><h3>Hard unavailability</h3><p>Blocked for scheduling — meetings, other campus duties, commute.${t.availableWindows?.length ? ' Imported availability windows are shown as blocked slots outside those windows.' : ''}</p></div><span class="chip is-warn" id="hardCount">${hard.size} slots</span></div>
        ${slotGridHTML(hard, 'hard', 'Unavailable')}
        <div class="field"><label>Days unavailable for labs</label>${dayChips(labBlockedDays, 'lab-block', true)}<small>Theory remains available on these days unless blocked above.</small></div>
        <div class="field"><label>Days unavailable for theory</label>${dayChips(theoryBlockedDays, 'theory-block', true)}</div>
        <details class="type-windows"><summary>Lab-only and theory-only unavailable periods</summary>
          <div class="field"><label>Unavailable for labs</label>${slotGridHTML(typed['lab-off'], 'lab-off', 'Lab unavailable')}</div>
          <div class="field"><label>Unavailable for theory</label>${slotGridHTML(typed['theory-off'], 'theory-off', 'Theory unavailable')}</div></details>
      </div>
      <div class="form-section">
        <div class="form-section-head"><div><h3>Soft preferences</h3><p>Preferences the solver tries to honour, not hard blocks.</p></div></div>
        <div class="field"><label>Preferred off-days</label><div class="day-chips">${ds().timeGrid.days.map((d) => `<button type="button" class="day-chip ${avoidDays.has(d) ? 'is-on is-warn' : ''}" data-day-toggle="avoid" data-day="${attr(d)}" aria-pressed="${avoidDays.has(d)}">${esc(d)}</button>`).join('')}</div></div>
        <div class="field"><label>Preferred teaching days</label><div class="day-chips">${ds().timeGrid.days.map((d) => `<button type="button" class="day-chip ${preferDays.has(d) ? 'is-on' : ''}" data-day-toggle="prefer" data-day="${attr(d)}" aria-pressed="${preferDays.has(d)}">${esc(d)}</button>`).join('')}</div></div>
        <div class="field"><label>Prefer to avoid labs on</label>${dayChips(labAvoidDays, 'lab-avoid')}</div>
        <div class="field"><label>Prefer to avoid theory on</label>${dayChips(theoryAvoidDays, 'theory-avoid')}</div>
        <details class="type-windows"><summary>Lab-only and theory-only periods to avoid</summary>
          <div class="field"><label>Prefer no labs in</label>${slotGridHTML(typed['lab-pref'], 'lab-pref', 'Avoid labs')}</div>
          <div class="field"><label>Prefer no theory in</label>${slotGridHTML(typed['theory-pref'], 'theory-pref', 'Avoid theory')}</div></details>
        <div class="toggle-row"><div class="toggle-copy"><b>Minimise campus visits</b><span>Weigh extra teaching days more heavily. Always applied to visiting faculty.</span></div><button class="toggle ${minimizeVisits ? 'is-on' : ''}" type="button" data-visits-toggle aria-label="Minimise campus visits" aria-pressed="${minimizeVisits}"></button></div>
        <div class="toggle-row"><div class="toggle-copy"><b>Avoid early mornings</b><span>Penalise the first slot of the day.</span></div><button class="toggle ${avoidEarly ? 'is-on' : ''}" type="button" data-soft-toggle="early" aria-label="Avoid early mornings" aria-pressed="${avoidEarly}"></button></div>
        <div class="toggle-row"><div class="toggle-copy"><b>Avoid late afternoons</b><span>Penalise the final slot of the day.</span></div><button class="toggle ${avoidLate ? 'is-on' : ''}" type="button" data-soft-toggle="late" aria-label="Avoid late afternoons" aria-pressed="${avoidLate}"></button></div>
        <div class="field"><label>Slots to avoid</label>${slotGridHTML(softSlots, 'soft', 'Avoid')}</div>
      </div>
      <div class="form-error" id="formError"></div>
    </form>`,
    submitLabel: editing ? 'Save changes' : 'Add teacher',
    onMount: (panel) => {
      const wireSlot = (prefix, set) => {
        panel.querySelectorAll(`[data-slot-prefix="${prefix}"]`).forEach((btn) => btn.addEventListener('click', () => {
          const key = `${btn.dataset.day}|${btn.dataset.slot}`;
          if (set.has(key)) set.delete(key); else set.add(key);
          btn.classList.toggle('is-on', set.has(key));
          btn.setAttribute('aria-pressed', String(set.has(key)));
          const count = panel.querySelector('#hardCount');
          if (count && prefix === 'hard') count.textContent = `${set.size} slots`;
        }));
        panel.querySelector(`[data-clear-slots="${prefix}"]`)?.addEventListener('click', () => {
          set.clear();
          panel.querySelectorAll(`[data-slot-prefix="${prefix}"]`).forEach((b) => { b.classList.remove('is-on'); b.setAttribute('aria-pressed', 'false'); });
          if (prefix === 'hard') { const c = panel.querySelector('#hardCount'); if (c) c.textContent = '0 slots'; }
        });
      };
      wireSlot('hard', hard);
      wireSlot('soft', softSlots);
      Object.entries(typed).forEach(([prefix, set]) => wireSlot(prefix, set));
      panel.querySelector('[data-visits-toggle]').addEventListener('click', (e) => {
        minimizeVisits = !minimizeVisits;
        e.currentTarget.classList.toggle('is-on', minimizeVisits);
        e.currentTarget.setAttribute('aria-pressed', String(minimizeVisits));
      });
      panel.querySelectorAll('[data-day-toggle]').forEach((btn) => btn.addEventListener('click', () => {
        const target = { avoid: avoidDays, prefer: preferDays, 'lab-block': labBlockedDays, 'lab-avoid': labAvoidDays, 'theory-block': theoryBlockedDays, 'theory-avoid': theoryAvoidDays }[btn.dataset.dayToggle];
        const day = btn.dataset.day;
        if (target.has(day)) target.delete(day); else target.add(day);
        btn.classList.toggle('is-on', target.has(day));
        btn.classList.toggle('is-warn', ['avoid', 'lab-block', 'theory-block'].includes(btn.dataset.dayToggle) && target.has(day));
        btn.setAttribute('aria-pressed', String(target.has(day)));
      }));
      panel.querySelectorAll('[data-soft-toggle]').forEach((btn) => btn.addEventListener('click', () => {
        if (btn.dataset.softToggle === 'early') avoidEarly = !avoidEarly;
        else avoidLate = !avoidLate;
        btn.classList.toggle('is-on', btn.dataset.softToggle === 'early' ? avoidEarly : avoidLate);
        btn.setAttribute('aria-pressed', String(btn.dataset.softToggle === 'early' ? avoidEarly : avoidLate));
      }));
    },
    onSubmit: async (data, form) => {
      const name = String(data.get('name') || '').trim();
      if (!name) { showFormError('Teacher name is required.'); return; }
      const idValue = String(data.get('id') || '').trim() || (editing ? t.id : makeId('teachers', name, ds().teachers.map((x) => x.id)));
      if (!editing && ds().teachers.some((x) => x.id === idValue)) { showFormError('A teacher with that ID already exists.'); return; }
      upsertEntity('teachers', {
        ...(teacher || {}),
        id: idValue, name, role: String(data.get('role') || 'regular'),
        maxWeeklyHours: Number(data.get('maxWeeklyHours')) || 15,
        maxDailyHours: Number(data.get('maxDailyHours')) || 5,
        availableWindows: [],
        hardUnavailable: collectWindows(hard),
        labUnavailableDays: labBlockedDays.size ? [...labBlockedDays] : undefined,
        theoryUnavailableDays: theoryBlockedDays.size ? [...theoryBlockedDays] : undefined,
        typeUnavailable: typedWindows('lab-off', 'theory-off'),
        soft: { avoidDays: [...avoidDays], preferDays: [...preferDays], avoidSlots: collectWindows(softSlots), avoidEarly, avoidLate,
          ...(labAvoidDays.size ? { avoidLabDays: [...labAvoidDays] } : {}),
          ...(theoryAvoidDays.size ? { avoidTheoryDays: [...theoryAvoidDays] } : {}),
          ...(typedWindows('lab-pref', 'theory-pref') ? { typeAvoid: typedWindows('lab-pref', 'theory-pref') } : {}),
          ...(minimizeVisits ? { minimizeVisits: true } : {}) },
        qualifiedCourses: teacher?.qualifiedCourses || [],
      });
      closeOverlay();
      toast(editing ? 'Teacher updated' : 'Teacher added', 'success', name);
      render();
    },
  });
}

function showFormError(message) {
  const el = $('#formError');
  if (!el) { toast(message, 'error'); return; }
  el.textContent = message;
  el.classList.add('is-visible');
  el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

function openRoomDrawer(id) {
  const room = ds().rooms.find((r) => r.id === id);
  const editing = Boolean(room);
  const r = room || { name: '', type: 'lecture', capacity: 50, features: [], building: 'Main campus' };
  const closed = new Set((r.unavailable || []).flatMap((w) => w.slots.map((slot) => `${w.day}|${slot}`)));
  // Rebuild windows from the grid, keeping the reason of any day left unchanged.
  const closures = () => collectWindows(closed).map((w) => (r.unavailable || [])
    .find((old) => old.day === w.day && [...old.slots].sort((x, y) => x - y).join() === w.slots.join()) || w);
  const featureOptions = ['computing', 'electronics', 'physics_equipment', 'projector', 'smart_board', 'audio'];
  openDrawer({
    title: editing ? 'Edit room' : 'Add room',
    kicker: 'Room record',
    body: `<form id="overlayForm" class="form">
      <div class="form-section">
        <div class="field-grid">
          <div class="field"><label for="rName">Room name <span class="req">*</span></label><input id="rName" name="name" value="${attr(r.name)}" placeholder="e.g. B-101 or AI Lab" /></div>
          <div class="field"><label for="rId">Room ID</label><input id="rId" name="id" value="${attr(r.id || '')}" placeholder="auto from name" ${editing ? 'readonly' : ''} /></div>
        </div>
        <div class="field-grid three">
          <div class="field"><label for="rType">Type</label><select id="rType" name="type"><option value="lecture" ${r.type !== 'lab' ? 'selected' : ''}>Lecture room</option><option value="lab" ${r.type === 'lab' ? 'selected' : ''}>Lab</option></select></div>
          <div class="field"><label for="rCapacity">Capacity <span class="req">*</span></label><input id="rCapacity" name="capacity" type="number" min="1" max="1000" value="${attr(r.capacity)}" /></div>
          <div class="field"><label for="rBuilding">Building</label><input id="rBuilding" name="building" value="${attr(r.building || '')}" placeholder="Main campus" /></div>
        </div>
        <div class="field"><label>Equipment / features</label><div class="check-list-grid" style="grid-template-columns:1fr 1fr 1fr">${featureOptions.map((f) => `<label class="check-card"><input type="checkbox" name="features" value="${attr(f)}" ${(r.features || []).includes(f) ? 'checked' : ''} /><span class="check-card-copy"><b>${esc(f.replaceAll('_', ' '))}</b></span></label>`).join('')}</div><small>Labs need the features used by their courses (for example <code>computing</code> or <code>electronics</code>).</small></div>
      </div>
      <div class="form-section">
        <div class="field"><label>Periods when this room is closed</label>${slotGridHTML(closed, 'room-off', 'Room closed')}<small>Mandatory: nothing is scheduled here in these periods.</small></div>
      </div>
      <div class="form-error" id="formError"></div>
    </form>`,
    submitLabel: editing ? 'Save changes' : 'Add room',
    onMount: (panel) => {
      const cells = panel.querySelectorAll('[data-slot-prefix="room-off"]');
      const mark = (btn, on) => { btn.classList.toggle('is-on', on); btn.setAttribute('aria-pressed', String(on)); };
      cells.forEach((btn) => btn.addEventListener('click', () => {
        const key = `${btn.dataset.day}|${btn.dataset.slot}`;
        if (closed.has(key)) closed.delete(key); else closed.add(key);
        mark(btn, closed.has(key));
      }));
      panel.querySelector('[data-clear-slots="room-off"]').addEventListener('click', () => {
        closed.clear();
        cells.forEach((btn) => mark(btn, false));
      });
    },
    onSubmit: async (data) => {
      const name = String(data.get('name') || '').trim();
      if (!name) { showFormError('Room name is required.'); return; }
      const idValue = String(data.get('id') || '').trim() || (editing ? r.id : makeId('rooms', name, ds().rooms.map((x) => x.id)));
      if (!editing && ds().rooms.some((x) => x.id === idValue)) { showFormError('A room with that ID already exists.'); return; }
      upsertEntity('rooms', {
        ...(room || {}),
        id: idValue, name, type: String(data.get('type') || 'lecture'),
        capacity: Number(data.get('capacity')) || 1,
        building: String(data.get('building') || '').trim(),
        features: data.getAll('features').map(String),
        category: String(data.get('type')) === 'lab' ? (data.getAll('features').includes('electronics') ? 'electronics' : 'computing') : 'standard',
        unavailable: closures(),
      });
      closeOverlay();
      toast(editing ? 'Room updated' : 'Room added', 'success', name);
      render();
    },
  });
}

function openCourseDrawer(id) {
  const course = ds().courses.find((c) => c.id === id);
  const editing = Boolean(course);
  const c = course || { code: '', title: '', type: 'lecture', contactHours: 3, requiredFeatures: [], roomLock: [], mode: 'physical' };
  const featureOptions = ['computing', 'electronics', 'physics_equipment', 'projector'];
  openDrawer({
    title: editing ? 'Edit course' : 'Add course',
    kicker: 'Course catalogue',
    body: `<form id="overlayForm" class="form">
      <div class="form-section">
        <div class="field-grid">
          <div class="field"><label for="cCode">Course code <span class="req">*</span></label><input id="cCode" name="code" value="${attr(c.code)}" placeholder="e.g. CS 401" /></div>
          <div class="field"><label for="cId">Course ID</label><input id="cId" name="id" value="${attr(c.id || '')}" placeholder="auto from code" ${editing ? 'readonly' : ''} /></div>
        </div>
        <div class="field"><label for="cTitle">Course title</label><input id="cTitle" name="title" value="${attr(c.title)}" placeholder="e.g. Machine Learning" /></div>
        <div class="field-grid three">
          <div class="field"><label for="cType">Type</label><select id="cType" name="type"><option value="lecture" ${c.type !== 'lab' ? 'selected' : ''}>Lecture / theory</option><option value="lab" ${c.type === 'lab' ? 'selected' : ''}>Lab / practical</option></select></div>
          <div class="field"><label for="cHours">Contact hours <span class="req">*</span></label><input id="cHours" name="contactHours" type="number" min="1" max="12" value="${c.type === 'lab' ? 3 : c.contactHours}" ${c.type === 'lab' ? 'disabled' : ''} /><small id="labHoursNote">${c.type === 'lab' ? 'Labs are exactly 3 contiguous hours — one fixed block.' : 'Theory hours are split into taught blocks by the solver.'}</small></div>
          <div class="field"><label for="cMode">Delivery</label><select id="cMode" name="mode"><option value="physical" ${c.mode !== 'online' ? 'selected' : ''}>Physical</option><option value="online" ${c.mode === 'online' ? 'selected' : ''}>Online</option></select></div>
        </div>
        <div class="field"><label>Required room features</label><div class="check-list-grid" style="grid-template-columns:1fr 1fr">${featureOptions.map((f) => `<label class="check-card"><input type="checkbox" name="features" value="${attr(f)}" ${(c.requiredFeatures || []).includes(f) ? 'checked' : ''} /><span class="check-card-copy"><b>${esc(f.replaceAll('_', ' '))}</b></span></label>`).join('')}</div><small>For labs, select the equipment the room must provide. A lab without features matches any lab.</small></div>
        <div class="field"><label for="cLock">Room lock (optional)</label><input id="cLock" name="roomLock" value="${attr((c.roomLock || []).join(', '))}" placeholder="e.g. E-L, LAB-AI" /><small>Comma-separated room IDs. The course will only be placed in one of these rooms.</small></div>
      </div>
      <div class="form-error" id="formError"></div>
    </form>`,
    submitLabel: editing ? 'Save changes' : 'Add course',
    onMount: (panel) => {
      const typeSelect = panel.querySelector('#cType');
      const hoursInput = panel.querySelector('#cHours');
      const note = panel.querySelector('#labHoursNote');
      typeSelect.addEventListener('change', () => {
        const lab = typeSelect.value === 'lab';
        hoursInput.disabled = lab;
        if (lab) hoursInput.value = 3;
        note.textContent = lab ? 'Labs are exactly 3 contiguous hours — one fixed block.' : 'Theory hours are split into taught blocks by the solver.';
      });
    },
    onSubmit: async (data) => {
      const code = String(data.get('code') || '').trim();
      if (!code) { showFormError('Course code is required.'); return; }
      const type = String(data.get('type') || 'lecture');
      const mode = String(data.get('mode') || 'physical');
      const idValue = String(data.get('id') || '').trim() || (editing ? c.id : makeId('courses', code, ds().courses.map((x) => x.id)));
      if (!editing && ds().courses.some((x) => x.id === idValue)) { showFormError('A course with that ID already exists.'); return; }
      upsertEntity('courses', {
        ...(course || {}),
        id: idValue, code, title: String(data.get('title') || '').trim(), type,
        contactHours: type === 'lab' ? 3 : Math.max(1, Number(data.get('contactHours')) || 1),
        creditHours: type === 'lab' ? 3 : Math.max(1, Number(data.get('contactHours')) || 1),
        requiredRoomType: type === 'lab' ? 'lab' : mode === 'online' ? 'none' : 'lecture',
        requiredFeatures: data.getAll('features').map(String),
        roomLock: String(data.get('roomLock') || '').split(',').map((s) => s.trim()).filter(Boolean),
        mode: mode === 'online' ? 'online' : 'physical',
        labCategory: type === 'lab' ? (data.getAll('features').includes('electronics') ? 'electronics' : 'computing') : '',
      });
      closeOverlay();
      toast(editing ? 'Course updated' : 'Course added', 'success', code);
      render();
    },
  });
}

function openSectionDrawer(id) {
  const section = ds().sections.find((s) => s.id === id);
  const editing = Boolean(section);
  const s = section || { label: '', program: 'BSCS', semester: 1, strength: 50, targetDays: 4 };
  openDrawer({
    title: editing ? 'Edit section' : 'Add section',
    kicker: 'Student batch',
    body: `<form id="overlayForm" class="form">
      <div class="form-section">
        <div class="field-grid">
          <div class="field"><label for="sLabel">Section label <span class="req">*</span></label><input id="sLabel" name="label" value="${attr(s.label)}" placeholder="e.g. BSCS-5B" /></div>
          <div class="field"><label for="sId">Section ID</label><input id="sId" name="id" value="${attr(s.id || '')}" placeholder="auto from label" ${editing ? 'readonly' : ''} /></div>
        </div>
        <div class="field-grid three">
          <div class="field"><label for="sProgram">Program</label><input id="sProgram" name="program" value="${attr(s.program)}" placeholder="BSCS" /></div>
          <div class="field"><label for="sSemester">Semester</label><input id="sSemester" name="semester" type="number" min="1" max="12" value="${attr(s.semester)}" /></div>
          <div class="field"><label for="sStrength">Student strength</label><input id="sStrength" name="strength" type="number" min="1" max="1000" value="${attr(s.strength)}" /></div>
        </div>
        <div class="field-grid">
          <div class="field"><label for="sDays">Target teaching days</label><input id="sDays" name="targetDays" type="number" min="1" max="5" value="${attr(s.targetDays || 4)}" /></div>
          <div class="field"><label>Capacity check</label><div class="form-help" style="height:34px">${icon('info')} The largest eligible room must seat ${esc(s.strength)} students.</div></div>
        </div>
        <div class="form-error" id="formError"></div>
      </div>
    </form>`,
    submitLabel: editing ? 'Save changes' : 'Add section',
    onSubmit: async (data) => {
      const label = String(data.get('label') || '').trim();
      if (!label) { showFormError('Section label is required.'); return; }
      const idValue = String(data.get('id') || '').trim() || (editing ? s.id : makeId('sections', label, ds().sections.map((x) => x.id)));
      if (!editing && ds().sections.some((x) => x.id === idValue)) { showFormError('A section with that ID already exists.'); return; }
      upsertEntity('sections', {
        ...(section || {}),
        id: idValue, label,
        program: String(data.get('program') || '').trim() || label.split(/[\s-]/)[0],
        semester: Number(data.get('semester')) || 1,
        strength: Math.max(1, Number(data.get('strength')) || 1),
        targetDays: Number(data.get('targetDays')) || 4,
      });
      closeOverlay();
      toast(editing ? 'Section updated' : 'Section added', 'success', label);
      render();
    },
  });
}

/* ------------------------------------------------------------------ */
/* Assignment drawer                                                   */
/* ------------------------------------------------------------------ */
function openAssignmentDrawer(id, copyFrom = null) {
  const existing = ds().assignments.find((a) => a.id === id);
  const source = existing || (copyFrom ? ds().assignments.find((a) => a.id === copyFrom) : null);
  const editing = Boolean(existing);
  const a = source ? { ...source, id: editing ? source.id : '' } : { id: '', courseId: ds().courses[0]?.id || '', teacherId: ds().teachers[0]?.id || '', sectionIds: [], notes: '' };
  const sortedSections = [...ds().sections].sort((x, y) => x.label.localeCompare(y.label));
  const sortedCourses = [...ds().courses].sort((x, y) => x.code.localeCompare(y.code));
  openDrawer({
    title: editing ? 'Edit assignment' : copyFrom ? 'Duplicate assignment' : 'Add assignment',
    kicker: 'Course → teacher → sections',
    wide: true,
    body: `<form id="overlayForm" class="form">
      <div class="form-section">
        <div class="field-grid">
          <div class="field"><label for="aCourse">Course <span class="req">*</span></label><select id="aCourse" name="courseId">${sortedCourses.map((c) => `<option value="${attr(c.id)}" ${c.id === a.courseId ? 'selected' : ''}>${esc(c.code)} — ${esc(c.title || '')}${c.type === 'lab' ? ' · lab' : ''}</option>`).join('')}</select></div>
          <div class="field"><label for="aTeacher">Teacher <span class="req">*</span></label><select id="aTeacher" name="teacherId">${ds().teachers.map((t) => `<option value="${attr(t.id)}" ${t.id === a.teacherId ? 'selected' : ''}>${esc(t.name)} · ${esc(t.role)}</option>`).join('')}</select></div>
        </div>
        <div class="field"><label>Sections <span class="req">*</span></label><div class="check-list-grid">${sortedSections.map((s) => `<label class="check-card"><input type="checkbox" name="sections" value="${attr(s.id)}" ${a.sectionIds.includes(s.id) ? 'checked' : ''} /><span class="check-card-copy"><b>${esc(s.label)}</b><small>${esc(s.program)} · ${num(s.strength)} students</small></span></label>`).join('')}</div><small>Select multiple sections for a shared class. The same course can be assigned again to a different teacher for other sections.</small></div>
        <div class="field"><label for="aStudentCount">Expected attendance</label><input id="aStudentCount" name="studentCount" type="number" min="1" step="1" value="${attr(a.studentCount ?? '')}" placeholder="Sum of selected section sizes" /><small>Optional. For a shared elective, enter the actual total enrollment. Leave blank when all selected sections attend.</small></div>
        <div class="field"><label for="aRooms">Eligible rooms for this assignment</label><select id="aRooms" name="roomLock" multiple size="5">${ds().rooms.map((r) => `<option value="${attr(r.id)}" ${(a.roomLock || []).includes(r.id) ? 'selected' : ''}>${esc(r.name)} · ${esc(r.type)} · ${num(r.capacity)} seats</option>`).join('')}</select><small>Leave empty to allow all rooms compatible with the course. Selected rooms must also satisfy the course restrictions.</small></div>
        <div class="field"><label for="aPattern">Weekly session pattern (theory)</label><input id="aPattern" name="blockPattern" value="${attr((a.blockPattern || []).join('+'))}" placeholder="Default, e.g. 2+1" /><small>Block lengths that add up to the course contact hours, such as 2+1 or 1+1+1. Blocks may fall in either chronological order. Labs are always one 3-hour block.</small></div>
        <div class="field"><label for="aNotes">Notes</label><textarea id="aNotes" name="notes" placeholder="Optional note for the department…">${esc(a.notes || '')}</textarea></div>
        <div id="assignmentValidation"></div>
        <div class="form-error" id="formError"></div>
        <div class="form-help">${icon('info')} This offering owns the teacher. The same course can be assigned to another section with a different teacher and a different time.</div>
        <div class="form-help">${icon('info')} Lab courses are always one unbreakable 3-hour block in a lab room. Lecture and lab are separate courses; assign each one separately, optionally to the same teacher.</div>
      </div>
    </form>`,
    submitLabel: editing ? 'Save changes' : copyFrom ? 'Create copy' : 'Add assignment',
    onMount: (panel) => {
      const courseSelect = panel.querySelector('#aCourse');
      const teacherSelect = panel.querySelector('#aTeacher');
      const notes = panel.querySelector('#aNotes');
      const attendance = panel.querySelector('#aStudentCount');
      const rooms = panel.querySelector('#aRooms');
      const validate = () => {
        const courseId = courseSelect.value;
        const teacherId = teacherSelect.value;
        const sectionIds = [...panel.querySelectorAll('input[name="sections"]:checked')].map((x) => x.value);
        const course = ds().courses.find((c) => c.id === courseId);
        const teacher = ds().teachers.find((t) => t.id === teacherId);
        const issues = [];
        if (!sectionIds.length) issues.push({ level: 'warn', text: 'Choose at least one section.' });
        const duplicate = ds().assignments.find((x) => x.id !== (editing ? a.id : '__new__') && x.courseId === courseId && x.sectionIds.some((sid) => sectionIds.includes(sid)));
        if (duplicate) issues.push({ level: 'error', text: `This course is already assigned to ${duplicate.sectionIds.filter((sid) => sectionIds.includes(sid)).map((sid) => ds().sections.find((s) => s.id === sid)?.label || sid).join(', ')}.` });
        if (course && sectionIds.length) {
          const expected = attendance.value ? Number(attendance.value) : null;
          const candidates = roomCandidatesFor(ds(), course, sectionIds, expected, [...rooms.selectedOptions].map((o) => o.value));
          if (!candidates.length) issues.push({ level: 'error', text: `No eligible ${course.requiredRoomType} room can accommodate this attendance and the required features.` });
        }
        if (course && teacher) {
          const load = assignedHoursByTeacher().get(teacher.id) || 0;
          const projected = load - (editing ? (ds().courses.find((c) => c.id === existing?.courseId)?.contactHours || 0) : 0) + course.contactHours;
          if (projected > teacher.maxWeeklyHours) issues.push({ level: 'warn', text: `Teacher load becomes ${projected}h / ${teacher.maxWeeklyHours}h.` });
        }
        const box = panel.querySelector('#assignmentValidation');
        box.innerHTML = issues.length
          ? `<div class="alert ${issues.some((i) => i.level === 'error') ? 'is-warn' : 'is-info'}">${icon(issues.some((i) => i.level === 'error') ? 'warning-circle' : 'warning')}<div>${issues.map((i) => `<b>${esc(i.text)}</b>`).join('<br>')}</div></div>`
          : `<div class="alert is-ok">${icon('check-circle')}<div><b>Assignment looks clear.</b><span>Room capacity, duplicate pair and teacher cap all pass.</span></div></div>`;
        return { issues, courseId, teacherId, sectionIds, notes: notes.value };
      };
      courseSelect.addEventListener('change', validate);
      teacherSelect.addEventListener('change', validate);
      attendance.addEventListener('input', validate);
      rooms.addEventListener('change', validate);
      panel.querySelectorAll('input[name="sections"]').forEach((x) => x.addEventListener('change', validate));
      validate();
    },
    onSubmit: async (data, form) => {
      const courseId = String(data.get('courseId') || '');
      const teacherId = String(data.get('teacherId') || '');
      const sectionIds = data.getAll('sections').map(String);
      const studentCount = data.get('studentCount') ? Number(data.get('studentCount')) : null;
      const roomLock = data.getAll('roomLock').map(String);
      if (!courseId || !teacherId || !sectionIds.length) { showFormError('Choose a course, a teacher and at least one section.'); return; }
      const duplicate = ds().assignments.find((x) => x.id !== (editing ? a.id : '__new__') && x.courseId === courseId && x.sectionIds.some((sid) => sectionIds.includes(sid)));
      if (duplicate) { showFormError('This course is already assigned to one of the selected sections.'); return; }
      const course = ds().courses.find((c) => c.id === courseId);
      if (studentCount !== null && (!Number.isInteger(studentCount) || studentCount < 1)) { showFormError('Expected attendance must be a positive whole number.'); return; }
      if (!roomCandidatesFor(ds(), course, sectionIds, studentCount, roomLock).length) { showFormError('No eligible room can seat this class with the required room features.'); return; }
      const patternText = String(data.get('blockPattern') || '').trim();
      let blockPattern = course?.type === 'lab' ? [3] : patternText ? patternText.split('+').map((x) => Number(x.trim())) : [];
      // A default pattern left over from another course is not carried across.
      if (course?.type !== 'lab' && source && source.courseId !== courseId && patternText === (source.blockPattern || []).join('+')) blockPattern = [];
      if (blockPattern.length && (blockPattern.some((n) => !Number.isInteger(n) || n < 1) || blockPattern.reduce((x, y) => x + y, 0) !== Number(course.contactHours))) {
        showFormError(`The session pattern must add up to ${course.contactHours} contact hours, for example 2+1.`); return;
      }
      const assignment = {
        ...(existing || {}),
        id: editing ? existing.id : `A-${Math.random().toString(36).slice(2, 8).toUpperCase()}`,
        courseId, teacherId, sectionIds: [...new Set(sectionIds)], studentCount, roomLock,
        kind: course?.type || 'lecture',
        blockPattern,
        shared: sectionIds.length > 1,
        notes: String(data.get('notes') || '').trim(),
      };
      upsertAssignment(assignment);
      closeOverlay();
      toast(editing ? 'Assignment updated' : copyFrom ? 'Assignment duplicated' : 'Assignment added', 'success', `${course?.code || courseId} · ${sectionIds.length} section${sectionIds.length === 1 ? '' : 's'}`);
      render();
    },
  });
}

/* ------------------------------------------------------------------ */
/* Generate / API / repair                                             */
/* ------------------------------------------------------------------ */
async function runGenerate() {
  if (ui.generate.running) return;
  const original = state.schedule;
  const locks = lockedSessions(original);
  if (locks.length && state.settings.mode !== 'api') {
    toast('Locked sessions need the Solver API', 'error', 'Switch the solver mode to API, or remove the locks.');
    return;
  }
  const v = validation();
  if (v.errors.length) {
    toast('Fix the blocking dataset issues first', 'error', [v.errors[0].message, v.errors[0].detail].filter(Boolean).join(' · '));
    go('assignments');
    return;
  }
  ui.generate.running = true;
  ui.generate.failure = null;
  const runDatasetSignature = datasetSignature(ds());
  ui.generate.log = [{ at: new Date().toISOString(), text: 'Compiled dataset into a solve request.' }];
  render();
  const started = Date.now();
  const ticker = setInterval(() => { const el = $('#solveElapsed'); if (el) el.textContent = Math.round((Date.now() - started) / 1000); }, 500);
  await new Promise((r) => setTimeout(r, 80));

  try {
    let schedule;
    if (state.settings.mode === 'api') {
      if (!state.settings.endpoint.trim()) throw new Error('Enter a solver API endpoint in settings.');
      try {
        schedule = await callSolverApi(locks);
      } catch (err) {
        // The preview scheduler cannot honour locks, and cannot overturn a rejection.
        if (!state.settings.fallbackMock || locks.length || err.status !== 'unreachable') throw err;
        toast('Solver API unavailable — generated with local preview', 'info', err.message);
        schedule = generateLocal();
      }
    } else {
      schedule = generateLocal();
    }
    if (datasetSignature(ds()) !== runDatasetSignature || state.schedule !== original) {
      throw new Error('The dataset or timetable changed during the solve. Generate again with the latest data.');
    }
    ui.generate.result = schedule;
    ui.generate.source = schedule.source;
    const conflicts = (schedule.violations || []).length;
    const unplaced = (schedule.unassigned || []).length;
    if (conflicts || unplaced) {
      ui.generate.result = null;
      ui.generate.failure = { status: 'incomplete_result', message: `${conflicts} hard findings · ${unplaced} unplaced sessions.`, issues: [] };
      toast('Timetable was not saved', 'error', 'The previous timetable is preserved.');
    } else {
      if (locks.length) acceptCandidate(original, schedule, locks);
      setSchedule(schedule);
      toast('Timetable generated', 'success', `${schedule.sessions.length} sessions · ${schedule.stats?.gaps ?? 0} idle gaps`);
    }
  } catch (err) {
    ui.generate.failure = { status: err.status, message: err.message || 'Unknown error', issues: err.issues || [] };
    toast('Generation failed', 'error', err.message || 'Unknown error');
  } finally {
    clearInterval(ticker);
    ui.generate.running = false;
    render();
  }
}

function generateLocal() {
  const result = generateSchedule(ds(), {
    ...ds().constraints,
    seed: Number(state.settings.seed ?? 42),
    restarts: 8,
    maxDaysPerSection: Number(ds().constraints.maxDaysPerSection) || 4,
    minDaysPerSection: Number(ds().constraints.minDaysPerSection) || 4,
    maxDailyHours: Number(ds().constraints.maxDailyHours) || 7,
    maxTeacherDailyHours: Number(ds().constraints.maxTeacherDailyHours) || 5,
    gapTarget: Number.isFinite(Number(ds().constraints.gapTarget)) ? Number(ds().constraints.gapTarget) : 1,
    protectLunch: Boolean(ds().constraints.protectLunch),
  });
  return {
    schema: 'orarium.schedule.v1',
    generatedAt: result.generatedAt,
    source: 'mock',
    solver: { mode: 'mock', seed: Number(state.settings.seed ?? 42), elapsedMs: result.elapsedMs },
    stats: result.stats,
    unassigned: result.unassigned,
    violations: result.violations,
    sessions: result.sessions,
  };
}

async function callSolverApi(locks = []) {
  const request = { ...compileSolveRequest(ds(), state.settings), locked: locks.map(toPlacement) };
  const data = await api(state.settings.endpoint, request, {
    timeoutMs: (Number(state.settings.timeLimitSec) || 30) * 1000 + 15000, token: state.settings.token,
  });
  return normalizeScheduleResponse(data, ds(), 'api');
}

function openManualEdit() {
  const original = state.schedule;
  if (!original || isScheduleStale() || original.unassigned?.length || original.violations?.length) {
    toast('A current, complete timetable is required', 'error'); return;
  }
  const unlocked = original.sessions.filter((s) => !(original.lockedSessions || []).includes(s.id));
  if (!unlocked.length) { toast('No unlocked sessions available', 'error'); return; }
  const signature = datasetSignature(ds());
  openModal({ title: 'Edit a session', kicker: 'Timetable', wide: true,
    body: `<p class="modal-copy">Choose a new placement. The whole timetable will be checked before you can save it.</p>
      <div class="field"><label for="editSession">Session</label><select id="editSession">${unlocked.map((s, i) => `<option value="${i}">${esc(s.courseId)} · ${esc(s.day)} ${esc(slotTime(ds().timeGrid, s.startSlot).start)} · ${esc((s.sectionIds || []).join(', '))}</option>`).join('')}</select></div>
      <div class="field-grid"><div class="field"><label for="editDay">Day</label><select id="editDay">${ds().timeGrid.days.map((d) => `<option value="${attr(d)}">${esc(d)}</option>`).join('')}</select></div>
      <div class="field"><label for="editStart">Starting period</label><select id="editStart">${ds().timeGrid.slots.map((s) => `<option value="${slotId(s)}">${esc(s.start)}</option>`).join('')}</select></div></div>
      <div class="field"><label for="editRoom">Room</label><select id="editRoom"><option value="">Online</option>${ds().rooms.map((r) => `<option value="${attr(r.id)}">${esc(r.name)}</option>`).join('')}</select></div><div class="form-error" id="formError"></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" data-check-edit>Check change</button>',
    onMount: (panel) => {
      const session = panel.querySelector('#editSession');
      const day = panel.querySelector('#editDay');
      const start = panel.querySelector('#editStart');
      const room = panel.querySelector('#editRoom');
      const fill = () => { const s = unlocked[Number(session.value)]; day.value = s.day; start.value = String(s.startSlot); room.value = s.roomId || ''; };
      session.addEventListener('change', fill); fill();
      panel.querySelector('[data-check-edit]').addEventListener('click', async (event) => {
        const button = event.currentTarget;
        button.disabled = true;
        try {
          const target = unlocked[Number(session.value)];
          const problem = compileEngineProblem(ds());
          const placements = original.sessions.map((s) => {
            if (s !== target) return toPlacement(s);
            const startSlot = Number(start.value);
            return toPlacement({ ...s, day: day.value, startSlot, roomId: room.value || null,
              slots: Array.from({ length: s.duration }, (_, i) => startSlot + i) });
          });
          const schedule = { problem_id: problem.problem_id, placements };
          const data = await api('/api/verify', { schema: 'orarium.verify.request.v1', problem, schedule });
          if (data.verification.hard_violations) throw new Error(`Change rejected: ${data.verification.violations.map((v) => statusLabel(v.type)).join(', ')}`);
          if (!panel.isConnected) return;
          if (datasetSignature(ds()) !== signature || state.schedule !== original) throw new Error('The timetable or data changed; open the editor again.');
          const updated = normalizeScheduleResponse({ schedule, report: { verification: data.verification } }, ds(), 'api');
          acceptCandidate(original, updated, original.sessions.filter((s) => s !== target));
          openModal({ title: 'Review session change', kicker: 'Timetable',
            body: `<p class="modal-copy">${esc(target.courseId)}: ${esc(target.day)} ${esc(slotTime(ds().timeGrid, target.startSlot).start)} · ${esc(target.roomId || 'Online')} → ${esc(day.value)} ${esc(slotTime(ds().timeGrid, Number(start.value)).start)} · ${esc(room.value || 'Online')}</p><p>All mandatory constraints passed.</p>`,
            footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" data-save-edit>Save timetable</button>',
            onMount: (review) => review.querySelector('[data-save-edit]').addEventListener('click', () => {
              if (datasetSignature(ds()) !== signature || state.schedule !== original) { toast('Timetable changed. Try again.', 'error'); closeOverlay(); return; }
              setSchedule(updated); closeOverlay(); render(); toast('Session updated', 'success');
            }) });
        } catch (error) { showFormError(error.message); button.disabled = false; }
      });
    } });
}

function describePlacement(s) {
  return `${s.day} ${slotTime(ds().timeGrid, s.startSlot).start} · ${s.roomId || 'Online'}`;
}

/* Show every change and save only on confirmation, if nothing moved meanwhile. */
function reviewProposal({ original, signature, updated, note = '', onSave }) {
  const courses = new Map(ds().courses.map((c) => [c.id, c]));
  const changes = changedSessions(original, updated);
  openModal({ title: 'Review proposed changes', kicker: 'Timetable', wide: true,
    body: `${note ? `<p class="modal-copy">${esc(note)}</p>` : ''}${changes.length ? changes.map(({ before, after }) => `<div class="panel-list-row"><div><b>${esc(courses.get(after.courseId)?.code || after.courseId)} · ${esc(after.sectionIds.join(', '))}</b><small>${esc(describePlacement(before))} → ${esc(describePlacement(after))}</small></div></div>`).join('') : '<p class="modal-copy">No placements need to change.</p>'}
      <p class="modal-copy">The complete timetable passed independent verification. ${original.sessions.length - changes.length} sessions stay where they are.</p>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" data-accept-proposal>Save timetable</button>',
    onMount: (panel) => panel.querySelector('[data-accept-proposal]').addEventListener('click', () => {
      if (datasetSignature(ds()) !== signature || state.schedule !== original) { toast('The timetable or data changed. Run it again.', 'error'); closeOverlay(); return; }
      onSave();
      setSchedule(updated);
      ui.generate.result = null;
      closeOverlay(); render(); toast('Timetable saved', 'success', `${changes.length} sessions changed`);
    }),
  });
}

const failureText = (error) => `${STATUS_LABELS[error.status] ? `${STATUS_LABELS[error.status]}: ` : ''}${error.message} Nothing was changed.`;

/* Regeneration needs one saved placement for every current teaching block. */
function matchesAllocations(schedule) {
  const expected = new Set(expandSessions(ds()).map(keyText));
  return schedule.sessions.length === expected.size && schedule.sessions.every((s) => expected.has(keyText(s)));
}

function openSelectiveRegeneration() {
  const original = state.schedule;
  if (!original) { toast('Generate a timetable first', 'info'); return; }
  if (!matchesAllocations(original)) {
    toast('The teaching allocations changed', 'error', 'Session blocks were added or removed. Use Generate; locked sessions are kept.');
    return;
  }
  const sessions = original.sessions;
  const courses = new Map(ds().courses.map((c) => [c.id, c]));
  const teachers = new Map(ds().teachers.map((t) => [t.id, t]));
  const sectionLabel = (id) => ds().sections.find((s) => s.id === id)?.label || id;
  const savedLocks = new Set(original.lockedSessions || []);
  const broken = new Set(validateSessions(ds(), sessions, ds().constraints).violations.map((v) => v.session).filter(Boolean));
  openModal({
    title: 'Regenerate selected sessions',
    kicker: 'Timetable',
    wide: true,
    body: `<p class="modal-copy">Choose the sessions allowed to move. Locked and unselected sessions stay fixed. Shared classes affect every section listed.${broken.size ? ` ${broken.size} session(s) break a current rule and are pre-selected.` : ''}</p>
      <div class="field-grid"><div class="field"><label for="scopeSections">Select sections</label><select id="scopeSections" multiple size="5">${ds().sections.map((s) => `<option value="${attr(s.id)}">${esc(s.label || s.id)}</option>`).join('')}</select></div>
      <div class="field"><label for="scopeTeachers">Select teachers</label><select id="scopeTeachers" multiple size="5">${ds().teachers.map((t) => `<option value="${attr(t.id)}">${esc(t.name || t.id)}</option>`).join('')}</select></div></div>
      <div class="inline-actions"><button class="btn btn-ghost btn-sm" type="button" data-select-scope>Select matching sessions</button><button class="btn btn-ghost btn-sm" type="button" data-select-none>Clear selection</button></div>
      <div class="alert is-info" id="scopePreview" role="status"></div>
      <div class="panel-list">${sessions.map((s, i) => `<div class="panel-list-row"><div><b>${esc(courses.get(s.courseId)?.code || s.courseId)}</b><small>${esc(describePlacement(s))} · ${esc(s.sectionIds.map(sectionLabel).join(', '))} · ${esc(teachers.get(s.teacherId)?.name || s.teacherId)}</small></div><label><input type="checkbox" data-select-session="${i}" ${broken.has(s.id) ? 'checked' : ''}> Select</label><label><input type="checkbox" data-lock-session="${i}" ${savedLocks.has(s.id) ? 'checked' : ''}> Lock</label></div>`).join('')}</div>
      <div class="form-error" id="formError"></div>`,
    footer: `<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-ghost" data-save-locks>Save locks</button><button class="btn btn-primary" data-run-selection>Preview changes</button>`,
    onMount: (panel) => {
      const checked = (name) => [...panel.querySelectorAll(`[data-${name}-session]:checked`)].map((e) => sessions[Number(e.dataset[`${name}Session`])]);
      const preview = () => {
        const selected = checked('select');
        const locked = new Set(checked('lock'));
        const movable = selected.filter((s) => !locked.has(s));
        const sections = [...new Set(movable.flatMap((s) => s.sectionIds))];
        const shared = movable.filter((s) => s.sectionIds.length > 1).length;
        panel.querySelector('#scopePreview').innerHTML = `${icon('info')}<div><b>${movable.length} of ${sessions.length} sessions may move.</b><span>${selected.length - movable.length} selected but locked · ${sessions.length - movable.length} stay fixed · ${shared} shared classes</span><span>Sections affected: ${esc(sections.map(sectionLabel).join(', ') || 'none')}</span><span>Teachers affected: ${esc([...new Set(movable.map((s) => teachers.get(s.teacherId)?.name || s.teacherId))].join(', ') || 'none')}</span></div>`;
      };
      panel.querySelector('.overlay-body').addEventListener('change', preview);
      preview();
      panel.querySelector('[data-select-scope]').addEventListener('click', () => {
        const sections = new Set([...panel.querySelector('#scopeSections').selectedOptions].map((o) => o.value));
        const chosen = new Set([...panel.querySelector('#scopeTeachers').selectedOptions].map((o) => o.value));
        panel.querySelectorAll('[data-select-session]').forEach((checkbox) => {
          const session = sessions[Number(checkbox.dataset.selectSession)];
          checkbox.checked = chosen.has(session.teacherId) || session.sectionIds.some((id) => sections.has(id));
        });
        preview();
      });
      panel.querySelector('[data-select-none]').addEventListener('click', () => {
        panel.querySelectorAll('[data-select-session]').forEach((c) => { c.checked = false; });
        preview();
      });
      panel.querySelector('[data-save-locks]').addEventListener('click', () => {
        if (state.schedule !== original) { toast('Timetable changed. Open this dialog again.', 'error'); closeOverlay(); return; }
        // Saving locks must not mark an out-of-date timetable as current.
        state.schedule.lockedSessions = checked('lock').map((s) => s.id);
        persist();
        closeOverlay(); render(); toast('Session locks saved', 'success');
      });
      panel.querySelector('[data-run-selection]').addEventListener('click', async (event) => {
        const selected = checked('select');
        const locked = checked('lock');
        if (!selected.length) { showFormError('Select at least one session.'); return; }
        const signature = datasetSignature(ds());
        const button = event.currentTarget;
        button.disabled = true;
        button.textContent = 'Searching…';
        try {
          const { updated, report } = await requestRegeneration({ dataset: ds(), original, selected, locked, settings: state.settings });
          if (!panel.isConnected) return;
          if (datasetSignature(ds()) !== signature || state.schedule !== original) throw new Error('The timetable or data changed during regeneration.');
          reviewProposal({ original, signature, updated, onSave: () => {},
            note: report.minimal_change_proven ? 'This is the smallest possible number of changes for the selected scope.' : '' });
        } catch (error) {
          showFormError(failureText(error));
          button.disabled = false;
          button.textContent = 'Preview changes';
        }
      });
    },
  });
}

function openRepair() {
  if (!state.schedule) { toast('Generate a timetable first', 'info'); return; }
  if (isScheduleStale() || (state.schedule.unassigned || []).length || (state.schedule.violations || []).length) {
    toast('Repair needs a current, complete timetable', 'error', 'After editing data, use Regenerate selection instead.');
    return;
  }
  const teachers = ds().teachers;
  const rooms = ds().rooms;
  let type = ui.timetable.mode === 'room' ? 'room' : 'teacher';
  const slots = new Set();
  const preferred = { teacher: ui.timetable.entity.teacher, room: ui.timetable.entity.room };
  const optionsFor = (next) => (next === 'teacher' ? teachers : rooms)
    .map((x) => `<option value="${attr(x.id)}" ${x.id === preferred[next] ? 'selected' : ''}>${esc(x.name)}</option>`)
    .join('');
  openModal({
    title: 'Re-schedule / repair',
    kicker: 'Disruption',
    wide: false,
    body: `<div class="form">
      <p class="modal-copy">Keep the current week and move only the sessions touched by a sudden closure or unavailability.</p>
      <div class="field"><label>Disruption type</label><div class="seg" role="group"><button type="button" class="${type === 'teacher' ? 'is-active' : ''}" data-repair-type="teacher">Teacher unavailable</button><button type="button" class="${type === 'room' ? 'is-active' : ''}" data-repair-type="room">Room closed</button></div></div>
      <div class="field"><label for="repairEntity">Entity</label><select id="repairEntity">${optionsFor(type)}</select></div>
      <div class="field-grid"><div class="field"><label for="repairDay">Day</label><select id="repairDay">${ds().timeGrid.days.map((d) => `<option value="${attr(d)}">${esc(d)}</option>`).join('')}</select></div><div class="field"><div class="config-label" style="margin-bottom:5px"><label for="repairSlots">Affected slots</label><button type="button" class="link-btn" data-repair-all>All day</button></div><div class="day-chips" id="repairSlots">${ds().timeGrid.slots.map((s) => `<button type="button" class="day-chip" data-repair-slot="${slotId(s)}">${esc(s.start.slice(0, 5))}</button>`).join('')}</div></div></div>
      <div class="field"><label for="repairReason">Reason</label><input id="repairReason" placeholder="e.g. medical leave / lab maintenance" /></div>
      <div class="alert is-info" id="repairPreview" role="status"></div>
      <div class="form-error" id="formError"></div>
    </div>`,
    footer: `<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" data-run-repair>${icon('wrench')} Preview repair</button>`,
    onMount: (panel) => {
      const entity = panel.querySelector('#repairEntity');
      const original = state.schedule;
      const disruption = () => ({ type, id: entity.value, day: panel.querySelector('#repairDay').value,
        slots: [...slots].sort((a, b) => a - b), reason: panel.querySelector('#repairReason').value });
      const affectedBy = (d) => original.sessions.filter((s) => s.day === d.day && s.slots.some((x) => slots.has(x))
        && (d.type === 'teacher' ? s.teacherId === d.id : s.roomId === d.id));
      const preview = () => {
        const d = disruption();
        const affected = affectedBy(d);
        const locked = repairBlockedLocks(original, d).length;
        panel.querySelector('#repairPreview').innerHTML = `${icon('info')}<div><b>${affected.length} session(s) affected${locked ? ` · ${locked} locked` : ''}.</b><span>${esc(affected.map((s) => `${s.courseId} (${s.sectionIds.join(', ')}) ${describePlacement(s)}`).join('; ') || 'Only these may move; every other placement stays fixed.')}</span></div>`;
      };
      const paint = () => panel.querySelectorAll('[data-repair-slot]').forEach((b) => b.classList.toggle('is-on', slots.has(Number(b.dataset.repairSlot))));
      panel.querySelectorAll('[data-repair-type]').forEach((b) => b.addEventListener('click', () => {
        type = b.dataset.repairType;
        panel.querySelectorAll('[data-repair-type]').forEach((x) => x.classList.toggle('is-active', x === b));
        entity.innerHTML = optionsFor(type);
        preview();
      }));
      panel.querySelectorAll('[data-repair-slot]').forEach((b) => b.addEventListener('click', () => {
        const slot = Number(b.dataset.repairSlot);
        if (slots.has(slot)) slots.delete(slot); else slots.add(slot);
        paint(); preview();
      }));
      panel.querySelector('[data-repair-all]').addEventListener('click', () => { ds().timeGrid.slots.forEach((s) => slots.add(slotId(s))); paint(); preview(); });
      entity.addEventListener('change', preview);
      panel.querySelector('#repairDay').addEventListener('change', preview);
      preview();
      panel.querySelector('[data-run-repair]').addEventListener('click', async (event) => {
        if (!slots.size) { showFormError('Select at least one affected slot.'); return; }
        const d = disruption();
        const signature = datasetSignature(ds());
        if (state.schedule !== original) { showFormError('The timetable changed. Open repair again.'); return; }
        const blockedLocks = repairBlockedLocks(original, d);
        if (blockedLocks.length) { showFormError(`${blockedLocks.length} locked session(s) conflict with this disruption. Unlock them or change the disruption.`); return; }
        // Work on a copy until a complete, verified repair is accepted.
        const candidate = structuredClone(ds());
        const listName = type === 'teacher' ? 'teachers' : 'rooms';
        const keyName = type === 'teacher' ? 'hardUnavailable' : 'unavailable';
        const target = candidate[listName].find((x) => x.id === d.id);
        const windows = target[keyName] || [];
        const existing = windows.find((w) => w.day === d.day);
        if (existing) existing.slots = [...new Set([...existing.slots, ...d.slots])].sort((a, b) => a - b);
        else windows.push({ day: d.day, slots: [...d.slots], reason: d.reason });
        target[keyName] = windows;
        const apply = () => { ds()[listName].find((x) => x.id === d.id)[keyName] = target[keyName]; };
        const affected = affectedBy(d);
        if (!affected.length) {
          apply(); setSchedule(original); closeOverlay(); render();
          toast('Unavailability recorded', 'success', 'No scheduled session was affected.');
          return;
        }
        const button = event.currentTarget;
        button.disabled = true;
        try {
          const { updated } = await requestRegeneration({ dataset: candidate, original, selected: affected, locked: lockedSessions(original), settings: state.settings });
          if (!panel.isConnected) return;
          if (state.schedule !== original || datasetSignature(ds()) !== signature) throw new Error('The timetable or data changed during repair.');
          updated.source = 'repair';
          reviewProposal({ original, signature, updated, onSave: apply, note: 'Saving also records the unavailability on the teacher or room.' });
        } catch (error) {
          showFormError(failureText(error)); button.disabled = false;
        }
      });
    },
  });
}

/* ------------------------------------------------------------------ */
/* Quick JSON import                                                   */
/* ------------------------------------------------------------------ */
function openQuickImport() {
  let rawText = ui.import.raw || '';
  const kind = ui.import.kind || 'auto';
  const mode = ui.import.mode || 'merge';
  openModal({
    title: 'Data import',
    kicker: 'Bulk data',
    wide: true,
    body: `<div class="form">
      <p class="modal-copy">Paste JSON, or choose a JSON dataset, or a CSV / Excel file of teaching allocations or faculty availability. Allocation files use existing course, teacher and section IDs; separate multiple values with |.</p>
      <div class="import-area">
        <textarea class="json-input" id="importText" placeholder='Paste JSON here — e.g. { "teachers": [ … ] } or a full dataset.'>${esc(rawText)}</textarea>
        <div class="import-drop"><span>${icon('upload-simple')} Choose a .json, .csv or .xlsx file</span><label for="importFile">Browse file<input id="importFile" type="file" accept=".json,.csv,.xlsx,application/json,text/csv,${XLSX_TYPE}" hidden /></label></div>
        <div class="inline-actions"><span class="muted">Templates:</span>
          <button class="btn btn-ghost btn-sm" type="button" data-template="assignment-csv">Allocation CSV</button><button class="btn btn-ghost btn-sm" type="button" data-template="assignment-xlsx">Allocation Excel</button>
          <button class="btn btn-ghost btn-sm" type="button" data-template="availability-csv">Availability CSV</button><button class="btn btn-ghost btn-sm" type="button" data-template="availability-xlsx">Availability Excel</button></div>
        <div class="field-grid three">
          <div class="field"><label for="importKind">Import as</label><select id="importKind">${['auto', 'full', 'teachers', 'rooms', 'courses', 'sections', 'assignments', 'availability'].map((k) => `<option value="${k}" ${kind === k ? 'selected' : ''}>${k === 'auto' ? 'Auto-detect' : k[0].toUpperCase() + k.slice(1)}</option>`).join('')}</select></div>
          <div class="field"><label for="importMode">Mode</label><select id="importMode"><option value="merge" ${mode === 'merge' ? 'selected' : ''}>Merge by ID</option><option value="replace" ${mode === 'replace' ? 'selected' : ''}>Replace dataset</option></select></div>
          <div class="field"><label>&nbsp;</label><button class="btn btn-ghost" type="button" id="loadExample">Load example</button></div>
        </div>
      </div>
      <div id="importPreview" aria-live="polite"></div>
      <details class="import-schema"><summary>Expected shapes</summary><pre>${esc(JSON.stringify(examplePayload('full'), null, 2).slice(0, 1800))}…</pre></details>
    </div>`,
    footer: `<button class="btn btn-ghost" type="button" id="downloadSchema">${icon('download-simple')} Schema</button><span style="flex:1"></span><button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-ghost" type="button" id="validateImport">${icon('check')} Validate</button><button class="btn btn-primary" type="button" id="applyImport">${icon('upload-simple')} Import</button>`,
    onMount: (panel) => {
      const text = panel.querySelector('#importText');
      const previewBox = panel.querySelector('#importPreview');
      const kindSelect = panel.querySelector('#importKind');
      const problem = (title, message, items = []) => {
        previewBox.innerHTML = `<div class="alert is-warn" role="alert">${icon('warning-circle')}<div><b>${esc(title)}</b><span>${esc(message)}</span>${items.length ? `<ul>${items.slice(0, 30).map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}</div></div>`;
      };
      const parse = () => {
        try { return JSON.parse(text.value); } catch (e) { problem('Could not read this JSON.', e.message); return null; }
      };
      const getPreview = (data) => {
        const selected = kindSelect.value;
        const detected = selected === 'auto' ? detectImportKind(data) : selected;
        if (detected === 'full') {
          const dsPreview = normalizeDataset(data);
          const v = validateDataset(dsPreview);
          return { detected, counts: { teachers: dsPreview.teachers.length, rooms: dsPreview.rooms.length, courses: dsPreview.courses.length, sections: dsPreview.sections.length, assignments: dsPreview.assignments.length }, errors: v.errors.slice(0, 5), warnings: v.warnings.slice(0, 3) };
        }
        let list = data;
        if (!Array.isArray(list)) {
          list = data[detected];
          if (!Array.isArray(list) && detected === 'rooms') list = data.labs;
        }
        if (!Array.isArray(list)) throw new Error(`Expected an array for ${detected}.`);
        return { detected, counts: { [detected]: list.length }, errors: [], warnings: [] };
      };
      const renderPreview = (data) => {
        try {
          const preview = getPreview(data);
          const countText = Object.entries(preview.counts).filter(([, n]) => n).map(([k, n]) => `${n} ${n === 1 && k.endsWith('s') ? k.slice(0, -1) : k}`).join(' · ');
          previewBox.innerHTML = `<div class="import-preview"><b>${preview.detected === 'full' ? 'Full dataset' : preview.detected[0].toUpperCase() + preview.detected.slice(1)} detected</b><div class="meta-line" style="margin-top:4px">${esc(countText || 'No entities found')}</div>
            ${preview.errors.length ? `<ul>${preview.errors.map((e) => `<li><i class="ph ph-warning-circle"></i><span>${esc(e.message)}${e.detail ? ` · ${esc(e.detail)}` : ''}</span></li>`).join('')}</ul>` : `<ul><li class="is-ok"><i class="ph ph-check-circle"></i><span>Shape looks valid.</span></li></ul>`}
            ${preview.warnings.length ? `<ul>${preview.warnings.map((w) => `<li><i class="ph ph-warning"></i><span>${esc(w.message)} · ${esc(w.detail)}</span></li>`).join('')}</ul>` : ''}
          </div>`;
        } catch (e) { problem('Could not read this data.', e.message); }
      };
      /* Turn tabular rows into the JSON that will be imported, so it can be reviewed first. */
      const fromRows = (rows) => {
        const header = (rows.find((r) => r.some((c) => String(c).trim())) || []).map((c) => String(c).trim());
        const availability = header.includes('periods');
        const value = availability ? { teachers: applyAvailabilityRows(ds(), rows) } : { assignments: rowsToAssignments(rows) };
        kindSelect.value = availability ? 'teachers' : 'assignments';
        panel.querySelector('#importMode').value = 'merge';
        return JSON.stringify(value, null, 2);
      };
      text.addEventListener('input', () => { ui.import.raw = text.value; });
      panel.querySelector('#importFile').addEventListener('change', async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        e.target.value = '';
        // A file that fails to load must not leave earlier content ready to import.
        text.value = ''; ui.import.raw = '';
        try {
          const name = file.name.toLowerCase();
          let content;
          if (name.endsWith('.xlsx')) {
            const sheets = await readSheets(file);
            const wanted = kindSelect.value === 'availability' ? ['teacherId', 'periods'] : null;
            let rows;
            if (wanted) rows = sheetWithHeaders(sheets, wanted);
            else {
              try { rows = sheetWithHeaders(sheets, ['courseId', 'sectionIds']); }
              catch { rows = sheetWithHeaders(sheets, ['teacherId', 'periods']); }
            }
            content = fromRows(rows);
          } else if (name.endsWith('.csv')) content = fromRows(parseCSVRows(await file.text()));
          else content = await file.text();
          text.value = content;
          ui.import.raw = content;
          const data = parse();
          if (data) renderPreview(data);
        } catch (err) { problem(`Could not import ${file.name}.`, err.problems ? `${err.problems.length} problem(s). Nothing was imported.` : err.message, err.problems || []); }
      });
      panel.querySelectorAll('[data-template]').forEach((button) => button.addEventListener('click', async () => {
        const [what, format] = button.dataset.template.split('-');
        const assignment = what === 'assignment';
        const filename = `orarium-${assignment ? 'allocation' : 'availability'}-template.${format}`;
        try {
          if (format === 'csv') downloadFile(filename, assignment ? ASSIGNMENT_TEMPLATE : AVAILABILITY_TEMPLATE, 'text/csv');
          else {
            const reference = [['Teacher ID', 'Teacher'], ...ds().teachers.map((t) => [t.id, t.name])];
            const periods = [['Period', 'Time'], ...ds().timeGrid.slots.map((s, i) => [i + 1, `${s.start}-${s.end}`])];
            const sheets = [{ name: assignment ? 'Assignments' : 'Availability', rows: assignment ? ASSIGNMENT_TEMPLATE_ROWS.slice(0, 1) : AVAILABILITY_TEMPLATE_ROWS.slice(0, 1) },
              { name: 'Example', rows: assignment ? ASSIGNMENT_TEMPLATE_ROWS : AVAILABILITY_TEMPLATE_ROWS }, { name: 'Teachers', rows: reference }, { name: 'Periods', rows: periods }];
            if (assignment) sheets.push({ name: 'Courses', rows: [['Course ID', 'Code', 'Hours'], ...ds().courses.map((c) => [c.id, c.code, c.contactHours])] },
              { name: 'Sections', rows: [['Section ID', 'Label', 'Strength'], ...ds().sections.map((s) => [s.id, s.label, s.strength])] });
            downloadFile(filename, await buildWorkbook(sheets), XLSX_TYPE);
          }
        } catch (err) { problem('Could not create the template.', err.message); }
      }));
      panel.querySelector('#validateImport').addEventListener('click', () => { const data = parse(); if (data) renderPreview(data); });
      panel.querySelector('#loadExample').addEventListener('click', () => {
        const sample = examplePayload('full');
        text.value = JSON.stringify(sample, null, 2);
        ui.import.raw = text.value;
        renderPreview(sample);
      });
      panel.querySelector('#downloadSchema').addEventListener('click', () => downloadFile('orarium-schema-example.json', JSON.stringify(examplePayload('full'), null, 2)));
      panel.querySelector('#applyImport').addEventListener('click', () => {
        const data = parse();
        if (!data) return;
        const result = importJSON(data, kindSelect.value === 'availability' ? 'teachers' : kindSelect.value, panel.querySelector('#importMode').value);
        if (!result.ok) { problem('Import stopped.', result.errors.join(' ')); return; }
        closeOverlay();
        ui.import.raw = '';
        if (!state.schedule) { ui.generate.result = null; ui.generate.log = []; }
        toast('Data imported', 'success', Object.entries(result.counts).filter(([, n]) => n).map(([k, n]) => `${n} ${k}`).join(' · ') || 'Dataset updated');
        render();
      });
      if (rawText) renderPreview(parse() || {});
    },
  });
}

/* ------------------------------------------------------------------ */
/* Settings / term menu                                                */
/* ------------------------------------------------------------------ */
function openTeachingGrid() {
  const grid = ds().timeGrid;
  if (grid.slots.some((slot, index) => slotId(slot) !== index)) {
    toast('Teaching hours use nonstandard period IDs', 'error', 'Import a grid with consecutive IDs before editing it here.'); return;
  }
  const windows = labWindows(grid).map((w) => w.map((n) => n + 1).join('|')).join('\n');
  const blocked = blockedWindows(grid).map((w) => `${w.day},${w.slots.map((n) => n + 1).join('|')},${w.reason}`).join('\n');
  openModal({ title: 'Teaching hours and blocks', kicker: 'University policy', wide: true,
    body: `<form id="gridForm" class="form">
      <p class="modal-copy">Periods are numbered from 1, must be one hour and must run consecutively; use blocked windows for breaks. Changing the grid makes the current timetable out of date; review existing availability after changing times.</p>
      <div class="field"><label for="gridDays">Working days, comma separated</label><input id="gridDays" name="days" value="${attr(grid.days.join(', '))}" /></div>
      <div class="field"><label for="gridPeriods">Teaching periods, one HH:MM-HH:MM range per line</label><textarea id="gridPeriods" name="periods" rows="9">${esc(grid.slots.map((s) => `${s.start}-${s.end}`).join('\n'))}</textarea></div>
      <div class="field"><label for="gridLabs">Approved lab windows, one per line</label><textarea id="gridLabs" name="labs" rows="3">${esc(windows)}</textarea><small>Use three consecutive period numbers, for example 1|2|3.</small></div>
      <div class="field"><label for="gridBlocked">Mandatory blocked windows</label><textarea id="gridBlocked" name="blocked" rows="3">${esc(blocked)}</textarea><small>One per line: day,period numbers,reason. Example: Fri,5|6,Prayer. Leave blank if none are confirmed.</small></div>
      <div id="formError" class="form-error"></div></form>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" type="submit" form="gridForm">Save teaching hours</button>',
    onMount: (panel) => panel.querySelector('#gridForm').addEventListener('submit', (event) => {
      event.preventDefault();
      try {
        const form = new FormData(event.currentTarget);
        const next = parseTeachingGrid({ daysText: String(form.get('days')), periodsText: String(form.get('periods')),
          labsText: String(form.get('labs')), blockedText: String(form.get('blocked')) });
        const candidate = { ...ds(), timeGrid: next };
        const errors = validateDataset(candidate).errors.filter((e) => /unknown day or slot|unknown day|invalid pinned time/.test(e.message));
        if (errors.length) throw new Error(`${errors[0].message}: ${errors[0].detail}. Update that record first.`);
        if (Number(ds().constraints.minDaysPerSection) > next.days.length || Number(ds().constraints.maxDaysPerSection) > next.days.length) throw new Error('Adjust the preferred section-day settings to fit the working week first.');
        ds().timeGrid = next; persist(); closeOverlay(); render(); toast('Teaching hours saved', 'success');
      } catch (error) { showFormError(error.message); }
    }) });
}

function openSettings() {
  const c = ds().constraints;
  openModal({
    title: 'Solver settings',
    kicker: 'Configuration',
    wide: true,
    body: `<form id="settingsForm" class="form">
      <div class="form-section">
        <div class="field"><label>Mode</label><div class="seg" role="group"><button type="button" class="${state.settings.mode === 'mock' ? 'is-active' : ''}" data-settings-mode="mock">Local preview</button><button type="button" class="${state.settings.mode === 'api' ? 'is-active' : ''}" data-settings-mode="api">Solver API</button></div></div>
        <div class="field"><label for="setEndpoint">Endpoint</label><input id="setEndpoint" name="endpoint" value="${attr(state.settings.endpoint)}" placeholder="/api/solve" /></div>
        <div class="field"><label for="setToken">Bearer token (optional)</label><input id="setToken" name="token" type="password" value="${attr(state.settings.token)}" placeholder="Only stored in this browser" /></div>
        <div class="field-grid"><div class="field"><label for="setTime">Time limit (s)</label><input id="setTime" name="timeLimitSec" type="number" min="5" max="300" value="${attr(state.settings.timeLimitSec)}" /></div><div class="field"><label for="setSeed">Seed</label><input id="setSeed" name="seed" type="number" value="${attr(state.settings.seed)}" /></div></div>
        <div class="toggle-row"><div class="toggle-copy"><b>Fallback to local preview</b><span>When the API fails, generate in the browser instead.</span></div><button class="toggle ${state.settings.fallbackMock ? 'is-on' : ''}" type="button" data-settings-toggle="fallbackMock" aria-label="Fallback to local preview" aria-pressed="${state.settings.fallbackMock}"></button></div>
      </div>
      <div class="form-section">
        <div class="form-section-head"><div><h3>Default constraints</h3><p>Applied to new solves and the local preview.</p></div></div>
        <div class="field-grid three">
          <div class="field"><label for="setMaxDays">Max days / section</label><input id="setMaxDays" name="maxDaysPerSection" type="number" min="1" max="5" value="${attr(c.maxDaysPerSection)}" /></div>
          <div class="field"><label for="setMinDays">Min days / section</label><input id="setMinDays" name="minDaysPerSection" type="number" min="1" max="5" value="${attr(c.minDaysPerSection)}" /></div>
          <div class="field"><label for="setMaxDaily">Max section hours/day</label><input id="setMaxDaily" name="maxDailyHours" type="number" min="3" max="9" value="${attr(c.maxDailyHours)}" /></div>
          <div class="field"><label for="setTeacherDaily">Max teacher hours/day</label><input id="setTeacherDaily" name="maxTeacherDailyHours" type="number" min="1" max="9" value="${attr(c.maxTeacherDailyHours)}" /></div>
          <div class="field"><label for="setGap">Gap target (slots)</label><input id="setGap" name="gapTarget" type="number" min="0" max="4" value="${attr(c.gapTarget)}" /></div>
          <div class="field"><label>Lunch preference</label><div class="toggle-row" style="padding:0"><div class="toggle-copy"><span>Penalise 12:30–13:25</span></div><button class="toggle ${c.protectLunch ? 'is-on' : ''}" type="button" data-settings-toggle="protectLunch" aria-label="Prefer a lunch break" aria-pressed="${c.protectLunch}"></button></div></div>
        </div>
      </div>
      <div class="form-error" id="formError"></div>
    </form>`,
    footer: `<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" type="submit" form="settingsForm">Save settings</button>`,
    onMount: (panel) => {
      let mode = state.settings.mode;
      let fallbackMock = state.settings.fallbackMock;
      let protectLunch = Boolean(c.protectLunch);
      panel.querySelectorAll('[data-settings-mode]').forEach((b) => b.addEventListener('click', () => {
        mode = b.dataset.settingsMode;
        panel.querySelectorAll('[data-settings-mode]').forEach((x) => x.classList.toggle('is-active', x === b));
      }));
      panel.querySelector('[data-settings-toggle="fallbackMock"]')?.addEventListener('click', (e) => {
        fallbackMock = !fallbackMock;
        e.currentTarget.classList.toggle('is-on', fallbackMock);
        e.currentTarget.setAttribute('aria-pressed', String(fallbackMock));
      });
      panel.querySelector('[data-settings-toggle="protectLunch"]')?.addEventListener('click', (e) => {
        protectLunch = !protectLunch;
        e.currentTarget.classList.toggle('is-on', protectLunch);
        e.currentTarget.setAttribute('aria-pressed', String(protectLunch));
      });
      panel.querySelector('#settingsForm').addEventListener('submit', (e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        updateSettings({ mode, fallbackMock, endpoint: String(data.get('endpoint') || '').trim(), token: String(data.get('token') || ''), timeLimitSec: Number(data.get('timeLimitSec')) || 30, seed: Number(data.get('seed') ?? 42) });
        updateConstraints({ maxDaysPerSection: Number(data.get('maxDaysPerSection')) || 4, minDaysPerSection: Number(data.get('minDaysPerSection')) || 4, maxDailyHours: Number(data.get('maxDailyHours')) || 7, maxTeacherDailyHours: Number(data.get('maxTeacherDailyHours')) || 5, gapTarget: Number(data.get('gapTarget')) || 0, protectLunch });
        closeOverlay();
        toast('Settings saved', 'success');
        render();
      });
    },
  });
}

function openTermMenu() {
  const v = validation();
  openModal({
    title: 'Studio & dataset',
    kicker: 'Term',
    body: `<div class="form">
      <div class="panel-list">
        <div class="panel-list-row"><div><b>${esc(ds().meta.name || 'Untitled dataset')}</b><small>${esc(ds().meta.term || 'No term')} · ${esc(ds().meta.institution || 'No institution')}</small></div><span class="chip is-cobalt">${v.readiness}% ready</span></div>
        <div class="panel-list-row"><div><b>${ds().sections.length} sections · ${ds().teachers.length} teachers</b><small>${ds().assignments.length} assignments · ${ds().rooms.length} rooms</small></div><span class="mono muted" style="font-size:8px">local</span></div>
        <div class="panel-list-row"><div><b>Schedule</b><small>${state.schedule ? `${state.schedule.sessions.length} blocks · ${sourceLabel(state.schedule.source)}` : 'Not generated yet'}</small></div>${state.schedule ? `<span class="status-chip ${isScheduleStale() ? 'is-warn' : 'is-ok'}"><span class="status-dot"></span>${isScheduleStale() ? 'stale' : 'current'}</span>` : ''}</div>
      </div>
      <div class="inline-actions" style="margin-top:6px">
        <button class="btn btn-ghost btn-sm" type="button" data-action="export-json">${icon('download-simple')} Export full studio</button>
        <button class="btn btn-ghost btn-sm" type="button" data-action="open-quick-import">${icon('upload-simple')} Import JSON</button>
        <button class="btn btn-ghost btn-sm" type="button" data-action="open-settings">${icon('gear')} Solver settings</button>
        <button class="btn btn-ghost btn-sm" type="button" data-action="version-history">${icon('clock-counter-clockwise')} Versions and backup</button>
      </div>
      <div class="alert is-warn">${icon('warning')}<div><b>Reset replaces your local dataset.</b><span>Use the demo seed from the Fall 2026 workbook and clear all local edits.</span></div></div>
      <div class="alert is-info">${icon('upload-simple')}<div><b>Use your own dataset.</b><span>One click opens a JSON file picker, deletes the default demo data and loads yours in its place. The existing timetable is cleared.</span></div></div>
      <button class="btn btn-primary btn-sm" type="button" data-action="load-my-data">${icon('upload-simple')} Load my data (replace all)</button>
      <button class="btn btn-danger btn-sm" type="button" data-action="reset-demo">${icon('arrow-counter-clockwise')} Reset to demo seed</button>
      <button class="btn btn-danger btn-sm" type="button" data-action="delete-all" style="margin-top:6px">${icon('trash')} Delete all data</button>
    </div>`,
  });
}

/* ------------------------------------------------------------------ */
/* Actions / filters                                                   */
/* ------------------------------------------------------------------ */
function handleAction(event) {
  const el = event.target.closest('[data-action]');
  if (!el) return;
  const action = el.dataset.action;
  const id = el.dataset.id;
  if (el.tagName === 'BUTTON') event.preventDefault();
  switch (action) {
    case 'open-route': go(el.dataset.route); break;
    case 'open-generate': go('generate'); break;
    case 'open-timetable': go('timetable'); break;
    case 'open-quick-import': openQuickImport(); break;
    case 'open-settings': openSettings(); break;
    case 'edit-grid': openTeachingGrid(); break;
    case 'add-teacher': openTeacherDrawer(); break;
    case 'edit-teacher': openTeacherDrawer(id); break;
    case 'delete-teacher': confirmDelete('teacher', id, 'teachers'); break;
    case 'add-room': openRoomDrawer(); break;
    case 'edit-room': openRoomDrawer(id); break;
    case 'delete-room': confirmDelete('room', id, 'rooms'); break;
    case 'add-course': openCourseDrawer(); break;
    case 'edit-course': openCourseDrawer(id); break;
    case 'delete-course': confirmDelete('course', id, 'courses'); break;
    case 'add-section': openSectionDrawer(); break;
    case 'edit-section': openSectionDrawer(id); break;
    case 'delete-section': confirmDelete('section', id, 'sections'); break;
    case 'add-assignment': openAssignmentDrawer(); break;
    case 'edit-assignment': openAssignmentDrawer(id); break;
    case 'duplicate-assignment': openAssignmentDrawer(null, id); break;
    case 'delete-assignment': confirmDelete('assignment', id, 'assignments'); break;
    case 'solver-mode': updateSettings({ mode: el.dataset.mode }); render(); break;
    case 'toggle-lunch': updateConstraints({ protectLunch: !ds().constraints.protectLunch }); render(); break;
    case 'toggle-course-spread': updateConstraints({ hardCourseSpread: ds().constraints.hardCourseSpread === false }); render(); break;
    case 'toggle-fallback': updateSettings({ fallbackMock: !state.settings.fallbackMock }); render(); break;
    case 'run-generate': runGenerate(); break;
    case 'selective-regenerate': openSelectiveRegeneration(); break;
    case 'manual-edit': openManualEdit(); break;
    case 'version-history': openVersionHistory(() => { ui.generate.result = null; ui.generate.failure = null; closeOverlay(); render(); }); break;
    case 'preflight': runPreflight(); break;
    case 'priority-preset': updateConstraints({ priorities: { ...PRIORITY_PRESETS[el.dataset.preset].values } }); render(); break;
    case 'export-xlsx': exportStudioXLSX(); break;
    case 'sort-table': {
      const view = el.dataset.view;
      const key = el.dataset.key;
      const current = ui.sort[view];
      if (!current) break;
      current.dir = current.key === key ? -current.dir : 1;
      current.key = key;
      render();
      break;
    }
    case 'tt-day': ui.timetable.day = el.dataset.day; render(); break;
    case 'payload-tab': ui.generate.payloadTab = el.dataset.tab; render(); break;
    case 'copy-payload': copyPayload(); break;
    case 'download-payload': downloadPayload(); break;
    case 'timetable-mode': ui.timetable.mode = el.dataset.mode; render(); break;
    case 'repair': openRepair(); break;
    case 'export-json': exportStudioJSON(); break;
    case 'export-csv': exportStudioCSV(); break;
    case 'print': openPrint(); break;
    case 'reset-demo': resetDemo(); break;
    case 'load-my-data': loadMyData(); break;
    case 'delete-all': deleteAllData(); break;
    default: break;
  }
}

async function confirmDelete(kind, id, listKey) {
  const item = ds()[listKey].find((x) => x.id === id);
  if (!item) return;
  const label = item.name || item.label || item.code || id;
  const extra = kind === 'teacher' || kind === 'course' ? 'This also removes its assignments.' : kind === 'section' ? 'Assignments that only use this section are removed.' : '';
  const ok = await confirmDialog({ title: `Delete ${kind}?`, message: `“${label}” will be removed from the studio.`, detail: extra, confirmLabel: `Delete ${kind}` });
  if (!ok) return;
  deleteEntity({ teacher: 'teachers', room: 'rooms', course: 'courses', section: 'sections', assignment: 'assignments' }[kind], id);
  toast(`${kind[0].toUpperCase() + kind.slice(1)} deleted`, 'success', label);
  render();
}

function handleFilterInput(event) {
  const el = event.target.closest('[data-filter]');
  if (!el) return;
  const [group, key] = el.dataset.filter.split('.');
  ui[group][key] = el.value;
  ui.focusKey = el.dataset.filter;
  ui.focusCaret = el.selectionStart;
  clearTimeout(ui.filterTimer);
  ui.filterTimer = setTimeout(() => render(), 180);
}

function handleChange(event) {
  const filter = event.target.closest('[data-filter]');
  if (filter) {
    const [group, key] = filter.dataset.filter.split('.');
    ui[group][key] = filter.value;
    render();
    return;
  }
  const tt = event.target.closest('[data-tt-entity]');
  if (tt) { ui.timetable.entity[ui.timetable.mode] = tt.value; render(); return; }
  const setting = event.target.closest('[data-setting]');
  if (setting) { updateSettings({ [setting.dataset.setting]: setting.type === 'number' ? Number(setting.value) : setting.value }); return; }
  const priority = event.target.closest('[data-priority]');
  if (priority) { updateConstraints({ priorities: { ...(ds().constraints.priorities || {}), [priority.dataset.priority]: Number(priority.value) } }); render(); return; }
  const constraint = event.target.closest('[data-constraint]');
  if (constraint) { updateConstraints({ [constraint.dataset.constraint]: Number(constraint.value) }); return; }
}

function copyPayload() {
  const payload = ui.generate.payloadTab === 'engine' ? compileEngineProblem(ds()) : compileSolveRequest(ds(), state.settings);
  copyText(JSON.stringify(payload, null, 2)).then((ok) => toast(ok ? 'Payload copied' : 'Could not copy', ok ? 'success' : 'error'));
}

function downloadPayload() {
  const payload = ui.generate.payloadTab === 'engine' ? compileEngineProblem(ds()) : compileSolveRequest(ds(), state.settings);
  downloadFile(`orarium-${ui.generate.payloadTab}-${Date.now()}.json`, JSON.stringify(payload, null, 2));
  toast('Payload downloaded', 'success');
}

function exportStudioJSON() {
  const payload = {
    schema: 'orarium.export.v1',
    exportedAt: new Date().toISOString(),
    dataset: ds(),
    schedule: state.schedule,
    settings: { ...state.settings, token: '' },
  };
  downloadFile(`orarium-studio-${(ds().meta.term || 'term').toLowerCase().replace(/\s+/g, '-')}.json`, JSON.stringify(payload, null, 2));
  toast('Studio exported', 'success', `${ds().assignments.length} assignments`);
}

function exportStudioCSV() {
  if (!state.schedule) { toast('Generate a timetable first', 'info'); return; }
  if (isScheduleStale()) { toast('Timetable is out of date', 'error', 'Generate a current timetable before exporting CSV.'); return; }
  downloadFile('orarium-timetable.csv', exportCSV(ds(), state.schedule), 'text/csv');
  toast('CSV exported', 'success');
}

async function exportStudioXLSX() {
  if (!state.schedule) { toast('Generate a timetable first', 'info'); return; }
  if (isScheduleStale()) { toast('Timetable is out of date', 'error', 'Generate a current timetable before exporting.'); return; }
  try {
    const content = await buildWorkbook(workbookSheets(ds(), state.schedule));
    downloadFile(`orarium-timetable-${(ds().meta.term || 'term').toLowerCase().replace(/[^a-z0-9]+/g, '-')}.xlsx`, content, XLSX_TYPE);
    toast('Excel timetable exported', 'success');
  } catch (error) { toast('Excel export failed', 'error', error.message); }
}

/* Print dedicated tables rather than the screen layout; "Save as PDF" in the print dialog produces the PDF. */
function printTimetables(mode, ids) {
  $('#printRoot')?.remove();
  const tables = timetableGrids(ds(), state.schedule.sessions, mode, ids);
  if (!tables.length) { toast('Nothing to print', 'info'); return; }
  const root = document.createElement('div');
  root.id = 'printRoot';
  const warning = isScheduleStale() ? ' · OUT OF DATE' : '';
  root.innerHTML = tables.map((t) => `<section class="print-page"><h2>${esc(t.title)}</h2><p>${esc(ds().meta.institution || '')} · ${esc(ds().meta.term || '')}${warning}</p><table><thead><tr>${t.header.map((h) => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${t.rows.map((row) => `<tr>${row.map((cell, i) => (i ? `<td>${esc(cell).replace(/\n/g, '<br>')}</td>` : `<th>${esc(cell)}</th>`)).join('')}</tr>`).join('')}</tbody></table></section>`).join('');
  document.body.appendChild(root);
  window.print();
}

function openPrint() {
  if (!state.schedule) { toast('Generate a timetable first', 'info'); return; }
  const mode = ui.timetable.mode;
  const selected = ui.timetable.entity[mode];
  openModal({ title: 'Print or save as PDF', kicker: 'Timetable',
    body: `<p class="modal-copy">Each timetable starts on its own landscape page. Choose “Save as PDF” in the print dialog for a PDF.</p>${isScheduleStale() ? '<div class="alert is-warn"><div><b>This timetable is out of date and will be labelled so.</b></div></div>' : ''}
      <div class="inline-actions"><button class="btn btn-primary btn-sm" type="button" data-print="current">Current view</button><button class="btn btn-ghost btn-sm" type="button" data-print="section">All sections</button><button class="btn btn-ghost btn-sm" type="button" data-print="teacher">All teachers</button><button class="btn btn-ghost btn-sm" type="button" data-print="room">All rooms</button></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Close</button>',
    onMount: (panel) => panel.querySelectorAll('[data-print]').forEach((button) => button.addEventListener('click', () => {
      const choice = button.dataset.print;
      closeOverlay();
      if (choice === 'current') printTimetables(mode, [selected]); else printTimetables(choice, null);
    })),
  });
}

async function deleteAllData() {
  const ok = await confirmDialog({
    title: 'Delete all data?',
    message: 'Every teacher, room, course, section, assignment and the generated timetable will be removed. This cannot be undone.',
    confirmLabel: 'Delete everything',
    kind: 'danger',
  });
  if (!ok) return;
  clearDataset();
  ui.generate.result = null;
  ui.generate.log = [];
  ui.import.raw = '';
  closeOverlay();
  toast('All data deleted', 'success', 'Empty studio ready — load your own dataset');
  go('overview');
  render();
}

async function loadMyData() {
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = '.json,application/json';
  input.addEventListener('change', async () => {
    const file = input.files && input.files[0];
    if (!file) return;
    try {
      const raw = JSON.parse(await file.text());
      const result = importJSON(raw, 'full', 'replace');
      if (!result.ok) {
        toast('Import failed', 'error', (result.errors || []).join(' '));
        return;
      }
      state.schedule = null;
      ui.generate.result = null;
      ui.generate.log = [];
      ui.import.raw = '';
      closeOverlay();
      const counts = Object.entries(result.counts || {}).filter(([, n]) => n)
        .map(([k, n]) => `${n} ${k}`).join(' · ');
      toast('Your dataset loaded', 'success', counts || 'Default data cleared');
      go('overview');
      render();
    } catch (err) {
      toast('Invalid JSON file', 'error', err.message || 'Could not read the file');
    }
  });
  input.click();
}

async function resetDemo() {
  const ok = await confirmDialog({ title: 'Reset to demo seed?', message: 'All local edits and the current timetable will be replaced by the Fall 2026 seed.', confirmLabel: 'Reset studio', kind: 'danger' });
  if (!ok) return;
  await resetState();
  ui.generate.result = null;
  ui.generate.log = [];
  ui.import.raw = '';
  toast('Studio reset', 'success', 'Fall 2026 seed loaded');
  go('overview');
  render();
}

/* ------------------------------------------------------------------ */
boot();
