/* Strict, copy-on-write timetable operations. Nothing here changes saved state. */
import { compileEngineProblem, normalizeScheduleResponse } from './store.mjs';
import { api, ApiError } from './api.mjs';

export const blockKey = (s) => [s.offeringId || s.assignmentId, Number(s.blockIndex)];
export const keyText = (s) => JSON.stringify(blockKey(s));

export const toPlacement = (s) => ({
  offering_id: s.offeringId || s.assignmentId, block_index: Number(s.blockIndex), day: s.day,
  start_slot: Number(s.startSlot), slots: s.slots.map(Number), room_id: s.roomId || null, duration: Number(s.duration),
});

export const samePlacement = (a, b) => a.day === b.day && Number(a.startSlot) === Number(b.startSlot)
  && (a.roomId || null) === (b.roomId || null) && Number(a.duration) === Number(b.duration);

export const lockedSessions = (schedule) => {
  const ids = new Set(schedule?.lockedSessions || []);
  return (schedule?.sessions || []).filter((s) => ids.has(s.id));
};

/* Accept a candidate only if it is complete, valid and leaves every protected
 * block exactly where it was. Session IDs of existing blocks are retained. */
export function acceptCandidate(original, updated, protectedSessions) {
  const reject = (message) => { throw new ApiError(`${message} The original timetable was kept.`, 'incomplete_result'); };
  if (updated.violations.length || updated.unassigned.length) reject('The proposed timetable failed validation.');
  const next = new Map(updated.sessions.map((s) => [keyText(s), s]));
  if (next.size !== updated.sessions.length) reject('The proposed timetable repeats a session.');
  for (const old of protectedSessions) {
    const found = next.get(keyText(old));
    if (!found || !samePlacement(old, found)) reject('A locked or unselected session changed.');
  }
  for (const old of original?.sessions || []) {
    const found = next.get(keyText(old));
    if (found) found.id = old.id;
  }
  updated.lockedSessions = lockedSessions(original).filter((s) => next.has(keyText(s))).map((s) => s.id);
  return updated;
}

export function changedSessions(original, updated) {
  const old = new Map((original?.sessions || []).map((s) => [keyText(s), s]));
  return updated.sessions.filter((s) => old.has(keyText(s)) && !samePlacement(old.get(keyText(s)), s))
    .map((s) => ({ before: old.get(keyText(s)), after: s }));
}

/* Re-place only `selected` blocks; everything else, and every lock, stays. */
export async function requestRegeneration({ dataset, original, selected, locked, settings }) {
  const problem = compileEngineProblem(dataset);
  const seconds = Number(settings.timeLimitSec) || 30;
  const data = await api('/api/regenerate', {
    schema: 'orarium.regenerate.request.v1', problem,
    schedule: { problem_id: problem.problem_id, placements: original.sessions.map(toPlacement) },
    selected: selected.map(blockKey), locked: locked.map(blockKey),
    options: { timeLimitSec: seconds, seed: Number(settings.seed ?? 42) },
  }, { timeoutMs: seconds * 1000 + 15000 });
  const lockedKeys = new Set(locked.map(keyText));
  const movable = new Set(selected.map(keyText).filter((k) => !lockedKeys.has(k)));
  const updated = normalizeScheduleResponse(data, dataset, 'api');
  const keep = new Set(locked.map(keyText));
  acceptCandidate({ ...original, lockedSessions: original.sessions.filter((s) => keep.has(keyText(s))).map((s) => s.id) },
    updated, original.sessions.filter((s) => !movable.has(keyText(s))));
  return { updated, report: data.report };
}
