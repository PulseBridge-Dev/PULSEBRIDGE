import { useEffect, useRef, useState } from 'react'
import { deliveryStatusLabels, type DeliveryStatus, type EventSummary } from './events'
import { api } from './api'

type AttemptRecord = {
  id: string
  outcome: string
  http_status: number | null
  duration_ms: number | null
  attempted_at: string
  summary: string
  retryAt?: string | null
  number?: number
}
type AuditReceipt = {
  replay_id: string
  reason: string
  queued_at: string
}
type DeliveryRecord = {
  id: string
  destination: string
  status: DeliveryStatus
  operationKey?: string
  version?: number
  generation?: number
  auditReceipt?: AuditReceipt
  attempts: AttemptRecord[]
}
type EventDetail = {
  receipt: EventSummary['receipt']
  id: string
  event_type: string
  source: string
  received_at: string
  externalId?: string
  deliveries: DeliveryRecord[]
}

interface ReplayPreview {
  delivery_id: string
  destination_name: string
  eligible: boolean
  blockers: string[]
  operation_key: string
  target_config_version: number
  generation: number
}

interface ReplayReceipt {
  replay_id: string
  delivery_id: string
  status: 'replay_queued'
  operation_key: string
  reason: string
  queued_at: string
}

function fromApi(event: EventSummary): EventDetail {
  return {
    id: event.event_id,
    receipt: event.receipt,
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

const attemptLabels: Record<string, string> = {
  accepted: 'Accepted',
  rejected: 'Rejected',
  rate_limited: 'Rate limited',
  timeout: 'Timed out',
  replay_queued: 'Replay queued',
}

const utcClock = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'UTC',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
})

function extractErrorMessage(payload: unknown, fallback: string): string {
  if (payload && typeof payload === 'object') {
    if (
      'error' in payload &&
      payload.error &&
      typeof payload.error === 'object' &&
      'message' in payload.error &&
      typeof payload.error.message === 'string'
    ) {
      return payload.error.message
    }
    if ('detail' in payload && typeof payload.detail === 'string') {
      return payload.detail
    }
  }
  return fallback
}

function EventCard({
  event,
  onReviewReplay,
}: {
  event: EventDetail
  onReviewReplay: (event: EventDetail, delivery: DeliveryRecord) => void
}) {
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
      {event.receipt && (
        <details className="intake-receipt">
          <summary>
            <strong>Intake receipt</strong>
            <span>Accepted</span>
          </summary>
          <dl>
            <dt>Event ID</dt><dd><code>{event.receipt.event_id}</code></dd>
            <dt>Sender ID</dt><dd><code>{event.receipt.external_event_id}</code></dd>
            <dt>Accepted</dt>
            <dd><time dateTime={event.receipt.accepted_at}>
              {new Date(event.receipt.accepted_at).toISOString().replace('T', ' ').replace('Z', ' UTC')}
            </time></dd>
          </dl>
          <p>Queued at acceptance. Current delivery results appear below.</p>
          <ul>
            {event.receipt.destinations.map((target) => (
              <li key={target.delivery_id}>
                <strong>{target.name}</strong>
                <span>{deliveryStatusLabels[target.status]}</span>
                <code>{target.delivery_id}</code>
              </li>
            ))}
          </ul>
        </details>
      )}
      {event.deliveries.map((delivery) => {
        const canReview =
          (delivery.status === 'rejected' || delivery.status === 'outcome_unknown')
        return (
          <details className="delivery" key={delivery.id} open={canReview || Boolean(delivery.auditReceipt)}>
            <summary>
              <strong>{delivery.destination}</strong>
              <span className={`delivery-status ${delivery.status}`}>
                {deliveryStatusLabels[delivery.status] ?? delivery.status}
              </span>
            </summary>
            {delivery.operationKey && (
              <p className="operation">
                Operation key <code>{delivery.operationKey}</code> · Config v
                {delivery.version} · Generation {delivery.generation}
              </p>
            )}
            {delivery.auditReceipt && (
              <div className="replay-callout ok" role="status">
                <strong>Replay queued</strong> · Receipt{' '}
                <code>{delivery.auditReceipt.replay_id}</code> · Reason:{' '}
                {delivery.auditReceipt.reason}
              </div>
            )}
            {canReview && (
              <div className="delivery-actions">
                <button
                  type="button"
                  className="primary"
                  onClick={() => onReviewReplay(event, delivery)}
                >
                  Review replay
                </button>
              </div>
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
        )
      })}
    </article>
  )
}

const eventFilters = Object.keys(deliveryStatusLabels) as DeliveryStatus[]
// A queued sibling must never hide a rejection or an uncertain outcome.
const statusPriority: DeliveryStatus[] = [
  'outcome_unknown', 'rejected', 'replay_queued', 'pending', 'queued', 'delivered',
]
const eventDate = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric',
})

