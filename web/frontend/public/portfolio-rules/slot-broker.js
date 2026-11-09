;(() => {
  const visual = window.PortfolioVisual
  const root = document.getElementById('slot-capital-review')
  const get = (id) => root.querySelector('#' + id),
    svg = get('capital-svg')
  const batches = {
    '2025-05-16': [
      ['600519.SH', '贵州茅台'],
      ['000858.SZ', '五粮液'],
      ['600036.SH', '招商银行'],
      ['000333.SZ', '美的集团'],
      ['600030.SH', '中信证券'],
      ['600900.SH', '长江电力'],
    ],
    '2025-05-19': [
      ['601318.SH', '中国平安'],
      ['000001.SZ', '平安银行'],
      ['002594.SZ', '比亚迪'],
      ['300750.SZ', '宁德时代'],
      ['601398.SH', '工商银行'],
      ['601288.SH', '农业银行'],
    ],
    '2025-05-20': [
      ['600276.SH', '恒瑞医药'],
      ['000651.SZ', '格力电器'],
      ['002415.SZ', '海康威视'],
      ['600309.SH', '万华化学'],
      ['601888.SH', '中国中免'],
      ['600438.SH', '通威股份'],
    ],
    '2025-05-21': [
      ['601012.SH', '隆基绿能'],
      ['600887.SH', '伊利股份'],
      ['000725.SZ', '京东方A'],
      ['600690.SH', '海尔智家'],
      ['601166.SH', '兴业银行'],
      ['601939.SH', '建设银行'],
    ],
    '2025-05-22': [
      ['600104.SH', '上汽集团'],
      ['002050.SZ', '三花智控'],
      ['601899.SH', '紫金矿业'],
      ['600089.SH', '特变电工'],
      ['002714.SZ', '牧原股份'],
      ['300059.SZ', '东方财富'],
    ],
  }
  const info = Object.fromEntries(
    Object.values(batches)
      .flat()
      .map(([code, name]) => [code, { code, name }]),
  )
  const codes = (date) => batches[date].map(([code]) => code)
  const firstCandidates = codes('2025-05-16').slice(0, 4),
    groupOneCodes = firstCandidates.slice(0, 2),
    groupTwoCodes = codes('2025-05-19').slice(0, 2),
    first = [...groupOneCodes, ...groupTwoCodes],
    empty = [null, null, null, null],
    groupOne = [...groupOneCodes, null, null],
    vacant = [first[0], null, first[2], first[3]]
  const initial = [25, 25, 25, 25],
    close19 = [27.5, 22.5, 25, 25],
    close20 = [30, 20.25, 26.25, 23.75],
    close21 = [32, 20.25, 28, 24],
    close22 = [33, 21.2625, 29, 25]
  const tradingDays = Object.keys(batches)
  const dayLabel = (date) => {
    const offset = tradingDays.indexOf(date)
    return offset === 0 ? 'T' : `T+${offset}`
  }
  const receipt = { code: '000858.SZ', date: '2025-05-21', time: '15:00', cash: 20.25 }
  const create = (date, time, phase, positions, assets, options = {}) => ({
    date,
    time,
    phase,
    positions,
    assets,
    order: codes(date),
    ranked: time === '15:00',
    picked: time === '15:00' ? codes(date).slice(0, 4) : [],
    pending: empty,
    dayBase: assets,
    activeGroup: null,
    ...options,
  })
  const frames = [
    create('2025-05-16', '15:00', 'T 日出现信号，四个槽位仍为现金', empty, initial, {
      order: [
        firstCandidates[2],
        codes('2025-05-16')[5],
        first[0],
        first[1],
        codes('2025-05-16')[4],
        firstCandidates[3],
      ],
      ranked: false,
      picked: [],
      activeGroup: 1,
      detail:
        '本例逐组建仓：T 日只给第一组安排计划，T+1 开盘才买入；第二组等待 T+1 的新信号，T+2 开盘再买。四槽各有 25 万现金。',
    }),
    create('2025-05-16', '15:00', 'T 日候选按分数排序', empty, initial, {
      picked: [],
      activeGroup: 1,
      detail: '只用 T 收盘信号排序。96、90、84 等为教学示例分数，分数越高排名越靠前；此刻尚未买入。',
    }),
    create('2025-05-16', '15:00', '当日 Top4 中，第一组取前两只', empty, initial, {
      activeGroup: 1,
      detail:
        '排名池为 Top4，今天只安排第一组的两个槽位：贵州茅台、五粮液。第二组两个槽位仍为现金，不使用 T 日第 3、4 名。',
    }),
    create('2025-05-16', '15:00', '第一组槽位 1：安排贵州茅台待买计划', empty, initial, {
      activeGroup: 1,
      plan: { code: first[0], slot: 0 },
      pending: [first[0], null, null, null],
      nextBuy: '2025-05-19',
      detail: 'T 日出现贵州茅台信号，只生成第一组槽位 1 的计划；25 万仍为现金，T+1 09:30 开盘才执行。',
    }),
    create('2025-05-16', '15:00', '第一组槽位 2：安排五粮液待买计划', empty, initial, {
      activeGroup: 1,
      plan: { code: first[1], slot: 1 },
      pending: [...groupOneCodes, null, null],
      nextBuy: '2025-05-19',
      detail: '第一组两个买入计划已排好，但四个槽位都还没有股票。第二组不会跟着第一组在 T+1 买入。',
    }),
    create('2025-05-19', '09:30', 'T+1 开盘，只执行第一组的 T 日计划', empty, initial, {
      activeGroup: 1,
      pending: [...groupOneCodes, null, null],
      nextBuy: '2025-05-19',
      buySignal: '2025-05-16',
      detail: '进入下一交易日 T+1：开盘只处理第一组，第二组保持 50 万现金；今天的收盘信号尚未产生。',
    }),
    create('2025-05-19', '09:30', '第一组槽位 1：开盘买入贵州茅台', [first[0], null, null, null], initial, {
      activeGroup: 1,
      pending: [null, first[1], null, null],
      nextBuy: '2025-05-19',
      buySignal: '2025-05-16',
      move: { type: 'buy', code: first[0], slot: 0 },
      detail: '执行 T 日信号，槽位 1 的 25 万现金转为贵州茅台股票；第二组仍未建仓。',
    }),
    create('2025-05-19', '09:30', '第一组两槽买入完成，第二组仍为现金', groupOne, initial, {
      activeGroup: 1,
      buySignal: '2025-05-16',
      move: { type: 'buy', code: first[1], slot: 1 },
      detail: '槽位 2 开盘买入五粮液 25 万。T+1 只买第一组；第二组槽位 3、4 各保留 25 万现金。',
    }),
    create('2025-05-19', '15:00', 'T+1 收盘：只有第一组随行情变化', groupOne, close19, {
      dayBase: initial,
      picked: [],
      detail: '第一组股票估值变为 27.50、22.50 万；第二组尚未买入，两个现金槽仍各为 25.00 万，不发生股票涨跌。',
    }),
    create('2025-05-19', '15:00', 'T+1 出现新信号，第二组取今日前两只', groupOne, close19, {
      activeGroup: 2,
      dayBase: initial,
      detail: '第二组使用 T+1 的新 Top4 候选，取中国平安、平安银行；第一组继续持有茅台、五粮液，不因新排名换仓。',
    }),
    create('2025-05-19', '15:00', '第二组槽位 3：安排中国平安待买计划', groupOne, close19, {
      activeGroup: 2,
      dayBase: initial,
      plan: { code: first[2], slot: 2 },
      pending: [null, null, first[2], null],
      nextBuy: '2025-05-20',
      detail: '中国平安是 T+1 信号，计划进入第二组槽位 3；本日仍为 25 万现金，等待 T+2 开盘。',
    }),
    create('2025-05-19', '15:00', '第二组槽位 4：安排平安银行待买计划', groupOne, close19, {
      activeGroup: 2,
      dayBase: initial,
      plan: { code: first[3], slot: 3 },
      pending: [null, null, ...groupTwoCodes],
      nextBuy: '2025-05-20',
      detail: '第二组两个计划均来自 T+1 的新信号，不沿用 T 日候选；两槽的 50 万仍为现金，T+2 开盘再执行。',
    }),
    create('2025-05-20', '09:30', 'T+2 开盘，执行第二组的 T+1 日计划', groupOne, close19, {
      activeGroup: 2,
      pending: [null, null, ...groupTwoCodes],
      nextBuy: '2025-05-20',
      buySignal: '2025-05-19',
      detail: '第二组现在才执行前一交易日 T+1 的计划；第一组继续持仓。本例开盘价格不变，两组资金仍各由自己的槽位保管。',
    }),
    create('2025-05-20', '09:30', '第二组槽位 3：开盘买入中国平安', [first[0], first[1], first[2], null], close19, {
      activeGroup: 2,
      pending: [null, null, null, first[3]],
      nextBuy: '2025-05-20',
      buySignal: '2025-05-19',
      move: { type: 'buy', code: first[2], slot: 2 },
      detail: '槽位 3 用自己的 25 万现金买入中国平安；买入来自 T+1 信号，与 T 日第一组候选不同。',
    }),
    create('2025-05-20', '09:30', '第二组买入完成，两组均已建仓', first, close19, {
      activeGroup: 2,
      buySignal: '2025-05-19',
      move: { type: 'buy', code: first[3], slot: 3 },
      detail: '槽位 4 用自己的 25 万买入平安银行。至 T+2 开盘两组才全部建仓：第一组来自 T 信号，第二组来自 T+1 信号。',
    }),
    create('2025-05-20', '15:00', 'T+2 收盘，四个股票槽位分别估值', first, close20, {
      dayBase: close19,
      detail: '组合资产 100.25 万，四等分参照 25.06 万；槽位 2 实际只有自己的 20.25 万，其他槽位不会补钱给它。',
    }),
    create('2025-05-20', '15:00', '000858.SZ 收盘前已有卖出信号', first, close20, {
      dayBase: close19,
      exiting: 1,
      detail: '本例卖出信号在收盘前已知，计划按当日收盘价卖出；五粮液是 T+1 买入，此时已过卖出限制。当前尚未成交。',
    }),
    create('2025-05-20', '15:00', '教学情景：000858.SZ 跌停，无法卖出', first, close20, {
      dayBase: close19,
      blocked: 1,
      detail: 'T+2 跌停，卖出未成交。五粮液仍在第一组槽位 2，资产 20.25 万，没有释放现金；第二组持仓继续保留。',
    }),
    create('2025-05-21', '15:00', 'T+3 收盘前，再次出现卖出信号', first, close21, {
      dayBase: close20,
      exiting: 1,
      detail: '今日卖出信号也在收盘前已知；组合资产 104.25 万，四等分参照 26.06 万不是各槽实际余额。',
    }),
    create('2025-05-21', '15:00', '收盘卖出五粮液，资金留在第一组槽位 2', vacant, close21, {
      activeGroup: 1,
      dayBase: close20,
      receipt,
      move: { type: 'exit', code: first[1], slot: 1 },
      detail: '五粮液卖出后，第一组槽位 2 留下 20.25 万现金；其他三个槽位继续持有自己的股票，不重新分组或平分资金。',
    }),
    create('2025-05-21', '15:00', 'T+3 新信号：隆基绿能计划补入原槽位', vacant, close21, {
      activeGroup: 1,
      dayBase: close20,
      receipt,
      plan: { code: '601012.SH', slot: 1 },
      pending: [null, '601012.SH', null, null],
      nextBuy: '2025-05-22',
      detail: '只给已释放的第一组槽位 2 安排 T+3 的新信号，20.25 万仍为现金；等待 T+4 开盘补位。',
    }),
    create('2025-05-22', '09:30', 'T+4 开盘，执行槽位 2 的 T+3 补位计划', vacant, close21, {
      activeGroup: 1,
      receipt,
      pending: [null, '601012.SH', null, null],
      nextBuy: '2025-05-22',
      buySignal: '2025-05-21',
      detail: '开盘补位仍执行前一日 T+3 的计划；槽位 2 使用自己的 20.25 万现金，其他槽位不参与。',
    }),
    create(
      '2025-05-22',
      '09:30',
      '第一组槽位 2：开盘买入隆基绿能',
      [first[0], '601012.SH', first[2], first[3]],
      close21,
      {
        activeGroup: 1,
        receipt,
        buySignal: '2025-05-21',
        move: { type: 'buy', code: '601012.SH', slot: 1 },
        detail: '隆基绿能是 T+3 信号，到 T+4 开盘才成交；沿用槽位 2 的 20.25 万现金，不补足当前四等分参照。',
      },
    ),
    create(
      '2025-05-22',
      '15:00',
      '新持仓涨 5%，槽位资产变为 21.26 万',
      [first[0], '601012.SH', first[2], first[3]],
      close22,
      {
        dayBase: close21,
        receipt,
        detail: '槽位 2 从 20.25 万涨到 21.26 万；组合四等分参照为 27.07 万，它不会自动补齐到平均值。',
      },
    ),
  ]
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
  const money = (value) => value.toFixed(2),
    ease = (t) => t * t * (3 - 2 * t)
  const length = () => (current.move ? 2600 : current.plan || current.blocked !== undefined ? 1800 : 900)
  function syncAction(moving) {
    let kind = 'info',
      message = current.detail
    if (current.blocked !== undefined) {
      kind = 'blocked'
      message = '跌停，无法卖出：五粮液卖出未成交，槽位 2 仍持有 20.25 万股票；没有现金释放，也不能补入新股票。'
    } else if (current.plan) {
      const { code, slot } = current.plan
      kind = 'plan'
      message = `买入计划已分配：${info[code].name} → 第${slot < 2 ? '一' : '二'}组槽位 ${slot + 1}；${dayLabel(current.nextBuy)} 09:30 才执行，当前 ${money(current.assets[slot])} 万仍为现金。`
    } else if (current.move) {
      const { type, code, slot } = current.move
      if (type === 'buy') {
        kind = 'buy'
        message = `开盘买入${moving ? '进行中' : '已成交'}：${info[code].name} · 第${slot < 2 ? '一' : '二'}组槽位 ${slot + 1} · ${money(current.assets[slot])} 万；执行 ${dayLabel(current.buySignal)} 的信号，只使用该槽位现金。`
      } else {
        kind = 'sell'
        message = moving
          ? `卖出进行中：${info[code].name} 按 ${dayLabel(current.date)} 收盘价卖出；成交后 ${money(current.assets[slot])} 万留在槽位 ${slot + 1}。`
          : `卖出已成交：${info[code].name} 已退出，${money(current.assets[slot])} 万转为槽位 ${slot + 1} 的现金，其他槽位不划钱过来。`
      }
    } else if (current.exiting !== undefined) {
      kind = 'sell'
      message = `准备卖出：${info[current.positions[current.exiting]].name} 出现收盘前已知的信号；计划按当日收盘价卖出，此刻尚未成交。`
    }
    const element = get('capital-action')
    element.dataset.kind = kind
    element.dataset.stage = moving ? 'moving' : 'complete'
    if (element.textContent !== message) element.textContent = message
  }
  function html(tag, className, value, parent) {
    const element = document.createElement(tag)
    element.className = className
    if (value !== undefined) element.textContent = value
    parent.appendChild(element)
    return element
  }
  let signalRenderKey = ''
  function syncSignals(moving) {
    const key = `${index}:${Boolean(moving)}`
    if (signalRenderKey === key) return
    signalRenderKey = key
    const dayIndex = tradingDays.indexOf(current.date),
      priorDate = tradingDays[dayIndex - 1],
      nextDate = tradingDays[dayIndex + 1],
      opening = current.time === '09:30'
    // A prior trading day's final plans are already known today, regardless of playback direction.
    const priorPlans = frames.filter((frame) => frame.date === priorDate).at(-1)?.pending || empty
    for (const period of ['prior', 'today']) {
      const prior = period === 'prior',
        date = prior ? priorDate : current.date,
        available = prior ? Boolean(date) : !opening,
        ranked = prior || current.ranked,
        plans = prior ? priorPlans : current.pending,
        panel = get(`capital-${period}-signals`),
        list = panel.querySelector('.signal-stocks')
      panel.dataset.signalDate = date || ''
      panel.dataset.active = String(prior === opening && available)
      panel.dataset.signalState = available ? (ranked ? 'ranked' : 'unranked') : 'unavailable'
      panel.querySelector('.signal-date').textContent = date ? dayLabel(date) : '—'
      panel.querySelector('.signal-timing').textContent = prior
        ? date
          ? priorPlans.some(Boolean)
            ? '15:00 → 今日 09:30'
            : '收盘已知 · 无买入计划'
          : '演示从 T 日开始'
        : opening
          ? '收盘信号尚未产生'
          : ranked
            ? `15:00 → ${nextDate ? dayLabel(nextDate) : '次日'} 09:30`
            : '15:00 · 候选待评分排序'
      const previousRows = new Map(
        [...list.querySelectorAll('[data-candidate]')].map((row) => [
          row.dataset.candidate,
          row.getBoundingClientRect(),
        ]),
      )
      list.replaceChildren()
      if (!available) {
        html('li', 'signal-empty', prior ? '暂无前日记录' : '等待今日收盘', list)
        continue
      }
      const order = prior ? codes(date) : current.order
      order.forEach((code, rank) => {
        const slot = plans.indexOf(code),
          selected = prior ? rank < 4 : current.picked.includes(code),
          row = html('li', 'signal-stock', undefined, list)
        row.dataset.candidate = code
        row.dataset.candidateDate = date
        row.dataset.selected = String(selected)
        html('span', 'signal-rank', ranked ? rank + 1 : '—', row)
        html('span', 'signal-name', info[code].name, row)
        html('span', 'signal-code', code.slice(0, 6), row).title = code
        const score = ranked ? 96 - codes(date).indexOf(code) * 6 : null
        html('span', 'signal-score', score === null ? '评分 —' : `${score} 分`, row)
        let planText = ''
        if (slot >= 0) {
          row.dataset.planSlot = slot + 1
          planText =
            prior && moving && current.move.type === 'buy' && current.move.code === code
              ? `→${slot + 1}`
              : prior && current.positions[slot] === code
                ? `✓${slot + 1}`
                : `→${slot + 1}`
          html('span', 'signal-plan', planText, row)
        }
        row.setAttribute(
          'aria-label',
          `${ranked ? `第 ${rank + 1} 名，评分 ${score}` : '待排序'}，${info[code].name} ${code}${planText ? `，${planText.startsWith('✓') ? '已买入' : '计划买入'}槽位 ${slot + 1}` : ''}`,
        )
        row.title = row.getAttribute('aria-label')
      })
      if (!reduced.matches && fraction < 1) {
        list.querySelectorAll('[data-candidate]').forEach((row) => {
          const before = previousRows.get(row.dataset.candidate)
          if (!before) return
          const after = row.getBoundingClientRect(),
            dx = before.x - after.x,
            dy = before.y - after.y
          if (dx || dy)
            row.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: 'translate(0, 0)' }], {
              duration: 500,
              easing: 'ease-out',
            })
        })
      }
    }
    const sellPanel = get('capital-sell-signals'),
      sellList = sellPanel.querySelector('.signal-stocks'),
      history = sellPanel.querySelector('.sell-history')
    sellPanel.dataset.signalDate = current.date
    sellList.replaceChildren()
    let code,
      slot,
      state = 'none',
      status = ''
    if (current.blocked !== undefined) {
      slot = current.blocked
      code = current.positions[slot]
      state = 'blocked'
      status = '跌停未成交 · 仍持仓'
    } else if (current.exiting !== undefined) {
      slot = current.exiting
      code = current.positions[slot]
      state = 'pending'
      status = '待收盘卖出'
    } else if (current.receipt?.date === current.date) {
      code = current.receipt.code
      slot = 1
      state = moving && current.move.type === 'exit' ? 'executing' : 'filled'
      status = state === 'executing' ? '收盘卖出中' : `已成交 · ${money(current.receipt.cash)} 万留槽位 ${slot + 1}`
    }
    sellPanel.dataset.sellState = state
    if (code) {
      const row = html('li', 'sell-signal', undefined, sellList)
      row.dataset.sellCode = code
      row.dataset.sellState = state
      row.dataset.sellDate = current.date
      row.dataset.sellSlot = slot + 1
      html('span', 'sell-signal-stock', `${info[code].name} ${code}`, row)
      html('span', 'signal-code', `${dayLabel(current.date)} 15:00`, row)
      html('span', 'sell-signal-status', status, row)
    } else html('li', 'sell-empty', '当日暂无卖出信号', sellList)
    // Keep the receipt explicitly historical after its execution day, even when the slot is reinvested.
    history.hidden = !current.receipt || current.receipt.date === current.date
    history.textContent = history.hidden
      ? ''
      : `历史成交：${info[current.receipt.code].name} · ${dayLabel(current.receipt.date)} 15:00 · 卖出款 ${money(current.receipt.cash)} 万留原槽`
  }
  function interpolatedAssets() {
    const t = current.move ? visual.execution(fraction) : ease(fraction)
    return current.assets.map((v, i) => previous.assets[i] + (v - previous.assets[i]) * t)
  }
  function draw() {
    const g = visual.layout(svg, true),
      t = visual.execution(fraction),
      moving = Boolean(current.move && fraction < 1)
    syncAction(moving)
    syncSignals(moving)
    const assets = interpolatedAssets(),
      total = assets.reduce((a, b) => a + b, 0),
      average = total / 4
    const actual = current.positions.map((code, i) =>
      moving && fraction < 0.88 && current.move.slot === i ? previous.positions[i] : code,
    )
    visual.begin(
      svg,
      g,
      'capital-title',
      'capital-desc',
      `${dayLabel(current.date)} ${current.time} ${current.phase}`,
      current.detail +
        ' 面积按资产金额同比例显示。' +
        assets.map((v, i) => `槽位${i + 1} ${actual[i] || '现金'} ${money(v)}万元`).join('，'),
    )
    svg.setAttribute('data-step', index)
    svg.setAttribute('data-date', current.date)
    svg.setAttribute('data-time', current.time)
    svg.setAttribute('data-active-group', current.activeGroup || '')
    svg.setAttribute('data-average', average)
    get('capital-summary').textContent = `合计 ${money(total)} 万`
    for (const i of [0, 2]) {
      const box = g.cards[i]
      visual.text(
        svg,
        box.x,
        box.y - 9,
        `${i === 0 ? '第一组 · T+1' : '第二组 · T+2'} 建仓`,
        `group-label${current.activeGroup === (i === 0 ? 1 : 2) ? ' active' : ''}`,
      )
    }
    g.cards.forEach((box, i) => {
      const code = actual[i],
        selected = current.move?.slot === i,
        receiving = selected && moving && current.move.type === 'buy',
        leaving = selected && moving && current.move.type === 'exit',
        pending = receiving ? null : current.pending[i],
        blocked = current.blocked === i
      const kind = blocked
        ? 'blocked'
        : selected
          ? current.move.type === 'buy'
            ? 'buy'
            : 'sell'
          : pending
            ? 'plan'
            : ''
      const status = blocked
        ? '跌停'
        : receiving
          ? '买入中'
          : leaving
            ? '卖出中'
            : current.exiting === i
              ? '待卖'
              : pending
                ? '待买'
                : code
                  ? '持有'
                  : '现金'
      let caption = code ? '继续持有' : '本槽独立资金'
      if (blocked) caption = '卖出 × 现金不增加'
      else if (current.exiting === i) caption = '收盘前信号 → 收盘卖'
      else if (selected)
        caption = moving ? '' : current.move.type === 'buy' ? '现金 → 股票 · 已成交' : '股票 → 本槽现金'
      else if (code && current.time === '15:00') {
        const change = (assets[i] / current.dayBase[i] - 1) * 100
        caption = Math.abs(change) < 0.005 ? '继续持有' : `估值 ${change >= 0 ? '+' : ''}${change.toFixed(2)}%`
      }
      const point = visual.card(svg, g, i, {
        data: {
          'data-slot': i + 1,
          'data-group': i < 2 ? 1 : 2,
          'data-holding': code || '',
          'data-pending': pending || '',
          'data-equity': assets[i],
          'data-cash': selected && moving ? assets[i] * (receiving ? 1 - t : t) : code ? 0 : assets[i],
        },
        slot: true,
        name: receiving && fraction >= 0.34 ? info[current.move.code].name : code ? info[code].name : '现金',
        cash: !code,
        stockFraction: selected && moving ? (receiving ? t : 1 - t) : undefined,
        value: assets[i],
        status,
        kind,
        pending: pending ? info[pending].name : '',
        caption: selected ? '' : caption,
        description: `槽位 ${i + 1} · ${code ? info[code].name + ' ' + code : '现金'} · ${money(assets[i])} 万 · ${caption}`,
      })
      if (selected) {
        const buy = current.move.type === 'buy',
          y = box.y + box.h - 13,
          points = [
            { x: box.x + 42, y },
            { x: box.x + box.w - 42, y },
          ]
        visual.text(point.group, box.x + 12, y + 4, '现金', 'small')
        visual.text(point.group, box.x + box.w - 12, y + 4, '股票', 'small', 'end')
        visual.flow(
          svg,
          buy ? points : [...points].reverse(),
          moving && fraction >= 0.34 && fraction < 0.88 ? t : null,
          buy ? 'buy' : 'sell',
          {
            'data-moving-stock': current.move.code,
            'data-motion': current.move.type,
            'data-moving-amount': assets[i],
            'data-flow-phase': fraction < 0.34 ? 'pending' : 'executed',
          },
        )
      }
    })
    const headlines = [
      '先为第一组准备买入',
      '候选按评分排序',
      '第一组选中前两只',
      '茅台进入待买计划',
      '五粮液进入待买计划',
      'T+1 开盘：执行第一组计划',
      '买入贵州茅台',
      '第一组建仓完成',
      '股票估值变化，现金不变',
      '第二组使用今天的新信号',
      '中国平安进入待买计划',
      '平安银行进入待买计划',
      'T+2 开盘：执行第二组计划',
      '买入中国平安',
      '两组建仓完成',
      '各槽位独立涨跌',
      '五粮液触发卖出信号',
      '跌停：仍是股票，没有现金释放',
      '五粮液再次触发卖出',
      '卖出后，钱留在原槽位',
      '只为空出的槽位安排新股票',
      'T+4 开盘：执行补仓计划',
      '用原槽的 20.25 万补仓',
      '新持仓上涨，其他槽位不变',
    ]
    const bridge =
      current.blocked !== undefined
        ? '卖出未成交 · 原持仓保留'
        : current.plan
          ? `${dayLabel(current.date)} 收盘信号 → ${dayLabel(current.nextBuy)} 09:30 买入`
          : current.move?.type === 'buy'
            ? `${dayLabel(current.buySignal)} 信号 → ${dayLabel(current.date)} 开盘 · 仅用本槽现金`
            : current.exiting !== undefined || current.move?.type === 'exit'
              ? '收盘前信号 → 当日 15:00 卖出'
              : current.time === '09:30'
                ? '前日信号 → 今日开盘；今日信号待收盘'
                : '收盘产生新信号 · 新排名不替换已有持仓'
    visual.story(root, index, headlines[index], bridge, current.blocked !== undefined ? 'blocked' : '')
    const order = current.move || current.plan,
      sellSlot = current.blocked ?? current.exiting,
      slot = order?.slot ?? sellSlot,
      code = order?.code || current.positions[slot],
      kind =
        current.blocked !== undefined
          ? 'blocked'
          : current.move
            ? current.move.type === 'buy'
              ? 'buy'
              : 'sell'
            : current.plan
              ? 'plan'
              : current.exiting !== undefined
                ? 'sell'
                : ''
    const source =
      kind === 'buy' || kind === 'plan'
        ? get(`capital-${kind === 'buy' ? 'prior' : 'today'}-signals`).querySelector(`[data-candidate="${code}"]`)
        : null
    visual.trade(
      root,
      svg,
      g,
      kind
        ? {
            kind,
            asset: slot,
            code,
            name: info[code].name,
            fraction: current.exiting !== undefined ? 1 : fraction,
            source,
            labels:
              kind === 'plan'
                ? ['买入信号', '等待次日开盘', `槽位 ${slot + 1} 待买`]
                : kind === 'buy'
                  ? ['前日买入信号', '今日开盘买入', `槽位 ${slot + 1} 持仓`]
                  : kind === 'blocked'
                    ? ['五粮液卖出', '跌停 × 未成交', '原持仓保留']
                    : ['五粮液卖出', current.exiting !== undefined ? '等待收盘' : '当日收盘卖出', '现金留原槽'],
          }
        : null,
    )
  }
  function sync() {
    get('capital-date').textContent = dayLabel(current.date)
    get('capital-date').setAttribute('datetime', current.date)
    const dateChange = get('capital-date-change'),
      changed = previous.date !== current.date
    dateChange.dataset.changed = String(changed)
    const message = changed
      ? `交易日${tradingDays.indexOf(current.date) < tradingDays.indexOf(previous.date) ? '回看' : '推进'}：${dayLabel(previous.date)} → ${dayLabel(current.date)} · 前日 / 当日信号随交易日更新`
      : `${dayLabel(current.date)} · ${current.time === '09:30' ? '开盘执行已有买入计划' : '收盘信号与估值'}`
    if (dateChange.textContent !== message) dateChange.textContent = message
    get('capital-time').textContent = current.time + (current.time === '09:30' ? ' · 开盘' : ' · 收盘')
    get('capital-count').textContent = index + 1 + ' / ' + frames.length
    get('capital-phase').textContent = current.phase
    get('capital-detail').textContent = current.detail
    get('capital-scrub').value = index
    get('capital-scrub').max = frames.length - 1
    get('capital-scrub').setAttribute(
      'aria-valuetext',
      `${index + 1} / ${frames.length}，${dayLabel(current.date)} ${current.time}，${current.phase}`,
    )
    get('capital-prev').disabled = index === 0
    get('capital-next').disabled = index === frames.length - 1
    get('capital-play').textContent = playing ? '暂停' : index === frames.length - 1 ? '重新播放' : '播放动画'
  }
  function save() {
    window.dispatchEvent(
      new CustomEvent('capital-animation-change', {
        detail: {
          mode: 'slot_broker',
          state: { step: index },
          summary: { 日期: current.date, 时刻: current.time, 步骤: index + 1 },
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
      elapsed = fraction * length()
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
    hold = setTimeout(() => go(index + 1, true), 1700)
  }
  function animate(now) {
    fraction = Math.min(1, (now - start + elapsed) / length())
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
    const displayedAssets = interpolatedAssets()
    previous = { ...current, assets: displayedAssets }
    index = Math.max(0, Math.min(frames.length - 1, next))
    current = frames[index]
    fraction = animated && !reduced.matches ? 0 : 1
    elapsed = 0
    start = performance.now()
    sync()
    draw()
    if (fraction < 1) raf = requestAnimationFrame(animate)
    else schedule()
    if (notify) save()
  }
  get('capital-play').addEventListener('click', () => {
    if (playing) {
      pause()
      save()
      return
    }
    playing = true
    if (index === frames.length - 1) go(0, false)
    else if (fraction < 1) {
      if (raf === null) {
        start = performance.now()
        raf = requestAnimationFrame(animate)
      }
      save()
    } else go(index + 1, true)
    sync()
  })
  get('capital-next').addEventListener('click', () => {
    pause()
    go(index + 1, true)
  })
  get('capital-prev').addEventListener('click', () => {
    pause()
    go(index - 1, false)
  })
  get('capital-scrub').addEventListener('input', (event) => {
    const next = Number(event.target.value)
    pause()
    go(next, false)
  })
  function restore(state) {
    if (!state || !Number.isInteger(state.step)) return
    pause()
    go(state.step, false, false)
  }
  window.capitalAnimations ||= {}
  window.capitalAnimations.slot_broker = { getState: () => ({ step: index }), restore, pause }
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
  new ResizeObserver(() => {
    if (root.getBoundingClientRect().width > 0) draw()
  }).observe(root)
  sync()
  draw()
})()
