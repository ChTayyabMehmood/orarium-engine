/* Side-panel forms for the academic records. */
import { KINDS, makeId, patternFor, roomCandidatesFor, slotId } from '../model.mjs';
import { ds, upsert } from '../store.mjs';
import { $, $$, esc, attr, icon, options, openDrawer, closeOverlay, toast, formError } from '../ui.mjs';
import { labelOf } from './common.mjs';
import { teacherPaint, paintTeacher, applyTimePreset } from '../availability.mjs';
import { gridHTML, brushBar, wirePaint, blockedMap } from './availability.mjs';

const FEATURES = ['computing', 'electronics', 'physics_equipment', 'projector', 'smart_board', 'audio'];
const field = (id, label, control, help = '') => `<div class="field"><label for="${id}">${esc(label)}</label>${control}${help ? `<small>${esc(help)}</small>` : ''}</div>`;
const input = (id, name, value, extra = '') => `<input id="${id}" name="${name}" value="${attr(value ?? '')}" ${extra} />`;
const number = (id, name, value, min = 1, max = 1000) => input(id, name, value, `type="number" min="${min}" max="${max}"`);
const select = (id, name, list, selected) => `<select id="${id}" name="${name}">${options(list, selected, (x) => x[0], (x) => x[1])}</select>`;
const checks = (name, values, chosen) => `<div class="check-grid">${values.map((f) => `<label class="check"><input type="checkbox" name="${name}" value="${attr(f)}" ${(chosen || []).includes(f) ? 'checked' : ''} /> ${esc(f.replaceAll('_', ' '))}</label>`).join('')}</div>`;
const featureList = (chosen) => [...new Set([...FEATURES, ...(chosen || [])])];

function open(kind, record, body, read, onMount) {
  const editing = Boolean(record);
  openDrawer({
    title: `${editing ? 'Edit' : 'Add'} ${KINDS[kind].label.toLowerCase()}`,
    body: `<form id="overlayForm" class="form">${body}<div class="form-error" id="formError" role="alert"></div></form>`,
    submitLabel: editing ? 'Save' : 'Add',
    onMount,
    onSubmit: (data) => {
      try {
        const entity = read(data);
        upsert(kind, { ...(record || {}), ...entity });
        closeOverlay();
        toast(`${KINDS[kind].label} saved`, 'success');
      } catch (error) { formError(error.message); }
    },
  });
}

function identify(kind, record, data, nameKey) {
  const name = String(data.get(nameKey) || '').trim();
  if (!name) throw new Error(`Enter ${nameKey === 'code' ? 'a course code' : nameKey === 'label' ? 'a section label' : 'a name'}.`);
  if (record) return { id: record.id, name };
  const typed = String(data.get('id') || '').trim();
  if (typed && ds()[kind].some((x) => x.id === typed)) throw new Error(`The ID ${typed} is already used.`);
  return { id: typed || makeId(kind, name, ds()[kind].map((x) => x.id)), name };
}

const idField = (record) => field('fId', 'ID', input('fId', 'id', record?.id, `placeholder="made from the name" ${record ? 'readonly' : ''}`));

