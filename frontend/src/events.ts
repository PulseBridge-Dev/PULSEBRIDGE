export type DeliveryStatus =
  | 'queued'
  | 'pending'
  | 'delivered'
  | 'rejected'
  | 'outcome_unknown'
  | 'replay_queued'

export type AttemptOutcome =
  | 'accepted'
  | 'rate_limited'
  | 'rejected'
  | 'timeout'
  | 'network_error'
  | 'interrupted'

export interface AttemptSummary {
  attempt_id: string
  attempt_number: number
  outcome: AttemptOutcome
  http_status: number | null
  latency_ms: number | null
  started_at: string
  finished_at?: string | null
  trigger?: 'initial' | 'retry' | 'replay' | null
  retry_reason?: 'backoff' | 'receiver' | 'disabled' | 'expired' | 'exhausted' | 'out_of_range' | null
  next_retry_at: string | null
  evidence: string
}

export interface DeliverySummary {
  delivery_id: string
  destination_id: string
  destination_name: string
  status: DeliveryStatus
  operation_key: string
  config_version: number
  generation: number
  attempts: AttemptSummary[]
}

export interface IntakeReceipt {
  event_id: string
  external_event_id: string
  accepted_at: string
  status: 'accepted'
  destinations: { delivery_id: string; name: string; status: 'queued' }[]
}

export interface EventSummary {
  receipt?: IntakeReceipt | null
  event_id: string
  external_event_id: string
  event_type: string
  source_name: string
  received_at: string
  deliveries: DeliverySummary[]
}

export const deliveryStatusLabels: Record<DeliveryStatus, string> = {
  queued: 'Queued',
  pending: 'Pending',
  delivered: 'Delivered',
  rejected: 'Rejected',
  outcome_unknown: 'Outcome unknown',
  replay_queued: 'Replay queued',
}
