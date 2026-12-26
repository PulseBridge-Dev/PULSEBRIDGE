import { OverviewMetrics } from './OverviewMetrics'
import { Sources } from './Sources'
import { SandboxRunner } from './SandboxRunner'
import { api, hosted } from './api'
import { Appearance, Brand } from './Site'
import { EventExplorer } from './EventExplorer'
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'

type Health = 'checking' | 'ready' | 'offline'

const statusLabels: Record<Health, string> = {
  checking: 'Checking connection',
  ready: 'Database connected',
  offline: 'Connection unavailable',
}

export type Role = 'owner' | 'operator' | 'viewer'

export function Workspace({ page, account, role }: { page: string; account?: ReactNode; role?: Role }) {
  const [health, setHealth] = useState<Health>('checking')
  const [checks, setChecks] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    async function checkHealth() {
      try {
        const response = await api('/readyz', {
          cache: 'no-store',
          signal: AbortSignal.any([
            controller.signal,
            AbortSignal.timeout(5000),
          ]),
        })
        if (!response.ok) throw new Error('Health request failed')
        const result: unknown = await response.json()
        if (
          !result ||
          typeof result !== 'object' ||
          !('status' in result) ||
          result.status !== 'ok'
        ) {
          throw new Error('Unexpected health response')
        }
        if (!controller.signal.aborted) setHealth('ready')
      } catch {
        if (!controller.signal.aborted) setHealth('offline')
      }
    }

    void checkHealth()
    return () => controller.abort()
  }, [checks])

  const heading = useRef<HTMLHeadingElement>(null)
  useLayoutEffect(() => {
    const title = heading.current
    if (!title) return
    title.focus({ preventScroll: true })
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const animation = title.parentElement?.animate(
      [{ opacity: 0.65 }, { opacity: 1 }], { duration: 180, easing: 'ease-out' },
    )
    return () => animation?.cancel()
  }, [page])

  const eventId = page.startsWith('events/') ? page.slice('events/'.length) : undefined
  const sources = page === 'sources'
  const sandbox = page === 'sandbox'
  const overview = page === 'overview'
  const params = new URLSearchParams(location.hash.split('?')[1])
  const simulated = hosted || params.get('scope') === 'sandbox'
  const range = params.get('window') === '1h' ? '1h' : params.get('window') === '7d' ? '7d' : '24h'
  const eventTitle = eventId === undefined ? 'Events' : 'Event details'
  return (
    <div className="local">
      <header className="bar">
        <Brand />
        <nav>
          <a href="#overview" aria-current={overview ? 'page' : undefined}>
            Overview
          </a>
          {!hosted && <>
          <a
            href="#events"
            aria-current={page === 'events' || eventId !== undefined ? 'page' : undefined}
          >
            Events
          </a>
          <a href="#sources" aria-current={sources ? 'page' : undefined}>
            Sources
          </a>
          </>}
          <a href="#sandbox" aria-current={sandbox ? 'page' : undefined}>
            Sandbox
          </a>
        </nav>
        <Appearance />
        {hosted ? <a className="cta" href="/walkthrough/">Walkthrough</a>
          : account ?? <a className="cta" href="#overview">Workspace</a>}
      </header>
      <main>
        <div className="split">
          <span>{sandbox || simulated ? 'Public demo' : 'Private workspace · ' + role}</span>
          <span className={'status ' + health} role="status">
            {statusLabels[health]}
          </span>
        </div>
        <h1 ref={heading} tabIndex={-1}>{overview ? 'Overview' : sources ? 'Sources' : sandbox ? 'Sandbox' : eventTitle}</h1>
        {eventId === undefined && (
          <p>
            {overview
              ? 'Track delivery outcomes and investigate failures.'
              : sources
                ? 'Connect a sending application and choose where its events go.'
                : sandbox
                  ? hosted
                    ? 'Send a signed sample event to three simulated receivers. Only this browser can open the run.'
                    : 'Inspect a simulated delivery failure without contacting a live receiver.'
                  : 'Select an event to preview its deliveries, inspect unknown outcomes by operation key, or open a direct link.'}
          </p>
        )}
        {overview ? (
          <>
            <OverviewMetrics key={simulated ? 'sandbox' : range} sandbox={simulated} range={range}
              onRefresh={() => setChecks(count => count + 1)} />
            {hosted ? <a href="#sandbox" className="jump">Open sandbox →</a> : <section
              className="card connection"
              aria-labelledby="connection-title"
            >
              <div className="card-heading">
                <div>
                  <h2 id="connection-title">Backend connection</h2>
                  <p>
                    {health === 'offline'
                      ? 'Check FastAPI and the configured MongoDB connection.'
                      : 'FastAPI checks MongoDB before reporting readiness.'}
                  </p>
                </div>
                <button
                  className="primary"
                  disabled={health === 'checking'}
                  onClick={() => {
                    setHealth('checking')
                    setChecks((count) => count + 1)
                  }}
                >
                  Check connection
                </button>
              </div>
              <div className="endpoint">
                <div>
                  <span className="method">GET</span>
                  <code>/readyz</code>
                </div>
                <a
                  href={import.meta.env.API_DOCS_URL}
                  target="_blank"
                  rel="noreferrer"
                >
                  Open API docs ↗
                </a>
              </div>
            </section>}
          </>
        ) : sources ? (
          <Sources canManage={role === 'owner'} />
        ) : sandbox ? (
          <SandboxRunner />
        ) : (
          <EventExplorer key={params.get('since') ?? 'all'} eventId={eventId}
            canReplay={role === 'owner' || role === 'operator'} />
        )}

        {!hosted && overview && <a className="jump" href="#sources">Configure sources and destinations</a>}
        {!hosted && overview && (
          <a className="jump" href="#events">
            View recent events →
          </a>
        )}
      </main>
    </div>
  )
}
