import { useEffect, useState } from 'react'
import type { AttemptSummary, DeliveryStatus } from './events'

type Delivery = { status: DeliveryStatus; attempts: AttemptSummary[] }

export function retryDeadline(delivery: Delivery) {
  if (delivery.status !== 'pending') return null
  const value = delivery.attempts.at(-1)?.next_retry_at
  if (!value) return null
  const time = Date.parse(value)
  return Number.isFinite(time) ? time : null
}

function remaining(seconds: number) {
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor(seconds / 60) % 60
  const two = (n: number) => String(n).padStart(2, '0')
  return (hours ? hours + ':' : '') + two(minutes) + ':' + two(seconds % 60)
}

function Countdown({ deadline, offset }: { deadline: number; offset: number }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const tick = () => setNow(Date.now())
    tick()
    const timer = window.setInterval(() => {
      tick()
      if (Date.now() + offset >= deadline) window.clearInterval(timer)
    }, 1000)
    return () => window.clearInterval(timer)
  }, [deadline, offset])
  const seconds = Math.ceil((deadline - offset - now) / 1000)
  return seconds > 0
    ? <span role="timer" className="retry-clock">in {remaining(seconds)}</span>
    : <span className="retry-clock">Due · waiting for worker</span>
}

const stopLabels = {
  exhausted: 'Retry limit reached',
  expired: 'Retry blocked by payload expiry',
  disabled: 'Automatic retry disabled for this result',
  out_of_range: 'Receiver delay outside supported range',
}

export function RetryNotice({ delivery, offset }: { delivery: Delivery; offset: number }) {
  const attempt = delivery.attempts.at(-1)
  if (!attempt) return null
  const deadline = retryDeadline(delivery)
  const reason = attempt.retry_reason
  if (deadline !== null) {
    const due = new Date(deadline).toISOString()
    return (
      <span className="retry-notice">
        <span>Next attempt #{attempt.attempt_number + 1} <Countdown deadline={deadline} offset={offset} /></span>
        <time dateTime={due}>{due.slice(0, 19).replace('T', ' ')} UTC
          {reason === 'receiver' && ' · Retry-After'}
        </time>
      </span>
    )
  }
  if (delivery.status === 'pending') return <span className="retry-stop">Waiting for a retry deadline</span>
  if (!reason || reason === 'backoff' || reason === 'receiver' || delivery.status === 'replay_queued') return null
  return <span className="retry-stop">{stopLabels[reason]}</span>
}
