import { useRef, useState } from 'react'
import './sources.css'
import { api } from './api'

type Receipt = {
  event_id: string
  external_event_id: string
  status: 'accepted'
  accepted_at: string
  request_id: string
  duplicate: boolean
  destinations: { name: string; delivery_id: string; status: 'queued' }[]
}
const senderKey = 'pulsebridge.checkout.senderId'

function nextId(reuse = false) {
  const fresh = 'pay_' + crypto.randomUUID().replaceAll('-', '')
  try {
    const saved = sessionStorage.getItem(senderKey)
    if (reuse && saved && /^pay_[a-f0-9]{32}$/.test(saved)) return saved
    sessionStorage.setItem(senderKey, fresh)
  } catch {
    // Storage can be disabled in private browsing.
  }
  return fresh
}

function validReceipt(data: Receipt, external: string) {
  return (
    data?.status === 'accepted' &&
    data.external_event_id === external &&
    typeof data.duplicate === 'boolean' &&
    typeof data.event_id === 'string' &&
    !!data.event_id &&
    typeof data.request_id === 'string' &&
    !!data.request_id &&
    typeof data.accepted_at === 'string' &&
    Number.isFinite(Date.parse(data.accepted_at)) &&
    Array.isArray(data.destinations) &&
    data.destinations.length >= 1 &&
    data.destinations.length <= 3 &&
    data.destinations.every(
      (d) =>
        d?.status === 'queued' &&
        typeof d.name === 'string' &&
        !!d.name.trim() &&
        typeof d.delivery_id === 'string' &&
        !!d.delivery_id,
    ) &&
    new Set(data.destinations.map((d) => d.delivery_id)).size ===
      data.destinations.length
  )
}
function Copy({ value, label }: { value: string; label: string }) {
  const [message, setMessage] = useState('')
  return (
    <button
      type="button"
      className="copy"
      aria-label={'Copy ' + label}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value)
          setMessage('Copied')
        } catch {
          setMessage('Select text to copy')
        }
        setTimeout(() => setMessage(''), 2000)
      }}
    >
      {message || 'Copy'}
    </button>
  )
}

function ReceiptView({ receipt }: { receipt: Receipt }) {
  return (
    <section className="card source-receipt" aria-label="Intake receipt">
      <header>
        <h2>Receipt</h2>
        <span className="ready">Accepted</span>
      </header>
      <p>
        {receipt.duplicate
          ? 'Already accepted. The original deliveries are unchanged.'
          : 'Saved to MongoDB. Delivery is still pending.'}
      </p>
      <small>Sender event ID</small>
      <code>{receipt.external_event_id}</code>
      <div className="source-code">
        <strong>Event ID</strong>
        <Copy value={receipt.event_id} label="event ID" />
      </div>
      <code>{receipt.event_id}</code>
      <div className="route-list">
        <small>Queue at acceptance</small>
        {receipt.destinations.map((d) => (
          <div key={d.delivery_id}>
            <strong>{d.name}</strong>
            <span>Queued</span>
            <code>{d.delivery_id}</code>
          </div>
        ))}
      </div>
      <p>
        Accepted at{' '}
        {new Date(receipt.accepted_at)
          .toISOString()
          .replace('T', ' ')
          .replace('Z', ' UTC')}
      </p>
      <small>Request ID</small>
      <code>{receipt.request_id}</code>
    </section>
  )
}

export function Sources() {
  const [external, setExternal] = useState(() => nextId(true))
  const [receipt, setReceipt] = useState<Receipt>()
  const [sending, setSending] = useState(false)
  const [problem, setProblem] = useState('')
  const lock = useRef(false)
  const command =
    'backend/.venv/Scripts/python.exe -m backend.sender --event-id ' + external
  async function send() {
    if (lock.current) return
    lock.current = true
    setSending(true)
    setProblem('')
    try {
      const response = await api('/local/sample/' + external, {
        method: 'POST',
        headers: { 'X-PB-Sample': 'payment' },
        signal: AbortSignal.timeout(15000),
      })
      if (response.status !== 202) {
        if (response.status === 409)
          setProblem(
            'This ID belongs to a different payload. Start a new event.',
          )
        else if (response.status === 503)
          setProblem(
            'Storage unavailable. Keep this ID and retry when MongoDB is ready.',
          )
        else if (response.status === 401)
          setProblem(
            'Signature rejected. Check the sender key and system clock.',
          )
        else
          setProblem(
            'Local sender unavailable. Start backend.local_intake and try again.',
          )
        return
      }
      const data: Receipt = await response.json()
      if (!validReceipt(data, external)) throw Error()
      setReceipt(data)
    } catch {
      setProblem(
        'No confirmation received. Retry with the same ID to avoid extra deliveries.',
      )
    } finally {
      lock.current = false
      setSending(false)
    }
  }
  return (
    <div className="sources">
      <section className="card source-info">
        <header>
          <h2>Checkout API</h2>
          <code>src_checkout</code>
        </header>
        <p>
          Send a fictional payment to the local API. The sender signs the exact
          JSON bytes on the server.
        </p>
        <div className="source-url">
          <span>POST</span>
          <code>/v1/events/src_checkout</code>
        </div>
        <div className="source-code">
          <strong>Signing secret</strong>
          <span>Backend only</span>
        </div>
        <code>PB_SIGNING_SECRET</code>
        <details>
          <summary>Sign from your own sender</summary>
          <p>
            Set X-PB-Event-ID to a stable ID and X-PB-Timestamp to Unix seconds
            within five minutes of server time.
          </p>
          <p>
            Set X-PB-Signature to the lowercase hex HMAC-SHA256 of the following
            bytes, using the source secret.
          </p>
          <code>timestamp.event_id.raw_body</code>
          <p>
            Use application/json up to 256 KiB. Keep the ID and bytes unchanged
            on retries. Refresh the timestamp and signature.
          </p>
        </details>
        <div className="source-code">
          <strong>PowerShell sender</strong>
          <Copy label="sender command" value={command} />
        </div>
        <code>{command}</code>
        <p>
          Run from the repository root with the local sandbox running. The
          command prints its receipt in the terminal.
        </p>
      </section>
      <div className="source-test">
        <section className="card">
          <header>
            <h2>Test delivery</h2>
            <span>Local only</span>
          </header>
          <strong>payment.confirmed</strong>
          <p>Order ord_9042 · USD 49.00</p>
          <p>Retries use the same sender ID in this tab, even after a refresh.</p>
          <div className="source-code">
            <span>Sender event ID</span>
            <code>{external}</code>
          </div>
          <div className="source-buttons">
            <button className="primary" disabled={sending} onClick={send}>
              {sending
                ? 'Sending…'
                : receipt
                  ? 'Send again'
                  : 'Send signed event'}
            </button>
            <button
              className="cta"
              disabled={sending}
              onClick={() => {
                setExternal(nextId())
                setReceipt(undefined)
                setProblem('')
              }}
            >
              New event
            </button>
          </div>
          {problem && <p role="alert">{problem}</p>}
        </section>
        <div aria-live="polite">
          {receipt ? (
            <ReceiptView receipt={receipt} />
          ) : (
            <div className="receipt-note">
              <h2>Receipt</h2>
              <p>
                After the write succeeds, check the event ID and queue status
                here. Send again to verify that retries create no extra jobs.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