export function teacherForm(id) {
  const record = ds().teachers.find((t) => t.id === id);
  const t = record || { name: '', role: 'regular', maxWeeklyHours: 15, maxDailyHours: 5, soft: {} };
  const grid = ds().timeGrid;
  const drafts = new Map();
  let brush = 'cannot';
  open('teachers', record, `
    <div class="field-grid">${field('tName', 'Full name', input('tName', 'name', t.name))}${idField(record)}</div>
    <div class="field-grid three">${field('tRole', 'Role', select('tRole', 'role', [['regular', 'Regular'], ['visiting', 'Visiting']], t.role))}
      ${field('tWeekly', 'Weekly hour limit', number('tWeekly', 'maxWeeklyHours', t.maxWeeklyHours, 1, 60))}
      ${field('tDaily', 'Daily hour limit', number('tDaily', 'maxDailyHours', t.maxDailyHours, 1, 12))}</div>
    ${field('tConsecutive', 'Consecutive hour limit', number('tConsecutive', 'maxConsecutiveHours', t.maxConsecutiveHours, 1, 12), 'Leave empty to use the general preference for shorter teaching runs.')}
    <label class="check"><input type="checkbox" name="visits" ${t.soft?.minimizeVisits ? 'checked' : ''} /> Try harder to reduce campus visits (always applied to visiting teachers)</label>
    <section class="field">
      <label for="teacherScope">Availability and preferences</label>
      <small>Choose a mark, then select a day or time. Cannot is mandatory. Prefer and Prefer not are wishes. Clear removes a mark.</small>
      <select id="teacherScope"><option value="all">All classes</option><option value="theory">Theory only</option><option value="lab">Labs only</option></select>
      ${brushBar(['cannot', 'avoid', 'prefer', 'clear'], 'cannot')}
      <div class="toolbar"><button type="button" class="btn btn-ghost btn-sm" data-teacher-preset="prefer-mornings">Prefer mornings</button>
      <button type="button" class="btn btn-ghost btn-sm" data-teacher-preset="avoid-late">Avoid last period</button></div>
      <div id="teacherGrid"></div>
    </section>`,
  (data) => {
    const { id: key, name } = identify('teachers', record, data, 'name');
    const soft = { ...(t.soft || {}) };
    if (data.get('visits')) soft.minimizeVisits = true;
    else delete soft.minimizeVisits;
    let result = { ...t, id: key, name, role: data.get('role'), maxWeeklyHours: Number(data.get('maxWeeklyHours')) || 15,
      maxDailyHours: Number(data.get('maxDailyHours')) || 5, maxConsecutiveHours: Number(data.get('maxConsecutiveHours')) || null, soft };
    for (const [scope, draft] of drafts) {
      if (draft.changed) result = paintTeacher(grid, result, draft.paint, scope);
    }
    return result;
  }, (panel) => {
    const scope = $('#teacherScope', panel);
    const draw = () => {
      if (!drafts.has(scope.value)) drafts.set(scope.value, { paint: teacherPaint(grid, t, scope.value), changed: false });
      const draft = drafts.get(scope.value);
      const board = document.createElement('div');
      board.innerHTML = gridHTML(grid, draft.paint, { blocked: blockedMap(grid), label: 'Teacher availability' });
      $('#teacherGrid', panel).replaceChildren(board);
      wirePaint(board, draft.paint, () => { draft.changed = true; }, () => brush);
    };
    scope.addEventListener('change', draw);
    $$('[data-brush]', panel).forEach((button) => button.addEventListener('click', () => {
      brush = button.dataset.brush;
      $$('[data-brush]', panel).forEach((item) => {
        item.classList.toggle('is-active', item === button);
        item.setAttribute('aria-pressed', String(item === button));
      });
    }));
    $$('[data-teacher-preset]', panel).forEach((button) => button.addEventListener('click', () => {
      const draft = drafts.get(scope.value);
      applyTimePreset(grid, draft.paint, button.dataset.teacherPreset);
      draft.changed = true;
      draw();
    }));
    draw();
  });
}

export function roomForm(id) {
  const record = ds().rooms.find((r) => r.id === id);
  const r = record || { name: '', type: 'lecture', capacity: 50, building: '', features: [] };
  open('rooms', record, `
    <div class="field-grid">${field('rName', 'Room name', input('rName', 'name', r.name))}${idField(record)}</div>
    <div class="field-grid three">${field('rType', 'Type', select('rType', 'type', [['lecture', 'Lecture room'], ['lab', 'Lab']], r.type))}
      ${field('rCapacity', 'Seats', number('rCapacity', 'capacity', r.capacity))}
      ${field('rBuilding', 'Building', input('rBuilding', 'building', r.building))}</div>
    <div class="field"><label>Equipment</label>${checks('features', featureList(r.features), r.features)}</div>
    ${record ? `<p><a class="btn btn-ghost btn-sm" href="#/availability/rooms/${encodeURIComponent(record.id)}">${icon('calendar-check')} Edit closed periods</a></p>` : ''}`,
  (data) => {
    const { id: key, name } = identify('rooms', record, data, 'name');
    const capacity = Number(data.get('capacity'));
    if (!Number.isInteger(capacity) || capacity < 1) throw new Error('Seats must be a positive whole number.');
    const features = data.getAll('features').map(String);
    return { id: key, name, type: data.get('type'), capacity, building: String(data.get('building') || '').trim(), features,
      category: data.get('type') === 'lab' ? (features.includes('electronics') ? 'electronics' : 'computing') : 'standard',
      ...(record ? {} : { unavailable: [] }) };
  });
}

