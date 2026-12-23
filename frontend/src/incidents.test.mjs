import assert from 'node:assert/strict'
import test from 'node:test'
import { timelineLink, matchesTarget, explain } from './incidents.ts'

const row = { event_id: 'evt_104', delivery_id: 'del_crm', attempt_id: 'a2', outcome: 'timeout',
  http_status: null, previous_http_status: 429, latency_ms: 5000, status: 'outcome_unknown' }

test('links identify a single attempt and stay inside the sandbox run', () => {
  const href = timelineLink(row)
  assert.equal(href, '#events/evt_104?delivery=del_crm&attempt=a2')
  const query = new URLSearchParams(href.split('?')[1])
  assert(matchesTarget(query, 'del_crm', 'a2'))
  assert(!matchesTarget(query, 'del_other', 'a2'))
  assert(!matchesTarget(query, 'del_crm', 'a1'))
  assert.equal(timelineLink(row, 'run1'), '#sandbox?run=run1&delivery=del_crm&attempt=a2')
})

test('guidance distinguishes a lost response from an explicit rejection or pending retry', () => {
  assert.match(explain(row), /429.*5,000 ms.*unknown/i)
  assert.match(explain({ ...row, previous_http_status: null, status: 'rejected', outcome: 'rejected', http_status: 422 }), /422.*reject/i)
  assert.match(explain({ ...row, status: 'pending', outcome: 'rate_limited', http_status: 429 }), /429.*retry/i)
})

test('a failed connection without an HTTP response does not imply a receiver rejection', () => {
  const message = explain({ ...row, previous_http_status: null, outcome: 'network_error', status: 'rejected' })
  assert.match(message, /connection/i)
  assert.doesNotMatch(message, /receiver rejected/i)
})
