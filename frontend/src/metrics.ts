import type { DeliveryStatus } from './events'

export type Counts = Record<DeliveryStatus, number>
export type Metrics = {
  events: number
  total: number
  counts: Counts
  retry_recoveries: number
  p95_ms: number | null
  refreshed_at: string
  since: string | null
  destinations: { name: string; total: number; delivered: number; pending: number }[]
  due_jobs: number | null
  oldest_due_seconds: number | null
  worker: 'unknown' | 'running' | 'stale' | 'stopped' | null
  heartbeat_at: string | null
}

export function summarizeCounts(counts: Counts) {
  const resolved = counts.delivered + counts.rejected
  const waiting = counts.queued + counts.pending + counts.replay_queued
  const rate = resolved ? (100 * counts.delivered / resolved).toLocaleString('en-US', { maximumFractionDigits: 1 }) + '%' : '—'
  return { waiting, resolved, rate }
}

export function age(seconds: number | null) {
  if (seconds === null) return '—'
  if (seconds < 60) return seconds + 's'
  const mins = Math.floor(seconds / 60)
  return mins < 60 ? mins + 'm ' + seconds % 60 + 's' : Math.floor(mins / 60) + 'h ' + mins % 60 + 'm'
}

export function eventLink(data: Pick<Metrics, 'since' | 'refreshed_at'>, status?: DeliveryStatus) {
  const query = new URLSearchParams()
  if (status) query.set('status', status)
  if (data.since) {
    query.set('since', data.since)
    query.set('until', data.refreshed_at)
  }
  return '#events?' + query
}
