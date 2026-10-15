;(() => {
  const visual = window.PortfolioVisual
  const root = document.getElementById('target-capital-review')
  const get = (id) => root.querySelector('#' + id)
  const svg = get('tw-svg')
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
    ease = (value) => value * value * (3 - 2 * value)
  const duration = () => (current.move ? 2600 : current.blocked !== undefined ? 1800 : 900)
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
  function draw() {
    const g = visual.layout(svg),
      t = current.move ? visual.execution(fraction) : ease(fraction),
      moving = Boolean(current.move && fraction < 1)
    const assets = current.assets.map((value, i) => previous.assets[i] + (value - previous.assets[i]) * t)
    const targets = current.targets.map((value, i) => previous.targets[i] + (value - previous.targets[i]) * t)
    const total = sum(assets)
    visual.begin(
      svg,
      g,
      'tw-svg-title',
      'tw-svg-desc',
      `${dayLabel(current.date)} ${current.time} ${current.phase}`,
      current.detail +
        ' ' +
        stocks.map((stock, i) => `${stock.name}实际${money(assets[i])}万元，目标${current.targets[i]}%`).join('；') +
        `；实际现金${money(assets[4])}万元，现金目标${current.targets[4]}%。`,
    )
    for (const [key, value] of Object.entries({
      step: index,
      date: current.date,
      time: current.time,
      total,
      'area-per-wan': g.scale * g.barHeight,
    }))
      svg.setAttribute('data-' + key, value)
    get('tw-summary').textContent = `合计 ${money(total)} 万`
    syncAction(moving)
    const points = stocks.map((stock, i) => {
      const value = assets[i],
        diff = value - current.targets[i],
        selected = current.move?.asset === i,
        blocked = current.blocked === i,
        kind = blocked ? 'blocked' : selected ? current.move.type : ''
      return visual.card(svg, g, i, {
        data: {
          'data-asset': stock.code,
          'data-equity': value,
          'data-target': current.targets[i],
          'data-deviation': diff,
        },
        name: stock.name,
        value,
        target: targets[i],
        targetLabel: `策略目标 ${current.targets[i]}%`,
        kind,
        status: blocked ? '停牌' : selected ? (moving ? (current.move.type === 'buy' ? '买入' : '卖出') : '成交') : '',
        delta: selected ? `${current.move.type === 'buy' ? '+' : '−'}${visual.money(current.move.amount)}` : '',
        caption: blocked
          ? `卖出 × 多 ${visual.money(diff)} 万`
          : Math.abs(diff) < 0.005
            ? '已达目标'
            : `${diff > 0 ? '多' : '差'} ${visual.money(Math.abs(diff))} 万`,
        description: `${stock.name} ${stock.code} · 实际 ${money(value)} 万 · 目标 ${current.targets[i]}% · 偏离 ${money(diff)} 万`,
      })
    })
    const cashDiff = assets[4] - current.targets[4]
    const pool = visual.cash(svg, g, assets[4], {
      data: {
        'data-asset': 'cash',
        'data-equity': assets[4],
        'data-target': current.targets[4],
        'data-deviation': cashDiff,
      },
      target: targets[4],
      kind: current.move?.type,
      delta:
        current.blocked !== undefined
          ? `距目标差 ${visual.money(Math.abs(cashDiff))} 万`
          : current.move
            ? `${current.move.type === 'buy' ? '−' : '+'}${visual.money(current.move.amount)} 万`
            : '',
    })
    if (current.move)
      visual.poolFlow(
        svg,
        g,
        points[current.move.asset],
        pool,
        moving && fraction >= 0.34 && fraction < 0.88 ? t : null,
        current.move.type,
        current.move.amount,
        fraction < 0.34 ? 'pending' : 'executed',
      )
    const headlines = [
      '收盘后，先确定目标',
      '目标已定，实际仍是现金',
      '买入贵州茅台',
      '买入五粮液',
      '首轮配置完成',
      '新目标改变，持仓尚未改变',
      '茅台停牌：卖出未成交',
      '先减持五粮液',
      '再减持招商银行',
      '用已有现金买入美的',
      '目标未全达成：保留真实持仓',
      '收盘后，按真实持仓重算',
      '复牌后，卖出茅台超配部分',
      '股票与现金均已达标',
    ]
    const bridge =
      current.plan || index === 0
        ? `${dayLabel(current.decision)} 收盘决策 → ${nextDayLabel(current.decision)} 开盘执行`
        : current.blocked !== undefined
          ? '卖出受阻 · 保留实际持仓与现金'
          : `${dayLabel(current.decision)} 收盘目标 → ${dayLabel(current.date)} 开盘成交`
    visual.story(root, index, headlines[index], bridge, current.blocked !== undefined ? 'blocked' : '')
    const move = current.move,
      asset = move?.asset ?? current.blocked,
      kind = move?.type || (current.blocked !== undefined ? 'blocked' : '')
    visual.trade(
      root,
      svg,
      g,
      kind
        ? {
            kind,
            asset,
            code: stocks[asset].code,
            name: stocks[asset].name,
            fraction,
            labels: [
              `收盘目标 ${current.targets[asset]}%`,
              kind === 'blocked' ? '停牌 × 未成交' : '次日开盘执行',
              kind === 'blocked' ? '原持仓保留' : kind === 'buy' ? '现金 → 持仓' : '持仓 → 现金',
            ],
          }
        : null,
    )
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
      assets: current.assets.map(
        (value, i) =>
          previous.assets[i] +
          (value - previous.assets[i]) * (current.move ? visual.execution(fraction) : ease(fraction)),
      ),
      targets: current.targets.map(
        (value, i) =>
          previous.targets[i] +
          (value - previous.targets[i]) * (current.move ? visual.execution(fraction) : ease(fraction)),
      ),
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
