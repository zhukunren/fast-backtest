# AI Strategy Factory

本文档面向 Codex 和其它仓库内 AI 代理，说明本项目的真实工作方式：
用户用自然语言给出策略目标，AI 在模板约束下生成策略模块，运行回测和验证，
再迭代改进，直到产出可复现的候选策略或明确说明未找到合格结果。

这不是投资建议系统，也不是实盘交易入口。本文只描述本仓库内的日线回测研究闭环。

## 1. 核心定位

本项目的主要使用方式是：

```text
自然语言目标
-> 读取模板和约束
-> 生成 strategy_library/generated/ 策略模块
-> 静态检查
-> 回测
-> 读取指标和产物
-> 调整策略
-> 重复，直到满足目标或停止条件触发
```

典型用户请求：

```text
我需要一个 2024 至今回测收益率 >300%，最大回撤 <30%，胜率 <30% 的策略。
```

AI 必须把这类请求转换成可验证的回测约束，而不是直接给出未经复现的策略结论。

## 2. 首读文件

每次开始策略生成任务前，优先读取：

1. `AGENTS.md`
2. `docs/handbook.md`
3. `docs/agent/AI_STRATEGY_FACTORY.md`
4. `docs/agent/RUNBOOK.md`
5. `strategies/templates/README.md`
6. `strategies/templates/template.py`
7. `docs/strategy_field_dictionary.md`
8. `docs/validation/strategy_validation.md`
9. `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`

如果任务涉及 Web 策略库，再读取：

1. `web/README.md`
2. 目标 `web/strategy_library/<name>/config.ini`
3. 目标 `web/strategy_library/<name>/strategy.py`

## 3. 用户目标解析

AI 收到自然语言目标后，先把它归一成结构化约束。

常见字段：

| 用户说法 | 结构化含义 |
| --- | --- |
| `2024 至今` | `start_time=20240101`，`end_time` 使用当前可用数据末日或用户指定日期 |
| `收益率 >300%` | 总收益率大于 300%，等价于最终净值大于 4.0，具体以项目输出指标为准 |
| `最大回撤 <30%` | `max_drawdown < 0.30` 或报告中的同等口径 |
| `胜率 <30%` | 交易胜率低于 30%，必须确认指标来自已完成回测 |
| `尽量少交易` | 增加交易次数上限或作为次级偏好 |
| `适合创业板/科创板/主板` | 转换为股票池、板块约束或策略过滤条件 |
| `要稳健` | 追加分段年份、固定切片、交易次数和异常成交检查 |

若用户没有指定日期，默认不要臆造优秀窗口。应优先使用项目默认配置或明确说明采用的窗口。

## 4. 策略生成边界

AI 默认只在以下目录创建或修改候选策略：

```text
strategy_library/generated/
```

策略必须从 `strategies/templates/template.py` 的契约出发，遵守：

- 模块必须导出 `class Strategy(BaseStrategy)`。
- 只编辑模板允许编辑的区域、`STRATEGY_META`、`STRATEGY_SEMANTICS`、`STRATEGY_DESCRIPTION` 和 `STRATEGY_LIMITS`。
- rolling、shift、pct_change 之前必须按 `trade_date` 升序排序。
- 禁止未来函数，包括 `shift(-1)`、负周期 `pct_change`、居中 rolling、用 t+1 价格决定 t 日信号。
- 策略只输出原始入场/出场意图和排序字段，不自建交易状态机。
- 不手写 `direction`、`buy_signal_raw`、`sell_signal_raw`、`buy_signal`、`sell_signal`。
- `STRATEGY_META["sort_spec"]` 引用的列必须由策略返回，且可排序、NaN 已处理。
- 需要横截面排名时，通过 `market_rank_specs` 声明，不在单票 `trade_function()` 里假装拥有全市场截面。

默认不写入：

- `strategy_library/validated/`
- `strategy_library/builtin/`
- 回测主链、撮合逻辑、净值逻辑、数据读取逻辑

除非用户明确要求修改框架，否则达成指标只能通过策略模块迭代完成。

## 5. 推荐执行闭环

### 5.1 建立候选

1. 选择一个描述性文件名，例如：

```text
strategy_library/generated/codex_2024_plus_low_winrate_breakout.py
```

2. 从模板复制结构，填充：

- `STRATEGY_META`
- `STRATEGY_SEMANTICS`
- `STRATEGY_DESCRIPTION`
- 可编辑策略逻辑

3. 保持策略名、描述、排序字段和真实逻辑一致。

### 5.2 静态检查

```powershell
python tools/strategy_static_check.py strategy_library/generated/codex_2024_plus_low_winrate_breakout.py
```

若失败，先修复模板契约、字段、未来函数、排序和导出问题，不要直接进入回测。

### 5.3 最小 smoke

```powershell
python tools/strategy_backtest_smoke.py strategy_library.generated.codex_2024_plus_low_winrate_breakout --no-web
```

用途：

- 验证策略能导入；
- 验证最小 V1 回测链路能跑通；
- 提前暴露字段缺失、NaN、排序列缺失和信号列问题。

### 5.4 目标窗口回测

推荐先使用 agent runtime 的结构化入口：

```powershell
python -m integrations.agent_runtime.cli backtest `
  --module strategy_library.generated.codex_2024_plus_low_winrate_breakout `
  --start-time 20240101 `
  --end-time 20260623 `
  --pack `
  --record-memory
