import { useEffect, useState } from 'react'
import { api } from './api'
import { attemptLabels } from './DeliveryTimeline'
import { explain, timelineLink, type Evidence, type Incident } from './incidents'
import './incidents.css'

const states = { outcome_unknown: 'Replay blocked', rejected: 'Rejected', pending: 'Retry pending' }

function EvidenceLink({ row, run }: { row: Evidence; run?: string }) {
  const href = timelineLink(row, run)
  return (
    <a className="evidence-link" href={href} onClick={() => {
      if (location.hash === href) {
        const summary = document.querySelector<HTMLElement>('.linked-attempt summary')
        if (summary?.parentElement instanceof HTMLDetailsElement) {
          summary.parentElement.open = true
          summary.focus({ preventScroll: true })
          summary.scrollIntoView({ block: 'center' })
        }
      }
    }}>
      <span>
        <code>{row.event_id}</code>
        <span>Attempt #{row.attempt_number} · {attemptLabels[row.outcome]}
          {row.http_status !== null && ' · HTTP ' + row.http_status}
          {row.latency_ms !== null && ' · ' + row.latency_ms + ' ms'}
        </span>
      </span>
      <strong>View timeline <span aria-hidden="true">→</span></strong>
    </a>
  )
}

export function IncidentCards({ groups, run }: { groups: Incident[]; run?: string }) {
  return (
    <div className="incident-list">
      {groups.map(group => {
        const [first, ...others] = group.attempts
        return (
          <article className="incident" key={first.delivery_id + '/' + first.attempt_id} data-state={first.status}>
            <header>
              <h3>{group.destination_name}</h3>
              <span>{first.status === 'rejected' && first.outcome === 'network_error'
                ? 'Connection failed' : states[first.status]}</span>
            </header>
            <p>{explain(first)}</p>
            <div className="incident-meta">
              <span>{group.event_count} {group.event_count === 1 ? 'event' : 'events'} · {group.attempts.length} {others.length ? 'attempts' : 'attempt'}</span>
              <time dateTime={first.started_at}>{new Date(first.started_at).toISOString().slice(0, 19).replace('T', ' ')} UTC</time>
            </div>
            <EvidenceLink row={first} run={run} />
            {others.length > 0 && (
              <details>
                <summary>Earlier attempts ({others.length})</summary>
                {others.map(row => <EvidenceLink key={row.delivery_id + '/' + row.attempt_id} row={row} run={run} />)}
              </details>
            )}
          </article>
        )
      })}
    </div>
  )
}

export function ProjectIncidents() {
  const [groups, setGroups] = useState<Incident[]>([])
  const [state, setState] = useState<'loading' | 'error' | 'ready'>('loading')
  const [revision, refresh] = useState(0)
  const [limit, setLimit] = useState(5)
  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      setState('loading')
      try {
        const res = await api('/v1/incidents', {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
        })
        if (!res.ok) throw Error()
        const data: Incident[] = await res.json()
        if (controller.signal.aborted) return
        setGroups(data)
        setState('ready')
      } catch {
        if (!controller.signal.aborted) setState('error')
      }
    }
    void load()
    return () => controller.abort()
  }, [revision])

  return (
    <section className="project-incidents" aria-labelledby="incidents-heading">
      <header>
        <h2 id="incidents-heading">Recent incidents</h2>
        <button className="cta" onClick={() => refresh(v => v + 1)} disabled={state === 'loading'}>Refresh incidents</button>
      </header>
      <p>Open failures across the 200 most recently updated deliveries, grouped by destination and result in five-minute windows.</p>
      {state === 'error' && <p role="alert">Couldn’t refresh incidents. {groups.length ? 'Showing previous results.' : 'Check the connection and try again.'}</p>}
      {state === 'loading' && <p role="status">Checking delivery results…</p>}
      {state === 'ready' && !groups.length && <p className="incident-empty">No open incidents here. <a href="#sandbox">Try a sandbox scenario →</a></p>}
      <IncidentCards groups={groups.slice(0, limit)} />
      {groups.length > limit && <button className="cta" onClick={() => setLimit(n => n + 5)}>Show more incidents</button>}
    </section>
  )
}
