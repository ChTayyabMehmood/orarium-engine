/* Shared pieces used by several pages. */
import { slotId, validateDataset } from '../model.mjs';
import { ds, state, timetable } from '../store.mjs';
import { timetableStatus } from '../engine.mjs';
import { STATUS_LABELS } from '../api.mjs';
import { esc, attr, icon, plural } from '../ui.mjs';

export const labelOf = (kind, id) => {
  const item = ds()[kind].find((x) => x.id === id);
  return item?.label || item?.name || item?.code || id;
};
export const courseCode = (id) => ds().courses.find((c) => c.id === id)?.code || id;
export const startOf = (slot) => ds().timeGrid.slots.find((s) => slotId(s) === Number(slot))?.start || slot;
export const endOf = (slot) => ds().timeGrid.slots.find((s) => slotId(s) === Number(slot))?.end || slot;
export const when = (s) => (s?.day ? `${s.day} ${startOf(s.startSlot)}–${endOf(s.startSlot + s.duration - 1)}` : 'not placed');
export const where = (s) => (s?.roomId ? labelOf('rooms', s.roomId) : 'Online');
export const classTitle = (s) => `${courseCode(s.courseId)} · ${s.sectionIds.map((id) => labelOf('sections', id)).join(', ')}`;

/* Engine messages name allocations by ID; show course and sections instead. */
export function readable(message) {
  return ds().assignments.reduce((text, a) => (text.includes(a.id)
    ? text.replace(new RegExp(`${a.id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\w-])`, 'g'),
      `${courseCode(a.courseId)} (${a.sectionIds.map((id) => labelOf('sections', id)).join(', ')})`)
    : text), String(message));
}

export const failureText = (error) => readable(`${STATUS_LABELS[error.status] ? `${STATUS_LABELS[error.status]}: ` : ''}${error.message}`);

export const AREA_LINKS = {
  teachers: '#/data/teachers', rooms: '#/data/rooms', courses: '#/data/courses', sections: '#/data/sections',
  allocations: '#/data/allocations', settings: '#/settings',
};

export function issueList(items, limit = 12) {
  return `<ul class="issues">${items.slice(0, limit).map((x) => `<li class="issue is-${x.level || 'error'}">${icon(x.level === 'warn' ? 'warning' : 'warning-circle')}<div><b>${esc(x.title)}</b>${x.detail ? `<span>${esc(x.detail)}</span>` : ''}</div>${x.href ? `<a class="btn btn-ghost btn-sm" href="${attr(x.href)}">${esc(x.action || 'Fix')}</a>` : ''}</li>`).join('')}</ul>${items.length > limit ? `<p class="muted">…and ${items.length - limit} more.</p>` : ''}`;
}

export function dataIssues() {
  const { errors, warnings } = validateDataset(ds());
  const map = (level) => (e) => ({ level, title: e.message, detail: e.detail ? readable(e.detail) : '', href: AREA_LINKS[e.area] });
  return { errors: errors.map(map('error')), warnings: warnings.map(map('warn')) };
}

export const STATUS = {
  none: ['No timetable yet', 'muted'], checking: ['Checking…', 'muted'], unavailable: ['Cannot check: server unavailable', 'warn'],
  problems: ['Has problems', 'bad'], draft: ['Valid draft', 'info'], published: ['Published', 'good'], changed: ['Changed since publishing', 'warn'],
};

export function statusChip() {
  const status = timetableStatus();
  const count = status === 'problems' ? state.check.count : 0;
  const [label, tone] = STATUS[status];
  return `<span class="chip is-${tone}" data-status="${status}">${esc(count ? plural(count, 'problem') : label)}</span>`;
}

export const placedSummary = () => {
  const { sessions, missing } = timetable();
  return missing.length ? `${sessions.length} classes placed · ${missing.length} not placed` : `${sessions.length} classes placed`;
};
