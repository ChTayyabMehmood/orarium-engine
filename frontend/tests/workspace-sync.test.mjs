/* Revisioned hosted-workspace writes never overwrite a newer device copy. */
import assert from 'node:assert/strict';

const calls = [];
let response = { ok: true, status: 200, json: async () => ({ revision: 2, updated: '2026-12-15T12:00:00Z' }) };
globalThis.fetch = async (path, options) => {
  calls.push({ path, options });
  return response;
};
globalThis.localStorage = { setItem() {}, getItem: () => null };
globalThis.addEventListener = () => {};

const { state, saveWorkspace } = await import('../js/store.mjs?workspace-sync');
state.dataset = { meta: { term: 'Fall' }, assignments: [] };
state.schedule = null;
state.workspaceAvailable = true;
state.workspaceRevision = 1;

await saveWorkspace('Auto · Fall');
const sent = JSON.parse(calls[0].options.body);
assert.equal(calls[0].path, '/api/workspace');
assert.equal(sent.expectedRevision, 1);
assert.equal(sent.historyName, 'Auto · Fall');
assert.equal(state.workspaceRevision, 2);

response = {
  ok: false,
  status: 409,
  json: async () => ({
    error: 'The working timetable changed on another device.',
    status: 'workspace_conflict',
    revision: 3,
  }),
};
await assert.rejects(() => saveWorkspace(), (error) => {
  assert.equal(error.status, 'workspace_conflict');
  assert.equal(error.details.revision, 3);
  return true;
});
assert.equal(state.workspaceRevision, 2);
console.log('Revisioned workspace writes reject stale updates.');
