import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'PULSEBRIDGE_')
  const localProxy = {
    '/api': {
      target: env.PULSEBRIDGE_API_TARGET || 'http://127.0.0.1:8000',
      rewrite: (path: string) => path.replace(/^\/api(?=\/|$)/, ''),
    },
  }

  return {
    define: {
      'import.meta.env.API_DOCS_URL': JSON.stringify(
        new URL('/docs', env.PULSEBRIDGE_API_TARGET || 'http://127.0.0.1:8000').href,
      ),
    },
    plugins: [react()],
    server: {
      host: '127.0.0.1',
      fs: {
        allow: [
          process.cwd(),
          fileURLToPath(new URL('../design/manrope.woff2', import.meta.url)),
          fileURLToPath(new URL('../design/plex.woff2', import.meta.url)),
        ],
      },
      port: 5173,
      strictPort: true,
      proxy: localProxy,
    },
    preview: { proxy: localProxy },
  }
})
