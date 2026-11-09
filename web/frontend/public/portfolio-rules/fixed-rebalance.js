;(() => {
  const visual = window.PortfolioVisual
  const root = document.getElementById('fixed-capital-review')
  const get = (id) => root.querySelector('#' + id),
    svg = get('fixed-svg')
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
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
  const money = (value) => (Math.abs(value) < 0.0000001 ? '0.00' : value.toFixed(2)),
    precise = (value) => value.toFixed(4),
    ease = (t) => t * t * (3 - 2 * t)
  const duration = () => (current.move ? 2600 : 850)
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
  function draw() {
    const g = visual.layout(svg),
      t = current.move ? visual.execution(fraction) : ease(fraction),
      moving = Boolean(current.move && fraction < 1)
    const assets = current.assets.map((v, i) => previous.assets[i] + (v - previous.assets[i]) * t),
      cash = previous.cash + (current.cash - previous.cash) * t,
      total = assets.reduce((a, b) => a + b, 0) + cash,
      goal = total * 0.25
    visual.begin(
      svg,
      g,
      'fixed-title',
      'fixed-desc',
      `${dayLabel(current.date)} ${current.time} ${current.phase}`,
      current.detail +
        ` 股票资产合计 ${money(total - cash)} 万，共享现金 ${money(cash)} 万。` +
        assets.map((v, i) => `${stocks[i].name} ${money(v)} 万，权重 ${((v / total) * 100).toFixed(2)}%`).join('；'),
    )
    for (const [key, value] of Object.entries({
      step: index,
      date: current.date,
      time: current.time,
      equity: total,
      cash,
      target: goal,
      'trading-day': dayLabel(current.date),
    }))
      svg.setAttribute('data-' + key, value)
    get('fixed-summary').textContent = `合计 ${money(total)} 万`
    explainAction()
    const points = assets.map((value, i) => {
      const difference = value - goal,
        selected = current.move?.asset === i,
        kind = selected ? current.move.type : '',
        atGoal = Math.abs(difference) < 0.000001,
        drift = current.time === '15:00'
      return visual.card(svg, g, i, {
        data: { 'data-asset': stocks[i].code, 'data-equity': value, 'data-weight': value / total, 'data-target': goal },
        name: stocks[i].name,
        value,
        target: goal,
        targetLabel: '固定目标 25%',
        kind,
        status: selected ? (moving ? (current.move.type === 'buy' ? '买入' : '卖出') : '成交') : atGoal ? '达标' : '',
        delta: selected ? `${current.move.type === 'buy' ? '+' : '−'}${visual.money(current.move.amount)}` : '',
        caption: atGoal
          ? '已达目标'
          : drift
            ? '偏离 · 等待调仓日'
            : `${difference > 0 ? '多' : '差'} ${visual.money(Math.abs(difference))} 万`,
        description: `${stocks[i].name} ${stocks[i].code} · 实际 ${precise(value)} 万 · 目标 ${precise(goal)} 万 / 25%`,
      })
    })
    const pool = visual.cash(svg, g, cash, {
      data: { 'data-pool': 'shared', 'data-equity': cash },
      kind: current.move?.type,
      delta: current.move ? `${current.move.type === 'buy' ? '−' : '+'}${visual.money(current.move.amount)} 万` : '',
      caption: current.move ? (current.move.type === 'buy' ? '现金 → 股票' : '股票 → 现金') : '所有股票共用',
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
      '四只股票，固定各占 25%',
      '从共享现金开始建仓',
      '买入贵州茅台',
      '买入五粮液',
      '买入招商银行',
      '首次建仓完成',
      '月中：权重漂移，持仓不动',
      '月初：重新对齐固定目标',
      '先卖多的，再补少的',
      '减持贵州茅台',
      '减持招商银行',
      '补仓五粮液',
      '再平衡完成，各回到 25%',
      '收盘后继续随价格变化',
    ]
    const bridge =
      index === 6
        ? '非调仓日 · 只有估值变化'
        : index === 13
          ? '等待下个调仓日'
          : index >= 7
            ? 'T+19 · 下月首个交易日（中间交易日省略） · 先卖后买'
            : '首月第一个交易日 · 开盘买入'
    visual.story(root, index, headlines[index], bridge)
    const move = current.move
    visual.trade(
      root,
      svg,
      g,
      move
        ? {
            kind: move.type,
            asset: move.asset,
            code: stocks[move.asset].code,
            name: stocks[move.asset].name,
            fraction,
            labels: [
              '固定目标 25%',
              move.type === 'buy' ? '开盘买入' : '开盘卖出',
              move.type === 'buy' ? '现金 → 持仓' : '持仓 → 现金',
            ],
          }
        : null,
    )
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
    previous = {
      ...current,
      assets: current.assets.map(
        (value, i) =>
          previous.assets[i] +
          (value - previous.assets[i]) * (current.move ? visual.execution(fraction) : ease(fraction)),
      ),
      cash:
        previous.cash + (current.cash - previous.cash) * (current.move ? visual.execution(fraction) : ease(fraction)),
    }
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
