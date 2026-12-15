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
const OWNERS = ['Product', 'Growth', 'Support']

function $(selector, root = document) {
  return root.querySelector(selector)
}

function $$(selector, root = document) {
  return Array.from(root.querySelectorAll(selector))
}

function setText(selector, value) {
  $$(selector).forEach((el) => {
    el.textContent = value
  })
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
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
  $$('[data-bind="custom-range"]').forEach((el) => {
    el.classList.toggle('hidden', mode !== 'custom')
    el.classList.toggle('flex', mode === 'custom')
  })
}

function syncRangeControls(range) {
  $$('[data-bind="week-filter"]').forEach((el) => {
    el.value = range.mode === 'custom' ? 'custom' : String(range.weeks || range.mode)
  })
  if (range.mode === 'custom') {
    $$('[data-bind="period-start"]').forEach((el) => {
      el.value = range.period_start || isoWeeksAgo(PULSE_CONFIG.defaultWeeks)
    })
    $$('[data-bind="period-end"]').forEach((el) => {
      el.value = range.period_end || isoToday()
    })
  }
  syncCustomVisibility(range.mode === 'custom' ? 'custom' : String(range.weeks || range.mode))
  $$('[data-action="run-pulse"]').forEach((el) => {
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
  $$('[data-action="run-pulse"]').forEach((el) => {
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

  $$('[data-bind="week-filter"]').forEach((el) => {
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

  $$('[data-bind="period-start"], [data-bind="period-end"]').forEach((el) => {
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

  $$('[data-action="apply-week"]').forEach((el) => {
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
  $$('[data-action="send-email"]').forEach((el) => {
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

function themeNameById(pulse, themeId) {
  const themes = pulse.themes || []
  const match = themes.find((t) => t.theme_id === themeId)
  return match?.name || ''
}

function windowLabel(pulse) {
  const weeks = Number(pulse.window_weeks)
  if (Number.isFinite(weeks) && weeks > 0) {
    return `${weeks}-wk window`
  }
  if (pulse.period_start && pulse.period_end) {
    return `${pulse.period_start} → ${pulse.period_end}`
  }
  return 'Selected window'
}

function ratingBand(rating) {
  const value = Number(rating)
  if (!Number.isFinite(value)) return { key: 'unknown', label: 'Unrated' }
  if (value <= 2) return { key: 'negative', label: 'Negative' }
  if (value >= 4) return { key: 'positive', label: 'Positive' }
  return { key: 'neutral', label: 'Neutral' }
}

function ratingToneClass(band) {
  if (band === 'negative') return 'text-light-error dark:text-dark-error'
  if (band === 'positive') return 'text-success'
  if (band === 'neutral') return 'text-warning'
  return 'text-light-on-surface-variant dark:text-dark-on-surface-variant'
}

function parseOwner(text) {
  const raw = String(text || '')
  for (const owner of OWNERS) {
    if (raw.includes(`${owner}:`) || raw.startsWith(owner)) return owner
  }
  return 'Product'
}

function actionTitle(text) {
  const raw = String(text || '').trim()
  const withoutOwner = raw.replace(/^(Product|Growth|Support):\s*/i, '')
  const parts = withoutOwner.split(/[.!?]/)
  const first = (parts[0] || withoutOwner).trim()
  if (first.length <= 90) return first
  return `${first.slice(0, 87)}…`
}

function negShare(theme) {
  if (theme.negative_share != null) return Number(theme.negative_share)
  const mentions = Number(theme.mention_count) || 0
  if (!mentions) return 0
  return (Number(theme.negative_review_count) || 0) / mentions
}

function posShare(theme) {
  if (theme.positive_share != null) return Number(theme.positive_share)
  return Math.max(0, 1 - negShare(theme))
}

function neuShare(theme) {
  if (theme.neutral_share != null) return Number(theme.neutral_share)
  return 0
}

function applyPeriod(pulse, { syncFilter = true } = {}) {
  if (!pulse) return
  const period = `${pulse.period_start || '—'} → ${pulse.period_end || '—'} (${pulse.window_weeks || '—'} wks)`
  $$('[data-bind="period"]').forEach((el) => {
    el.textContent = period
  })

  if (syncFilter && pulse.period_start && pulse.period_end) {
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

  const synced = pulse.period_end ? `Period end: ${pulse.period_end}` : 'No live pulse yet'
  $$('[data-bind="last-synced"]').forEach((el) => {
    el.textContent = synced
  })
}

function renderSentimentBar(theme) {
  const pos = Math.round(posShare(theme) * 100)
  const neu = Math.round(neuShare(theme) * 100)
  const neg = Math.max(0, 100 - pos - neu)
  return `
    <div class="flex items-center gap-gutter-sm">
      <div class="flex-1 h-2 rounded-full bg-light-surface-container dark:bg-dark-surface-container overflow-hidden flex" role="img" aria-label="Sentiment: ${pos}% positive, ${neu}% neutral, ${neg}% negative">
        <div class="h-full bg-light-primary" style="width: ${pos}%"></div>
        <div class="h-full bg-light-outline-variant" style="width: ${neu}%"></div>
        <div class="h-full bg-light-error" style="width: ${neg}%"></div>
      </div>
      <span class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">${pos}% pos · ${neg}% neg</span>
    </div>`
}

function renderTopThemeCard(theme, index) {
  const sharePct = formatPct(theme.share)
  const rating = formatRating(theme.average_rating)
  const href = `./themes.html?theme=${encodeURIComponent(theme.theme_id || '')}`
  return `
    <a href="${href}" class="block bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border border-light-outline-variant dark:border-dark-outline-variant rounded-md p-gutter-md hover:border-light-primary dark:hover:border-dark-primary hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low transition-colors duration-state-change">
      <div class="flex flex-wrap items-center justify-between gap-gutter-sm mb-gutter-xs">
        <div class="flex items-center gap-gutter-sm">
          <span class="inline-flex items-center justify-center w-6 h-6 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container font-mono text-mono-sm tabular-nums">${index + 1}</span>
          <h3 class="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">${escapeHtml(theme.name || 'Theme')}</h3>
        </div>
        <div class="flex items-center gap-gutter-md">
          <span class="font-mono text-mono-md text-light-on-surface dark:text-dark-on-surface tabular-nums">${formatNumber(theme.mention_count)} reviews (${sharePct})</span>
          <span class="inline-flex items-center gap-gutter-xs px-gutter-sm py-0.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">${rating}★</span>
        </div>
      </div>
      <p class="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant mb-gutter-sm text-pretty">
        ${formatNumber(theme.negative_review_count)} negative reviews · ${formatNumber(theme.recent_week_count)} in the most recent week
      </p>
      ${renderSentimentBar(theme)}
    </a>`
}

function renderQuoteCard(quote, pulse, { compact = false } = {}) {
  const band = ratingBand(quote.rating)
  const tone = ratingToneClass(band.key)
  const themeLabel =
    quote.theme_name || themeNameById(pulse, quote.theme_id) || 'Unassigned theme'
  const stars = quote.rating != null ? `${formatRating(quote.rating)}★` : '—★'
  const themeHref = quote.theme_id
    ? `./quotes.html?theme=${encodeURIComponent(quote.theme_id)}`
    : './quotes.html'
  return `
    <article data-theme="${escapeHtml(quote.theme_id || '')}" data-rating="${band.key}" class="quote-card bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border border-light-outline-variant dark:border-dark-outline-variant rounded-md p-gutter-md flex flex-col justify-between gap-gutter-md ${compact ? 'h-full' : ''}">
      <div class="flex items-center justify-between gap-gutter-sm">
        <span class="font-mono text-mono-sm ${tone} tabular-nums">${stars} · ${band.label}</span>
        <span class="px-gutter-sm py-0.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Verbatim</span>
      </div>
      <blockquote class="font-body text-body-md text-light-on-surface dark:text-dark-on-surface text-pretty">“${escapeHtml(quote.text || '')}”</blockquote>
      <a href="${themeHref}" class="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline">${escapeHtml(themeLabel)}${compact ? ' →' : ''}</a>
    </article>`
}

function renderActionCard(action, pulse, theme) {
  const owner = parseOwner(action.text)
  const title = actionTitle(action.text)
  const themeLabel =
    action.theme_name ||
    theme?.name ||
    themeNameById(pulse, action.theme_id) ||
    'Theme'
  const impact = theme
    ? `Impact: ${formatNumber(theme.mention_count)} reviews (${formatPct(theme.share)})`
    : 'From latest pulse'
  return `
    <article class="bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border-2 border-light-primary dark:border-dark-primary rounded-md p-gutter-md flex flex-col justify-between gap-gutter-md h-full">
      <header class="flex items-center justify-between gap-gutter-sm">
        <span class="inline-flex items-center px-gutter-sm py-gutter-xs rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container font-label text-label-sm">${escapeHtml(owner)}</span>
        <span class="px-gutter-sm py-0.5 rounded-full bg-warning-container text-on-warning-container font-label text-label-sm">Proposed</span>
      </header>
      <div class="flex flex-col gap-gutter-xs">
        <h3 class="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">${escapeHtml(title)}</h3>
        <p class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">${escapeHtml(action.text || '')}</p>
        <span class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">${escapeHtml(impact)}</span>
      </div>
      <footer class="pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between">
        <span class="font-label text-label-sm text-light-primary dark:text-dark-primary">${escapeHtml(themeLabel)}</span>
      </footer>
    </article>`
}

function applyDashboard(pulse) {
  if (!pulse) return
  applyPeriod(pulse)

  const reviewCount = Number(pulse.review_count) || 0
  const negative = Number(pulse.negative_review_count) || 0
  const themes = pulse.themes || []
  const top = pulse.top_themes?.length ? pulse.top_themes : themes.slice(0, 3)
  const topShare = top[0]

  setText('[data-bind="review-count"]', formatNumber(reviewCount))
  setText('[data-bind="average-rating"]', formatRating(pulse.average_rating))
  setText('[data-bind="negative-count"]', formatNumber(negative))
  setText('[data-bind="themes-covered"]', formatNumber(themes.length))
  setText('[data-bind="window-label"]', windowLabel(pulse))

  const negPct = reviewCount ? `${((negative / reviewCount) * 100).toFixed(1)}% of total` : '—'
  setText('[data-bind="negative-share"]', negPct)

  if (topShare) {
    setText('[data-bind="top-theme-share"]', formatPct(topShare.share))
    setText('[data-bind="top-theme-name"]', topShare.name || '—')
  }

  const topShareSum = top.reduce((sum, t) => sum + (Number(t.share) || 0), 0)
  setText(
    '[data-bind="top-themes-caption"]',
    `Top ${top.length} ranked themes by review volume (${formatPct(topShareSum)} of all feedback)`,
  )
  setText('[data-bind="all-themes-link"]', `All ${themes.length || 0} themes`)

  const status = String(pulse.delivery_status || '')
  setText(
    '[data-bind="run-status"]',
    status.includes('fail') ? 'Last run: Needs review' : 'Last run: Success',
  )

  const docsEl = $('[data-bind="docs-status"]')
  if (docsEl) {
    docsEl.textContent = Boolean(pulse.doc_link) || status.includes('docs') ? 'Docs updated' : 'Docs pending'
  }
  const mailEl = $('[data-bind="mail-status"]')
  if (mailEl) {
    mailEl.textContent =
      Boolean(pulse.email_message_id) || status.includes('email') ? 'Gmail sent' : 'Gmail pending'
  }

  const docLink = $('[data-bind="doc-link"]')
  if (docLink && pulse.doc_link) {
    docLink.setAttribute('href', pulse.doc_link)
    docLink.setAttribute('target', '_blank')
    docLink.setAttribute('rel', 'noopener noreferrer')
  }

  const themesList = $('[data-bind="top-themes-list"]')
  if (themesList) {
    themesList.innerHTML = top.length
      ? top.map((theme, index) => renderTopThemeCard(theme, index)).join('')
      : `<p class="font-body text-body-md text-light-on-surface-variant">No themes for this date range.</p>`
  }

  const ratingAside = $('[data-bind="rating-distribution"]')
  if (ratingAside) {
    const dist = Array.isArray(pulse.rating_distribution) ? pulse.rating_distribution : []
    const rated = dist.reduce((sum, row) => sum + (Number(row.count) || 0), 0)
    const colors = {
      5: 'bg-light-primary',
      4: 'bg-groww-mint',
      3: 'bg-warning',
      2: 'bg-light-tertiary',
      1: 'bg-light-error',
    }
    const rows =
      dist.length > 0
        ? dist
            .map((row) => {
              const pct = Math.round((Number(row.share) || 0) * 100)
              return `
              <div class="grid grid-cols-12 items-center gap-gutter-sm">
                <span class="col-span-2 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">${row.stars}★</span>
                <div class="col-span-7 h-2.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container overflow-hidden">
                  <div class="h-full ${colors[row.stars] || 'bg-light-primary'} rounded-full" style="width: ${pct}%"></div>
                </div>
                <span class="col-span-3 text-right font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">${formatNumber(row.count)} (${pct}%)</span>
              </div>`
            })
            .join('')
        : `<p class="font-body text-body-sm text-light-on-surface-variant">Rating breakdown unavailable for this run. Re-run the pulse to refresh.</p>`

    ratingAside.innerHTML = `
      <div>
        <h2 class="font-headline text-headline-sm text-light-on-surface dark:text-dark-on-surface">Rating distribution</h2>
        <p class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${formatNumber(rated || reviewCount)} reviews across 1★–5★</p>
      </div>
      <div class="flex flex-col gap-gutter-sm">${rows}</div>
      <div class="pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between">
        <span class="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">${windowLabel(pulse)}</span>
        <span class="font-mono text-mono-sm text-light-error dark:text-dark-error tabular-nums">${negPct}</span>
      </div>`
  }

  const quotesPreview = $('[data-bind="quotes-preview"]')
  if (quotesPreview) {
    const quotes = (pulse.quotes || []).slice(0, 3)
    quotesPreview.innerHTML = quotes.length
      ? quotes.map((q) => renderQuoteCard(q, pulse, { compact: true })).join('')
      : `<p class="font-body text-body-md text-light-on-surface-variant">No quotes for this date range.</p>`
  }

  const actionsPreview = $('[data-bind="actions-preview"]')
  if (actionsPreview) {
    const actions = (pulse.actions || []).slice(0, 3)
    const themeById = Object.fromEntries(themes.map((t) => [t.theme_id, t]))
    actionsPreview.innerHTML = actions.length
      ? actions
          .map((action) => renderActionCard(action, pulse, themeById[action.theme_id]))
          .join('')
      : `<p class="font-body text-body-md text-light-on-surface-variant">No actions for this date range.</p>`
  }
}

let themesPageState = null

function applyThemesPage(pulse) {
  const tbody = $('#themes-tbody') || $('[data-bind="themes-tbody"]')
  if (!tbody) return

  if (!themesPageState || themesPageState.pulse !== pulse) {
    themesPageState = {
      pulse,
      themes: [...(pulse.themes || [])].sort(
        (a, b) => (Number(a.rank) || 99) - (Number(b.rank) || 99),
      ),
      sortWired: false,
    }
  }

  const themes = themesPageState.themes
  if (!themes.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="px-gutter-md py-gutter-md font-body text-body-md text-light-on-surface-variant">No themes for this date range.</td></tr>`
    return
  }

  const drawer = {
    title: $('#drawer-title'),
    volume: $('#drawer-volume'),
    rating: $('#drawer-rating'),
    quote: $('#drawer-quote'),
    action: $('#drawer-action'),
    keywords: $('#drawer-keywords'),
  }

  const quotesByTheme = {}
  for (const quote of pulse.quotes || []) {
    const key = quote.theme_id || ''
    if (!quotesByTheme[key]) quotesByTheme[key] = []
    quotesByTheme[key].push(quote)
  }
  const actionsByTheme = {}
  for (const action of pulse.actions || []) {
    const key = action.theme_id || ''
    if (!actionsByTheme[key]) actionsByTheme[key] = []
    actionsByTheme[key].push(action)
  }

  function fillDrawer(theme) {
    if (!theme || !drawer.title) return
    const negPct = Math.round(negShare(theme) * 100)
    drawer.title.textContent = theme.name || 'Theme'
    if (drawer.volume) {
      drawer.volume.textContent = `${formatNumber(theme.mention_count)} (${formatPct(theme.share)})`
    }
    if (drawer.rating) drawer.rating.textContent = `${formatRating(theme.average_rating)}★`
    const quote = (quotesByTheme[theme.theme_id] || [])[0]
    if (drawer.quote) {
      drawer.quote.textContent = quote
        ? `“${quote.text}” (${quote.rating != null ? `${formatRating(quote.rating)}★` : '—'})`
        : 'No sample quote for this theme in the current window.'
    }
    const action = (actionsByTheme[theme.theme_id] || [])[0]
    if (drawer.action) {
      drawer.action.textContent = action?.text || 'No suggested action tied to this theme yet.'
    }
    if (drawer.keywords) {
      drawer.keywords.innerHTML = `
        <span class="px-gutter-sm py-0.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container font-mono text-mono-sm">${formatNumber(theme.mention_count)} mentions</span>
        <span class="px-gutter-sm py-0.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container font-mono text-mono-sm">${negPct}% negative</span>
        <span class="px-gutter-sm py-0.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container font-mono text-mono-sm">${formatNumber(theme.recent_week_count)} recent-week</span>`
    }
  }

  function renderRows(selectedId) {
    tbody.innerHTML = themes
      .map((theme, index) => {
        const selected = selectedId
          ? theme.theme_id === selectedId
          : index === 0
        const negPct = Math.round(negShare(theme) * 100)
        return `
      <tr data-theme-id="${escapeHtml(theme.theme_id)}" ${selected ? 'aria-selected="true"' : ''} class="theme-row ${selected ? 'bg-light-surface-container-low dark:bg-dark-surface-container-low' : 'hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low'} cursor-pointer transition-colors duration-state-change">
        <td class="px-gutter-md py-gutter-md">
          <div class="flex flex-col">
            <span class="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">${escapeHtml(theme.name || '')}</span>
            <span class="font-label text-label-sm text-light-primary dark:text-dark-primary">${theme.rank <= 3 ? `Top ${theme.rank} · Highlighted` : `Rank ${theme.rank || index + 1}`}</span>
          </div>
        </td>
        <td class="px-gutter-md py-gutter-md font-mono text-mono-md text-light-on-surface dark:text-dark-on-surface tabular-nums">${formatNumber(theme.mention_count)} (${formatPct(theme.share)})</td>
        <td class="px-gutter-md py-gutter-md font-mono text-mono-md text-light-on-surface dark:text-dark-on-surface tabular-nums">${formatRating(theme.average_rating)}★</td>
        <td class="px-gutter-md py-gutter-md font-mono text-mono-md text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">${negPct}%</td>
      </tr>`
      })
      .join('')

    $$('.theme-row', tbody).forEach((row) => {
      row.addEventListener('click', () => {
        const theme = themes.find((t) => t.theme_id === row.getAttribute('data-theme-id'))
        renderRows(theme?.theme_id)
        fillDrawer(theme)
      })
    })
  }

  const params = new URLSearchParams(window.location.search)
  const wanted = params.get('theme')
  const initial = themes.find((t) => t.theme_id === wanted) || themes[0]
  renderRows(initial?.theme_id)
  fillDrawer(initial)

  if (!themesPageState.sortWired) {
    themesPageState.sortWired = true
    $$('.sort-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const sort = btn.dataset.sort
        if (sort === 'rating') {
          themesPageState.themes.sort(
            (a, b) => (Number(b.average_rating) || 0) - (Number(a.average_rating) || 0),
          )
        } else if (sort === 'negatives') {
          themesPageState.themes.sort((a, b) => negShare(b) - negShare(a))
        } else {
          themesPageState.themes.sort(
            (a, b) => (Number(b.mention_count) || 0) - (Number(a.mention_count) || 0),
          )
        }
        const selected = $('[aria-selected="true"]', tbody)?.getAttribute('data-theme-id')
        renderRows(selected || themesPageState.themes[0]?.theme_id)
        const theme = themesPageState.themes.find((t) => t.theme_id === selected) || themesPageState.themes[0]
        fillDrawer(theme)
      })
    })
  }
}

function applyQuotesPage(pulse) {
  const grid = $('#quotes-grid') || $('[data-bind="quotes-grid"]')
  if (!grid) return

  const themes = pulse.themes || []
  const quotes = pulse.quotes || []
  const themeFilter = $('#filter-theme')
  if (themeFilter) {
    themeFilter.innerHTML = [
      `<option value="all">All themes (${themes.length})</option>`,
      ...themes.map(
        (t) => `<option value="${escapeHtml(t.theme_id)}">${escapeHtml(t.name)}</option>`,
      ),
    ].join('')
  }

  const periodFilter = $('#filter-period')
  if (periodFilter) {
    periodFilter.innerHTML = `<option value="current">${escapeHtml(windowLabel(pulse))}</option>`
  }

  function render() {
    const themeValue = themeFilter?.value || 'all'
    const ratingValue = $('#filter-rating')?.value || 'all'
    const filtered = quotes.filter((quote) => {
      const band = ratingBand(quote.rating).key
      const themeOk = themeValue === 'all' || quote.theme_id === themeValue
      const ratingOk = ratingValue === 'all' || band === ratingValue
      return themeOk && ratingOk
    })
    grid.innerHTML = filtered.length
      ? filtered.map((q) => renderQuoteCard(q, pulse)).join('')
      : ''
    const empty = $('#quotes-empty')
    if (empty) empty.hidden = filtered.length > 0
  }

  grid.innerHTML = quotes.length
    ? quotes.map((q) => renderQuoteCard(q, pulse)).join('')
    : ''
  const empty = $('#quotes-empty')
  if (empty) empty.hidden = quotes.length > 0

  themeFilter?.addEventListener('change', render)
  $('#filter-rating')?.addEventListener('change', render)
  $('#reset-filters-btn')?.addEventListener('click', () => {
    if (themeFilter) themeFilter.value = 'all'
    const rating = $('#filter-rating')
    if (rating) rating.value = 'all'
    render()
  })

  const wanted = new URLSearchParams(window.location.search).get('theme')
  if (wanted && themeFilter) {
    themeFilter.value = wanted
    render()
  }
}

function applyActionsPage(pulse) {
  const grid = $('[data-bind="actions-grid"]')
  if (!grid) return
  const actions = pulse.actions || []
  const themeById = Object.fromEntries((pulse.themes || []).map((t) => [t.theme_id, t]))
  grid.innerHTML = actions.length
    ? actions.map((action) => renderActionCard(action, pulse, themeById[action.theme_id])).join('')
    : `<p class="font-body text-body-md text-light-on-surface-variant">No actions for this date range. Apply a range and run the pulse.</p>`

  const backlog = $('[data-bind="actions-backlog"]')
  if (backlog) {
    backlog.innerHTML = `<tr><td colspan="4" class="px-gutter-md py-gutter-md font-body text-body-md text-light-on-surface-variant">Prior backlog is not stored yet — only the latest pulse actions are shown above.</td></tr>`
  }
}

function applyWeeklyPulse(pulse) {
  setText('[data-bind="word-count"]', `${pulse.word_count || 0} / 250 words`)
  const article = $('main article')
  if (!article) return
  if (pulse.body) {
    article.innerHTML = `<pre class="whitespace-pre-wrap font-body text-body-md text-light-on-surface dark:text-dark-on-surface">${escapeHtml(pulse.body)}</pre>`
  } else {
    article.innerHTML = `<p class="font-body text-body-md text-light-on-surface-variant">No pulse memo for this date range yet.</p>`
  }
}

async function hydrateSharedPulse() {
  try {
    const pulse = await fetchLatestPulse()
    applyPeriod(pulse)
    const page = document.body.dataset.page
    if (page === 'dashboard') applyDashboard(pulse)
    if (page === 'weekly-pulse') applyWeeklyPulse(pulse)
    if (page === 'themes') applyThemesPage(pulse)
    if (page === 'quotes') applyQuotesPage(pulse)
    if (page === 'actions') applyActionsPage(pulse)

    const banner = $('[data-bind="api-status"]')
    if (banner) {
      banner.textContent = 'Live data from API'
      banner.classList.remove('hidden')
    }
  } catch (err) {
    const banner = $('[data-bind="api-status"]')
    if (banner) {
      banner.textContent = `Showing empty state — API offline (${err.message})`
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
    const succeeded = runs.filter((r) => r.status === 'succeeded').length
    const rateEl = $('[data-bind="success-rate"]')
    if (rateEl) {
      rateEl.textContent = runs.length
        ? `${((succeeded / runs.length) * 100).toFixed(1)}% (${succeeded}/${runs.length})`
        : 'No runs yet'
    }
    if (!runs.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="px-gutter-md py-gutter-md font-body text-body-md text-light-on-surface-variant">No runs yet. Apply a date range to start one.</td></tr>`
      return
    }
    tbody.innerHTML = runs
      .map((run) => {
        const when = (run.created_at || '').slice(0, 10) || '—'
        const rangeLabel =
          run.period_start && run.period_end
            ? `${run.period_start} → ${run.period_end}`
            : `${run.weeks || '—'} wks`
        const status = run.status || '—'
        const statusClass =
          status === 'succeeded'
            ? 'bg-success-container text-on-success-container'
            : status === 'failed'
              ? 'bg-light-error-container text-light-on-error-container'
              : 'bg-warning-container text-on-warning-container'
        return `<tr class="border-b border-light-outline-variant/60">
          <td class="px-gutter-md py-gutter-md font-mono text-mono-md">${when}</td>
          <td class="px-gutter-md py-gutter-md">${rangeLabel}</td>
          <td class="px-gutter-md py-gutter-md">${formatNumber(run.review_count)}</td>
          <td class="px-gutter-md py-gutter-md"><span class="px-gutter-sm py-0.5 rounded-full ${statusClass} font-label text-label-sm">${status}</span></td>
          <td class="px-gutter-md py-gutter-md">${run.delivery_status || '—'}</td>
        </tr>`
      })
      .join('')
  } catch {
    tbody.innerHTML = `<tr><td colspan="5" class="px-gutter-md py-gutter-md font-body text-body-md text-light-on-surface-variant">Could not load run history.</td></tr>`
  }
}

wireWeekFilter()
wireRunButtons()
wireEmailButtons()
hydrateSharedPulse()
hydrateHistory()
