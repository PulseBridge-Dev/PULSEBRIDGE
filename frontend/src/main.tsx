import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  deliveryStatusLabels,
  fixtureEvents,
  type DeliverySummary,
  type EventSummary,
} from './fixtures/events'
import './styles.css'

type Page = 'overview' | 'events'
type Health = 'checking' | 'ready' | 'offline'

const statusLabels: Record<Health, string> = {
  checking: 'Checking API',
  ready: 'API connected',
  offline: 'API unavailable',
}

function formatUtcTime(iso: string): string {
  return iso.slice(11, 19) + ' UTC'
}

function summarizeEvent(event: EventSummary): { label: string; tone: string } {
  const delivered = event.deliveries.filter((d) => d.status === 'delivered').length
  if (delivered === event.deliveries.length) {
    return { label: `${delivered} of ${event.deliveries.length} delivered`, tone: 'delivered' }
  }
  if (event.deliveries.some((d) => d.status === 'outcome_unknown')) {
    return { label: `${delivered} of ${event.deliveries.length} delivered · Unknown`, tone: 'outcome_unknown' }
  }
  return { label: `${delivered} of ${event.deliveries.length} delivered · Needs review`, tone: 'rejected' }
}

function App() {
  const [page, setPage] = useState<Page>('overview')
  const [health, setHealth] = useState<Health>('checking')
  const [checks, setChecks] = useState(0)
  const [selectedEventId, setSelectedEventId] = useState<string>(fixtureEvents[0].event_id)
  const [selectedDeliveryId, setSelectedDeliveryId] = useState<string>(
    fixtureEvents[0].deliveries[0].delivery_id,
  )

  useEffect(() => {
    const controller = new AbortController()

    async function checkHealth() {
      try {
        const response = await fetch('/api/healthz', {
          cache: 'no-store',
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]),
        })
        if (!response.ok) throw new Error('Health request failed')
        const result: unknown = await response.json()
        if (!result || typeof result !== 'object' || !('status' in result) || result.status !== 'ok') {
          throw new Error('Unexpected health response')
        }
        if (!controller.signal.aborted) setHealth('ready')
      } catch {
        if (!controller.signal.aborted) setHealth('offline')
      }
    }

    void checkHealth()
    return () => controller.abort()
  }, [checks])

  const overview = page === 'overview'
  const selectedEvent =
    fixtureEvents.find((event) => event.event_id === selectedEventId) ?? fixtureEvents[0]
  const selectedDelivery: DeliverySummary =
    selectedEvent.deliveries.find((delivery) => delivery.delivery_id === selectedDeliveryId) ??
    selectedEvent.deliveries[0]

  function handleSelectEvent(event: EventSummary) {
    setSelectedEventId(event.event_id)
    setSelectedDeliveryId(event.deliveries[0].delivery_id)
  }

  return (
    <div className="workspace">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
          PulseBridge
        </div>
        <nav className="navigation" aria-label="Workspace">
          <button aria-current={overview ? 'page' : undefined} onClick={() => setPage('overview')}>
            <span aria-hidden="true">◫</span>Overview
          </button>
          <button aria-current={!overview ? 'page' : undefined} onClick={() => setPage('events')}>
            <span aria-hidden="true">≋</span>Events
          </button>
        </nav>
        <span className="environment">Local workspace</span>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>Workspace <span aria-hidden="true">/</span> <strong>{overview ? 'Overview' : 'Events'}</strong></div>
          <div className={'status ' + health} role="status"><i aria-hidden="true" />{statusLabels[health]}</div>
        </header>

        <div className="content">
          <h1>{overview ? 'Overview' : 'Events'}</h1>
          <p className="description">
            {overview
              ? 'Check the connection between the dashboard and the local API.'
              : 'Typed fixture events with per-destination delivery rows and attempt history.'}
          </p>

          {overview ? (
            <section className="card connection" aria-labelledby="connection-title">
              <div className="card-heading">
                <div>
                  <h2 id="connection-title">Backend connection</h2>
                  <p>{health === 'offline' ? 'Start the FastAPI server on port 8000 and check again.' : 'The dashboard checks the FastAPI health endpoint.'}</p>
                </div>
                <button className="primary" disabled={health === 'checking'} onClick={() => {
                  setHealth('checking')
                  setChecks((count) => count + 1)
                }}>Check connection</button>
              </div>
              <div className="endpoint">
                <div><span className="method">GET</span><code>/healthz</code></div>
                <a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">Open API docs ↗</a>
              </div>
            </section>
          ) : (
            <div className="events-layout">
              <section className="card panel" aria-labelledby="event-list-title">
                <div className="panel-header">
                  <h2 id="event-list-title">Fixture events</h2>
                  <span className="muted">{fixtureEvents.length} events</span>
                </div>
                <div className="event-list" role="list">
                  {fixtureEvents.map((event) => {
                    const summary = summarizeEvent(event)
                    const active = event.event_id === selectedEvent.event_id
                    return (
                      <button
                        key={event.event_id}
                        type="button"
                        className={'event-row' + (active ? ' active' : '')}
                        aria-pressed={active}
                        onClick={() => handleSelectEvent(event)}
                      >
                        <div className="event-row-top">
                          <strong>{event.event_type}</strong>
                          <span className={'pill ' + summary.tone}>{summary.label}</span>
                        </div>
                        <div className="event-row-meta">
                          <code>{event.event_id}</code>
                          <span>{event.source_name}</span>
                          <span>{formatUtcTime(event.received_at)}</span>
                        </div>
                      </button>
                    )
                  })}
                </div>
              </section>

              <div className="detail-stack">
                <section className="card panel" aria-labelledby="destinations-title">
                  <div className="panel-header">
                    <div>
                      <h2 id="destinations-title">Destinations for {selectedEvent.event_type}</h2>
                      <p className="muted">
                        <code>{selectedEvent.event_id}</code> · External ID <code>{selectedEvent.external_event_id}</code>
                      </p>
                    </div>
                  </div>
                  <div className="destination-list">
                    {selectedEvent.deliveries.map((delivery) => {
                      const active = delivery.delivery_id === selectedDelivery.delivery_id
                      return (
                        <button
                          key={delivery.delivery_id}
                          type="button"
                          className={'destination-row' + (active ? ' active' : '')}
                          aria-pressed={active}
                          onClick={() => setSelectedDeliveryId(delivery.delivery_id)}
                        >
                          <div>
                            <strong>{delivery.destination_name}</strong>
                            <span className="muted">
                              Key <code>{delivery.operation_key}</code> · v{delivery.config_version} · {delivery.attempts.length}{' '}
                              {delivery.attempts.length === 1 ? 'attempt' : 'attempts'}
                            </span>
                          </div>
                          <span className={'pill ' + delivery.status}>
                            {deliveryStatusLabels[delivery.status]}
                          </span>
                        </button>
                      )
                    })}
                  </div>
                </section>

                <section className="card panel" aria-labelledby="attempts-title">
                  <div className="panel-header">
                    <div>
                      <h2 id="attempts-title">{selectedDelivery.destination_name} attempt history</h2>
                      <p className="muted">
                        Delivery <code>{selectedDelivery.delivery_id}</code> · Generation {selectedDelivery.generation}
                      </p>
                    </div>
                    <span className={'pill ' + selectedDelivery.status}>
                      {deliveryStatusLabels[selectedDelivery.status]}
                    </span>
                  </div>
                  <ol className="attempt-list">
                    {selectedDelivery.attempts.map((attempt) => (
                      <li key={attempt.attempt_id} className="attempt-item">
                        <div className="attempt-top">
                          <strong>
                            Attempt #{attempt.attempt_number} ·{' '}
                            {attempt.http_status !== null ? `HTTP ${attempt.http_status}` : 'No HTTP response'}
                          </strong>
                          <span className="muted">
                            {formatUtcTime(attempt.started_at)}
                            {attempt.latency_ms !== null ? ` · ${attempt.latency_ms} ms` : ''}
                          </span>
                        </div>
                        <p>{attempt.evidence}</p>
                        {attempt.next_retry_at && (
                          <p className="muted">Next scheduled retry: {formatUtcTime(attempt.next_retry_at)}</p>
                        )}
                      </li>
                    ))}
                  </ol>
                </section>
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
