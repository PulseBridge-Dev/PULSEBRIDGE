import { Skeleton } from './Skeleton'
import { useEffect, useRef, useState } from 'react'
import { deliveryStatusLabels, type AttemptSummary, type DeliveryStatus, type EventSummary } from './events'
import { api } from './api'
import { RetryNotice, retryDeadline } from './RetryNotice'
import { AttemptEvidence, DeliveryTimeline, attemptLabels } from './DeliveryTimeline'
import { POLL_INTERVAL_MS, applyRefreshFailure, shouldPoll } from './polling'

type AuditReceipt = {
  replay_id: string
  reason: string
  queued_at: string
}
type DeliveryRecord = {
  id: string
  destination: string
  destinationId: string
  status: DeliveryStatus
  operationKey: string
  version: number
  generation: number
  auditReceipt?: AuditReceipt
  attempts: AttemptSummary[]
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
      destinationId: d.destination_id,
      status: d.status,
      operationKey: d.operation_key,
      version: d.config_version,
      generation: d.generation,
      attempts: d.attempts,
    })),
  }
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

const eventDate = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric',
})

function timestamp(value: string) {
  const date = new Date(value)
  return eventDate.format(date) + ' · ' + utcClock.format(date) + ' UTC'
}

function attemptSummary(attempts: AttemptSummary[]) {
  const latest = attempts.at(-1)
  if (!latest) return 'No attempts yet'
  const parts = [
    attempts.length === 1 ? '1 attempt' : attempts.length + ' attempts',
    latest.http_status ? 'HTTP ' + latest.http_status : attemptLabels[latest.outcome],
  ]
  if (latest.latency_ms !== null) parts.push(latest.latency_ms + ' ms')
  return parts.join(' · ')
}

