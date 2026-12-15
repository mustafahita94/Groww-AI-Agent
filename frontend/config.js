/**
 * Public frontend config. No secrets here.
 * Set VITE_API_BASE_URL at build/dev time (Vercel env or frontend/.env).
 */
const apiBase = (
  import.meta.env.VITE_API_BASE_URL ||
  (typeof window !== 'undefined' && window.PULSE_API_BASE) ||
  'http://127.0.0.1:8000'
).replace(/\/$/, '')

export const PULSE_CONFIG = {
  apiBaseUrl: apiBase,
  runProxyPath: '/api/runs',
  emailProxyPath: '/api/email',
  weekStorageKey: 'pulse_week_window',
  rangeStorageKey: 'pulse_date_range',
  defaultWeeks: 2,
  weekOptions: [2, 4, 6, 8, 10, 12],
  /** Render free tier can take 30–60s+ to wake; allow time before failing. */
  fetchTimeoutMs: 75_000,
  /** Extra attempts when the API is cold or briefly unavailable. */
  fetchRetries: 2,
  fetchRetryDelayMs: 2_500,
}

if (typeof window !== 'undefined') {
  window.PULSE_CONFIG = PULSE_CONFIG
}