export function EventExplorer() {
  const [events, setEvents] = useState<EventDetail[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [status, setStatus] = useState<DeliveryStatus | ''>('')
  const [cursors, setCursors] = useState([''])
  const [nextCursor, setNextCursor] = useState('')
  const page = cursors.length
  const cursor = cursors[page - 1]
  const detailsRef = useRef<HTMLDivElement>(null)
  const previewRequest = useRef<AbortController | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    async function loadEvents() {
      setLoading(true)
      setError(false)
      try {
        const params = new URLSearchParams({ limit: '6' })
        if (status) params.set('status', status)
        if (cursor) params.set('cursor', cursor)
        const response = await api('/v1/events?' + params, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
        })
        if (!response.ok) throw Error()
        const records: EventSummary[] = await response.json()
        if (controller.signal.aborted) return
        setEvents(records.map(fromApi))
        setNextCursor(response.headers.get('X-Next-Cursor') ?? '')
      } catch {
        if (!controller.signal.aborted) setError(true)
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void loadEvents()
    return () => {
      controller.abort()
      previewRequest.current?.abort()
    }
  }, [cursors, status])

  function navigate(history: string[], filter: DeliveryStatus | '' = status) {
    setLoading(true)
    setError(false)
    setNextCursor('')
    setSelectedId('')
    setStatus(filter)
    setCursors(history)
  }

  const [reviewTarget, setReviewTarget] = useState<{
    event: EventDetail
    delivery: DeliveryRecord
    idempotencyKey: string
  } | null>(null)
  const [preview, setPreview] = useState<ReplayPreview | null>(null)
  const [loadingPreview, setLoadingPreview] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [reason, setReason] = useState('')
  const [dialogError, setDialogError] = useState<string | null>(null)
  const [banner, setBanner] = useState<string | null>(null)
  const dialogRef = useRef<HTMLDialogElement | null>(null)

  const selected = events.find((e) => e.id === selectedId) ?? events[0]

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (reviewTarget && !dialog.open) {
      dialog.showModal()
    } else if (!reviewTarget && dialog.open) {
      dialog.close()
    }
  }, [reviewTarget])

  async function openReviewReplay(event: EventDetail, delivery: DeliveryRecord) {
    const idempotencyKey =
      typeof crypto !== 'undefined' && 'randomUUID' in crypto
        ? crypto.randomUUID()
        : `rpl_req_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`

    previewRequest.current?.abort()
    const controller = new AbortController()
    previewRequest.current = controller
    setReviewTarget({ event, delivery, idempotencyKey })
    setPreview(null)
    setReason('')
    setDialogError(null)
    setLoadingPreview(true)

    try {
      const response = await api(`/v1/deliveries/${encodeURIComponent(delivery.id)}/preview`, {
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]),
      })
      const payload: unknown = await response.json().catch(() => null)
      if (!response.ok) {
        throw new Error(extractErrorMessage(payload, 'Could not load replay preview.'))
      }
      if (controller.signal.aborted) return
      const result = payload as ReplayPreview
      if (result?.delivery_id !== delivery.id || typeof result.eligible !== 'boolean' ||
          !Number.isInteger(result.generation) || !Array.isArray(result.blockers)) {
        throw Error('Invalid replay preview.')
      }
      setPreview(result)
    } catch (error) {
      if (controller.signal.aborted) return
      setDialogError(
        error instanceof Error ? error.message : 'Could not reach the API for replay preview.',
      )
    } finally {
      if (!controller.signal.aborted) setLoadingPreview(false)
    }
  }

  function closeDialog() {
    if (submitting) return
    previewRequest.current?.abort()
    setReviewTarget(null)
    setPreview(null)
    setDialogError(null)
  }

  async function handleQueueReplay(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!reviewTarget || !preview || !preview.eligible || submitting) return

    const trimmedReason = reason.trim()
    if (trimmedReason.length < 3) {
      setDialogError('Enter a recovery reason of at least 3 characters.')
      return
    }

    setSubmitting(true)
    setDialogError(null)

    try {
      const response = await api(
        `/v1/deliveries/${encodeURIComponent(reviewTarget.delivery.id)}/replay`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Idempotency-Key': reviewTarget.idempotencyKey,
          },
          body: JSON.stringify({
            reason: trimmedReason,
            expected_generation: preview.generation,
          }),
        },
      )
      const payload: unknown = await response.json().catch(() => null)
      if (!response.ok) {
        throw new Error(extractErrorMessage(payload, 'Replay request was rejected.'))
      }

      const receipt = payload as ReplayReceipt
      if (response.status !== 202 || receipt?.delivery_id !== reviewTarget.delivery.id ||
          receipt.status !== 'replay_queued' || !receipt.replay_id) {
        throw Error('Replay confirmation unavailable. Retry with the same request.')
      }

      setEvents((prev) =>
        prev.map((ev) => {
          if (ev.id !== reviewTarget.event.id) return ev
          return {
            ...ev,
            deliveries: ev.deliveries.map((del) => {
              if (del.id !== reviewTarget.delivery.id) return del
              return {
                ...del,
                status: 'replay_queued' as const,
                generation: (del.generation ?? preview.generation) + 1,
                auditReceipt: {
                  replay_id: receipt.replay_id,
                  reason: receipt.reason,
                  queued_at: receipt.queued_at,
                },
              }
            }),
          }
        }),
      )

      if (status === reviewTarget.delivery.status) navigate([...cursors])
      setBanner(
        `Replay queued for ${reviewTarget.delivery.destination} · ${receipt.replay_id}`,
      )
      setReviewTarget(null)
      setPreview(null)
    } catch (error) {
      setDialogError(
        error instanceof Error ? error.message : 'Failed to queue replay.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  const controls = (
    <div className="event-toolbar">
      <div className="event-filters" role="group" aria-label="Filter by delivery status">
        <button type="button" aria-pressed={!status} onClick={() => navigate([''], '')}>
          All statuses
        </button>
        {eventFilters.map((filter) => (
          <button key={filter} type="button" aria-pressed={status === filter}
            onClick={() => navigate([''], filter)}>
            {deliveryStatusLabels[filter]}
          </button>
        ))}
      </div>
      <div className="event-paging">
        <p role="status">
          Page {page} · {loading ? 'Loading events…' : error ? 'Request failed'
            : events.length + (events.length === 1 ? ' event' : ' events')}
        </p>
        <div role="group" aria-label="Event pages">
          <button className="cta" disabled={loading || page === 1}
            onClick={() => navigate(cursors.slice(0, -1))}>Newer</button>
          <button className="cta" disabled={loading || !nextCursor}
            onClick={() => navigate([...cursors, nextCursor])}>Older</button>
          <button className="cta" disabled={loading}
            onClick={() => navigate([''])}>{page > 1 ? 'Latest' : 'Refresh'}</button>
        </div>
      </div>
    </div>
  )

  return (
    <section aria-label="Recent events">
      {controls}
      {banner && (
        <div className="replay-banner" role="status" aria-live="polite">
          <span>{banner}</span>
          <button type="button" onClick={() => setBanner(null)} aria-label="Dismiss notice">
            Dismiss
          </button>
        </div>
      )}
      {loading ? (
        <div className="event-placeholder" aria-hidden="true" />
      ) : error ? (
        <div className="card connection" role="alert">
          <h2>Events unavailable</h2>
          <p>Check the API and database connection, then retry this page.</p>
          <button className="cta" onClick={() => navigate([...cursors])}>Try again</button>
        </div>
      ) : !selected ? (
        <div className="card connection" role="status">
          {page > 1 ? (
            <>
              <h2>No older events</h2>
              <p>Delivery statuses may have changed. Choose Newer or Latest to return.</p>
            </>
          ) : status ? (
            <>
              <h2>No matching events</h2>
              <p>No deliveries currently have the status “{deliveryStatusLabels[status]}”.</p>
              <button className="cta" onClick={() => navigate([''], '')}>Clear filter</button>
            </>
          ) : (
            <>
              <h2>No events yet</h2>
              <p>Accepted webhooks appear here once you connect a source.</p>
              <a className="jump" href="#sources">View sources</a>
            </>
          )}
        </div>
      ) : (
        <>
          <div className="event-options" role="group" aria-label="Select an event">
            {events.map((event) => {
              const delivered = event.deliveries.filter(
                (d) => d.status === 'delivered',
              ).length
              const summary = status || statusPriority.find((value) =>
                event.deliveries.some((d) => d.status === value),
              )
              const received = new Date(event.received_at)
              return (
                <button
                  type="button"
                  key={event.id}
                  aria-pressed={selected.id === event.id}
                  onClick={() => {
                    setSelectedId(event.id)
                    detailsRef.current?.scrollIntoView({ block: 'start' })
                  }}
                >
                  <strong>{event.event_type}</strong>
                  <time dateTime={event.received_at}>
                    {eventDate.format(received)} · {utcClock.format(received)} UTC
                  </time>
                  <code title={event.id}>{event.id}</code>
                  <span className={summary}>
                    {summary
                      ? deliveryStatusLabels[summary] + ' · ' + delivered + '/' + event.deliveries.length + ' delivered'
                      : 'No deliveries'}
                  </span>
                </button>
              )
            })}
          </div>
          <div ref={detailsRef} className="event-details">
            <EventCard
              key={selected.id}
              event={selected}
              onReviewReplay={openReviewReplay}
            />
          </div>
        </>
      )}

      <dialog
        ref={dialogRef}
        className="replay-dialog"
        aria-labelledby="replay-dialog-title"
        onClose={closeDialog}
      >
        {reviewTarget && (
          <form onSubmit={handleQueueReplay} noValidate>
            <p className="eyebrow">RECOVERY REVIEW</p>
            <h2 id="replay-dialog-title">Review replay</h2>
            <dl className="replay-kv">
              <div>
                <dt>Destination</dt>
                <dd>{reviewTarget.delivery.destination}</dd>
              </div>
              <div>
                <dt>Event</dt>
                <dd>
                  <code>{reviewTarget.event.id}</code>
                </dd>
              </div>
              <div>
                <dt>Operation key</dt>
                <dd>
                  <code>
                    {preview?.operation_key ??
                      reviewTarget.delivery.operationKey ??
                      reviewTarget.delivery.id}
                  </code>
                </dd>
              </div>
              <div>
                <dt>Destination version</dt>
                <dd>
                  <code>
                    v{preview?.target_config_version ?? reviewTarget.delivery.version ?? 1} · gen{' '}
                    {preview?.generation ?? reviewTarget.delivery.generation ?? 1}
                  </code>
                </dd>
              </div>
              <div>
                <dt>Other destinations</dt>
                <dd>Unaffected</dd>
              </div>
            </dl>

            {loadingPreview && <p className="replay-status">Checking replay eligibility…</p>}

            {dialogError && (
              <div className="replay-callout blocked" role="alert">
                <strong>Action blocked</strong>
                <p>{dialogError}</p>
              </div>
            )}

            {preview && !preview.eligible && (
              <div className="replay-callout blocked">
                <strong>Replay blocked</strong>
                <p>{preview.blockers.join(' ')}</p>
              </div>
            )}

            {preview && preview.eligible && (
              <>
                <div className="replay-callout ok">
                  Destination confirmed rejection. Verify the receiver mapping was repaired before
                  queueing a replay.
                </div>
                <label className="replay-field">
                  Recovery reason
                  <input
                    type="text"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    required
                    minLength={3}
                    maxLength={200}
                    placeholder="e.g. Fixed the CRM field mapping"
                    disabled={submitting}
                    autoFocus
                  />
                </label>
              </>
            )}

            <div className="replay-actions">
              <button type="button" onClick={closeDialog} disabled={submitting}>
                Close
              </button>
              <button
                type="submit"
                className="primary"
                disabled={loadingPreview || !preview || !preview.eligible || submitting}
              >
                {submitting ? 'Queueing…' : 'Queue replay'}
              </button>
            </div>
          </form>
        )}
      </dialog>
    </section>
  )
}
