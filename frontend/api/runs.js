/**
 * Vercel serverless proxy for POST /runs.
 * Keeps RUN_API_KEY on the server — never expose it to the browser.
 *
 * Vercel env:
 *   PULSE_API_BASE_URL=https://groww-ai-agent.onrender.com  (optional; has default)
 *   RUN_API_KEY=<same secret as Render>
 */

import { pulseApiBase, setCors, wakeUpstream } from './_upstream.js'

export default async function handler(req, res) {
  setCors(req, res)

  if (req.method === 'OPTIONS') {
    res.statusCode = 204
    return res.end()
  }

  if (req.method !== 'POST') {
    res.statusCode = 405
    res.setHeader('Content-Type', 'application/json')
    return res.end(JSON.stringify({ error: 'Method not allowed' }))
  }

  const base = pulseApiBase()
  const apiKey = (process.env.RUN_API_KEY || '').trim()

  if (!apiKey) {
    res.statusCode = 503
    res.setHeader('Content-Type', 'application/json')
    return res.end(JSON.stringify({ error: 'RUN_API_KEY must be set on Vercel' }))
  }

  let body = req.body
  if (typeof body === 'string') {
    try {
      body = JSON.parse(body || '{}')
    } catch {
      body = {}
    }
  }
  if (!body || typeof body !== 'object' || Array.isArray(body)) {
    body = { weeks: 10, publish_docs: true, send_email: true }
  }

  try {
    await wakeUpstream(base, 50_000)
    const upstream = await fetch(`${base}/runs`, {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        'Content-Type': 'application/json',
        'X-API-KEY': apiKey,
      },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(55_000),
    })
    const text = await upstream.text()
    res.statusCode = upstream.status
    res.setHeader('Content-Type', 'application/json')
    return res.end(text || JSON.stringify({ ok: upstream.ok }))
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
          ? 'Pulse API timed out while waking (Render cold start). Retry once, or upgrade Render to Starter (always-on).'
          : err.message || 'Upstream request failed',
      }),
    )
  }
}
