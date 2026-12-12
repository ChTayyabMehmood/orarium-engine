/* Shared pieces used by several pages. */
import { slotId, validateDataset } from '../model.mjs';
import { ds, state, timetable } from '../store.mjs';
import { timetableStatus } from '../engine.mjs';
import { STATUS_LABELS } from '../api.mjs';
import { esc, attr, icon, plural } from '../ui.mjs';

export const labelOf = (kind, id, data = null) => {
  const item = (data || ds())[kind].find((x) => x.id === id);
  return item?.label || item?.name || item?.code || id;
};
export const courseCode = (id, data = null) => (data || ds()).courses.find((c) => c.id === id)?.code || id;
export const startOf = (slot, data = null) => (data || ds()).timeGrid.slots.find((s) => slotId(s) === Number(slot))?.start || slot;
export const endOf = (slot, data = null) => (data || ds()).timeGrid.slots.find((s) => slotId(s) === Number(slot))?.end || slot;
export const when = (s, data = null) => (s?.day ? `${s.day} ${startOf(s.startSlot, data)}–${endOf(s.startSlot + s.duration - 1, data)}` : 'not placed');
export const where = (s, data = null) => (s?.roomId ? labelOf('rooms', s.roomId, data) : 'Online');
export const classTitle = (s, data = null) => `${courseCode(s.courseId, data)} · ${s.sectionIds.map((id) => labelOf('sections', id, data)).join(', ')}`;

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

/* Evidence for every teaching block a partial draft could not place. The
 * backend returns proven facts, suspected bottlenecks and suggested actions;
 * this view keeps them inspectable instead of showing only a generic missing
 * class finding. */
export function diagnosticList(items, limit = null, actionFor = null) {
  const shown = limit ? items.slice(0, limit) : items;
  return shown.map((u) => {
    const title = `${u.course || readable(u.offering)}${u.sections?.length ? ` · ${u.sections.join(', ')}` : ''}`;
    const rooms = u.rooms_eligible?.length
      ? u.rooms_eligible.map((id) => labelOf('rooms', id)).join(', ')
      : 'No eligible room';
    const lines = (list, tone) => (list || []).length
      ? `<ul class="plain">${list.map((line) => `<li class="${tone}">${esc(readable(line))}</li>`).join('')}</ul>` : '';
    return `<details class="quality draft-block">
      <summary><b>${esc(title)}</b><span>Block ${esc(String(Number(u.block) + 1))} · ${esc(String(u.duration))} h · ${esc(u.teacher_name || u.teacher || '')} · ${esc(String(u.domain_size ?? 0))} possible placement${u.domain_size === 1 ? '' : 's'}</span></summary>
      <dl class="draft-facts">
        ${u.course_title ? `<dt>Course</dt><dd>${esc(u.course_title)}</dd>` : ''}
        <dt>Required</dt><dd>${esc(String(u.duration))} consecutive period${u.duration === 1 ? '' : 's'}${u.contact_hours != null ? ` of ${esc(String(u.contact_hours))} weekly hours` : ''}</dd>
        <dt>Groups</dt><dd>${esc((u.sections || []).join(', ') || '—')}</dd>
        <dt>Teacher</dt><dd>${esc(u.teacher_name || u.teacher || '—')}</dd>
        <dt>Usable days</dt><dd>${esc((u.days_available || []).join(', ') || 'none')}</dd>
        <dt>Eligible rooms</dt><dd>${esc(rooms)}</dd>
      </dl>
      ${lines(u.proven, 'text-bad')}
      ${lines(u.suspected, 'muted')}
      ${(u.actions || []).length ? `<p class="muted"><b>What can help:</b> ${esc(u.actions.map(readable).join(' '))}</p>` : ''}
      ${actionFor ? `<div class="toolbar">${actionFor(u)}</div>` : ''}
    </details>`;
  }).join('');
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
