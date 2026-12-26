export const hosted = import.meta.env.MODE === 'sandbox'

// Development uses the Vite proxy. Only the public build can target a remote sandbox.
const apiOrigin = hosted && import.meta.env.PROD ? import.meta.env.VITE_API_BASE_URL : ''
export const sandboxCookie = location.protocol === 'https:' && (!apiOrigin || apiOrigin === location.origin)

type TokenSource = () => Promise<string | null>
let session: TokenSource | undefined

export function bindSession(source: TokenSource) {
  session = source
  return () => { if (session === source) session = undefined }
}

export async function api(path: string, options: RequestInit = {}) {
  const headers = new Headers(options.headers)
  const useCookie = sandboxCookie && path.startsWith('/sandbox/runs')
  if (useCookie) {
    headers.delete('X-PB-Sandbox-Session')
    headers.set('X-PB-Sandbox-Mode', 'cookie')
  }
  const source = !hosted && path.startsWith('/v1/') ? session : undefined
  if (source) {
    const token = await source()
    if (!token || session !== source) throw new Error('Session unavailable')
    headers.set('Authorization', 'Bearer ' + token)
  }
  const result = await fetch((apiOrigin || '') + '/api' + path, {
    cache: 'no-store',
    ...options,
    signal: options.signal
      ? AbortSignal.any([options.signal, AbortSignal.timeout(15000)])
      : AbortSignal.timeout(15000),
    credentials: useCookie ? 'same-origin' : 'omit',
    headers,
    redirect: 'error',
  })
  if (source && source === session && (result.status === 401 || result.status === 403)) {
    window.dispatchEvent(new Event('pb:session-check'))
  }
  return result
}