export function courseForm(id) {
  const record = ds().courses.find((c) => c.id === id);
  const c = record || { code: '', title: '', type: 'lecture', contactHours: 3, requiredFeatures: [], roomLock: [], mode: 'physical' };
  open('courses', record, `
    <div class="field-grid">${field('cCode', 'Course code', input('cCode', 'code', c.code))}${idField(record)}</div>
    ${field('cTitle', 'Title', input('cTitle', 'title', c.title))}
    <div class="field-grid three">${field('cType', 'Type', select('cType', 'type', [['lecture', 'Lecture'], ['lab', 'Lab (one 3-hour block)']], c.type))}
      ${field('cHours', 'Weekly contact hours', number('cHours', 'contactHours', c.type === 'lab' ? 3 : c.contactHours, 1, 12))}
      ${field('cMode', 'Delivery', select('cMode', 'mode', [['physical', 'In a room'], ['online', 'Online']], c.mode))}</div>
    ${field('cCredits', 'Academic credit hours', number('cCredits', 'creditHours', c.creditHours ?? '', 0, 12), 'If left empty, uses contact hours for theory or one credit for a lab.')}
    <div class="field"><label>Equipment the room must have</label>${checks('features', featureList(c.requiredFeatures), c.requiredFeatures)}</div>
    ${field('cRooms', 'Only these rooms (optional)', `<select id="cRooms" name="roomLock" multiple size="5">${ds().rooms.map((r) => `<option value="${attr(r.id)}" ${(c.roomLock || []).includes(r.id) ? 'selected' : ''}>${esc(r.name)} · ${r.type}</option>`).join('')}</select>`, 'Leave empty to allow any suitable room. Ctrl-click to choose several.')}`,
  (data) => {
    const { id: key, name: code } = identify('courses', record, data, 'code');
    const type = data.get('type');
    const mode = data.get('mode') === 'online' ? 'online' : 'physical';
    const hours = type === 'lab' ? 3 : Math.max(1, Number(data.get('contactHours')) || 1);
    const credits = String(data.get('creditHours') ?? '').trim();
    const creditHours = credits === '' ? (type === 'lab' ? 1 : hours) : Number(credits);
    if (type === 'lecture' && creditHours === 3 && hours !== 3) throw new Error('Three-credit theory needs three weekly contact hours.');
    const features = data.getAll('features').map(String);
    return { id: key, code, title: String(data.get('title') || '').trim(), type, contactHours: hours, creditHours,
      requiredRoomType: type === 'lab' ? 'lab' : mode === 'online' ? 'none' : 'lecture', requiredFeatures: features,
      roomLock: data.getAll('roomLock').map(String), mode, labCategory: type === 'lab' ? (features.includes('electronics') ? 'electronics' : 'computing') : '' };
  }, (panel) => {
    const type = $('#cType', panel), hours = $('#cHours', panel);
    const sync = () => { hours.disabled = type.value === 'lab'; if (hours.disabled) hours.value = 3; };
    type.addEventListener('change', sync); sync();
  });
}

export function sectionForm(id) {
  const record = ds().sections.find((s) => s.id === id);
  const s = record || { label: '', program: '', semester: 1, strength: 50, targetDays: 4 };
  open('sections', record, `
    <div class="field-grid">${field('sLabel', 'Section label', input('sLabel', 'label', s.label))}${idField(record)}</div>
    <div class="field-grid">${field('sProgram', 'Program', input('sProgram', 'program', s.program))}${field('sSemester', 'Semester', number('sSemester', 'semester', s.semester, 0, 12))}</div>
    <div class="field-grid">${field('sStrength', 'Students', number('sStrength', 'strength', s.strength))}${field('sDays', 'Preferred teaching days', number('sDays', 'targetDays', s.targetDays || 4, 1, 7))}</div>`,
  (data) => {
    const { id: key, name: label } = identify('sections', record, data, 'label');
    const strength = Number(data.get('strength'));
    if (!Number.isInteger(strength) || strength < 1) throw new Error('Students must be a positive whole number.');
    return { id: key, label, program: String(data.get('program') || '').trim() || label.split(/[\s-]/)[0],
      semester: Number(data.get('semester')), strength, targetDays: Number(data.get('targetDays')) || 4 };
  });
}

