export const POLL_INTERVAL_MS = 5000

const ACTIVE_STATUSES = new Set(['queued', 'pending', 'replay_queued'])

export function shouldPoll(
  standalone: boolean,
  events: ReadonlyArray<{ deliveries: ReadonlyArray<{ status: string }> }>,
  hidden: boolean,
  dialogOpen: boolean,
): boolean {
  if (hidden || dialogOpen) return false
  if (standalone) return true
  return events.some((event) =>
    event.deliveries.some((delivery) => ACTIVE_STATUSES.has(delivery.status)),
  )
}

export function applyRefreshFailure<T>(
  currentEvents: T[],
  _background: boolean,
): { events: T[]; stale: boolean; error: boolean } {
  if (currentEvents.length > 0) {
    return { events: currentEvents, stale: true, error: false }
  }
  return { events: currentEvents, stale: false, error: true }
}
