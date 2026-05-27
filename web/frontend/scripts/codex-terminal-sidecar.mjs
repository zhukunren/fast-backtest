import http from 'node:http'
import process from 'node:process'
import { URL } from 'node:url'
import os from 'node:os'
import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import pty from 'node-pty'
import { WebSocketServer } from 'ws'

const host = process.env.CODEX_TERMINAL_SIDECAR_HOST || '127.0.0.1'
const port = Number(process.env.CODEX_TERMINAL_SIDECAR_PORT || 8765)
const maxArgv = 64
const maxArgLength = 8192
const webRoot = path.resolve(process.cwd(), '..')
const defaultSecretPath = path.join(webRoot, 'data', 'codex_terminal', 'terminal_secret.txt')
const secretPath = process.env.WEB_CODEX_TERMINAL_SECRET_FILE || defaultSecretPath
const defaultTranscriptDir = path.join(webRoot, 'data', 'codex_terminal', 'transcripts')
const transcriptDir = process.env.WEB_CODEX_TRANSCRIPT_DIR || defaultTranscriptDir
const sessions = new Map()

function nowIso() {
  return new Date().toISOString()
}

function base64UrlDecode(value) {
  const padded = `${value}${'='.repeat((4 - (value.length % 4)) % 4)}`
  return Buffer.from(padded, 'base64url')
}

function jsonStable(value) {
  if (Array.isArray(value)) {
    return `[${value.map(jsonStable).join(',')}]`
  }
  if (value && typeof value === 'object') {
    return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${jsonStable(value[key])}`).join(',')}}`
  }
  return JSON.stringify(value)
}

function sha256Text(value) {
  return crypto.createHash('sha256').update(value, 'utf8').digest('hex')
}

function readSecret() {
  if (process.env.WEB_CODEX_TERMINAL_SECRET) {
    return Buffer.from(process.env.WEB_CODEX_TERMINAL_SECRET, 'utf8')
  }
  return Buffer.from(fs.readFileSync(secretPath, 'utf8').trim(), 'utf8')
}

function verifyTerminalToken(token, launchPlan) {
  if (!token || typeof token !== 'string' || !token.includes('.')) {
    throw new Error('terminal_token_missing')
  }
  const [encoded, signature] = token.split('.', 2)
  const expected = crypto.createHmac('sha256', readSecret()).update(encoded).digest('hex')
  if (!crypto.timingSafeEqual(Buffer.from(signature), Buffer.from(expected))) {
    throw new Error('terminal_token_invalid')
  }
  const body = JSON.parse(base64UrlDecode(encoded).toString('utf8'))
  const now = Math.floor(Date.now() / 1000)
  if (Number(body.exp || 0) < now) {
    throw new Error('terminal_token_expired')
  }
  const actualHash = sha256Text(jsonStable({ argv: launchPlan.argv, cwd: launchPlan.cwd }))
  if (body.argv_hash !== actualHash) {
    throw new Error('terminal_launch_plan_mismatch')
  }
  if (body.session_id !== launchPlan.session_id) {
    throw new Error('terminal_session_mismatch')
  }
  return body
}

function transcriptPath(sessionId) {
  if (!/^[A-Za-z0-9_-]+$/.test(sessionId || '')) {
    throw new Error('invalid_session_id')
  }
  return path.join(transcriptDir, `${sessionId}.jsonl`)
}

function appendTranscript(sessionId, event) {
  try {
    fs.mkdirSync(transcriptDir, { recursive: true })
    fs.appendFileSync(
      transcriptPath(sessionId),
      `${JSON.stringify({ ts: nowIso(), ...event })}\n`,
      'utf8',
    )
  } catch {
    // Transcript writes are audit best-effort; PTY transport must continue.
  }
}

function sendJson(ws, payload) {
  if (ws.readyState === ws.OPEN) {
    ws.send(JSON.stringify(payload))
  }
}

function normalizeRows(value) {
  const rows = Number(value || 36)
  if (!Number.isFinite(rows)) return 36
  return Math.max(8, Math.min(200, Math.trunc(rows)))
}

function normalizeCols(value) {
  const cols = Number(value || 120)
  if (!Number.isFinite(cols)) return 120
  return Math.max(20, Math.min(300, Math.trunc(cols)))
}

function validateLaunchPlan(value) {
  if (!value || typeof value !== 'object') {
    throw new Error('launch_plan must be an object')
  }
  if (!Array.isArray(value.argv) || value.argv.length < 1 || value.argv.length > maxArgv) {
    throw new Error('launch_plan.argv is invalid')
  }
  const argv = value.argv.map(item => String(item || ''))
  if (argv.some(item => item.length < 1 || item.length > maxArgLength)) {
    throw new Error('launch_plan.argv contains invalid argument')
  }
  const cwd = String(value.cwd || process.cwd())
  return { argv, cwd }
}

