/**
 * Ping Render /health so free-tier instances stay warm.
 * Also callable by GitHub Actions / external monitors.
 */

import { pulseApiBase } from './_upstream.js'

export default async function handler(req, res) {
  if (req.method !== 'GET' && req.method !== 'POST') {
    res.statusCode = 405
    res.setHeader('Content-Type', 'application/json')
    return res.end(JSON.stringify({ error: 'Method not allowed' }))
  }

  const base = pulseApiBase()
  const started = Date.now()
  try {
    const upstream = await fetch(`${base}/health`, {
      headers: { Accept: 'application/json' },
      signal: AbortSignal.timeout(55_000),
    })
    const body = await upstream.json().catch(() => ({}))
    res.statusCode = 200
    res.setHeader('Content-Type', 'application/json')
    return res.end(
      JSON.stringify({
        ok: upstream.ok,
        upstream_status: upstream.status,
        ms: Date.now() - started,
        target: `${base}/health`,
        body,
      }),
    )
  } catch (err) {
    res.statusCode = 200
    res.setHeader('Content-Type', 'application/json')
    return res.end(
      JSON.stringify({
        ok: false,
        ms: Date.now() - started,
        target: `${base}/health`,
        error: err.message || 'keepalive failed',
      }),
    )
  }
}
