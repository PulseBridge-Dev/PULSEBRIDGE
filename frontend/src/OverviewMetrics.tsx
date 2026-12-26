import { Skeleton } from './Skeleton'
import { useEffect, useState } from 'react'
import { api, hosted, sandboxCookie } from './api'
import { deliveryStatusLabels, type DeliveryStatus, type EventSummary } from './events'
import { age, eventLink, summarizeCounts, type Metrics } from './metrics'
import { type Incident, timelineLink } from './incidents'
import { IncidentCards, ProjectIncidents } from './IncidentCards'
import { browserStorage, loadSandboxState } from './sandboxStorage'
import './overview.css'

type Run = { receipt_confirmed?: boolean; run_id: string; event: EventSummary; metrics: Metrics; incidents: Incident[] }
type Snapshot = { data: Metrics; run?: Run }
const ranges = ['1h', '24h', '7d']
const statuses: DeliveryStatus[] = ['delivered', 'rejected', 'outcome_unknown', 'pending', 'queued', 'replay_queued']
const workerLabels = { unknown: 'No heartbeat', running: 'Running', stale: 'Heartbeat stale', stopped: 'Stopped' }

async function loadSnapshot(sandbox: boolean, range: string, signal: AbortSignal, fresh: boolean): Promise<Snapshot | null> {
  if (sandbox) {
    const { sessionToken, runId } = loadSandboxState(browserStorage())
    if ((!sandboxCookie && !sessionToken) || !runId) return null
    const response = await api('/sandbox/runs/' + encodeURIComponent(runId), {
      headers: sessionToken ? { 'X-PB-Sandbox-Session': sessionToken } : {}, signal,
    })
    if (response.status === 404) return null
    if (!response.ok) throw Error()
    const run: Run = await response.json()
    if (run.run_id !== runId) throw Error()
    return { data: run.metrics, run }
  }
  const response = await api('/v1/metrics?window=' + range + (fresh ? '&fresh=true' : ''), { signal })
  if (!response.ok) throw Error()
  const data: Metrics | null = await response.json()
  return data && { data }
}

function linkedAttempt(run: Run, status: DeliveryStatus) {
  const d = run.event.deliveries.find(row => row.status === status)
  const a = d?.attempts.at(-1)
  if (!d || !a) return '#sandbox'
  return timelineLink({ ...a, delivery_id: d.delivery_id, event_id: run.event.event_id }, run.run_id)
}

function DeliveryReport({ data, run }: Snapshot) {
  const { waiting, resolved, rate } = summarizeCounts(data.counts)
  return (
    <>
      <div className="card report">
        <div className="report-main">
          <div className="report-lead">
            <div>
              <h2>Delivered</h2>
              <strong>{data.counts.delivered} of {data.total}</strong>
              <p>{resolved ? rate + ' success across ' + resolved + (resolved === 1 ? ' confirmed outcome' : ' confirmed outcomes') : 'No confirmed outcomes yet'}</p>
            </div>
            <a href={run ? '#sandbox' : eventLink(data)}>
              {data.events} {data.events === 1 ? 'event' : 'events'} · {data.total} {data.total === 1 ? 'delivery' : 'deliveries'} →
            </a>
          </div>
          <div className="outcome-track" aria-hidden="true">
            {statuses.map(s => data.counts[s] > 0 && <span key={s} data-kind={s} style={{ flex: data.counts[s] }} />)}
          </div>
          <div className="report-counts">
            {statuses.map(s => {
              const label = <><span data-kind={s} />{s === 'pending' ? 'Retry pending' : deliveryStatusLabels[s]}<strong>{data.counts[s]}</strong></>
              return data.counts[s] > 0
                ? <a key={s} href={run ? linkedAttempt(run, s) : eventLink(data, s)}>{label}</a>
                : <div key={s}>{label}</div>
            })}
          </div>
          <p>{waiting} waiting · {data.counts.outcome_unknown} unknown. Both are excluded from the success rate.</p>
        </div>
        <dl className="report-facts">
          <div><dt>Recovered by retry</dt><dd>{data.retry_recoveries}</dd></div>
          <div><dt>Attempt latency · p95</dt><dd>{data.p95_ms === null ? '—' : data.p95_ms.toLocaleString('en-US') + ' ms'}</dd></div>
          {!run && <>
            <div><dt>Jobs due now</dt><dd>{data.due_jobs}</dd></div>
            <div><dt>Oldest due job</dt><dd>{age(data.oldest_due_seconds)}</dd></div>
          </>}
        </dl>
      </div>
      {data.worker && (
        <div className="worker-health" data-worker={data.worker}>
          <strong>Worker · {workerLabels[data.worker]}</strong>
          <span>{data.heartbeat_at ? 'Last heartbeat ' + new Date(data.heartbeat_at).toUTCString() : 'Awaiting the first worker signal'}</span>
          {!!data.due_jobs && (data.worker !== 'running' || (data.oldest_due_seconds ?? 0) >= 60) &&
            <p>Work is overdue. Check the delivery worker and its connection. <a href="#events">Inspect events →</a></p>}
        </div>
      )}
      {data.destinations.length > 0 ? (
        <details className="destination-breakdown">
          <summary>By destination ({data.destinations.length})</summary>
          <table>
            <thead><tr><th>Destination</th><th>Delivered</th><th>Waiting</th><th>Total</th></tr></thead>
            <tbody>{data.destinations.map((d, i) => (
              <tr key={i}><th scope="row">{d.name}</th><td>{d.delivered}</td><td>{d.pending}</td><td>{d.total}</td></tr>
            ))}</tbody>
          </table>
        </details>
      ) : <p>No events in this period. <a href="#sources">Check sources →</a></p>}
      {run ? <IncidentCards confirmed={run.receipt_confirmed} groups={run.incidents} run={run.run_id} />
        : data.since && <ProjectIncidents key={data.refreshed_at} since={data.since} until={data.refreshed_at} />}
    </>
  )
}

