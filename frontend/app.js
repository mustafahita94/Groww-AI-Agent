import { PULSE_CONFIG } from './config.js'
import {
  fetchFallbackPulse,
  fetchLatestPulse,
  fetchRun,
  fetchRuns,
  formatNumber,
  formatPct,
  formatRating,
  sendPulseEmail,
  startRun,
  warmApi,
} from './api.js'
import {
  isoToday as sharedIsoToday,
  isoWeeksAgo as sharedIsoWeeksAgo,
  pulseMatchesRange as sharedPulseMatchesRange,
  runPayloadFromRange as sharedRunPayloadFromRange,
} from './range-math.js'

const WEEK_OPTIONS = PULSE_CONFIG.weekOptions || [2, 4, 6, 8, 10, 12]
const RANGE_STORAGE_KEY = PULSE_CONFIG.rangeStorageKey || 'pulse_date_range'
const FIRST_VISIT_KEY = PULSE_CONFIG.firstVisitStorageKey || 'pulse_default_loaded'
const OWNERS = ['Product', 'Growth', 'Support']

let activeRunId = null
let loadInFlight = false
/** Window the user asked for (may still be running). */
let desiredRange = null
/** Window + pulse currently painted on screen — chip/labels/metrics stay locked here until the next matching pulse is ready. */
let displayedRange = null
let displayedPulse = null

function commitPulseAndRange(pulse, range, { bannerText } = {}) {
  if (!pulse || !range) return
  desiredRange = range
  displayedRange = range
  displayedPulse = pulse
  persistRange(range)
  syncRangeControls(range)
  applyPulseToPage(pulse, {
    bannerText:
      bannerText ??
      (isPlaceholderPulse(pulse)
        ? undefined
        : `Live ${pulse.window_weeks}-week analysis (${formatNumber(pulse.review_count)} reviews)`),
    syncFilter: false,
  })
}

function restoreDisplayedControls() {
  // While a switch is in flight, keep the chip on the requested window so 2w→4w
  // does not visually snap back. Metrics still come from displayedPulse.
  if (loadInFlight && desiredRange) {
    syncRangeControls(desiredRange)
    return
  }
  if (displayedRange) {
    syncRangeControls(displayedRange)
    return
  }
  if (desiredRange) syncRangeControls(desiredRange)
}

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
  return sharedIsoToday()
}

