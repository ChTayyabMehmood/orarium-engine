/* Teacher timetable and a local request inbox for coordinator review. */
import { applyTimePreset, cellKey, paintTeacher, teacherPaint } from '../availability.mjs';
import { placementOptions } from '../engine.mjs';
import { assignedHoursByTeacher } from '../model.mjs';
import { qualityMetrics } from '../quality.mjs';
import { commit, ds, state, timetable } from '../store.mjs';
import { $, $$, attr, closeOverlay, confirmDialog, esc, formError, on, openModal, options, pageHeader, plural, tabs, toast } from '../ui.mjs';
import { blockedMap, brushBar, gridHTML, wirePaint } from './availability.mjs';
import { classTitle, failureText, startOf, when, where } from './common.mjs';
import { applyPlacement, proposeRearrange } from './editing.mjs';
import { openExport } from './publish.mjs';
import { weekGrid } from './week-grid.mjs';

const SCOPES = [['all', 'All classes'], ['theory', 'Theory only'], ['lab', 'Labs only']];
const LABELS = { time: 'Different time', room: 'Different room', availability: 'Availability' };
const STATES = { pending: 'Pending', approved: 'Approved', declined: 'Declined' };
const gridKey = (grid) => JSON.stringify([grid.days, grid.slots]);
const placementKey = (s) => JSON.stringify([s.id, s.courseId, s.teacherId, s.sectionIds, s.day, s.startSlot, s.duration, s.roomId]);
const requests = () => ds().teacherRequests;
const pending = (id) => requests().find((r) => r.id === id && r.status === 'pending');
const teacherById = (id) => ds().teachers.find((t) => t.id === id);
const reasonField = '<div class="field"><label for="facultyReason">Reason</label><textarea id="facultyReason" rows="3" maxlength="500" required></textarea></div>';
const errorBox = '<div class="form-error" id="formError" role="alert"></div>';
const requestFooter = '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" data-send>Submit request</button>';

function submit(teacher, detail, reason) {
  if (!reason.trim()) { formError('Enter a reason for the coordinator.'); return; }
  commit('Submit teacher request', () => requests().push({
    id: crypto.randomUUID(), teacherId: teacher.id, teacherName: teacher.name, reason: reason.trim(),
    createdAt: new Date().toISOString(), status: 'pending', ...detail,
  }));
  closeOverlay();
  toast('Request submitted', 'success', 'Ready for coordinator review.');
}

function resolve(id, status) {
  const request = pending(id);
  if (!request) throw new Error('This request has already been reviewed.');
  Object.assign(request, { status, reviewedAt: new Date().toISOString() });
}

function requestClass(teacher, session) {
  openModal({
    title: 'Request a class change',
    body: `<div class="form"><p><b>${esc(classTitle(session))}</b> · ${esc(when(session))} · ${esc(where(session))}</p>
      <div class="field"><label for="facultyChangeKind">Change</label><select id="facultyChangeKind"><option value="time">Time</option>${session.roomId ? '<option value="room">Room</option>' : ''}</select></div>
      ${reasonField}${errorBox}</div>`,
    footer: requestFooter,
    onMount: (panel) => $('[data-send]', panel).addEventListener('click', () => {
      const kind = $('#facultyChangeKind', panel).value, key = placementKey(session);
      if (requests().some((r) => r.status === 'pending' && r.kind === kind && r.sessionKey === key)) {
        formError('A request for this class change is already pending.'); return;
      }
      submit(teacher, { kind, sessionId: session.id, sessionKey: key, subject: classTitle(session) }, $('#facultyReason', panel).value);
    }),
  });
}

