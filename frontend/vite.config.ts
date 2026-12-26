import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

function apiOrigin(value: string) {
  const url = new URL(value)
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
  if (
    !(url.protocol === 'https:' || (local && url.protocol === 'http:')) ||
    url.username || url.password || url.search || url.hash || url.pathname !== '/' ||
    url.hostname.includes('*')
  ) {
    throw new Error('VITE_API_BASE_URL must be an HTTPS origin without credentials or /api')
  }
  return url.origin
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), ['PULSEBRIDGE_', 'VITE_API_BASE_URL', 'VITE_CLERK_PUBLISHABLE_KEY'])
  const clerkKey = mode === 'sandbox' ? '' : env.VITE_CLERK_PUBLISHABLE_KEY?.trim() || ''
  if (clerkKey && !/^pk_(test|live)_[A-Za-z0-9_-]+={0,2}$/.test(clerkKey))
    throw new Error('Use only a Clerk publishable key in the frontend')
  const remote = mode === 'sandbox' ? env.VITE_API_BASE_URL?.trim() : ''
  const sandboxOrigin = remote ? apiOrigin(remote) : ''
  const defaultOrigin = 'https://pulsebridge-4n9x.onrender.com'
  const publicOrigin = new URL(env.PULSEBRIDGE_PUBLIC_URL || defaultOrigin).origin
  const localProxy = sandboxOrigin ? {
    '/api': { target: sandboxOrigin, changeOrigin: true },
  } : {
    '/api': {
      target: env.PULSEBRIDGE_API_TARGET || 'http://127.0.0.1:8000',
      rewrite: (path: string) => path.replace(/^\/api(?=\/|$)/, ''),
    },
  }

  return {
    // Avoid automatically publishing arbitrary VITE_* variables.
    envPrefix: [],
    // Hosted CSP allows same-origin fonts, but not inline data URLs.
    build: { assetsInlineLimit: (file: string) => file.endsWith('.woff2') ? false : undefined },
    define: {
      'import.meta.env.VITE_CLERK_PUBLISHABLE_KEY': JSON.stringify(clerkKey),
      'import.meta.env.VITE_API_BASE_URL': JSON.stringify(sandboxOrigin),
      'import.meta.env.API_DOCS_URL': JSON.stringify(
        new URL('/docs', env.PULSEBRIDGE_API_TARGET || 'http://127.0.0.1:8000').href,
      ),
    },
    plugins: [
      react(),
      {
        name: 'pulsebridge-link-preview',
        transformIndexHtml(html) {
          return html.replaceAll(defaultOrigin, publicOrigin)
        },
        generateBundle() {
          this.emitFile({
            type: 'asset',
            fileName: 'preview.png',
            source: readFileSync(new URL('../design/preview.png', import.meta.url)),
          })
        },
      },
    ],
    server: {
      host: '127.0.0.1',
      fs: {
        allow: [
          process.cwd(),
          fileURLToPath(new URL('../design/manrope.woff2', import.meta.url)),
          fileURLToPath(new URL('../design/zero.woff2', import.meta.url)),
          fileURLToPath(new URL('../design/plex.woff2', import.meta.url)),
        ],
      },
      port: 5173,
      strictPort: true,
      proxy: mode === 'sandbox' && !sandboxOrigin ? undefined : localProxy,
    },
    // A sandbox preview with no external origin must never use the private proxy.
    preview: { proxy: mode === 'sandbox' ? undefined : localProxy },
  }
})