function isoWeeksAgo(weeks) {
  return sharedIsoWeeksAgo(weeks)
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

function normalizeRange(raw) {
  if (!raw || typeof raw !== 'object') return null
  const weeks = Number(raw.weeks ?? raw.mode)
  if (!WEEK_OPTIONS.includes(weeks)) return null
  return {
    mode: String(weeks),
    weeks,
    period_start: raw.period_start || isoWeeksAgo(weeks),
    period_end: raw.period_end || isoToday(),
  }
}

function defaultRange() {
  const weeks = Number(PULSE_CONFIG.defaultWeeks) || 2
  return {
    mode: String(weeks),
    weeks,
    period_start: isoWeeksAgo(weeks),
    period_end: isoToday(),
  }
}

/** Preferred window across pages: in-memory → localStorage → default. Never trust HTML chip defaults. */
function preferredRange() {
  return (
    normalizeRange(desiredRange) ||
    normalizeRange(displayedRange) ||
    normalizeRange(loadStoredRange()) ||
    defaultRange()
  )
}

function hasCompletedDefaultLoad() {
  try {
    return localStorage.getItem(FIRST_VISIT_KEY) === '1'
  } catch {
    return false
  }
}

function markDefaultLoadComplete() {
  try {
    localStorage.setItem(FIRST_VISIT_KEY, '1')
  } catch {
    /* ignore */
  }
}

function isPlaceholderPulse(pulse) {
  return Boolean(pulse?._from_ui_fallback || pulse?.is_demo_fixture)
}

function matchesDefaultWindow(pulse) {
  return Number(pulse?.window_weeks) === Number(PULSE_CONFIG.defaultWeeks)
}

function pulseHasThemes(pulse) {
  return Array.isArray(pulse?.themes) && pulse.themes.length > 0
}

function pulseMatchesRange(pulse, range) {
  return sharedPulseMatchesRange(pulse, range, {
    defaultWeeks: PULSE_CONFIG.defaultWeeks,
    isPlaceholder: isPlaceholderPulse(pulse),
  })
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function fetchPulseMatchingRange(range, { attempts = 6, delayMs = 800 } = {}) {
  let last = null
  for (let i = 0; i < attempts; i += 1) {
    last = await fetchLatestPulse({
      allowFallback: false,
      weeks: range?.weeks,
      period_start: range?.period_start,
      period_end: range?.period_end,
    })
    if (pulseMatchesRange(last, range)) return last
    // Also try unscoped latest in case the cache write just promoted it.
    if (range?.weeks) {
      const latest = await fetchLatestPulse({ allowFallback: false })
      if (pulseMatchesRange(latest, range)) return latest
      last = latest
    }
    if (i < attempts - 1) await sleep(delayMs)
  }
  return last
}

function selectedWeeksFromControls() {
  const pressed = $('[data-bind="week-chip"][aria-pressed="true"]')
  if (pressed) {
    const weeks = Number(pressed.dataset.weeks)
    if (WEEK_OPTIONS.includes(weeks)) return weeks
  }
  const select = $('select[data-bind="week-filter"]')
  if (select) {
    const weeks = Number(select.value)
    if (WEEK_OPTIONS.includes(weeks)) return weeks
  }
  return null
}

function selectedRange({ preferUi = false } = {}) {
  // Fresh HTML pages always paint 2w as pressed — that must not override the
  // user's saved window when navigating between tabs.
  if (preferUi) {
    const weeksFromUi = selectedWeeksFromControls()
    if (WEEK_OPTIONS.includes(weeksFromUi)) {
      return {
        mode: String(weeksFromUi),
        weeks: weeksFromUi,
        period_start: isoWeeksAgo(weeksFromUi),
        period_end: isoToday(),
      }
    }
  }
  return preferredRange()
}

function setLoadStatus(message) {
  const text = message || 'Ready'
  const busy = /analyz|running|updating|loading/i.test(text)
  $$('[data-bind="load-status"]').forEach((el) => {
    el.textContent = text
    el.classList.toggle('bg-warning-container', busy)
    el.classList.toggle('text-on-warning-container', busy)
    el.classList.toggle('bg-success-container', !busy)
    el.classList.toggle('text-on-success-container', !busy)
  })
}

function setWeekControlsBusy(busy) {
  $$('[data-bind="week-chip"]').forEach((el) => {
    el.disabled = Boolean(busy)
  })
  $$('select[data-bind="week-filter"]').forEach((el) => {
    el.disabled = Boolean(busy)
  })
  $$('[data-action="run-pulse"]').forEach((el) => {
    el.setAttribute('aria-busy', busy ? 'true' : 'false')
    if ('disabled' in el) el.disabled = Boolean(busy)
  })
}

function syncRangeControls(range) {
  const weeks = String(range.weeks || range.mode || PULSE_CONFIG.defaultWeeks)
  $$('select[data-bind="week-filter"]').forEach((el) => {
    el.value = weeks
  })
  $$('[data-bind="week-chip"]').forEach((el) => {
    const active = String(el.dataset.weeks) === weeks
    el.setAttribute('aria-pressed', active ? 'true' : 'false')
    el.classList.toggle('bg-light-primary', active)
    el.classList.toggle('dark:bg-dark-primary', active)
    el.classList.toggle('text-light-on-primary', active)
    el.classList.toggle('dark:text-dark-on-primary', active)
    el.classList.toggle('bg-light-surface-container-lowest', !active)
    el.classList.toggle('dark:bg-dark-surface-container-lowest', !active)
    el.classList.toggle('text-light-on-surface', !active)
    el.classList.toggle('dark:text-dark-on-surface', !active)
  })
  $$('[data-action="run-pulse"]').forEach((el) => {
    el.dataset.weeks = weeks
    el.dataset.periodStart = range.period_start || ''
    el.dataset.periodEnd = range.period_end || ''
  })
}

function runPayloadFromRange(range, extras = {}) {
  const weeks = Number(range.weeks) || Number(PULSE_CONFIG.defaultWeeks)
  // Always send an explicit date window so every chip (2w–12w) uses the same
  // custom-range path and pulse.window_weeks matches the selected chip.
  return sharedRunPayloadFromRange(
    {
      weeks,
      period_start: range.period_start,
      period_end: range.period_end,
    },
    extras,
  )
}

function showEmptyDashboard(message) {
  const text = message || 'Pick a week window to load themes.'
  setText('[data-bind="top-themes-caption"]', text)
  setText('[data-bind="run-status"]', 'Analyzing…')
  const themesList = $('[data-bind="top-themes-list"]')
  if (themesList) {
    themesList.innerHTML = `<p class="font-body text-body-md text-light-on-surface-variant">${escapeHtml(text)}</p>`
  }
  const ratingAside = $('[data-bind="rating-distribution"]')
  if (ratingAside) {
    ratingAside.innerHTML = `<p class="font-body text-body-sm text-light-on-surface-variant">${escapeHtml(text)}</p>`
  }
  const quotesPreview = $('[data-bind="quotes-preview"]')
  if (quotesPreview) {
    quotesPreview.innerHTML = `<p class="font-body text-body-md text-light-on-surface-variant">${escapeHtml(text)}</p>`
  }
  const actionsPreview = $('[data-bind="actions-preview"]')
  if (actionsPreview) {
    actionsPreview.innerHTML = `<p class="font-body text-body-md text-light-on-surface-variant">${escapeHtml(text)}</p>`
  }
  const themesTbody = $('#themes-tbody') || $('[data-bind="themes-tbody"]')
  if (themesTbody) {
    themesTbody.innerHTML = `<tr><td colspan="5" class="px-gutter-md py-gutter-md font-body text-body-md text-light-on-surface-variant">${escapeHtml(text)}</td></tr>`
  }
  const themesRadar = $('[data-bind="themes-radar"]')
  if (themesRadar) {
    themesRadar.innerHTML = `<p class="font-body text-body-md text-light-on-surface-variant">${escapeHtml(text)}</p>`
  }
  const quotesGrid = $('#quotes-grid') || $('[data-bind="quotes-grid"]')
  if (quotesGrid) {
    quotesGrid.innerHTML = `<p class="font-body text-body-md text-light-on-surface-variant">${escapeHtml(text)}</p>`
  }
  const actionsGrid = $('[data-bind="actions-grid"]')
  if (actionsGrid) {
    actionsGrid.innerHTML = `<p class="font-body text-body-md text-light-on-surface-variant">${escapeHtml(text)}</p>`
  }
}

async function finishSucceededRun(expectedRange = null) {
  setLoadStatus('Updating dashboard…')
  try {
    const pulse = expectedRange
      ? await fetchPulseMatchingRange(expectedRange, { attempts: 8, delayMs: 400 })
      : await fetchLatestPulse({ allowFallback: false })
    if (expectedRange && !pulseMatchesRange(pulse, expectedRange)) {
      const msg = `Run finished but latest pulse is still ${pulse?.window_weeks || '—'} wks (wanted ${expectedRange.weeks}). Try Refresh.`
      setLoadStatus(msg)
      if (expectedRange) syncRangeControls(expectedRange)
      else restoreDisplayedControls()
      if (!displayedPulse) showEmptyDashboard(msg)
      return false
    }
    commitPulseAndRange(
      pulse,
      expectedRange || {
        mode: String(pulse.window_weeks),
        weeks: Number(pulse.window_weeks),
        period_start: pulse.period_start,
        period_end: pulse.period_end,
      },
    )
    setLoadStatus('Ready')
    return true
  } catch (err) {
    const msg = err.message || 'Could not load the finished analysis'
    setLoadStatus(msg)
    if (expectedRange) syncRangeControls(expectedRange)
    else restoreDisplayedControls()
    if (!displayedPulse) showEmptyDashboard(msg)
    return false
  }
}

async function pollRun(runId, expectedRange = null) {
  activeRunId = runId
  let attempts = 0
  const tick = async (resolve) => {
    attempts += 1
    try {
      const row = await fetchRun(runId)
      updateNewRunFromRow(row)
      if (row.status === 'succeeded' || row.status === 'failed') {
        if (activeRunId === runId) activeRunId = null
        if (row.status === 'succeeded') {
          await finishSucceededRun(expectedRange)
          setWeekControlsBusy(false)
          loadInFlight = false
          resolve(true)
          return true
        }
        const reason = row.reason || 'Run failed'
        const weeksLabel = expectedRange?.weeks || 'selected'
        setLoadStatus(`${weeksLabel}w analysis failed: ${reason}`)
        if (expectedRange) syncRangeControls(expectedRange)
        else restoreDisplayedControls()
        const banner = $('[data-bind="api-status"]')
        if (banner) {
          banner.textContent = displayedPulse
            ? `${weeksLabel}w analysis failed — still showing the previous pulse. ${reason}`
            : `${weeksLabel}w analysis failed: ${reason}`
          banner.classList.remove('hidden')
        }
        if (!displayedPulse) showEmptyDashboard(reason)
        setWeekControlsBusy(false)
        loadInFlight = false
        resolve(false)
        return true
      }
      // Stuck in queued with no progress — don't wait the full 5 minutes.
      if (row.status === 'queued' && attempts >= 8) {
        if (activeRunId === runId) activeRunId = null
        setLoadStatus('Analysis never started — try again')
        setNewRunElapsed('Never started')
        restoreDisplayedControls()
        setWeekControlsBusy(false)
        loadInFlight = false
        resolve(false)
        return true
      }
    } catch {
      /* keep polling briefly */
    }
    if (attempts > 60) {
      if (activeRunId === runId) activeRunId = null
      setLoadStatus('Timed out — try again')
      restoreDisplayedControls()
      setWeekControlsBusy(false)
      loadInFlight = false
      resolve(false)
      return true
    }
    return false
  }

  return new Promise((resolve) => {
    // Check immediately so cache hits / fast runs don't wait 2.5s.
    tick(resolve).then((done) => {
      if (done) return
      const timer = setInterval(async () => {
        if (await tick(resolve)) clearInterval(timer)
      }, 1500)
    })
  })
}

async function triggerRangeRun(
  range,
  { publishDocs = false, sendEmail = false, clearDashboard = false, fast = true } = {},
) {
  if (loadInFlight) return null
  loadInFlight = true
  desiredRange = range
  // Persist immediately so other tabs keep the chosen window even mid-run.
  persistRange(range)
  // Highlight the requested chip immediately (2w→4w must not snap back).
  // Metrics/labels stay on displayedPulse until the matching pulse commits.
  syncRangeControls(range)
  setWeekControlsBusy(true)
  setLoadStatus(`Analyzing last ${range.weeks} week${range.weeks === 1 ? '' : 's'}…`)
  const banner = $('[data-bind="api-status"]')
  if (banner) {
    banner.textContent = displayedPulse
      ? `Switching to ${range.weeks}-week analysis — current pulse stays until the new one is ready…`
      : `Starting ${range.weeks}-week analysis…`
    banner.classList.remove('hidden')
  }
  if (clearDashboard || !displayedPulse) {
    showEmptyDashboard(
      fast
        ? `Analyzing last ${range.weeks} weeks — usually a few seconds…`
        : `Analyzing last ${range.weeks} weeks — this can take 1–2 minutes (LLM + clustering).`,
    )
  }
  try {
    // Instant path: paint a previously computed window without re-running.
    if (fast && !publishDocs && !sendEmail) {
      try {
        const cached = await fetchLatestPulse({
          allowFallback: false,
          weeks: range.weeks,
          period_start: range.period_start,
          period_end: range.period_end,
        })
        if (pulseMatchesRange(cached, range)) {
          commitPulseAndRange(cached, range, {
            bannerText: `Cached ${range.weeks}-week analysis (${formatNumber(cached.review_count)} reviews)`,
          })
          setLoadStatus('Ready')
          setWeekControlsBusy(false)
          loadInFlight = false
          return { id: null, status: 'succeeded', cached: true, weeks: range.weeks }
        }
      } catch {
        /* cache miss — start a fast local run */
      }
    }

    warmApi({ onStatus: setLoadStatus }).catch(() => {})
    setLoadStatus(`Starting analysis (${range.weeks} wks)…`)
    const result = await startRun(
      runPayloadFromRange(range, {
        publish_docs: publishDocs,
        send_email: sendEmail,
        fast: Boolean(fast) && !publishDocs && !sendEmail,
      }),
    )
    // Inline / cached fast responses include the pulse — paint immediately.
    if (result?.status === 'succeeded') {
      if (result.pulse && pulseMatchesRange(result.pulse, range)) {
        commitPulseAndRange(result.pulse, range, {
          bannerText: result.cached
            ? `Cached ${range.weeks}-week analysis (${formatNumber(result.pulse.review_count)} reviews)`
            : `Live ${range.weeks}-week analysis (${formatNumber(result.pulse.review_count)} reviews)`,
        })
        setLoadStatus('Ready')
      } else {
        await finishSucceededRun(range)
      }
      setWeekControlsBusy(false)
      loadInFlight = false
      return result
    }
    if (result?.status === 'failed') {
      const reason = result.reason || 'Analysis failed'
      setLoadStatus(`${range.weeks}w analysis failed: ${reason}`)
      restoreDisplayedControls()
      if (!displayedPulse) showEmptyDashboard(reason)
      setWeekControlsBusy(false)
      loadInFlight = false
      return result
    }
    setLoadStatus(
      fast
        ? `Building ${range.weeks}-week themes…`
        : `Running ${range.weeks}-week pipeline…`,
    )
    await pollRun(result.id, range)
    return result
  } catch (err) {
    const message = err.message || 'Could not start analysis'
    setLoadStatus(message)
    restoreDisplayedControls()
    if (!displayedPulse) showEmptyDashboard(message)
    setWeekControlsBusy(false)
    loadInFlight = false
    throw err
  }
}

const NEW_RUN_STEPS = [
  'ingest',
  'sanitize',
  'cluster',
  'compose',
  'validate',
  'docs',
  'gmail',
]

function stageToStepIndex(stage) {
  const key = String(stage || '').toLowerCase()
  if (!key || key === 'queued' || key === 'pipeline' || key === 'api') return 0
  if (key === 'window' || key === 'rank' || key === 'quotes') return 2
  if (key === 'cache' || key === 'complete' || key === 'done') return NEW_RUN_STEPS.length
  const idx = NEW_RUN_STEPS.indexOf(key)
  return idx >= 0 ? idx : 0
}

function setNewRunElapsed(text) {
  const el = $('[data-bind="new-run-elapsed"]')
  if (el) el.textContent = text
}

function renderNewRunSteps({ activeIndex = -1, done = false, failedStage = null, meta = {} } = {}) {
  if (document.body.dataset.page !== 'new-run') return
  $$('[data-bind="new-run-steps"] [data-step]').forEach((row) => {
    const step = row.dataset.step
    const index = NEW_RUN_STEPS.indexOf(step)
    const icon = row.querySelector('[data-bind="step-icon"]')
    const metaEl = row.querySelector('[data-bind="step-meta"]')
    let state = 'waiting'
    if (done || (activeIndex >= 0 && index < activeIndex)) state = 'done'
    else if (failedStage && step === failedStage) state = 'failed'
    else if (index === activeIndex) state = 'active'

    if (icon) {
      icon.textContent =
        state === 'done'
          ? 'check_circle'
          : state === 'failed'
            ? 'error'
            : state === 'active'
              ? 'progress_activity'
              : 'radio_button_unchecked'
      icon.className = `material-symbols-outlined ${
        state === 'done'
          ? 'text-success'
          : state === 'failed'
            ? 'text-light-error dark:text-dark-error'
            : state === 'active'
              ? 'text-light-primary dark:text-dark-primary'
              : 'text-light-on-surface-variant'
      }`
    }
    if (metaEl) {
      metaEl.textContent =
        meta[step] ||
        (state === 'done'
          ? 'Done'
          : state === 'failed'
            ? 'Failed'
            : state === 'active'
              ? 'Running…'
              : 'Waiting')
      metaEl.className = `font-mono text-mono-sm tabular-nums ${
        state === 'failed'
          ? 'text-light-error dark:text-dark-error'
          : state === 'done'
            ? 'text-success'
            : 'text-light-on-surface-variant dark:text-dark-on-surface-variant'
      }`
    }
  })
}

function updateNewRunFromRow(row) {
  if (document.body.dataset.page !== 'new-run' || !row) return
  const status = row.status
  const stage = row.stage || ''
  if (status === 'succeeded') {
    renderNewRunSteps({
      activeIndex: NEW_RUN_STEPS.length,
      done: true,
      meta: {
        ingest: row.review_count ? `${formatNumber(row.review_count)} reviews` : 'Done',
        compose: 'Pulse ready',
        docs: row.doc_link ? 'Published' : row.delivery_status || 'Done',
        gmail: row.draft_id || String(row.delivery_status || '').includes('email')
          ? 'Sent / drafted'
          : 'Skipped or pending',
      },
    })
    setNewRunElapsed('Complete')
    return
  }
  if (status === 'failed') {
    const failed = NEW_RUN_STEPS.includes(stage) ? stage : 'compose'
    renderNewRunSteps({
      activeIndex: stageToStepIndex(stage),
      failedStage: failed,
      meta: { [failed]: row.reason ? String(row.reason).slice(0, 48) : 'Failed' },
    })
    setNewRunElapsed('Failed')
    return
  }
  renderNewRunSteps({ activeIndex: stageToStepIndex(stage) })
  setNewRunElapsed(status === 'queued' ? 'Queued…' : `Running · ${stage || 'pipeline'}`)
}

function wireRunButtons() {
  $$('[data-action="run-pulse"]').forEach((el) => {
    el.addEventListener('click', async (event) => {
      event.preventDefault()
      const range = displayedRange || selectedRange({ preferUi: true })
      const publishDocs = el.dataset.publish === 'true'
      const sendEmail = el.dataset.email === 'true'
      try {
        if (document.body.dataset.page === 'new-run') {
          setNewRunElapsed('Starting…')
          renderNewRunSteps({ activeIndex: 0 })
        }
        // Explicit Run uses full LLM path; week chips stay on fast local analysis.
        const result = await triggerRangeRun(range, {
          publishDocs,
          sendEmail,
          fast: !(publishDocs || sendEmail),
        })
        if (document.body.dataset.page === 'new-run') {
          const ok =
            result?.status === 'succeeded' ||
            result?.cached === true ||
            (!result?.status && !loadInFlight)
          if (ok) {
            setNewRunElapsed('Complete')
            renderNewRunSteps({
              activeIndex: NEW_RUN_STEPS.length,
              done: true,
              meta: {
                ingest: 'Imported',
                sanitize: 'Cleaned',
                cluster: 'Themed',
                compose: 'Pulse ready',
                validate: 'Checks OK',
                docs: publishDocs ? 'Published' : 'Skipped',
                gmail: sendEmail ? 'Emailed' : 'Skipped',
              },
            })
          }
        }
      } catch (err) {
        if (document.body.dataset.page === 'new-run') setNewRunElapsed('Failed')
        alert(err.message || 'Could not start run')
      }
    })
  })
}

async function onWeekSelected(weeks) {
  if (!WEEK_OPTIONS.includes(weeks)) return
  if (loadInFlight) {
    setLoadStatus(`Still analyzing ${desiredRange?.weeks || '—'}w — wait for it to finish`)
    if (desiredRange) syncRangeControls(desiredRange)
    return
  }
  // Same window already on screen — nothing to switch.
  if (displayedRange && Number(displayedRange.weeks) === weeks && displayedPulse) {
    syncRangeControls(displayedRange)
    setLoadStatus('Ready')
    return
  }
  const next = {
    mode: String(weeks),
    weeks,
    period_start: isoWeeksAgo(weeks),
    period_end: isoToday(),
  }
  desiredRange = next
  persistRange(next)
  syncRangeControls(next)
  try {
    await triggerRangeRun(next)
  } catch {
    /* status already shown */
  }
}

function wireWeekFilter() {
  const range =
    PULSE_CONFIG.autoLoadDefaultOnFirstVisit && !hasCompletedDefaultLoad()
      ? defaultRange()
      : preferredRange()
  desiredRange = range
  syncRangeControls(range)
  setLoadStatus('Ready')

  $$('select[data-bind="week-filter"]').forEach((el) => {
    el.addEventListener('change', async () => {
      await onWeekSelected(Number(el.value))
    })
  })

  $$('[data-bind="week-chip"]').forEach((el) => {
    el.addEventListener('click', async (event) => {
      event.preventDefault()
      await onWeekSelected(Number(el.dataset.weeks))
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
        setText('[data-bind="run-status"]', 'Last run: Success')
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
        const raw = String(err.message || 'Could not send email')
        const friendly = raw.includes('IDEMPOTENCY_CONFLICT')
          ? 'Email could not be sent because a previous send used the same id. Try again.'
          : raw.replace(/^status=failed\s*\|\s*/i, '').slice(0, 280)
        alert(friendly || 'Could not send email')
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

function themeMomentum(theme) {
  const mentions = Number(theme.mention_count) || 0
  const recent = Number(theme.recent_week_count) || 0
  if (!mentions) return { ratio: 0, label: 'Quiet', tone: 'neutral' }
  const ratio = recent / mentions
  if (ratio >= 0.55) return { ratio, label: 'Heating up', tone: 'hot' }
  if (ratio <= 0.3) return { ratio, label: 'Cooling', tone: 'cool' }
  return { ratio, label: 'Steady', tone: 'steady' }
}

function themePressure(theme) {
  const volume = Number(theme.mention_count) || 0
  const neg = negShare(theme)
  return Math.round(volume * neg * 10) / 10
}

function momentumToneClass(tone) {
  if (tone === 'hot') return 'bg-light-error-container text-light-on-error-container'
  if (tone === 'cool') return 'bg-light-secondary-container text-light-on-secondary-container dark:bg-dark-secondary-container dark:text-dark-on-secondary-container'
  return 'bg-light-surface-container text-light-on-surface-variant dark:bg-dark-surface-container dark:text-dark-on-surface-variant'
}

function highlightQuotePhrases(text) {
  const raw = String(text || '')
  const terms = [
    'KYC',
    'UPI',
    'withdraw',
    'deposit',
    'order',
    'chart',
    'lag',
    'crash',
    'login',
    'SIP',
    'IPO',
    'support',
    'refund',
    'verify',
    'Aadhaar',
    'PAN',
  ]
  let out = escapeHtml(raw)
  for (const term of terms) {
    const re = new RegExp(`\\b(${term})\\b`, 'gi')
    out = out.replace(re, '<mark class="bg-light-secondary-container/80 dark:bg-dark-secondary-container/80 px-0.5 rounded-sm">$1</mark>')
  }
  return out
}

const ACTION_STATUS_KEY = 'pulse_action_statuses'

function loadActionStatuses() {
  try {
    const raw = localStorage.getItem(ACTION_STATUS_KEY)
    const parsed = raw ? JSON.parse(raw) : {}
    return parsed && typeof parsed === 'object' ? parsed : {}
  } catch {
    return {}
  }
}

function saveActionStatuses(map) {
  try {
    localStorage.setItem(ACTION_STATUS_KEY, JSON.stringify(map))
  } catch {
    /* ignore */
  }
}

function actionKey(action) {
  return `${action.theme_id || 'x'}::${String(action.text || '').slice(0, 80)}`
}

function formatFriendlyDate(iso) {
  if (!iso) return '—'
  const date = new Date(`${String(iso).slice(0, 10)}T12:00:00`)
  if (Number.isNaN(date.getTime())) return String(iso).slice(0, 10)
  return date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
}

function formatPeriodLabel(pulse) {
  const weeks = Number(pulse?.window_weeks)
  const start = formatFriendlyDate(pulse?.period_start)
  const end = formatFriendlyDate(pulse?.period_end)
  if (Number.isFinite(weeks) && weeks > 0) {
    return `${start} – ${end} · ${weeks} wk${weeks === 1 ? '' : 's'}`
  }
  if (pulse?.period_start || pulse?.period_end) {
    return `${start} – ${end}`
  }
  return 'Choose a week window'
}

function applyPeriod(pulse, { syncFilter = true } = {}) {
  if (!pulse) return
  const period = formatPeriodLabel(pulse)
  $$('[data-bind="period"]').forEach((el) => {
    el.textContent = period
  })

  // Never steal the chip selection while a user-triggered analysis is running,
  // or when a stale /pulse/latest refresh finishes after the user already picked another window.
  if (syncFilter && !loadInFlight && pulse.period_start && pulse.period_end) {
    const weeks = Number(pulse.window_weeks)
    if (WEEK_OPTIONS.includes(weeks)) {
      const next = {
        mode: String(weeks),
        weeks,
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
  // Period/chip sync is owned by applyPulseToPage → applyPeriod(syncFilter).
  // Do not re-sync here or a background /pulse/latest refresh will overwrite the chip the user just clicked.
  applyPeriod(pulse, { syncFilter: false })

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

  // Compact deep-link strips — full quote/action exploration lives on dedicated tabs.
  const quotesPreview = $('[data-bind="quotes-preview"]')
  if (quotesPreview) {
    const quotes = pulse.quotes || []
    const negQ = quotes.filter((q) => ratingBand(q.rating).key === 'negative').length
    const posQ = quotes.filter((q) => ratingBand(q.rating).key === 'positive').length
    const spotlight = quotes[0]
    quotesPreview.innerHTML = quotes.length
      ? `<div class="md:col-span-3 grid grid-cols-1 md:grid-cols-12 gap-gutter-md items-stretch">
          <a href="./quotes.html" class="md:col-span-8 block p-gutter-md rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest hover:border-light-primary dark:hover:border-dark-primary transition-colors">
            <p class="font-label text-label-sm text-light-primary dark:text-dark-primary mb-gutter-xs">Voice of customer · spotlight</p>
            <blockquote class="font-body text-body-lg text-light-on-surface dark:text-dark-on-surface text-pretty">“${escapeHtml(spotlight?.text || '')}”</blockquote>
            <p class="mt-gutter-sm font-mono text-mono-sm text-light-on-surface-variant">${formatRating(spotlight?.rating)}★ · ${escapeHtml(spotlight?.theme_name || themeNameById(pulse, spotlight?.theme_id) || 'Theme')}</p>
          </a>
          <a href="./quotes.html" class="md:col-span-4 flex flex-col justify-between p-gutter-md rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container-low hover:border-light-primary dark:hover:border-dark-primary transition-colors">
            <div>
              <p class="font-headline text-headline-md tabular-nums">${formatNumber(quotes.length)}</p>
              <p class="font-body text-body-sm text-light-on-surface-variant">curated excerpts on Quotes Board</p>
            </div>
            <p class="font-mono text-mono-sm text-light-on-surface-variant">${negQ} critical · ${posQ} praise</p>
          </a>
        </div>`
      : `<p class="font-body text-body-md text-light-on-surface-variant">No quotes for this date range.</p>`
  }

  const actionsPreview = $('[data-bind="actions-preview"]')
  if (actionsPreview) {
    const actions = pulse.actions || []
    const themeById = Object.fromEntries(themes.map((t) => [t.theme_id, t]))
    const ranked = [...actions]
      .map((action) => {
        const theme = themeById[action.theme_id]
        return { action, theme, pressure: theme ? themePressure(theme) : 0 }
      })
      .sort((a, b) => b.pressure - a.pressure)
    const topAction = ranked[0]
    actionsPreview.innerHTML = topAction
      ? `<div class="md:col-span-3 grid grid-cols-1 md:grid-cols-12 gap-gutter-md">
          <a href="./actions.html" class="md:col-span-8 block p-gutter-md rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest hover:border-light-primary dark:hover:border-dark-primary transition-colors">
            <p class="font-label text-label-sm text-light-primary dark:text-dark-primary mb-gutter-xs">Highest-pressure action</p>
            <p class="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">${escapeHtml(actionTitle(topAction.action.text))}</p>
            <p class="mt-gutter-sm font-body text-body-sm text-light-on-surface-variant">${escapeHtml(topAction.theme?.name || 'Theme')} · pressure ${formatNumber(topAction.pressure)}</p>
          </a>
          <a href="./actions.html" class="md:col-span-4 flex flex-col justify-between p-gutter-md rounded-md bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container hover:opacity-95 transition-opacity">
            <p class="font-headline text-headline-md tabular-nums">${formatNumber(actions.length)}</p>
            <p class="font-body text-body-sm">prioritized moves on Actions Board →</p>
          </a>
        </div>`
      : `<p class="font-body text-body-md text-light-on-surface-variant">No actions for this date range.</p>`
  }
}

let themesPageState = null
let quotesPageState = null
let actionsPageState = null

function applyThemesPage(pulse) {
  const tbody = $('#themes-tbody') || $('[data-bind="themes-tbody"]')
  if (!tbody) return

  if (!themesPageState || themesPageState.pulse !== pulse) {
    themesPageState = {
      pulse,
      themes: [...(pulse.themes || [])].sort(
        (a, b) => themePressure(b) - themePressure(a),
      ),
      sortWired: false,
    }
  }

  const themes = themesPageState.themes
  const radar = $('[data-bind="themes-radar"]')
  if (radar) {
    if (!themes.length) {
      radar.innerHTML = `<p class="font-body text-body-md text-light-on-surface-variant">No themes for this date range.</p>`
    } else {
      const maxMentions = Math.max(...themes.map((t) => Number(t.mention_count) || 0), 1)
      const hottest = [...themes].sort((a, b) => themeMomentum(b).ratio - themeMomentum(a).ratio)[0]
      const pressured = [...themes].sort((a, b) => themePressure(b) - themePressure(a))[0]
      radar.innerHTML = `
        <div class="grid grid-cols-1 md:grid-cols-3 gap-gutter-md mb-gutter-md">
          <div class="p-gutter-md rounded-md bg-light-surface-container-low dark:bg-dark-surface-container-low">
            <p class="font-label text-label-sm text-light-on-surface-variant">Pressure leader</p>
            <p class="font-title text-title-md">${escapeHtml(pressured?.name || '—')}</p>
            <p class="font-mono text-mono-sm text-light-error">${formatNumber(themePressure(pressured || {}))} pressure · ${Math.round(negShare(pressured || {}) * 100)}% neg</p>
          </div>
          <div class="p-gutter-md rounded-md bg-light-surface-container-low dark:bg-dark-surface-container-low">
            <p class="font-label text-label-sm text-light-on-surface-variant">Momentum spike</p>
            <p class="font-title text-title-md">${escapeHtml(hottest?.name || '—')}</p>
            <p class="font-mono text-mono-sm">${themeMomentum(hottest || {}).label} · ${formatNumber(hottest?.recent_week_count)} recent-week</p>
          </div>
          <div class="p-gutter-md rounded-md bg-light-surface-container-low dark:bg-dark-surface-container-low">
            <p class="font-label text-label-sm text-light-on-surface-variant">Taxonomy coverage</p>
            <p class="font-title text-title-md">${formatNumber(themes.length)} themes</p>
            <p class="font-mono text-mono-sm">${formatNumber(pulse.review_count)} reviews in window</p>
          </div>
        </div>
        <div class="flex flex-col gap-gutter-sm" aria-label="Theme volume comparison">
          ${themes
            .map((theme) => {
              const width = Math.max(8, Math.round(((Number(theme.mention_count) || 0) / maxMentions) * 100))
              const mom = themeMomentum(theme)
              return `<div class="flex flex-wrap items-center gap-gutter-sm">
                <span class="w-40 shrink-0 font-label text-label-md truncate" title="${escapeHtml(theme.name || '')}">${escapeHtml(theme.name || '')}</span>
                <div class="flex-1 min-w-[8rem] h-3 rounded-full bg-light-surface-container dark:bg-dark-surface-container overflow-hidden">
                  <div class="h-full bg-light-primary dark:bg-dark-primary rounded-full transition-all duration-500" style="width:${width}%"></div>
                </div>
                <span class="w-12 text-right font-mono text-mono-sm tabular-nums">${formatNumber(theme.mention_count)}</span>
                <span class="px-gutter-sm py-0.5 rounded-full font-label text-label-sm ${momentumToneClass(mom.tone)}">${mom.label}</span>
              </div>`
            })
            .join('')}
        </div>`
    }
  }

  if (!themes.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="px-gutter-md py-gutter-md font-body text-body-md text-light-on-surface-variant">No themes for this date range.</td></tr>`
    return
  }

  const drawer = {
    title: $('#drawer-title'),
    volume: $('#drawer-volume'),
    rating: $('#drawer-rating'),
    quote: $('#drawer-quote'),
    action: $('#drawer-action'),
    keywords: $('#drawer-keywords'),
    sentiment: $('#drawer-sentiment'),
    insight: $('#drawer-insight'),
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
    const mom = themeMomentum(theme)
    const pressure = themePressure(theme)
    drawer.title.textContent = theme.name || 'Theme'
    if (drawer.volume) {
      drawer.volume.textContent = `${formatNumber(theme.mention_count)} (${formatPct(theme.share)})`
    }
    if (drawer.rating) drawer.rating.textContent = `${formatRating(theme.average_rating)}★`
    const quote = (quotesByTheme[theme.theme_id] || [])[0]
    if (drawer.quote) {
      drawer.quote.innerHTML = quote
        ? `“${highlightQuotePhrases(quote.text)}” <span class="font-mono text-mono-sm text-light-on-surface-variant">(${quote.rating != null ? `${formatRating(quote.rating)}★` : '—'})</span>`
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
        <span class="px-gutter-sm py-0.5 rounded-full font-mono text-mono-sm ${momentumToneClass(mom.tone)}">${mom.label}</span>
        <span class="px-gutter-sm py-0.5 rounded-full bg-light-error-container text-light-on-error-container font-mono text-mono-sm">Pressure ${formatNumber(pressure)}</span>`
    }
    if (drawer.sentiment) drawer.sentiment.innerHTML = renderSentimentBar(theme)
    if (drawer.insight) {
      const insightRows = Array.isArray(pulse.insights) ? pulse.insights : []
      const matched = insightRows.find((row) => row?.theme_id === theme.theme_id)
      if (matched?.text) {
        drawer.insight.textContent = matched.text
      } else {
        drawer.insight.textContent =
          mom.tone === 'hot'
            ? `${formatNumber(theme.recent_week_count)} of ${formatNumber(theme.mention_count)} mentions landed in the most recent week — this theme is accelerating.`
            : mom.tone === 'cool'
              ? `Only ${formatNumber(theme.recent_week_count)} recent-week mentions — volume may be easing versus the full window.`
              : `Steady mix of recent and earlier-window mentions; watch rating (${formatRating(theme.average_rating)}★) for drift.`
      }
    }
  }

  function renderRows(selectedId) {
    tbody.innerHTML = themes
      .map((theme, index) => {
        const selected = selectedId
          ? theme.theme_id === selectedId
          : index === 0
        const negPct = Math.round(negShare(theme) * 100)
        const mom = themeMomentum(theme)
        return `
      <tr data-theme-id="${escapeHtml(theme.theme_id)}" ${selected ? 'aria-selected="true"' : ''} class="theme-row ${selected ? 'bg-light-surface-container-low dark:bg-dark-surface-container-low' : 'hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low'} cursor-pointer transition-colors duration-state-change">
        <td class="px-gutter-md py-gutter-md">
          <div class="flex flex-col gap-gutter-xs">
            <span class="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">${escapeHtml(theme.name || '')}</span>
            <span class="inline-flex w-fit px-gutter-sm py-0.5 rounded-full font-label text-label-sm ${momentumToneClass(mom.tone)}">${mom.label}</span>
          </div>
        </td>
        <td class="px-gutter-md py-gutter-md font-mono text-mono-md text-light-on-surface dark:text-dark-on-surface tabular-nums">${formatNumber(theme.mention_count)} (${formatPct(theme.share)})</td>
        <td class="px-gutter-md py-gutter-md font-mono text-mono-md text-light-on-surface dark:text-dark-on-surface tabular-nums">${formatRating(theme.average_rating)}★</td>
        <td class="px-gutter-md py-gutter-md font-mono text-mono-md text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">${negPct}%</td>
        <td class="px-gutter-md py-gutter-md font-mono text-mono-md text-light-error dark:text-dark-error tabular-nums">${formatNumber(themePressure(theme))}</td>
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
        $$('.sort-btn').forEach((b) => {
          b.classList.toggle('bg-light-secondary-container', b === btn)
          b.classList.toggle('text-light-on-secondary-container', b === btn)
          b.classList.toggle('bg-light-surface-container-lowest', b !== btn)
          b.classList.toggle('dark:bg-dark-surface-container-lowest', b !== btn)
        })
        if (sort === 'rating') {
          themesPageState.themes.sort(
            (a, b) => (Number(b.average_rating) || 0) - (Number(a.average_rating) || 0),
          )
        } else if (sort === 'negatives') {
          themesPageState.themes.sort((a, b) => negShare(b) - negShare(a))
        } else if (sort === 'momentum') {
          themesPageState.themes.sort(
            (a, b) => themeMomentum(b).ratio - themeMomentum(a).ratio,
          )
        } else if (sort === 'pressure') {
          themesPageState.themes.sort((a, b) => themePressure(b) - themePressure(a))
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
  const rewire = !quotesPageState || quotesPageState.pulse !== pulse
  quotesPageState = { pulse, wired: quotesPageState?.wired && !rewire }

  if (themeFilter) {
    const prev = themeFilter.value || 'all'
    themeFilter.innerHTML = [
      `<option value="all">All themes (${themes.length})</option>`,
      ...themes.map(
        (t) => `<option value="${escapeHtml(t.theme_id)}">${escapeHtml(t.name)}</option>`,
      ),
    ].join('')
    if ([...themeFilter.options].some((o) => o.value === prev)) themeFilter.value = prev
  }

  const periodFilter = $('#filter-period')
  if (periodFilter) {
    periodFilter.innerHTML = `<option value="current">${escapeHtml(windowLabel(pulse))}</option>`
  }

  const insight = $('[data-bind="quotes-insight"]')
  if (insight) {
    const neg = quotes.filter((q) => ratingBand(q.rating).key === 'negative')
    const pos = quotes.filter((q) => ratingBand(q.rating).key === 'positive')
    const neu = quotes.filter((q) => ratingBand(q.rating).key === 'neutral')
    const byTheme = {}
    for (const q of quotes) {
      const id = q.theme_id || 'unknown'
      if (!byTheme[id]) byTheme[id] = { neg: 0, pos: 0, neu: 0, name: q.theme_name || themeNameById(pulse, id) || id }
      const band = ratingBand(q.rating).key
      if (band === 'negative') byTheme[id].neg += 1
      else if (band === 'positive') byTheme[id].pos += 1
      else byTheme[id].neu += 1
    }
    const matrixRows = Object.values(byTheme)
      .map(
        (row) => `<tr class="border-b border-light-outline-variant/50">
          <td class="py-gutter-sm pr-gutter-md font-label text-label-md">${escapeHtml(row.name)}</td>
          <td class="py-gutter-sm px-gutter-sm font-mono text-mono-sm text-light-error tabular-nums text-center">${row.neg}</td>
          <td class="py-gutter-sm px-gutter-sm font-mono text-mono-sm text-warning tabular-nums text-center">${row.neu}</td>
          <td class="py-gutter-sm px-gutter-sm font-mono text-mono-sm text-success tabular-nums text-center">${row.pos}</td>
        </tr>`,
      )
      .join('')
    const worst = neg[0]
    const best = pos[0] || quotes.find((q) => Number(q.rating) >= 4)
    insight.innerHTML = `
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-gutter-md">
        <div class="lg:col-span-4 p-gutter-md rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest border border-light-outline-variant dark:border-dark-outline-variant">
          <p class="font-label text-label-sm text-light-on-surface-variant mb-gutter-sm">Sentiment mix</p>
          <div class="flex items-end gap-gutter-md">
            <div><p class="font-headline text-headline-md text-light-error tabular-nums">${neg.length}</p><p class="font-mono text-mono-sm">critical</p></div>
            <div><p class="font-headline text-headline-md text-warning tabular-nums">${neu.length}</p><p class="font-mono text-mono-sm">mixed</p></div>
            <div><p class="font-headline text-headline-md text-success tabular-nums">${pos.length}</p><p class="font-mono text-mono-sm">praise</p></div>
          </div>
        </div>
        <div class="lg:col-span-4 p-gutter-md rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-light-error-container/30">
          <p class="font-label text-label-sm text-light-error mb-gutter-xs">Sharpest complaint</p>
          <p class="font-body text-body-md text-pretty">“${escapeHtml(worst?.text || 'No critical excerpt in this window.')}”</p>
        </div>
        <div class="lg:col-span-4 p-gutter-md rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-success-container/30">
          <p class="font-label text-label-sm text-success mb-gutter-xs">Brightest praise</p>
          <p class="font-body text-body-md text-pretty">“${escapeHtml(best?.text || 'No strong praise excerpt yet — run a wider window.')}”</p>
        </div>
        <div class="lg:col-span-12 overflow-x-auto">
          <table class="w-full text-left">
            <thead>
              <tr class="border-b border-light-outline-variant">
                <th class="py-gutter-sm pr-gutter-md font-label text-label-sm text-light-on-surface-variant">Theme × voice</th>
                <th class="py-gutter-sm px-gutter-sm font-label text-label-sm text-light-on-surface-variant text-center">Critical</th>
                <th class="py-gutter-sm px-gutter-sm font-label text-label-sm text-light-on-surface-variant text-center">Mixed</th>
                <th class="py-gutter-sm px-gutter-sm font-label text-label-sm text-light-on-surface-variant text-center">Praise</th>
              </tr>
            </thead>
            <tbody>${matrixRows || `<tr><td colspan="4" class="py-gutter-md text-light-on-surface-variant">No quote matrix yet.</td></tr>`}</tbody>
          </table>
        </div>
      </div>`
  }

  function renderQuoteStory(quote) {
    const band = ratingBand(quote.rating)
    const tone = ratingToneClass(band.key)
    const stars = '★'.repeat(Math.max(0, Math.min(5, Math.round(Number(quote.rating) || 0))))
    const themeLabel =
      quote.theme_name || themeNameById(pulse, quote.theme_id) || 'Unassigned theme'
    return `
      <article class="quote-card flex flex-col gap-gutter-md p-gutter-md rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest" data-theme="${escapeHtml(quote.theme_id || '')}" data-rating="${band.key}">
        <div class="flex items-center justify-between gap-gutter-sm">
          <span class="font-mono text-mono-sm ${tone} tabular-nums">${stars || '—'} · ${band.label}</span>
          <a href="./themes.html?theme=${encodeURIComponent(quote.theme_id || '')}" class="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline">${escapeHtml(themeLabel)}</a>
        </div>
        <blockquote class="font-body text-body-lg text-light-on-surface dark:text-dark-on-surface text-pretty leading-relaxed">“${highlightQuotePhrases(quote.text)}”</blockquote>
      </article>`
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
      ? filtered.map((q) => renderQuoteStory(q)).join('')
      : ''
    const empty = $('#quotes-empty')
    if (empty) empty.hidden = filtered.length > 0
  }

  render()

  if (!quotesPageState.wired) {
    quotesPageState.wired = true
    themeFilter?.addEventListener('change', render)
    $('#filter-rating')?.addEventListener('change', render)
    $('#reset-filters-btn')?.addEventListener('click', () => {
      if (themeFilter) themeFilter.value = 'all'
      const rating = $('#filter-rating')
      if (rating) rating.value = 'all'
      render()
    })
  }

  const wanted = new URLSearchParams(window.location.search).get('theme')
  if (wanted && themeFilter && themeFilter.value !== wanted) {
    themeFilter.value = wanted
    render()
  }
}

function applyActionsPage(pulse) {
  const grid = $('[data-bind="actions-grid"]')
  if (!grid) return
  const actions = pulse.actions || []
  const themes = pulse.themes || []
  const themeById = Object.fromEntries(themes.map((t) => [t.theme_id, t]))
  const statuses = loadActionStatuses()
  const ranked = actions
    .map((action, index) => {
      const theme = themeById[action.theme_id]
      const pressure = theme ? themePressure(theme) : index
      const owner = parseOwner(action.text)
      return { action, theme, pressure, owner, key: actionKey(action) }
    })
    .sort((a, b) => b.pressure - a.pressure)

  const board = $('[data-bind="actions-priority"]')
  if (board) {
    const maxP = Math.max(...ranked.map((r) => r.pressure), 1)
    board.innerHTML = ranked.length
      ? `<div class="flex flex-col gap-gutter-sm">
          ${ranked
            .map((row, i) => {
              const width = Math.max(12, Math.round((row.pressure / maxP) * 100))
              return `<div class="grid grid-cols-12 items-center gap-gutter-sm">
                <span class="col-span-1 font-mono text-mono-sm text-light-on-surface-variant">#${i + 1}</span>
                <span class="col-span-6 md:col-span-5 font-label text-label-md truncate" title="${escapeHtml(actionTitle(row.action.text))}">${escapeHtml(actionTitle(row.action.text))}</span>
                <div class="col-span-3 h-2.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container overflow-hidden">
                  <div class="h-full bg-light-error rounded-full" style="width:${width}%"></div>
                </div>
                <span class="col-span-2 md:col-span-3 font-mono text-mono-sm text-right tabular-nums">${formatNumber(row.pressure)} · ${escapeHtml(row.owner)}</span>
              </div>`
            })
            .join('')}
        </div>`
      : `<p class="font-body text-body-md text-light-on-surface-variant">No actions to prioritize yet.</p>`
  }

  grid.innerHTML = ranked.length
    ? ranked
        .map((row, index) => {
          const status = statuses[row.key] || 'todo'
          const impact = row.theme
            ? `${formatNumber(row.theme.mention_count)} reviews · ${Math.round(negShare(row.theme) * 100)}% neg`
            : 'Impact TBD'
          return `
          <article class="flex flex-col gap-gutter-md p-gutter-md rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest" data-action-key="${escapeHtml(row.key)}">
            <header class="flex items-start justify-between gap-gutter-sm">
              <div>
                <p class="font-mono text-mono-sm text-light-on-surface-variant">Priority ${index + 1} · ${escapeHtml(row.owner)}</p>
                <h3 class="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">${escapeHtml(actionTitle(row.action.text))}</h3>
              </div>
              <span class="px-gutter-sm py-0.5 rounded-full bg-light-error-container text-light-on-error-container font-mono text-mono-sm tabular-nums">${formatNumber(row.pressure)}</span>
            </header>
            <p class="font-body text-body-sm text-light-on-surface-variant text-pretty">${escapeHtml(row.action.text || '')}</p>
            <div class="flex flex-wrap items-center justify-between gap-gutter-sm mt-auto pt-gutter-sm border-t border-light-outline-variant/60">
              <a href="./themes.html?theme=${encodeURIComponent(row.action.theme_id || '')}" class="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline">${escapeHtml(row.theme?.name || 'Theme')} · ${escapeHtml(impact)}</a>
              <label class="flex items-center gap-gutter-xs font-label text-label-sm">
                <span class="text-light-on-surface-variant">Status</span>
                <select data-action-status="${escapeHtml(row.key)}" class="rounded border-light-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container-low font-label text-label-sm">
                  <option value="todo" ${status === 'todo' ? 'selected' : ''}>To do</option>
                  <option value="doing" ${status === 'doing' ? 'selected' : ''}>In progress</option>
                  <option value="done" ${status === 'done' ? 'selected' : ''}>Done</option>
                  <option value="parked" ${status === 'parked' ? 'selected' : ''}>Parked</option>
                </select>
              </label>
            </div>
          </article>`
        })
        .join('')
    : `<p class="font-body text-body-md text-light-on-surface-variant">No actions for this date range. Apply a range and run the pulse.</p>`

  const lanes = $('[data-bind="actions-lanes"]')
  if (lanes) {
    const byOwner = Object.fromEntries(OWNERS.map((o) => [o, []]))
    for (const row of ranked) {
      ;(byOwner[row.owner] || byOwner.Product).push(row)
    }
    lanes.innerHTML = OWNERS.map((owner) => {
      const items = byOwner[owner] || []
      return `<section class="flex flex-col gap-gutter-sm p-gutter-md rounded-md bg-light-surface-container-low dark:bg-dark-surface-container-low min-h-[8rem]">
        <header class="flex items-center justify-between">
          <h3 class="font-headline text-headline-sm">${owner}</h3>
          <span class="font-mono text-mono-sm text-light-on-surface-variant">${items.length}</span>
        </header>
        ${
          items.length
            ? items
                .map(
                  (row) => `<p class="font-body text-body-sm text-pretty border-l-2 border-light-primary pl-gutter-sm">${escapeHtml(actionTitle(row.action.text))}</p>`,
                )
                .join('')
            : `<p class="font-body text-body-sm text-light-on-surface-variant">No ${owner} items this window.</p>`
        }
      </section>`
    }).join('')
  }

  const backlog = $('[data-bind="actions-backlog"]')
  if (backlog) {
    backlog.innerHTML = ranked.length
      ? ranked
          .map((row) => {
            const status = statuses[row.key] || 'todo'
            return `<tr class="border-b border-light-outline-variant/60">
              <td class="px-gutter-md py-gutter-md font-body text-body-md">${escapeHtml(row.action.text || '')}</td>
              <td class="px-gutter-md py-gutter-md font-label text-label-md">${escapeHtml(row.theme?.name || '—')}</td>
              <td class="px-gutter-md py-gutter-md font-label text-label-md">${escapeHtml(row.owner)}</td>
              <td class="px-gutter-md py-gutter-md"><span class="px-gutter-sm py-0.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container font-label text-label-sm">${escapeHtml(status)}</span></td>
            </tr>`
          })
          .join('')
      : `<tr><td colspan="4" class="px-gutter-md py-gutter-md font-body text-body-md text-light-on-surface-variant">No backlog items yet.</td></tr>`
  }

  if (!actionsPageState) actionsPageState = { pulse, wired: false }
  actionsPageState.pulse = pulse
  if (!actionsPageState.wired) {
    actionsPageState.wired = true
    grid.addEventListener('change', (event) => {
      const select = event.target.closest('[data-action-status]')
      if (!select) return
      const key = select.getAttribute('data-action-status')
      const next = loadActionStatuses()
      next[key] = select.value
      saveActionStatuses(next)
      if (displayedPulse) applyActionsPage(displayedPulse)
    })
  }
}

function parsePulseMemoSections(body) {
  const SECTION_HEADERS = ['Top themes', 'What users said', 'Next actions']
  const metaKeys = ['Period:', 'Reviews analyzed:', 'Average rating:']
  const sections = Object.fromEntries(SECTION_HEADERS.map((name) => [name, []]))
  const meta = []
  let title = ''
  let current = null
  for (const raw of String(body || '').split(/\r?\n/)) {
    const line = raw.trim()
    if (!line) continue
    if (!title && (line === 'Groww Weekly Review Pulse' || line.startsWith('Groww Weekly Review Pulse'))) {
      title = line
      continue
    }
    if (metaKeys.some((key) => line.startsWith(key))) {
      meta.push(line)
      continue
    }
    if (SECTION_HEADERS.includes(line)) {
      current = line
      continue
    }
    if (current) sections[current].push(line)
  }
  return { title, meta, sections }
}

function splitThemeMemoItem(item) {
  const text = String(item || '').replace(/^\d+\.\s+/, '').trim()
  for (const sep of [' — ', ' - ']) {
    if (text.includes(sep)) {
      const [name, rest] = text.split(sep, 2)
      return { name: name.trim(), rest: (rest || '').trim() }
    }
  }
  return { name: text, rest: '' }
}

function themeMetricsAndInsight(rest) {
  const match = String(rest || '').match(
    /^(\d+)\s+reviews?\s+\((\d+(?:\.\d+)?)%\)\.\s*(.*)$/i,
  )
  if (match) {
    return {
      metrics: `${match[1]} reviews · ${match[2]}% of analyzed set`,
      insight: match[3].trim(),
    }
  }
  return { metrics: '', insight: String(rest || '').trim() }
}

function parseQuoteMemoItem(item) {
  const text = String(item || '').replace(/^[-*]\s+/, '').trim()
  const match = text.match(/^["“]?(.*?)["”]?\s*\((\d+)\s*stars?\)\s*$/i)
  if (match) {
    return { quote: match[1].trim().replace(/^["“]|["”]$/g, ''), rating: `${match[2]}★` }
  }
  return { quote: text.replace(/^["“]|["”]$/g, ''), rating: '' }
}

function parseActionMemoItem(item) {
  let text = String(item || '').replace(/^\d+\.\s+/, '').trim()
  let theme = ''
  let remainder = text
  for (const sep of [' — ', ' – ', ': ']) {
    if (text.includes(sep)) {
      const [left, right] = text.split(sep, 2)
      if (left.length <= 80) {
        theme = left.trim()
        remainder = (right || '').trim()
        break
      }
    }
  }
  const ownerMatch = remainder.match(
    /^(Product|Growth|Support|Engineering|Design|Ops)\s*:\s*(.+)$/i,
  )
  if (ownerMatch) {
    return { theme, owner: ownerMatch[1], action: ownerMatch[2].trim() }
  }
  return { theme, owner: '', action: remainder }
}

function renderWeeklyPulseMemo(pulse) {
  const parsed = parsePulseMemoSections(pulse.body || '')
  const periodLabel = formatPeriodLabel(pulse)
  const title = pulse.title || parsed.title || 'Groww Weekly Review Pulse'

  const metaRows = []
  if (pulse.period_start || pulse.period_end || periodLabel) {
    metaRows.push(['Period', periodLabel !== 'Choose a week window' ? periodLabel : `${pulse.period_start || '—'} → ${pulse.period_end || '—'}`])
  }
  if (pulse.review_count != null) {
    metaRows.push(['Reviews analyzed', formatNumber(pulse.review_count)])
  }
  if (pulse.average_rating != null) {
    metaRows.push(['Average rating', `${formatRating(pulse.average_rating)}★`])
  }
  if (!metaRows.length) {
    for (const line of parsed.meta) {
      const idx = line.indexOf(':')
      if (idx > 0) metaRows.push([line.slice(0, idx).trim(), line.slice(idx + 1).trim()])
    }
  }

  const themeItems =
    (parsed.sections['Top themes'] || []).length > 0
      ? parsed.sections['Top themes']
      : (pulse.top_themes || pulse.themes || []).slice(0, 3).map((theme, index) => {
          const count = formatNumber(theme.mention_count)
          const share = formatPct(theme.share)
          return `${index + 1}. ${theme.name} — ${count} reviews (${share}).`
        })

  const quoteItems =
    (parsed.sections['What users said'] || []).length > 0
      ? parsed.sections['What users said']
      : (pulse.quotes || []).slice(0, 3).map((quote) => {
          const stars = quote.rating != null ? `${Math.round(Number(quote.rating))} stars` : ''
          return stars ? `“${quote.text}” (${stars})` : `“${quote.text}”`
        })

  const actionItems =
    (parsed.sections['Next actions'] || []).length > 0
      ? parsed.sections['Next actions']
      : (pulse.actions || []).map((action, index) => {
          const theme = action.theme_name || themeNameById(pulse, action.theme_id) || ''
          const text = action.text || ''
          return theme ? `${index + 1}. ${theme}: ${text}` : `${index + 1}. ${text}`
        })

  const metaHtml = metaRows.length
    ? `<div class="grid gap-gutter-sm mb-gutter-lg rounded-md bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden">
        ${metaRows
          .map(
            ([label, value]) => `
          <div class="flex items-center justify-between gap-gutter-md px-gutter-md py-gutter-sm border-b border-light-outline-variant/60 dark:border-dark-outline-variant/60 last:border-b-0">
            <span class="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">${escapeHtml(label)}</span>
            <span class="font-mono text-mono-md text-light-on-surface dark:text-dark-on-surface tabular-nums text-right">${escapeHtml(value)}</span>
          </div>`,
          )
          .join('')}
      </div>`
    : ''

  const themeHtml = themeItems.length
    ? `<section class="mb-gutter-lg">
        <h2 class="font-headline text-headline-sm text-light-primary dark:text-dark-primary border-b-2 border-light-secondary-container dark:border-dark-secondary-container pb-gutter-sm mb-gutter-md">Top themes</h2>
        <div class="flex flex-col gap-gutter-md">
          ${themeItems
            .map((item, index) => {
              const { name, rest } = splitThemeMemoItem(item)
              const { metrics, insight } = themeMetricsAndInsight(rest)
              return `<article class="rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest p-gutter-md">
                <div class="flex items-start gap-gutter-sm mb-gutter-xs">
                  <span class="inline-flex items-center justify-center w-6 h-6 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container font-mono text-mono-sm tabular-nums">${index + 1}</span>
                  <h3 class="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">${escapeHtml(name)}</h3>
                </div>
                ${metrics ? `<p class="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant mb-gutter-xs">${escapeHtml(metrics)}</p>` : ''}
                ${insight ? `<p class="font-body text-body-md text-light-on-surface dark:text-dark-on-surface text-pretty">${escapeHtml(insight)}</p>` : ''}
              </article>`
            })
            .join('')}
        </div>
      </section>`
    : ''

  const quotesHtml = quoteItems.length
    ? `<section class="mb-gutter-lg">
        <h2 class="font-headline text-headline-sm text-light-primary dark:text-dark-primary border-b-2 border-light-secondary-container dark:border-dark-secondary-container pb-gutter-sm mb-gutter-md">What users said</h2>
        <div class="flex flex-col gap-gutter-md">
          ${quoteItems
            .map((item) => {
              const { quote, rating } = parseQuoteMemoItem(item)
              return `<blockquote class="rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container-low p-gutter-md">
                <p class="font-body text-body-md italic text-light-on-surface dark:text-dark-on-surface text-pretty">“${escapeHtml(quote)}”</p>
                ${rating ? `<p class="mt-gutter-sm font-label text-label-sm text-light-error dark:text-dark-error">Rating ${escapeHtml(rating)}</p>` : ''}
              </blockquote>`
            })
            .join('')}
        </div>
      </section>`
    : ''

  const actionsHtml = actionItems.length
    ? `<section class="mb-gutter-md">
        <h2 class="font-headline text-headline-sm text-light-primary dark:text-dark-primary border-b-2 border-light-secondary-container dark:border-dark-secondary-container pb-gutter-sm mb-gutter-md">Next actions</h2>
        <div class="flex flex-col gap-gutter-md">
          ${actionItems
            .map((item) => {
              const { theme, owner, action } = parseActionMemoItem(item)
              return `<article class="rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest p-gutter-md">
                ${owner ? `<span class="inline-flex items-center px-gutter-sm py-0.5 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container font-label text-label-sm mb-gutter-sm">${escapeHtml(owner)}</span>` : ''}
                <p class="font-body text-body-md text-light-on-surface dark:text-dark-on-surface text-pretty">${escapeHtml(action)}</p>
                ${theme ? `<p class="mt-gutter-sm font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">Theme · ${escapeHtml(theme)}</p>` : ''}
              </article>`
            })
            .join('')}
        </div>
      </section>`
    : ''

  if (!metaHtml && !themeHtml && !quotesHtml && !actionsHtml) {
    return `<p class="font-body text-body-md text-light-on-surface-variant">No pulse memo for this date range yet.</p>`
  }

  return `
    <header class="rounded-md overflow-hidden border border-light-outline-variant dark:border-dark-outline-variant mb-gutter-lg">
      <div class="bg-light-primary dark:bg-dark-primary-container px-gutter-md py-gutter-md">
        <p class="font-label text-label-sm uppercase tracking-wide text-light-inverse-primary dark:text-dark-primary mb-gutter-xs">Groww · Weekly Review Pulse</p>
        <h1 class="font-headline text-headline-md text-light-on-primary dark:text-dark-on-primary-container">${escapeHtml(title)}</h1>
      </div>
    </header>
    ${metaHtml}
    ${themeHtml}
    ${quotesHtml}
    ${actionsHtml}`
}

function applyWeeklyPulse(pulse) {
  setText('[data-bind="word-count"]', `${pulse.word_count || 0} / 250 words`)
  const article = $('main article')
  if (!article) return
  article.innerHTML = renderWeeklyPulseMemo(pulse)
}

function applyPulseToPage(pulse, { bannerText, syncFilter } = {}) {
  const weeks = Number(pulse.window_weeks)
  const shouldSync =
    syncFilter ??
    (WEEK_OPTIONS.includes(weeks) && !isPlaceholderPulse(pulse))
  applyPeriod(pulse, { syncFilter: shouldSync })
  const page = document.body.dataset.page
  if (page === 'dashboard') applyDashboard(pulse)
  if (page === 'weekly-pulse') applyWeeklyPulse(pulse)
  if (page === 'themes') applyThemesPage(pulse)
  if (page === 'quotes') applyQuotesPage(pulse)
  if (page === 'actions') applyActionsPage(pulse)

  const banner = $('[data-bind="api-status"]')
  if (banner) {
    if (bannerText) {
      banner.textContent = bannerText
    } else if (isPlaceholderPulse(pulse)) {
      banner.textContent = `Default ${PULSE_CONFIG.defaultWeeks}-week pulse with themes ready. Refresh for a new live analysis.`
    } else if (WEEK_OPTIONS.includes(weeks)) {
      banner.textContent = 'Live data from API'
    } else {
      banner.textContent = `Showing latest pulse (${weeks || '—'} wks). Choose 2–12 weeks to refresh.`
    }
    banner.classList.remove('hidden')
  }
}

async function ensureDefaultTwoWeekLoad(pulse) {
  if (!PULSE_CONFIG.autoLoadDefaultOnFirstVisit || hasCompletedDefaultLoad() || loadInFlight) {
    return false
  }

  const range = defaultRange()
  desiredRange = range

  const needsLiveAnalysis =
    !pulse ||
    isPlaceholderPulse(pulse) ||
    !matchesDefaultWindow(pulse) ||
    !pulseHasThemes(pulse)

  if (!needsLiveAnalysis) {
    if (pulse) commitPulseAndRange(pulse, range)
    markDefaultLoadComplete()
    return false
  }

  const banner = $('[data-bind="api-status"]')
  if (banner) {
    banner.textContent = `Loading default ${range.weeks}-week analysis with all themes…`
    banner.classList.remove('hidden')
  }

  try {
    // Keep whatever is painted until the live 2w pulse commits atomically.
    await triggerRangeRun(range, { clearDashboard: false })
    markDefaultLoadComplete()
    return true
  } catch {
    /* status already shown — still mark so we don't loop forever */
    markDefaultLoadComplete()
    return false
  }
}

async function hydrateSharedPulse({ autoStartIfMissing = false, warm = true, syncFilter } = {}) {
  const firstVisit = PULSE_CONFIG.autoLoadDefaultOnFirstVisit && !hasCompletedDefaultLoad()
  const bootRange = firstVisit ? defaultRange() : preferredRange()
  if (!desiredRange) desiredRange = displayedRange || bootRange
  // Paint chips from the persisted window before any fetch — never HTML defaults.
  if (!loadInFlight) {
    syncRangeControls(displayedRange || desiredRange || bootRange)
  } else {
    restoreDisplayedControls()
  }

  const targetRange = desiredRange || bootRange
  const wantDefault =
    Number(targetRange?.weeks) === Number(PULSE_CONFIG.defaultWeeks)

  // 1) Paint instant fallback ONLY for default/first-visit — and commit chip+data together.
  let painted = null
  if ((wantDefault || firstVisit) && !displayedPulse) {
    try {
      setLoadStatus('Loading…')
      painted = await fetchFallbackPulse()
      const paintRange = {
        mode: String(painted.window_weeks || PULSE_CONFIG.defaultWeeks),
        weeks: Number(painted.window_weeks || PULSE_CONFIG.defaultWeeks),
        period_start: painted.period_start,
        period_end: painted.period_end,
      }
      commitPulseAndRange(painted, paintRange, {
        bannerText: firstVisit
          ? `Default ${PULSE_CONFIG.defaultWeeks}-week themes loaded — confirming live analysis…`
          : 'Showing instant pulse — refreshing from API in the background…',
      })
      if (!loadInFlight) setLoadStatus('Ready')
    } catch {
      /* rare: missing public file */
    }
  } else if (!displayedPulse) {
    setLoadStatus(`Loading ${targetRange.weeks}-week pulse…`)
    showEmptyDashboard(`Loading analysis…`)
  }

  // 2) Best-effort live refresh. Only commit when pulse weeks match the target.
  let pulse = painted || displayedPulse
  try {
    if (warm) {
      warmApi({ onStatus: () => {} }).catch(() => {})
    }
    if (!loadInFlight) {
      setLoadStatus(painted || displayedPulse ? 'Refreshing live data…' : 'Loading pulse…')
    }
    pulse = await fetchLatestPulse({ allowFallback: false })

    if (pulseMatchesRange(pulse, targetRange)) {
      if (!loadInFlight) {
        commitPulseAndRange(pulse, targetRange)
        setLoadStatus('Ready')
      }
    } else if (!loadInFlight) {
      // Keep the currently displayed pulse/chip as-is; kick off the matching run.
      const banner = $('[data-bind="api-status"]')
      if (banner) {
        banner.textContent = displayedPulse
          ? `Latest API pulse is ${pulse.window_weeks || '—'} wks — starting ${targetRange.weeks}-week analysis while keeping the current view…`
          : `Starting ${targetRange.weeks}-week analysis…`
        banner.classList.remove('hidden')
      }
      if (autoStartIfMissing) {
        try {
          await triggerRangeRun(targetRange, { clearDashboard: !displayedPulse })
        } catch {
          /* status already shown */
        }
      }
    }
  } catch (err) {
    const detail = String(err.message || '')
    if (painted && wantDefault) {
      if (!loadInFlight) setLoadStatus('Ready (demo)')
      pulse = painted
    } else if (!displayedPulse) {
      const missingPulse =
        detail.includes('No pulse available') ||
        detail.includes('404') ||
        detail.toLowerCase().includes('not found')
      const banner = $('[data-bind="api-status"]')
      if (banner) {
        banner.textContent = missingPulse
          ? `No pulse yet — starting ${targetRange.weeks}-week analysis…`
          : `Could not load pulse (${detail})`
        banner.classList.remove('hidden')
      }
      showEmptyDashboard(
        missingPulse
          ? `Starting ${targetRange.weeks}-week analysis with all themes…`
          : detail || 'Could not reach the pulse API.',
      )
      if (autoStartIfMissing && !loadInFlight) {
        try {
          await triggerRangeRun(targetRange, { clearDashboard: true })
          if (firstVisit) markDefaultLoadComplete()
        } catch {
          /* status already shown */
        }
      }
      pulse = null
    } else {
      restoreDisplayedControls()
      if (!loadInFlight) setLoadStatus('Ready')
      pulse = displayedPulse
    }
  }

  // 3) First visit: ensure a real 2-week analysis (themes + quotes + actions) is loaded.
  if (firstVisit && !loadInFlight) {
    await ensureDefaultTwoWeekLoad(pulse)
  }

  return pulse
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
      tbody.innerHTML = `<tr><td colspan="5" class="px-gutter-md py-gutter-md font-body text-body-md text-light-on-surface-variant">No runs yet. Choose 2–12 weeks on the dashboard to start one.</td></tr>`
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
  } catch (err) {
    const detail = err?.message ? String(err.message).slice(0, 160) : ''
    tbody.innerHTML = `<tr><td colspan="5" class="px-gutter-md py-gutter-md font-body text-body-md text-light-on-surface-variant">Could not load run history${detail ? ` — ${escapeHtml(detail)}` : ''}. Retry in a few seconds.</td></tr>`
  }
}

wireWeekFilter()
wireRunButtons()
wireEmailButtons()
hydrateSharedPulse({ autoStartIfMissing: true })
hydrateHistory()
if (document.body.dataset.page === 'new-run') {
  renderNewRunSteps({ activeIndex: -1 })
  setNewRunElapsed('Idle — pick a week window, then Start weekly run')
}
