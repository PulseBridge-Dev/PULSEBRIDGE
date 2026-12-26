import { Skeleton } from './Skeleton'
import { useEffect, useState, type FormEvent } from 'react'
import { api } from './api'
import './sources.css'

type Source = {
  id: string
  name: string
  configured: boolean
  managed: boolean
  destinations: { name: string; status: string }[]
}
type Workspace = { project: string | null; project_name?: string; sources: Source[] }
type Credentials = { id: string; secret: string }
const endpoint = (id: string) => new URL('/v1/events/' + id, import.meta.env.API_DOCS_URL).href

function CopyField({ label, value }: { label: string; value: string }) {
  const [status, setStatus] = useState('Copy')
  return (
    <div className="pb-copy">
      <label>{label}<input readOnly value={value} onFocus={e => e.target.select()} /></label>
      <button type="button" className="cta" onClick={async () => {
        try {
          await navigator.clipboard.writeText(value)
          setStatus('Copied')
        } catch { setStatus('Select text') }
      }}>{status}</button>
    </div>
  )
}

function RetryOptions({ id }: { id: number }) {
  const [enabled, setEnabled] = useState(false)
  return (
    <>
      <label className="pb-retry">
        <input type="checkbox" name={'retry' + id} checked={enabled}
          onChange={event => setEnabled(event.target.checked)} />
        This receiver deduplicates by Idempotency-Key. Retry HTTP 429 up to twice.
      </label>
      {enabled && (
        <label className="pb-retry pb-transient">
          <input type="checkbox" name={'transient' + id} />
          Use extended retries instead. Allow up to four retries for HTTP 408, 429, 5xx or a lost response.
        </label>
      )}
    </>
  )
}

