
export const hosted = import.meta.env.MODE === 'sandbox'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')

export function api(path: string, options: RequestInit = {}) {
  return fetch(API_BASE_URL + '/api' + path, {
    cache: 'no-store',
    signal: AbortSignal.timeout(15000),
    ...options,
  })
}
