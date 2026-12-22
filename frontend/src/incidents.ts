import type { AttemptSummary } from './events'

export type Evidence = Pick<AttemptSummary, 'attempt_id' | 'attempt_number' | 'started_at' | 'outcome' | 'http_status' | 'latency_ms'> & {
  event_id: string
  delivery_id: string
  status: 'pending' | 'outcome_unknown' | 'rejected'
  previous_http_status: number | null
}

export type Incident = {
  destination_name: string
  window_start: string
  event_count: number
  attempts: Evidence[]
}

export function timelineLink(row: Pick<Evidence, "event_id" | "delivery_id" | "attempt_id">, run?: string) {
  const query = new URLSearchParams()
  if (run) query.set('run', run)
  query.set('delivery', row.delivery_id)
  query.set('attempt', row.attempt_id)
  return (run ? '#sandbox' : '#events/' + encodeURIComponent(row.event_id)) + '?' + query
}

export function matchesTarget(query: URLSearchParams, delivery: string, attempt: string) {
  return query.get('delivery') === delivery && query.get('attempt') === attempt
}

export function explain(row: Evidence) {
  const code = row.http_status
  const previous = row.previous_http_status === 429 && code !== 429
    ? 'After HTTP 429, the next attempt ' : 'The attempt '
  const elapsed = row.latency_ms === null ? '' : ' after ' + row.latency_ms.toLocaleString('en-US') + ' ms'
  if (row.status === 'pending') {
    return (code ? 'HTTP ' + code : 'No confirmed response') + '. An automatic retry is pending. Check the scheduled time before taking action.'
  }
  if (row.status === 'outcome_unknown') {
    const reason = row.outcome === 'timeout' ? 'timed out' + elapsed
      : row.outcome === 'interrupted' ? 'was interrupted when the worker lease expired'
      : code ? 'returned HTTP ' + code : 'ended without confirmation'
    return previous + reason + '. The outcome is unknown. Check the receiver’s records before resending.'
  }
  if (row.outcome === 'network_error' && code === null) {
    return 'The connection or route check failed. Verify the destination and connection before reviewing a replay.'
  }
  if (code === 429) return 'HTTP 429. The receiver rate limited this request. Check its limits and retry history.'
  if (code === 401 || code === 403) return 'HTTP ' + code + '. Access was denied. Verify credentials and permissions before review.'
  return (code ? 'HTTP ' + code + '. ' : '') + 'The receiver rejected the request. Check the mapping and correct the request before replay review.'
}