function EventCard({
  event,
  offset,
  standalone,
  onReviewReplay,
}: {
  event: EventDetail
  offset: number
  standalone: boolean
  onReviewReplay?: (event: EventDetail, delivery: DeliveryRecord) => void
}) {
  const delivered = event.deliveries.filter(
    (delivery) => delivery.status === 'delivered',
  ).length

  return (
    <article className="card event-card" aria-labelledby={event.id}>
      <div className="event-heading">
        <div>
          <h2 id={event.id}>{event.event_type}</h2>
          <p>{event.source} · <time dateTime={event.received_at}>{timestamp(event.received_at)}</time></p>
          <p>Event ID <code>{event.id}</code></p>
          {event.externalId && <p>Sender ID <code>{event.externalId}</code></p>}
        </div>
        <div className="event-summary-actions">
          <span className="event-count">{delivered} of {event.deliveries.length} delivered</span>
          {!standalone && <a className="cta" href={'#events/' + encodeURIComponent(event.id) + listQuery()}>
            Open event
          </a>}
        </div>
      </div>
      {event.deliveries.length === 0 && (
        <p className="delivery">No destinations recorded for this event.</p>
      )}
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
      {standalone && <DeliveryTimeline deliveries={event.deliveries} />}
      {event.deliveries.map((delivery) => {
        const canReview =
          (delivery.status === 'rejected' || delivery.status === 'outcome_unknown')
        return (
          <details className="delivery" key={delivery.id} open={canReview || Boolean(delivery.auditReceipt)}>
            <summary>
              <span className="receiver-label">
                <strong>{delivery.destination}</strong>
                <small>{attemptSummary(delivery.attempts)}</small>
                <RetryNotice delivery={delivery} offset={offset} />
              </span>
              <span className={`delivery-status ${delivery.status}`}>
                {deliveryStatusLabels[delivery.status] ?? delivery.status}
              </span>
            </summary>
            <p className="operation">
              Destination ID <code>{delivery.destinationId}</code><br />
              {delivery.operationKey === delivery.id ? 'Delivery ID and operation key' : 'Delivery ID'}{' '}
              <code>{delivery.id}</code>
              {delivery.operationKey && delivery.operationKey !== delivery.id && (
                <><br />Operation key <code>{delivery.operationKey}</code></>
              )}
              <br />Config v{delivery.version} · Generation {delivery.generation}
            </p>
            {delivery.auditReceipt && (
              <div className="replay-callout ok" role="status">
                <strong>Replay queued</strong> · Receipt{' '}
                <code>{delivery.auditReceipt.replay_id}</code> · Reason:{' '}
                {delivery.auditReceipt.reason}
              </div>
            )}
            {delivery.status === 'outcome_unknown' && (
              <div className="replay-callout blocked" role="note">
                <strong>Remote outcome unknown</strong>
                <p>
                  The destination may have processed this event before the response was lost.
                  Automatic retries are paused and replay is blocked until you verify operation key{' '}
                  <code>{delivery.operationKey || delivery.id}</code> on the receiver.
                </p>
              </div>
            )}
              {canReview && onReviewReplay && (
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
                  <li key={attempt.attempt_id}>
                    <strong>
                      Attempt #{attempt.attempt_number} ·{' '}
                      {attemptLabels[attempt.outcome] ?? attempt.outcome}
                      {attempt.http_status !== null &&
                        ` · HTTP ${attempt.http_status}`}
                    </strong>
                    {attempt.latency_ms !== null && <small> · {attempt.latency_ms} ms</small>}
                    <AttemptEvidence attempt={attempt} delivery={delivery} />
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
function eventListPath(status: DeliveryStatus | '', cursor: string, search: string) {
  const params = new URLSearchParams({ limit: '6' })
  if (search) params.set('q', search)
  const { since, until } = eventWindow()
  if (since && until) {
    params.set('since', since)
    params.set('until', until)
  }
  if (status) params.set('status', status)
  if (cursor) params.set('cursor', cursor)
  return '/v1/events?' + params
}

// Keep the list position while a detail page loads independently of that list.
function eventWindow() {
  const query = new URLSearchParams(location.hash.split('?')[1])
  const since = query.get('since')
  const until = query.get('until')
  const filter = query.get('status')
  const status: DeliveryStatus | '' = eventFilters.find(value => value === filter) ?? ''
  return { since, until, filter: status } as const
}

function listQuery() {
  const { since, until, filter } = eventWindow()
  if (!since || !until) return ''
  const params = new URLSearchParams({ since, until })
  if (filter) params.set('status', filter)
  return '?' + params
}

function useEventListPosition() {
  const [selectedId, setSelectedId] = useState('')
  const [status, setStatus] = useState<DeliveryStatus | ''>(() => eventWindow().filter)
  const [cursors, setCursors] = useState([''])
  const [search, setSearch] = useState('')
  return { selectedId, setSelectedId, status, setStatus, cursors, setCursors, search, setSearch }
}

export function EventExplorer({ eventId, canReplay }: { eventId?: string; canReplay: boolean }) {
  const position = useEventListPosition()
  return (
    <EventResults
      key={eventId === undefined ? 'list' + (eventWindow().since ?? '') : 'detail-' + eventId}
      eventId={eventId}
      position={position}
      canReplay={canReplay}
    />
  )
}

function EventResults({ eventId, position, canReplay }: {
  canReplay: boolean
  eventId?: string
  position: ReturnType<typeof useEventListPosition>
}) {
  const { selectedId, setSelectedId, status, setStatus, cursors, setCursors } = position
  const { search, setSearch } = position
  const [draft, setDraft] = useState(search)
  const standalone = eventId !== undefined
  const [revision, setRevision] = useState(0)
  const [missing, setMissing] = useState(false)
  const [requestId, setRequestId] = useState('')
  const [events, setEvents] = useState<EventDetail[]>([])
  const [clockOffset, setClockOffset] = useState(0)
  const [stale, setStale] = useState(false)
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [nextCursor, setNextCursor] = useState('')
  useEffect(() => {
    const query = draft.trim()
    if (standalone || query === search) return
    const timer = window.setTimeout(() => {
      setSelectedId('')
      setCursors([''])
      setNextCursor('')
      setLoading(true)
      setSearch(query)
    }, query ? 300 : 0)
    return () => window.clearTimeout(timer)
  }, [draft, search, standalone, setCursors, setSearch, setSelectedId])
  const page = cursors.length
  const cursor = cursors[page - 1]
  const detailsRef = useRef<HTMLDivElement>(null)
  const previewRequest = useRef<AbortController | null>(null)
  const dialogRef = useRef<HTMLDialogElement | null>(null)
  const eventsRef = useRef<EventDetail[]>([])

  eventsRef.current = events

  useEffect(() => {
    const controller = new AbortController()
    let inFlight = false
    let timer: number | undefined
    function clearTimer() {
      if (timer !== undefined) {
        window.clearTimeout(timer)
        timer = undefined
      }
    }
    function schedule(delay: number) {
      clearTimer()
      timer = window.setTimeout(() => void loadEvents(true), delay)
    }
    async function loadEvents(background = false) {
      if (inFlight) return
      if (background && (document.hidden || dialogRef.current?.open)) {
        return
      }
      inFlight = true
      if (!background) {
        if (eventsRef.current.length === 0) setLoading(true)
        setError(false)
        setMissing(false)
        setRequestId('')
      }
      try {
        if (standalone && !/^[a-zA-Z0-9_-]{1,128}$/.test(eventId)) {
          setMissing(true)
          return
        }
        const path = standalone ? '/v1/events/' + eventId : eventListPath(status, cursor, search)
        const response = await api(path, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
        })
        if (controller.signal.aborted) return
        if (!response.ok) {
          setRequestId(response.headers.get('X-Request-ID') ?? '')
          if (standalone && response.status === 404) {
            setMissing(true)
            return
          }
          throw Error()
        }
        const serverTime = Date.parse(response.headers.get('X-PB-Server-Time') ?? '')
        const offset = Number.isFinite(serverTime) ? serverTime - Date.now() : 0
        const result = await response.json()
        if (standalone && result.event_id !== eventId) throw Error()
        const records: EventSummary[] = standalone ? [result] : result
        if (controller.signal.aborted) return
        const pageEvents = records.map(fromApi)
        setEvents(pageEvents)
        setClockOffset(offset)
        setStale(false)
        setLastUpdatedAt(new Date().toISOString())
        setNextCursor(response.headers.get('X-Next-Cursor') ?? '')
        if (shouldPoll(standalone, pageEvents, document.hidden, Boolean(dialogRef.current?.open))) {
          const deadlines = pageEvents.flatMap(event => event.deliveries.map(retryDeadline))
            .filter((time): time is number => time !== null)
          if (deadlines.length) {
            const wait = Math.min(...deadlines) - Date.now() - offset
            schedule(wait > 0 ? Math.min(wait + 300, POLL_INTERVAL_MS) : POLL_INTERVAL_MS)
          } else {
            schedule(POLL_INTERVAL_MS)
          }
        }
      } catch {
        if (controller.signal.aborted) return
        const outcome = applyRefreshFailure(eventsRef.current, background)
        setStale(outcome.stale)
        setError(outcome.error)
        if (outcome.stale && !document.hidden) {
          schedule(POLL_INTERVAL_MS * 2)
        }
      } finally {
        inFlight = false
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    function handleVisibilityChange() {
      if (document.hidden) {
        clearTimer()
      } else if (shouldPoll(standalone, eventsRef.current, false, Boolean(dialogRef.current?.open))) {
        void loadEvents(true)
      }
    }
    document.addEventListener('visibilitychange', handleVisibilityChange)
    void loadEvents()
    return () => {
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      clearTimer()
      controller.abort()
      previewRequest.current?.abort()
    }
  }, [cursors, status, search, eventId, standalone, revision])

  function refreshResults() {
    setLoading(true)
    setRevision(n => n + 1)
  }

  function navigate(history: string[], filter: DeliveryStatus | '' = status) {
    setLoading(true)
    setError(false)
    setNextCursor('')
    setSelectedId('')
    if (listQuery() && filter !== status) {
      const query = new URLSearchParams(listQuery())
      if (filter) query.set('status', filter)
      else query.delete('status')
      window.history.replaceState(null, '', '#events?' + query)
    }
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
        if (response.status === 409) {
          try {
            const refreshRes = await api(
              `/v1/deliveries/${encodeURIComponent(reviewTarget.delivery.id)}/preview`,
            )
            if (refreshRes.ok) {
              const refreshed: unknown = await refreshRes.json().catch(() => null)
              if (
                refreshed &&
                typeof refreshed === 'object' &&
                'delivery_id' in refreshed &&
                'eligible' in refreshed &&
                'blockers' in refreshed
              ) {
                setPreview(refreshed as ReplayPreview)
              }
            }
          } catch {
            // Keep the 409 error message if preview refresh fails.
          }
        }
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
                generation: preview.generation + 1,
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

      if (!standalone && status === reviewTarget.delivery.status) navigate([...cursors])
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

  const { since, until } = eventWindow()
  const controls = standalone ? (
    <div className="detail-navigation">
      {location.hash.includes('?delivery=')
        ? <a href="#overview">← Back to incidents</a>
        : <a href={'#events' + listQuery()}>← Back to events</a>}
      {!missing && !error && <button type="button" className="cta" disabled={loading}
        onClick={refreshResults}>Refresh event</button>}
    </div>
  ) : (
    <div className="event-toolbar">
      <label className="event-search">
        Search events
        <input type="search" placeholder="Event ID, type or source" maxLength={80} value={draft}
          onChange={event => setDraft(event.target.value)} />
      </label>
      {since && until && (
        <p className="range-note">
          {new Date(since).toUTCString()} – {new Date(until).toUTCString()} · <a href="#events">Clear time range</a>
        </p>
      )}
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
    <section aria-label={standalone ? "Event details" : "Recent events"}>
      {controls}
      {lastUpdatedAt && (
        <p className="muted" role="status">
          Last updated <time dateTime={lastUpdatedAt}>{utcClock.format(new Date(lastUpdatedAt))} UTC</time>
        </p>
      )}
      {stale && !missing && (
        <p className="retry-stale" role="status">
          Stale data: showing the last saved results. Could not refresh delivery status. Checking again shortly.
        </p>
      )}
      {banner && (
        <div className="replay-banner" role="status" aria-live="polite">
          <span>{banner}</span>
          <button type="button" onClick={() => setBanner(null)} aria-label="Dismiss notice">
            Dismiss
          </button>
        </div>
      )}
      {loading ? (
        <Skeleton label={standalone ? 'Loading event details' : 'Loading events'} />
      ) : missing ? (
        <div className="card detail-message" role="status">
          <h2>Event not found</h2>
          <p>Check the event ID or return to the events in this workspace.</p>
          {requestId && <small>Request ID {requestId}</small>}
        </div>
      ) : error ? (
        <div className="card detail-message" role="alert">
          <h2>{standalone ? 'Event unavailable' : 'Events unavailable'}</h2>
          <p>Check the API and database connection, then retry this page.</p>
          {requestId && <small>Request ID {requestId}</small>}
          <button className="cta" onClick={refreshResults}>Try again</button>
        </div>
      ) : !selected ? (
        <div className="card pb-empty" role="status">
          {page > 1 ? (
            <>
              <h2>No older events</h2>
              <p>Delivery statuses may have changed. Choose Newer or Latest to return.</p>
            </>
          ) : status || search ? (
            <>
              <h2>No matching events</h2>
              <p>Try another event ID, source or delivery status.</p>
              <button className="cta" onClick={() => { setDraft(''); setSearch(''); navigate([''], '') }}>Clear filters</button>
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
          {!standalone && <div className="event-options" role="group" aria-label="Select an event">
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
                  <code className="compact-id" title={event.id}>
                    <span>{event.id.slice(0, -10)}</span><span>{event.id.slice(-10)}</span>
                  </code>
                  <span className={summary}>
                    {summary
                      ? deliveryStatusLabels[summary] + ' · ' + delivered + '/' + event.deliveries.length + ' delivered'
                      : 'No deliveries'}
                  </span>
                </button>
              )
            })}
          </div>}
          <div ref={detailsRef} className="event-details">
            <EventCard
              key={selected.id}
              event={selected}
              offset={clockOffset}
              standalone={standalone}
              onReviewReplay={canReplay ? openReviewReplay : undefined}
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
              <button type="button" className="cta" onClick={closeDialog} disabled={submitting}>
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
