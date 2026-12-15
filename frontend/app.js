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

const WEEK_OPTIONS = [8, 9, 10, 11, 12]

function $(selector, root = document) {
  return root.querySelector(selector)
}

function setText(selector, value) {
  const el = $(selector)
  if (el) el.textContent = value
}

function selectedWeeks() {
  const select = $('[data-bind="week-filter"]')
  if (select && select.value) {
    const value = Number(select.value)
    if (WEEK_OPTIONS.includes(value)) return value
  }
  try {
    const stored = Number(localStorage.getItem(PULSE_CONFIG.weekStorageKey))
    if (WEEK_OPTIONS.includes(stored)) return stored
  } catch {
    /* ignore */
  }
  return PULSE_CONFIG.defaultWeeks
}

function persistWeeks(weeks) {
  try {
    localStorage.setItem(PULSE_CONFIG.weekStorageKey, String(weeks))
  } catch {
    /* ignore */
  }
}

function syncWeekControls(weeks) {
  document.querySelectorAll('[data-bind="week-filter"]').forEach((el) => {
    el.value = String(weeks)
  })
  document.querySelectorAll('[data-action="run-pulse"]').forEach((el) => {
    el.dataset.weeks = String(weeks)
  })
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
        const weeks = selectedWeeks()
        persistWeeks(weeks)
        const publishDocs = el.dataset.publish === 'true'
        const sendEmail = el.dataset.email === 'true'
        const result = await startRun({
          weeks,
          publish_docs: publishDocs,
          send_email: sendEmail,
        })
        el.textContent = `Started ${result.id.slice(0, 8)}…`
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
  const weeks = selectedWeeks()
  syncWeekControls(weeks)

  document.querySelectorAll('[data-bind="week-filter"]').forEach((el) => {
    el.addEventListener('change', () => {
      const value = Number(el.value)
      if (WEEK_OPTIONS.includes(value)) {
        persistWeeks(value)
        syncWeekControls(value)
      }
    })
  })

  document.querySelectorAll('[data-action="apply-week"]').forEach((el) => {
    el.addEventListener('click', async (event) => {
      event.preventDefault()
      const original = el.textContent
      const weeks = selectedWeeks()
      persistWeeks(weeks)
      el.setAttribute('aria-busy', 'true')
      if ('disabled' in el) el.disabled = true
      el.textContent = 'Loading…'
      try {
        const result = await startRun({
          weeks,
          publish_docs: false,
          send_email: false,
        })
        el.textContent = `Queued ${result.id.slice(0, 8)}…`
        pollRun(result.id)
      } catch (err) {
        alert(err.message || 'Could not load that week window')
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
  if (pulse.window_weeks && WEEK_OPTIONS.includes(Number(pulse.window_weeks))) {
    syncWeekControls(Number(pulse.window_weeks))
    persistWeeks(Number(pulse.window_weeks))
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
        return `<tr class="border-b border-light-outline-variant/60">
          <td class="px-gutter-md py-gutter-md font-mono text-mono-md">${when}</td>
          <td class="px-gutter-md py-gutter-md">${run.weeks || '—'} wks</td>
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