export function allocationForm(id, copy = false) {
  const source = ds().assignments.find((a) => a.id === id);
  const record = copy ? null : source;
  const a = source || { courseId: ds().courses[0]?.id, teacherId: ds().teachers[0]?.id, sectionIds: [] };
  const byLabel = (list, key) => [...list].sort((x, y) => String(x[key]).localeCompare(String(y[key])));
  const grid = ds().timeGrid;
  open('assignments', record, `
    <div class="field-grid">${field('aCourse', 'Course', `<select id="aCourse" name="courseId">${options(byLabel(ds().courses, 'code'), a.courseId, (c) => c.id, (c) => `${c.code} — ${c.title || ''}`)}</select>`)}
      ${field('aTeacher', 'Teacher', `<select id="aTeacher" name="teacherId">${options(byLabel(ds().teachers, 'name'), a.teacherId)}</select>`)}</div>
    <div class="field"><label>Sections (choose several for a shared class)</label><div class="check-grid is-scroll">${byLabel(ds().sections, 'label').map((s) => `<label class="check"><input type="checkbox" name="sections" value="${attr(s.id)}" ${a.sectionIds.includes(s.id) && !copy ? 'checked' : ''} /> ${esc(s.label)} <small>${s.strength}</small></label>`).join('')}</div></div>
    <div class="field-grid">${field('aCount', 'Actual attendance (optional)', input('aCount', 'studentCount', a.studentCount, 'type="number" min="1" placeholder="sum of the sections"'))}
      ${field('aPattern', 'Weekly pattern (theory)', input('aPattern', 'blockPattern', (a.blockPattern || []).join('+'), 'placeholder="automatic, for example 2+1"'))}</div>
    ${field('aRooms', 'Only these rooms (optional)', `<select id="aRooms" name="roomLock" multiple size="4">${ds().rooms.map((r) => `<option value="${attr(r.id)}" ${(a.roomLock || []).includes(r.id) ? 'selected' : ''}>${esc(r.name)} · ${r.type} · ${r.capacity}</option>`).join('')}</select>`)}
    <div class="field-grid">${field('aDay', 'Fixed day (optional)', `<select id="aDay" name="pinDay"><option value="">Any</option>${options(grid.days, a.pinned?.day, (d) => d, (d) => d)}</select>`)}
      ${field('aSlot', 'Fixed start', `<select id="aSlot" name="pinSlot">${options(grid.slots, a.pinned?.slot, slotId, (s) => s.start)}</select>`)}</div>
    ${field('aNotes', 'Notes', `<textarea id="aNotes" name="notes">${esc(a.notes || '')}</textarea>`)}`,
  (data) => {
    const course = ds().courses.find((c) => c.id === data.get('courseId'));
    const sectionIds = data.getAll('sections').map(String);
    if (!course || !data.get('teacherId') || !sectionIds.length) throw new Error('Choose a course, a teacher and at least one section.');
    const taken = ds().assignments.find((x) => x.id !== record?.id && x.courseId === course.id && x.sectionIds.some((s) => sectionIds.includes(s)));
    if (taken) throw new Error(`${course.code} is already allocated to ${taken.sectionIds.filter((s) => sectionIds.includes(s)).map((s) => labelOf('sections', s)).join(', ')}.`);
    const studentCount = data.get('studentCount') ? Number(data.get('studentCount')) : null;
    if (studentCount !== null && (!Number.isInteger(studentCount) || studentCount < 1)) throw new Error('Attendance must be a positive whole number.');
    const roomLock = data.getAll('roomLock').map(String);
    if (!roomCandidatesFor(ds(), course, sectionIds, studentCount, roomLock).length) throw new Error('No eligible room can seat this class with the required equipment.');
    const text = String(data.get('blockPattern') || '').trim();
    let blockPattern = course.type === 'lab' ? [3] : text ? text.split('+').map((x) => Number(x.trim())) : [];
    // A pattern left over from another course is not carried across.
    if (course.type !== 'lab' && source && source.courseId !== course.id && text === (source.blockPattern || []).join('+')) blockPattern = [];
    if (blockPattern.length && (blockPattern.some((n) => !Number.isInteger(n) || n < 1) || blockPattern.reduce((x, y) => x + y, 0) !== Number(course.contactHours))) {
      throw new Error(`The pattern must add up to ${course.contactHours} contact hours, for example 2+1.`);
    }
    if (course.type === 'lecture' && course.creditHours === 3 && blockPattern.length && !['2+1', '1+2'].includes(blockPattern.join('+'))) {
      throw new Error('Three-credit theory needs a 2+1 or 1+2 session pattern.');
    }
    const key = record?.id || makeId('assignments', `${course.code}-${sectionIds.join('-')}`, ds().assignments.map((x) => x.id));
    return { id: key, offeringId: key, courseId: course.id, teacherId: data.get('teacherId'), sectionIds, studentCount, roomLock,
      kind: course.type, blockPattern, shared: sectionIds.length > 1, notes: String(data.get('notes') || '').trim(),
      pinned: data.get('pinDay') ? { day: data.get('pinDay'), slot: Number(data.get('pinSlot')) } : null };
  }, (panel) => {
    const hint = () => {
      const course = ds().courses.find((c) => c.id === $('#aCourse', panel).value);
      const pattern = $('#aPattern', panel);
      pattern.disabled = course?.type === 'lab';
      pattern.placeholder = course ? `automatic: ${patternFor(course).join('+')}` : '';
      const ids = $$('input[name="sections"]:checked', panel).map((x) => x.value);
      const seats = Number($('#aCount', panel).value) || null;
      const fits = !ids.length || !course || roomCandidatesFor(ds(), course, ids, seats, [...$('#aRooms', panel).selectedOptions].map((o) => o.value)).length;
      const box = $('#formError', panel);
      box.textContent = fits ? '' : 'No eligible room can seat this class with the required equipment.';
      box.classList.toggle('is-visible', !fits);
    };
    panel.querySelector('form').addEventListener('change', hint); hint();
  });
}

export const FORMS = { teachers: teacherForm, rooms: roomForm, courses: courseForm, sections: sectionForm, allocations: allocationForm, assignments: allocationForm };
