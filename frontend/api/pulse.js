/**
 * Same-origin proxy for GET /pulse/latest — avoids browser CORS/cold-start flakes.
 *
 * Vercel env (optional; defaults to groww-ai-agent.onrender.com):
 *   PULSE_API_BASE_URL=https://groww-ai-agent.onrender.com
 */

import { pulseApiBase, setCors, wakeUpstream } from './_upstream.js'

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
  if (!base) {
    res.statusCode = 503
    res.setHeader('Content-Type', 'application/json')
    return res.end(JSON.stringify({ error: 'PULSE_API_BASE_URL is not configured' }))
  }

  try {
    await wakeUpstream(base, 45_000)
    const query = req.url && req.url.includes('?') ? req.url.slice(req.url.indexOf('?')) : ''
    const upstream = await fetch(`${base}/pulse/latest${query}`, {
      headers: { Accept: 'application/json' },
      signal: AbortSignal.timeout(50_000),
    })
    const text = await upstream.text()
    res.statusCode = upstream.status
    res.setHeader('Content-Type', 'application/json')
    // Never cache pulse JSON — week-window switches must not re-serve a stale 2w payload.
    res.setHeader('Cache-Control', 'no-store, max-age=0')
    return res.end(text || JSON.stringify({ error: 'Empty upstream response' }))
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
          ? 'Pulse API timed out while waking. Showing fallback data in the UI.'
          : err.message || 'Upstream request failed',
      }),
    )
  }
}
