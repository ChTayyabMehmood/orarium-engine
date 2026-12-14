/* Executable checks for the scheduling-engine settings: toggle mapping,
 * server sync, persistence and the controls sent with every solve.
 * Run with: node frontend/tests/solver-settings.test.mjs */

import assert from 'node:assert/strict';

globalThis.localStorage ||= { setItem() {}, getItem: () => null };

const { state, solverMode, normalizeSettings, solverSettingsFrom, SOLVER_MODES, DEFAULT_SETTINGS, updateSettings } =
  await import('../js/store.mjs');
const { engineControls } = await import('../js/engine.mjs');

const tests = [];
const test = (name, fn) => tests.push({ name, fn });

test('the two engine toggles map onto the three modes and an invalid state', () => {
  assert.equal(solverMode({ cpsatEnabled: true, customEnabled: true }), 'hybrid');
  assert.equal(solverMode({ cpsatEnabled: true, customEnabled: false }), 'cpsat');
  assert.equal(solverMode({ cpsatEnabled: false, customEnabled: true }), 'custom');
  assert.equal(solverMode({ cpsatEnabled: false, customEnabled: false }), null);
  assert.deepEqual(Object.keys(SOLVER_MODES).sort(), ['cpsat', 'custom', 'hybrid']);
});

test('older saved settings keep the hybrid default and legacy mode names convert', () => {
  const legacy = normalizeSettings({ speed: 'quick', quickSec: 10 });
  assert.equal(legacy.mode, 'hybrid');
  assert.equal(legacy.cpsatEnabled, true);
  assert.equal(legacy.customEnabled, true);
  assert.equal(normalizeSettings({ mode: 'cpsat' }).cpsatEnabled, true);
  assert.equal(normalizeSettings({ mode: 'cpsat' }).customEnabled, false);
  assert.equal(normalizeSettings({ mode: 'custom' }).cpsatEnabled, false);
  assert.equal(normalizeSettings({ mode: 'custom' }).customEnabled, true);
});

test('an invalid "both off" selection is reported as invalid, never as hybrid', () => {
  const invalid = normalizeSettings({ cpsatEnabled: false, customEnabled: false, mode: 'hybrid' });
  assert.equal(invalid.mode, null);
});

test('updateSettings derives the mode and keeps only known solver keys', () => {
  updateSettings({ cpsatEnabled: true, customEnabled: false });
  assert.equal(state.settings.mode, 'cpsat');
  const patch = solverSettingsFrom({ ...DEFAULT_SETTINGS, cpsatEnabled: false, customEnabled: true, junk: 1 });
  assert.ok(!('junk' in patch));
  assert.ok(!('speed' in patch));
  updateSettings({ cpsatEnabled: true, customEnabled: true });
  assert.equal(state.settings.mode, 'hybrid');
});

test('the saved server selection survives a reload and the mode travels with a solve', async () => {
  const before = { ...state.settings };
  const fs = await import('node:fs');
  const path = await import('node:path');
  const { fileURLToPath } = await import('node:url');
  const here = path.dirname(fileURLToPath(import.meta.url));
  const seedData = JSON.parse(fs.readFileSync(path.join(here, '..', 'data', 'seed.json'), 'utf8'));
  const storage = {
    getItem: (key) => (key === 'orarium.studio.v1'
      ? JSON.stringify({ dataset: seedData, schedule: null, settings: {} }) : null),
    setItem() {},
  };
  globalThis.localStorage = storage;
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (path) => {
    if (String(path).includes('/api/settings')) {
      return { ok: true, json: async () => ({ cpsatEnabled: false, customEnabled: true, mode: 'custom', profile: 'cloud', workers: 1, timeBudgetSec: 60 }) };
    }
    throw new Error('unexpected');
  };
  try {
    const { loadState } = await import('../js/store.mjs');
    await loadState();
    assert.equal(state.settings.mode, 'custom');
    assert.equal(state.settings.profile, 'cloud');
    const controls = engineControls();
    assert.equal(controls.mode, 'custom');
    assert.equal(controls.profile, 'cloud');
    assert.equal(controls.workers, 1);
  } finally {
    globalThis.fetch = originalFetch;
    updateSettings(before);
  }
});

for (const { name, fn } of tests) {
  await fn();
  console.log(`  ✓ ${name}`);
}
console.log(`${tests.length} solver-settings checks passed`);
