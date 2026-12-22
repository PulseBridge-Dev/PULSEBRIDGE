import assert from 'node:assert/strict'
import test from 'node:test'

import { POLL_INTERVAL_MS, applyRefreshFailure, shouldPoll } from './polling.ts'

test('polling runs every 5s when visible and pauses when tab is hidden or dialog open', () => {
  assert.equal(POLL_INTERVAL_MS, 5000)
  const activeEvents = [{ deliveries: [{ status: 'pending' }] }]
  assert.equal(shouldPoll(true, activeEvents, false, false), true)
  assert.equal(shouldPoll(true, activeEvents, true, false), false)
  assert.equal(shouldPoll(true, activeEvents, false, true), false)
  assert.equal(shouldPoll(false, [{ deliveries: [{ status: 'delivered' }] }], false, false), false)
  assert.equal(shouldPoll(false, activeEvents, false, false), true)
})

test('refresh failure preserves cached data and marks state stale', () => {
  const cached = [{ id: 'evt_104', deliveries: [] }]
  const preserved = applyRefreshFailure(cached, true)
  assert.equal(preserved.events, cached)
  assert.equal(preserved.stale, true)
  assert.equal(preserved.error, false)

  const empty = applyRefreshFailure([], false)
  assert.equal(empty.stale, false)
  assert.equal(empty.error, true)
})
