import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

type Page = 'overview' | 'events'
type Health = 'checking' | 'ready' | 'offline'

const statusLabels: Record<Health, string> = {
  checking: 'Checking API',
  ready: 'API connected',
  offline: 'API unavailable',
}

function App() {
  const [page, setPage] = useState<Page>('overview')
  const [health, setHealth] = useState<Health>('checking')
  const [checks, setChecks] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    async function checkHealth() {
      try {
        const response = await fetch('/api/healthz', {
          cache: 'no-store',
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]),
        })
        if (!response.ok) throw new Error('Health request failed')
        const result: unknown = await response.json()
        if (!result || typeof result !== 'object' || !('status' in result) || result.status !== 'ok') {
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

  const overview = page === 'overview'

  return (
    <div className="workspace">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
          PulseBridge
        </div>
        <nav className="navigation" aria-label="Workspace">
          <button aria-current={overview ? 'page' : undefined} onClick={() => setPage('overview')}>
            <span aria-hidden="true">◫</span>Overview
          </button>
          <button aria-current={!overview ? 'page' : undefined} onClick={() => setPage('events')}>
            <span aria-hidden="true">≋</span>Events
          </button>
        </nav>
        <span className="environment">Local workspace</span>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>Workspace <span aria-hidden="true">/</span> <strong>{overview ? 'Overview' : 'Events'}</strong></div>
          <div className={'status ' + health} role="status"><i aria-hidden="true" />{statusLabels[health]}</div>
        </header>

        <div className="content">
          <h1>{overview ? 'Overview' : 'Events'}</h1>
          <p className="description">
            {overview ? 'Check the connection between the dashboard and the local API.' : 'Received events and their delivery history will appear here.'}
          </p>

          {overview ? (
            <section className="card connection" aria-labelledby="connection-title">
              <div className="card-heading">
                <div>
                  <h2 id="connection-title">Backend connection</h2>
                  <p>{health === 'offline' ? 'Start the FastAPI server on port 8000 and check again.' : 'The dashboard checks the FastAPI health endpoint.'}</p>
                </div>
                <button className="primary" disabled={health === 'checking'} onClick={() => {
                  setHealth('checking')
                  setChecks((count) => count + 1)
                }}>Check connection</button>
              </div>
              <div className="endpoint">
                <div><span className="method">GET</span><code>/healthz</code></div>
                <a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">Open API docs ↗</a>
              </div>
            </section>
          ) : (
            <section className="card empty" aria-labelledby="events-empty">
              <span aria-hidden="true" className="empty-icon">≋</span>
              <h2 id="events-empty">No events yet</h2>
              <p>Event intake and storage are the next release milestone.</p>
              <button className="primary" onClick={() => setPage('overview')}>Back to overview</button>
            </section>
          )}
        </div>
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
