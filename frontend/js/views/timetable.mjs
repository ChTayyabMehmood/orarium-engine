/* View the week and change it: click a class, lock, move, rearrange. */
import { ds, state, timetable } from '../store.mjs';
import { timetableStatus, refreshCheck, setLocks, placementOptions, diagnose } from '../engine.mjs';
import { cellKey } from '../availability.mjs';
import { qualityReport, roomUsage, analyse } from '../quality.mjs';
import { $, esc, attr, icon, on, options, plural, pageHeader, tabs, emptyState, toast } from '../ui.mjs';
import { labelOf, classTitle, when, where, readable, statusChip, placedSummary, failureText, issueList, startOf, diagnosticList } from './common.mjs';
import { MODES, weekGrid, agenda } from './week-grid.mjs';
import { openGenerate } from './generate.mjs';
import { openExport, openPublish } from './publish.mjs';
import { applyPlacement, openAbsence, proposeRearrange } from './editing.mjs';

const view = { mode: 'section', entity: {}, selected: new Set(), moving: null, busy: false };
const evidenceCache = new Map();

export const leave = () => { view.selected.clear(); view.moving = null; };

function chosenEntity(sessions) {
  const { list, has } = MODES[view.mode];
  const items = ds()[list];
  let id = view.entity[view.mode];
  if (!items.some((x) => x.id === id)) id = (items.find((x) => sessions.some((s) => has(s, x.id))) || items[0])?.id;
  view.entity[view.mode] = id;
  return id;
}

/* Open the timetable that shows a class, and select it. */
function reveal(id) {
  const session = timetable().sessions.find((s) => s.id === id);
  if (!session) return;
  view.mode = 'section';
  view.entity.section = session.sectionIds[0];
  view.selected = new Set([id]);
  view.moving = null;
}

function sidePanel(sessions, locked, missing) {
  const picked = sessions.filter((s) => view.selected.has(s.id));
  const broken = state.check?.broken || new Set();
  if (view.moving) {
    const s = sessions.find((x) => x.id === view.moving.id) || view.moving.session;
    return `<aside class="panel side"><h2>Move ${esc(classTitle(s))}</h2><p>Click a <b class="text-good">green</b> time. Pointing at a red time shows why it is not possible.</p>
      <p class="muted" id="moveHint" aria-live="polite">${view.moving.options ? plural([...view.moving.targets.values()].filter((t) => t.ok).length, 'possible start') : 'Finding possible times…'}</p>
      <button type="button" class="btn btn-ghost" data-do="cancel-move">Cancel</button></aside>`;
  }
  if (picked.length === 1) {
    const s = picked[0];
    const course = ds().courses.find((c) => c.id === s.courseId) || {};
    const isLocked = locked.has(s.id);
    return `<aside class="panel side" aria-label="Selected class"><h2>${esc(course.code)}</h2><p class="muted">${esc(course.title || '')}</p>
      <dl><dt>Sections</dt><dd>${s.sectionIds.map((id) => `<button type="button" class="link" data-open="section" data-id="${attr(id)}">${esc(labelOf('sections', id))}</button>`).join(', ')}</dd>
      <dt>Teacher</dt><dd><button type="button" class="link" data-open="teacher" data-id="${attr(s.teacherId)}">${esc(labelOf('teachers', s.teacherId))}</button></dd>
      <dt>Room</dt><dd>${s.roomId ? `<button type="button" class="link" data-open="room" data-id="${attr(s.roomId)}">${esc(where(s))}</button>` : 'Online'}</dd>
      <dt>Time</dt><dd>${esc(when(s))}</dd></dl>
      ${broken.has(s.id) ? '<p class="chip is-bad">Takes part in a broken rule</p>' : ''}
      <div class="stack">
        <button type="button" class="btn btn-ghost" data-do="lock">${icon(isLocked ? 'lock-simple-open' : 'lock-simple')} ${isLocked ? 'Unlock' : 'Lock'}</button>
        <button type="button" class="btn btn-ghost" data-do="move" ${isLocked ? 'disabled' : ''}>${icon('arrows-out-cardinal')} Move</button>
        <button type="button" class="btn btn-ghost" data-do="room" ${isLocked || !s.roomId ? 'disabled' : ''}>${icon('door-open')} Change room</button>
        <button type="button" class="btn btn-ghost" data-do="rearrange" ${isLocked ? 'disabled' : ''}>${icon('shuffle')} Find another time</button>
      </div>${isLocked ? '<p class="muted">Unlock to change this class.</p>' : ''}<div id="roomChoices"></div>
      <button type="button" class="link" data-do="clear">Close</button></aside>`;
  }
  if (picked.length > 1) {
    const free = picked.filter((s) => !locked.has(s.id));
    return `<aside class="panel side"><h2>${picked.length} classes selected</h2><ul class="plain">${picked.slice(0, 10).map((s) => `<li>${esc(classTitle(s))} — ${esc(when(s))}</li>`).join('')}</ul>
      <div class="stack"><button type="button" class="btn btn-primary" data-do="rearrange" ${free.length ? '' : 'disabled'}>${icon('shuffle')} Rearrange selection</button>
      <button type="button" class="btn btn-ghost" data-do="lock-all">${icon('lock-simple')} Lock selection</button>
      <button type="button" class="btn btn-ghost" data-do="unlock-all">${icon('lock-simple-open')} Unlock selection</button></div>
      <button type="button" class="link" data-do="clear">Clear selection</button></aside>`;
  }
  return `<aside class="panel side"><h2>Making changes</h2><p>Click a class to lock or move it.</p><p class="muted">Tip: click a day name to select that day.</p>
    <div class="stack"><button type="button" class="btn btn-ghost" data-do="select-all">Select all shown</button><button type="button" class="btn btn-ghost" data-do="absence">${icon('user-minus')} Teacher absent / room closed</button></div>
    <p class="muted">${plural(locked.size, 'locked class', 'locked classes')}${missing.length ? ` · ${missing.length} not placed` : ''}</p></aside>`;
}

