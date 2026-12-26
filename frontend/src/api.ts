export const hosted = import.meta.env.MODE === 'sandbox'

// Development uses the Vite proxy. Only the public build can target a remote sandbox.
const apiOrigin = hosted && import.meta.env.PROD ? import.meta.env.VITE_API_BASE_URL : ''

export function api(path: string, options: RequestInit = {}) {
  return fetch((apiOrigin || '') + '/api' + path, {
    cache: 'no-store',
    signal: AbortSignal.timeout(15000),
    ...options,
  })
}
