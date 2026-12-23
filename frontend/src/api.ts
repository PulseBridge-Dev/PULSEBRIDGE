export const hosted = import.meta.env.MODE === 'sandbox'

// Vite forwards /api to PULSEBRIDGE_API_TARGET on the development server.
export function api(path: string, options: RequestInit = {}) {
  return fetch('/api' + path, {
    cache: 'no-store',
    signal: AbortSignal.timeout(15000),
    ...options,
  })
}