export function OverviewMetrics({ sandbox, range, onRefresh }: {
  sandbox: boolean; range: string; onRefresh: () => void
}) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [state, setState] = useState<'loading' | 'ready' | 'stale'>('loading')
  const [revision, refresh] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    let busy = false
    async function update() {
      if (busy || document.hidden) return
      busy = true
      try {
        const next = await loadSnapshot(sandbox, range, AbortSignal.any([controller.signal, AbortSignal.timeout(12000)]), revision > 0)
        if (controller.signal.aborted) return
        setSnapshot(next)
        setState('ready')
      } catch {
        if (!controller.signal.aborted) setState('stale')
      } finally {
        busy = false
      }
    }
    void update()
    const timer = window.setInterval(update, 30000)
    document.addEventListener('visibilitychange', update)
    return () => {
      controller.abort()
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', update)
    }
  }, [sandbox, range, revision])

  return (
    <section className="overview-metrics" aria-label="Delivery metrics">
      <div className="report-tools">
        {!hosted && <div className="report-switch" role="group" aria-label="Data source">
          <a href="#overview" aria-current={!sandbox ? 'page' : undefined}>Project</a>
          <a href="#overview?scope=sandbox" aria-current={sandbox ? 'page' : undefined}>Sandbox run</a>
        </div>}
        {!sandbox && <div className="report-switch" role="group" aria-label="Events received in the last">
          {ranges.map(value => <a key={value} href={'#overview?window=' + value}
            aria-current={range === value ? 'page' : undefined}>{value}</a>)}
        </div>}
        <button className="cta" disabled={state === 'loading'} onClick={() => {
          setState('loading')
          refresh(v => v + 1)
          onRefresh()
        }}>{state === 'loading' ? 'Refreshing…' : 'Refresh'}</button>
      </div>
      <div className="report-caption">
        <span>{sandbox ? 'Simulated · ' + (snapshot?.run?.event.event_type ?? 'Current browser session') : 'Events received in the last ' + range + ' · Live queue'}</span>
        {snapshot && <time dateTime={snapshot.data.refreshed_at}>Updated {new Date(snapshot.data.refreshed_at).toISOString().slice(11, 19)} UTC</time>}
      </div>
      {state === 'stale' && <p role="alert">Couldn’t refresh metrics. {snapshot ? 'Showing the last successful update.' : 'Check the connection and try again.'}</p>}
      {snapshot ? <DeliveryReport {...snapshot} /> : state === 'loading'
        ? <Skeleton label="Loading delivery metrics" /> : state === 'ready' && (
        <p className="card pb-empty" role="status">{sandbox
          ? <>No active run in this browser. <a href="#sandbox">Start a scenario →</a></>
          : <>No project configured. <a href="#sources">Connect a source →</a></>}</p>
      )}
    </section>
  )
}