const placeButton = (u) => `<button type="button" class="btn btn-ghost btn-sm" data-place-offering="${attr(u.offering)}" data-place-block="${attr(u.block)}">${icon('calendar-plus')} Place this class</button>`;

function evidenceHTML(result) {
  const items = result.unresolved || [];
  if (!items.length) return '<p class="muted">The engine reports no unresolved class for this timetable.</p>';
  return `${result.proven_infeasible ? '<div class="alert is-bad"><b>These omissions are proven by the supplied data; more search time cannot place them.</b></div>' : ''}
    ${diagnosticList(items, null, placeButton)}`;
}

function problemsTab(sessions) {
  const check = state.check;
  const { missing } = timetable();
  if (check?.status === 'failed') return `<section class="panel"><div class="alert is-bad">${esc(check.error)}</div></section>`;
  if (!check || check.status !== 'done') return '<section class="panel"><p class="muted">Checking…</p></section>';
  const items = check.violations.map((v) => {
    const offering = v.offering || v.offerings?.[0];
    const found = sessions.find((s) => s.offeringId === offering && (v.block == null || s.blockIndex === v.block));
    return { level: 'error', title: readable(v.message), href: found ? `#/timetable/show/${encodeURIComponent(found.id)}` : null, action: 'Show' };
  });
  const broken = sessions.filter((s) => check.broken.has(s.id));
  return `<section class="panel">${check.count || missing.length ? `<h2>${plural(check.count, 'problem')}</h2>
      <div class="toolbar">${broken.length ? `<button type="button" class="btn btn-primary" data-do="fix">${icon('wrench')} Fix automatically</button>` : ''}${missing.length ? `<button type="button" class="btn ${broken.length ? 'btn-ghost' : 'btn-primary'}" data-do="place">Place ${plural(missing.length, 'missing class', 'missing classes')}</button>` : ''}</div>
      ${issueList(items, 60)}
      ${broken.length ? `<h3>Classes involved</h3><ul class="plain">${broken.slice(0, 40).map((s) => `<li><a href="#/timetable/show/${encodeURIComponent(s.id)}">${esc(classTitle(s))} — ${esc(when(s))}</a></li>`).join('')}</ul>` : ''}
      ${missing.length ? `<h3>Unresolved classes</h3><div id="draftEvidence"><p class="muted">Loading teacher, course, room and conflict evidence…</p></div>` : ''}`
    : `<h2>${icon('check-circle')} No problems</h2><p>Every mandatory rule is satisfied.</p>`}</section>`;
}

/* Load fresh per-block evidence; keep the evidence saved with the draft when
 * the service is unavailable. */
async function loadEvidence(root, sessions) {
  const box = $('#draftEvidence', root);
  if (!box) return;
  const key = state.check?.key || '';
  const stored = state.schedule?.draft?.unresolved || [];
  const saved = stored.length ? `<p class="muted">Saved with this draft:</p>${diagnosticList(stored, null, placeButton)}` : '';
  if (key && evidenceCache.has(key)) {
    box.innerHTML = evidenceHTML(evidenceCache.get(key));
    return;
  }
  if (saved) box.innerHTML = saved;
  try {
    const result = await diagnose(ds(), sessions);
    if (key) evidenceCache.set(key, result);
    if (box.isConnected) box.innerHTML = `${evidenceHTML(result)}${stored.length ? '<p class="muted">This evidence was refreshed from the current timetable.</p>' : ''}`;
  } catch (error) {
    if (box.isConnected) box.innerHTML = `${saved || ''}<div class="alert is-warn">${esc(failureText(error))}</div>`;
  }
}