export function Sources({ canManage }: { canManage: boolean }) {
  const [data, setData] = useState<Workspace>()
  const [failed, setFailed] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [pages, setPages] = useState([''])
  const [next, setNext] = useState('')
  const [loading, setLoading] = useState(false)
  const [editing, setEditing] = useState(false)
  const [targets, setTargets] = useState([0])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [keys, setKeys] = useState<Credentials>()
  const [rotate, setRotate] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    setFailed(false)
    setLoading(true)
    const query = new URLSearchParams({ limit: '8' })
    if (pages.length > 1) query.set('after', pages[pages.length - 1])
    api('/v1/sources?' + query, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]) })
      .then(async response => {
        if (!response.ok) throw Error()
        const result = await response.json()
        if (!Array.isArray(result.sources)) throw Error()
        if (controller.signal.aborted) return
        setData(result)
        setNext(response.headers.get('X-Next-Cursor') ?? '')
      })
      .catch(() => { if (!controller.signal.aborted) setFailed(true) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [refresh, pages])

  async function save(body?: object) {
    if (busy || !canManage) return
    setBusy(true)
    setError('')
    try {
      const response = await api('/v1/setup/sources' + (body ? '' : '/' + rotate + '/rotate'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-PB-Setup': '1' },
        body: JSON.stringify(body),
      })
      if (!response.ok) {
        const messages: Record<number, string> = {
          403: 'Open the dashboard on this computer using the configured localhost address.',
          409: 'Project or destination already exists. Refresh and use unique destination names.',
          422: 'Check the names and URLs. Use distinct public HTTPS endpoints on port 443.',
          503: 'Check MongoDB and PB_PAYLOAD_KEY on the API server.',
        }
        setError(messages[response.status] || 'Could not save. Check the connection and refresh.')
        return
      }
      const result = await response.json()
      if (!result.secret || !result.id) throw Error()
      setKeys(result)
      setEditing(false)
      setRotate('')
      setTargets([0])
      if (body) setPages([''])
      setRefresh(n => n + 1)
    } catch {
      setError('Confirmation unavailable. Refresh the list before retrying. Rotate the key if it was lost.')
    } finally { setBusy(false) }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const field = (key: string) => String(form.get(key) || '').trim()
    void save({
      project: data?.project ? null : field('project'),
      name: field('source'),
      destinations: targets.map(id => ({
        name: field('name' + id), url: field('url' + id),
        idempotent: form.has('retry' + id), retry_transient: form.has('transient' + id),
      })),
    })
  }

  if (keys) return (
    <section className="card pb-setup">
      <h2>Save your signing secret</h2>
      <p>Copy it now. Once you close this panel, you can only replace it. Keep it in your sending app’s server environment.</p>
      <CopyField label="Webhook URL" value={endpoint(keys.id)} />
      <CopyField label="Signing secret" value={keys.secret} />
      <p>This URL is local. Hosted senders need a reachable HTTPS API.</p>
      <button className="primary" onClick={() => setKeys(undefined)}>I saved the secret</button>
    </section>
  )

  if (!data && !failed) return <Skeleton label="Loading sources" />
  if (!data || failed) return (
    <div className="card connection"><div className="card-heading" role="status">
      <h2>Sources unavailable</h2>
      {failed && <button className="cta" onClick={() => setRefresh(n => n + 1)}>Try again</button>}
    </div></div>
  )

  return (
    <section aria-label="Webhook sources">
      <div className="card connection">
        <div className="card-heading">
          <div>
            <h2>{data.project_name || data.project || 'No sources configured'}</h2>
            <p>{data.project ? 'Manage incoming webhooks and their destinations.' : 'Create your project and connect its first webhook.'}</p>
          </div>
          {!canManage && <p>Only the owner can add sources or rotate signing keys.</p>}
          {canManage && !editing && !rotate && <button className="primary" onClick={() => { setEditing(true); setError('') }}>
            {data.project ? 'Add source' : 'Connect a source'}
          </button>}
        </div>
      </div>
      {editing && <form className="card pb-setup" onSubmit={submit}>
        <fieldset disabled={busy}>
          <legend>1 · Sending application</legend>
          {!data.project && <label>Project name<input name="project" required maxLength={80} /></label>}
          <label>Source name<input name="source" required maxLength={80} /></label>
        </fieldset>
        <fieldset disabled={busy}>
          <legend>2 · Destinations</legend>
          <p>Each destination receives every accepted event from this source. Use a unique name for each receiver.</p>
          {targets.map((id, i) => <div className="pb-target" key={id}>
            <label>Destination {i + 1}<input required name={'name' + id} maxLength={80} /></label>
            <label>HTTPS URL<input type="url" pattern="https://.+" name={'url' + id} required maxLength={2048} autoComplete="off" /></label>
            {targets.length > 1 && <button type="button" className="cta" aria-label={'Remove destination ' + (i + 1)}
              onClick={() => setTargets(targets.filter(n => n !== id))}>Remove</button>}
            <RetryOptions id={id} />
          </div>)}
          {targets.length < 3 && <button type="button" className="cta" onClick={() => setTargets([...targets, Math.max(...targets) + 1])}>+ Add destination</button>}
        </fieldset>
        <p>Saving creates the configuration and a signing secret. No test requests are sent. Delivery requires a running worker with approved hosts.</p>
        {error && <p role="alert">{error}</p>}
        <div className="source-buttons">
          <button className="primary" disabled={busy}>{busy ? 'Saving…' : 'Save and generate secret'}</button>
          <button type="button" className="cta" disabled={busy} onClick={() => { setEditing(false); setTargets([0]); setError('') }}>Cancel</button>
        </div>
      </form>}
      {data.project && !editing && !loading && !data.sources.length && <p className="card pb-empty" role="status">
        {pages.length > 1 ? 'No more sources. Choose Previous to go back.'
          : canManage ? 'Choose Add source to receive your first webhook.' : 'Ask the owner to connect a webhook source.'}
      </p>}
      <div className="sources" aria-busy={loading}>
        {data.sources.map(source => (
          <article className="card source-info" key={source.id}>
            <header><h2>{source.name}</h2><span>{source.configured ? 'Signing configured' : 'Inactive'}</span></header>
            <CopyField label="Webhook URL" value={endpoint(source.id)} />
            <h3>Destinations</h3>
            <div className="route-list">
              {!source.destinations.length && <p>No destinations configured.</p>}
              {source.destinations.map(d => <div key={d.name}><strong>{d.name}</strong><span>{d.status}</span></div>)}
            </div>
            <details>
              <summary>Sign a webhook</summary>
              <p>POST JSON containing event_type. Set X-PB-Event-ID to a stable ID and X-PB-Timestamp to Unix seconds within five minutes of server time.</p>
              <p>Set X-PB-Signature to the lowercase hex HMAC-SHA256 of the timestamp, a dot, the ID, a dot and the exact body bytes. Preserve the ID and bytes on retries.</p>
            </details>
            {canManage && source.managed && !editing && !rotate && <button className="cta" onClick={() => setRotate(source.id)}>Rotate secret</button>}
            {rotate === source.id && <>
              <p>The current key will stop working immediately. Update your sender after rotating.</p>
              {error && <p role="alert">{error}</p>}
              <div className="source-buttons">
                <button className="primary" disabled={busy} onClick={() => void save()}>Replace secret</button>
                <button className="cta" disabled={busy} onClick={() => { setRotate(''); setError('') }}>Cancel</button>
              </div>
            </>}
          </article>
        ))}
      </div>
      {(next || pages.length > 1) && !rotate && !editing && <div className="source-buttons" role="group" aria-label="Source pages">
        <button className="cta" disabled={loading || pages.length === 1} onClick={() => setPages(pages.slice(0, -1))}>Previous</button>
        <span aria-live="polite">{loading ? 'Loading…' : 'Page ' + pages.length}</span>
        <button className="cta" disabled={loading || !next} onClick={() => setPages([...pages, next])}>Next</button>
      </div>}
    </section>
  )
}
