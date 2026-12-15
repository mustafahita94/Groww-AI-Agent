import { PULSE_CONFIG } from './config.js'
import {
  fetchLatestPulse,
  fetchRuns,
  formatNumber,
  formatPct,
  formatRating,
  sendPulseEmail,
  startRun,
} from './api.js'

const WEEK_OPTIONS = [8, 10]
const RANGE_STORAGE_KEY = 'pulse_date_range'

function $(selector, root = document) {
  return root.querySelector(selector)
}

function setText(selector, value) {
  const el = $(selector)
  if (el) el.textContent = value
}

function isoToday() {
  return new Date().toISOString().slice(0, 10)
}

function isoWeeksAgo(weeks) {
  const end = new Date()
  end.setHours(12, 0, 0, 0)
  const start = new Date(end)
  start.setDate(start.getDate() - weeks * 7)
  return start.toISOString().slice(0, 10)
}

function loadStoredRange() {
  try {
    const raw = localStorage.getItem(RANGE_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return null
    return parsed
  } catch {
    return null
  }
}

function persistRange(range) {
  try {
    localStorage.setItem(RANGE_STORAGE_KEY, JSON.stringify(range))
  } catch {
    /* ignore */
  }
}

function selectedRange() {
  const modeEl = $('[data-bind="week-filter"]')
  const mode = modeEl?.value || '10'
  if (mode === 'custom') {
    const start = $('[data-bind="period-start"]')?.value
    const end = $('[data-bind="period-end"]')?.value
    if (start && end) {
      return { mode: 'custom', period_start: start, period_end: end, weeks: null }
    }
    const stored = loadStoredRange()
    if (stored?.mode === 'custom' && stored.period_start && stored.period_end) {
      return {
        mode: 'custom',
        period_start: stored.period_start,
        period_end: stored.period_end,
        weeks: null,
      }
    }
    return {
      mode: 'custom',
      period_start: isoWeeksAgo(PULSE_CONFIG.defaultWeeks),
      period_end: isoToday(),
      weeks: null,
    }
  }

  const weeks = Number(mode)
  if (WEEK_OPTIONS.includes(weeks)) {
    return { mode: String(weeks), weeks, period_start: null, period_end: null }
  }

  const stored = loadStoredRange()
  if (stored?.mode === 'custom' && stored.period_start && stored.period_end) {
    return {
      mode: 'custom',
      period_start: stored.period_start,
      period_end: stored.period_end,
      weeks: null,
    }
  }
  if (stored?.weeks && WEEK_OPTIONS.includes(Number(stored.weeks))) {
    return {
      mode: String(stored.weeks),
      weeks: Number(stored.weeks),
      period_start: null,
      period_end: null,
    }
  }
  return {
    mode: String(PULSE_CONFIG.defaultWeeks),
    weeks: PULSE_CONFIG.defaultWeeks,
    period_start: null,
    period_end: null,
  }
}

function syncCustomVisibility(mode) {
  document.querySelectorAll('[data-bind="custom-range"]').forEach((el) => {
    el.classList.toggle('hidden', mode !== 'custom')
    el.classList.toggle('flex', mode === 'custom')
  })
}

function syncRangeControls(range) {
  document.querySelectorAll('[data-bind="week-filter"]').forEach((el) => {
    el.value = range.mode === 'custom' ? 'custom' : String(range.weeks || range.mode)
  })
  if (range.mode === 'custom') {
    document.querySelectorAll('[data-bind="period-start"]').forEach((el) => {
      el.value = range.period_start || isoWeeksAgo(PULSE_CONFIG.defaultWeeks)
    })
    document.querySelectorAll('[data-bind="period-end"]').forEach((el) => {
      el.value = range.period_end || isoToday()
    })
  }
  syncCustomVisibility(range.mode === 'custom' ? 'custom' : String(range.weeks || range.mode))
  document.querySelectorAll('[data-action="run-pulse"]').forEach((el) => {
    if (range.mode === 'custom') {
      el.dataset.weeks = ''
      el.dataset.periodStart = range.period_start || ''
      el.dataset.periodEnd = range.period_end || ''
    } else {
      el.dataset.weeks = String(range.weeks)
      delete el.dataset.periodStart
      delete el.dataset.periodEnd
    }
  })
}

function runPayloadFromRange(range, extras = {}) {
  if (range.mode === 'custom') {
    return {
      period_start: range.period_start,
      period_end: range.period_end,
      publish_docs: false,
      send_email: false,
      ...extras,
    }
  }
  return {
    weeks: range.weeks,
    publish_docs: false,
    send_email: false,
    ...extras,
  }
}

async function pollRun(runId) {
  const { fetchRun } = await import('./api.js')
  let attempts = 0
  const timer = setInterval(async () => {
    attempts += 1
    try {
      const row = await fetchRun(runId)
      if (row.status === 'succeeded' || row.status === 'failed') {
        clearInterval(timer)
        if (row.status === 'succeeded') {
          window.location.reload()
        } else {
          alert(row.reason || 'Run failed')
          window.location.reload()
        }
      }
    } catch {
      /* keep polling briefly */
    }
    if (attempts > 120) clearInterval(timer)
  }, 3000)
}

function wireRunButtons() {
  document.querySelectorAll('[data-action="run-pulse"]').forEach((el) => {
    el.addEventListener('click', async (event) => {
      event.preventDefault()
      const original = el.textContent
      el.setAttribute('aria-busy', 'true')
      if ('disabled' in el) el.disabled = true
      try {
        const range = selectedRange()
        persistRange(range)
        const publishDocs = el.dataset.publish === 'true'
        const sendEmail = el.dataset.email === 'true'
        const result = await startRun(
          runPayloadFromRange(range, {
            publish_docs: publishDocs,
            send_email: sendEmail,
          }),
        )
        el.textContent = 'Running…'
        pollRun(result.id)
      } catch (err) {
        alert(err.message || 'Could not start run')
        el.textContent = original
        el.removeAttribute('aria-busy')
        if ('disabled' in el) el.disabled = false
      }
    })
  })
}

function wireWeekFilter() {
  const range = selectedRange()
  syncRangeControls(range)

  document.querySelectorAll('[data-bind="week-filter"]').forEach((el) => {
    el.addEventListener('change', () => {
      if (el.value === 'custom') {
        const next = {
          mode: 'custom',
          weeks: null,
          period_start:
            $('[data-bind="period-start"]')?.value || isoWeeksAgo(PULSE_CONFIG.defaultWeeks),
          period_end: $('[data-bind="period-end"]')?.value || isoToday(),
        }
        persistRange(next)
        syncRangeControls(next)
        return
      }
      const weeks = Number(el.value)
      if (WEEK_OPTIONS.includes(weeks)) {
        const next = { mode: String(weeks), weeks, period_start: null, period_end: null }
        persistRange(next)
        syncRangeControls(next)
      }
    })
  })

  document.querySelectorAll('[data-bind="period-start"], [data-bind="period-end"]').forEach((el) => {
    el.addEventListener('change', () => {
      const next = {
        mode: 'custom',
        weeks: null,
        period_start: $('[data-bind="period-start"]')?.value || isoWeeksAgo(PULSE_CONFIG.defaultWeeks),
        period_end: $('[data-bind="period-end"]')?.value || isoToday(),
      }
      persistRange(next)
      syncRangeControls(next)
    })
  })

  document.querySelectorAll('[data-action="apply-week"]').forEach((el) => {
    el.addEventListener('click', async (event) => {
      event.preventDefault()
      const original = el.textContent
      const range = selectedRange()
      if (range.mode === 'custom') {
        if (!range.period_start || !range.period_end) {
          alert('Pick both From and To dates')
          return
        }
        if (range.period_start > range.period_end) {
          alert('From date must be on or before To date')
          return
        }
      }
      persistRange(range)
      el.setAttribute('aria-busy', 'true')
      if ('disabled' in el) el.disabled = true
      el.textContent = 'Loading…'
      try {
        const result = await startRun(runPayloadFromRange(range))
        el.textContent = 'Loading…'
        pollRun(result.id)
      } catch (err) {
        alert(err.message || 'Could not load that date range')
        el.textContent = original
        el.removeAttribute('aria-busy')
        if ('disabled' in el) el.disabled = false
      }
    })
  })
}

function wireEmailButtons() {
  document.querySelectorAll('[data-action="send-email"]').forEach((el) => {
    el.addEventListener('click', async (event) => {
      event.preventDefault()
      const original = el.textContent
      el.setAttribute('aria-busy', 'true')
      if ('disabled' in el) el.disabled = true
      el.textContent = 'Sending…'
      try {
        const result = await sendPulseEmail({ dry_run: false })
        el.textContent = 'Email sent'
        const mailEl = $('[data-bind="mail-status"]')
        if (mailEl) mailEl.textContent = 'Gmail sent'
        alert(
          result.dry_run
            ? `Email dry-run OK (${result.recipient})`
            : `Report emailed to ${result.recipient}`,
        )
        setTimeout(() => {
          el.textContent = original
          el.removeAttribute('aria-busy')
          if ('disabled' in el) el.disabled = false
        }, 1500)
      } catch (err) {
        alert(err.message || 'Could not send email')
        el.textContent = original
        el.removeAttribute('aria-busy')
        if ('disabled' in el) el.disabled = false
      }
    })
  })
}

function applyPeriod(pulse) {
  if (!pulse) return
  const period = `${pulse.period_start || '—'} → ${pulse.period_end || '—'} (${pulse.window_weeks || '—'} wks)`
  document.querySelectorAll('[data-bind="period"]').forEach((el) => {
    el.textContent = period
  })
  if (pulse.period_start && pulse.period_end) {
    const weeks = Number(pulse.window_weeks)
    if (WEEK_OPTIONS.includes(weeks)) {
      const next = {
        mode: String(weeks),
        weeks,
        period_start: null,
        period_end: null,
      }
      syncRangeControls(next)
      persistRange(next)
    } else {
      const next = {
        mode: 'custom',
        weeks: null,
        period_start: pulse.period_start,
        period_end: pulse.period_end,
      }
      syncRangeControls(next)
      persistRange(next)
    }
  }
  const synced = pulse.period_end
    ? `Period end: ${pulse.period_end}`
    : 'No live pulse yet'
  document.querySelectorAll('[data-bind="last-synced"]').forEach((el) => {
    el.textContent = synced
  })
}

function applyDashboard(pulse) {
  if (!pulse) return
  applyPeriod(pulse)

  setText('[data-bind="review-count"]', formatNumber(pulse.review_count))
  setText('[data-bind="average-rating"]', formatRating(pulse.average_rating))
  setText('[data-bind="negative-count"]', formatNumber(pulse.negative_review_count))

  const themes = pulse.themes || []
  setText('[data-bind="themes-covered"]', formatNumber(themes.length || 5))

  const top = (pulse.top_themes && pulse.top_themes[0]) || themes[0]
  if (top) {
    setText('[data-bind="top-theme-share"]', formatPct(top.share))
    setText('[data-bind="top-theme-name"]', top.name || '—')
  }

  const status = String(pulse.delivery_status || '')
  setText(
    '[data-bind="run-status"]',
    status.includes('fail') ? 'Last run: Needs review' : 'Last run: Success',
  )

  const docsEl = $('[data-bind="docs-status"]')
  if (docsEl) {
    const docsOk = Boolean(pulse.doc_link) || status.includes('docs')
    docsEl.textContent = docsOk ? 'Docs updated' : 'Docs pending'
  }
  const mailEl = $('[data-bind="mail-status"]')
  if (mailEl) {
    const mailOk = Boolean(pulse.email_message_id) || status.includes('email')
    mailEl.textContent = mailOk ? 'Gmail sent' : 'Gmail pending'
  }

  const docLink = $('[data-bind="doc-link"]')
  if (docLink && pulse.doc_link) {
    docLink.setAttribute('href', pulse.doc_link)
    docLink.setAttribute('target', '_blank')
    docLink.setAttribute('rel', 'noopener noreferrer')
  }
}

async function hydrateSharedPulse() {
  try {
    const pulse = await fetchLatestPulse()
    applyPeriod(pulse)
    if (document.body.dataset.page === 'dashboard') {
      applyDashboard(pulse)
    }
    if (document.body.dataset.page === 'weekly-pulse') {
      setText(
        '[data-bind="word-count"]',
        `${pulse.word_count || 0} / 250 words`,
      )
      const article = $('main article')
      if (article && pulse.body) {
        article.innerHTML = `<pre class="whitespace-pre-wrap font-body text-body-md text-light-on-surface dark:text-dark-on-surface">${pulse.body
          .replace(/&/g, '&amp;')
          .replace(/</g, '&lt;')}</pre>`
      }
    }
    const banner = $('[data-bind="api-status"]')
    if (banner) {
      banner.textContent = 'Live data from API'
      banner.classList.remove('hidden')
    }
  } catch (err) {
    const banner = $('[data-bind="api-status"]')
    if (banner) {
      banner.textContent = `Showing design sample — API offline (${err.message})`
      banner.classList.remove('hidden')
    }
  }
}

async function hydrateHistory() {
  if (document.body.dataset.page !== 'history') return
  const tbody = $('[data-bind="runs-body"]')
  if (!tbody) return
  try {
    const runs = await fetchRuns(20)
    if (!runs.length) return
    tbody.innerHTML = runs
      .map((run) => {
        const when = (run.created_at || '').slice(0, 10) || '—'
        const rangeLabel =
          run.period_start && run.period_end
            ? `${run.period_start} → ${run.period_end}`
            : `${run.weeks || '—'} wks`
        return `<tr class="border-b border-light-outline-variant/60">
          <td class="px-gutter-md py-gutter-md font-mono text-mono-md">${when}</td>
          <td class="px-gutter-md py-gutter-md">${rangeLabel}</td>
          <td class="px-gutter-md py-gutter-md">${formatNumber(run.review_count)}</td>
          <td class="px-gutter-md py-gutter-md">${run.status || '—'}</td>
          <td class="px-gutter-md py-gutter-md">${run.delivery_status || '—'}</td>
        </tr>`
      })
      .join('')
  } catch {
    /* keep static sample rows */
  }
}

wireWeekFilter()
wireRunButtons()
wireEmailButtons()
hydrateSharedPulse()
hydrateHistory()
