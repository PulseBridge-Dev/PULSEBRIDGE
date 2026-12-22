import test from 'node:test'
import assert from 'node:assert/strict'
import { summarizeCounts, eventLink, age } from './metrics.ts'

test('queued work stays separate from terminal outcomes and no results have no success rate', () => {
  const counts = { delivered: 3, rejected: 1, outcome_unknown: 1, queued: 2, replay_queued: 3, pending: 4 }
  assert.deepEqual(summarizeCounts(counts), { waiting: 9, resolved: 4, rate: '75%' })
  assert.equal(summarizeCounts({ ...counts, delivered: 0, rejected: 0 }).rate, '—')
  assert.equal(age(null), '—')
  assert.equal(age(0), '0s')
  assert.equal(age(3720), '1h 2m')
})

test('status links preserve the UTC interval returned by the API', () => {
  const data = { since: '2026-12-21T11:12:00Z', refreshed_at: '2026-12-22T11:12:00Z' }
  const url = new URL(eventLink(data, 'outcome_unknown'), 'http://localhost/')
  const [route, query] = url.hash.split('?')
  assert.equal(route, '#events')
  assert.deepEqual(Object.fromEntries(new URLSearchParams(query)),
    { status: 'outcome_unknown', since: data.since, until: data.refreshed_at })
})
