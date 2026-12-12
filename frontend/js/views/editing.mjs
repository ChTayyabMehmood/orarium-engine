/* Changing a timetable: move, change room, rearrange, absences and closures.
 * Every proposal is verified by the engine and may add no new problem. */
import { slotId } from '../model.mjs';
import { ds, state, timetable, commit, undo } from '../store.mjs';
import { regenerate, verifyTimetable, changedSessions, setSessions } from '../engine.mjs';
import { toWindows, cellKey } from '../availability.mjs';
import { $, $$, esc, attr, icon, options, plural, openModal, closeOverlay, toast, formError } from '../ui.mjs';
import { classTitle, when, where, labelOf, readable, failureText } from './common.mjs';
import { weekGrid } from './week-grid.mjs';

const mark = () => JSON.stringify([state.dataset, state.schedule]);
const undoAction = { label: 'Undo', run: () => undo() };

const changeList = (changes) => `<ul class="plain changes">${changes.slice(0, 40).map(({ before, after }) => `<li><b>${esc(classTitle(after))}</b>: ${before ? `${esc(when(before))}, ${esc(where(before))} → ` : 'placed '}${esc(when(after))}, ${esc(where(after))}</li>`).join('')}</ul>${changes.length > 40 ? `<p class="muted">…and ${changes.length - 40} more.</p>` : ''}`;

/* Replace one class after the engine confirms that nothing new breaks. */
export async function applyPlacement(session, patch, label, { complete = false, mutate } = {}) {
  const { sessions, locked } = timetable();
  if (locked.has(session.id)) throw new Error('Unlock this class before changing it.');
  const before = mark();
  const duration = session.duration;
  const moved = { ...session, ...patch };
  moved.slots = Array.from({ length: duration }, (_, i) => Number(moved.startSlot) + i);
  const updated = sessions.map((s) => (s.id === session.id ? moved : s));
  if (!updated.some((s) => s.id === session.id)) updated.push(moved);
  const result = await verifyTimetable(ds(), updated, sessions);
  const issues = complete ? result.violations : result.introduced;
  if (issues.length) throw new Error(issues.slice(0, 3).map((v) => readable(v.message)).join(' '));
  if (mark() !== before) throw new Error('The timetable changed in the meantime. Try again.');
  setSessions(label, updated, { mutate });
  toast(label, 'success', `${classTitle(moved)}: ${when(moved)}, ${where(moved)}`, undoAction);
}

/* Re-place a set of classes, preview the differences, then accept or discard.
 * `mutate` records the reason (an absence or closure) in the same step. */
