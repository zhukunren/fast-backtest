export type PortfolioEngineId = 'slot_broker' | 'slot' | 'broker' | 'legacy' | 'fixed_rebalance' | 'target_weight'

export interface EngineChoice {
  id: string
  label: string
  modes?: string[]
}

export interface SlotStep {
  title: string
  stocks: (string | null)[]
  hint: string
  event: string
  detail: string
  returns?: string[]
}

export interface WeightStep {
  title: string
  target: number[]
  actual: number[]
  event: string
  detail: string
}

interface Explanation {
  contract: string
  choice: string
  steps: (SlotStep | WeightStep)[]
}

const slotSteps: SlotStep[] = [
  {
    title: '起点 · 四个空槽',
    stocks: [null, null, null, null],
    hint: '等待信号',
    event: '尚无订单',
    detail: '资金尚未投入；两组各有两个槽位。',
  },
  {
    title: '第 1 个执行日 · 第一组入场',
    stocks: ['A', 'B', null, null],
    hint: '选入 A、B',
    event: '买入 A、B：已成交',
    detail: '第一组入场后，第二组仍保留资金。',
  },
  {
    title: '第 2 个执行日 · 第二组入场',
    stocks: ['A', 'B', 'C', null],
    hint: '选入 C；另一个槽位无候选',
    event: '买入 C：已成交',
    detail: '没有合格候选的槽位继续保留现金。',
  },
  {
    title: '换仓信号 · 准备 A 换 D',
    stocks: ['A', 'B', 'C', null],
    hint: '计划卖 A，再买 D',
    event: '换仓待执行',
    detail: '换仓计划产生时，账户仍持有 A。',
  },
  {
    title: '执行受阻 · A 跌停无法卖出',
    stocks: ['A', 'B', 'C', null],
    hint: 'A 保留；D 尚未买入',
    event: '卖出 A：受阻 · 买入 D：等待',
    detail: '示例中卖出受阻，原持仓保留，替换股票等待。',
  },
  {
    title: '后续执行日 · 完成替换',
    stocks: ['D', 'B', 'C', null],
    hint: 'A → D',
    event: '卖出 A、买入 D：已成交',
    detail: '原股票成功退出后，再完成新股票的买入。',
  },
]

const legacySteps: SlotStep[] = [
  {
    title: '起点 · 读取信号与行情',
    stocks: [null, null, null, null],
    hint: '历史信号 + 对应行情',
    event: '各槽位历史收益率',
    returns: ['—', '—', '—', '—'],
    detail: '读取历史信号与对应行情，准备计算交易分段。',
  },
  {
    title: '分配槽位 · 第一组',
    stocks: ['A', 'B', null, null],
    hint: '分配 A、B',
    event: '各槽位历史收益率',
    returns: ['0%', '0%', '—', '—'],
    detail: '将入选股票分配到第一组槽位。',
  },
  {
    title: '分配槽位 · 第二组',
    stocks: ['A', 'B', 'C', null],
    hint: '分配 C；保留空槽',
    event: '各槽位历史收益率',
    returns: ['0%', '0%', '0%', '—'],
    detail: '第二组继续分配，没有候选的槽位保留为空。',
  },
  {
    title: '持仓区间 · 计算分段收益',
    stocks: ['A', 'B', 'C', null],
    hint: '按历史行情计算',
    event: '各槽位历史收益率',
    returns: ['+4%', '−2%', '+1%', '—'],
    detail: '计算各持仓区间的历史收益率。',
  },
  {
    title: '换仓区间 · 更新交易分段',
    stocks: ['D', 'B', 'C', null],
    hint: 'A 的分段结束；D 的分段开始',
    event: '各槽位历史收益率',
    returns: ['+6%', '−1%', '+3%', '—'],
    detail: '股票替换后，继续衔接各槽位的交易分段。',
  },
  {
    title: '合并 · 得到组合曲线',
    stocks: ['D', 'B', 'C', null],
    hint: '对齐交易日，合并槽位曲线',
    event: '组合净值曲线',
    returns: ['分段曲线', '分段曲线', '分段曲线', '空槽'],
    detail: '合并各槽位的历史分段收益，形成组合曲线。',
  },
]