function handleWs(ws) {
  let attachedSessionId = ''

  sendJson(ws, {
    type: 'ready',
    sidecar: {
      pid: process.pid,
      platform: process.platform,
      shell: os.platform() === 'win32' ? 'ConPTY' : 'pty',
    },
  })

  function attachToSession(sessionId) {
    const session = sessions.get(sessionId)
    if (!session) {
      throw new Error('sidecar_session_not_found')
    }
    session.clients.add(ws)
    attachedSessionId = sessionId
    sendJson(ws, { type: 'attached', session_id: sessionId, pid: session.pid, status: session.status })
  }

  function broadcast(session, payload) {
    for (const client of session.clients) {
      sendJson(client, payload)
    }
  }

  ws.on('message', raw => {
    let message
    try {
      message = JSON.parse(String(raw))
    } catch {
      sendJson(ws, { type: 'error', message: 'invalid_json' })
      return
    }

    if (message.type === 'start') {
      try {
        const { argv, cwd } = validateLaunchPlan(message.launch_plan)
        const tokenBody = verifyTerminalToken(message.terminal_token, { ...message.launch_plan, argv, cwd })
        const sessionId = String(tokenBody.session_id || message.launch_plan.session_id || '')
        if (sessions.has(sessionId)) {
          attachToSession(sessionId)
          return
        }
        const command = argv[0]
        const args = argv.slice(1)
        const term = pty.spawn(command, args, {
          name: 'xterm-256color',
          cols: normalizeCols(message.cols),
          rows: normalizeRows(message.rows),
          cwd,
          env: {
            ...process.env,
            TERM: 'xterm-256color',
            COLORTERM: 'truecolor',
          },
        })
        const session = {
          sessionId,
          term,
          pid: term.pid,
          status: 'running',
          clients: new Set([ws]),
        }
        sessions.set(sessionId, session)
        attachedSessionId = sessionId
        appendTranscript(sessionId, { type: 'started', pid: term.pid, cwd, argv })
        sendJson(ws, { type: 'started', session_id: sessionId, pid: term.pid })
        term.onData(data => {
          appendTranscript(sessionId, { type: 'output', data })
          broadcast(session, { type: 'output', data })
        })
        term.onExit(event => {
          session.status = 'exited'
          appendTranscript(sessionId, {
            type: 'exit',
            exitCode: event.exitCode,
            signal: event.signal,
          })
          broadcast(session, {
            type: 'exit',
            session_id: sessionId,
            exitCode: event.exitCode,
            signal: event.signal,
          })
          sessions.delete(sessionId)
        })
      } catch (error) {
        sendJson(ws, { type: 'error', message: error instanceof Error ? error.message : String(error) })
      }
      return
    }

    if (message.type === 'attach') {
      try {
        const { argv, cwd } = validateLaunchPlan(message.launch_plan)
        const tokenBody = verifyTerminalToken(message.terminal_token, { ...message.launch_plan, argv, cwd })
        attachToSession(String(tokenBody.session_id || message.launch_plan.session_id || ''))
      } catch (error) {
        sendJson(ws, { type: 'error', message: error instanceof Error ? error.message : String(error) })
      }
      return
    }

    if (message.type === 'input') {
      const session = attachedSessionId ? sessions.get(attachedSessionId) : null
      if (session && typeof message.data === 'string') {
        appendTranscript(attachedSessionId, { type: 'input', size: message.data.length })
        session.term.write(message.data)
      }
      return
    }

    if (message.type === 'resize') {
      const session = attachedSessionId ? sessions.get(attachedSessionId) : null
      if (session) {
        const cols = normalizeCols(message.cols)
        const rows = normalizeRows(message.rows)
        appendTranscript(attachedSessionId, { type: 'resize', cols, rows })
        session.term.resize(cols, rows)
      }
      return
    }

    if (message.type === 'kill') {
      const session = attachedSessionId ? sessions.get(attachedSessionId) : null
      if (session) {
        appendTranscript(attachedSessionId, { type: 'kill' })
        session.term.kill()
      }
    }
  })

  ws.on('close', () => {
    if (attachedSessionId && sessions.has(attachedSessionId)) {
      sessions.get(attachedSessionId).clients.delete(ws)
    }
  })
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url || '/', `http://${host}:${port}`)
  if (url.pathname === '/health') {
    const body = JSON.stringify({
      ok: true,
      pid: process.pid,
      transport: 'node-pty',
      websocket_path: '/terminal',
      auth: 'hmac-token',
      active_sessions: sessions.size,
    })
    res.writeHead(200, {
      'Content-Type': 'application/json; charset=utf-8',
      'Content-Length': Buffer.byteLength(body),
    })
    res.end(body)
    return
  }
  if (url.pathname === '/sessions') {
    const active = [...sessions.values()].map(session => ({
      session_id: session.sessionId,
      pid: session.pid,
      status: session.status,
      client_count: session.clients.size,
    }))
    const body = JSON.stringify({ ok: true, sessions: active })
    res.writeHead(200, {
      'Content-Type': 'application/json; charset=utf-8',
      'Content-Length': Buffer.byteLength(body),
    })
    res.end(body)
    return
  }
  res.writeHead(404)
  res.end('not found')
})

const wss = new WebSocketServer({ server, path: '/terminal' })
wss.on('connection', handleWs)

server.listen(port, host, () => {
  process.stdout.write(`codex terminal sidecar listening on ws://${host}:${port}/terminal\n`)
})
