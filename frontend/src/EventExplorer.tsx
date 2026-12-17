import sampleEvent from './fixtures/day3-event.json'

type EventDetail = typeof sampleEvent

const deliveryLabels: Record<string, string> = {
  queued: 'Queued',
  delivered: 'Delivered',
  rejected: 'Rejected',
  outcome_unknown: 'Outcome unknown',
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
  const delivered = event.deliveries.filter((delivery) => delivery.status === 'delivered').length

  return (
    <article className="card event-card" aria-labelledby={event.id}>
      <div className="event-heading">
        <div>
          <h2 id={event.id}>{event.event_type}</h2>
          <p>{event.source} · <code>{event.id}</code></p>
        </div>
        <span className="event-count">{delivered} of {event.deliveries.length} delivered</span>
      </div>
      {event.deliveries.map((delivery) => (
        <details className="delivery" key={delivery.id}>
          <summary>
            <strong>{delivery.destination}</strong>
            <span className={`delivery-status ${delivery.status}`}>
              {deliveryLabels[delivery.status] ?? delivery.status}
            </span>
          </summary>
          {delivery.attempts.length === 0 ? <p className="attempt-empty">No delivery attempts yet.</p> : (
            <ol className="attempts">
              {delivery.attempts.map((attempt) => (
                <li key={attempt.id}>
                  <strong>
                    {attemptLabels[attempt.outcome] ?? attempt.outcome}
                    {attempt.http_status !== null && ` · HTTP ${attempt.http_status}`}
                  </strong>
                  <p>{attempt.summary}</p>
                  <small><time dateTime={attempt.attempted_at}>{utcClock.format(new Date(attempt.attempted_at))} UTC</time> · {attempt.duration_ms} ms</small>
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
  const events: EventDetail[] = [sampleEvent]

  return (
    <section aria-label="Sample events">
      {events.map((event) => <EventCard key={event.id} event={event} />)}
    </section>
  )
}
