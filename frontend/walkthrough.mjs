import { copyFile, mkdir, readFile, writeFile } from 'node:fs/promises'

const target = 'dist/walkthrough'
await mkdir(target, { recursive: true })
for (const asset of ['app.js', 'theme.js', 'style.css', 'theme.css', 'manrope.woff2',
  'plex.woff2', 'manrope-LICENSE.txt', 'plex-LICENSE.txt']) {
  await copyFile('../design/' + asset, target + '/' + asset)
}
const html = await readFile('../design/index.html', 'utf8')
await writeFile(target + '/index.html', html.replace('href="#overview"', 'href="/#sandbox" title="Open sandbox"'))
