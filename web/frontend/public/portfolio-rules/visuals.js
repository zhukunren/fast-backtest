;(() => {
  const ns = 'http://www.w3.org/2000/svg'
  const node = (parent, tag, attrs = {}, value) => {
    const element = document.createElementNS(ns, tag)
    for (const [name, item] of Object.entries(attrs)) element.setAttribute(name, String(item))
    if (value !== undefined) element.textContent = value
    parent.appendChild(element)
    return element
  }
  const text = (parent, x, y, value, kind = '', anchor = 'start') =>
    node(parent, 'text', { x, y, class: kind, 'text-anchor': anchor }, value)
  const rect = (parent, x, y, width, height, className, attrs = {}) =>
    node(parent, 'rect', { x, y, width, height, class: className, ...attrs })
  const money = (value) => (Math.abs(value) < 0.000001 ? '0' : Number(value.toFixed(2)).toString())
  const clamp = (value) => Math.max(0, Math.min(1, value))
  const smooth = (value) => value * value * (3 - 2 * value)
  // The signal arrives first; only then does the fill change the assets.
  const execution = (fraction) => smooth(clamp((fraction - 0.34) / 0.54))

  function arrows(svg, prefix, kinds) {
    const defs = node(svg, 'defs')
    for (const kind of kinds) {
      const marker = node(defs, 'marker', {
        id: `${prefix}-${kind}-arrow`,
        markerWidth: 6,
        markerHeight: 6,
        refX: 5,
        refY: 3,
        orient: 'auto',
        markerUnits: 'strokeWidth',
      })
      node(marker, 'path', { d: 'M0,0 L6,3 L0,6 Z', class: `trade-arrow ${kind}` })
    }
  }

  function layout(svg, grouped = false) {
    const width = Math.max(280, Math.floor(svg.clientWidth))
    const columns = width < 620 ? 2 : 4
    const gap = 16
    const gutter = grouped ? 0 : 24
    const cardWidth = (width - gutter - gap * (columns - 1)) / columns
    const rows = 4 / columns
    const available = Math.max(140, svg.clientHeight)
    const groupHeader = grouped ? 24 : 0
    const poolHeight = grouped ? 0 : 94
    const rowGap = grouped ? 30 : 26
    const cardHeight = Math.max(120, Math.min(180, (available - poolHeight - rowGap * rows - groupHeader) / rows))
    const cards = Array.from({ length: 4 }, (_, i) => ({
      x: (i % columns) * (cardWidth + gap),
      y: groupHeader + Math.floor(i / columns) * (cardHeight + rowGap),
      w: cardWidth,
      h: cardHeight,
    }))
    const bottom = cards.at(-1).y + cardHeight
    const pool = { x: 0, y: bottom + 30, w: width - gutter, h: 84 }
    const barHeight = 14
    const scale = (cardWidth - 24) / 50
    return { width, height: grouped ? bottom + 4 : pool.y + pool.h, cards, pool, columns, scale, barHeight }
  }

  function begin(svg, geometry, titleId, descId, title, description) {
    svg.setAttribute('viewBox', `-3 -3 ${geometry.width + 6} ${geometry.height + 6}`)
    svg.replaceChildren()
    node(svg, 'title', { id: titleId }, title)
    node(svg, 'desc', { id: descId }, description)
    arrows(svg, svg.id, ['buy', 'sell'])
  }

  function badge(parent, right, y, label, kind = '') {
    const width = label.length * 12 + 14
    rect(parent, right - width, y - 14, width, 21, `asset-badge ${kind}`, { rx: 5 })
    text(parent, right - 7, y, label, `small badge-text ${kind}`, 'end')
  }

  function card(svg, g, index, options) {
    const { x, y, w, h } = g.cards[index]
    const { data, name, value, status, kind = '', target, targetLabel, pending, delta } = options
    const group = node(svg, 'g', data)
    node(group, 'title', {}, options.description || `${name} · ${money(value)} 万`)
    rect(group, x, y, w, h, `asset-card ${kind}`, { rx: 8 })
    if (options.slot) text(group, x + 12, y + 23, `槽位 ${index + 1}`, 'small muted')
    else text(group, x + 12, y + 23, name, 'asset-name')
    if (status) badge(group, x + w - 10, y + 23, status, kind)
    const nameY = y + 48
    if (options.slot) text(group, x + 12, nameY, name, 'asset-name')
    else text(group, x + 12, nameY, targetLabel, 'small muted')
    const barY = y + h - 38
    const amountY = barY - 12
    text(group, x + 12, amountY, `${money(value)} 万`, 'asset-value')
    if (delta && w >= 180) text(group, x + w - 12, amountY, delta, 'small', 'end')
    const barWidth = value * g.scale
    rect(group, x + 12, barY, w - 24, g.barHeight, 'asset-track', { rx: 2 })
    rect(group, x + 12, barY, barWidth, g.barHeight, options.cash ? 'cash-fill' : 'stock-fill', {
      'data-asset-rect': 'true',
      'data-asset-area': barWidth * g.barHeight,
    })
    if (options.stockFraction !== undefined) {
      rect(group, x + 12, barY, barWidth, g.barHeight, 'cash-fill', { rx: 2 })
      rect(group, x + 12, barY, barWidth * options.stockFraction, g.barHeight, 'stock-fill', {
        'data-stock-progress': options.stockFraction,
      })
    }
    if (target !== undefined) {
      const targetX = x + 12 + target * g.scale
      node(group, 'line', {
        x1: targetX,
        x2: targetX,
        y1: barY - 5,
        y2: barY + g.barHeight + 5,
        class: 'target-line',
        'data-target-line': target,
      })
    }
    if (pending) {
      rect(group, x + 9, y + h - 20, w - 18, 16, 'pending-plan', { rx: 4 })
      text(group, x + w / 2, y + h - 10, `待买 ${pending}`, 'small', 'middle')
    } else {
      const caption = delta && w < 180 ? `${delta} 万 · ${status}` : options.caption || ''
      text(group, x + 12, y + h - 9, caption, 'small muted')
    }
    return { group, x: x + w / 2, y: y + h, box: g.cards[index] }
  }

  function cash(svg, g, amount, options = {}) {
    const { x, y, w, h } = g.pool
    const group = node(svg, 'g', options.data || {})
    const barWidth = amount * g.scale
    const base = y + h - 10
    rect(group, x, y, w, h, `cash-pool ${options.kind || ''}`, { rx: 8 })
    text(group, x + 12, y + 25, '共享现金', 'asset-name')
    text(group, x + w - 12, y + 25, `${money(amount)} 万`, 'asset-value', 'end')
    const height = g.barHeight
    // Stocks and cash use exactly the same amount-to-area scale.
    rect(group, x + 12, base - height, 100 * g.scale, height, 'asset-track', { rx: 2 })
    rect(group, x + 12, base - height, barWidth, height, 'cash-fill', {
      'data-asset-rect': 'true',
      'data-asset-area': barWidth * height,
    })
    if (options.target !== undefined) {
      text(group, x + 12, y + 46, `目标 ${money(options.target)}%`, 'small muted')
      node(group, 'line', {
        x1: x + 12 + options.target * g.scale,
        x2: x + 12 + options.target * g.scale,
        y1: base - height - 5,
        y2: base + 5,
        class: 'target-line',
        'data-target-line': options.target,
      })
    } else text(group, x + 12, y + 46, options.caption || '所有股票共用', 'small muted')
    if (options.delta) text(group, x + w - 12, y + 46, options.delta, 'small', 'end')
    return { x: x + w, y: y + h / 2 }
  }

  function flow(svg, points, fraction, kind, attrs = {}) {
    const group = node(svg, 'g', { 'data-flow': kind, ...attrs })
    node(group, 'path', {
      d: points.map((p, i) => `${i ? 'L' : 'M'}${p.x},${p.y}`).join(' '),
      class: `funds-path flow-${kind}`,
      'marker-end': `url(#${svg.id}-${kind}-arrow)`,
      'data-motion-path': kind,
    })
    node(group, 'circle', { cx: points[0].x, cy: points[0].y, r: 3, class: `flow-${kind}` })
    if (fraction === null) return
    const distances = points.slice(1).map((point, i) => Math.hypot(point.x - points[i].x, point.y - points[i].y))
    let distance = fraction * distances.reduce((sum, value) => sum + value, 0)
    for (let i = 0; i < distances.length; i++) {
      if (distance <= distances[i] || i === distances.length - 1) {
        const t = distances[i] ? Math.min(1, distance / distances[i]) : 1
        const x = points[i].x + (points[i + 1].x - points[i].x) * t,
          y = points[i].y + (points[i + 1].y - points[i].y) * t
        const token = node(group, 'g', { 'data-transfer-token': kind, transform: `translate(${x},${y})` })
        if (attrs['data-moving-amount'] !== undefined) {
          const label = `${money(attrs['data-moving-amount'])} 万`,
            width = Math.max(48, label.length * 7 + 16),
            safeX = Math.max(width / 2, Math.min(svg.viewBox.baseVal.width - width / 2 - 6, x))
          token.setAttribute('transform', `translate(${safeX},${y})`)
          rect(token, -width / 2, -12, width, 24, `money-token ${kind}`, { rx: 6 })
          text(token, 0, 4, label, 'money-token-label', 'middle')
        } else node(token, 'circle', { r: 5, class: `flow-${kind}` })
        break
      }
      distance -= distances[i]
    }
  }

  function poolFlow(svg, g, cardPoint, poolPoint, fraction, kind, amount, phase) {
    const laneY = cardPoint.y + 13
    const points = [
      cardPoint,
      { x: cardPoint.x, y: laneY },
      { x: g.width - 6, y: laneY },
      { x: g.width - 6, y: poolPoint.y },
      poolPoint,
    ]
    flow(svg, kind === 'sell' ? points : [...points].reverse(), fraction, kind, {
      'data-moving-amount': amount,
      'data-flow-phase': phase,
    })
  }

  function trade(root, svg, geometry, options) {
    const canvas = root.querySelector('.demo-visual'),
      story = root.querySelector('.demo-story')
    let sequence = story.querySelector('.trade-sequence'),
      overlay = canvas.querySelector('.trade-overlay')
    if (!sequence) {
      sequence = document.createElement('div')
      sequence.className = 'trade-sequence'
      sequence.setAttribute('aria-hidden', 'true')
      for (let i = 0; i < 3; i++) {
        if (i) {
          const arrow = document.createElement('span')
          arrow.className = 'trade-sequence-arrow'
          arrow.textContent = '→'
          sequence.appendChild(arrow)
        }
        const stage = document.createElement('span')
        stage.dataset.tradeStage = i
        sequence.appendChild(stage)
      }
      story.appendChild(sequence)
      overlay = node(canvas, 'svg', { class: 'trade-overlay', 'aria-hidden': 'true' })
    }
    overlay.replaceChildren()
    canvas.querySelectorAll('[data-motion-active]').forEach((row) => row.removeAttribute('data-motion-active'))
    sequence.hidden = !options
    story.dataset.trade = String(Boolean(options))
    if (!options) return
    const { kind, asset, name, code, fraction, source, labels } = options,
      blocked = kind === 'blocked',
      moving = fraction < 1,
      stage = moving ? (fraction < 0.34 ? 'signal' : fraction < 0.88 ? 'execution' : 'settlement') : 'complete'
    sequence.dataset.kind = kind
    sequence.dataset.stage = stage
    sequence.querySelectorAll('[data-trade-stage]').forEach((element, i) => {
      const label = labels[i]
      if (element.textContent !== label) element.textContent = label
      element.dataset.active = String(i === (stage === 'signal' ? 0 : stage === 'execution' ? 1 : 2))
    })
    const origin = source || sequence.querySelector('[data-trade-stage="0"]')
    origin.dataset.motionActive = kind
    const bounds = canvas.getBoundingClientRect(),
      start = origin.getBoundingClientRect(),
      signalPanel = origin.closest('.demo-signal-list'),
      signalArea = signalPanel || canvas.querySelector('.demo-signal-lists'),
      matrix = svg.getScreenCTM(),
      box = geometry.cards[asset]
    overlay.setAttribute('viewBox', `0 0 ${bounds.width} ${bounds.height}`)
    overlay.dataset.stage = stage
    overlay.dataset.kind = kind
    arrows(overlay, `${svg.id}-signal`, ['buy', 'sell', 'plan', 'blocked'])
    const point = (x, y) => ({
      x: matrix.a * x + matrix.c * y + matrix.e - bounds.left,
      y: matrix.b * x + matrix.d * y + matrix.f - bounds.top,
    })
    const destination = point(box.x + box.w / 2, box.y - 1),
      top = point(box.x + box.w / 2, box.y - 4),
      gutter = point(geometry.cards[0].w + 8, 0).x,
      originPoint = signalPanel
        ? { x: start.right - bounds.left - 5, y: start.top - bounds.top + start.height / 2 }
        : { x: start.left - bounds.left + start.width / 2, y: start.bottom - bounds.top + 2 },
      lane = signalPanel
        ? Math.min(bounds.width - 2, start.right - bounds.left + 2)
        : signalArea
          ? bounds.width - 2
          : gutter,
      laneBottom = signalArea ? signalArea.getBoundingClientRect().bottom - bounds.top + 4 : originPoint.y
    const points = [
      originPoint,
      { x: lane, y: originPoint.y },
      { x: lane, y: laneBottom },
      { x: gutter, y: laneBottom },
      { x: gutter, y: top.y },
      top,
      destination,
    ]
    const path = node(overlay, 'path', {
      d: points.map((p, i) => `${i ? 'L' : 'M'}${p.x},${p.y}`).join(' '),
      class: `signal-connection ${kind}`,
      'data-signal-connection': code,
      'data-destination-slot': asset + 1,
      'marker-end': blocked ? 'none' : `url(#${svg.id}-signal-${kind}-arrow)`,
    })
    node(overlay, 'circle', { cx: originPoint.x, cy: originPoint.y, r: 3, class: `trade-arrow ${kind}` })
    if (fraction < 0.34) {
      const progress = smooth(clamp(fraction / 0.34)),
        position = path.getPointAtLength(path.getTotalLength() * progress),
        width = name.length * 12 + 32,
        x = Math.max(width / 2 + 2, Math.min(bounds.width - width / 2 - 2, position.x)),
        y = Math.max(14, Math.min(bounds.height - 14, position.y))
      const ticket = node(overlay, 'g', {
        'data-signal-token': code,
        'data-order-kind': kind,
        transform: `translate(${x},${y})`,
      })
      rect(ticket, -width / 2, -13, width, 26, `order-ticket ${kind}`, { rx: 6 })
      text(ticket, 0, 4, `${kind === 'sell' || blocked ? '−' : '+'} ${name}`, 'order-ticket-label', 'middle')
    } else {
      if (moving || blocked)
        rect(
          overlay,
          point(box.x, box.y).x - 2,
          point(box.x, box.y).y - 2,
          box.w * matrix.a + 4,
          box.h * matrix.d + 4,
          `trade-arrival ${kind}`,
          {
            rx: 10,
            opacity: blocked ? 1 : 1 - clamp((fraction - 0.88) / 0.12),
            'data-trade-arrival': code,
          },
        )
      if (blocked) {
        const x = destination.x,
          y = destination.y
        node(overlay, 'path', {
          d: `M${x - 6},${y - 6}l12,12m0,-12l-12,12`,
          class: 'trade-stop',
          'data-blocked-order': code,
        })
      }
    }
  }

  function story(root, step, headline, bridge, kind = '') {
    const heading = root.querySelector('[data-headline]')
    const timing = root.querySelector('[data-bridge]')
    if (heading.textContent !== headline) heading.textContent = headline
    if (timing.textContent !== bridge) timing.textContent = bridge
    root.dataset.event = kind
    const chapters = [...root.querySelectorAll('[data-jump]')]
    const active = chapters.findLast((button) => Number(button.dataset.jump) <= step)
    for (const button of chapters) {
      button.setAttribute('aria-current', button === active ? 'step' : 'false')
      button.dataset.complete = String(Number(button.dataset.jump) < Number(active?.dataset.jump))
    }
  }
  window.PortfolioVisual = {
    node,
    text,
    rect,
    money,
    layout,
    begin,
    badge,
    card,
    cash,
    flow,
    poolFlow,
    story,
    execution,
    trade,
  }
})()
