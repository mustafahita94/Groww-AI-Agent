/**
 * Vercel serverless proxy for GET /runs/:id (run status polling).
 */

import { pulseApiBase, setCors, wakeUpstream } from '../_upstream.js'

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

  const id = String(req.query?.id || '').trim()
  if (!id) {
    res.statusCode = 400
    res.setHeader('Content-Type', 'application/json')
    return res.end(JSON.stringify({ error: 'Missing run id' }))
  }

  const base = pulseApiBase()
  try {
    await wakeUpstream(base, 45_000)
    const upstream = await fetch(`${base}/runs/${encodeURIComponent(id)}`, {
      headers: { Accept: 'application/json' },
      signal: AbortSignal.timeout(50_000),
    })
    const text = await upstream.text()
    res.statusCode = upstream.status
    res.setHeader('Content-Type', 'application/json')
    return res.end(text || '{}')
  } catch (err) {
    const timedOut =
      err?.name === 'TimeoutError' ||
      err?.name === 'AbortError' ||
      String(err?.message || '').toLowerCase().includes('abort')
    res.statusCode = timedOut ? 504 : 502
    res.setHeader('Content-Type', 'application/json')
    return res.end(
      JSON.stringify({
        error: timedOut
          ? 'Pulse API timed out while loading run status (Render cold start). Retry once.'
          : err.message || 'Upstream request failed',
      }),
    )
  }
}
