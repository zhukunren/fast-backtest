;(() => {
  const root = document.getElementById('capital-comparison')
  const buttons = [...root.querySelectorAll('[data-capital-mode]')]
  const panels = [...root.querySelectorAll('[data-capital-panel]')]
  const engines = buttons.map((button) => button.dataset.capitalMode)
  const controllers = window.capitalAnimations
  const themeVariables = new Set([
    '--ui-font-sans',
    '--ui-surface',
    '--ui-surface-subtle',
    '--ui-surface-hover',
    '--ui-text',
    '--ui-text-muted',
    '--ui-border',
    '--ui-primary',
    '--ui-primary-hover',
    '--ui-primary-soft',
    '--ui-primary-border',
    '--ui-on-primary',
    '--ui-accent',
    '--ui-danger',
    '--ui-focus-outline',
  ])
  let engine = 'slot_broker'

  function send(message) {
    if (window.parent !== window) window.parent.postMessage(message, '*')
  }

  function select(next, notify = true) {
    if (!engines.includes(next)) return
    if (engine !== next) controllers[engine].pause()
    engine = next
    root.dataset.engine = engine
    buttons.forEach((button) => {
      button.setAttribute('aria-pressed', String(button.dataset.capitalMode === engine))
    })
    panels.forEach((panel) => {
      panel.hidden = panel.dataset.capitalPanel !== engine
      if (panel.hidden) panel.querySelector('details').open = false
    })
    if (notify) send({ type: 'portfolio-rules:selection', engine })
  }

  function configureTheme(message) {
    if (message.theme === 'light' || message.theme === 'dark') {
      document.documentElement.dataset.theme = message.theme
      // Clear earlier inherited colors before using the new theme's defaults.
      themeVariables.forEach((name) => document.documentElement.style.removeProperty(name))
    }
    if (message.variables && typeof message.variables === 'object' && !Array.isArray(message.variables)) {
      for (const [name, value] of Object.entries(message.variables)) {
        if (!themeVariables.has(name) || typeof value !== 'string' || value.length > 200) continue
        if (/url\s*\(|@import/i.test(value)) continue
        const property = name === '--ui-font-sans' ? 'font-family' : 'color'
        if (CSS.supports(property, value)) document.documentElement.style.setProperty(name, value)
      }
    }
  }

  buttons.forEach((button) => {
    button.addEventListener('click', () => select(button.dataset.capitalMode))
  })
  panels.forEach((panel) => {
    const mode = panel.dataset.capitalPanel
    const details = panel.querySelector('details')
    const sellSignals = panel.querySelector('.demo-sell-signals')
    if (sellSignals) panel.querySelector('.demo-notes').appendChild(sellSignals)
    details.addEventListener('toggle', () => {
      if (details.open) controllers[mode].pause()
    })
    panel.querySelectorAll('[data-jump]').forEach((button) => {
      button.addEventListener('click', () => {
        details.open = false
        controllers[mode].restore({ step: Number(button.dataset.jump) })
      })
    })
    panel.querySelector('.btn-primary').addEventListener('click', () => {
      details.open = false
    })
    const action = panel.querySelector('.capital-event')
    const detail = panel.querySelector('.demo-detail')
    const condense = () => {
      detail.hidden = action.textContent.trim() === detail.textContent.trim()
    }
    new MutationObserver(condense).observe(panel.querySelector('.demo-explanation'), {
      childList: true,
      subtree: true,
      characterData: true,
    })
    condense()
  })

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return
    const details = root.querySelector('details[open]')
    if (details) {
      event.preventDefault()
      event.stopPropagation()
      details.open = false
      details.querySelector('summary').focus()
    } else send({ type: 'portfolio-rules:close' })
  })

  window.addEventListener('message', (event) => {
    if (event.source !== window.parent) return
    const message = event.data
    if (!message || typeof message !== 'object' || message.type !== 'portfolio-rules:configure') return
    configureTheme(message)
    if (engines.includes(message.engine)) select(message.engine, false)
  })

  // Only the current demonstration runs; it never writes production settings.
  window.addEventListener('pagehide', () => engines.forEach((key) => controllers[key].pause()))
  select(engine, false)
  send({ type: 'portfolio-rules:ready' })
})()
