/* Small DOM/UI toolkit: escaping, icons, overlays, drawers, toasts. */

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

export const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[c]));

export const attr = (v) => esc(v).replace(/`/g, '&#96;');
export const num = (n) => (n == null || Number.isNaN(Number(n)) ? '—' : Number(n).toLocaleString());
export const pct = (n) => `${Math.round(Number(n) || 0)}%`;
export const icon = (name, cls = '') => `<i class="ph ph-${name} ${cls}" aria-hidden="true"></i>`;

export function initials(name) {
  return String(name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
}

const PALETTE = ['cobalt', 'teal', 'amber', 'rose', 'violet', 'moss'];
export function colorFor(text) {
  let h = 0;
  for (let i = 0; i < String(text).length; i++) h = (h * 31 + String(text).charCodeAt(i)) >>> 0;
  return PALETTE[h % PALETTE.length];
}

export function relativeTime(iso) {
  if (!iso) return 'never';
  const diff = Date.now() - new Date(iso).getTime();
  if (!Number.isFinite(diff)) return 'unknown';
  const mins = Math.round(diff / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} hr ago`;
  const days = Math.round(hours / 24);
  return `${days} day${days === 1 ? '' : 's'} ago`;
}

/* ------------------------------------------------------------------ */
/* Toasts                                                              */
/* ------------------------------------------------------------------ */
export function toast(message, kind = 'success', detail = '') {
  const host = $('#toasts');
  if (!host) return;
  const el = document.createElement('div');
  el.className = `toast toast-${kind}`;
  el.setAttribute('role', 'status');
  const glyph = kind === 'error' ? 'warning-circle' : kind === 'info' ? 'info' : 'check-circle';
  el.innerHTML = `<span class="toast-icon">${icon(glyph)}</span><div><strong>${esc(message)}</strong>${detail ? `<span>${esc(detail)}</span>` : ''}</div><button class="toast-close" aria-label="Dismiss">${icon('x')}</button>`;
  host.appendChild(el);
  const close = () => {
    el.classList.add('is-leaving');
    setTimeout(() => el.remove(), 220);
  };
  el.querySelector('.toast-close').addEventListener('click', close);
  setTimeout(close, kind === 'error' ? 7000 : 4200);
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
  requestAnimationFrame(() => onMount?.(panel));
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

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    return ok;
  }
}

/* ------------------------------------------------------------------ */
/* Common fragments                                                    */
/* ------------------------------------------------------------------ */
export function typeChip(type) {
  const lab = type === 'lab';
  return `<span class="type-chip ${lab ? 'is-lab' : 'is-lecture'}">${icon(lab ? 'flask' : 'chalkboard-teacher')} ${lab ? 'Lab' : 'Lecture'}</span>`;
}

export function statusChip(ok, label) {
  return `<span class="status-chip ${ok ? 'is-ok' : 'is-warn'}"><span class="status-dot"></span>${esc(label)}</span>`;
}

export function emptyState({ icon: glyph = 'squares-four', title, body, action = '' }) {
  return `<div class="empty-state"><div class="empty-state-icon">${icon(glyph)}</div><h3>${esc(title)}</h3><p>${esc(body)}</p>${action}</div>`;
}

export function pageHeader({ kicker, title, body, actions = '', meta = '' }) {
  return `<header class="page-head">
    <div class="page-head-copy">
      ${kicker ? `<p class="kicker">${esc(kicker)}</p>` : ''}
      <h1>${esc(title)}</h1>
      ${body ? `<p class="page-sub">${esc(body)}</p>` : ''}
      ${meta ? `<div class="page-meta">${meta}</div>` : ''}
    </div>
    ${actions ? `<div class="page-actions">${actions}</div>` : ''}
  </header>`;
}

export function sectionHead({ title, body = '', actions = '' }) {
  return `<div class="section-head"><div><h2>${esc(title)}</h2>${body ? `<p>${esc(body)}</p>` : ''}</div>${actions ? `<div class="section-actions">${actions}</div>` : ''}</div>`;
}
