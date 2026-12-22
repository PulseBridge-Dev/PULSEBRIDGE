import { useEffect, useState } from 'react'
import { api } from './api'
import type { EventSummary } from './events'
import type { Incident } from './incidents'
import { IncidentCards } from './IncidentCards'
import { DeliveryTimeline } from './DeliveryTimeline'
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
  event: EventSummary
  incidents: Incident[]
}

const SCENARIO_OPTIONS: Array<{ id: ScenarioId; label: string; summary: string }> = [
  {
    id: 'timeout_blocked',
    label: 'CRM timeout',
    summary: 'Orders and Team chat accept the payment. CRM stops responding.',
  },
  {
    id: 'confirmed_rejection',
    label: 'HTTP 422 rejection',
    summary: 'CRM rejects a customer update. Inspect the response before reviewing a replay.',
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
      if (location.hash !== '#sandbox') location.hash = 'sandbox'
      setRun(created)
      setNotice('Scenario started.')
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
      if (location.hash !== '#sandbox') location.hash = 'sandbox'
      setRun(updated)
      setNotice('Scenario reset.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reset sandbox run.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="sandbox-panel" aria-label="Sandbox scenarios">
      <div className="card scenario-panel">
        <div className="event-filters" role="group" aria-label="Scenario">
          {SCENARIO_OPTIONS.map(option => (
            <button key={option.id} aria-pressed={scenarioId === option.id}
              disabled={busy || loading} onClick={() => setScenarioId(option.id)}>
              {option.label}
            </button>
          ))}
        </div>
        <p>{SCENARIO_OPTIONS.find(o => o.id === scenarioId)?.summary}</p>
        <div className="scenario-actions">
          <button className="primary" disabled={busy || loading} onClick={handleStartRun}>
            {busy ? 'Working…' : 'Start run'}
          </button>
          {run && <button className="cta" disabled={busy} onClick={handleResetRun}>Reset run</button>}
          {notice && <small role="status">{notice}</small>}
        </div>
        {error && <p role="alert">{error}</p>}
        {loading && <p role="status">Restoring sandbox session…</p>}
      </div>
      {run && (
        <section key={run.run_id + '/' + run.reset_count} aria-labelledby="active-run">
          <header className="run-heading">
            <h2 id="active-run">{run.event.event_type}</h2>
            <span>{run.event.event_id} · {run.event.source_name}</span>
          </header>
          <IncidentCards groups={run.incidents} run={run.run_id} />
          <article className="card sandbox-history">
            <DeliveryTimeline run={run.run_id} deliveries={run.event.deliveries.map(d => ({
              id: d.delivery_id, destination: d.destination_name, attempts: d.attempts, status: d.status,
            }))} />
            <details className="run-details">
              <summary>Run details</summary>
              <p>Run <code>{run.run_id}</code> · {run.reset_count} resets</p>
              <p>Expires <time dateTime={run.expires_at}>{new Date(run.expires_at).toUTCString()}</time></p>
              {run.event.deliveries.map(d => (
                <p key={d.delivery_id}>{d.destination_name} · Operation key <code>{d.operation_key}</code> · Config v{d.config_version} · Generation {d.generation}</p>
              ))}
            </details>
          </article>
        </section>
      )}
    </section>
  )
}
