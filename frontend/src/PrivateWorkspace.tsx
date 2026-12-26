import { Skeleton } from './Skeleton'
import { ClerkProvider, SignInButton, SignUpButton, UserButton, useAuth } from '@clerk/react'
import { useEffect, useState, type ReactNode } from 'react'
import { api, bindSession } from './api'
import { Appearance, Brand } from './Site'
import { Workspace, type Role } from './Workspace'
import './private.css'

function Entry({ children, account }: { children: ReactNode; account?: ReactNode }) {
  return <div className="local">
    <header className="bar"><Brand /><Appearance />{account}</header>
    <main className="private-entry">
      {children}
      <a className="jump" href="#sandbox">Try the public sandbox →</a>
    </main>
  </div>
}

function Session({ page }: { page: string }) {
  const { isLoaded, isSignedIn, userId, sessionId, getToken } = useAuth()
  // A hash-only redirect leaves Clerk waiting for navigation in this SPA.
  const destination = '/?signed-in=1' + location.hash
  useEffect(() => {
    if (isSignedIn && location.search === '?signed-in=1')
      history.replaceState(history.state, '', '/' + location.hash)
  }, [isSignedIn])
  const [attempt, retry] = useState(0)
  const [check, setCheck] = useState<{ id: string; state: Role | 'waiting' | 'error' }>()

  useEffect(() => {
    if (!isSignedIn || !sessionId) return
    const controller = new AbortController()
    const { signal } = controller
    const clear = bindSession(() => getToken())
    setCheck(undefined)
    async function verify() {
      try {
        const result = await api('/v1/me', { signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]) })
        if (!result.ok) throw new Error()
        const data = await result.json()
        if (data.user_id !== userId || typeof data.project_access !== 'boolean') throw new Error()
        if (data.project_access && !['owner', 'operator', 'viewer'].includes(data.role)) throw new Error()
        if (!signal.aborted) setCheck({ id: sessionId!, state: data.project_access ? data.role : 'waiting' })
      } catch {
        if (!signal.aborted) setCheck({ id: sessionId!, state: 'error' })
      }
    }
    void verify()
    return () => { controller.abort(); clear() }
  }, [isSignedIn, sessionId, userId, getToken, attempt])

  const status = check?.id === sessionId ? check?.state : undefined
  useEffect(() => {
    if (!status || status === 'waiting' || status === 'error') return
    const invalidate = () => setCheck({ id: sessionId!, state: 'error' })
    window.addEventListener('pb:session-check', invalidate)
    return () => window.removeEventListener('pb:session-check', invalidate)
  }, [sessionId, status])

  if (!isSignedIn) return <Entry>
    <section className="private-notice">
      <h1>Sign in to your workspace</h1>
      <p>Review deliveries, investigate failures and manage your webhook sources.</p>
      <SignInButton mode="modal" forceRedirectUrl={destination} signUpForceRedirectUrl={destination}>
        <button className="cta solid" disabled={!isLoaded}>Sign in →</button>
      </SignInButton>
      <SignUpButton mode="modal" forceRedirectUrl={destination} signInForceRedirectUrl={destination}>
        <button className="cta" disabled={!isLoaded}>Create account</button>
      </SignUpButton>
    </section>
  </Entry>
  if (!isLoaded || !status) return <Entry><Skeleton label="Checking your session" compact /></Entry>
  if (status !== 'waiting' && status !== 'error')
    return <Workspace key={sessionId} page={page} account={<UserButton />} role={status} />
  const waiting = status === 'waiting'
  return <Entry account={<UserButton />}>
    <section className="private-notice" aria-live="polite">
      <h1>{waiting ? 'Workspace access pending' : 'Unable to verify your session'}</h1>
      <p>{waiting ? 'You’re signed in. Ask the project owner to grant access to your Clerk user ID.'
        : 'Check your connection and try again, or sign out using the account menu.'}</p>
      {waiting && <code>{userId}</code>}
      <button className="cta solid" onClick={() => retry(value => value + 1)}>
        {waiting ? 'Check access' : 'Try again'}
      </button>
    </section>
  </Entry>
}

export default function PrivateWorkspace({ page }: { page: string }) {
  const key = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY
  if (!key) return <Entry><p role="alert">Workspace sign-in is not configured.</p></Entry>
  return <ClerkProvider publishableKey={key} afterSignOutUrl="/"
    appearance={{ variables: { colorPrimary: 'var(--accent)', colorPrimaryForeground: 'var(--accent-foreground)',
      colorBackground: 'var(--surface)', colorForeground: 'var(--foreground)',
      colorMutedForeground: 'var(--muted)', colorInput: 'var(--surface-raised)',
      colorInputForeground: 'var(--foreground)', fontFamily: 'inherit' } }}>
    <Session page={page} />
  </ClerkProvider>
}
