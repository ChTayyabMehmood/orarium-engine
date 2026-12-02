/* Small DOM/UI toolkit: escaping, icons, overlays, drawers, toasts. */

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

export const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[c]));

export const attr = (v) => esc(v).replace(/`/g, '&#96;');
export const icon = (name, cls = '') => `<i class="ph ph-${name} ${cls}" aria-hidden="true"></i>`;
export const plural = (n, word, many = `${word}s`) => `${n} ${n === 1 ? word : many}`;

/* One delegated listener on a view's own root. */
export function on(root, event, selector, handler) {
  root.addEventListener(event, (e) => {
    const target = e.target.closest?.(selector);
    if (target && root.contains(target)) handler(target, e);
  });
}

export const options = (list, selected, value = (x) => x.id, label = (x) => x.name) => list
  .map((x) => `<option value="${attr(value(x))}" ${String(value(x)) === String(selected) ? 'selected' : ''}>${esc(label(x))}</option>`).join('');

export function formError(message) {
  const el = $('#overlayPanel #formError') || $('#formError');
  if (!el) { toast(message, 'error'); return; }
  el.textContent = message;
  el.classList.add('is-visible');
  el.scrollIntoView({ block: 'nearest' });
}

/* ------------------------------------------------------------------ */
/* Toasts                                                              */
/* ------------------------------------------------------------------ */
export function toast(message, kind = 'success', detail = '', action = null) {
  const host = $('#toasts');
  if (!host) return;
  const el = document.createElement('div');
  el.className = `toast toast-${kind}`;
  el.setAttribute('role', 'status');
  const glyph = kind === 'error' ? 'warning-circle' : kind === 'info' ? 'info' : 'check-circle';
  el.innerHTML = `<span class="toast-icon">${icon(glyph)}</span><div><strong>${esc(message)}</strong>${detail ? `<span>${esc(detail)}</span>` : ''}</div><button class="toast-close" aria-label="Dismiss">${icon('x')}</button>`;
  if (action) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'toast-action';
    button.textContent = action.label;
    button.addEventListener('click', () => { el.remove(); action.run(); });
    el.querySelector('.toast-close').before(button);
  }
  // Only the newest messages stay, so they never cover the page.
  while (host.children.length > 2) host.firstElementChild.remove();
  host.appendChild(el);
  const close = () => {
    el.classList.add('is-leaving');
    setTimeout(() => el.remove(), 220);
  };
  el.querySelector('.toast-close').addEventListener('click', close);
  setTimeout(close, kind === 'error' || action ? 8000 : 4200);
}

/* ------------------------------------------------------------------ */
/* Overlay / drawer / modal                                            */
/* ------------------------------------------------------------------ */
let overlayCleanup = null;
let overlayReturnFocus = null;
let overlayOnClose = null;

function setOverlayOpen(open) {
  const overlay = $('#overlay');
  if (!overlay) return;
  overlay.classList.toggle('is-open', open);
  overlay.setAttribute('aria-hidden', open ? 'false' : 'true');
  document.body.classList.toggle('has-overlay', open);
  if (open) {
    const focusable = overlay.querySelector('input, select, textarea, button:not([disabled])');
    requestAnimationFrame(() => focusable?.focus());
  }
}

export function closeOverlay() {
  const overlay = $('#overlay');
  if (!overlay) return;
  overlay.classList.remove('is-open');
  overlay.setAttribute('aria-hidden', 'true');
  document.body.classList.remove('has-overlay');
  const panel = $('#overlayPanel');
  if (panel) panel.innerHTML = '';
  overlayCleanup?.();
  overlayCleanup = null;
  const onClose = overlayOnClose;
  overlayOnClose = null;
  onClose?.();
  if (overlayReturnFocus?.isConnected) overlayReturnFocus.focus();
  overlayReturnFocus = null;
}

function wireOverlay({ title, kicker = '', body, footer = '', className = '', onMount, onClose }) {
  const overlay = $('#overlay');
  if (!overlay.classList.contains('is-open')) overlayReturnFocus = document.activeElement;
  overlayCleanup?.();
  overlayOnClose?.();
  overlayOnClose = onClose || null;
  const panel = $('#overlayPanel');
  panel.className = `overlay-panel ${className}`;
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-modal', 'true');
  panel.setAttribute('aria-label', title);
  panel.innerHTML = `
    <header class="overlay-head">
      <div>
        ${kicker ? `<p class="kicker">${esc(kicker)}</p>` : ''}
        <h2>${esc(title)}</h2>
      </div>
      <button class="icon-btn" data-close-overlay aria-label="Close">${icon('x')}</button>
    </header>
    <div class="overlay-body">${body}</div>
    ${footer ? `<footer class="overlay-foot">${footer}</footer>` : ''}
  `;
  panel.querySelectorAll('[data-close-overlay]').forEach((b) => b.addEventListener('click', closeOverlay));
  overlay.onclick = (e) => { if (e.target === overlay) closeOverlay(); };
  const onKey = (e) => {
    if (e.key === 'Escape') closeOverlay();
    if (e.key !== 'Tab') return;
    const focusables = $$('input, select, textarea, button, [href], [tabindex]:not([tabindex="-1"])', panel)
      .filter((el) => !el.disabled && el.offsetParent !== null);
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  document.addEventListener('keydown', onKey);
  overlayCleanup = () => document.removeEventListener('keydown', onKey);
  setOverlayOpen(true);
  // Wire the dialog before it can be used: a file or click that arrives before
  // the next frame must not be lost. (Initial focus is still set a frame later.)
  onMount?.(panel);
  return panel;
}

export function openDrawer({ title, kicker, body, submitLabel = 'Save', cancelLabel = 'Cancel', onSubmit, onMount, wide = false }) {
  const panel = wireOverlay({
    title, kicker, body,
    className: `drawer${wide ? ' drawer-wide' : ''}`,
    footer: `<button class="btn btn-ghost" data-close-overlay>${esc(cancelLabel)}</button><button class="btn btn-primary" type="submit" form="overlayForm">${esc(submitLabel)}</button>`,
    onMount,
  });
  panel.querySelectorAll('[data-close-overlay]').forEach((b) => b.addEventListener('click', closeOverlay));
  const form = panel.querySelector('#overlayForm');
  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const submit = panel.querySelector('button[type="submit"]');
    if (submit) submit.disabled = true;
    try {
      await onSubmit?.(new FormData(form), form);
    } finally {
      if (submit) submit.disabled = false;
    }
  });
}

export function openModal({ title, kicker, body, footer = '', onMount, onClose, wide = false }) {
  return wireOverlay({ title, kicker, body, footer, className: `modal${wide ? ' modal-wide' : ''}`, onMount, onClose });
}

export function confirmDialog({ title = 'Are you sure?', message, confirmLabel = 'Delete', kind = 'danger', detail = '' }) {
  return new Promise((resolve) => {
    let settled = false;
    const done = (value) => { if (!settled) { settled = true; resolve(value); } };
    openModal({
      title,
      kicker: 'Confirm',
      onClose: () => done(false),
      body: `<p class="modal-copy">${esc(message)}</p>${detail ? `<p class="modal-detail">${esc(detail)}</p>` : ''}`,
      footer: `<button class="btn btn-ghost" data-cancel>Cancel</button><button class="btn ${kind === 'danger' ? 'btn-danger' : 'btn-primary'}" data-confirm>${esc(confirmLabel)}</button>`,
      onMount: (p) => {
        p.querySelector('[data-cancel]')?.addEventListener('click', () => { done(false); closeOverlay(); });
        p.querySelector('[data-confirm]')?.addEventListener('click', () => { done(true); closeOverlay(); });
      },
    });
  });
}

/* ------------------------------------------------------------------ */
/* Files                                                               */
/* ------------------------------------------------------------------ */
export function downloadFile(filename, content, type = 'application/json') {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/* ------------------------------------------------------------------ */
/* Common fragments                                                    */
/* ------------------------------------------------------------------ */
export function emptyState({ icon: glyph = 'squares-four', title, body, action = '' }) {
  return `<div class="empty-state"><div class="empty-state-icon">${icon(glyph)}</div><h3>${esc(title)}</h3><p>${esc(body)}</p>${action}</div>`;
}

export function pageHeader({ title, body = '', actions = '' }) {
  return `<header class="page-head"><div><h1>${esc(title)}</h1>${body ? `<p class="page-sub">${esc(body)}</p>` : ''}</div>${actions ? `<div class="page-actions">${actions}</div>` : ''}</header>`;
}

export const tabs = (items, active) => `<nav class="tabs" aria-label="Views">${items.map(([id, label, href, count]) => `<a class="tab ${id === active ? 'is-active' : ''}" href="${attr(href)}" ${id === active ? 'aria-current="page"' : ''}>${esc(label)}${count != null ? `<small>${count}</small>` : ''}</a>`).join('')}</nav>`;
