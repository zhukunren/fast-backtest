;(() => {
  const root = document.getElementById('fixed-capital-review')
  const get = (id) => root.querySelector('#' + id),
    svg = get('fixed-svg'),
    ns = 'http://www.w3.org/2000/svg'
  const stocks = [
    { code: '600519.SH', name: '贵州茅台' },
    { code: '000858.SZ', name: '五粮液' },
    { code: '600036.SH', name: '招商银行' },
    { code: '000333.SZ', name: '美的集团' },
  ]
  const initial = [25, 25, 25, 25],
    drift = [27.5, 22.5, 26.25, 23.75],
    opening = [30, 20.25, 28, 24],
    target = 25.5625
  const balanced = [target, target, target, target]
  const frame = (date, time, phase, assets, cash, options = {}) => ({
    date,
    time,
    phase,
    assets,
    cash,
    record: '尚无成交',
    ...options,
  })
  const frames = [
    frame('2025-05-06', '09:30', '首月第一个交易日，读取固定配置', [0, 0, 0, 0], 100, {
      detail: 'T 是本示例首月第一个交易日。配置固定为四只股票各 25%，组合起初持有 100 万共享现金。',
    }),
    frame('2025-05-06', '09:30', '按组合净资产计算：每只目标 25 万', [0, 0, 0, 0], 100, {
      detail: '净资产 100 万 × 25% = 25 万。建仓和此后再平衡均由同一共享现金池结算。',
    }),
    frame('2025-05-06', '09:30', '共享现金 → 买入贵州茅台', [25, 0, 0, 0], 75, {
      move: { type: 'buy', asset: 0, amount: 25 },
      record: '买入 600519.SH · 25.0000 万',
      detail: '从共享现金池支付 25 万，贵州茅台股票资产变为 25 万，现金剩余 75 万。',
    }),
    frame('2025-05-06', '09:30', '共享现金 → 买入五粮液', [25, 25, 0, 0], 50, {
      move: { type: 'buy', asset: 1, amount: 25 },
      record: '买入 000858.SZ · 25.0000 万',
      detail: '再用共享现金买入五粮液 25 万。四只股票的目标来自配置，此后按月初日程调仓。',
    }),
    frame('2025-05-06', '09:30', '共享现金 → 买入招商银行', [25, 25, 25, 0], 25, {
      move: { type: 'buy', asset: 2, amount: 25 },
      record: '买入 600036.SH · 25.0000 万',
      detail: '招商银行买入 25 万，共享现金剩余 25 万。',
    }),
    frame('2025-05-06', '09:30', '首次建仓完成，四只各 25%', initial, 0, {
      move: { type: 'buy', asset: 3, amount: 25 },
      record: '买入 000333.SZ · 25.0000 万',
      detail: '美的集团买入 25 万。示例未设现金缓冲，四只股票各占组合净资产的 25%。',
    }),
    frame('2025-05-19', '15:00', '月中价格变化，权重自然漂移', drift, 0, {
      record: '非调仓日 · 无成交',
      detail: '资产变为 27.50、22.50、26.25、23.75 万。目标仍各 25%，但月中不因偏离目标自动交易。',
    }),
    frame('2025-06-03', '09:30', '下月第一个交易日，重新估值', opening, 0, {
      record: '本月调仓开始',
      detail:
        'T+19 是下月第一个交易日，开盘执行再平衡。中间交易日已省略；净资产 102.25 万，每只目标更新为 25.5625 万。',
    }),
    frame('2025-06-03', '09:30', '先卖超配，再买低配', opening, 0, {
      record: '计划卖出合计 6.8750 万 → 再用于买入',
      detail: '贵州茅台超配 4.4375 万，招商银行超配 2.4375 万；先卖出，再补五粮液与美的集团。',
    }),
    frame('2025-06-03', '09:30', '卖出贵州茅台 4.4375 万', [target, 20.25, 28, 24], 4.4375, {
      move: { type: 'sell', asset: 0, amount: 4.4375 },
      record: '卖出 600519.SH · 4.4375 万',
      detail: '只卖超配部分。贵州茅台剩余 25.5625 万，卖出所得进入组合共享现金池。',
    }),
    frame('2025-06-03', '09:30', '卖出招商银行 2.4375 万', [target, 20.25, target, 24], 6.875, {
      move: { type: 'sell', asset: 2, amount: 2.4375 },
      record: '卖出 600036.SH · 2.4375 万',
      detail: '两笔卖出合计获得 6.8750 万。资金可以用于组合中其他股票的补仓。',
    }),
    frame('2025-06-03', '09:30', '买入五粮液 5.3125 万', [target, target, target, 24], 1.5625, {
      move: { type: 'buy', asset: 1, amount: 5.3125 },
      record: '买入 000858.SZ · 5.3125 万',
      detail: '五粮液从 20.25 万补到 25.5625 万。买入使用共享现金，现金剩余 1.5625 万。',
    }),
    frame('2025-06-03', '09:30', '买入美的集团，回到各 25%', balanced, 0, {
      move: { type: 'buy', asset: 3, amount: 1.5625 },
      record: '买入 000333.SZ · 1.5625 万',
      detail: '美的集团补足 1.5625 万。调仓完成，四只股票各 25.5625 万，共享现金归零。',
    }),
    frame('2025-06-03', '15:00', '收盘再次漂移，等待下次调仓', [26.07375, 25.306875, 25.818125, 25.5625], 0, {
      record: '收盘估值 · 无新增成交',
      detail: '开盘调仓后，价格仍会变化。固定的是配置权重与调仓日程；实际持仓权重会在调仓间隔内漂移。',
    }),
  ]
  // Official A-share trading-day offsets from May 6; June 2 is a market holiday.
  const tradingDays = { '2025-05-06': 0, '2025-05-19': 9, '2025-06-03': 19 }
  const dayLabel = (date) => (tradingDays[date] === 0 ? 'T' : `T+${tradingDays[date]}`)
  const dayContext = {
    '2025-05-06': '首月第一个交易日',
    '2025-05-19': '月中 · 非调仓日',
    '2025-06-03': '下月第一个交易日',
  }
  let index = 0,
    current = frames[0],
    previous = frames[0],
    fraction = 1,
    playing = false,
    raf = null,
    hold = null,
    start = 0,
    elapsed = 0
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)'),
    scale = 4.2
  const money = (value) => (Math.abs(value) < 0.0000001 ? '0.00' : value.toFixed(2)),
    precise = (value) => value.toFixed(4),
    ease = (t) => t * t * (3 - 2 * t)
  const duration = () => (current.move ? 1450 : 850)
  function setMessage(id, message) {
    const element = get(id)
    if (element && element.textContent !== message) element.textContent = message
    return element
  }
  function explainAction() {
    const move = current.move
    let kind = 'info',
      message = current.detail
    if (move) {
      kind = move.type
      const stock = stocks[move.asset],
        progressing = fraction < 1,
        label = `${move.type === 'buy' ? '买入' : '卖出'}${progressing ? '中' : '成交'}`
      message =
        move.type === 'buy'
          ? `${label} · ${stock.name} ${precise(move.amount)} 万：共享现金 → 股票资产；${progressing ? '成交后' : '当前'}现金 ${precise(current.cash)} 万。`
          : `${label} · ${stock.name} ${precise(move.amount)} 万：只减持超配部分，卖出所得进入共享现金池，供低配股票补仓。`
    } else if (index === 6) {
      kind = 'hold'
      message = '持仓估值 · 进入月中，价格变化使权重漂移；未到调仓日，保持持仓，不自动买卖。'
    } else if (index === 7 || index === 8) {
      kind = 'plan'
      message = '调仓准备 · 下月第一个交易日开盘，先卖出超配股票，再用共享现金买入低配股票。'
    } else if (index === frames.length - 1) {
      kind = 'hold'
      message = '收盘估值 · 开盘再平衡已完成；收盘价格再变化，持仓继续等待下次月初调仓。'
    }
    const action = setMessage('fixed-action', message)
    if (action) {
      action.dataset.kind = kind
      action.dataset.stage = move && fraction < 1 ? 'moving' : 'complete'
    }
  }
  function node(tag, attrs = {}, value, parent = svg) {
    const n = document.createElementNS(ns, tag)
    Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, String(v)))
    if (value !== undefined) n.textContent = value
    parent.appendChild(n)
    return n
  }
  function text(x, y, value, small = false, anchor = 'start', muted = false, parent = svg) {
    return node(
      'text',
      { x, y, 'text-anchor': anchor, class: [small ? 'small' : '', muted ? 'muted' : ''].join(' ') },
      value,
      parent,
    )
  }
  function rectangle(x, y, width, height, fill, parent = svg) {
    return node('rect', { x, y, width, height, fill }, undefined, parent)
  }
  function layout() {
    const width = Math.max(260, Math.floor(svg.clientWidth)),
      compact = width < 640
    if (compact) {
      const w = (width - 14) / 2
      return {
        width,
        compact,
        configs: stocks.map((_, i) => ({ x: (i % 2) * (w + 14), y: 57 + Math.floor(i / 2) * 60, w })),
        assets: stocks.map((_, i) => ({
          x: (i % 2) * (w + 14),
          w,
          top: 226 + Math.floor(i / 2) * 249,
          base: 407 + Math.floor(i / 2) * 249,
        })),
        assetX: 0,
        assetTitleY: 204,
        pool: { x: 0, y: 719, w: width, h: 76 },
        height: 819,
      }
    }
    const configWidth = Math.max(165, width * 0.27),
      assetX = configWidth + 32,
      plotWidth = width - assetX - 14,
      w = (plotWidth - 20) / 2
    return {
      width,
      compact,
      configs: stocks.map((_, i) => ({ x: 0, y: 70 + i * 78, w: configWidth })),
      assets: stocks.map((_, i) => ({
        x: assetX + (i % 2) * (w + 20),
        w,
        top: 69 + Math.floor(i / 2) * 216,
        base: 240 + Math.floor(i / 2) * 216,
      })),
      assetX,
      assetTitleY: 24,
      pool: { x: assetX, y: 520, w: width - assetX - 14, h: 76 },
      height: 615,
    }
  }
  function along(points, t) {
    const distances = points.slice(1).map((p, i) => Math.hypot(p.x - points[i].x, p.y - points[i].y))
    let d = t * distances.reduce((a, b) => a + b, 0)
    for (let i = 0; i < distances.length; i++) {
      if (d <= distances[i] || i === distances.length - 1) {
        const ratio = distances[i] ? Math.min(1, d / distances[i]) : 1
        return {
          x: points[i].x + (points[i + 1].x - points[i].x) * ratio,
          y: points[i].y + (points[i + 1].y - points[i].y) * ratio,
        }
      }
      d -= distances[i]
    }
    return points.at(-1)
  }
  function draw() {
    const g = layout(),
      t = ease(fraction),
      moving = current.move && fraction < 1
    const assets = current.assets.map((v, i) => previous.assets[i] + (v - previous.assets[i]) * t),
      cash = previous.cash + (current.cash - previous.cash) * t,
      total = assets.reduce((a, b) => a + b, 0) + cash,
      goal = total * 0.25
    svg.setAttribute('viewBox', `0 0 ${g.width} ${g.height}`)
    svg.style.height = g.height + 'px'
    svg.replaceChildren()
    svg.setAttribute('data-step', index)
    svg.setAttribute('data-date', current.date)
    svg.setAttribute('data-time', current.time)
    svg.setAttribute('data-equity', total)
    svg.setAttribute('data-cash', cash)
    svg.setAttribute('data-target', goal)
    svg.setAttribute('data-trading-day', dayLabel(current.date))
    node('title', { id: 'fixed-title' }, `${dayLabel(current.date)} ${current.time} ${current.phase}`)
    node(
      'desc',
      { id: 'fixed-desc' },
      current.detail +
        ` 股票资产合计 ${money(total - cash)} 万，共享现金 ${money(cash)} 万。` +
        assets.map((v, i) => `${stocks[i].name} ${money(v)} 万，权重 ${((v / total) * 100).toFixed(2)}%`).join('；'),
    )
    get('fixed-summary').textContent = `组合资产 ${money(total)} 万 · 当前每只目标 ${precise(goal)} 万 / 25%`
    explainAction()
    text(0, 24, '固定配置 / 目标权重')
    text(0, 45, '每月首个交易日执行', true, 'start', true)
    text(g.assetX, g.assetTitleY, '股票资产（万元）')
    if (!g.compact) text(g.assetX, 45, '面积随市值变化 · 目标金额随净资产更新', true, 'start', true)
    g.configs.forEach((c, i) => {
      const group = node('g', { 'data-config-code': stocks[i].code, 'data-config-weight': 0.25 })
      rectangle(c.x, c.y, c.w, 54, 'var(--viz-series-1)', group).setAttribute('fill-opacity', '.14')
      rectangle(c.x, c.y, 3, 54, 'var(--viz-series-1)', group)
      text(c.x + 9, c.y + 19, stocks[i].code, true, 'start', false, group)
      text(c.x + 9, c.y + 41, stocks[i].name, true, 'start', true, group)
      text(c.x + c.w - 9, c.y + 41, '25%', true, 'end', false, group)
    })
    if (!g.compact) {
      text(0, 418, '同一组资产，同一组权重', true, 'start', true)
      text(0, 440, '到调仓日才修正偏离', true, 'start', true)
    }
    const targets = []
    g.assets.forEach((slot, i) => {
      const stock = stocks[i],
        value = assets[i],
        height = value * scale,
        y = slot.base - height,
        goalY = slot.base - goal * scale,
        difference = value - goal
      const group = node('g', {
        'data-asset': stock.code,
        'data-equity': value,
        'data-weight': value / total,
        'data-target': goal,
      })
      text(slot.x + 7, slot.top + 13, stock.name, false, 'start', false, group)
      text(slot.x + 7, slot.top + 34, stock.code, true, 'start', true, group)
      const rect = rectangle(slot.x, y, slot.w, height, 'var(--viz-series-3)', group)
      rect.setAttribute('fill-opacity', '.18')
      rect.setAttribute('data-asset-area', slot.w * height)
      rect.setAttribute('data-asset-rect', 'true')
      rect.setAttribute(
        'data-tooltip',
        `${stock.name} ${stock.code} · 股票资产 ${precise(value)} 万 · 实际权重 ${((value / total) * 100).toFixed(2)}% · 目标 25% / ${precise(goal)} 万`,
      )
      node(
        'line',
        {
          x1: slot.x,
          y1: goalY,
          x2: slot.x + slot.w,
          y2: goalY,
          stroke: 'var(--muted-foreground)',
          'stroke-width': 1,
          'stroke-dasharray': '4 4',
          'stroke-opacity': 0.7,
          'data-target-line': goal,
        },
        undefined,
        group,
      )
      if (value > 0) {
        text(slot.x + 9, slot.base - 31, money(value) + ' 万', false, 'start', false, group)
        text(slot.x + 9, slot.base - 10, '实际 ' + ((value / total) * 100).toFixed(2) + '%', true, 'start', true, group)
      } else {
        text(slot.x + 9, slot.base - 31, '0.00 万', false, 'start', false, group)
        text(slot.x + 9, slot.base - 10, '尚未建仓', true, 'start', true, group)
      }
      text(slot.x + 7, slot.base + 21, '目标 ' + money(goal) + ' 万', true, 'start', true, group)
      let delta =
        Math.abs(difference) < 0.000001
          ? '已达到目标'
          : `${difference > 0 ? '超配' : '待补'} ${precise(Math.abs(difference))} 万`
      if (current.time === '15:00' && Math.abs(difference) > 0.000001)
        delta = g.compact ? '等待调仓日' : '偏离目标 · 等待调仓日'
      if (current.move?.asset === i && moving)
        delta = g.compact
          ? current.move.type === 'sell'
            ? '卖出至现金池'
            : '用共享现金买入'
          : current.move.type === 'sell'
            ? '卖出金额 → 共享现金'
            : '共享现金 → 买入金额'
      text(slot.x + 7, slot.base + 41, delta, true, 'start', true, group)
      targets.push({ x: slot.x + slot.w * 0.5, y: slot.base - 55 })
    })
    const pool = g.pool
    rectangle(pool.x, pool.y, pool.w, pool.h, 'var(--muted)')
    text(pool.x + 10, pool.y + 21, '组合共享现金池', true)
    text(pool.x + pool.w - 10, pool.y + 21, money(cash) + ' 万', false, 'end')
    text(pool.x + 10, pool.y + 44, moving ? '资金结算中' : current.record, true, 'start', true)
    text(pool.x + 10, pool.y + 65, '所有资产共用 · 现金仅以金额显示', true, 'start', true)
    if (moving) {
      const move = current.move,
        stockPoint = targets[move.asset],
        poolPoint = { x: pool.x + pool.w * 0.5, y: pool.y + 37 },
        gutter = g.width - 7
      const points =
        move.type === 'sell'
          ? [stockPoint, { x: gutter, y: stockPoint.y }, { x: gutter, y: poolPoint.y }, poolPoint]
          : [poolPoint, { x: gutter, y: poolPoint.y }, { x: gutter, y: stockPoint.y }, stockPoint]
      node('path', {
        d: points.map((p, i) => `${i ? 'L' : 'M'} ${p.x} ${p.y}`).join(' '),
        fill: 'none',
        stroke: 'var(--viz-series-1)',
        'stroke-width': 1.5,
        'stroke-linejoin': 'round',
        'stroke-opacity': 0.65,
        'data-motion-path': move.type,
      })
      const p = along(points, t),
        x = Math.max(61, Math.min(g.width - 61, p.x)),
        bubble = node('g', {
          'data-moving-amount': move.amount,
          'data-motion': move.type,
          transform: `translate(${x},${p.y})`,
        })
      rectangle(-59, -17, 118, 34, 'var(--background)', bubble)
      rectangle(-59, -17, 118, 34, 'var(--viz-series-1)', bubble).setAttribute('fill-opacity', '.25')
      text(0, 5, `${move.type === 'buy' ? '买入' : '卖出'} ${precise(move.amount)} 万`, true, 'middle', false, bubble)
    }
  }
  function sync() {
    get('fixed-date').textContent = dayLabel(current.date)
    get('fixed-date').setAttribute('datetime', current.date)
    const dateChanged = current.date !== previous.date
    const skipped = Math.abs(tradingDays[current.date] - tradingDays[previous.date]) > 1
    const transition = setMessage(
      'fixed-date-change',
      dateChanged
        ? `交易日${tradingDays[current.date] < tradingDays[previous.date] ? '回看' : '推进'}：${dayLabel(previous.date)} → ${dayLabel(current.date)} · ${dayContext[current.date]}${skipped ? '（中间交易日省略）' : ''}`
        : `${dayLabel(current.date)} · ${dayContext[current.date]}`,
    )
    if (transition) transition.dataset.changed = String(dateChanged)
    get('fixed-time').textContent = current.time + (current.time === '09:30' ? ' · 开盘' : ' · 收盘')
    get('fixed-count').textContent = index + 1 + ' / ' + frames.length
    get('fixed-phase').textContent = current.phase
    get('fixed-detail').textContent = current.detail
    get('fixed-scrub').value = index
    get('fixed-scrub').max = frames.length - 1
    get('fixed-prev').disabled = index === 0
    get('fixed-next').disabled = index === frames.length - 1
    get('fixed-play').textContent = playing ? '暂停' : index === frames.length - 1 ? '重新播放' : '播放动画'
    explainAction()
  }
  function changed() {
    window.dispatchEvent(
      new CustomEvent('capital-animation-change', {
        detail: {
          mode: 'fixed_rebalance',
          state: { step: index },
          summary: { 日期: dayLabel(current.date), 时刻: current.time, 步骤: index + 1 },
        },
      }),
    )
  }
  function clear() {
    if (hold !== null) clearTimeout(hold)
    hold = null
  }
  function pause() {
    playing = false
    clear()
    if (raf !== null) {
      cancelAnimationFrame(raf)
      raf = null
      elapsed = fraction * duration()
    }
    sync()
  }
  function schedule() {
    clear()
    if (!playing) return
    if (index === frames.length - 1) {
      pause()
      return
    }
    hold = setTimeout(() => go(index + 1, true, true), 1850)
  }
  function animate(now) {
    fraction = Math.min(1, (now - start + elapsed) / duration())
    draw()
    if (fraction < 1) raf = requestAnimationFrame(animate)
    else {
      raf = null
      elapsed = 0
      schedule()
    }
  }
  function go(next, animated = true, notify = true) {
    clear()
    if (raf !== null) cancelAnimationFrame(raf)
    raf = null
    previous = current
    index = Math.max(0, Math.min(frames.length - 1, next))
    current = frames[index]
    fraction = animated && !reduced.matches ? 0 : 1
    elapsed = 0
    start = performance.now()
    sync()
    draw()
    if (notify) changed()
    if (fraction < 1) raf = requestAnimationFrame(animate)
    else schedule()
  }
  get('fixed-play').addEventListener('click', () => {
    if (playing) {
      pause()
      changed()
      return
    }
    playing = true
    if (index === frames.length - 1) go(0, false)
    else if (fraction < 1) {
      if (raf === null) {
        start = performance.now()
        raf = requestAnimationFrame(animate)
      }
    } else go(index + 1, true)
    sync()
    changed()
  })
  get('fixed-next').addEventListener('click', () => {
    pause()
    go(index + 1, true)
  })
  get('fixed-prev').addEventListener('click', () => {
    pause()
    go(index - 1, false)
  })
  get('fixed-scrub').addEventListener('input', (event) => {
    const next = Number(event.target.value)
    pause()
    go(next, false)
  })
  window.capitalAnimations = window.capitalAnimations || {}
  window.capitalAnimations.fixed_rebalance = {
    getState: () => ({ step: index }),
    restore: (state) => {
      if (state && Number.isInteger(state.step)) {
        pause()
        go(state.step, false, false)
      }
    },
    pause,
  }
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) pause()
  })
  reduced.addEventListener('change', () => {
    if (reduced.matches && fraction < 1) {
      if (raf !== null) cancelAnimationFrame(raf)
      raf = null
      fraction = 1
      elapsed = 0
      draw()
      schedule()
    }
  })
  new ResizeObserver(() => draw()).observe(root)
  sync()
  draw()
})()
