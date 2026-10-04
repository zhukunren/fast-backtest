export const HISTORICAL_SCENARIOS = [
  { id: '2015', title: '杠杆牛转熊', start: '2015-06-12', end: '2015-09-02', note: '快速去杠杆与连续下跌' },
  { id: '2016', title: '熔断冲击', start: '2015-12-31', end: '2016-01-29', note: '年初急跌与交易中断' },
  { id: '2018', title: '贸易摩擦下行', start: '2018-01-26', end: '2019-01-03', note: '持续下行中的风险承受' },
  { id: '2021', title: '抱团股调整', start: '2021-02-10', end: '2021-03-25', note: '核心资产估值回落' },
  { id: '2024', title: '微盘流动性冲击', start: '2024-01-02', end: '2024-02-08', note: '小微盘集中回撤' },
] as const

export function scenarioCoverage(dates: string[], start: string, end: string) {
  const key = (value: string) => value.replaceAll('-', '').slice(0, 8)
  const startIndex = dates.findIndex((date) => key(date) >= key(start))
  let endIndex = dates.length - 1
  while (endIndex >= 0 && key(dates[endIndex]!) > key(end)) endIndex--
  const available = startIndex >= 0 && endIndex > startIndex
  const complete = available && key(dates[0]!) <= key(start) && key(dates.at(-1)!) >= key(end)
  return { startIndex, endIndex, available, label: available ? (complete ? '完整覆盖' : '部分覆盖') : '无足够数据' }
}
