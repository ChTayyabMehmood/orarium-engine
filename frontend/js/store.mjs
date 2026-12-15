/* Working data, saved in the browser, with undo. */
import { normalizeDataset, normalizeSchedule, reconcile } from './model.mjs';
import { api } from './api.mjs';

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
  workspaceAvailable: false,
  workspaceRevision: null,
  workspaceUpdatedAt: null,
  workspaceConflict: null,
  localSavedAt: null,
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
      dataset: state.dataset, schedule: state.schedule, settings: state.settings,
      savedAt: state.localSavedAt || state.dataset.meta?.updatedAt || new Date().toISOString(),
      source: state.source,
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
  state.source = 'local';
  state.localSavedAt = state.dataset.meta.updatedAt;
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

export function workspaceSnapshot() {
  return structuredClone({ dataset: state.dataset, schedule: state.schedule });
}

/* Persist the current working copy to the revisioned server workspace. A
 * successful response advances the compare-and-swap revision; a conflict is
 * deliberately not retried because retrying would turn a stale browser into a
 * lost-update writer. */
export async function saveWorkspace(historyName = null) {
  if (!state.workspaceAvailable || state.workspaceRevision === null) return null;
  const body = {
    expectedRevision: state.workspaceRevision,
    snapshot: workspaceSnapshot(),
    ...(historyName ? { historyName } : {}),
  };
  const result = await api('/api/workspace', body, { timeoutMs: 30000 });
  state.workspaceRevision = Number(result.revision);
  state.workspaceUpdatedAt = result.updated || null;
  state.workspaceConflict = null;
  return result;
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
async function latestWorkspace() {
  try {
    const value = await api('/api/workspace', undefined, { timeoutMs: 10000 });
    return { available: true, value };
  } catch {
    return { available: false, value: null };
  }
}

async function latestSavedVersion() {
  try {
    const listing = await api('/api/versions', undefined, { timeoutMs: 10000 });
    const newest = listing?.versions?.[0];
    if (!newest) return null;
    const value = await api(`/api/versions/${newest.id}`, undefined, { timeoutMs: 10000 });
    return value?.dataset ? value : null;
  } catch {
    return null;
  }
}

async function latestSettings() {
  try {
    return await api('/api/settings', undefined, { timeoutMs: 10000 });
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
  const localSaved = saved;
  const [workspace, remoteSettings] = await Promise.all([
    latestWorkspace(),
    latestSettings(),
  ]);
  state.workspaceAvailable = workspace.available;
  const remote = workspace.value;
  state.workspaceRevision = workspace.available ? Number(remote?.revision || 0) : null;
  state.workspaceUpdatedAt = remote?.updated || null;
  const remoteSnapshot = remote?.snapshot;
  const localIsSeed = localSaved?.source === 'seed';
  const localTime = Date.parse(localSaved?.savedAt || localSaved?.dataset?.meta?.updatedAt || '') || 0;
  const remoteTime = Date.parse(remote?.updated || remoteSnapshot?.dataset?.meta?.updatedAt || '') || 0;
  const remoteWins = remoteSnapshot?.dataset
    && (!localSaved?.dataset || localIsSeed || remoteTime >= localTime);
  state.source = 'local';
  if (remoteWins) {
    saved = { ...remoteSnapshot, savedAt: remote?.updated || remoteSnapshot.dataset.meta?.updatedAt };
    state.source = 'recovered';
  } else if (!saved?.dataset) {
    // There is no dependency between the saved-version lookup and the seed
    // files. Fetch both while the database request is in flight rather than
    // making a new coordinator wait through each cold Neon request in turn.
    const [savedVersion, demo] = await Promise.all([
      latestSavedVersion(),
      demoWork(),
    ]);
    saved = savedVersion || demo;
    state.source = savedVersion ? 'recovered' : 'seed';
  }
  if (!saved?.dataset) {
    saved = await demoWork();
    state.source = 'seed';
  }
  state.dataset = normalizeDataset(saved.dataset);
  state.schedule = normalizeSchedule(saved.schedule);
  state.settings = normalizeSettings(saved.settings);
  state.localSavedAt = saved.savedAt || state.dataset.meta?.updatedAt || null;
  // The server's saved solver selection survives browser storage clears and
  // restarts; when it is reachable it is authoritative for the engine mode.
  if (remoteSettings && typeof remoteSettings.cpsatEnabled === 'boolean') {
    state.settings = normalizeSettings({ ...state.settings, ...solverSettingsFrom(remoteSettings) });
  }
  persist();
  // A browser copy that was edited while the server was unavailable may be
  // newer than the server workspace. Send it with the revision read above;
  // another device winning the race produces a visible conflict instead of a
  // silent overwrite.
  if (workspace.available && remoteSnapshot?.dataset && !remoteWins && remoteTime < localTime) {
    try {
      await saveWorkspace(`Auto · ${state.dataset.meta.term || state.dataset.meta.name || 'Timetable'}`);
    } catch (error) {
      if (error.status === 'workspace_conflict') {
        state.workspaceConflict = error.details;
        globalThis.dispatchEvent?.(new CustomEvent('orarium:workspace-conflict', { detail: error.details }));
      }
    }
  }
  return state;
}
