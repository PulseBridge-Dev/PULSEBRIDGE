import { useEffect, useState } from 'react'
import { api } from './api'
import { deliveryStatusLabels, type DeliveryStatus } from './events'
import { clearSandboxRunId, loadSandboxState, saveSandboxState } from './sandboxStorage'

type ScenarioId = 'timeout_blocked' | 'confirmed_rejection'

interface SandboxRun {
  run_id: string
  scenario_id: ScenarioId
  status: 'active'
  reset_count: number
  created_at: string
  updated_at: string
  expires_at: string
  event: {
    event_id: string
    external_event_id: string
    event_type: string
    source_name: string
    received_at: string
    deliveries: Array<{
      delivery_id: string
      destination_name: string
      status: DeliveryStatus
      operation_key: string
      config_version: number
      generation: number
      attempts: Array<{
        attempt_id: string
        attempt_number: number
        outcome: string
        http_status: number | null
        evidence: string
      }>
    }>
  }
}

const SCENARIO_OPTIONS: Array<{ id: ScenarioId; label: string; summary: string }> = [
  {
    id: 'timeout_blocked',
    label: 'CRM timeout (evt_104 · replay blocked)',
    summary: 'Orders API (204) and Team chat (200) succeed; CRM sync times out and blocks replay.',
  },
  {
    id: 'confirmed_rejection',
    label: 'CRM 422 rejection (evt_103 · replay eligible)',
    summary: 'CRM sync confirms an HTTP 422 rejection and can be safely replayed after repair.',
  },
]

function browserStorage(): Storage | null {
  try {
    return typeof window !== 'undefined' ? window.localStorage : null
  } catch {
    return null
  }
}

