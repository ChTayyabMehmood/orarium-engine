/* The weekly timetable grid, and the phone agenda. */
import { slotId } from '../model.mjs';
import { cellKey } from '../availability.mjs';
import { ds } from '../store.mjs';
import { esc, attr, icon } from '../ui.mjs';
import { courseCode, labelOf, when, where, startOf, endOf } from './common.mjs';

export const MODES = {
  section: { list: 'sections', label: 'Section', has: (s, id) => s.sectionIds.includes(id) },
  teacher: { list: 'teachers', label: 'Teacher', has: (s, id) => s.teacherId === id },
  room: { list: 'rooms', label: 'Room', has: (s, id) => s.roomId === id },
};

/* Side-by-side lanes for classes that overlap in an invalid timetable. */
function lanes(sessions) {
  const placed = new Map();
  const ends = [];
  [...sessions].sort((a, b) => a.startSlot - b.startSlot).forEach((s) => {
    let lane = ends.findIndex((end) => end <= s.startSlot);
    if (lane < 0) lane = ends.length;
    ends[lane] = s.startSlot + s.duration;
    placed.set(s.id, lane);
  });
  return { placed, count: Math.max(1, ends.length) };
}

function card(s, mode, flags, data) {
  const course = data.courses.find((c) => c.id === s.courseId) || {};
  const sections = s.sectionIds.map((id) => labelOf('sections', id, data)).join(', ');
  const meta = mode === 'section' ? [labelOf('teachers', s.teacherId, data), where(s, data)]
    : mode === 'teacher' ? [sections, where(s, data)] : [labelOf('teachers', s.teacherId, data), sections];
  const tone = course.type === 'lab' ? 'is-lab' : course.mode === 'online' ? 'is-online' : 'is-lecture';
  const state = [flags.broken ? 'has a problem' : '', flags.locked ? 'locked' : '', flags.selected ? 'selected' : ''].filter(Boolean).join(', ');
  const label = `${courseCode(s.courseId, data)} ${course.title || ''}, ${meta.join(', ')}, ${when(s, data)}${state ? `, ${state}` : ''}`;
  return { tone: `${tone} ${flags.broken ? 'is-broken' : ''} ${flags.locked ? 'is-locked' : ''} ${flags.selected ? 'is-selected' : ''} ${flags.moved ? 'is-moved' : ''}`,
    label, html: `<b>${flags.locked ? icon('lock-simple') : ''}${flags.broken ? icon('warning') : ''}${esc(courseCode(s.courseId, data))}</b>
      ${s.duration > 1 ? `<span class="class-title">${esc(course.title || '')}</span>` : ''}
      <span>${esc(meta[0])}</span><span class="class-room">${esc(meta[1])}</span>` };
}

/* `targets` (while moving a class) maps "day|start" to {ok, reason}. */
export function weekGrid({ sessions, mode, locked = new Set(), broken = new Set(), selected = new Set(), moved = new Set(), targets = null, readonly = false, dataset = null }) {
  const data = dataset || ds();
  const grid = data.timeGrid;
  const slots = grid.slots;
  const columns = grid.days.map((day) => ({ day, ...lanes(sessions.filter((s) => s.day === day)) }));
  let column = 2;
  columns.forEach((c) => { c.at = column; column += c.count; });
  const row = (slot) => slots.findIndex((x) => slotId(x) === Number(slot)) + 2;
  const background = columns.flatMap((c) => slots.map((slot, i) => {
    const id = slotId(slot);
    const closed = (grid.blocked || []).find((w) => w.day === c.day && w.slots.includes(id));
    const style = `grid-column:${c.at} / span ${c.count};grid-row:${i + 2}`;
    const target = targets?.get(cellKey(c.day, id));
    if (target) {
      return `<button type="button" class="week-target ${target.ok ? 'is-ok' : 'is-no'}" style="${style}" data-target="${attr(cellKey(c.day, id))}" aria-disabled="${!target.ok}" aria-label="${attr(`${target.ok ? 'Move to' : 'Not possible:'} ${c.day} ${slot.start}${target.ok ? '' : `. ${target.reason}`}`)}" title="${attr(target.ok ? `Move to ${c.day} ${slot.start}` : target.reason)}"></button>`;
    }
    return `<div class="week-cell ${closed ? 'is-closed' : ''}" style="${style}">${closed ? `<span>${esc(closed.reason || 'Closed')}</span>` : ''}</div>`;
  })).join('');
  const cards = columns.flatMap((c) => sessions.filter((s) => s.day === c.day && row(s.startSlot) > 1).map((s) => {
    const view = card(s, mode, { locked: locked.has(s.id), broken: broken.has(s.id), selected: selected.has(s.id), moved: moved.has(s.id) }, data);
    const style = `grid-column:${c.at + c.placed.get(s.id)} / span ${c.count > 1 ? 1 : c.count};grid-row:${row(s.startSlot)} / span ${s.duration}`;
    return readonly || targets
      ? `<div class="class-card ${view.tone}" style="${style}" aria-label="${attr(view.label)}" title="${attr(view.label)}">${view.html}</div>`
      : `<button type="button" class="class-card ${view.tone}" style="${style}" data-session="${attr(s.id)}" aria-label="${attr(view.label)}" aria-pressed="${selected.has(s.id)}" title="${attr(view.label)}">${view.html}</button>`;
  })).join('');
  const tracks = columns.map((c) => `repeat(${c.count}, minmax(${Math.round(118 / c.count)}px, ${1 / c.count}fr))`).join(' ');
  return `<div class="week-shell ${targets ? 'is-moving' : ''}"><div class="week-grid" style="grid-template-columns:66px ${tracks};grid-template-rows:38px repeat(${slots.length}, minmax(60px, auto))">
    <div class="week-corner"></div>
    ${columns.map((c) => `<button type="button" class="week-day" style="grid-column:${c.at} / span ${c.count};grid-row:1" data-day-select="${attr(c.day)}" ${readonly || targets ? 'disabled' : ''} title="Select all classes on ${attr(c.day)}">${esc(c.day)}</button>`).join('')}
    ${slots.map((slot, i) => `<div class="week-time" style="grid-column:1;grid-row:${i + 2}">${esc(slot.start)}</div>`).join('')}
    ${background}${cards}
  </div></div>`;
}

export function agenda(sessions, mode, dataset = null) {
  const data = dataset || ds();
  return `<div class="agenda">${data.timeGrid.days.map((day) => {
    const items = sessions.filter((s) => s.day === day).sort((a, b) => a.startSlot - b.startSlot);
    return `<section><h3>${esc(day)}</h3>${items.length ? items.map((s) => `<article><time>${esc(startOf(s.startSlot, data))}<small>${esc(endOf(s.startSlot + s.duration - 1, data))}</small></time><div><b>${esc(courseCode(s.courseId, data))}</b><span>${esc(mode === 'teacher' ? s.sectionIds.map((id) => labelOf('sections', id, data)).join(', ') : labelOf('teachers', s.teacherId, data))} · ${esc(where(s, data))}</span></div></article>`).join('') : '<p class="muted">No classes</p>'}</section>`;
  }).join('')}</div>`;
}
