export type DeliveryStatus =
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

export interface AttemptSummary {
  attempt_id: string
  attempt_number: number
  outcome: AttemptOutcome
  http_status: number | null
  latency_ms: number | null
  started_at: string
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

export interface EventSummary {
  event_id: string
  external_event_id: string
  event_type: string
  source_name: string
  received_at: string
  deliveries: DeliverySummary[]
}

export const deliveryStatusLabels: Record<DeliveryStatus, string> = {
  pending: 'Pending',
  delivered: 'Delivered',
  rejected: 'Rejected',
  outcome_unknown: 'Outcome unknown',
  replay_queued: 'Replay queued',
}

export const fixtureEvents: EventSummary[] = [
  {
    event_id: 'evt_104',
    external_event_id: 'pay_conf_9042',
    event_type: 'payment.confirmed',
    source_name: 'Checkout API',
    received_at: '2026-12-16T10:00:00Z',
    deliveries: [
      {
        delivery_id: 'del_104_orders',
        destination_id: 'dst_orders_api',
        destination_name: 'Orders API',
        status: 'delivered',
        operation_key: 'evt_104-orders',
        config_version: 1,
        generation: 1,
        attempts: [
          {
            attempt_id: 'att_104_orders_1',
            attempt_number: 1,
            outcome: 'accepted',
            http_status: 204,
            latency_ms: 92,
            started_at: '2026-12-16T10:00:01Z',
            next_retry_at: null,
            evidence: 'HTTP 204 accepted in 92 ms.',
          },
        ],
      },
      {
        delivery_id: 'del_104_chat',
        destination_id: 'dst_team_chat',
        destination_name: 'Team chat',
        status: 'delivered',
        operation_key: 'evt_104-chat',
        config_version: 2,
        generation: 1,
        attempts: [
          {
            attempt_id: 'att_104_chat_1',
            attempt_number: 1,
            outcome: 'accepted',
            http_status: 200,
            latency_ms: 141,
            started_at: '2026-12-16T10:00:01Z',
            next_retry_at: null,
            evidence: 'HTTP 200 accepted in 141 ms.',
          },
        ],
      },
      {
        delivery_id: 'del_104_crm',
        destination_id: 'dst_crm_sync',
        destination_name: 'CRM sync',
        status: 'outcome_unknown',
        operation_key: 'evt_104-crm',
        config_version: 3,
        generation: 2,
        attempts: [
          {
            attempt_id: 'att_104_crm_1',
            attempt_number: 1,
            outcome: 'rate_limited',
            http_status: 429,
            latency_ms: 84,
            started_at: '2026-12-16T10:00:01Z',
            next_retry_at: '2026-12-16T10:00:31Z',
            evidence: 'HTTP 429 rate limited; Retry-After 30s honored.',
          },
          {
            attempt_id: 'att_104_crm_2',
            attempt_number: 2,
            outcome: 'timeout',
            http_status: null,
            latency_ms: 5000,
            started_at: '2026-12-16T10:00:36Z',
            next_retry_at: null,
            evidence: 'Timed out after 5000 ms; remote outcome unknown.',
          },
        ],
      },
    ],
  },
  {
    event_id: 'evt_103',
    external_event_id: 'cust_upd_4419',
    event_type: 'customer.updated',
    source_name: 'Accounts API',
    received_at: '2026-12-16T09:56:18Z',
    deliveries: [
      {
        delivery_id: 'del_103_crm',
        destination_id: 'dst_crm_sync',
        destination_name: 'CRM sync',
        status: 'rejected',
        operation_key: 'evt_103-crm',
        config_version: 3,
        generation: 1,
        attempts: [
          {
            attempt_id: 'att_103_crm_1',
            attempt_number: 1,
            outcome: 'rejected',
            http_status: 422,
            latency_ms: 118,
            started_at: '2026-12-16T09:56:19Z',
            next_retry_at: null,
            evidence: 'HTTP 422 validation failed; CRM confirmed payload rejection.',
          },
        ],
      },
    ],
  },
  {
    event_id: 'evt_102',
    external_event_id: 'ref_proc_2108',
    event_type: 'refund.processed',
    source_name: 'Checkout API',
    received_at: '2026-12-16T09:53:42Z',
    deliveries: [
      {
        delivery_id: 'del_102_orders',
        destination_id: 'dst_orders_api',
        destination_name: 'Orders API',
        status: 'delivered',
        operation_key: 'evt_102-orders',
        config_version: 1,
        generation: 1,
        attempts: [
          {
            attempt_id: 'att_102_orders_1',
            attempt_number: 1,
            outcome: 'accepted',
            http_status: 204,
            latency_ms: 76,
            started_at: '2026-12-16T09:53:43Z',
            next_retry_at: null,
            evidence: 'HTTP 204 accepted in 76 ms.',
          },
        ],
      },
    ],
  },
]
