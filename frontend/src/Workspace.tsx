import { Sources } from './Sources'
import { api } from './api'
import { Appearance, Brand } from './Site'
import { EventExplorer } from './EventExplorer'
import { useEffect, useState } from 'react'

type Health = 'checking' | 'ready' | 'offline'

const statusLabels: Record<Health, string> = {
  checking: 'Checking API',
  ready: 'API connected',
  offline: 'API unavailable',
}

export function Workspace({ page }: { page: string }) {
  const [health, setHealth] = useState<Health>('checking')
  const [checks, setChecks] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    async function checkHealth() {
      try {
        const response = await api('/healthz', {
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

  const sources = page === 'sources'
  const overview = page === 'overview'
  return (
    <div className="local">
      <header className="bar">
        <Brand />
        <nav>
          <a href="#overview" aria-current={overview ? 'page' : undefined}>
            Overview
          </a>
          <a
            href="#events"
            aria-current={page === 'events' ? 'page' : undefined}
          >
            Events
          </a>
          <a href="#sources" aria-current={sources ? 'page' : undefined}>
            Sources
          </a>
        </nav>
        <Appearance />
        <a className="cta" href="/demo/index.html">
          Demo ↗
        </a>
      </header>
      <main>
        <div className="split">
          <span>Local workspace</span>
          <span className={'status ' + health} role="status">
            {statusLabels[health]}
          </span>
        </div>
        <h1>{overview ? 'Overview' : sources ? 'Sources' : 'Events'}</h1>
        <p>
          {overview
            ? 'Check the local API or open a sample delivery trace.'
            : sources
              ? 'Verify a signed webhook and inspect the queue receipt.'
              : 'Sample data. Select a destination to inspect its attempts.'}
        </p>
        {overview ? (
          <section
            className="card connection"
            aria-labelledby="connection-title"
          >
            <div className="card-heading">
              <div>
                <h2 id="connection-title">Backend connection</h2>
                <p>
                  {health === 'offline'
                    ? 'Start the FastAPI server on port 8000 and check again.'
                    : 'The dashboard checks the FastAPI health endpoint.'}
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
                <code>/healthz</code>
              </div>
              <a
                href={import.meta.env.API_DOCS_URL}
                target="_blank"
                rel="noreferrer"
              >
                Open API docs ↗
              </a>
            </div>
          </section>
        ) : sources ? (
          <Sources />
        ) : (
          <EventExplorer />
        )}

        {overview && (
          <a className="jump" href="#events">
            Inspect payment.confirmed →
          </a>
        )}
      </main>
    </div>
  )
}
