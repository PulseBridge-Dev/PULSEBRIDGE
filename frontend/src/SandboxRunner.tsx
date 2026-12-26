import { Skeleton } from './Skeleton'
import { useEffect, useState } from 'react'
import { api, hosted, sandboxCookie } from './api'
import type { EventSummary } from './events'
import type { Incident } from './incidents'
import { IncidentCards } from './IncidentCards'
import { DeliveryTimeline } from './DeliveryTimeline'
import { browserStorage, clearSandboxRunId, loadSandboxState, saveSandboxState } from './sandboxStorage'

type ScenarioId = 'timeout_blocked' | 'confirmed_rejection'

interface SandboxRun {
  run_id: string
  scenario_id: ScenarioId
  status: 'active'
  reset_count: number
  replay_id?: string | null
  receipt_confirmed?: boolean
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

type RunAction = 'start' | 'reset' | 'replay' | 'reconcile'

export function SandboxRunner() {
  const [scenarioId, setScenarioId] = useState<ScenarioId>('timeout_blocked')
  const [run, setRun] = useState<SandboxRun | null>(null)
  const [loading, setLoading] = useState(true)
  const [actionPending, setActionPending] = useState<RunAction | null>(null)
  const busy = actionPending !== null
  const draft = actionPending === 'start' || actionPending === 'reset'
  const draftId = actionPending === 'reset' ? run?.scenario_id : scenarioId
  const [paused, setPaused] = useState(false)
  const [stale, setStale] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    const storage = browserStorage()
    const { sessionToken, runId } = loadSandboxState(storage)

    async function restoreRun() {
      if ((!sandboxCookie && !sessionToken) || !runId) {
        setLoading(false)
        return
      }
      try {
        const response = await api(`/sandbox/runs/${encodeURIComponent(runId)}`, {
          headers: sessionToken ? { 'X-PB-Sandbox-Session': sessionToken } : {},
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

  const pending = run?.event.deliveries.some(d => ['queued', 'pending', 'replay_queued'].includes(d.status))
  const crm = run?.event.deliveries.find(d => d.destination_id === 'ep_crm_sync')
  const runId = run?.run_id
  const expires = run?.expires_at
  const disabled = busy || loading || paused || stale

  useEffect(() => {
    if (!hosted || busy || loading) return
    const controller = new AbortController()
    let timer: number
    async function refresh() {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)])
      try {
        const response = await api('/sandbox/status', { signal })
        if (!response.ok) throw Error()
        const status = await response.json()
        if (controller.signal.aborted) return
        setPaused(status.paused)
        if (runId && pending) {
          const { sessionToken } = loadSandboxState(browserStorage())
          if (!sandboxCookie && !sessionToken) throw Error()
          const result = await api('/sandbox/runs/' + encodeURIComponent(runId), {
            signal, headers: sessionToken ? { 'X-PB-Sandbox-Session': sessionToken } : {},
          })
          if (result.status === 404) {
            clearSandboxRunId(browserStorage())
            setRun(null)
            setNotice('This run has expired. Start another scenario.')
          } else {
            if (!result.ok) throw Error()
            const data: SandboxRun = await result.json()
            if (!controller.signal.aborted) setRun(data)
          }
        }
        if (!controller.signal.aborted) setStale(false)
      } catch {
        if (!controller.signal.aborted) setStale(true)
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(refresh, pending && !paused ? 1200 : 6000)
      }
    }
    void refresh()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [runId, pending, paused, busy, loading])

  useEffect(() => {
    if (!expires) return
    const timer = window.setTimeout(() => {
      if (loadSandboxState(browserStorage()).runId === runId) clearSandboxRunId(browserStorage())
      setRun(null)
      setNotice('This run has expired. Start another scenario.')
    }, Math.max(0, Date.parse(expires) - Date.now()))
    return () => clearTimeout(timer)
  }, [expires, runId])

  async function updateRun(action: RunAction) {
    if (disabled) return
    setActionPending(action)
    setError(null)
    setNotice(null)
    const storage = browserStorage()
    const { sessionToken } = loadSandboxState(storage)
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (sessionToken) headers['X-PB-Sandbox-Session'] = sessionToken
    const start = action === 'start'
    try {
      const path = start ? '/sandbox/runs' : '/sandbox/runs/' + encodeURIComponent(runId!) + '/' + action
      const response = await api(path, {
        method: 'POST', headers,
        body: start ? JSON.stringify({ scenario_id: scenarioId }) : undefined,
      })
      if (response.status === 404) {
        clearSandboxRunId(storage)
        setRun(null)
        setNotice('This run is no longer available. Start another scenario.')
        return
      }
      if (response.status === 429 && response.headers.has('Retry-After'))
        throw Error('Too many requests. Try again in ' + response.headers.get('Retry-After') + ' seconds.')
      if (response.status === 429) throw Error(start
        ? 'Run limit reached. Reset a run or wait for one to expire.'
        : 'Reset limit reached. Start another run when capacity is available.')
      if (response.status === 409) throw Error('No matching recovery is available. Reload to check the latest evidence.')
      if (!response.ok) throw Error('Sandbox unavailable. Please try again later.')
      const data: SandboxRun = await response.json()
      const token = sandboxCookie ? null : response.headers.get('X-PB-Sandbox-Session') ?? sessionToken
      saveSandboxState(storage, { sessionToken: token, runId: data.run_id })
      if (location.hash.startsWith('#sandbox?')) location.hash = 'sandbox'
      setScenarioId(data.scenario_id)
      setRun(data)
      if (start || action === 'reset') setNotice(start ? 'Scenario started.' : 'Scenario reset.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update this run.')
    } finally {
      setActionPending(null)
    }
  }

  return (
    <section className="sandbox-panel" aria-label="Sandbox scenarios">
      {hosted && <div className="sandbox-status" role="status">
        <span>{paused ? 'Sandbox paused. Existing results are read-only.' : stale
          ? 'Connection interrupted. Retrying…' : 'Synthetic data · Fixed receivers'}</span>
        <a href={paused || stale ? '/walkthrough/' : 'https://github.com/Rudranilkesh/PULSEBRIDGE/issues/new'}>
          {paused || stale ? 'Static walkthrough →' : 'Give feedback on GitHub ↗'}
        </a>
      </div>}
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
          <button className="primary" disabled={disabled} onClick={() => updateRun('start')}>
            {actionPending === 'start' ? 'Starting…' : 'Start run'}
          </button>
          {run && <button className="cta" disabled={disabled} onClick={() => updateRun('reset')}>Reset run</button>}
          {notice && <small role="status">{notice}</small>}
        </div>
        {error && <p role="alert">{error}</p>}
      </div>
      {loading && <Skeleton compact label="Restoring sandbox session" />}
      {!loading && !run && !draft && !error && <div className="card pb-empty">
        <h2>Delivery timeline</h2>
        <p>Choose a scenario and start a run to compare the three receivers’ responses.</p>
      </div>}
      {draft && <section className="card pb-draft" role="status">
        <h2>{SCENARIO_OPTIONS.find(option => option.id === draftId)?.label}</h2>
        <p>{actionPending === 'reset' ? 'Resetting the run…' : 'Starting a new run…'}</p>
        <ul>{['Orders', 'Team chat', 'CRM'].map(name =>
          <li key={name}>{name}<span>Pending</span></li>)}</ul>
      </section>}
      {run && !draft && (
        <section key={run.run_id + '/' + run.reset_count} aria-labelledby="active-run">
          <header className="run-heading">
            <h2 id="active-run">{run.event.event_type}</h2>
            <span>{run.event.event_id} · {run.event.source_name}</span>
          </header>
          <a className="run-overview" href="#overview?scope=sandbox">View run metrics →</a>
          <IncidentCards confirmed={run.receipt_confirmed} groups={run.incidents} run={run.run_id} />
          {hosted && <div className="recovery-action" role="status">
            {actionPending === 'replay' ? <p>Requesting a CRM replay…</p>
              : actionPending === 'reconcile' ? <p>Checking the CRM receipt…</p>
              : pending ? <p>{paused ? 'Delivery queued until the sandbox resumes.' : 'Processing delivery attempts…'}</p>
              : run.receipt_confirmed ? <p><strong>Receipt confirmed.</strong> No replay is needed.</p>
              : crm?.status === 'outcome_unknown' ? <>
                <p>CRM may have saved this change. Check the operation key before sending anything again.</p>
                <button className="primary" disabled={disabled} onClick={() => updateRun('reconcile')}>Check CRM receipt</button>
              </> : crm?.status === 'rejected' && crm.attempts.at(-1)?.http_status === 422 ? <>
                <p>CRM rejected the field mapping. Apply the sample fix and resend only to CRM. Orders and Team chat keep their original receipts.</p>
                <button className="primary" disabled={disabled} onClick={() => updateRun('replay')}>Fix and replay CRM</button>
              </> : crm?.status === 'delivered' && run.replay_id
                ? <p><strong>CRM recovered.</strong> One replay delivered. Audit receipt <code>{run.replay_id}</code></p>
                : <p>Review the latest attempts. No automatic recovery is available.</p>}
          </div>}
          <p className="run-expiry">Run expires <time dateTime={run.expires_at}>{new Date(run.expires_at).toUTCString()}</time>. Resetting keeps this deadline.</p>
          <article className="card sandbox-history">
            <DeliveryTimeline run={run.run_id} deliveries={run.event.deliveries.map(d => ({
              id: d.delivery_id, destination: d.destination_name, attempts: d.attempts, status: d.status,
            }))} />
            <details className="run-details">
              <summary>Run details</summary>
              <p>Run <code>{run.run_id}</code> · {run.reset_count} resets</p>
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
