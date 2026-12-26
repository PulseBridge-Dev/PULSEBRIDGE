import test from 'node:test'
import assert from 'node:assert/strict'
import { workspaceRoute } from './access.ts'

test('only the demo and its scoped metrics bypass private sign-in', () => {
  for (const path of ['events', 'events/evt_a?scope=sandbox', 'overview?window=7d', 'sources'])
    assert.equal(workspaceRoute(path, false), 'private')
  for (const path of ['sandbox', 'overview?scope=sandbox'])
    assert.equal(workspaceRoute(path, false), 'public')
  assert.equal(workspaceRoute('faq', false), 'site')
})

test('hosted demo cannot enter the private workspace', () => {
  for (const path of ['events', 'events/evt_a', 'sources'])
    assert.equal(workspaceRoute(path, true), 'sandbox')
  assert.equal(workspaceRoute('overview', true), 'public')
})