function qualityTab(sessions) {
  const tone = { good: ['Good', 'good'], fair: ['Fair', 'warn'], poor: ['Poor', 'bad'] };
  return `<section class="panel"><h2>Quality report</h2><p class="muted">Targets are set in <a href="#/settings">Settings</a>. These are wishes; a valid timetable may still score poorly on one.</p>
    ${qualityReport(ds(), sessions).map((line) => `<details class="quality"><summary><span class="chip is-${tone[line.rating][1]}">${tone[line.rating][0]}</span><b>${esc(line.question)}</b><span>${esc(line.summary)}</span></summary>
      ${line.rows.length ? `<ul class="plain">${line.rows.slice(0, 80).map((r) => `<li><button type="button" class="link" data-open="${r.view}" data-id="${attr(r.id)}">${esc(r.label)}</button> — ${esc(r.detail)}</li>`).join('')}</ul>` : '<p class="muted">Nobody to list.</p>'}</details>`).join('')}
    <details class="quality"><summary><b>How busy are the rooms?</b></summary><table class="table"><thead><tr><th>Room</th><th>Hours used</th><th>Hours open</th><th>Use</th></tr></thead><tbody>${roomUsage(ds(), sessions).map((r) => `<tr><td><button type="button" class="link" data-open="room" data-id="${attr(r.roomId)}">${esc(r.name)}</button></td><td>${r.used}</td><td>${r.open}</td><td><meter min="0" max="100" value="${r.percent}">${r.percent}%</meter> ${r.percent}%</td></tr>`).join('')}</tbody></table></details></section>`;
}

