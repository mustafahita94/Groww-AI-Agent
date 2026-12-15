/**
 * Public frontend config. No secrets here.
 * Set VITE_API_BASE_URL at build/dev time (Vercel env or frontend/.env).
 */
const apiBase = (
  import.meta.env.VITE_API_BASE_URL ||
  (typeof window !== 'undefined' && window.PULSE_API_BASE) ||
  'http://127.0.0.1:8000'
).replace(/\/$/, '')

const isLocalApi =
  /^(https?:\/\/)?(127\.0\.0\.1|localhost)(:\d+)?$/i.test(apiBase) ||
  apiBase.includes('127.0.0.1') ||
  apiBase.includes('localhost')

export const PULSE_CONFIG = {
  apiBaseUrl: apiBase,
  /** Prefer same-origin Vercel proxies in production (avoids CORS / browser flakes). */
  useSameOriginProxy: !isLocalApi,
  pulseProxyPath: '/api/pulse',
  healthProxyPath: '/api/health',
  runProxyPath: '/api/runs',
  emailProxyPath: '/api/email',
  fallbackPulsePath: '/pulse-fallback.json',
  weekStorageKey: 'pulse_week_window',
  rangeStorageKey: 'pulse_date_range',
  defaultWeeks: 2,
  weekOptions: [2, 4, 6, 8, 10, 12],
  /** First visit auto-loads this window with full theme analysis. */
  autoLoadDefaultOnFirstVisit: true,
  firstVisitStorageKey: 'pulse_default_loaded',
  /** Live API timeouts — fast chip switches complete inline (~few seconds). */
  fetchTimeoutMs: 25_000,
  runTimeoutMs: 90_000,
  warmTimeoutMs: 12_000,
  fetchRetries: 1,
  fetchRetryDelayMs: 1_500,
}

if (typeof window !== 'undefined') {
  window.PULSE_CONFIG = PULSE_CONFIG
}
