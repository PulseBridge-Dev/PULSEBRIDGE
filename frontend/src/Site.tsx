import { createElement, useState, useEffect } from 'react'
import { api } from './api'
import '../../design/theme.js'
import '../../design/theme.css'

export const Brand = () => (
  <a href="#" className="logo">
    <svg
      viewBox="0 0 36 32"
      fill="none"
      stroke="currentColor"
      strokeWidth="3.3"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M2 17h6l5-13 8 24 5-13h8" />
    </svg>
    PulseBridge
  </a>
)
export const Appearance = () => createElement('pb-appearance')
const steps = [
  ['Connect a source', 'Configure the signing key and destinations for your project.', 'View sources', '#sources'],
  ['Trace an event', 'Inspect delivery status and the evidence recorded for each attempt.', 'View events', '#events'],
  ['Review a replay', 'Check the receiver outcome and record a reason before queueing a retry.', 'Review deliveries', '#events'],
]

function Trace() {
  const [status, setStatus] = useState('Checking connection')
  useEffect(() => {
    const controller = new AbortController()
    api('/readyz', { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]) })
      .then(async response => {
        if (!response.ok || (await response.json()).status !== 'ok') throw Error()
        if (!controller.signal.aborted) setStatus('Connected')
      })
      .catch(() => {
        if (!controller.signal.aborted) setStatus('Unavailable')
      })
    return () => controller.abort()
  }, [])
  return (
    <section className="trace" aria-label="Workspace connection">
      <header>
        <strong>Workspace connection</strong>
        <span role="status">{status}</span>
      </header>
      <div className="workspace-links">
        {steps.map(([title, text, , href], index) => (
          <a key={title} href={href}>
            <code>0{index + 1}</code>
            <div><strong>{title}</strong><p>{text}</p></div>
            <span aria-hidden="true">?</span>
          </a>
        ))}
      </div>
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
            <a className="cta solid" href="#events">
              View events <span>→</span>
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
          <p>Follow a webhook from intake to recovery.</p>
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
              'Configure a source, its server-side signing key and destinations first. The Sources page shows the intake path and signing instructions.',
            ],
            [
              'Why is replay blocked after a timeout?',
              'The receiver may already have saved the record. Look up the operation key at the receiver before deciding whether a retry is safe.',
            ],
            [
              'Why is my event list empty?',
              'Events appear after a signed webhook is accepted for the configured project. Check the workspace connection and source settings.',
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
        <a href="#events">View events →</a>
      </footer>
    </main>
  )
}