export function render(root, params, rerender) {
  const tab = ['problems', 'quality'].includes(params[0]) ? params[0] : 'week';
  if (params[0] === 'show' && params[1]) { reveal(params[1]); history.replaceState(null, '', '#/timetable'); }
  else if (MODES[params[0]]) {
    view.mode = params[0];
    if (params[1]) view.entity[view.mode] = params[1];
    view.selected.clear(); view.moving = null;
    history.replaceState(null, '', '#/timetable');
  }
  const { sessions, missing, locked } = timetable();
  const status = timetableStatus();
  if (!state.schedule) {
    root.innerHTML = `${pageHeader({ title: 'Timetable' })}${emptyState({ icon: 'calendar-dots', title: 'No timetable yet', body: 'Generate one from your data.', action: '<button type="button" class="btn btn-primary" data-do="generate">Generate timetable</button>' })}`;
    on(root, 'click', '[data-do="generate"]', openGenerate);
    return;
  }
  const entity = chosenEntity(sessions);
  const { list, has, label } = MODES[view.mode];
  const shown = sessions.filter((s) => has(s, entity));
  const weekGaps = view.mode === 'section' ? (analyse(ds(), sessions).weeklyGaps.get(entity) || 0) : null;
  const known = new Set(sessions.map((s) => s.id));
  [...view.selected].filter((id) => !known.has(id)).forEach((id) => view.selected.delete(id));
  if (view.moving && !known.has(view.moving.id) && !view.moving.session) view.moving = null;
  const publishable = (status === 'draft' || status === 'changed') && !missing.length;

  let body;
  if (tab === 'problems') body = problemsTab(sessions);
  else if (tab === 'quality') body = qualityTab(sessions);
  else {
    const items = ds()[list];
    const at = items.findIndex((x) => x.id === entity);
    const elsewhere = [...view.selected].filter((id) => !shown.some((s) => s.id === id)).length;
    body = `<div class="toolbar view-bar"><div class="seg" role="group" aria-label="Show timetables of">${Object.entries(MODES).map(([key, m]) => `<button type="button" data-mode="${key}" class="${view.mode === key ? 'is-active' : ''}" aria-pressed="${view.mode === key}">${m.label}s</button>`).join('')}</div>
        <button type="button" class="icon-btn" data-step="-1" aria-label="Previous ${label.toLowerCase()}" ${at <= 0 ? 'disabled' : ''}>${icon('caret-left')}</button>
        <select id="entity" data-focus="entity" aria-label="${label}">${options(items, entity, (x) => x.id, (x) => x.label || x.name)}</select>
        <button type="button" class="icon-btn" data-step="1" aria-label="Next ${label.toLowerCase()}" ${at >= items.length - 1 ? 'disabled' : ''}>${icon('caret-right')}</button>
        <span class="muted">${shown.reduce((n, s) => n + s.duration, 0)} hours · ${new Set(shown.map((s) => s.day)).size} days${weekGaps != null ? ` · ${plural(weekGaps, 'gap')} this week` : ''}${elsewhere ? ` · ${elsewhere} selected elsewhere` : ''}</span></div>
      ${missing.length ? `<div class="alert is-warn"><b>${plural(missing.length, 'class is', 'classes are')} not placed.</b> <button type="button" class="btn btn-primary btn-sm" data-do="place">Place them</button></div>` : ''}
      <div class="timetable-layout"><div class="timetable-main">
        ${weekGrid({ sessions: shown, mode: view.mode, locked, broken: state.check?.broken || new Set(), selected: view.moving ? new Set([view.moving.id]) : view.selected, targets: view.moving?.targets || null })}
        ${agenda(shown, view.mode)}
      </div>${sidePanel(sessions, locked, missing)}</div>`;
  }

  root.innerHTML = `${pageHeader({ title: 'Timetable', actions: `${statusChip()}<span class="muted">${esc(placedSummary())}</span>
      <button type="button" class="btn ${publishable ? 'btn-ghost' : 'btn-primary'}" data-do="generate">${icon('magic-wand')} Generate</button>
      <button type="button" class="btn btn-ghost" data-do="export">${icon('export')} Export</button>
      ${publishable ? '<button type="button" class="btn btn-primary" data-do="publish">Publish</button>' : ''}` })}
    ${tabs([['week', 'Week', '#/timetable'], ['problems', 'Problems', '#/timetable/problems', status === 'problems' ? state.check.count : null], ['quality', 'Quality', '#/timetable/quality']], tab)}
    ${body}`;

  const selectedSessions = () => timetable().sessions.filter((s) => view.selected.has(s.id));
  const brokenSessions = () => timetable().sessions.filter((s) => (state.check?.broken || new Set()).has(s.id) && !timetable().locked.has(s.id));

  const rearrange = (title, chosen, repairAll = false) => {
    const now = timetable();
    const wanted = chosen.filter((s) => !now.locked.has(s.id));
    const missing = repairAll ? now.missing : [];
    if (!wanted.length && !missing.length) { toast('Nothing can move', 'info', 'Select at least one unlocked class.'); return; }
    proposeRearrange({ title, selected: wanted, missing });
  };

  const anotherTime = () => {
    const [session] = selectedSessions();
    if (!session || timetable().locked.has(session.id)) return;
    proposeRearrange({ title: 'Find another time', selected: [session], avoid: [session],
      note: `${classTitle(session)} will need a different start time.` });
  };

  const startMove = async () => {
    const [session] = selectedSessions();
    view.moving = { id: session.id, session, targets: new Map(), options: null };
    rerender();
    try {
      const result = await placementOptions(ds(), timetable().sessions, session);
      if (view.moving?.id !== session.id) return;
      view.moving.options = result;
      view.moving.targets = new Map(result.cells.map((c) => [cellKey(c.day, c.start), {
        ok: c.rooms.length > 0 && !(c.day === session.day && c.start === session.startSlot),
        reason: c.day === session.day && c.start === session.startSlot ? 'This is the current time.' : c.reasons.map(readable).join(' '), rooms: c.rooms }]));
    } catch (error) {
      view.moving = null;
      toast('Could not find times', 'error', failureText(error));
    }
    rerender();
  };

  const showRooms = async () => {
    const [session] = selectedSessions();
    const box = $('#roomChoices', root);
    box.innerHTML = '<p class="muted">Finding free rooms…</p>';
    try {
      const result = await placementOptions(ds(), timetable().sessions, session);
      if (!box.isConnected) return;
      const cell = result.cells.find((c) => c.day === session.day && c.start === session.startSlot);
      const rooms = (cell?.rooms || []).filter((r) => r && r !== session.roomId);
      box.innerHTML = rooms.length ? `<h3>Free at ${esc(session.day)} ${esc(startOf(session.startSlot))}</h3><div class="stack">${rooms.map((id) => `<button type="button" class="btn btn-ghost btn-sm" data-room="${attr(id)}">${esc(labelOf('rooms', id))} · ${ds().rooms.find((r) => r.id === id)?.capacity} seats</button>`).join('')}</div>`
        : `<p class="muted">No other suitable room is free then.${cell?.reasons.length ? ` ${esc(readable(cell.reasons[0]))}` : ''}</p>`;
    } catch (error) { box.innerHTML = `<p class="text-bad">${esc(failureText(error))}</p>`; }
  };

  const act = {
    generate: openGenerate,
    export: () => openExport(view.mode && entity ? { view: view.mode, id: entity } : null),
    publish: openPublish,
    absence: () => openAbsence(view.mode === 'room' ? 'room' : 'teacher', view.mode === 'section' ? null : entity),
    clear: () => { view.selected.clear(); rerender(); },
    'cancel-move': () => { view.moving = null; rerender(); },
    'select-all': () => { view.selected = new Set(shown.map((s) => s.id)); rerender(); },
    lock: () => { const [s] = selectedSessions(); setLocks([s.id], !timetable().locked.has(s.id)); },
    'lock-all': () => setLocks([...view.selected], true),
    'unlock-all': () => setLocks([...view.selected], false),
    move: startMove,
    room: showRooms,
    rearrange: () => (view.selected.size === 1 ? anotherTime() : rearrange('Rearrange selection', selectedSessions())),
    fix: () => rearrange('Fix problems', brokenSessions(), true),
    place: () => rearrange('Place missing classes', [], true),
  };
  on(root, 'click', '[data-do]', (button) => act[button.dataset.do]());
  on(root, 'click', '[data-mode]', (button) => { view.mode = button.dataset.mode; view.moving = null; rerender(); });
  on(root, 'click', '[data-step]', (button) => {
    const items = ds()[list];
    view.entity[view.mode] = items[items.findIndex((x) => x.id === entity) + Number(button.dataset.step)]?.id || entity;
    view.moving = null; rerender();
  });
  on(root, 'change', '#entity', (el) => { view.entity[view.mode] = el.value; view.moving = null; rerender(); });
  on(root, 'click', '[data-open]', (button) => {
    view.mode = button.dataset.open; view.entity[view.mode] = button.dataset.id; view.moving = null;
    if (location.hash === '#/timetable') rerender(); else location.hash = '#/timetable';
  });
  on(root, 'click', '[data-session]', (button, event) => {
    const id = button.dataset.session;
    if (event.ctrlKey || event.metaKey || event.shiftKey) view.selected[view.selected.has(id) ? 'delete' : 'add'](id);
    else view.selected = new Set(view.selected.size === 1 && view.selected.has(id) ? [] : [id]);
    rerender();
  });
  on(root, 'click', '[data-day-select]', (button) => {
    view.selected = new Set(shown.filter((s) => s.day === button.dataset.daySelect).map((s) => s.id));
    rerender();
  });
  on(root, 'click', '[data-room]', async (button) => {
    const [session] = selectedSessions();
    try { await applyPlacement(session, { roomId: button.dataset.room }, 'Change room'); }
    catch (error) { toast('Room not changed', 'error', failureText(error)); }
  });
  on(root, 'click', '[data-place-block]', (button) => {
    const target = timetable().missing.find((s) => s.offeringId === button.dataset.placeOffering
      && s.blockIndex === Number(button.dataset.placeBlock));
    if (!target) return;
    proposeRearrange({ title: 'Place one class', selected: [], missing: [target],
      note: `${classTitle(target)} will be placed without moving any other class first.` });
  });
  on(root, 'click', '[data-target]', async (cell) => {
    const target = view.moving?.targets.get(cell.dataset.target);
    if (!target || view.busy) return;
    if (!target.ok) { const hint = $('#moveHint', root); if (hint) hint.textContent = target.reason; return; }
    const session = view.moving.session;
    const [day, start] = cell.dataset.target.split('|');
    const roomId = target.rooms.includes(session.roomId) ? session.roomId : target.rooms[0];
    view.busy = true;
    try {
      view.moving = null;
      await applyPlacement(session, { day, startSlot: Number(start), roomId }, 'Move class');
    } catch (error) { toast('Class not moved', 'error', failureText(error)); rerender(); }
    finally { view.busy = false; }
  });
  const hover = (cell) => {
    const target = view.moving?.targets.get(cell.dataset.target);
    const hint = $('#moveHint', root);
    if (target && hint) hint.textContent = target.ok ? 'Possible. Click to move here.' : target.reason;
  };
  on(root, 'mouseover', '[data-target]', hover);
  on(root, 'focusin', '[data-target]', hover);
  if (tab === 'problems' && missing.length) loadEvidence(root, sessions);
  if (status === 'checking') refreshCheck();
  root.addEventListener('keydown', (e) => { if (e.key === 'Escape' && (view.moving || view.selected.size)) { view.moving = null; view.selected.clear(); rerender(); } });
}
