import { PULSE_CONFIG } from './config.js'

async function getJson(url) {
  const response = await fetch(url, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    const detail = await response.text()
    throw new Error(detail || `Request failed (${response.status})`)
  }
  return response.json()
}

export async function fetchLatestPulse() {
  return getJson(`${PULSE_CONFIG.apiBaseUrl}/pulse/latest`)
}

export async function fetchThemes() {
  return getJson(`${PULSE_CONFIG.apiBaseUrl}/themes`)
}

export async function fetchRuns(limit = 20) {
  return getJson(`${PULSE_CONFIG.apiBaseUrl}/runs?limit=${limit}`)
}

export async function fetchRun(id) {
  return getJson(`${PULSE_CONFIG.apiBaseUrl}/runs/${encodeURIComponent(id)}`)
}

export async function startRun(payload) {
  const body = payload || { weeks: 10, publish_docs: true, send_email: false }
  const response = await fetch(PULSE_CONFIG.runProxyPath, {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
  })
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
  const response = await fetch(PULSE_CONFIG.emailProxyPath, {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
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
