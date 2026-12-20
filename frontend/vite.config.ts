import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import type { Plugin } from 'vite'

// Only publish the standalone demo assets. Keep the roadmap and captures out of dist.
function demoAssets(): Plugin {
  const types: Record<string, string> = {
    html: 'text/html',
    css: 'text/css',
    js: 'text/javascript',
    woff2: 'font/woff2',
    txt: 'text/plain',
  }
  const files = [
    'index.html',
    'style.css',
    'app.js',
    'theme.css',
    'theme.js',
    'manrope.woff2',
    'plex.woff2',
    'manrope-LICENSE.txt',
    'plex-LICENSE.txt',
  ]
  const read = (name: string) =>
    readFileSync(fileURLToPath(new URL('../design/' + name, import.meta.url)))
  return {
    name: 'pulsebridge-demo',
    configureServer(server) {
      server.middlewares.use('/demo', (req, res, next) => {
        const name = req.url?.slice(1).split('?')[0] || 'index.html'
        if (!files.includes(name)) return next()
        res.setHeader('Content-Type', types[name.split('.').pop()!])
        res.end(read(name))
      })
    },
    generateBundle() {
      for (const name of files)
        this.emitFile({
          type: 'asset',
          fileName: 'demo/' + name,
          source: read(name),
        })
    },
  }
}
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
    plugins: [react(), demoAssets()],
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
