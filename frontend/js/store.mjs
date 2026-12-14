/* Working data, saved in the browser, with undo. */
import { normalizeDataset, normalizeSchedule, reconcile } from './model.mjs';

export const STORAGE_KEY = 'orarium.studio.v1';
const UNDO_LIMIT = 30;

export const DEFAULT_SETTINGS = {
  speed: 'first', quickSec: 30, thoroughSec: 120, seed: 42,
  cpsatEnabled: true, customEnabled: true, mode: 'hybrid',
  profile: 'local', workers: 0, timeBudgetSec: 120,
};

export const SOLVER_MODES = {
  hybrid: { key: 'hybrid', label: 'Hybrid (CP-SAT + Orarium custom engine)' },
  cpsat: { key: 'cpsat', label: 'CP-SAT only' },
  custom: { key: 'custom', label: 'Orarium custom engine only' },
};

/* ON/ON -> Hybrid, ON/OFF -> CP-SAT only, OFF/ON -> Custom only, OFF/OFF -> invalid. */
export function solverMode(settings = state.settings) {
  const cpsat = settings.cpsatEnabled !== false;
  const custom = settings.customEnabled !== false;
  if (cpsat && custom) return 'hybrid';
  if (cpsat) return 'cpsat';
  if (custom) return 'custom';
  return null;
}

/* Merge saved/remote values with defaults while accepting legacy mode-only saves. */
export function normalizeSettings(raw) {
  const source = raw && typeof raw === 'object' ? raw : {};
  const merged = { ...DEFAULT_SETTINGS, ...source };
  if (source.cpsatEnabled === undefined && source.customEnabled === undefined
      && typeof source.mode === 'string' && SOLVER_MODES[source.mode]) {
    merged.cpsatEnabled = ['hybrid', 'cpsat'].includes(source.mode);
    merged.customEnabled = ['hybrid', 'custom'].includes(source.mode);
  }
  merged.mode = solverMode(merged); // null means an invalid "both off" selection
  return merged;
}

export const SOLVER_SETTING_KEYS = ['cpsatEnabled', 'customEnabled', 'mode', 'profile', 'workers', 'timeBudgetSec', 'seed'];
export const solverSettingsFrom = (value) => Object.fromEntries(
  SOLVER_SETTING_KEYS.filter((key) => value?.[key] !== undefined).map((key) => [key, value[key]]));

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
  const next = normalizeSettings({ ...state.settings, ...patch });
  if (!('cpsatEnabled' in patch) && !('customEnabled' in patch) && patch.mode) {
    next.cpsatEnabled = ['hybrid', 'cpsat'].includes(patch.mode);
    next.customEnabled = ['hybrid', 'custom'].includes(patch.mode);
  }
  state.settings = next;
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
  state.settings = normalizeSettings(saved.settings);
  // The server's saved solver selection survives browser storage clears and
  // restarts; when it is reachable it is authoritative for the engine mode.
  try {
    const remote = await fetch('/api/settings', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null));
    if (remote && typeof remote.cpsatEnabled === 'boolean') {
      state.settings = normalizeSettings({ ...state.settings, ...solverSettingsFrom(remote) });
    }
  } catch {
    // Offline or browser-only use: keep the locally saved settings.
  }
  persist();
  return state;
}
