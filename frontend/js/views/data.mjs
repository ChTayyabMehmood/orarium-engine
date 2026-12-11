/* Teachers, courses, sections, rooms and teaching allocations. */
import { KINDS, assignedHoursByTeacher, assignedHoursBySection, assignmentCountByCourse, patternFor, roomCandidatesFor } from '../model.mjs';
import { ds, commit, removeEntities } from '../store.mjs';
import { openPeriods } from '../availability.mjs';
import { $, $$, esc, attr, icon, on, plural, pageHeader, tabs, emptyState, confirmDialog, toast } from '../ui.mjs';
import { labelOf, courseCode } from './common.mjs';
import { FORMS, allocationForm } from './forms.mjs';
import { openImport, openQuickJson } from './import.mjs';

const TABS = ['teachers', 'courses', 'sections', 'rooms', 'allocations'];
const kindOf = (tab) => (tab === 'allocations' ? 'assignments' : tab);
const view = { search: {}, selected: new Set(), tab: '', group: 'none' };

const inline = (id, name, value, label) => `<input class="inline" type="number" min="1" data-inline="${name}" data-id="${attr(id)}" data-focus="${attr(`${id}-${name}`)}" value="${attr(value)}" aria-label="${attr(label)}" />`;
const action = (name, id, glyph, label) => `<button type="button" class="icon-btn" data-row="${name}" data-id="${attr(id)}" aria-label="${attr(label)}" title="${attr(label)}">${icon(glyph)}</button>`;
const link = (href, glyph, label) => `<a class="icon-btn" href="${attr(href)}" aria-label="${attr(label)}" title="${attr(label)}">${icon(glyph)}</a>`;
const common = (id, name) => `${action('edit', id, 'pencil-simple', `Edit ${name}`)}${action('delete', id, 'trash', `Delete ${name}`)}`;

