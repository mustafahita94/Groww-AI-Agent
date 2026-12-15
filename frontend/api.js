import { PULSE_CONFIG } from './config.js'

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function isRetryableFetchError(err) {
  const message = String(err?.message || err || '').toLowerCase()
  return (
    message.includes('failed to fetch') ||
    message.includes('networkerror') ||
    message.includes('load failed') ||
    message.includes('aborted') ||
    message.includes('timeout') ||
    message.includes('timed out')
  )
}

async function fetchWithTimeout(url, options = {}, timeoutMs = PULSE_CONFIG.fetchTimeoutMs) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(url, { ...options, signal: controller.signal })
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s`)
    }
    throw err
  } finally {
    clearTimeout(timer)
  }
}

async function fetchWithRetry(url, options = {}, { timeoutMs, retries, retryDelayMs } = {}) {
  const maxAttempts = 1 + (retries ?? PULSE_CONFIG.fetchRetries ?? 0)
  const delayMs = retryDelayMs ?? PULSE_CONFIG.fetchRetryDelayMs ?? 1500
  let lastError
  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    try {
      return await fetchWithTimeout(url, options, timeoutMs)
    } catch (err) {
      lastError = err
      if (attempt >= maxAttempts || !isRetryableFetchError(err)) throw err
      await sleep(delayMs * attempt)
    }
  }
  throw lastError
}

function pulseReadUrls() {
  const urls = []
  if (PULSE_CONFIG.useSameOriginProxy) {
    urls.push(PULSE_CONFIG.pulseProxyPath)
  }
  urls.push(`${PULSE_CONFIG.apiBaseUrl}/pulse/latest`)
  return urls
}

function healthUrls() {
  const urls = []
  if (PULSE_CONFIG.useSameOriginProxy) {
    urls.push(PULSE_CONFIG.healthProxyPath)
  }
  urls.push(`${PULSE_CONFIG.apiBaseUrl}/health`)
  return urls
}

async function getJson(url, { timeoutMs } = {}) {
  const response = await fetchWithRetry(
    url,
    { headers: { Accept: 'application/json' } },
    { timeoutMs },
  )
  if (!response.ok) {
    const detail = await response.text()
    throw new Error(detail || `Request failed (${response.status})`)
  }
  return response.json()
}

async function getJsonFirstOk(urls, options = {}) {
  let lastError
  for (const url of urls) {
    try {
      return await getJson(url, options)
    } catch (err) {
      lastError = err
    }
  }
  throw lastError || new Error('All pulse endpoints failed')
}

/** Instant static payload shipped with the Vercel UI (never depends on Render). */
export async function fetchFallbackPulse() {
  return getJson(PULSE_CONFIG.fallbackPulsePath, { timeoutMs: 8_000 })
}

/** Best-effort wake — never required for painting the dashboard. */
export async function warmApi({ onStatus } = {}) {
  onStatus?.('Checking API…')
  let lastError
  for (const url of healthUrls()) {
    try {
      const response = await fetchWithTimeout(
        url,
        { headers: { Accept: 'application/json' } },
        PULSE_CONFIG.warmTimeoutMs,
      )
      if (!response.ok) {
        lastError = new Error(`Health check failed (${response.status})`)
        continue
      }
      return response.json()
    } catch (err) {
      lastError = err
    }
  }
  throw lastError || new Error('Could not reach pulse API')
}

export async function fetchLatestPulse({
  allowFallback = true,
  weeks = null,
  period_start = null,
  period_end = null,
} = {}) {
  const params = new URLSearchParams()
  if (weeks != null) params.set('weeks', String(weeks))
  if (period_start) params.set('period_start', String(period_start).slice(0, 10))
  if (period_end) params.set('period_end', String(period_end).slice(0, 10))
  const query = params.toString()
  const suffix = query ? `?${query}` : ''

  const urls = []
  if (PULSE_CONFIG.useSameOriginProxy) {
    urls.push(`${PULSE_CONFIG.pulseProxyPath}${suffix}`)
  }
  urls.push(`${PULSE_CONFIG.apiBaseUrl}/pulse/latest${suffix}`)

  try {
    return await getJsonFirstOk(urls, {
      timeoutMs: PULSE_CONFIG.fetchTimeoutMs,
    })
  } catch (err) {
    if (!allowFallback) throw err
    const fallback = await fetchFallbackPulse()
    return { ...fallback, _from_ui_fallback: true }
  }
}

export async function fetchThemes() {
  if (PULSE_CONFIG.useSameOriginProxy) {
    try {
      const pulse = await getJson(PULSE_CONFIG.pulseProxyPath)
      if (Array.isArray(pulse?.themes)) return pulse.themes
    } catch {
      /* fall through */
    }
  }
  return getJson(`${PULSE_CONFIG.apiBaseUrl}/themes`)
}

function runsListUrls(limit = 20) {
  const suffix = `?limit=${encodeURIComponent(String(limit))}`
  const urls = []
  // Prefer same-origin proxy (wakes Render; avoids browser CORS/cold-start flakes).
  urls.push(`${PULSE_CONFIG.runProxyPath}${suffix}`)
  urls.push(`${PULSE_CONFIG.apiBaseUrl}/runs${suffix}`)
  return [...new Set(urls)]
}

function runDetailUrls(id) {
  const encoded = encodeURIComponent(id)
  const urls = []
  urls.push(`${PULSE_CONFIG.runProxyPath}/${encoded}`)
  urls.push(`${PULSE_CONFIG.apiBaseUrl}/runs/${encoded}`)
  return [...new Set(urls)]
}

export async function fetchRuns(limit = 20) {
  return getJsonFirstOk(runsListUrls(limit), {
    timeoutMs: Math.max(PULSE_CONFIG.fetchTimeoutMs || 25_000, 45_000),
  })
}

export async function fetchRun(id) {
  return getJsonFirstOk(runDetailUrls(id), {
    timeoutMs: Math.max(PULSE_CONFIG.fetchTimeoutMs || 25_000, 45_000),
  })
}

export async function startRun(payload) {
  const body = payload || { weeks: 10, publish_docs: true, send_email: false }
  const urls = []
  if (PULSE_CONFIG.useSameOriginProxy) {
    urls.push(PULSE_CONFIG.runProxyPath)
  }
  urls.push(`${PULSE_CONFIG.apiBaseUrl}/runs`)
  // Local Vite still proxies /api/runs with the API key.
  if (!urls.includes(PULSE_CONFIG.runProxyPath)) {
    urls.unshift(PULSE_CONFIG.runProxyPath)
  }

  let lastError
  for (const url of urls) {
    try {
      const response = await fetchWithRetry(
        url,
        {
          method: 'POST',
          headers: {
            Accept: 'application/json',
            'Content-Type': 'application/json',
          },
          body: JSON.stringify(body),
        },
        { timeoutMs: PULSE_CONFIG.runTimeoutMs || 90_000 },
      )
      if (!response.ok) {
        let message = `Run failed (${response.status})`
        try {
          const err = await response.json()
          message = err.detail || err.error || message
        } catch {
          /* ignore */
        }
        throw new Error(typeof message === 'string' ? message : JSON.stringify(message))
      }
      return response.json()
    } catch (err) {
      lastError = err
    }
  }
  throw lastError || new Error('Could not start analysis')
}

function errorMessageFromBody(err, fallback) {
  if (!err || typeof err !== 'object') return fallback
  const detail = err.detail ?? err.error ?? err.message
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === 'string') return item
        if (item && typeof item === 'object' && item.msg) return String(item.msg)
        return null
      })
      .filter(Boolean)
    if (parts.length) return parts.join('; ')
  }
  if (detail != null) return JSON.stringify(detail)
  return fallback
}

export async function sendPulseEmail(payload = { dry_run: false }) {
  const response = await fetchWithRetry(
    PULSE_CONFIG.emailProxyPath,
    {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    },
    { timeoutMs: 90_000 },
  )
  if (!response.ok) {
    let message = `Email failed (${response.status})`
    try {
      const err = await response.json()
      message = errorMessageFromBody(err, message)
    } catch {
      /* ignore */
    }
    throw new Error(message)
  }
  return response.json()
}

export function formatNumber(value) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return Number(value).toLocaleString('en-IN')
}

export function formatPct(share) {
  if (share == null) return '—'
  const pct = share <= 1 ? share * 100 : share
  return `${Math.round(pct)}%`
}

export function formatRating(value) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return Number(value).toFixed(1)
}

window.PulseAPI = {
  warmApi,
  fetchFallbackPulse,
  fetchLatestPulse,
  fetchThemes,
  fetchRuns,
  fetchRun,
  startRun,
  sendPulseEmail,
  formatNumber,
  formatPct,
  formatRating,
}
