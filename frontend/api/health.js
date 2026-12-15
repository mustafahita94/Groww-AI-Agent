/**
 * Same-origin proxy for GET /health (and keep-alive pings).
 */

import { pulseApiBase, setCors } from './_upstream.js'

export default async function handler(req, res) {
  setCors(req, res)

  if (req.method === 'OPTIONS') {
    res.statusCode = 204
    return res.end()
  }

  if (req.method !== 'GET') {
    res.statusCode = 405
    res.setHeader('Content-Type', 'application/json')
    return res.end(JSON.stringify({ error: 'Method not allowed' }))
  }

  const base = pulseApiBase()
  try {
    const upstream = await fetch(`${base}/health`, {
      headers: { Accept: 'application/json' },
      signal: AbortSignal.timeout(55_000),
    })
    const text = await upstream.text()
    res.statusCode = upstream.status
    res.setHeader('Content-Type', 'application/json')
    return res.end(text || JSON.stringify({ ok: upstream.ok }))
  } catch (err) {
    res.statusCode = 504
    res.setHeader('Content-Type', 'application/json')
    return res.end(
      JSON.stringify({
        ok: false,
        error: err.message || 'Health check failed',
      }),
    )
  }
}
