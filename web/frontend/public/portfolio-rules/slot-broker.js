;(() => {
  const root = document.getElementById('slot-capital-review')
  const get = (id) => root.querySelector('#' + id),
    svg = get('capital-svg'),
    ns = 'http://www.w3.org/2000/svg'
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
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)'),
    scale = 5.8
  const money = (value) => value.toFixed(2),
    ease = (t) => t * t * (3 - 2 * t)
  const length = () => (current.move ? 1500 : 900)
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
  function rectangle(x, y, width, height, fill = 'transparent', stroke = 'none', parent = svg) {
    return node('rect', { x, y, width, height, fill, stroke, 'stroke-width': 1 }, undefined, parent)
  }
  function layout() {
    const width = Math.max(260, Math.floor(svg.clientWidth)),
      compact = width < 620
    if (compact) {
      const w = (width - 10) / 2,
        slotWidth = (width - 12) / 2
      return {
        width,
        compact,
        slotX: 0,
        plotWidth: width,
        gutter: width - 42,
        candidates: current.order
          .slice(0, 4)
          .map((code, i) => ({ code, x: (i % 2) * (w + 10), y: 73 + Math.floor(i / 2) * 54, w })),
        slots: [0, 1, 2, 3].map((i) => ({
          x: (i % 2) * (slotWidth + 12),
          w: slotWidth,
          base: 435 + Math.floor(i / 2) * 235,
        })),
        receipt: { x: 0, y: 441, w: width, h: 54 },
        height: 697,
      }
    }
    const candidateWidth = width * 0.29,
      slotX = candidateWidth + 34,
      plotWidth = width - slotX - 84,
      w = (plotWidth - 14) / 2
    return {
      width,
      compact,
      slotX,
      plotWidth,
      gutter: width - 42,
      candidates: current.order.map((code, i) => ({ code, x: 0, y: 73 + i * 52, w: candidateWidth })),
      slots: [0, 1, 2, 3].map((i) => ({ x: slotX + (i % 2) * (w + 14), w, base: 250 + Math.floor(i / 2) * 215 })),
      receipt: { x: slotX, y: 496, w: width - slotX, h: 79 },
      height: 593,
    }
  }
  function pointAlong(points, t) {
    const distances = points.slice(1).map((p, i) => Math.hypot(p.x - points[i].x, p.y - points[i].y))
    let d = t * distances.reduce((a, b) => a + b, 0)
    for (let i = 0; i < distances.length; i++) {
      if (d <= distances[i] || i === distances.length - 1) {
        const r = distances[i] ? Math.min(1, d / distances[i]) : 1
        return {
          x: points[i].x + (points[i + 1].x - points[i].x) * r,
          y: points[i].y + (points[i + 1].y - points[i].y) * r,
        }
      }
      d -= distances[i]
    }
    return points.at(-1)
  }
  function interpolatedAssets() {
    const t = ease(fraction)
    return current.assets.map((v, i) => previous.assets[i] + (v - previous.assets[i]) * t)
  }
  function draw() {
    const g = layout(),
      t = ease(fraction),
      moving = current.move && fraction < 1
    syncAction(moving)
    const assets = interpolatedAssets(),
      total = assets.reduce((a, b) => a + b, 0),
      average = total / 4
    const actual = current.positions.map((code, i) =>
      moving && current.move.slot === i ? previous.positions[i] : code,
    )
    svg.setAttribute('viewBox', `0 0 ${g.width} ${g.height}`)
    svg.style.height = g.height + 'px'
    svg.replaceChildren()
    svg.setAttribute('data-step', index)
    svg.setAttribute('data-date', current.date)
    svg.setAttribute('data-time', current.time)
    svg.setAttribute('data-active-group', current.activeGroup || '')
    svg.setAttribute('data-average', average)
    get('capital-summary').textContent = `组合资产 ${money(total)} 万 · 当前四等分参照 ${money(average)} 万 / 槽`
    node('title', { id: 'capital-title' }, `${dayLabel(current.date)} ${current.time} ${current.phase}`)
    node(
      'desc',
      { id: 'capital-desc' },
      current.detail +
        ' 面积按资产金额同比例显示。' +
        assets.map((v, i) => `槽位${i + 1} ${actual[i] || '现金'} ${money(v)}万元`).join('，'),
    )
    const opening = current.time === '09:30'
    text(0, 24, opening ? '当日观察池' : current.ranked ? '当日候选 / Top4' : '当日买入候选')
    text(
      0,
      46,
      dayLabel(current.date) + ' · ' + (opening ? '尚无收盘信号' : current.ranked ? '收盘排序' : '待收盘排序'),
      true,
      'start',
      true,
    )
    text(g.compact ? 0 : g.slotX, g.compact ? 223 : 24, '槽位资产（万元）')
    if (!g.compact && current.buySignal) {
      text(0, 418, '开盘买入计划来自', true, 'start', true)
      text(0, 439, dayLabel(current.buySignal) + ' 收盘', true, 'start', true)
    }
    const oldDisplay = g.compact ? previous.order.slice(0, 4) : previous.order
    g.candidates.forEach((c, rank) => {
      let old = oldDisplay.indexOf(c.code)
      if (old < 0) old = rank
      const oldX = g.compact ? (old % 2) * (c.w + 10) : 0,
        oldY = g.compact ? 73 + Math.floor(old / 2) * 54 : 73 + old * 52
      const x = oldX + (c.x - oldX) * t,
        y = oldY + (c.y - oldY) * t,
        selected = current.picked.includes(c.code),
        slot = current.pending.indexOf(c.code)
      const group = node('g', { 'data-candidate': c.code, 'data-candidate-date': current.date })
      rectangle(x, y, c.w, 47, selected ? 'var(--viz-series-1)' : 'var(--muted)', 'none', group).setAttribute(
        'fill-opacity',
        selected ? '.14' : '.65',
      )
      if (selected) rectangle(x, y, 3, 47, 'var(--viz-series-1)', 'none', group)
      text(x + 7, y + 18, current.ranked ? rank + 1 : '—', true, 'start', true, group)
      text(x + 23, y + 18, c.code, true, 'start', false, group)
      text(x + 7, y + 38, info[c.code].name, true, 'start', true, group)
      text(
        x + c.w - 8,
        y + 38,
        current.ranked ? `分数 ${96 - codes(current.date).indexOf(c.code) * 6}` : '分数 —',
        true,
        'end',
        true,
        group,
      )
      if (slot >= 0 && !(moving && current.move.code === c.code))
        text(x + c.w - 8, y + 18, '→' + (slot + 1), true, 'end', false, group)
    })
    if (g.compact) text(0, 201, '展示 4 只；代码随交易日更新', true, 'start', true)
    const backgrounds = node('g', { 'data-asset-fills': 'true' }),
      references = node('g', { 'data-references': 'true' }),
      labels = node('g', { 'data-slot-labels': 'true' })
    ;[...new Set(g.slots.map((s) => s.base))].forEach((base) => {
      const y = base - average * scale
      node(
        'line',
        {
          x1: g.slotX,
          y1: y,
          x2: g.slotX + g.plotWidth,
          y2: y,
          stroke: 'var(--muted-foreground)',
          'stroke-width': 1,
          'stroke-dasharray': '4 4',
          'stroke-opacity': 0.6,
          'data-average-line': average,
        },
        undefined,
        references,
      )
      if (!g.compact && !(moving && current.move.type === 'exit')) {
        text(g.slotX + g.plotWidth + 9, y - 5, '四等分', true, 'start', true, references)
        text(g.slotX + g.plotWidth + 9, y + 14, money(average) + '万', true, 'start', true, references)
      }
    })
    const targets = []
    g.slots.forEach((slot, i) => {
      const height = assets[i] * scale,
        y = slot.base - height,
        code = actual[i],
        isTarget = moving && current.move.slot === i
      const receiving = isTarget && current.move.type === 'buy',
        leaving = isTarget && current.move.type === 'exit',
        pending = receiving ? null : current.pending[i]
      const group = node(
        'g',
        {
          'data-slot': i + 1,
          'data-group': i < 2 ? 1 : 2,
          'data-holding': code || '',
          'data-pending': pending || '',
          'data-equity': assets[i],
          'data-cash': code ? 0 : assets[i],
        },
        undefined,
        backgrounds,
      )
      const labelGroup = node('g', { 'data-label-slot': i + 1 }, undefined, labels)
      const fill = code ? 'color-mix(in srgb, var(--viz-series-3) 18%, var(--background))' : 'var(--muted)'
      const rect = rectangle(slot.x, y, slot.w, height, fill, 'none', group)
      if (current.activeGroup === (i < 2 ? 1 : 2)) rect.setAttribute('stroke', 'var(--viz-series-1)')
      rect.setAttribute('data-asset-area', slot.w * height)
      rect.setAttribute('data-asset-rect', 'true')
      rect.setAttribute(
        'data-tooltip',
        `槽位 ${i + 1} · ${code ? info[code].name + ' ' + code : '现金'} · 资产 ${money(assets[i])} 万 · 四等分参照 ${money(average)} 万 · 较初始 ${((assets[i] / 25 - 1) * 100).toFixed(2)}%`,
      )
      if (!receiving)
        text(slot.x + 10, y + 20, `第${i < 2 ? '一' : '二'}组 · 槽位${i + 1}`, true, 'start', true, labelGroup)
      if (!receiving && !leaving)
        text(slot.x + 10, y + 43, code || (pending ? '待买 ' + pending : '现金'), true, 'start', false, labelGroup)
      if (!receiving && !(g.compact && leaving))
        text(slot.x + 10, y + 75, money(assets[i]) + ' 万', false, 'start', false, labelGroup)
      let status = '现金'
      if (current.blocked === i) status = '跌停，无法卖出'
      else if (leaving) status = '收盘卖出中'
      else if (current.exiting === i) status = '当日收盘待卖出'
      else if (receiving) status = '开盘买入进行中'
      else if (pending) status = `待买 ${dayLabel(current.nextBuy)} 09:30`
      else if (code)
        status =
          current.time === '09:30'
            ? current.move?.type === 'buy' && current.move.slot === i
              ? '开盘买入成交'
              : '继续持仓'
            : `本日 ${assets[i] >= current.dayBase[i] ? '+' : ''}${((assets[i] / current.dayBase[i] - 1) * 100).toFixed(2)}%`
      else if (i >= 2 && tradingDays.indexOf(current.date) < 2) status = '第二组尚未建仓'
      if (!receiving && !(g.compact && leaving)) text(slot.x + 10, y + 102, status, true, 'start', true, labelGroup)
      if (current.blocked === i)
        node(
          'circle',
          { cx: slot.x + slot.w - 13, cy: y + 15, r: 5, fill: 'var(--destructive)' },
          undefined,
          labelGroup,
        )
      targets.push({ x: slot.x + slot.w * 0.5, y: y + 43, top: y, slot })
    })
    const collector = g.receipt,
      completed = current.receipt && !(moving && current.move.type === 'exit')
    if (!g.compact) rectangle(collector.x, collector.y, collector.w, collector.h, 'transparent', 'var(--border)')
    text(collector.x + 10, collector.y + (g.compact ? 14 : 21), '卖出成交记录', true, 'start', true)
    if (completed) {
      text(collector.x + 10, collector.y + (g.compact ? 36 : 43), '000858.SZ · T+3 15:00 收盘卖出', true)
      if (!g.compact) text(collector.x + 10, collector.y + 64, '槽位 2 保留现金 20.25 万', true, 'start', true)
    } else if (!(moving && current.move.type === 'exit'))
      text(collector.x + 10, collector.y + (g.compact ? 36 : 48), '资金留在原槽位，不重新平分', true, 'start', true)
    if (current.move) {
      const move = current.move,
        target = targets[move.slot]
      let points,
        color = move.type === 'exit' ? 'var(--viz-series-3)' : 'var(--viz-series-1)'
      if (move.type === 'exit') {
        const origin = target
        points = g.compact
          ? [origin, { x: origin.x, y: collector.y + 34 }]
          : [
              origin,
              { x: g.gutter, y: origin.y },
              { x: g.gutter, y: collector.y + 42 },
              { x: collector.x + collector.w * 0.5, y: collector.y + 42 },
            ]
      } else {
        // Buy with this slot's cash; today's observation pool is not the signal source.
        points = [{ x: target.x, y: target.slot.base - 22 }, target]
      }
      if (moving) {
        const d = points.map((p, i) => `${i ? 'L' : 'M'} ${p.x} ${p.y}`).join(' ')
        node('path', {
          d,
          fill: 'none',
          stroke: color,
          'stroke-width': 1.6,
          'stroke-linejoin': 'round',
          'stroke-opacity': 0.7,
          'data-motion-path': move.type,
        })
        const p = pointAlong(points, t),
          bubble = node('g', {
            'data-moving-stock': move.code,
            'data-motion': move.type,
            transform: `translate(${p.x},${p.y})`,
          })
        rectangle(-47, -23, 94, 46, 'var(--background)', 'none', bubble)
        rectangle(-47, -23, 94, 46, color, 'none', bubble).setAttribute('fill-opacity', '.3')
        text(0, -4, move.code, true, 'middle', false, bubble)
        text(0, 14, move.type === 'buy' ? '开盘买入' : '收盘卖出', true, 'middle', false, bubble)
      }
    }
  }
  function sync() {
    get('capital-date').textContent = dayLabel(current.date)
    get('capital-date').setAttribute('datetime', current.date)
    const dateChange = get('capital-date-change'),
      changed = previous.date !== current.date
    dateChange.dataset.changed = String(changed)
    const message = changed
      ? `交易日${tradingDays.indexOf(current.date) < tradingDays.indexOf(previous.date) ? '回看' : '推进'}：${dayLabel(previous.date)} → ${dayLabel(current.date)} · 今日观察池随交易日更新`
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
    fraction = animated && !reduced.matches && current.blocked === undefined ? 0 : 1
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
