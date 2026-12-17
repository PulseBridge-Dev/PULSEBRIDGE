import { createElement, useState, useEffect } from 'react'
import event from './fixtures/day3-event.json'
import '../../design/theme.js'
import '../../design/theme.css'

export const Brand = () => (
  <a href="#" className="logo">
    <svg
      viewBox="0 0 36 32"
      fill="none"
      stroke="currentColor"
      stroke-width="3.3"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="M2 17h6l5-13 8 24 5-13h8" />
    </svg>
    PulseBridge
  </a>
)
export const Appearance = () => createElement('pb-appearance')
const demo = '/demo/index.html'
const steps = [
  [
    'Trace the event',
    'Follow payment.confirmed from Checkout API to three receivers. Orders and chat both accepted it.',
    'View deliveries',
    '#events',
  ],
  [
    'Check the receipt',
    'CRM stopped responding after a retry. A timeout leaves the outcome unknown. Check the operation key before another send.',
    'Inspect timeout',
    demo + '#detail/evt_104',
  ],
  [
    'Replay one delivery',
    'CRM rejected customer.updated with HTTP 422. Fix the mapping, record a reason and queue just that delivery.',
    'Review rejection',
    demo + '#detail/evt_103',
  ],
]
function Trace() {
  const [selected, select] = useState(2)
  const delivery = event.deliveries[selected]
  const attempt = delivery.attempts.at(-1)!
  return (
    <section className="trace" aria-label="Interactive sample event">
      <header>
        <strong>Delivery trace</strong>
        <span>Sample event</span>
      </header>
      <div className="flow">
        <div className="origin">
          <svg
            viewBox="0 0 24 24"
            width="22"
            stroke="currentColor"
            fill="none"
            strokeWidth="1.7"
          >
            <path d="M9 6l-6 6 6 6m6-12 6 6-6 6" />
          </svg>
          Checkout API<code>{event.event_type}</code>
        </div>
        <svg
          className="wires"
          viewBox="0 0 160 240"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          {[
            'M0 120H32C92 120 58 40 122 40H160',
            'M0 120H160',
            'M0 120H32C92 120 58 200 122 200H160',
          ].map((d, i) => (
            <g key={d} className={i === 2 ? 'held' : ''}>
              <path d={d} />
              <path
                d={d}
                className="packet"
                pathLength="100"
                style={{ animationDelay: -i * 0.7 + 's' }}
              />
            </g>
          ))}
        </svg>
        <div className="targets">
          {event.deliveries.map((item, i) => (
            <button
              key={item.id}
              className={i === 2 ? 'held' : ''}
              aria-pressed={i === selected}
              onClick={() => select(i)}
            >
              <svg
                viewBox="0 0 24 24"
                width="21"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinejoin="round"
              >
                <path
                  d={
                    [
                      'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10',
                      'M3 4h18v13H9l-6 4zM7 9h10M7 13h6',
                      'M4 20v-2a5 5 0 015-5h6a5 5 0 015 5v2zM16 7a4 4 0 11-8 0 4 4 0 018 0',
                    ][i]
                  }
                />
              </svg>
              {item.destination}
              <code>{item.attempts.at(-1)?.http_status ?? 'Timeout'}</code>
            </button>
          ))}
        </div>
      </div>
      <footer aria-live="polite">
        <strong className={selected === 2 ? 'held' : ''}>
          {delivery.destination} ·{' '}
          {attempt.http_status ? 'Delivered' : 'Outcome unknown'}
        </strong>
        <code>{attempt.duration_ms} ms</code>
        <p>{attempt.summary}</p>
        <a href={selected === 2 ? demo + '#detail/evt_104' : '#events'}>
          {selected === 2 ? 'Inspect incident' : 'View event'} →
        </a>
      </footer>
    </section>
  )
}
export function Site() {
  const [active, setActive] = useState('product')
  useEffect(() => {
    const track = () =>
      setActive(
        window.scrollY + innerHeight >=
          document.documentElement.scrollHeight - 2
          ? 'faq'
          : ['faq', 'workflow', 'product'].find(
              (id) =>
                document.getElementById(id)!.getBoundingClientRect().top <
                innerHeight * 0.5,
            ) || 'product',
      )
    track()
    addEventListener('scroll', track)
    return () => removeEventListener('scroll', track)
  }, [])
  return (
    <main className="site">
      <header className="bar">
        <Brand />
        <nav>
          {['Product', 'Workflow', 'FAQ'].map((label) => (
            <a
              key={label}
              aria-current={
                active === label.toLowerCase() ? 'location' : undefined
              }
              href={'#' + label.toLowerCase()}
            >
              {label}
            </a>
          ))}
        </nav>
        <Appearance />
        <a href="#overview" className="cta">
          Workspace ↗
        </a>
      </header>
      <section
        id="product"
        onPointerMove={(e) => {
          if (
            e.pointerType !== 'mouse' ||
            matchMedia('(prefers-reduced-motion: reduce)').matches
          )
            return
          const rect = e.currentTarget.getBoundingClientRect()
          e.currentTarget.style.setProperty('--x', e.clientX - rect.left + 'px')
          e.currentTarget.style.setProperty('--y', e.clientY - rect.top + 'px')
        }}
      >
        <div className="pitch">
          <h1>
            Trace every
            <br />
            webhook.
            <br />
            <em>Replay safely.</em>
          </h1>
          <p>
            Find out who received a webhook, investigate timeouts and retry just
            the delivery that failed.
          </p>
          <div className="actions">
            <a className="cta solid" href={demo}>
              Open demo <span>→</span>
            </a>
            <a href="#workflow" className="cta">
              How it works
            </a>
          </div>
        </div>
        <Trace />
      </section>
      <section id="workflow">
        <div>
          <h2>
            From incident
            <br />
            to recovery
          </h2>
          <p>Try both outcomes in the sandbox. No live webhooks are sent.</p>
        </div>
        <ol>
          {steps.map(([title, text, label, url], i) => (
            <li key={title}>
              <code>0{i + 1}</code>
              <h3>{title}</h3>
              <p>{text}</p>
              <a href={url}>{label} →</a>
            </li>
          ))}
        </ol>
      </section>
      <section id="faq">
        <h2>Questions</h2>
        <div>
          {[
            [
              'Can I send a real webhook?',
              'The demo uses sample events in your browser. Refresh or choose Reset demo to restore the original incidents. The local workspace checks a real FastAPI health endpoint.',
            ],
            [
              'Why is replay blocked after a timeout?',
              'CRM may already have saved the record. Look up the operation key at the receiver before deciding whether a retry is safe.',
            ],
            [
              'How do I join the pilot?',
              'Open the demo and choose Join pilot. You can review a public GitHub issue before posting. Leave out secrets, contact details and private payloads.',
            ],
          ].map(([q, a]) => (
            <details key={q}>
              <summary>{q}</summary>
              <p>{a}</p>
            </details>
          ))}
        </div>
      </section>
      <footer>
        <Brand />
        <a href={demo}>Open demo →</a>
      </footer>
    </main>
  )
}
