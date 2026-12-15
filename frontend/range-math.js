/**
 * Shared date-window helpers used by the dashboard week chips.
 * Kept free of DOM so Node can unit-test 2w→4w math.
 */

export function isoToday(now = new Date()) {
  // Prefer local calendar day for the UI "today" chip end date.
  const ly = now.getFullYear()
  const lm = String(now.getMonth() + 1).padStart(2, '0')
  const ld = String(now.getDate()).padStart(2, '0')
  return `${ly}-${lm}-${ld}`
}

/** Subtract whole weeks using UTC date parts to avoid TZ off-by-one. */
export function isoWeeksAgo(weeks, endIso = isoToday()) {
  const [y, m, d] = String(endIso).slice(0, 10).split('-').map(Number)
  const start = new Date(Date.UTC(y, m - 1, d))
  start.setUTCDate(start.getUTCDate() - Number(weeks) * 7)
  return start.toISOString().slice(0, 10)
}

export function weeksFromPeriod(periodStart, periodEnd) {
  const start = new Date(`${String(periodStart).slice(0, 10)}T12:00:00Z`)
  const end = new Date(`${String(periodEnd).slice(0, 10)}T12:00:00Z`)
  const days = Math.round((end - start) / 86_400_000)
  if (days < 0) throw new Error('period_start must be on or before period_end')
  return Math.max(1, Math.ceil(days / 7))
}

export function pulseMatchesRange(pulse, range, { defaultWeeks = 2, isPlaceholder = false } = {}) {
  if (!pulse || !range) return false
  const pulseWeeks = Number(pulse.window_weeks)
  const wantWeeks = Number(range.weeks)
  if (!Number.isFinite(pulseWeeks) || !Number.isFinite(wantWeeks)) return false
  if (isPlaceholder && wantWeeks !== Number(defaultWeeks)) return false
  if (pulseWeeks === wantWeeks) return true
  if (Math.abs(pulseWeeks - wantWeeks) <= 1) {
    const pulseStart = String(pulse.period_start || '').slice(0, 10)
    const wantStart = String(range.period_start || '').slice(0, 10)
    if (pulseStart && wantStart && pulseStart === wantStart) return true
  }
  return false
}

export function runPayloadFromRange(range, extras = {}) {
  const weeks = Number(range.weeks)
  return {
    period_start: range.period_start || isoWeeksAgo(weeks),
    period_end: range.period_end || isoToday(),
    publish_docs: false,
    send_email: false,
    // Week-chip switches skip Groq; local theme/quote analysis finishes in seconds.
    fast: true,
    ...extras,
  }
}
