export interface CapitalFrame {
  date: string
  time: string
  phase: string
  positions: readonly (string | null)[]
  assets: readonly number[]
  order: readonly string[]
  ranked: boolean
  picked: readonly string[]
  pending: readonly (string | null)[]
  dayBase: readonly number[]
  detail: string
  nextBuy?: string
  buySignal?: string
  bought?: readonly string[]
  exiting?: number
  blocked?: number
  move?: { type: 'enter' | 'exit'; code: string; slot: number }
  receipt?: { code: string; date: string; time: string; cash: number }
}

// Real tickers and trading dates; all signals, prices, assets and fills are illustrative.
const batches: Record<string, [string, string][]> = {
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
const codes = (date: string) => batches[date]!.map(([code]) => code)
const first = ['600519.SH', '000858.SZ', '600036.SH', '000333.SZ'] as const,
  empty = [null, null, null, null],
  vacant = [first[0], null, first[2], first[3]]
const initial = [25, 25, 25, 25],
  close19 = [27.5, 22.5, 26.25, 23.75],
  close20 = [30, 20.25, 28, 24],
  close21 = [32, 20.25, 29, 25],
  close22 = [33, 21.2625, 28, 24]
const weekdays: Record<string, string> = {
  '2025-05-16': '周五',
  '2025-05-19': '周一',
  '2025-05-20': '周二',
  '2025-05-21': '周三',
  '2025-05-22': '周四',
}
const receipt = { code: '000858.SZ', date: '2025-05-21', time: '15:00', cash: 20.25 }
const create = (
  date: string,
  time: string,
  phase: string,
  positions: CapitalFrame['positions'],
  assets: CapitalFrame['assets'],
  options: Partial<CapitalFrame> = {},
): CapitalFrame => ({
  date,
  time,
  phase,
  positions,
  assets,
  detail: '',
  order: codes(date),
  ranked: time === '15:00',
  picked: time === '15:00' ? codes(date).slice(0, 4) : [],
  pending: empty,
  dayBase: assets,
  ...options,
})
export const capitalFrames: readonly CapitalFrame[] = [
  create('2025-05-16', '15:00', '收集当日买入信号', empty, initial, {
    order: [first[2], codes('2025-05-16')[5]!, first[0], first[1], codes('2025-05-16')[4]!, first[3]],
    ranked: false,
    picked: [],
    detail: '四个槽位先各分到 25 万现金，此时还没有股票持仓。',
  }),
  create('2025-05-16', '15:00', '当日候选按分数排序', empty, initial, {
    picked: [],
    detail: '只用 5 月 16 日收盘信号排序，资金仍留在四个空槽位。',
  }),
  create('2025-05-16', '15:00', '选入当日 Top4', empty, initial, {
    detail: '排名决定买入计划，槽位决定容量；每个槽位初始资金为 25 万。',
  }),
  create('2025-05-16', '15:00', '600519.SH → 槽位 1 的买入计划', empty, initial, {
    pending: [first[0], null, null, null],
    nextBuy: '2025-05-19',
    move: { type: 'enter', code: first[0], slot: 0 },
    detail: '计划进入槽位 1，实际资产仍是该槽位的 25 万现金。',
  }),
  create('2025-05-16', '15:00', '000858.SZ → 槽位 2 的买入计划', empty, initial, {
    pending: [first[0], first[1], null, null],
    nextBuy: '2025-05-19',
    move: { type: 'enter', code: first[1], slot: 1 },
    detail: '五粮液排第 2，分配到槽位 2，等待下一交易日开盘。',
  }),
  create('2025-05-16', '15:00', '600036.SH → 槽位 3 的买入计划', empty, initial, {
    pending: [first[0], first[1], first[2], null],
    nextBuy: '2025-05-19',
    move: { type: 'enter', code: first[2], slot: 2 },
    detail: '招商银行的计划进入第二组；每个槽位独立保管自己的资金。',
  }),
  create('2025-05-16', '15:00', '000333.SZ → 槽位 4 的买入计划', empty, initial, {
    pending: first,
    nextBuy: '2025-05-19',
    move: { type: 'enter', code: first[3], slot: 3 },
    detail: '四个槽位都有待买入计划，仍不会在信号日直接买入。',
  }),
  create('2025-05-19', '09:30', '执行 05-16 的买入计划，今日候选已更新', first, initial, {
    buySignal: '2025-05-16',
    bought: first,
    detail: '开盘买入来自周五的计划；左侧换成周一的新候选，尚未使用周一收盘分数。',
  }),
  create('2025-05-19', '15:00', '价格涨跌，四个槽位面积开始分化', first, close19, {
    dayBase: initial,
    detail: '同样从 25 万起步，涨跌后变为 27.50、22.50、26.25、23.75 万，不重新平分资金。',
  }),
  create('2025-05-20', '15:00', '新一日、新候选，各槽位继续按行情估值', first, close20, {
    dayBase: close19,
    detail: '组合资产 102.25 万，平均参照为 25.56 万；槽位 2 只有自己的 20.25 万。',
  }),
  create('2025-05-20', '15:00', '000858.SZ 出现卖出信号', first, close20, {
    dayBase: close19,
    exiting: 1,
    detail: '卖出时点是卖出信号日的收盘；当前实际持仓还未退出。',
  }),
  create('2025-05-20', '15:00', '教学情景：000858.SZ 跌停，无法卖出', first, close20, {
    dayBase: close19,
    blocked: 1,
    detail: '跌停，无法卖出。股票留在槽位 2，资产 20.25 万；只提示状态，不播放受阻动画。',
  }),
  create('2025-05-21', '15:00', '今日候选再次更新，重新出现卖出信号', first, close21, {
    dayBase: close20,
    exiting: 1,
    detail: '今日候选是新一批代码；组合资产 106.25 万，四等分参照 26.56 万不是每槽实际余额。',
  }),
  create('2025-05-21', '15:00', '收盘卖出 000858.SZ，资金留在槽位 2', vacant, close21, {
    dayBase: close20,
    receipt,
    move: { type: 'exit', code: first[1], slot: 1 },
    detail: '股票移出后，槽位 2 留下 20.25 万现金，面积不变，其他槽位不划钱过来。',
  }),
  create('2025-05-21', '15:00', '601012.SH 的计划进入已释放的槽位 2', vacant, close21, {
    dayBase: close20,
    receipt,
    pending: [null, '601012.SH', null, null],
    nextBuy: '2025-05-22',
    move: { type: 'enter', code: '601012.SH', slot: 1 },
    detail: '隆基绿能沿用槽位 2 的 20.25 万，不按当前平均 26.56 万重新分配。',
  }),
  create(
    '2025-05-22',
    '09:30',
    '执行昨日计划，601012.SH 开盘买入',
    [first[0], '601012.SH', first[2], first[3]],
    close21,
    {
      dayBase: close21,
      receipt,
      buySignal: '2025-05-21',
      bought: ['601012.SH'],
      detail: '今日候选又换了新代码；实际开盘仍执行昨日计划，槽位 2 用自己的 20.25 万买入。',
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
      detail: '槽位 2 从 20.25 万涨到 21.26 万；当前平均是 26.57 万，它不会自动补齐到平均值。',
    },
  ),
]

export const capitalStockName = (code: string) => info[code]?.name ?? code
export const capitalScore = (date: string, code: string) => 96 - codes(date).indexOf(code) * 6
export const capitalWeekday = (date: string) => weekdays[date] ?? ''