const fixedSteps: WeightStep[] = [
  {
    title: '配置 · 目标权重固定',
    target: [60, 40, 0, 0],
    actual: [0, 0, 0, 100],
    event: '用户设置：A 60% / B 40%',
    detail: '固定权重来自用户配置，无需生成选股策略。',
  },
  {
    title: '首次调仓 · 按目标配置',
    target: [60, 40, 0, 0],
    actual: [60, 40, 0, 0],
    event: '首次买入完成',
    detail: '示例假定成交成功，实际配比达到目标。',
  },
  {
    title: '月中 · 市场价格改变',
    target: [60, 40, 0, 0],
    actual: [66, 34, 0, 0],
    event: 'A 上涨较多，实际权重漂移',
    detail: '股票仍为 A、B，目标配比没有改变。',
  },
  {
    title: '月末 · 等待调仓日',
    target: [60, 40, 0, 0],
    actual: [66, 34, 0, 0],
    event: '未到下次调仓时点',
    detail: '按示例月频设置，权重偏离不会立即触发再平衡。',
  },
  {
    title: '下月调仓日 · 恢复目标',
    target: [60, 40, 0, 0],
    actual: [60, 40, 0, 0],
    event: '减持 A、增持 B',
    detail: '示例假定成交成功，恢复 60% / 40% 的固定配比。',
  },
  {
    title: '继续运行 · 目标保持不变',
    target: [60, 40, 0, 0],
    actual: [60, 40, 0, 0],
    event: '等待下一次周期再平衡',
    detail: '每轮使用相同目标；可按日、周或月安排调仓。',
  },
]

const dynamicSteps: WeightStep[] = [
  {
    title: '第 1 日收盘后 · 生成目标',
    target: [40, 30, 0, 30],
    actual: [0, 0, 0, 100],
    event: '等待下一交易日开盘',
    detail: '收盘后生成目标，此时账户仍为现金。',
  },
  {
    title: '第 2 日开盘 · 执行目标',
    target: [40, 30, 0, 30],
    actual: [40, 30, 0, 30],
    event: '买入 A、B：已成交',
    detail: '执行发生在下一交易日开盘，不使用当天收盘信息。',
  },
  {
    title: '第 2 日收盘后 · 更新目标',
    target: [20, 0, 30, 50],
    actual: [40, 30, 0, 30],
    event: '等待下一交易日开盘',
    detail: '策略改变配比，当前实际持仓尚未改变。',
  },
  {
    title: '第 3 日开盘 · 卖出 A 受阻',
    target: [20, 0, 30, 50],
    actual: [40, 0, 30, 30],
    event: '卖 B、买 C 成功；A 跌停未能减持',
    detail: '实际 A 40% 与现金 30%，仍偏离 A 20% 与现金 50% 的目标。',
  },
  {
    title: '第 3 日收盘后 · 再次决策',
    target: [20, 0, 30, 50],
    actual: [40, 0, 30, 30],
    event: '读取实际账户，继续给出相同目标',
    detail: '下一轮决策依据实际账户，而不是假定上轮全部成交。',
  },
  {
    title: '第 4 日开盘 · 减持成功',
    target: [20, 0, 30, 50],
    actual: [20, 0, 30, 50],
    event: 'A 减持完成，现金增加',
    detail: '本例后续成交成功，实际持仓达到目标配比。',
  },
]

export const portfolioExplanations: Record<PortfolioEngineId, Explanation> = {
  slot_broker: {
    contract: '示例：2 组 × 每组 2 个槽位 · 初始资金 100 万元 · 每槽初始 25 万元',
    choice: '需要按槽位管理资金，并查看汇总订单、成交与受阻记录时，可选择此方式。',
    steps: slotSteps,
  },
  slot: {
    contract: '示例：2 组 × 每组 2 个槽位 · 初始资金 100 万元 · 每槽初始 25 万元',
    choice: '关注每个槽位的现金、持仓与组合净值时，可选择此方式。',
    steps: slotSteps,
  },
  broker: {
    contract: '示例：信号选择仍受 2 × 2 槽位约束 · 资金统一由组合账户管理',
    choice: '需要共享组合现金、处理部分成交并查看账户账本时，可选择此方式。',
    steps: slotSteps,
  },
  legacy: {
    contract: '示例：2 组 × 每组 2 个槽位 · 展示分段收益率的计算与合并',
    choice: '需要使用历史分段收益率口径做研究对照时，可选择此方式。',
    steps: legacySteps,
  },
  fixed_rebalance: {
    contract: '示例：用户配置 A 60% / B 40% · 每月再平衡',
    choice: '已经确定股票和配比，希望按周期恢复配比时，可选择此方式。',
    steps: fixedSteps,
  },
  target_weight: {
    contract: '无槽位 · 收盘后决策 → 次日开盘执行 · 遵守 T+1',
    choice: '希望策略主动改变股票配比、总仓位与现金比例时，可选择此方式。',
    steps: dynamicSteps,
  },
}

export function isPortfolioEngine(id: string): id is PortfolioEngineId {
  return Object.hasOwn(portfolioExplanations, id)
}
