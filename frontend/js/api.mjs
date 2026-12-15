/* Calls to the local Python service, with machine-readable failure reasons. */
export const STATUS_LABELS = {
  invalid_input: 'Invalid input',
  proven_infeasible: 'Proven infeasible',
  protected_illegal: 'A locked or protected session is no longer legal',
  timeout: 'Time limit reached',
  search_incomplete: 'Search incomplete (not proven infeasible)',
  incomplete_result: 'Incomplete or invalid result',
  unreachable: 'Solver service unavailable',
  no_obstacle_found: 'No obstacle found',
  solver_failure: 'Solver failure',
  solver_unavailable: 'Scheduling engine unavailable',
};

/* Machine-readable solver outcome shown next to a result. */
export const SOLVER_STATUS_LABELS = {
  optimal: 'Optimal (proven)',
  feasible: 'Feasible (verified)',
  proven_infeasible: 'Proven infeasible',
  time_limit: 'Time limit reached',
  unknown: 'Unknown (no proof)',
  partial_draft: 'Conflict-free partial draft',
  invalid_input: 'Invalid input',
  solver_failure: 'Solver failure',
  violations: 'Failed verification',
};

export class ApiError extends Error {
  constructor(message, status, issues = [], details = {}) {
    super(message);
    this.status = status;
    this.issues = issues;
    this.details = details;
  }
}

/* The coordinator session's CSRF token, fetched after sign-in. */
let csrfToken = '';
export const setCsrf = (value) => { csrfToken = value || ''; };
export const csrf = () => csrfToken;

export async function api(path, body, { timeoutMs = 60000, token = '', method } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    let res;
    try {
      res = await fetch(path, {
        method: method || (body === undefined ? 'GET' : 'POST'),
        headers: {
          ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          ...(csrfToken ? { 'X-Orarium-CSRF': csrfToken } : {}),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
        cache: 'no-store',
        credentials: 'same-origin',
      });
    } catch (error) {
      if (controller.signal.aborted) throw new ApiError('The solver did not answer within the time limit.', 'timeout');
      throw new ApiError(`Could not reach the Orarium service (${error.message}). If you are running locally, start it with python3 run_frontend.py; otherwise check your connection and reload.`, 'unreachable');
    }
    const data = await res.json().catch(() => null);
    if (res.status === 401 || res.status === 403) {
      globalThis.dispatchEvent?.(new CustomEvent('orarium:unauthorised'));
      throw new ApiError(data?.error || 'Your session has ended. Sign in again.', 'unauthorised', data?.issues || []);
    }
    if (!data && (res.status === 404 || res.status === 501)) {
      throw new ApiError(`The server at this address does not provide ${path}. Start or restart the current app with python3 run_frontend.py, then open its displayed URL.`, 'unreachable');
    }
    if (!res.ok || !data) throw new ApiError(data?.error || `HTTP ${res.status} ${res.statusText}`, data?.status || 'unreachable', data?.issues || [], data || {});
    return data;
  } finally {
    clearTimeout(timer);
  }
}

export function toBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let text = '';
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(text);
}

export const fromBase64 = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

export const readSheets = async (file) => (await api('/api/xlsx/read', { content: toBase64(await file.arrayBuffer()) })).sheets;
export const buildWorkbook = async (sheets) => fromBase64((await api('/api/xlsx/write', { sheets })).content);

export const XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