function requestAvailability(teacher) {
  const grid = ds().timeGrid, closed = blockedMap(grid), drafts = new Map();
  let brush = 'cannot';
  openModal({
    title: 'Request availability changes', wide: true,
    body: `<div class="form"><p>Choose one class type per request, then mark the affected periods.</p>
      <div class="toolbar"><label for="facultyScope">Applies to</label><select id="facultyScope">${options(SCOPES, 'all', (s) => s[0], (s) => s[1])}</select></div>
      ${brushBar(['cannot', 'avoid', 'prefer', 'clear'], brush)}
      <div class="toolbar"><button type="button" class="btn btn-ghost btn-sm" data-preset="prefer-mornings">Prefer mornings</button><button type="button" class="btn btn-ghost btn-sm" data-preset="avoid-late">Avoid last period</button></div>
      <div id="requestGrid"></div>${reasonField}${errorBox}</div>`,
    footer: requestFooter,
    onMount: (panel) => {
      const scope = $('#facultyScope', panel), body = $('.overlay-body', panel);
      const draw = () => {
        if (!drafts.has(scope.value)) {
          const before = teacherPaint(grid, teacher, scope.value);
          drafts.set(scope.value, { before, after: new Map(before) });
        }
        const board = document.createElement('div');
        const { after } = drafts.get(scope.value);
        board.innerHTML = gridHTML(grid, after, { blocked: closed, label: 'Proposed availability' });
        $('#requestGrid', panel).replaceChildren(board);
        wirePaint(board, after, () => {}, () => brush);
      };
      scope.addEventListener('change', draw);
      on(body, 'click', '[data-brush]', (button) => {
        brush = button.dataset.brush;
        $$('[data-brush]', body).forEach((b) => {
          b.classList.toggle('is-active', b === button);
          b.setAttribute('aria-pressed', String(b === button));
        });
      });
      on(body, 'click', '[data-preset]', (button) => {
        applyTimePreset(grid, drafts.get(scope.value).after, button.dataset.preset);
        draw();
      });
      $('[data-send]', panel).addEventListener('click', () => {
        const { before, after } = drafts.get(scope.value);
        const changes = [...new Set([...before.keys(), ...after.keys()])]
          .filter((key) => before.get(key) !== after.get(key))
          .map((key) => ({ key, from: before.get(key) || '', to: after.get(key) || '' }));
        if (!changes.length) { formError('Change at least one period before submitting.'); return; }
        submit(teacher, { kind: 'availability', scope: scope.value, gridKey: gridKey(grid), changes }, $('#facultyReason', panel).value);
      });
      draw();
    },
  });
}

async function reviewAvailability(request, teacher) {
  const data = ds(), grid = data.timeGrid, scope = request.scope;
  const paint = teacherPaint(grid, teacher, scope), closed = blockedMap(grid);
  if (!SCOPES.some(([id]) => id === scope) || request.gridKey !== gridKey(grid)
      || request.changes.some(({ key, from }) => closed.has(key) || (paint.get(key) || '') !== from)) {
    throw new Error('The week or these periods changed after submission. Ask for a fresh request.');
  }
  const newlyBlocked = new Set();
  for (const { key, to } of request.changes) {
    if (to) paint.set(key, to); else paint.delete(key);
    if (to === 'cannot') newlyBlocked.add(key);
  }
  const next = paintTeacher(grid, teacher, paint, scope);
  const { sessions, locked } = timetable();
  const affected = sessions.filter((s) => s.teacherId === teacher.id
    && (scope === 'all' || scope === (s.kind === 'lab' ? 'lab' : 'theory'))
    && s.slots.some((slot) => newlyBlocked.has(cellKey(s.day, slot))));
  const marks = { cannot: 'Cannot', avoid: 'Prefer not', prefer: 'Prefer', '': 'Clear' };
  const note = request.changes.slice(0, 10).map(({ key, to }) => {
    const [day, slot] = key.split('|');
    return `${day} ${startOf(slot)} (${marks[to]})`;
  }).join(', ') + (request.changes.length > 10 ? ' and more' : '');
  const index = data.teachers.findIndex((t) => t.id === teacher.id);
  const apply = () => {
    resolve(request.id, 'approved');
    ds().teachers[index] = next;
  };
  if (!affected.length) {
    const stamp = JSON.stringify([data, state.schedule]);
    if (!await confirmDialog({ title: 'Approve availability?', message: request.reason, detail: note,
      confirmLabel: 'Approve availability', kind: 'primary' })) return;
    if (JSON.stringify([ds(), state.schedule]) !== stamp) throw new Error('The timetable or availability changed while reviewing.');
    commit('Approve availability request', apply);
    toast('Availability approved', 'success');
    return;
  }
  if (affected.some((s) => locked.has(s.id))) throw new Error('This request affects a locked class. Review the lock before approving.');
  const candidate = structuredClone(data);
  candidate.teachers[index] = next;
  proposeRearrange({ title: 'Approve availability with repair', dataset: candidate, selected: affected,
    note: `${request.reason} · ${note}`, mutate: apply });
}