```

如果当前任务使用主项目默认配置，也可以：

```powershell
$env:STRATEGY_MODULE="strategy_library.generated.codex_2024_plus_low_winrate_breakout"
python main.py
```

回测完成后，优先读取结构化摘要，再读日志和明细。

### 5.5 读取产物

优先顺序：

1. `output/agent_runs/<run_id>/summary.json`
2. `output/agent_runs/<run_id>/metrics.json`
3. `output/agent_runs/<run_id>/validation_summary.json`
4. `output/run_meta/<run_id>.json`
5. `output/logs/backtest_<run_id>.log`
6. 必要时再读取交易明细、净值曲线和 daily holdings

AI 每轮必须记录：

- 策略模块路径；
- 回测窗口；
- 总收益率或最终净值；
- 最大回撤；
- 胜率；
- 交易次数；
- 是否满足用户硬约束；
- 本轮失败的主要原因；
- 下一轮要修改的具体逻辑。

### 5.6 固定切片检查

涉及排序、TopN、合并、交易逻辑或候选漂移时，补跑：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

若需要把结果作为 promotion evidence：

```powershell
python tools/check_topn_slice.py `
  --date 2025-05-16 `
  --top 10 `
  --json-out output/agent_evidence/topn_slice_2025-05-16.json
```

## 6. 迭代策略

每轮迭代只改有明确假设的部分，避免随机堆指标。

常见调整方向：

| 回测问题 | 优先调整 |
| --- | --- |
| 收益不足 | 强化排序因子、提高趋势确认、扩大候选池、放宽入场门槛 |
| 回撤过大 | 增加市场择时、降低持仓数量、强化止损/出场、避开高波动衰退段 |
| 胜率过高但用户要求低胜率 | 允许少数大波段、降低小额止盈频率、让出场更依赖趋势破坏 |
| 交易太少 | 放宽流动性或形态过滤，降低信号阈值 |
| 交易太多 | 增加入场间隔、提高确认阈值、延长趋势过滤窗口 |
| TopN 候选异常 | 检查 `score`、NaN、排序方向和市场 rank 注入列 |
| 策略跑不动 | 先降复杂度，减少 groupby/rolling 重复计算，检查 panel fast path 是否必要 |

不要把一次指标偶然达标视为最终结果。满足硬约束后，至少做一次复核：

- 重新跑同一命令确认可复现；
- 查看交易次数是否过低；
- 查看胜率、收益、回撤是否来自有效交易；
- 检查日志中是否有大量缺行情、缺 next bar、停牌或异常成交警告；
- 必要时做年份分段或固定切片检查。

## 7. 停止条件

可以继续自动迭代的情况：

- 回测完成但收益、回撤、胜率未达标；
- 静态检查失败且原因属于策略模块内可修复问题；
- 目标指标接近达标，且下一步调整假设明确；
- 日志显示字段缺失、排序列缺失、NaN 或阈值尺度错误。

应停止并说明原因的情况：

- 需要修改回测成交语义或数据管线才能继续；
- 用户目标互相冲突或当前指标口径无法验证；
- 可用数据不覆盖用户指定窗口；
- 多轮迭代后没有稳定改进，继续搜索只是在过拟合；
- 用户要求把候选晋级到 `validated` 或 `builtin`，需要人工确认。

## 8. 晋级和交付

候选策略默认停留在：

```text
strategy_library/generated/
```

如果用户要求沉淀为正式候选，先做 guarded promotion dry run：

```powershell
python -m integrations.agent_runtime.cli promote `
  --module strategy_library.generated.codex_2024_plus_low_winrate_breakout `
  --run-ref <run_id>
```

只有用户明确批准，且命令带 `--approved --execute`，才能写入 `strategy_library/validated/`。

最终交付必须包含：

- 策略模块路径；
- 回测窗口；
- 核心指标；
- 是否满足每条用户约束；
- 复现命令；
- 关键产物路径；
- 已知风险和不适用场景。

推荐最终摘要格式：

```text
策略: strategy_library.generated.<module>
窗口: 20240101-20260623
结果: 收益率 X%，最大回撤 Y%，胜率 Z%，交易 N 笔
约束: 收益率 >300% 通过/失败；最大回撤 <30% 通过/失败；胜率 <30% 通过/失败
复现: <command>
产物: output/agent_runs/<run_id>/
备注: <主要风险>
```

## 9. 诚实性要求

AI 必须区分三类结论：

- 已回测验证：有命令、产物和指标。
- 合理推断：来自日志、代码或指标的解释，但不是直接指标。
- 未验证：尚未运行或缺少产物，不能包装成结果。

禁止：

- 虚构收益、回撤、胜率或交易次数；
- 只凭策略逻辑声称满足目标；
- 把失败回测描述成达标；
- 隐藏数据窗口、样本过短、交易次数过少的问题；
- 为达成指标修改成交、净值、数据或验证逻辑，除非用户明确要求框架开发。

## 10. 最小示例

用户请求：

```text
生成一个 2024 至今回测收益率 >300%，最大回撤 <30%，胜率 <30% 的策略。
```

AI 执行：

```text
1. 读取本文件、模板和字段字典。
2. 新建 strategy_library/generated/codex_2024_plus_low_winrate_breakout.py。
3. 运行 strategy_static_check。
4. 运行 strategy_backtest_smoke。
5. 运行 20240101 至当前数据末日的 backtest。
6. 读取 summary/metrics/log。
7. 不达标则基于失败原因修改策略并回到第 3 步。
8. 达标后复跑确认，并输出路径、指标、命令和风险。
```

