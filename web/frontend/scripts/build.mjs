import { spawn } from 'node:child_process'
import { mkdir, mkdtemp, readFile, readdir, rename, rm, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const manifestName = '.vite/manifest.json'

function assetPath(root, relative) {
  if (typeof relative !== 'string' || !relative || relative.includes('\\') || path.isAbsolute(relative)) {
    throw new Error(`invalid frontend asset path: ${relative}`)
  }
  const resolved = path.resolve(root, relative)
  if (!resolved.startsWith(`${path.resolve(root)}${path.sep}`) || relative.split('/').includes('..')) {
    throw new Error(`frontend asset escapes build directory: ${relative}`)
  }
  return resolved
}

async function readOptional(filename) {
  try {
    return await readFile(filename)
  } catch (error) {
    if (error.code === 'ENOENT') return null
    throw error
  }
}

async function buildFiles(root, relative = '') {
  const entries = await readdir(path.join(root, relative), { withFileTypes: true })
  entries.sort((a, b) => {
    const left = a.name.toLowerCase()
    const right = b.name.toLowerCase()
    return left < right ? -1 : left > right ? 1 : a.name < b.name ? -1 : 1
  })
  const files = []
  for (const entry of entries) {
    const name = relative ? `${relative}/${entry.name}` : entry.name
    if (entry.isDirectory()) files.push(...(await buildFiles(root, name)))
    else if (entry.isFile()) files.push(name)
    else throw new Error(`unsupported frontend build file: ${name}`)
  }
  return files
}

async function atomicWrite(filename, content) {
  await mkdir(path.dirname(filename), { recursive: true })
  const temporary = `${filename}.${process.pid}.tmp`
  try {
    await writeFile(temporary, content, { flag: 'wx', mode: 0o644 })
    await rename(temporary, filename)
  } finally {
    await rm(temporary, { force: true })
  }
}

export async function publishFrontendBuild(stagingRoot, distRoot) {
  const manifestBytes = await readFile(path.join(stagingRoot, manifestName))
  const manifest = JSON.parse(manifestBytes)
  if (!manifest || typeof manifest !== 'object' || Array.isArray(manifest) || !manifest['index.html']?.file) {
    throw new Error('frontend build has no entry manifest')
  }
  for (const entry of Object.values(manifest)) {
    if (!entry || typeof entry !== 'object' || !entry.file) throw new Error('invalid frontend manifest entry')
    for (const field of ['css', 'assets', 'imports', 'dynamicImports']) {
      if (entry[field] !== undefined && !Array.isArray(entry[field])) {
        throw new Error(`invalid frontend manifest ${field}`)
      }
    }
    for (const reference of [...(entry.imports || []), ...(entry.dynamicImports || [])]) {
      if (!Object.hasOwn(manifest, reference)) throw new Error(`frontend manifest dependency missing: ${reference}`)
    }
    for (const relative of [entry.file, ...(entry.css || []), ...(entry.assets || [])]) {
      await readFile(assetPath(stagingRoot, relative))
    }
  }
  const files = new Map()
  for (const relative of await buildFiles(stagingRoot)) {
    if (relative === manifestName || relative === 'index.html') continue
    const content = await readFile(assetPath(stagingRoot, relative))
    if (relative.startsWith('assets/')) {
      const existing = await readOptional(assetPath(distRoot, relative))
      if (existing && !existing.equals(content)) throw new Error(`immutable frontend asset changed: ${relative}`)
    }
    files.set(relative, content)
  }
  const html = await readFile(path.join(stagingRoot, 'index.html'))
  // Keep old content-hashed assets for tabs opened before this release. The
  // active manifest is the commit point and changes only after every file exists.
  for (const [relative, content] of files) {
    const filename = assetPath(distRoot, relative)
    const existing = await readOptional(filename)
    if (!existing?.equals(content)) await atomicWrite(filename, content)
  }
  await atomicWrite(path.join(distRoot, 'index.html'), html)
  await atomicWrite(path.join(distRoot, manifestName), manifestBytes)
  return { entry: manifest['index.html'].file, files: files.size }
}

function runCommand(command, args, cwd) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { cwd, stdio: 'inherit' })
    child.once('error', reject)
    child.once('exit', (code, signal) => {
      if (code === 0) resolve()
      else reject(new Error(`frontend build command failed (${signal || code})`))
    })
  })
}

export async function buildFrontend({ root = frontendRoot, run = runCommand } = {}) {
  const workRoot = path.join(root, '.vite')
  await mkdir(workRoot, { recursive: true })
  const lock = path.join(workRoot, 'build.lock')
  try {
    await mkdir(lock)
  } catch (error) {
    if (error.code === 'EEXIST') throw new Error('another frontend build owns .vite/build.lock')
    throw error
  }
  let stagingRoot
  try {
    await writeFile(path.join(lock, 'owner.json'), JSON.stringify({ pid: process.pid }))
    stagingRoot = await mkdtemp(path.join(workRoot, 'build-'))
    await run(process.execPath, [path.join(root, 'node_modules/vue-tsc/bin/vue-tsc.js'), '-b'], root)
    await run(
      process.execPath,
      [path.join(root, 'node_modules/vite/bin/vite.js'), 'build', '--outDir', stagingRoot, '--emptyOutDir'],
      root,
    )
    const result = await publishFrontendBuild(stagingRoot, path.join(root, 'dist'))
    console.log(`frontend published: ${result.entry}; ${result.files} files; previous assets retained`)
    return result
  } finally {
    if (stagingRoot) await rm(stagingRoot, { recursive: true, force: true })
    await rm(lock, { recursive: true, force: true })
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await buildFrontend()
}
