/* Cloud session plumbing: CSRF header and the 401 event that re-opens login.
 * Run with: node frontend/tests/cloud-session.test.mjs */

import assert from 'node:assert/strict';

const calls = [];
const events = [];
globalThis.dispatchEvent = (event) => { events.push(event); return true; };
globalThis.fetch = async (path, options) => {
  calls.push({ path, headers: options.headers });
  if (String(path) === '/api/versions') {
    return { ok: false, status: 401, statusText: 'Unauthorized', json: async () => ({ error: 'Sign in to continue.', status: 'unauthorised' }) };
  }
  return { ok: true, status: 200, statusText: 'OK', json: async () => ({ ok: true }) };
};

const { api, setCsrf } = await import('../js/api.mjs');

const tests = [];
const test = (name, fn) => tests.push({ name, fn });

test('the CSRF token travels on state-changing requests', async () => {
  setCsrf('session-csrf-token');
  await api('/api/settings', { settings: {} });
  assert.equal(calls.at(-1).headers['X-Orarium-CSRF'], 'session-csrf-token');
});

test('a 401 is reported as an unauthorised error and raises the reload event', async () => {
  await assert.rejects(() => api('/api/versions'), (error) => error.status === 'unauthorised');
  assert.ok(events.some((event) => event.type === 'orarium:unauthorised'));
});

test('clearing the CSRF token removes the header', async () => {
  setCsrf('');
  await api('/api/settings', { settings: {} });
  assert.equal(calls.at(-1).headers['X-Orarium-CSRF'], undefined);
});

for (const { name, fn } of tests) {
  await fn();
  console.log(`  ✓ ${name}`);
}
console.log(`${tests.length} cloud-session checks passed`);