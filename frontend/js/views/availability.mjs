/* Paint when teachers and rooms are free, and when the department is closed. */
import { assignedHoursByTeacher, slotId } from '../model.mjs';
import { ds, commit } from '../store.mjs';
import { cellKey, teacherPaint, paintTeacher, roomPaint, departmentPaint, toWindows, openPeriods, departmentSupply, applyTimePreset } from '../availability.mjs';
import { $, $$, esc, attr, icon, on, options, plural, pageHeader, tabs, emptyState, toast } from '../ui.mjs';
import { openQuickJson } from './import.mjs';

const view = { brush: 'cannot', scope: 'all', search: '', reason: '' };
const BRUSHES = { cannot: 'Cannot', avoid: 'Prefer not', prefer: 'Prefer', clear: 'Clear' };
const MARKS = { cannot: '✕', avoid: '–', prefer: '✓' };

export function gridHTML(grid, paint, { blocked = new Map(), label }) {
  return `<div class="paint-wrap"><table class="paint" aria-label="${attr(label)}"><thead><tr><th></th>${grid.slots.map((s) => `<th><button type="button" data-line="slot" data-value="${slotId(s)}" title="Fill every day at ${attr(s.start)}">${esc(s.start)}</button></th>`).join('')}</tr></thead>
    <tbody>${grid.days.map((day) => `<tr><th><button type="button" data-line="day" data-value="${attr(day)}" title="Fill all of ${attr(day)}">${esc(day)}</button></th>${grid.slots.map((s) => {
      const key = cellKey(day, slotId(s));
      const closed = blocked.get(key);
      const value = paint.get(key) || '';
      if (closed !== undefined) return `<td><span class="paint-cell is-closed" title="${attr(closed || 'Closed for the department')}">Closed</span></td>`;
      return `<td><button type="button" class="paint-cell ${value ? `is-${value}` : ''}" data-cell="${attr(key)}" data-period="${attr(`${day} ${s.start}`)}" aria-label="${attr(`${day} ${s.start}: ${value ? BRUSHES[value] : 'free'}`)}">${MARKS[value] || ''}</button></td>`;
    }).join('')}</tr>`).join('')}</tbody></table></div>`;
}

export const brushBar = (names, active = view.brush) => `<div class="seg" role="group" aria-label="Brush">${names.map((b) => `<button type="button" class="brush-${b} ${active === b ? 'is-active' : ''}" aria-pressed="${active === b}" data-brush="${b}">${BRUSHES[b]}</button>`).join('')}</div>`;

/* Drag to paint; one stroke is one change, so one undo. */
export function wirePaint(root, paint, save, brush = () => view.brush) {
  let stroke = null;
  const apply = (cell) => {
    const key = cell.dataset.cell;
    if (stroke === 'clear') paint.delete(key); else paint.set(key, stroke);
    const value = paint.get(key) || '';
    cell.className = `paint-cell ${value ? `is-${value}` : ''}`;
    cell.textContent = MARKS[value] || '';
    cell.setAttribute('aria-label', `${cell.dataset.period}: ${value ? BRUSHES[value] : 'free'}`);
  };
  // Painting a cell that already has the brush's mark clears it.
  const strokeFor = (cells) => (brush() !== 'clear' && cells.every((c) => paint.get(c.dataset.cell) === brush()) ? 'clear' : brush());
  root.addEventListener('pointerdown', (e) => {
    const cell = e.target.closest('[data-cell]');
    if (!cell || e.button !== 0) return;
    e.preventDefault();
    stroke = strokeFor([cell]);
    apply(cell);
    const move = (event) => {
      const next = document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-cell]');
      if (next && root.contains(next)) apply(next);
    };
    const end = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
      stroke = null;
      save();
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
  });
  const fill = (cells) => { if (!cells.length) return; stroke = strokeFor(cells); cells.forEach(apply); stroke = null; save(); };
  on(root, 'click', '[data-line]', (button) => {
    const { line, value } = button.dataset;
    fill($$('[data-cell]', root).filter((c) => { const [day, slot] = c.dataset.cell.split('|'); return line === 'day' ? day === value : slot === value; }));
  });
  // Keyboard activation arrives as a click with no pointer.
  on(root, 'click', '[data-cell]', (cell, e) => { if (e.detail === 0) fill([cell]); });
  return fill;
}