export function SandboxRunner() {
  const [scenarioId, setScenarioId] = useState<ScenarioId>('timeout_blocked')
  const [run, setRun] = useState<SandboxRun | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    const storage = browserStorage()
    const { sessionToken, runId } = loadSandboxState(storage)

    async function restoreRun() {
      if (!sessionToken || !runId) {
        setLoading(false)
        return
      }
      try {
        const response = await api(`/sandbox/runs/${encodeURIComponent(runId)}`, {
          headers: { 'X-PB-Sandbox-Session': sessionToken },
          signal: controller.signal,
        })
        if (controller.signal.aborted) return
        if (response.status === 404) {
          clearSandboxRunId(storage)
          setNotice('Your previous sandbox run expired or is no longer available. Start a new run below.')
          return
        }
        if (!response.ok) throw new Error('Could not load sandbox run.')
        const data = (await response.json()) as SandboxRun
        setRun(data)
        setScenarioId(data.scenario_id)
      } catch {
        if (!controller.signal.aborted) {
          setError('Unable to restore the sandbox run right now.')
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }

    void restoreRun()
    return () => controller.abort()
  }, [])

  async function handleStartRun() {
    if (busy) return
    setBusy(true)
    setError(null)
    setNotice(null)

    const storage = browserStorage()
    const { sessionToken } = loadSandboxState(storage)
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (sessionToken) headers['X-PB-Sandbox-Session'] = sessionToken

    try {
      const response = await api('/sandbox/runs', {
        method: 'POST',
        headers,
        body: JSON.stringify({ scenario_id: scenarioId }),
      })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        const msg =
          body && typeof body === 'object' && 'error' in body && body.error && typeof body.error === 'object' && 'message' in body.error
            ? String(body.error.message)
            : 'Could not start sandbox run.'
        throw new Error(msg)
      }
      const nextToken = response.headers.get('X-PB-Sandbox-Session') ?? sessionToken
      const created = (await response.json()) as SandboxRun
      saveSandboxState(storage, { sessionToken: nextToken, runId: created.run_id })
      setRun(created)
      setNotice(`Started sandbox run ${created.run_id}.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start sandbox run.')
    } finally {
      setBusy(false)
    }
  }

  async function handleResetRun() {
    if (busy || !run) return
    setBusy(true)
    setError(null)
    setNotice(null)

    const storage = browserStorage()
    const { sessionToken } = loadSandboxState(storage)
    if (!sessionToken) {
      clearSandboxRunId(storage)
      setRun(null)
      setNotice('Sandbox session expired. Start a new run.')
      setBusy(false)
      return
    }

    try {
      const response = await api(`/sandbox/runs/${encodeURIComponent(run.run_id)}/reset`, {
        method: 'POST',
        headers: { 'X-PB-Sandbox-Session': sessionToken },
      })
      if (response.status === 404) {
        clearSandboxRunId(storage)
        setRun(null)
        setNotice('This sandbox run has expired. Start a new run below.')
        return
      }
      if (!response.ok) throw new Error('Could not reset sandbox run.')
      const updated = (await response.json()) as SandboxRun
      setRun(updated)
      setNotice(`Reset sandbox run ${updated.run_id} (reset #${updated.reset_count}).`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reset sandbox run.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card connection" aria-labelledby="sandbox-title">
      <div className="card-heading">
        <div>
          <h2 id="sandbox-title">Hosted sandbox runner</h2>
          <p>Run an isolated, fixture-only webhook scenario scoped to this browser session.</p>
        </div>
        <div className="replay-actions">
          <button type="button" className="primary" disabled={busy} onClick={() => void handleStartRun()}>
            {busy ? 'Working…' : 'Start Run'}
          </button>
          {run && (
            <button type="button" className="cta" disabled={busy} onClick={() => void handleResetRun()}>
              Reset
            </button>
          )}
        </div>
      </div>

      <div className="event-toolbar" style={{ padding: '0 20px 20px' }}>
        <label className="replay-field">
          Scenario
          <select
            value={scenarioId}
            onChange={(e) => setScenarioId(e.target.value as ScenarioId)}
            disabled={busy}
          >
            {SCENARIO_OPTIONS.map((option) => (
              <option key={option.id} value={option.id}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <p className="muted">
          {SCENARIO_OPTIONS.find((o) => o.id === scenarioId)?.summary}
        </p>

        {notice && (
          <div className="replay-callout ok" role="status">
            {notice}
          </div>
        )}
        {error && (
          <div className="replay-callout blocked" role="alert">
            {error}
          </div>
        )}

        {loading ? (
          <p role="status">Restoring sandbox session…</p>
        ) : run ? (
          <article className="card event-card" aria-label="Active sandbox run">
            <div className="event-heading">
              <div>
                <h3>{run.event.event_type}</h3>
                <p>
                  Run <code>{run.run_id}</code> · Event <code>{run.event.event_id}</code> · Resets:{' '}
                  {run.reset_count}
                </p>
                <p className="muted">
                  Expires <time dateTime={run.expires_at}>{run.expires_at}</time>
                </p>
              </div>
              <span className="event-count">{run.status}</span>
            </div>
            {run.event.deliveries.map((delivery) => (
              <details className="delivery" key={delivery.delivery_id} open>
                <summary>
                  <strong>{delivery.destination_name}</strong>
                  <span className={`delivery-status ${delivery.status}`}>
                    {deliveryStatusLabels[delivery.status] ?? delivery.status}
                  </span>
                </summary>
                <p className="operation">
                  Operation key <code>{delivery.operation_key}</code> · Config v
                  {delivery.config_version} · Generation {delivery.generation}
                </p>
                <ol className="attempts">
                  {delivery.attempts.map((attempt) => (
                    <li key={attempt.attempt_id}>
                      <strong>
                        Attempt #{attempt.attempt_number} · {attempt.outcome}
                        {attempt.http_status !== null ? ` · HTTP ${attempt.http_status}` : ''}
                      </strong>
                      <p>{attempt.evidence}</p>
                    </li>
                  ))}
                </ol>
              </details>
            ))}
          </article>
        ) : (
          <p className="muted">No active sandbox run in this browser session yet.</p>
        )}
      </div>
    </section>
  )
}
