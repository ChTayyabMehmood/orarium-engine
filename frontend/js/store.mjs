/* Working data, saved in the browser, with undo. */
import { normalizeDataset, normalizeSchedule, reconcile } from './model.mjs';

export const STORAGE_KEY = 'orarium.studio.v1';
const UNDO_LIMIT = 30;

export const DEFAULT_SETTINGS = { speed: 'first', quickSec: 30, thoroughSec: 120, seed: 42 };

export const state = {
  dataset: null,
  schedule: null,
  settings: { ...DEFAULT_SETTINGS },
  check: null,
  source: 'seed',
};

export const ds = () => state.dataset;
export const timetable = () => reconcile(state.dataset, state.schedule);

const history = [];
const listeners = new Set();
export const onChange = (listener) => listeners.add(listener);
const changed = () => listeners.forEach((listener) => listener());

let persistTimer = null;
function flushPersist() {
  clearTimeout(persistTimer);
  persistTimer = null;
  if (!state.dataset) return;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      dataset: state.dataset, schedule: state.schedule, settings: state.settings, savedAt: new Date().toISOString(),
    }));
  } catch (error) {
    console.error('Could not save in this browser', error);
    globalThis.dispatchEvent?.(new CustomEvent('orarium:storage-failed'));
  }
}

// Register once: a new pagehide listener per edit accumulates for the entire
// session and repeats the expensive serialization when leaving the page.
globalThis.addEventListener?.('pagehide', () => {
  if (persistTimer !== null) flushPersist();
});

export function persist() {
  if (!state.dataset) return;
  clearTimeout(persistTimer);
  persistTimer = setTimeout(flushPersist, 120);
}

const snapshot = () => JSON.stringify({ dataset: state.dataset, schedule: state.schedule });

/* Every change the user makes goes through here, so it can be undone. A
 * mutator that throws leaves nothing changed. */
export function commit(label, mutate) {
  const before = snapshot();
  try {
    mutate();
  } catch (error) {
    Object.assign(state, JSON.parse(before));
    throw error;
  }
  if (snapshot() === before) return false;
  history.push({ label, before });
  if (history.length > UNDO_LIMIT) history.shift();
  state.dataset.meta.updatedAt = new Date().toISOString();
  persist();
  changed();
  return true;
}

export const undoLabel = () => history.at(-1)?.label || null;

export function undo() {
  const entry = history.pop();
  if (!entry) return null;
  Object.assign(state, JSON.parse(entry.before));
  persist();
  changed();
  return entry.label;
}

export function updateSettings(patch) {
  state.settings = { ...state.settings, ...patch };
  persist();
}

export function replaceWork(dataset, schedule = null, label = 'Replace data') {
  commit(label, () => {
    state.dataset = normalizeDataset(dataset);
    state.schedule = schedule ? normalizeSchedule(schedule) : null;
  });
}

export function upsert(kind, entity) {
  commit(`Save ${entity.name || entity.label || entity.code || entity.id}`, () => {
    const list = state.dataset[kind];
    const index = list.findIndex((x) => x.id === entity.id);
    if (index >= 0) list[index] = { ...list[index], ...entity };
    else list.push(entity);
  });
}

/* Removing a record also removes the allocations that cannot exist without it. */
export function removeEntities(kind, ids) {
  const gone = new Set(ids);
  if (kind === 'rooms') {
    // Deleting the last allowed room would silently turn a hard restriction
    // into "any room". Leave the room in place until the operator resolves it.
    const dependent = [...state.dataset.courses, ...state.dataset.assignments]
      .filter((item) => Array.isArray(item.roomLock) && item.roomLock.length
        && item.roomLock.every((id) => gone.has(id)));
    if (dependent.length) {
      const names = dependent.slice(0, 3).map((item) => item.code || item.name || item.id).join(', ');
      throw new Error(`This is the last allowed room for ${names}${dependent.length > 3 ? ' and others' : ''}. `
        + 'Change or clear that room restriction before deleting it.');
    }
  }
  commit(`Delete ${gone.size} ${kind}`, () => {
    const data = state.dataset;
    data[kind] = data[kind].filter((x) => !gone.has(x.id));
    if (kind === 'courses') data.assignments = data.assignments.filter((a) => !gone.has(a.courseId));
    if (kind === 'teachers') data.assignments = data.assignments.filter((a) => !gone.has(a.teacherId));
    if (kind === 'sections') {
      data.assignments = data.assignments
        .map((a) => ({ ...a, sectionIds: a.sectionIds.filter((s) => !gone.has(s)) }))
        .filter((a) => a.sectionIds.length)
        .map((a) => ({ ...a, shared: a.sectionIds.length > 1 }));
    }
    if (kind === 'rooms') {
      data.assignments.forEach((a) => { if (a.roomLock) a.roomLock = a.roomLock.filter((id) => !gone.has(id)); });
      data.courses.forEach((c) => { if (c.roomLock) c.roomLock = c.roomLock.filter((id) => !gone.has(id)); });
    }
  });
}

/* The newest server-side snapshot, used when this browser has no saved work. */
async function latestSavedVersion() {
  try {
    const listing = await fetch('/api/versions', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null));
    const newest = listing?.versions?.[0];
    if (!newest) return null;
    const value = await fetch(`/api/versions/${newest.id}`, { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null));
    return value?.dataset ? value : null;
  } catch {
    return null;
  }
}

export async function demoWork() {
  const read = (path) => fetch(path, { cache: 'no-store' }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(`${path}: HTTP ${r.status}`))));
  const [dataset, schedule] = await Promise.all([read('data/seed.json'), read('data/seed-schedule.json').catch(() => null)]);
  return { dataset, schedule };
}

export async function loadState() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null'); } catch { saved = null; }
  state.source = 'local';
  if (!saved?.dataset) {
    saved = await latestSavedVersion();
    state.source = 'recovered';
  }
  if (!saved?.dataset) {
    saved = await demoWork();
    state.source = 'seed';
  }
  state.dataset = normalizeDataset(saved.dataset);
  state.schedule = normalizeSchedule(saved.schedule);
  const { speed, quickSec, thoroughSec, seed } = { ...DEFAULT_SETTINGS, ...(saved.settings || {}) };
  state.settings = { speed, quickSec, thoroughSec, seed };
  persist();
  return state;
}
