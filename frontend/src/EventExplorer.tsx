import { useState } from 'react'
import {
  fixtureEvents,
  deliveryStatusLabels,
  type EventSummary,
} from './fixtures/events'
import sampleEvent from './fixtures/day3-event.json'

type SampleDelivery = (typeof sampleEvent.deliveries)[number]
type EventDetail = Omit<typeof sampleEvent, 'deliveries'> & {
  received_at: string
  externalId?: string
  deliveries: (Omit<SampleDelivery, 'attempts'> & {
    operationKey?: string
    version?: number
    generation?: number
    attempts: (Omit<SampleDelivery['attempts'][number], 'duration_ms'> & {
      duration_ms: number | null
      retryAt?: string | null
      number?: number
    })[]
  })[]
}

// Keep the original shared JSON fixture and the draft API records independently testable.
function fromDraft(event: EventSummary): EventDetail {
  return {
    id: event.event_id,
    externalId: event.external_event_id,
    event_type: event.event_type,
    received_at: event.received_at,
    source: event.source_name,
    deliveries: event.deliveries.map((d) => ({
      id: d.delivery_id,
      destination: d.destination_name,
      status: d.status,
      operationKey: d.operation_key,
      version: d.config_version,
      generation: d.generation,
      attempts: d.attempts.map((a) => ({
        id: a.attempt_id,
        number: a.attempt_number,
        outcome: a.outcome,
        http_status: a.http_status,
        duration_ms: a.latency_ms,
        attempted_at: a.started_at,
        summary: a.evidence,
        retryAt: a.next_retry_at,
      })),
    })),
  }
}
const events: EventDetail[] = [sampleEvent, ...fixtureEvents.map(fromDraft)]

const deliveryLabels: Record<string, string> = {
  ...deliveryStatusLabels,
  queued: 'Queued',
}

const attemptLabels: Record<string, string> = {
  accepted: 'Accepted',
  rejected: 'Rejected',
  rate_limited: 'Rate limited',
  timeout: 'Timed out',
}

const utcClock = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'UTC',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
})

function EventCard({ event }: { event: EventDetail }) {
  const delivered = event.deliveries.filter(
    (delivery) => delivery.status === 'delivered',
  ).length

  return (
    <article className="card event-card" aria-labelledby={event.id}>
      <div className="event-heading">
        <div>
          <h2 id={event.id}>{event.event_type}</h2>
          <p>
            {event.source} · <code>{event.id}</code> ·{' '}
            {utcClock.format(new Date(event.received_at))} UTC{' '}
            {event.externalId && <code> · {event.externalId}</code>}
          </p>
        </div>
        <span className="event-count">
          {delivered} of {event.deliveries.length} delivered
        </span>
      </div>
      {event.deliveries.map((delivery) => (
        <details className="delivery" key={delivery.id}>
          <summary>
            <strong>{delivery.destination}</strong>
            <span className={`delivery-status ${delivery.status}`}>
              {deliveryLabels[delivery.status] ?? delivery.status}
            </span>
          </summary>
          {delivery.operationKey && (
            <p className="operation">
              Operation key <code>{delivery.operationKey}</code> · Config v
              {delivery.version} · Generation {delivery.generation}
            </p>
          )}
          {delivery.attempts.length === 0 ? (
            <p className="attempt-empty">No delivery attempts yet.</p>
          ) : (
            <ol className="attempts">
              {delivery.attempts.map((attempt) => (
                <li key={attempt.id}>
                  <strong>
                    {attempt.number && <>Attempt #{attempt.number} · </>}
                    {attemptLabels[attempt.outcome] ?? attempt.outcome}
                    {attempt.http_status !== null &&
                      ` · HTTP ${attempt.http_status}`}
                  </strong>
                  <p>{attempt.summary}</p>
                  <small>
                    <time dateTime={attempt.attempted_at}>
                      {utcClock.format(new Date(attempt.attempted_at))} UTC
                    </time>{' '}
                    {attempt.duration_ms !== null && (
                      <> · {attempt.duration_ms} ms</>
                    )}
                  </small>
                  {attempt.retryAt && (
                    <p>
                      Next scheduled retry at{' '}
                      {utcClock.format(new Date(attempt.retryAt))} UTC
                    </p>
                  )}
                </li>
              ))}
            </ol>
          )}
        </details>
      ))}
    </article>
  )
}

export function EventExplorer() {
  const [selected, setSelected] = useState(events[0])
  return (
    <section aria-label="Sample events">
      <div className="event-options" role="group" aria-label="Select an event">
        {events.map((event) => {
          const delivered = event.deliveries.filter(
            (d) => d.status === 'delivered',
          ).length
          const issue = event.deliveries.find((d) => d.status !== 'delivered')
          return (
            <button
              type="button"
              key={event.id}
              aria-pressed={selected === event}
              onClick={() => setSelected(event)}
            >
              <strong>{event.event_type}</strong>
              <code>{event.id}</code>
              <span className={issue?.status ?? 'delivered'}>
                {issue ? deliveryLabels[issue.status] : 'Delivered'} ·{' '}
                {delivered}/{event.deliveries.length}
              </span>
            </button>
          )
        })}
      </div>
      <EventCard key={selected.id} event={selected} />
    </section>
  )
}
