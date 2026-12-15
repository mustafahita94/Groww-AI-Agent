/**
 * Shared helpers for Vercel serverless proxies to the Render pulse API.
 */

export function pulseApiBase() {
  return (
    process.env.PULSE_API_BASE_URL ||
    process.env.RENDER_API_BASE_URL ||
    process.env.RAILWAY_API_BASE_URL ||
    'https://groww-ai-agent.onrender.com'
  )
    .trim()
    .replace(/\/$/, '')
}

export function setCors(req, res) {
  res.setHeader('Access-Control-Allow-Origin', req.headers.origin || '*')
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type, X-API-KEY')
}

export async function wakeUpstream(base, timeoutMs = 50_000) {
  try {
    await fetch(`${base}/health`, {
      headers: { Accept: 'application/json' },
      signal: AbortSignal.timeout(timeoutMs),
    })
  } catch {
    /* continue — caller may still succeed once the instance is up */
  }
}