/* Each table: columns, one row per record and the fields editable together. */
function table(tab) {
  const data = ds();
  if (tab === 'teachers') {
    const load = assignedHoursByTeacher(data);
    return { head: ['Teacher', 'Role', 'Weekly limit', 'Daily limit', 'Allocated', 'Open periods'], bulk: [['maxWeeklyHours', 'Weekly limit'], ['maxDailyHours', 'Daily limit']],
      rows: data.teachers.map((t) => {
        const need = load.get(t.id) || 0, open = openPeriods(data.timeGrid, t);
        return { id: t.id, text: `${t.name} ${t.id}`, cells: [`<b>${esc(t.name)}</b><small>${esc(t.id)}</small>`, esc(t.role),
          inline(t.id, 'maxWeeklyHours', t.maxWeeklyHours, `Weekly limit of ${t.name}`), inline(t.id, 'maxDailyHours', t.maxDailyHours, `Daily limit of ${t.name}`),
          `<span class="${need > t.maxWeeklyHours ? 'text-bad' : ''}">${need} h</span>`, `<span class="${open < need ? 'text-bad' : ''}">${open}</span>`],
        actions: `${link(`#/availability/teachers/${encodeURIComponent(t.id)}`, 'calendar-check', `Availability of ${t.name}`)}${link(`#/faculty/teacher/${encodeURIComponent(t.id)}`, 'calendar-dots', `Timetable and requests for ${t.name}`)}${action('edit', t.id, 'pencil-simple', `Edit ${t.name}`)}<button type="button" class="btn btn-ghost btn-sm" data-row="delete" data-id="${attr(t.id)}">Delete</button>` };
      }) };
  }
  if (tab === 'rooms') {
    return { head: ['Room', 'Type', 'Seats', 'Building', 'Equipment'], bulk: [['capacity', 'Seats']],
      rows: data.rooms.map((r) => ({ id: r.id, text: `${r.name} ${r.id} ${r.type} ${r.building}`, cells: [`<b>${esc(r.name)}</b><small>${esc(r.id)}</small>`, r.type === 'lab' ? 'Lab' : 'Lecture',
        inline(r.id, 'capacity', r.capacity, `Seats of ${r.name}`), esc(r.building || '—'), esc((r.features || []).join(', ').replaceAll('_', ' ') || '—')],
      actions: `${link(`#/availability/rooms/${encodeURIComponent(r.id)}`, 'calendar-check', `Closed periods of ${r.name}`)}${link(`#/timetable/room/${encodeURIComponent(r.id)}`, 'calendar-dots', `Timetable of ${r.name}`)}${common(r.id, r.name)}` })) };
  }
  if (tab === 'courses') {
    const used = assignmentCountByCourse(data);
    return { head: ['Course', 'Type', 'Hours', 'Needs', 'Allocations'], bulk: [['contactHours', 'Contact hours (lectures)']],
      rows: data.courses.map((c) => ({ id: c.id, text: `${c.code} ${c.title}`, cells: [`<b>${esc(c.code)}</b><small>${esc(c.title)}</small>`, c.type === 'lab' ? 'Lab' : c.mode === 'online' ? 'Online' : 'Lecture',
        c.type === 'lab' ? '3' : inline(c.id, 'contactHours', c.contactHours, `Hours of ${c.code}`), esc([...(c.requiredFeatures || []), ...(c.roomLock || []).map((id) => labelOf('rooms', id))].join(', ').replaceAll('_', ' ') || '—'), String(used.get(c.id) || 0)],
      actions: common(c.id, c.code) })) };
  }
  if (tab === 'sections') {
    const load = assignedHoursBySection(data);
    return { head: ['Section', 'Program', 'Semester', 'Students', 'Preferred days', 'Weekly hours'], bulk: [['strength', 'Students'], ['targetDays', 'Preferred days'], ['semester', 'Semester']],
      rows: data.sections.map((s) => ({ id: s.id, text: `${s.label} ${s.program}`, cells: [`<b>${esc(s.label)}</b><small>${esc(s.id)}</small>`, esc(s.program), inline(s.id, 'semester', s.semester, `Semester of ${s.label}`),
        inline(s.id, 'strength', s.strength, `Students in ${s.label}`), inline(s.id, 'targetDays', s.targetDays, `Preferred days of ${s.label}`), `${load.get(s.id) || 0} h`],
      actions: `${link(`#/timetable/section/${encodeURIComponent(s.id)}`, 'calendar-dots', `Timetable of ${s.label}`)}${common(s.id, s.label)}` })) };
  }
  const courses = new Map(data.courses.map((c) => [c.id, c]));
  const rows = data.assignments.map((a) => {
    const course = courses.get(a.courseId) || {};
    const sections = a.sectionIds.map((id) => labelOf('sections', id)).join(', ');
    const teacher = labelOf('teachers', a.teacherId);
    const fits = roomCandidatesFor(data, course, a.sectionIds, a.studentCount, a.roomLock || []).length;
    return { id: a.id, sectionIds: a.sectionIds, teacherId: a.teacherId, hours: Number(course.contactHours) || 0, text: `${courseCode(a.courseId)} ${course.title} ${teacher} ${sections}`,
      cells: [`<b>${esc(courseCode(a.courseId))}</b><small>${esc(course.title || '')}</small>`, esc(teacher), esc(sections), `${course.contactHours || 0} h`, patternFor(course, a).join('+'),
        fits ? '<span class="chip is-good">OK</span>' : '<span class="chip is-bad">No room fits</span>'],
      actions: `${action('copy', a.id, 'copy', 'Duplicate allocation')}${common(a.id, courseCode(a.courseId))}` };
  });
  return { head: ['Course', 'Teacher', 'Sections', 'Hours', 'Pattern', 'Rooms'], bulk: [['teacherId', 'Teacher']], rows };
}

function tableHTML(spec, rows) {
  return `<div class="table-wrap"><table class="table"><thead><tr><th class="pick"><input type="checkbox" data-select-all aria-label="Select all shown" /></th>${spec.head.map((h) => `<th>${esc(h)}</th>`).join('')}<th><span class="sr-only">Actions</span></th></tr></thead>
    <tbody>${rows.map((r) => `<tr data-record="${attr(r.id)}" data-text="${attr(r.text.toLowerCase())}"><td class="pick"><input type="checkbox" data-select="${attr(r.id)}" ${view.selected.has(r.id) ? 'checked' : ''} aria-label="Select ${attr(r.id)}" /></td>${r.cells.map((c) => `<td>${c}</td>`).join('')}<td class="actions">${r.actions}</td></tr>`).join('')}</tbody></table></div>`;
}

function groups(spec) {
  if (view.tab !== 'allocations' || view.group === 'none') return tableHTML(spec, spec.rows);
  const key = view.group === 'section' ? 'sections' : 'teachers';
  return ds()[key].map((owner) => {
    const rows = spec.rows.filter((r) => (view.group === 'section' ? r.sectionIds.includes(owner.id) : r.teacherId === owner.id));
    return rows.length ? `<div class="group"><h3>${esc(owner.label || owner.name)} <small>${rows.reduce((n, r) => n + r.hours, 0)} hours a week</small></h3>${tableHTML(spec, rows)}</div>` : '';
  }).join('');
}

export function render(root, params, rerender) {
  const tab = TABS.includes(params[0]) ? params[0] : 'teachers';
  if (tab !== view.tab) { view.tab = tab; view.selected.clear(); }
  const kind = kindOf(tab);
  const spec = table(tab);
  const known = new Set(spec.rows.map((r) => r.id));
  [...view.selected].filter((id) => !known.has(id)).forEach((id) => view.selected.delete(id));
  const noun = KINDS[kind].label.toLowerCase();
  const chosen = view.selected.size;
  const bulkValue = tab === 'allocations'
    ? `<select id="bulkValue">${ds().teachers.map((t) => `<option value="${attr(t.id)}">${esc(t.name)}</option>`).join('')}</select>`
    : '<input id="bulkValue" type="number" min="1" />';
  root.innerHTML = `${pageHeader({ title: 'Academic data', actions: `<button class="btn btn-ghost" type="button" data-import>${icon('upload-simple')} Import</button><button class="btn btn-ghost" type="button" data-quick-add>Quick add JSON</button><button class="btn btn-primary" type="button" data-add>${icon('plus')} Add ${noun}</button>` })}
    ${tabs(TABS.map((id) => [id, KINDS[kindOf(id)].plural, `#/data/${id}`, ds()[kindOf(id)].length]), tab)}
    <div class="panel">
      <div class="toolbar"><input type="search" id="dataSearch" placeholder="Search ${KINDS[kind].plural.toLowerCase()}" value="${attr(view.search[tab] || '')}" aria-label="Search" />
        ${tab === 'allocations' ? `<label for="groupBy">Group by</label><select id="groupBy">${[['none', 'Nothing'], ['section', 'Section'], ['teacher', 'Teacher']].map(([v, l]) => `<option value="${v}" ${view.group === v ? 'selected' : ''}>${l}</option>`).join('')}</select>` : ''}</div>
      <div class="bulk ${chosen ? '' : 'is-hidden'}"><b data-count>${chosen} selected</b><label for="bulkField">Set</label><select id="bulkField">${spec.bulk.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join('')}</select><label for="bulkValue">to</label>${bulkValue}<button class="btn btn-ghost btn-sm" type="button" data-bulk>Apply</button><button class="btn btn-ghost btn-sm" type="button" data-bulk-delete>${icon('trash')} Delete</button></div>
      ${spec.rows.length ? groups(spec) : emptyState({ icon: 'tray', title: `No ${KINDS[kind].plural.toLowerCase()} yet`, body: 'Add one here, or import JSON.' })}
    </div>`;

  const filter = () => {
    const needle = (view.search[tab] || '').trim().toLowerCase();
    $$('tr[data-record]', root).forEach((row) => { row.hidden = Boolean(needle) && !row.dataset.text.includes(needle); });
  };
  filter();
  const bar = () => {
    $('.bulk', root).classList.toggle('is-hidden', !view.selected.size);
    $('[data-count]', root).textContent = `${view.selected.size} selected`;
  };
  on(root, 'input', '#dataSearch', (el) => { view.search[tab] = el.value; filter(); });
  on(root, 'change', '#groupBy', (el) => { view.group = el.value; rerender(); });
  on(root, 'change', '[data-select]', (el) => { view.selected[el.checked ? 'add' : 'delete'](el.dataset.select); bar(); });
  on(root, 'change', '[data-select-all]', (el) => {
    $$('tr[data-record]', el.closest('table')).filter((row) => !row.hidden).forEach((row) => {
      $('[data-select]', row).checked = el.checked;
      view.selected[el.checked ? 'add' : 'delete'](row.dataset.record);
    });
    bar();
  });
  on(root, 'change', '[data-inline]', (el) => {
    const value = Number(el.value), record = ds()[kind].find((x) => x.id === el.dataset.id);
    if (!Number.isInteger(value) || value < 1) { el.value = record[el.dataset.inline]; toast('Enter a positive whole number', 'error'); return; }
    commit(`Change ${record.name || record.label || record.code}`, () => {
      record[el.dataset.inline] = value;
      if (kind === 'courses') record.creditHours = value;
    });
  });
  on(root, 'click', '[data-add]', () => FORMS[tab]());
  on(root, 'click', '[data-import]', openImport);
  on(root, 'click', '[data-quick-add]', openQuickJson);
  const remove = async (ids) => {
    const linked = kind === 'assignments' || kind === 'rooms' ? 0 : ds().assignments.filter((a) => ids.some((id) => a.courseId === id || a.teacherId === id || a.sectionIds.includes(id))).length;
    if (!await confirmDialog({ title: `Delete ${plural(ids.length, noun)}?`, message: linked ? `${plural(linked, 'allocation')} use ${ids.length === 1 ? 'it' : 'them'} and will be changed or removed.` : 'You can undo this.' })) return;
    try { removeEntities(kind, ids); }
    catch (error) { toast('Cannot delete', 'error', error.message); return; }
    view.selected.clear();
    toast('Deleted', 'success');
  };
  on(root, 'click', '[data-row]', (button) => {
    const { row, id } = button.dataset;
    if (row === 'edit') FORMS[tab](id);
    else if (row === 'copy') allocationForm(id, true);
    else if (row === 'delete') remove([id]);
  });
  on(root, 'click', '[data-bulk-delete]', () => remove([...view.selected]));
  on(root, 'click', '[data-bulk]', () => {
    const name = $('#bulkField', root).value;
    const raw = $('#bulkValue', root).value;
    const value = name === 'teacherId' ? raw : Number(raw);
    if (name !== 'teacherId' && (!Number.isInteger(value) || value < 1)) { toast('Enter a positive whole number', 'error'); return; }
    const count = view.selected.size;
    commit(`Change ${count} records`, () => {
      ds()[kind].filter((x) => view.selected.has(x.id)).forEach((record) => {
        if (kind === 'courses' && record.type === 'lab') return;
        record[name] = value;
      });
    });
    toast(`${plural(count, 'record')} changed`, 'success');
  });
}
