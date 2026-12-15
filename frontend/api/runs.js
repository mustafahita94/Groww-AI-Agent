/**
 * Vercel serverless proxy for POST /runs.
 * Keeps RUN_API_KEY on the server — never expose it to the browser.
 *
 * Vercel env:
 *   RAILWAY_API_BASE_URL=https://YOUR-SERVICE.up.railway.app
 *   RUN_API_KEY=<same secret as Railway>
 */

module.exports = async function handler(req, res) {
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

  const base = (process.env.RAILWAY_API_BASE_URL || process.env.PULSE_API_BASE_URL || '')
    .trim()
    .replace(/\/$/, '')
  const apiKey = (process.env.RUN_API_KEY || '').trim()

  if (!base || !apiKey) {
    res.statusCode = 503
    res.setHeader('Content-Type', 'application/json')
    return res.end(
      JSON.stringify({
        error: 'RAILWAY_API_BASE_URL and RUN_API_KEY must be set on Vercel',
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
  if (!body || typeof body !== 'object') {
    body = { weeks: 10, publish_docs: true, send_email: true }
  }

  try {
    const upstream = await fetch(`${base}/runs`, {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        'Content-Type': 'application/json',
        'X-API-KEY': apiKey,
      },
      body: JSON.stringify(body),
    })
    const text = await upstream.text()
    res.statusCode = upstream.status
    res.setHeader('Content-Type', 'application/json')
    return res.end(text || JSON.stringify({ ok: upstream.ok }))
  } catch (err) {
    res.statusCode = 502
    res.setHeader('Content-Type', 'application/json')
    return res.end(JSON.stringify({ error: err.message || 'Upstream request failed' }))
  }
}
