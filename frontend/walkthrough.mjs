import { loadEnv } from 'vite'
import { copyFile, mkdir, readFile, writeFile } from 'node:fs/promises'

const target = 'dist/walkthrough'
await mkdir(target, { recursive: true })
for (const asset of ['app.js', 'theme.js', 'style.css', 'theme.css', 'manrope.woff2',
  'plex.woff2', 'zero.woff2', 'manrope-LICENSE.txt', 'plex-LICENSE.txt']) {
  await copyFile('../design/' + asset, target + '/' + asset)
}
const html = await readFile('../design/index.html', 'utf8')
const env = loadEnv('sandbox', process.cwd(), 'PULSEBRIDGE_')
const defaultOrigin = 'https://pulsebridge-4n9x.onrender.com'
const origin = new URL(env.PULSEBRIDGE_PUBLIC_URL || defaultOrigin).origin
await writeFile(target + '/index.html', html
  .replaceAll(defaultOrigin, origin)
  .replace('property="og:url" content="' + origin + '/"', 'property="og:url" content="' + origin + '/walkthrough/"')
  .replace('href="#overview"', 'href="/#sandbox" title="Open sandbox"'))
