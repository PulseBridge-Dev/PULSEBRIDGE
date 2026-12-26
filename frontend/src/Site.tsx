import { createElement, useState, useEffect } from 'react'
import { api, hosted } from './api'
import replayExample from './replay-example.webp'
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
const steps = hosted ? [
  ['Send a signed event', 'Choose a lost response or a confirmed CRM rejection.', 'Start a run', '#sandbox'],
  ['Trace three deliveries', 'Compare the outcomes and open an attempt from the metrics.', 'View run metrics', '#overview'],
  ['Recover safely', 'Check the receiver receipt or replay only the rejected delivery.', 'Inspect the run', '#sandbox'],
] : [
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
        <span role="status" data-state={status}>{status}</span>
      </header>
      <div className="workspace-links">
        {steps.map(([title, text, , href], index) => (
          <a key={title} href={href}>
            <code>0{index + 1}</code>
            <div><strong>{title}</strong><p>{text}</p></div>
            <span aria-hidden="true">→</span>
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
          {hosted ? 'Run metrics' : 'Workspace ↗'}
        </a>
      </header>
      <section id="product">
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
            <a className="cta solid" href={hosted ? '#sandbox' : '#events'}>
              {hosted ? 'Try sandbox' : 'View events'} <span>→</span>
            </a>
            <a href={hosted ? '/walkthrough/' : '#workflow'} className="cta">
              {hosted ? 'Static walkthrough' : 'How it works'}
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
              hosted ? 'The public demo accepts only built-in samples. Receivers run inside the sandbox.' : 'Configure a source, its server-side signing key and destinations first. The Sources page shows the intake path and signing instructions.',
            ],
            [
              'Why is replay blocked after a timeout?',
              'The receiver may already have saved the record. Look up the operation key at the receiver before deciding whether a retry is safe.',
            ],
            [
              hosted ? 'Where is my run?' : 'Why is my event list empty?',
              hosted ? 'Reopen the sandbox in the same browser before the displayed expiry time. Resetting keeps that deadline.' : 'Events appear after a signed webhook is accepted for the configured project. Check the workspace connection and source settings.',
            ],
          ].map(([q, a]) => (
            <details key={q}>
              <summary>{q}</summary>
              <p>{a}</p>
              {q === 'Why is replay blocked after a timeout?' && (
                <a href={replayExample} target="_blank" rel="noreferrer">
                  <img className="replay-example" src={replayExample} loading="lazy" decoding="async"
                    width="1280" height="900" alt="Open full-size example of a CRM replay blocked until the receipt is checked" />
                </a>
              )}
            </details>
          ))}
        </div>
      </section>
      <footer>
        <Brand />
        <a href={hosted ? '#sandbox' : '#events'}>{hosted ? 'Try sandbox' : 'View events'} →</a>
      </footer>
    </main>
  )
}
