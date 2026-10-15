;(() => {
  const root = document.getElementById('target-capital-review')
  const get = (id) => root.querySelector('#' + id)
  const svg = get('tw-svg'),
    ns = 'http://www.w3.org/2000/svg'
  const stocks = [
    { code: '600519.SH', name: '贵州茅台' },
    { code: '000858.SZ', name: '五粮液' },
    { code: '600036.SH', name: '招商银行' },
    { code: '000333.SZ', name: '美的集团' },
  ]
  const original = [40, 30, 20, 0, 10],
    revised = [15, 25, 10, 20, 30]
  const tradingDays = ['2025-05-16', '2025-05-19', '2025-05-20', '2025-05-21']
  const dayLabel = (date) => {
    const offset = tradingDays.indexOf(date)
    return offset === 0 ? 'T' : 'T+' + offset
  }
  const nextDayLabel = (date) => dayLabel(tradingDays[tradingDays.indexOf(date) + 1])
  const make = (date, time, phase, assets, targets, options = {}) => ({
    date,
    time,
    phase,
    assets,
    targets,
    decision: targets === original ? '2025-05-16' : '2025-05-19',
    ...options,
  })
  const frames = [
    make('2025-05-16', '15:00', '收盘后，策略给出股票与现金目标', [0, 0, 0, 0, 100], original, {
      detail: '目标为茅台 40%、五粮液 30%、招行 20%、美的 0%、现金 10%；此刻实际仍是 100 万现金。',
    }),
    make('2025-05-16', '15:00', '按目标与真实持仓之差，生成下一开盘订单', [0, 0, 0, 0, 100], original, {
      plan: true,
      detail: 'T 收盘决策：计划买入 40、30、20 万，保留 10 万现金；等待下一官方交易日 T+1 开盘执行。',
    }),
    make('2025-05-19', '09:30', '买入 600519.SH：共享现金转为股票', [40, 0, 0, 0, 60], original, {
      move: { type: 'buy', asset: 0, amount: 40 },
      detail: '用共享现金买入茅台 40 万，现金从 100 万降至 60 万；买入成交才计入实际持仓。',
    }),
    make('2025-05-19', '09:30', '买入 000858.SZ：按 30% 目标配置', [40, 30, 0, 0, 30], original, {
      move: { type: 'buy', asset: 1, amount: 30 },
      detail: '再买入五粮液 30 万，共享现金降至 30 万；各股票的目标比例可以不同。',
    }),
    make('2025-05-19', '09:30', '买入 600036.SH，第一轮配置完成', [40, 30, 20, 0, 10], original, {
      move: { type: 'buy', asset: 2, amount: 20 },
      detail: '招行买入 20 万，现金剩 10 万；四只股票及现金的实际比例均达到本次目标。',
    }),
    make('2025-05-19', '15:00', '收盘后，策略改为新的目标比例', [40, 30, 20, 0, 10], revised, {
      plan: true,
      detail:
        'T+1 收盘的新目标：15% / 25% / 10% / 20%，现金 30%。股票实行 T+1 制度（买入后的下一交易日可卖），调仓安排在 T+2 开盘。',
    }),
    make('2025-05-20', '09:30', '600519.SH 停牌，计划卖出 25 万未成交', [40, 30, 20, 0, 10], revised, {
      blocked: 0,
      detail: '茅台停牌，开盘不可成交，继续按最后有效价格计为股票 40 万；未成交的 25 万不能计入现金。',
    }),
    make('2025-05-20', '09:30', '卖出 000858.SZ 的超配部分 5 万', [40, 25, 20, 0, 15], revised, {
      blocked: 0,
      move: { type: 'sell', asset: 1, amount: 5 },
      detail: '五粮液减至目标 25 万，实际卖出所得 5 万进入共享现金，现金升至 15 万。',
    }),
    make('2025-05-20', '09:30', '卖出 600036.SH 的超配部分 10 万', [40, 25, 10, 0, 25], revised, {
      blocked: 0,
      move: { type: 'sell', asset: 2, amount: 10 },
      detail: '招行减至目标 10 万，实际现金升至 25 万。茅台的 25 万卖出仍未成交。',
    }),
    make('2025-05-20', '09:30', '从实际现金买入 000333.SZ，成交 20 万', [40, 25, 10, 20, 5], revised, {
      blocked: 0,
      move: { type: 'buy', asset: 3, amount: 20 },
      detail: '美的买入 20 万后，现金只有 5 万。本例无额外现金硬下限；30% 是目标，受阻时可能达不到。',
    }),
    make('2025-05-20', '09:30', '成交结束：保留真实持仓与目标的偏离', [40, 25, 10, 20, 5], revised, {
      blocked: 0,
      detail: '茅台实际 40% 对目标 15%，超配 25 万；实际现金 5% 对目标 30%，少 25 万。资产仍合计 100 万。',
    }),
    make('2025-05-20', '15:00', '策略读取持仓和受阻反馈，收盘后重新决策', [40, 25, 10, 20, 5], revised, {
      decision: '2025-05-20',
      plan: true,
      detail: 'T+2 收盘基于真实仓位与未成交反馈重算，本次仍给出相同目标；新卖出计划安排到 T+3 开盘。',
    }),
    make('2025-05-21', '09:30', '600519.SH 恢复交易，卖出超配的 25 万', [15, 25, 10, 20, 30], revised, {
      decision: '2025-05-20',
      move: { type: 'sell', asset: 0, amount: 25 },
      detail: '茅台恢复交易，价格不变，卖出 25 万后持仓降至 15 万；实际现金由 5 万增至 30 万。',
    }),
    make('2025-05-21', '09:30', '实际股票与现金，全部达到本次目标', [15, 25, 10, 20, 30], revised, {
      decision: '2025-05-20',
      detail: '最终实际配置为 15% / 25% / 10% / 20%，现金 30%。目标决定方向，实际成交决定持仓和现金。',
    }),
  ]
  frames.forEach((frame) => {
    if (
      Math.abs(frame.assets.reduce((sum, value) => sum + value, 0) - 100) > 1e-9 ||
      frame.assets.some((value) => value < 0)
    )
      throw new Error('target_weight 实际资产不守恒')
    if (frame.targets.reduce((sum, value) => sum + value, 0) !== 100) throw new Error('target_weight 目标比例不守恒')
  })
  let index = 0,
    current = frames[0],
    previous = frames[0],
    fraction = 1
  let playing = false,
    raf = null,
    hold = null,
    start = 0,
    elapsed = 0
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
  const money = (value) => value.toFixed(2),
    ease = (value) => value * value * (3 - 2 * value),
    scale = 3
  const duration = () => (current.move ? 1500 : 900)
  const sum = (values) => values.reduce((total, value) => total + value, 0)
  function actionDescription(moving) {
    if (current.move) {
      const { type, asset, amount } = current.move
      const stock = stocks[asset]
      const verb = type === 'buy' ? '买入' : '卖出'
      const stage = moving ? '进行中' : '已成交'
      const flow = type === 'buy' ? '共享现金转为股票' : '卖出所得进入共享现金'
      const blocked = current.blocked !== undefined ? '；茅台仍停牌，未成交卖出不计入现金' : ''
      return {
        kind: type,
        text: `${verb}${stage}：${stock.name} ${money(amount)} 万 · ${flow}${blocked}`,
      }
    }
    if (current.blocked !== undefined)
      return {
        kind: 'blocked',
        text: '停牌，卖出未成交：茅台保留 40 万股票；计划卖出的 25 万尚未变成现金。',
      }
    if (current.plan)
      return {
        kind: 'plan',
        text: `生成调仓计划：${dayLabel(current.decision)} 收盘决策 → ${nextDayLabel(current.decision)} 开盘执行；目标比例需等待实际成交。`,
      }
    return {
      kind: 'info',
      text:
        index === 0
          ? '目标已给出：此时还没有买入，实际资产仍为 100 万共享现金。'
          : '本轮成交完成：实际股票和现金均达到目标比例，只有实际成交才改变持仓。',
    }
  }
  function syncAction(moving) {
    const element = get('tw-action')
    if (!element) return
    const action = actionDescription(moving)
    element.dataset.kind = action.kind
    element.dataset.stage = moving ? 'moving' : 'complete'
    if (element.textContent !== action.text) element.textContent = action.text
  }
  function node(tag, attrs = {}, value, parent = svg) {
    const element = document.createElementNS(ns, tag)
    Object.entries(attrs).forEach(([key, item]) => element.setAttribute(key, String(item)))
    if (value !== undefined) element.textContent = value
    parent.appendChild(element)
    return element
  }
  function label(x, y, value, small = false, muted = false, anchor = 'start', parent = svg) {
    return node(
      'text',
      { x, y, 'text-anchor': anchor, class: [small ? 'small' : '', muted ? 'muted' : ''].join(' ') },
      value,
      parent,
    )
  }
  function rect(x, y, width, height, fill, parent = svg) {
    return node('rect', { x, y, width, height, fill }, undefined, parent)
  }
  function layout() {
    const width = Math.max(260, Math.floor(svg.clientWidth)),
      compact = width < 620
    const candidateWidth = compact ? (width - 12) / 2 : Math.max(170, width * 0.28)
    const plotX = compact ? 0 : candidateWidth + 32,
      plotWidth = width - plotX
    const stockWidth = (plotWidth - 16) / 2,
      offset = compact ? 232 : 0
    return {
      width,
      compact,
      plotX,
      plotWidth,
      stockWidth,
      offset,
      candidates: Array.from({ length: 5 }, (_, i) => ({
        x: compact ? (i % 2) * (candidateWidth + 12) : 0,
        y: compact ? 64 + Math.floor(i / 2) * 52 : 64 + i * 62,
        w: candidateWidth,
      })),
      stocks: stocks.map((stock, i) => ({
        ...stock,
        x: plotX + (i % 2) * (stockWidth + 16),
        header: 64 + offset + Math.floor(i / 2) * 246,
        base: 224 + offset + Math.floor(i / 2) * 246,
        w: stockWidth,
      })),
      cash: { x: plotX, w: plotWidth, title: 548 + offset, base: 724 + offset },
      height: 762 + offset,
    }
  }
  function pointAlong(points, t) {
    const distances = points.slice(1).map((point, i) => Math.hypot(point.x - points[i].x, point.y - points[i].y))
    let distance = t * sum(distances)
    for (let i = 0; i < distances.length; i++) {
      if (distance <= distances[i] || i === distances.length - 1) {
        const ratio = distances[i] ? Math.min(1, distance / distances[i]) : 1
        return {
          x: points[i].x + (points[i + 1].x - points[i].x) * ratio,
          y: points[i].y + (points[i + 1].y - points[i].y) * ratio,
        }
      }
      distance -= distances[i]
    }
    return points.at(-1)
  }
  function draw() {
    const g = layout(),
      t = ease(fraction),
      moving = current.move && fraction < 1
    const assets = current.assets.map((value, i) => previous.assets[i] + (value - previous.assets[i]) * t)
    const targets = current.targets.map((value, i) => previous.targets[i] + (value - previous.targets[i]) * t)
    const total = sum(assets),
      mismatch = assets.reduce((count, value, i) => count + (Math.abs(value - current.targets[i]) > 0.005 ? 1 : 0), 0)
    svg.setAttribute('viewBox', `0 0 ${g.width} ${g.height}`)
    svg.style.height = g.height + 'px'
    svg.replaceChildren()
    svg.setAttribute('data-step', index)
    svg.setAttribute('data-date', current.date)
    svg.setAttribute('data-time', current.time)
    svg.setAttribute('data-total', total)
    svg.setAttribute('data-area-per-wan', g.stockWidth * scale)
    get('tw-summary').textContent =
      `组合资产 ${money(total)} 万 · 实际现金 ${money(assets[4])} 万 · ${mismatch ? mismatch + ' 项偏离目标' : '全部达到本次目标'}`
    syncAction(moving)
    node('title', { id: 'tw-svg-title' }, `${dayLabel(current.date)} ${current.time} ${current.phase}`)
    node(
      'desc',
      { id: 'tw-svg-desc' },
      current.detail +
        ' ' +
        stocks.map((stock, i) => `${stock.name}实际${money(assets[i])}万元，目标${current.targets[i]}%`).join('；') +
        `；实际现金${money(assets[4])}万元，现金目标${current.targets[4]}%。`,
    )
    label(0, 24, '策略目标比例')
    label(0, 46, dayLabel(current.decision) + ' 收盘决策', true, true)
    label(g.plotX, 24 + g.offset, '实际资产（万元）')
    const targetCodes = [...stocks.map((stock) => stock.code), '共享现金']
    g.candidates.forEach((candidate, i) => {
      const group = node('g', { 'data-target-asset': targetCodes[i], 'data-target-weight': current.targets[i] })
      const mark = rect(candidate.x, candidate.y, candidate.w, 44, 'var(--viz-series-1)', group)
      mark.setAttribute('fill-opacity', '.14')
      rect(candidate.x, candidate.y, 3, 44, 'var(--viz-series-1)', group)
      label(candidate.x + 9, candidate.y + 17, targetCodes[i], true, false, 'start', group)
      label(candidate.x + 9, candidate.y + 36, i === 4 ? '目标现金' : stocks[i].name, true, true, 'start', group)
      label(candidate.x + candidate.w - 8, candidate.y + 36, current.targets[i] + '%', true, false, 'end', group)
    })
    if (!g.compact) {
      label(0, 412, current.plan ? nextDayLabel(current.decision) + ' 开盘执行计划' : '按实际成交更新', true, true)
      label(0, 434, '本例允许单只 40%', true, true)
      label(0, 456, '无额外现金硬下限', true, true)
    }
    const centers = []
    g.stocks.forEach((stock, i) => {
      const value = assets[i],
        height = value * scale,
        targetY = stock.base - targets[i] * scale
      const diff = value - current.targets[i],
        group = node('g', {
          'data-asset': stock.code,
          'data-equity': value,
          'data-target': current.targets[i],
          'data-deviation': diff,
        })
      label(stock.x + 8, stock.header, stock.code, true, false, 'start', group)
      label(stock.x + 8, stock.header + 19, stocks[i].name, true, true, 'start', group)
      if (current.blocked === i) label(stock.x + stock.w - 8, stock.header + 19, '停牌', true, false, 'end', group)
      const block = rect(stock.x, stock.base - height, stock.w, height, 'var(--viz-series-3)', group)
      block.setAttribute('fill-opacity', '.18')
      block.setAttribute('data-asset-rect', 'true')
      block.setAttribute('data-asset-area', stock.w * height)
      block.setAttribute(
        'data-tooltip',
        `${stock.code} ${stock.name} · 实际 ${money(value)} 万 · 目标 ${current.targets[i]}% / ${money(current.targets[i])} 万 · 偏离 ${diff >= 0 ? '+' : ''}${money(diff)} 万`,
      )
      node(
        'line',
        {
          x1: stock.x,
          y1: stock.base,
          x2: stock.x + stock.w,
          y2: stock.base,
          stroke: 'var(--border)',
          'stroke-width': 1,
        },
        undefined,
        group,
      )
      node(
        'line',
        {
          x1: stock.x,
          y1: targetY,
          x2: stock.x + stock.w,
          y2: targetY,
          stroke: 'var(--muted-foreground)',
          'stroke-width': 1,
          'stroke-dasharray': '4 4',
          'data-target-line': targets[i],
        },
        undefined,
        group,
      )
      const targetLabelY = targetY - 8 < stock.header + 43 ? targetY + 20 : targetY - 8
      label(stock.x + 8, targetLabelY, `目标 ${money(targets[i])} 万`, true, true, 'start', group)
      label(stock.x + 8, stock.base + 21, `实际 ${money(value)} 万`, false, false, 'start', group)
      label(
        stock.x + 8,
        stock.base + 41,
        Math.abs(diff) < 0.005 ? '已达目标' : `偏离 ${diff > 0 ? '+' : ''}${money(diff)} 万`,
        true,
        true,
        'start',
        group,
      )
      centers.push({ x: stock.x + stock.w / 2, y: stock.base - Math.max(height, 48) / 2 })
    })
    const cash = g.cash,
      cashScale = (scale * g.stockWidth) / cash.w,
      cashHeight = assets[4] * cashScale,
      cashTargetY = cash.base - targets[4] * cashScale
    const cashGroup = node('g', {
      'data-asset': 'cash',
      'data-equity': assets[4],
      'data-target': current.targets[4],
      'data-deviation': assets[4] - current.targets[4],
    })
    label(cash.x, cash.title, '共享现金', false, false, 'start', cashGroup)
    label(cash.x, cash.title + 20, '只计已成交收支', true, true, 'start', cashGroup)
    const cashRect = rect(cash.x, cash.base - cashHeight, cash.w, cashHeight, 'var(--muted)', cashGroup)
    cashRect.setAttribute('data-asset-rect', 'true')
    cashRect.setAttribute('data-asset-area', cash.w * cashHeight)
    cashRect.setAttribute(
      'data-tooltip',
      `实际现金 ${money(assets[4])} 万 · 目标 ${current.targets[4]}% / ${money(current.targets[4])} 万 · 股票与现金使用相同面积比例`,
    )
    node(
      'line',
      { x1: cash.x, y1: cash.base, x2: cash.x + cash.w, y2: cash.base, stroke: 'var(--border)', 'stroke-width': 1 },
      undefined,
      cashGroup,
    )
    node(
      'line',
      {
        x1: cash.x,
        y1: cashTargetY,
        x2: cash.x + cash.w,
        y2: cashTargetY,
        stroke: 'var(--muted-foreground)',
        'stroke-width': 1,
        'stroke-dasharray': '4 4',
        'data-target-line': targets[4],
      },
      undefined,
      cashGroup,
    )
    label(cash.x + 8, cashTargetY - 8, `现金目标 ${money(targets[4])} 万`, true, true, 'start', cashGroup)
    label(cash.x + 8, cash.base + 23, `实际 ${money(assets[4])} 万`, false, false, 'start', cashGroup)
    if (cash.w > 300)
      label(cash.x + cash.w - 8, cash.base + 23, `目标 ${current.targets[4]}%`, true, true, 'end', cashGroup)
    if (moving) {
      const move = current.move,
        stockPoint = centers[move.asset]
      const cashPoint = { x: cash.x + cash.w / 2, y: cash.base - Math.max(cashHeight, 30) / 2 }
      const channelX = Math.min(g.width - 49, g.plotX + g.plotWidth / 2)
      const sellPoints = [stockPoint, { x: channelX, y: stockPoint.y }, { x: channelX, y: cashPoint.y }, cashPoint]
      const points =
        move.type === 'sell' ? sellPoints : sellPoints.toReversed ? sellPoints.toReversed() : [...sellPoints].reverse()
      const color = move.type === 'buy' ? 'var(--viz-series-1)' : 'var(--viz-series-3)'
      node('path', {
        d: points.map((point, i) => (i ? 'L' : 'M') + ' ' + point.x + ' ' + point.y).join(' '),
        fill: 'none',
        stroke: color,
        'stroke-width': 1.6,
        'stroke-linejoin': 'round',
        'stroke-opacity': '.7',
        'data-motion-path': move.type,
      })
      const point = pointAlong(points, t),
        group = node('g', {
          'data-moving-funds': move.amount,
          'data-motion': move.type,
          transform: `translate(${point.x},${point.y})`,
        })
      rect(-46, -16, 92, 32, 'var(--background)', group)
      rect(-46, -16, 92, 32, color, group).setAttribute('fill-opacity', '.25')
      label(0, 5, (move.type === 'buy' ? '买入 ' : '卖出 ') + money(move.amount) + ' 万', true, false, 'middle', group)
    }
  }
  function sync() {
    get('tw-date').textContent = dayLabel(current.date)
    get('tw-date').setAttribute('datetime', current.date)
    const dateChange = get('tw-date-change')
    if (dateChange) {
      const changed = previous.date !== current.date
      dateChange.dataset.changed = String(changed)
      dateChange.textContent = changed
        ? `交易日变化：${dayLabel(previous.date)} → ${dayLabel(current.date)} · ${current.time === '09:30' ? '开盘' : '收盘'}`
        : `${index === 0 ? '起始交易日' : '当前交易日'}：${dayLabel(current.date)} · T+n 按交易日递增`
    }
    get('tw-time').textContent = current.time === '09:30' ? '09:30 · 开盘' : '15:00 后 · 收盘决策'
    get('tw-count').textContent = index + 1 + ' / ' + frames.length
    get('tw-step-label').textContent = index + 1 + ' / ' + frames.length
    get('tw-phase').textContent = current.phase
    get('tw-detail').textContent = current.detail
    get('tw-scrub').value = index
    get('tw-prev').disabled = index === 0
    get('tw-next').disabled = index === frames.length - 1
    get('tw-play').textContent = playing ? '暂停' : index === frames.length - 1 ? '重新播放' : '播放动画'
  }
  function emit() {
    window.dispatchEvent(
      new CustomEvent('capital-animation-change', {
        detail: {
          mode: 'target_weight',
          state: { step: index },
          summary: { 日期: dayLabel(current.date), 时刻: current.time, 步骤: index + 1 },
        },
      }),
    )
  }
  function clearHold() {
    if (hold !== null) clearTimeout(hold)
    hold = null
  }
  function pause() {
    playing = false
    clearHold()
    if (raf !== null) {
      cancelAnimationFrame(raf)
      raf = null
      elapsed = fraction * duration()
    }
    sync()
  }
  function schedule() {
    clearHold()
    if (!playing) return
    if (index === frames.length - 1) {
      pause()
      return
    }
    hold = setTimeout(() => go(index + 1, true, true), 2000)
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
    clearHold()
    if (raf !== null) cancelAnimationFrame(raf)
    raf = null
    previous = {
      ...current,
      assets: current.assets.map((value, i) => previous.assets[i] + (value - previous.assets[i]) * ease(fraction)),
      targets: current.targets.map((value, i) => previous.targets[i] + (value - previous.targets[i]) * ease(fraction)),
    }
    index = Math.max(0, Math.min(frames.length - 1, next))
    current = frames[index]
    fraction = animated && !reduced.matches ? 0 : 1
    elapsed = 0
    start = performance.now()
    sync()
    draw()
    if (fraction < 1) raf = requestAnimationFrame(animate)
    else schedule()
    if (notify) emit()
  }
  get('tw-play').addEventListener('click', () => {
    if (playing) {
      pause()
      emit()
      return
    }
    playing = true
    if (index === frames.length - 1) go(0, false, true)
    else if (fraction < 1) {
      if (raf === null) {
        start = performance.now()
        raf = requestAnimationFrame(animate)
      }
    } else go(index + 1, true, true)
    sync()
  })
  get('tw-next').addEventListener('click', () => {
    pause()
    go(index + 1, true, true)
  })
  get('tw-prev').addEventListener('click', () => {
    pause()
    go(index - 1, false, true)
  })
  get('tw-scrub').addEventListener('input', (event) => {
    const next = Number(event.target.value)
    pause()
    go(next, false, true)
  })
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) pause()
  })
  reduced.addEventListener('change', () => {
    if (!reduced.matches || fraction === 1) return
    if (raf !== null) cancelAnimationFrame(raf)
    raf = null
    fraction = 1
    elapsed = 0
    draw()
    schedule()
  })
  new ResizeObserver(() => draw()).observe(root)
  window.capitalAnimations = window.capitalAnimations || {}
  window.capitalAnimations.target_weight = {
    getState: () => ({ step: index }),
    restore: (state) => {
      if (state && Number.isInteger(state.step)) {
        pause()
        go(state.step, false, false)
      }
    },
    pause,
  }
  sync()
  draw()
})()
