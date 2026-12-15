import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  isoToday,
  isoWeeksAgo,
  pulseMatchesRange,
  runPayloadFromRange,
  weeksFromPeriod,
} from './range-math.js'

describe('week chip date math', () => {
  it('maps 2w and 4w chips to exact whole-week spans', () => {
    const end = '2026-12-15'
    for (const weeks of [2, 4, 6, 8, 10, 12]) {
      const start = isoWeeksAgo(weeks, end)
      assert.equal(weeksFromPeriod(start, end), weeks, `${weeks}w span`)
    }
  })

  it('builds a 4w run payload the API custom-range path accepts', () => {
    const range = {
      weeks: 4,
      period_start: isoWeeksAgo(4, '2026-12-15'),
      period_end: '2026-12-15',
    }
    const payload = runPayloadFromRange(range)
    assert.equal(payload.period_start, '2026-11-17')
    assert.equal(payload.period_end, '2026-12-15')
    assert.equal(weeksFromPeriod(payload.period_start, payload.period_end), 4)
    assert.equal('weeks' in payload, false)
    assert.equal(payload.fast, true)
  })

  it('matches a live 4w pulse to the selected 4w chip', () => {
    const range = {
      weeks: 4,
      period_start: '2026-11-17',
      period_end: '2026-12-15',
    }
    const pulse = {
      window_weeks: 4,
      period_start: '2026-11-17',
      period_end: '2026-12-15',
    }
    assert.equal(pulseMatchesRange(pulse, range), true)
  })

  it('rejects demo/fallback pulse when switching away from default 2w', () => {
    const range = { weeks: 4, period_start: '2026-11-17', period_end: '2026-12-15' }
    const demo = {
      window_weeks: 2,
      period_start: '2026-12-01',
      period_end: '2026-12-15',
      is_demo_fixture: true,
    }
    assert.equal(
      pulseMatchesRange(demo, range, { defaultWeeks: 2, isPlaceholder: true }),
      false,
    )
  })

  it('does not treat a 2w pulse as a 4w match', () => {
    const range = { weeks: 4, period_start: '2026-11-17', period_end: '2026-12-15' }
    const pulse = {
      window_weeks: 2,
      period_start: '2026-12-01',
      period_end: '2026-12-15',
    }
    assert.equal(pulseMatchesRange(pulse, range), false)
  })

  it('isoToday returns YYYY-MM-DD', () => {
    assert.match(isoToday(new Date('2026-12-15T08:00:00')), /^\d{4}-\d{2}-\d{2}$/)
  })
})
