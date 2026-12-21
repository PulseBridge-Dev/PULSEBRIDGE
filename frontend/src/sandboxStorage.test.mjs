import assert from 'node:assert/strict'
import test from 'node:test'

import { clearSandboxRunId, loadSandboxState, saveSandboxState } from './sandboxStorage.ts'

function memoryStorage() {
  const map = new Map()
  return {
    getItem(key) {
      return map.get(key) ?? null
    },
    setItem(key, value) {
      map.set(key, String(value))
    },
    removeItem(key) {
      map.delete(key)
    },
  }
}

test('sandbox storage persists session scope and run id and isolates separate sessions', () => {
  const storageA = memoryStorage()
  const storageB = memoryStorage()

  saveSandboxState(storageA, { sessionToken: 'tok_a', runId: 'sbx_a' })
  saveSandboxState(storageB, { sessionToken: 'tok_b', runId: 'sbx_b' })

  assert.deepEqual(loadSandboxState(storageA), { sessionToken: 'tok_a', runId: 'sbx_a' })
  assert.deepEqual(loadSandboxState(storageB), { sessionToken: 'tok_b', runId: 'sbx_b' })

  clearSandboxRunId(storageA)
  assert.deepEqual(loadSandboxState(storageA), { sessionToken: 'tok_a', runId: null })
  assert.deepEqual(loadSandboxState(storageB), { sessionToken: 'tok_b', runId: 'sbx_b' })
})
