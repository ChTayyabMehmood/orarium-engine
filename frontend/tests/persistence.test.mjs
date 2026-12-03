/* Verify that rapid edits are flushed once when the page is hidden. */
import assert from 'node:assert/strict';

const handlers = [];
const writes = [];
globalThis.addEventListener = (event, handler) => {
  if (event === 'pagehide') handlers.push(handler);
};
globalThis.localStorage = { setItem: (key, value) => writes.push([key, JSON.parse(value)]) };

const { state, persist, STORAGE_KEY } = await import('../js/store.mjs');
state.dataset = { meta: { name: 'First' } };
persist();
state.dataset.meta.name = 'Latest';
persist();
assert.equal(handlers.length, 1);
handlers[0]();
assert.equal(writes.length, 1);
assert.equal(writes[0][0], STORAGE_KEY);
assert.equal(writes[0][1].dataset.meta.name, 'Latest');
handlers[0]();
await new Promise((resolve) => setTimeout(resolve, 150));
assert.equal(writes.length, 1);
console.log('Autosave flushes the latest work once on page exit.');