function teacherPanel(teacher) {
  const grid = ds().timeGrid;
  const need = assignedHoursByTeacher(ds()).get(teacher.id) || 0;
  const open = openPeriods(grid, teacher);
  const others = ds().teachers.filter((t) => t.id !== teacher.id);
  return `<div class="paint-head"><div><h2>${esc(teacher.name)}</h2><p class="${open < need ? 'text-bad' : 'muted'}" data-supply>${need} hours allocated · ${open} periods open${open < need ? ' — not enough' : ''}</p></div>
      <a class="btn btn-ghost btn-sm" href="#/timetable/teacher/${encodeURIComponent(teacher.id)}">${icon('calendar-dots')} Timetable</a></div>
    <div class="toolbar">${brushBar(['cannot', 'avoid', 'prefer', 'clear'])}
      <label for="scope">Applies to</label><select id="scope">${[['all', 'All classes'], ['lab', 'Labs only'], ['theory', 'Theory only']].map(([v, l]) => `<option value="${v}" ${view.scope === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
    ${gridHTML(grid, teacherPaint(grid, teacher, view.scope), { blocked: blockedMap(), label: `Availability of ${teacher.name}` })}
    <p class="muted">Drag to paint. Click a day or a time to fill the whole line. <b>Cannot</b> is mandatory; the others are wishes.</p>
    <div class="toolbar"><button type="button" class="btn btn-ghost btn-sm" data-shortcut="prefer-mornings">Prefer mornings</button><button type="button" class="btn btn-ghost btn-sm" data-shortcut="avoid-late">Avoid last period</button><button type="button" class="btn btn-ghost btn-sm" data-shortcut="mornings-only">Mornings only (hard)</button><button type="button" class="btn btn-ghost btn-sm" data-shortcut="clear">Clear this grid</button>
      <label for="copyFrom">Copy from</label><select id="copyFrom"><option value="">Choose a teacher</option>${options(others, '')}</select></div>`;
}

export const blockedMap = (grid = ds().timeGrid) => new Map((grid.blocked || []).flatMap((w) => w.slots.map((s) => [cellKey(w.day, s), w.reason])));

function departmentView() {
  const grid = ds().timeGrid;
  const supply = departmentSupply(ds());
  const level = (value, total) => (!total ? 0 : Math.min(4, Math.floor((value / total) * 5)));
  return `<div class="paint-head"><div><h2>Who is free when</h2><p class="muted">Teachers who can teach · lecture rooms · labs that are open. Darker means more teachers.</p></div></div>
    <div class="paint-wrap"><table class="paint heat"><thead><tr><th></th>${grid.slots.map((s) => `<th>${esc(s.start)}</th>`).join('')}</tr></thead><tbody>${grid.days.map((day) => `<tr><th>${esc(day)}</th>${grid.slots.map((s) => {
      const cell = supply.get(cellKey(day, slotId(s)));
      return cell ? `<td><span class="heat-cell heat-${level(cell.teachers, ds().teachers.length)}"><b>${cell.teachers}</b><small>${cell.lecture} · ${cell.lab}</small></span></td>` : '<td><span class="paint-cell is-closed">Closed</span></td>';
    }).join('')}</tr>`).join('')}</tbody></table></div>`;
}

export function render(root, params, rerender) {
  const tab = ['teachers', 'rooms', 'department'].includes(params[0]) ? params[0] : 'teachers';
  const data = ds();
  const list = tab === 'teachers' ? data.teachers : tab === 'rooms' ? data.rooms : [];
  const current = list.find((x) => x.id === params[1]) || list[0];
  if (tab !== 'teachers' && ['avoid', 'prefer'].includes(view.brush)) view.brush = 'cannot';
  const load = assignedHoursByTeacher(data);
  const items = list.map((x) => {
    const note = tab === 'teachers' ? (openPeriods(data.timeGrid, x) < (load.get(x.id) || 0) ? 'not enough time' : `${load.get(x.id) || 0} h`) : `${x.type} · ${x.capacity}`;
    return `<a href="#/availability/${tab}/${encodeURIComponent(x.id)}" class="pick-item ${x.id === current?.id ? 'is-active' : ''}" data-name="${attr(x.name.toLowerCase())}" ${x.id === current?.id ? 'aria-current="true"' : ''}><b>${esc(x.name)}</b><small class="${note === 'not enough time' ? 'text-bad' : ''}">${esc(note)}</small></a>`;
  }).join('');

  let main;
  if (tab === 'department') {
    main = `<section class="panel"><div class="paint-head"><div><h2>Department closed periods</h2><p class="muted">Nothing is scheduled here: prayer, events, breaks.</p></div></div>
      <div class="toolbar">${brushBar(['cannot', 'clear'])}<label for="reason">Reason for new closures</label><input id="reason" value="${attr(view.reason)}" placeholder="e.g. Friday prayer" /></div>
      ${gridHTML(data.timeGrid, departmentPaint(data.timeGrid), { label: 'Department closed periods' })}
      ${data.timeGrid.blocked.length ? `<ul class="plain">${data.timeGrid.blocked.map((w) => `<li>${esc(w.day)} ${esc(w.slots.map((s) => data.timeGrid.slots.find((x) => slotId(x) === s)?.start).join(', '))}${w.reason ? ` — ${esc(w.reason)}` : ''}</li>`).join('')}</ul>` : ''}
    </section><section class="panel">${departmentView()}</section>`;
  } else if (!current) {
    main = `<section class="panel">${emptyState({ icon: 'calendar-check', title: `No ${tab} yet`, body: 'Add them on the Data page first.' })}</section>`;
  } else if (tab === 'teachers') {
    main = `<section class="panel">${teacherPanel(current)}</section>`;
  } else {
    main = `<section class="panel"><div class="paint-head"><div><h2>${esc(current.name)}</h2><p class="muted">Closed periods are mandatory.</p></div><a class="btn btn-ghost btn-sm" href="#/timetable/room/${encodeURIComponent(current.id)}">${icon('calendar-dots')} Timetable</a></div>
      <div class="toolbar">${brushBar(['cannot', 'clear'])}</div>${gridHTML(data.timeGrid, roomPaint(current), { blocked: blockedMap(), label: `Closed periods of ${current.name}` })}</section>`;
  }

  root.innerHTML = `${pageHeader({ title: 'Availability', body: 'Changes save immediately and can be undone.', actions: '<button type="button" class="btn btn-ghost" data-quick-json>Quick JSON input</button>' })}
    ${tabs([['teachers', 'Teachers', '#/availability/teachers'], ['rooms', 'Rooms', '#/availability/rooms'], ['department', 'Department', '#/availability/department']], tab)}
    ${tab === 'department' ? main : `<div class="split"><aside class="panel pick-list"><input type="search" id="pickSearch" placeholder="Search" aria-label="Search" value="${attr(view.search)}" /><div class="pick-items">${items}</div></aside>${main}</div>`}`;

  const filter = () => $$('.pick-item', root).forEach((a) => { a.hidden = !a.dataset.name.includes(view.search.toLowerCase()); });
  on(root, 'click', '[data-quick-json]', openQuickJson);
  filter();
  const active = $('.pick-item.is-active', root);
  if (active) requestAnimationFrame(() => { const box = active.parentElement; if (box) box.scrollTop = active.offsetTop - box.offsetTop - box.clientHeight / 2; });
  on(root, 'input', '#pickSearch', (el) => { view.search = el.value; filter(); });
  on(root, 'input', '#reason', (el) => { view.reason = el.value; });
  on(root, 'click', '[data-brush]', (button) => {
    view.brush = button.dataset.brush;
    $$('[data-brush]', root).forEach((b) => { b.classList.toggle('is-active', b === button); b.setAttribute('aria-pressed', String(b === button)); });
  });
  on(root, 'change', '#scope', (el) => { view.scope = el.value; rerender(); });
  if (tab !== 'department' && !current) return;

  const grid = data.timeGrid;
  const paint = tab === 'teachers' ? teacherPaint(grid, current, view.scope) : tab === 'rooms' ? roomPaint(current) : departmentPaint(grid);
  const store = (label, mutate) => { if (!commit(label, mutate)) rerender(); };
  const replaceTeacher = (value, label) => store(label, () => { ds().teachers[ds().teachers.findIndex((t) => t.id === value.id)] = value; });
  const save = () => {
    if (tab === 'teachers') replaceTeacher(paintTeacher(grid, current, paint, view.scope), `Availability of ${current.name}`);
    else if (tab === 'rooms') store(`Closed periods of ${current.name}`, () => { current.unavailable = toWindows(grid, new Set(paint.keys()), current.unavailable); });
    else store('Department closed periods', () => {
      const old = grid.blocked;
      grid.blocked = toWindows(grid, new Set(paint.keys()), old).map((w) => ({ ...w, reason: w.reason || view.reason || old.find((o) => o.day === w.day)?.reason || '' }));
    });
  };
  wirePaint(root, paint, save);
  on(root, 'click', '[data-shortcut]', (button) => {
    applyTimePreset(grid, paint, button.dataset.shortcut);
    save();
  });
  on(root, 'change', '#copyFrom', (el) => {
    const source = ds().teachers.find((t) => t.id === el.value);
    if (!source) return;
    replaceTeacher(paintTeacher(grid, current, teacherPaint(grid, source, view.scope), view.scope), `Copy availability to ${current.name}`);
    toast('Availability copied', 'success', `${plural(1, 'grid')} copied from ${source.name}`);
  });
}
