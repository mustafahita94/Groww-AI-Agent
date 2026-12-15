/**
 * Vercel serverless proxy for POST /runs.
 * Keeps RUN_API_KEY on the server — never expose it to the browser.
 *
 * Vercel env:
 *   PULSE_API_BASE_URL=https://YOUR-SERVICE.onrender.com
 *   RUN_API_KEY=<same secret as Render>
 *
 * Legacy aliases still accepted: RENDER_API_BASE_URL, RAILWAY_API_BASE_URL
 */

export default async function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', req.headers.origin || '*')
  res.setHeader('Access-Control-Allow-Methods', 'POST, OPTIONS')
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type')

  if (req.method === 'OPTIONS') {
    res.statusCode = 204
    return res.end()
  }

  if (req.method !== 'POST') {
    res.statusCode = 405
    res.setHeader('Content-Type', 'application/json')
    return res.end(JSON.stringify({ error: 'Method not allowed' }))
  }

  const base = (
    process.env.PULSE_API_BASE_URL ||
    process.env.RENDER_API_BASE_URL ||
    process.env.RAILWAY_API_BASE_URL ||
    ''
  )
    .trim()
    .replace(/\/$/, '')
  const apiKey = (process.env.RUN_API_KEY || '').trim()

  if (!base || !apiKey) {
    res.statusCode = 503
    res.setHeader('Content-Type', 'application/json')
    return res.end(
      JSON.stringify({
        error: 'PULSE_API_BASE_URL and RUN_API_KEY must be set on Vercel',
      }),
    )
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
    // Wake Render free-tier instances before POST /runs (cold start can exceed 30s).
    try {
      await fetch(`${base}/health`, {
        headers: { Accept: 'application/json' },
        signal: AbortSignal.timeout(55_000),
      })
    } catch {
      /* continue — /runs may still succeed once the instance is up */
    }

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
          ? 'Pulse API timed out while waking (Render cold start). Retry once, or upgrade the Render plan / add a keep-alive ping.'
          : err.message || 'Upstream request failed',
      }),
    )
  }
}
