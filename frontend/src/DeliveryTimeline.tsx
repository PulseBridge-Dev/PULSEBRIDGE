import { useEffect, useRef } from 'react'
import { matchesTarget } from './incidents'
import type { AttemptOutcome, AttemptSummary, DeliveryStatus } from './events'

export const attemptLabels: Record<AttemptOutcome, string> = {
  accepted: 'Accepted',
  rejected: 'Rejected',
  rate_limited: 'Rate limited',
  timeout: 'Timed out',
  network_error: 'Network error',
  interrupted: 'Interrupted',
}

const triggerLabels = { initial: 'Initial send', retry: 'Automatic retry', replay: 'Manual replay' }
const utc = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric',
  hour: '2-digit', minute: '2-digit', second: '2-digit', fractionalSecondDigits: 3,
})

function Instant({ value }: { value: string }) {
  return <time dateTime={value}>{utc.format(new Date(value))} UTC</time>
}

type Destination = {
  id: string
  destination: string
  status: DeliveryStatus
  attempts: AttemptSummary[]
}

export function AttemptEvidence({ attempt, delivery }: {
  attempt: AttemptSummary
  delivery: Destination
}) {
  const latest = delivery.attempts.at(-1) === attempt
  return (
    <div className="attempt-evidence">
      <p>{attempt.evidence}</p>
      <dl>
        <dt>Attempt ID</dt><dd><code>{attempt.attempt_id}</code></dd>
        <dt>Started</dt><dd><Instant value={attempt.started_at} /></dd>
        {attempt.finished_at && (
          <><dt>Finished</dt><dd><Instant value={attempt.finished_at} /></dd></>
        )}
        {attempt.next_retry_at && (
          <>
            <dt>{latest && delivery.status === 'pending' ? 'Next retry' : 'Retry scheduled'}</dt>
            <dd><Instant value={attempt.next_retry_at} /></dd>
          </>
        )}
      </dl>
    </div>
  )
}

export function DeliveryTimeline({ deliveries, run }: { deliveries: Destination[]; run?: string }) {
  const target = useRef<HTMLDetailsElement>(null)
  const query = new URLSearchParams(location.hash.split('?')[1])
  const requested = query.has('attempt') || query.has('delivery')
  const matchingRun = (query.get('run') ?? undefined) === run
  const entries = deliveries.flatMap(delivery =>
    delivery.attempts.map(attempt => ({ delivery, attempt })),
  ).sort((a, b) =>
    Date.parse(a.attempt.started_at) - Date.parse(b.attempt.started_at)
    || a.attempt.attempt_number - b.attempt.attempt_number
    || a.attempt.attempt_id.localeCompare(b.attempt.attempt_id),
  )

  const linked = matchingRun && entries.find(({ delivery, attempt }) =>
    matchesTarget(query, delivery.id, attempt.attempt_id),
  )
  const key = linked && location.hash
  useEffect(() => {
    if (!key || !target.current) return
    const details = target.current
    details.open = true
    details.querySelector('summary')?.focus({ preventScroll: true })
    details.scrollIntoView({ block: 'center' })
  }, [key])

  return (
    <section className="delivery-timeline" aria-label="Delivery timeline">
      <header>
        <h3>Delivery timeline</h3>
        <span>{entries.length} {entries.length === 1 ? 'attempt' : 'attempts'} · UTC</span>
      </header>
      {requested && !linked && <p role="status">This attempt is unavailable in the current timeline.</p>}
      {entries.length === 0 ? (
        <p>Attempts appear here after the worker records a result. Refresh the event to check again.</p>
      ) : (
        <ol>
          {entries.map(({ attempt, delivery }) => (
            <li key={delivery.id + '/' + attempt.attempt_id} data-outcome={attempt.outcome}
              className={linked && linked.attempt === attempt ? 'linked-attempt' : undefined}>
              <details ref={linked && linked.attempt === attempt ? target : undefined}>
                <summary>
                  <span className="timeline-target">
                    <strong>{delivery.destination}</strong>
                    <span>
                      {attempt.trigger && triggerLabels[attempt.trigger] + ' · '}
                      Attempt #{attempt.attempt_number}
                    </span>
                  </span>
                  <time dateTime={attempt.started_at}>
                    {new Date(attempt.started_at).toISOString().slice(11, 23)}
                  </time>
                  <span className="timeline-result">
                    {attemptLabels[attempt.outcome]}
                    {attempt.http_status !== null && ' · HTTP ' + attempt.http_status}
                  </span>
                  <span className="timeline-duration">
                    {attempt.latency_ms === null ? '—' : attempt.latency_ms + ' ms'}
                  </span>
                </summary>
                <AttemptEvidence attempt={attempt} delivery={delivery} />
              </details>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
