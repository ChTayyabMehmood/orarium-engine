/* The Studio shell: routing, navigation, undo and automatic backups. */
import { loadState, ds, state, onChange, undo, undoLabel } from './js/store.mjs';
import { refreshCheck, timetableStatus } from './js/engine.mjs';
import { $, $$, esc, toast, closeOverlay } from './js/ui.mjs';
import { STATUS } from './js/views/common.mjs';
import * as home from './js/views/home.mjs';
import * as data from './js/views/data.mjs';
import * as faculty from './js/views/faculty.mjs';
import * as availability from './js/views/availability.mjs';
import * as timetable from './js/views/timetable.mjs';
import * as history_ from './js/views/history.mjs';
import * as settings from './js/views/settings.mjs';
import { openDatasetMenu } from './js/views/import.mjs';
import { ensureAuthenticated } from './js/auth.mjs';

const PAGES = {
  home: { title: 'Home', view: home },
  data: { title: 'Data', view: data },
  faculty: { title: 'Faculty', view: faculty },
  availability: { title: 'Availability', view: availability },
  timetable: { title: 'Timetable', view: timetable },
  history: { title: 'History', view: history_ },
  settings: { title: 'Settings', view: settings },
};

const route = () => {
  const [page, ...params] = location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent);
  return PAGES[page] ? { page, params } : { page: 'home', params: [] };
};

let shown = null;

/* A stable description of the focused control, to find it again after a render. */
function focusPath(host) {
  const el = document.activeElement;
  if (!el || !host.contains(el)) return null;
  if (el.id) return `#${CSS.escape(el.id)}`;
  for (const name of ['data-focus', 'data-session', 'data-cell', 'data-line', 'data-target', 'data-do', 'data-day-select', 'data-select', 'data-brush', 'data-mode', 'data-step']) {
    if (el.hasAttribute(name)) {
      const value = CSS.escape(el.getAttribute(name));
      return name === 'data-line' ? `[data-line="${value}"][data-value="${CSS.escape(el.dataset.value)}"]` : `[${name}="${value}"]`;
    }
  }
  return null;
}

function render() {
  const { page, params } = route();
  const host = $('#view');
  const key = `${page}/${params[0] || ''}`;
  const focus = key === shown ? focusPath(host) : null;
  const caret = focus && document.activeElement.type === 'search' ? document.activeElement.selectionStart : null;
  const scroll = key === shown ? { x: window.scrollX, y: window.scrollY, inner: $$('.week-shell, .paint-wrap, .table-wrap', host).map((el) => [el.scrollLeft, el.scrollTop]) } : null;
  if (shown && shown.split('/')[0] !== page) PAGES[shown.split('/')[0]].view.leave?.();
  // A fresh root drops the previous render's listeners.
  const root = document.createElement('div');
  root.className = `page page-${page}`;
  try {
    host.replaceChildren(root);
    PAGES[page].view.render(root, params, () => render());
  } catch (error) {
    console.error(error);
    root.innerHTML = `<div class="alert is-bad" role="alert"><b>This page could not be shown.</b><p>${esc(error.message)}</p></div>`;
  }
  if (scroll) {
    window.scrollTo(scroll.x, scroll.y);
    $$('.week-shell, .paint-wrap, .table-wrap', host).forEach((el, i) => { if (scroll.inner[i]) [el.scrollLeft, el.scrollTop] = scroll.inner[i]; });
  } else window.scrollTo(0, 0);
  if (focus) {
    const el = $(focus, root);
    el?.focus({ preventScroll: true });
    if (caret != null) el?.setSelectionRange(caret, caret);
  }
  shown = key;
  shell(page);
}

function shell(page) {
  document.title = `${PAGES[page].title} — Orarium`;
  $$('.nav-item').forEach((a) => {
    const active = a.dataset.route === (page === 'data' && route().params[0] === 'allocations' ? 'allocations' : page);
    a.classList.toggle('is-active', active);
    if (active) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  $('#crumbCurrent').textContent = PAGES[page].title;
  $('#crumbTerm').textContent = ds().meta.term || 'Semester';
  $('#railTerm').textContent = ds().meta.term || 'No semester';
  $('#railInstitution').textContent = ds().meta.institution || 'Set the department name';
  const label = undoLabel();
  const button = $('#undoButton');
  button.disabled = !label;
  button.title = label ? `Undo: ${label} (Ctrl+Z)` : 'Nothing to undo';
  const status = timetableStatus();
  const badge = $('#navTimetableBadge');
  badge.textContent = status === 'problems' ? state.check.count : '';
  badge.title = STATUS[status][0];
}

function closeNav() {
  $('#app').classList.remove('nav-open');
  $('#mobileMenu').setAttribute('aria-expanded', 'false');
}

async function verify() {
  const before = state.check;
  const pending = refreshCheck();
  const result = await pending;
  if (result === before) return;
  // Only these pages show the verdict. Redrawing the others could discard a
  // half-filled form or interrupt painting.
  const { page } = route();
  if (page === 'home' || page === 'timetable') render();
  else shell(page);
}

async function boot() {
  if (!(await ensureAuthenticated())) return;
  try {
    await loadState();
  } catch (error) {
    $('#view').innerHTML = `<div class="alert is-bad" role="alert"><b>The studio could not start.</b><p>${esc(error.message)}</p><p>Start it with <code>python3 run_frontend.py</code>.</p></div>`;
    return;
  }
  const autosave = history_.createAutosave();
  onChange(() => { render(); verify(); autosave(); });
  window.addEventListener('hashchange', () => { closeOverlay(); closeNav(); render(); });
  window.addEventListener('orarium:storage-failed', () => toast('Your work could not be saved in this browser', 'error', 'Download a backup on the History page.'));
  window.addEventListener('orarium:workspace-conflict', () => toast(
    'This work changed on another device', 'error',
    'Your edits were kept here but not uploaded. Reload to review the newer server copy.',
    { label: 'Reload', run: () => window.location.reload() },
  ));
  if (state.workspaceConflict) {
    window.dispatchEvent(new CustomEvent('orarium:workspace-conflict', { detail: state.workspaceConflict }));
  }
  window.addEventListener('orarium:unauthorised', () => window.location.reload());
  window.addEventListener('afterprint', () => $('#printRoot')?.remove());
  const stepBack = () => { const label = undo(); if (label) toast(`Undone: ${label}`, 'info'); };
  $('#undoButton').addEventListener('click', stepBack);
  document.addEventListener('keydown', (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.key.toLowerCase() !== 'z') return;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName) || $('#overlay').classList.contains('is-open')) return;
    e.preventDefault();
    stepBack();
  });
  $('#termSwitch').addEventListener('click', openDatasetMenu);
  $('#mobileMenu').addEventListener('click', () => {
    const open = $('#app').classList.toggle('nav-open');
    $('#mobileMenu').setAttribute('aria-expanded', String(open));
  });
  $('#scrim').addEventListener('click', closeNav);
  render();
  verify();
  if (state.source === 'recovered') toast('Work restored from the latest saved version', 'info', 'This browser had no saved copy.');
}

boot();
