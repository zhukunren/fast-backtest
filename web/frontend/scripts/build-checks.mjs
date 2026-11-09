import assert from 'node:assert/strict'
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { test } from 'node:test'
import { buildFrontend, publishFrontendBuild } from './build.mjs'

async function fixture(t) {
  const root = await mkdtemp(path.join(os.tmpdir(), 'frontend-publish-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  return root
}

async function bundle(root, version, { missingCss = false } = {}) {
  await mkdir(path.join(root, 'assets'), { recursive: true })
  await mkdir(path.join(root, '.vite'), { recursive: true })
  await writeFile(path.join(root, `assets/entry-${version}.js`), `import('./page-${version}.js')`)
  await writeFile(path.join(root, `assets/page-${version}.js`), `export default '${version}'`)
  if (!missingCss) await writeFile(path.join(root, `assets/page-${version}.css`), 'body { color: blue }')
  await writeFile(path.join(root, 'index.html'), `<script src="assets/entry-${version}.js"></script>`)
  const manifest = {
    'index.html': { file: `assets/entry-${version}.js`, dynamicImports: ['page.vue'] },
    'page.vue': { file: `assets/page-${version}.js`, css: [`assets/page-${version}.css`] },
  }
  await writeFile(path.join(root, '.vite/manifest.json'), JSON.stringify(manifest))
}

test('switches the entry only with a complete release and keeps old lazy chunks available', async (t) => {
  const root = await fixture(t)
  const staging = path.join(root, 'staging')
  const dist = path.join(root, 'dist')
  await bundle(dist, 'old')
  await bundle(staging, 'new')
  await publishFrontendBuild(staging, dist)
  assert.match(await readFile(path.join(dist, '.vite/manifest.json'), 'utf8'), /entry-new/)
  for (const version of ['old', 'new']) {
    assert.match(await readFile(path.join(dist, `assets/page-${version}.js`), 'utf8'), new RegExp(version))
    assert.match(await readFile(path.join(dist, `assets/page-${version}.css`), 'utf8'), /color: blue/)
  }
})

test('missing lazy CSS refuses activation and leaves the current release intact', async (t) => {
  const root = await fixture(t)
  const staging = path.join(root, 'staging')
  const dist = path.join(root, 'dist')
  await bundle(dist, 'old')
  const active = await readFile(path.join(dist, '.vite/manifest.json'))
  await bundle(staging, 'new', { missingCss: true })
  await assert.rejects(publishFrontendBuild(staging, dist), /ENOENT/)
  assert.deepEqual(await readFile(path.join(dist, '.vite/manifest.json')), active)
  assert.match(await readFile(path.join(dist, 'assets/page-old.js'), 'utf8'), /old/)
})

test('rejects missing dependencies, escaping paths and changed immutable assets before activation', async (t) => {
  const root = await fixture(t)
  const staging = path.join(root, 'staging')
  const dist = path.join(root, 'dist')
  await bundle(dist, 'old')
  await bundle(staging, 'new')
  const active = await readFile(path.join(dist, '.vite/manifest.json'))
  const manifestFile = path.join(staging, '.vite/manifest.json')
  const manifest = JSON.parse(await readFile(manifestFile, 'utf8'))
  manifest['index.html'].dynamicImports.push('absent.vue')
  await writeFile(manifestFile, JSON.stringify(manifest))
  await assert.rejects(publishFrontendBuild(staging, dist), /dependency missing/)
  manifest['index.html'].dynamicImports.pop()
  manifest['page.vue'].assets = ['../outside.js']
  await writeFile(manifestFile, JSON.stringify(manifest))
  await assert.rejects(publishFrontendBuild(staging, dist), /escapes build directory/)
  await bundle(staging, 'old')
  await writeFile(path.join(staging, 'assets/page-old.js'), 'changed')
  await assert.rejects(publishFrontendBuild(staging, dist), /immutable frontend asset changed/)
  assert.deepEqual(await readFile(path.join(dist, '.vite/manifest.json')), active)
})

test('a failed Vite build does not delete the running release and cleans staging and lock', async (t) => {
  const root = await fixture(t)
  await bundle(path.join(root, 'dist'), 'old')
  await assert.rejects(
    buildFrontend({
      root,
      run: async (_command, args) => {
        if (args.includes('--outDir')) {
          await bundle(args[args.indexOf('--outDir') + 1], 'incomplete')
          throw new Error('simulated Vite failure')
        }
      },
    }),
    /simulated Vite failure/,
  )
  assert.match(await readFile(path.join(root, 'dist/.vite/manifest.json'), 'utf8'), /entry-old/)
  const { readdir } = await import('node:fs/promises')
  assert.deepEqual(await readdir(path.join(root, '.vite')), [])
})

test('concurrent builds cannot publish over one another', async (t) => {
  const root = await fixture(t)
  let entered
  let release
  const started = new Promise((resolve) => (entered = resolve))
  const gate = new Promise((resolve) => (release = resolve))
  const first = buildFrontend({
    root,
    run: async (_command, args) => {
      if (!args.includes('--outDir')) {
        entered()
        await gate
      } else await bundle(args[args.indexOf('--outDir') + 1], 'new')
    },
  })
  try {
    await started
    await assert.rejects(buildFrontend({ root }), /another frontend build/)
  } finally {
    release()
    await first
  }
})
