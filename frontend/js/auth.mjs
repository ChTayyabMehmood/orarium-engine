/* Coordinator sign-in for the hosted deployment.
 *
 * The local Studio has no accounts, so `/api/auth/status` is absent there and
 * this module simply lets the app start. On Vercel the same call reports that
 * authentication is required; the form below then blocks the studio until the
 * coordinator signs in. No teacher data or timetable is fetched before that. */

import { api, setCsrf } from './api.mjs';

export async function ensureAuthenticated() {
  let status;
  try {
    status = await api('/api/auth/status', undefined, { timeoutMs: 6000 });
  } catch {
    // Local server (no auth route) or an older deployment: continue as before.
    return true;
  }
  if (!status?.required || status.authenticated) {
    setCsrf(status?.csrf || '');
    return true;
  }
  showLogin(status);
  return false;
}

function showLogin(status) {
  const view = document.getElementById('view');
  if (!view) return;
  document.title = 'Sign in — Orarium';
  const crumb = document.getElementById('crumbCurrent');
  if (crumb) crumb.textContent = 'Sign in';
  const term = document.getElementById('crumbTerm');
  if (term) term.textContent = 'Private deployment';
  view.innerHTML = `<div class="page page-home"><section class="panel login-panel">
    <h1>Coordinator sign-in</h1>
    <p class="muted">This Orarium deployment is private. Sign in to open the department timetable.</p>
    ${status.configured === false
      ? '<div class="alert is-bad"><b>Authentication is not configured.</b><p>Set the coordinator password hash and session secret in the deployment environment.</p></div>'
      : `<form id="loginForm" class="form" novalidate>
          <div class="field"><label for="loginPassword">Password</label>
            <input id="loginPassword" name="password" type="password" autocomplete="current-password" required autofocus /></div>
          <div class="form-error" id="loginError" role="alert"></div>
          <button class="btn btn-primary" type="submit">Sign in</button>
        </form>`}
  </section></div>`;
  const form = document.getElementById('loginForm');
  if (!form) return;
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const error = document.getElementById('loginError');
    const button = form.querySelector('button[type="submit"]');
    error.textContent = '';
    button.disabled = true;
    try {
      const data = await api('/api/auth/login', { password: form.elements.password.value },
        { timeoutMs: 20000 });
      setCsrf(data.csrf);
      window.location.reload();
    } catch (failure) {
      error.textContent = failure.message || 'Sign-in failed.';
      button.disabled = false;
    }
  });
}

export function signOut() {
  return api('/api/auth/logout', {}, { timeoutMs: 10000 }).finally(() => {
    setCsrf('');
    window.location.reload();
  });
}