export function proposeRearrange({ title, dataset = null, selected, missing = [], avoid = [], mutate = null, note = '' }) {
  const { sessions, locked } = timetable();
  const before = mark();
  openModal({
    title, wide: true,
    body: `<div class="form"><p>${plural(selected.length + missing.length, 'class', 'classes')} may move. Everything else stays where it is.</p>${note ? `<p class="muted">${esc(note)}</p>` : ''}<div id="proposal" aria-live="polite"><div class="progress"><span class="spinner" aria-hidden="true"></span><b>Looking for the smallest change…</b></div></div><div class="form-error" id="formError" role="alert"></div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Discard</button><button class="btn btn-primary" data-accept disabled>Accept changes</button>',
    onMount: async (panel) => {
      const box = $('#proposal', panel);
      const accept = panel.querySelector('[data-accept]');
      try {
        const target = dataset || structuredClone(ds());
        const result = await regenerate(target, sessions, { selected, missing, avoid, locked: sessions.filter((s) => locked.has(s.id)) });
        if (!box.isConnected) return;
        const changes = changedSessions(sessions, result.sessions);
        if (!changes.length) {
          box.innerHTML = '<div class="alert is-info">No other time or room was found that differs from the current one.</div>';
          if (!mutate) return;
        } else {
          const moved = new Set(changes.map((c) => c.after.id));
          const sections = [...new Set(changes.flatMap((c) => c.after.sectionIds))];
          const grid = (sid) => weekGrid({ sessions: result.sessions.filter((s) => s.sectionIds.includes(sid)), mode: 'section', moved, readonly: true });
          box.innerHTML = `<p><b>${plural(changes.length, 'change')}</b></p>${changeList(changes)}
            <div class="toolbar"><label for="previewSection">New week of</label><select id="previewSection">${options(sections.map((id) => ({ id, name: labelOf('sections', id) })), sections[0])}</select></div><div id="previewGrid">${grid(sections[0])}</div>`;
          $('#previewSection', box).addEventListener('change', (e) => { $('#previewGrid', box).innerHTML = grid(e.target.value); });
        }
        accept.disabled = false;
        accept.addEventListener('click', () => {
          if (mark() !== before) { formError('The data or timetable changed. Start again.'); return; }
          setSessions(title, result.sessions, { mutate });
          closeOverlay();
          toast(title, 'success', changes.length ? plural(changes.length, 'change') : 'Recorded', undoAction);
        });
      } catch (error) {
        if (!box.isConnected) return;
        const movable = sessions.filter((s) => !locked.has(s.id));
        const wider = movable.filter((s) => !selected.some((x) => x.id === s.id));
        box.innerHTML = `<div class="alert is-bad" role="alert"><b>${esc(failureText(error))}</b><p>Nothing was changed.${locked.size ? ' Unlocking classes or selecting more of them gives more freedom.' : ' Selecting more classes gives more freedom.'}</p></div>
          ${wider.length ? `<p class="muted">If the selected classes are blocked by classes that are currently fixed, you can search more widely. The preview still shows every change before anything is saved.</p>
          <button type="button" class="btn btn-ghost" data-wider>${icon('shuffle')} Search more widely (${plural(wider.length, 'more class', 'more classes')})</button>` : ''}`;
        box.querySelector('[data-wider]')?.addEventListener('click', () => {
          closeOverlay();
          proposeRearrange({ title, dataset, selected: [...selected, ...wider], missing, avoid, mutate,
            note: note || 'More classes may move; only accept if the preview is sensible.' });
        });
      }
    },
  });
}

/* A sick teacher or a closed room: choose when, preview the moves, accept. */
export function openAbsence(type, id = null) {
  const grid = () => ds().timeGrid;
  const chosen = new Set();
  let kind = type;
  const list = () => (kind === 'teacher' ? ds().teachers : ds().rooms);
  openModal({
    title: 'Teacher absent or room closed', wide: true,
    body: `<div class="form">
      <div class="field-grid three"><div class="field"><label for="absType">What happened</label><select id="absType"><option value="teacher" ${kind === 'teacher' ? 'selected' : ''}>Teacher unavailable</option><option value="room" ${kind === 'room' ? 'selected' : ''}>Room closed</option></select></div>
        <div class="field"><label for="absEntity">Who or which</label><select id="absEntity">${options(list(), id)}</select></div>
        <div class="field"><label for="absReason">Reason</label><input id="absReason" placeholder="e.g. medical leave" /></div></div>
      <div class="field"><label>When — click days or periods</label><div class="paint-wrap"><table class="paint"><thead><tr><th></th>${grid().slots.map((s) => `<th>${esc(s.start)}</th>`).join('')}</tr></thead><tbody>${grid().days.map((day) => `<tr><th><button type="button" data-absday="${attr(day)}">${esc(day)}</button></th>${grid().slots.map((s) => `<td><button type="button" class="paint-cell" data-abs="${attr(cellKey(day, slotId(s)))}" aria-pressed="false" aria-label="${attr(`${day} ${s.start}`)}"></button></td>`).join('')}</tr>`).join('')}</tbody></table></div></div>
      <div id="absAffected" class="alert is-info" role="status"></div>
      <p class="muted">This is recorded permanently in availability. Remove it there when it is over.</p>
      <div class="form-error" id="formError" role="alert"></div></div>`,
    footer: '<button class="btn btn-ghost" data-close-overlay>Cancel</button><button class="btn btn-primary" data-run>Preview changes</button>',
    onMount: (panel) => {
      const entity = $('#absEntity', panel);
      const affected = () => timetable().sessions.filter((s) => (kind === 'teacher' ? s.teacherId : s.roomId) === entity.value
        && s.slots.some((slot) => chosen.has(cellKey(s.day, slot))));
      const paint = () => {
        $$('[data-abs]', panel).forEach((b) => {
          const on = chosen.has(b.dataset.abs);
          b.classList.toggle('is-cannot', on); b.textContent = on ? '✕' : ''; b.setAttribute('aria-pressed', String(on));
        });
        const hit = affected();
        $('#absAffected', panel).innerHTML = !chosen.size ? 'Choose the affected time.' : `<b>${plural(hit.length, 'class', 'classes')} affected.</b>${hit.length ? `<ul class="plain">${hit.slice(0, 12).map((s) => `<li>${esc(classTitle(s))} — ${esc(when(s))}</li>`).join('')}</ul>` : ''}`;
      };
      $$('[data-abs]', panel).forEach((b) => b.addEventListener('click', () => { chosen[chosen.has(b.dataset.abs) ? 'delete' : 'add'](b.dataset.abs); paint(); }));
      $$('[data-absday]', panel).forEach((b) => b.addEventListener('click', () => {
        const keys = grid().slots.map((s) => cellKey(b.dataset.absday, slotId(s)));
        const all = keys.every((k) => chosen.has(k));
        keys.forEach((k) => chosen[all ? 'delete' : 'add'](k)); paint();
      }));
      $('#absType', panel).addEventListener('change', (e) => { kind = e.target.value; entity.innerHTML = options(list(), null); paint(); });
      entity.addEventListener('change', paint);
      paint();
      panel.querySelector('[data-run]').addEventListener('click', () => {
        if (!chosen.size) { formError('Choose at least one period.'); return; }
        const hit = affected();
        const { locked } = timetable();
        const stuck = hit.filter((s) => locked.has(s.id));
        if (stuck.length) { formError(`Unlock first: ${stuck.map((s) => `${classTitle(s)} (${when(s)})`).join('; ')}`); return; }
        const listName = kind === 'teacher' ? 'teachers' : 'rooms';
        const field = kind === 'teacher' ? 'hardUnavailable' : 'unavailable';
        const key = entity.value;
        const reason = $('#absReason', panel).value.trim() || (kind === 'teacher' ? 'Absent' : 'Closed');
        const candidate = structuredClone(ds());
        const record = candidate[listName].find((x) => x.id === key);
        const old = record[field] || [];
        const keys = new Set([...old.flatMap((w) => w.slots.map((s) => cellKey(w.day, s))), ...chosen]);
        record[field] = toWindows(candidate.timeGrid, keys, old).map((w) => ({ ...w, reason: w.reason || reason }));
        const value = record[field];
        const name = record.name;
        const title = `${kind === 'teacher' ? 'Absence of' : 'Closure of'} ${name}`;
        const mutate = () => { ds()[listName].find((x) => x.id === key)[field] = value; };
        if (!state.schedule || !hit.length) {
          if (state.schedule) setSessions(title, timetable().sessions, { mutate });
          else commit(title, mutate);
          closeOverlay();
          toast(title, 'success', 'Recorded. No scheduled class was affected.', undoAction);
          return;
        }
        proposeRearrange({ title, dataset: candidate, selected: hit, mutate, note: 'Accepting also records the unavailable time.' });
      });
    },
  });
}