function reviewClass(request) {
  const { sessions, locked } = timetable();
  const session = sessions.find((s) => s.id === request.sessionId);
  if (!session || request.sessionKey !== placementKey(session)) throw new Error('This class changed after submission. Ask for a fresh request.');
  if (locked.has(session.id)) throw new Error('This class is locked. Review the lock before approving.');
  openModal({
    title: 'Review class change',
    body: `<div class="form"><p><b>${esc(request.subject)}</b> · ${esc(when(session))} · ${esc(where(session))}</p>
      <p>${esc(request.reason)}</p><div id="facultyOptions" role="status">Checking available placements…</div>${errorBox}</div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" data-approve disabled>Approve and move class</button>',
    onMount: async (panel) => {
      const confirm = $('[data-approve]', panel), output = $('#facultyOptions', panel);
      try {
        const result = await placementOptions(ds(), sessions, session);
        if (!output.isConnected) return;
        const placements = result.cells.flatMap((cell) => {
          const sameTime = cell.day === session.day && cell.start === session.startSlot;
          if ((request.kind === 'room') !== sameTime) return [];
          return cell.rooms.filter((room) => request.kind !== 'room' || room !== session.roomId)
            .map((roomId) => ({ day: cell.day, startSlot: cell.start, roomId }));
        });
        if (!placements.length) { output.textContent = 'No suitable placement was found. The request is still pending.'; return; }
        output.innerHTML = `<div class="field"><label for="facultyPlacement">New placement</label><select id="facultyPlacement">${placements.map((p, index) =>
          `<option value="${index}">${esc(`${p.day} ${startOf(p.startSlot)} · ${where(p)}`)}</option>`).join('')}</select></div>`;
        confirm.disabled = false;
        confirm.addEventListener('click', async () => {
          confirm.disabled = true;
          try {
            const actual = timetable().sessions.find((s) => s.id === session.id);
            if (!actual || placementKey(actual) !== request.sessionKey || !pending(request.id)) throw new Error('The class or request changed while reviewing.');
            await applyPlacement(actual, placements[Number($('#facultyPlacement', panel).value)], 'Approve teacher request',
              { complete: true, mutate: () => resolve(request.id, 'approved') });
            if (confirm.isConnected) closeOverlay();
          } catch (error) { if (confirm.isConnected) { formError(failureText(error)); confirm.disabled = false; } }
        });
      } catch (error) { if (output.isConnected) output.textContent = failureText(error); }
    },
  });
}

function requestRows(list) {
  if (!list.length) return '<p class="muted">No requests yet.</p>';
  return `<ul class="rows">${[...list].reverse().map((r) => `<li class="row"><div><b>${esc(r.teacherName)} · ${esc(LABELS[r.kind])}</b>
    <small>${esc(r.subject || (r.changes ? plural(r.changes.length, 'changed period') : ''))}</small><small>${esc(r.reason)}</small></div>
    <span class="chip is-${r.status === 'pending' ? 'warn' : r.status === 'approved' ? 'good' : 'muted'}">${esc(STATES[r.status])}</span>
    ${r.status === 'pending' ? `<div class="toolbar"><button class="btn btn-primary btn-sm" data-review="${attr(r.id)}">Review</button>
    <button class="btn btn-ghost btn-sm" data-decline="${attr(r.id)}">Decline</button></div>` : ''}</li>`).join('')}</ul>`;
}

export function render(root, params) {
  const data = ds(), showRequests = params[0] === 'requests';
  const teacher = teacherById(params[1]) || data.teachers[0];
  const pendingCount = requests().filter((r) => r.status === 'pending').length;
  const { sessions, locked } = timetable();
  const classes = sessions.filter((s) => s.teacherId === teacher?.id);
  const metrics = qualityMetrics(data, classes);
  const allocated = teacher ? assignedHoursByTeacher(data).get(teacher.id) || 0 : 0;
  const href = teacher ? encodeURIComponent(teacher.id) : '';
  root.innerHTML = `${pageHeader({ title: 'Faculty' })}
    ${tabs([['timetable', 'Teacher timetable', `#/faculty/teacher/${href}`], ['requests', 'Requests', '#/faculty/requests', pendingCount || null]], showRequests ? 'requests' : 'timetable')}
    ${showRequests ? `<section class="panel"><h2>Teacher requests</h2>${requestRows(requests())}</section>` :
    !teacher ? '<section class="panel"><p>Add a teacher in <a href="#/data/teachers">Data</a> to get started.</p></section>' :
    `<section class="panel"><div class="toolbar"><label for="facultyTeacher">Teacher</label><select id="facultyTeacher">${options(data.teachers, teacher.id)}</select>
      <a class="btn btn-ghost" href="#/availability/teachers/${href}">Edit availability</a>
      <button class="btn btn-ghost" data-availability-request>Request availability changes</button>
      ${classes.length ? '<button class="btn btn-ghost" data-export-teacher>Export timetable</button>' : ''}</div>
      <p><b>${classes.reduce((sum, s) => sum + s.duration, 0)} of ${allocated} teaching hours placed</b> · ${plural(metrics.teacherDays, 'teaching day')} · ${plural(metrics.teacherIdle, 'idle period')} · ${plural(metrics.lastPeriodTheory, 'late theory class', 'late theory classes')}</p>
      ${classes.length ? weekGrid({ sessions: classes, mode: 'teacher', locked, readonly: true }) : '<p>No scheduled classes for this teacher yet.</p>'}</section>
      ${classes.length ? `<section class="panel"><h2>Classes and change requests</h2><ul class="rows">${[...classes].sort((a, b) =>
        data.timeGrid.days.indexOf(a.day) - data.timeGrid.days.indexOf(b.day) || a.startSlot - b.startSlot).map((s) =>
        `<li class="row"><div><b>${esc(classTitle(s))}</b><small>${esc(when(s))} · ${esc(where(s))}${locked.has(s.id) ? ' · Locked' : ''}</small></div>
        <button class="btn btn-ghost btn-sm" data-class-request="${attr(s.id)}">Request change</button></li>`).join('')}</ul></section>` : ''}`}`;
  on(root, 'change', '#facultyTeacher', (el) => { location.hash = `#/faculty/teacher/${encodeURIComponent(el.value)}`; });
  on(root, 'click', '[data-availability-request]', () => requestAvailability(teacher));
  on(root, 'click', '[data-export-teacher]', () => openExport({ view: 'teacher', id: teacher.id, onlyEntity: true }));
  on(root, 'click', '[data-class-request]', (button) => requestClass(teacher, classes.find((s) => s.id === button.dataset.classRequest)));
  on(root, 'click', '[data-review]', async (button) => {
    const request = pending(button.dataset.review);
    if (!request) return;
    try {
      const owner = teacherById(request.teacherId);
      if (!owner) throw new Error('This teacher is no longer in the department records.');
      if (request.kind === 'availability') await reviewAvailability(request, owner);
      else reviewClass(request);
    } catch (error) { toast('Request still pending', 'error', failureText(error)); }
  });
  on(root, 'click', '[data-decline]', async (button) => {
    const id = button.dataset.decline;
    if (await confirmDialog({ title: 'Decline this request?', confirmLabel: 'Decline request', message: 'The timetable and availability stay in place.' }) && pending(id)) {
      commit('Decline teacher request', () => resolve(id, 'declined'));
    }
  });
}
