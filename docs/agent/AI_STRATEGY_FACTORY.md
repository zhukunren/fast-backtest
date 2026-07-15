# AI Strategy Factory

> **Codex-only 说明（2026-07-14）。** Codex 是本项目唯一主动 agent，当前命令、
> campaign、sealed holdout 和引擎可比性合同以 `docs/agent/CODEX_ONLY_WORKFLOW.md`
> 为准。本文保留模板与迭代背景；其中其他 agent、OpenClaw、MCP 或
> `agent_runtime` 的主动工作流描述均已废弃。

本文档面向 Codex，说明本项目的真实工作方式：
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

Codex 是本项目的 agent 核心，不是只会消费模板或 JSON 的外部黑盒。Codex 可以阅读完整源码、策略模板、运行日志、CSV 明细、run metadata、协议产物和回测结果。`output/agent_strategy_runs/` 下的 JSON 只提供稳定事实索引和可复现摘要，不能替代源码和明细产物分析。

## 2. 首读文件

每次开始策略生成任务前，优先读取：

1. `AGENTS.md`
2. `docs/handbook.md`
3. `docs/agent/AI_STRATEGY_FACTORY.md`
4. `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md`
5. `docs/agent/RUNBOOK.md`
6. `strategies/templates/README.md`
7. `strategies/templates/template.py`
8. `docs/strategy_field_dictionary.md`
9. `docs/validation/strategy_validation.md`
10. `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`

如果任务涉及 Web 策略库，再读取：

1. `web/README.md`
2. 目标 `web/strategy_library/<name>/config.ini`
3. 目标 `web/strategy_library/<name>/strategy.py`

### 2.1 最小项目地图

AI 生成策略时只需要先掌握以下操作地图；完整目录说明以 `docs/handbook.md` 为准。

| 路径 | AI 任务中的用途 |
| --- | --- |
| `strategy_library/generated/` | 默认写入候选策略，只放未晋级策略 |
| `strategy_library/validated/` | 人工确认后的正式候选，不能自动写入 |
| `strategy_library/builtin/` | 内置基线策略，不能为追指标随意修改 |
| `strategies/templates/template.py` | 生成策略的主模板和运行时契约 |
| `strategies/templates/README.md` | 模板使用说明、自检清单和禁止事项 |
| `docs/strategy_field_dictionary.md` | 策略可依赖字段、单位、rank 和市场宽度口径 |
| `config/config.ini` / `config/config.local.ini` | 主项目配置；AI 高频回测不要修改这些文件，不创建 `config.ini.ini` |
| `tools/agent_strategy_backtest.py` | agent 单候选策略回测默认入口：静态检查、override 主链回测、结构化结果 |
| `main.py` | 人工直接运行完整项目的主入口；agent runner 底层复用同一条主链 |
| `output/agent_strategy_runs/` | `agent_strategy_backtest.py` 的 request、overrides、metrics、contract、protocol、objective 和 summary |
| `output/run_meta/` | 直接运行 `main.py` 时的回测元信息、配置快照和状态 |
| `output/logs/` | 直接运行 `main.py` 时的回测日志 |
| `output/pipeline/` | 信号、净值、成交、持仓等主链产物 |
| `output/agent_runs/` | `agent_runtime --pack` 生成的结构化 run pack |

默认不要修改：

- `backtest/`：撮合、状态机、TopN、组合、净值和指标主链。
- `data/`：行情、交易日历、股票池和 panel 读取。
- `trading/`：A 股市场规则和信号 guardrails。
- `core/`：日志、异常、缓存、schema 和运行元数据基础设施。
- `config/`：除非任务明确要求框架配置变更。

### 2.2 回测执行链路

AI 运行真实策略回测时，应把 `main.py` 理解为主项目 V1 session 入口，而不是一个薄脚本替代品：

```text
main.py
-> app.run_application()
-> app.backtest_session_service.run_backtest_session()
-> app.runtime_bootstrap_service.RuntimeBootstrapService
-> strategies.load_strategy()
-> strategy_library.generated.<module>.Strategy
-> backtest.orchestration.run_backtest()
-> BacktestOrchestrator -> SignalDecisionPipeline
-> backtest.engine_batch.run_backtest_all_stocks()
-> strategy.trade_function(df)
-> signal pipeline / TopN
-> Decision -> engine preset -> EngineResult -> RunResult
-> output/run_meta + logs + pipeline artifacts
```

关键含义：

- 策略模块只负责生成原始信号、排序字段和声明元信息。
- 批量股票回测由 `engine_batch` 统一调度，并按 `[joblib] n_jobs` / `N_JOBS` 使用主链并行能力。
- 买卖执行、T+1、停牌、无量、涨跌停、成本、组合净值和风控不应在策略模块中重写。
- 回测结果必须从落盘产物、run metadata 和日志中读取，不能凭策略逻辑推断达标。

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

策略生成后的真实目标窗口回测，优先使用 agent 单候选 runner：

```powershell
python tools/agent_strategy_backtest.py `
  --module strategy_library.generated.codex_2024_plus_low_winrate_breakout `
  --start-time 20240101 `
  --end-time 20260623 `
  --panel-source parquet `
  --n-jobs auto `
  --min-return 3.0 `
  --max-drawdown 0.30
```

runner 会先做 `strategy_static_check`，再用 `run_backtest_session_with_overrides()` 进入主项目 V1 回测链，并把每轮请求、覆盖配置、指标、目标检查、策略契约、运行股票池、审计、稳健性和迭代建议写入 `output/agent_strategy_runs/`。这比让 agent 手写环境变量、创建 `config.ini.ini` 或修改长期 ini 更容易复现，也避免把 MySQL 密码暴露给 AI。

如果人工只想直接运行完整项目，仍可使用 `main.py`：

```powershell
$env:STRATEGY_MODULE="strategy_library.generated.codex_2024_plus_low_winrate_breakout"
$env:START_TIME="20240101"
$env:END_TIME="20260623"
$env:PRICE_PANEL_SOURCE="parquet"
$env:N_JOBS="auto"
python main.py
```

`agent_runtime.cli backtest` 适合 precheck、CLI/MCP contract 验证、`--pack`、`--record-memory` 和结构化对比；若为了晋级证据需要 `output/agent_runs/` 结构化包，可以在候选基本收敛后再用 `agent_runtime` 复跑确认。

回测完成后，优先读取 `output/agent_strategy_runs/<run>/summary.json` 作为导航索引。若 `summary.suggested_decision=iterate`，先看 `objective.unmet` 决定下一轮策略修改；若为 `reject`，先看 `contract_check` 或 `audit`；若为 `watch`，先看 `protocol.json` 和 `runtime/run_meta`；若为 `promote_candidate`，再做复跑、切片和人工晋级复核。Codex 可以基于源码、日志、CSV 或 run metadata 覆盖该建议，但必须记录覆盖原因。

### 5.5 读取产物

使用 `agent_strategy_backtest.py` 回测时优先读取：

1. `output/agent_strategy_runs/<run>/summary.json`
2. `output/agent_strategy_runs/<run>/metrics.json`
3. `output/agent_strategy_runs/<run>/objective.json`
4. `output/agent_strategy_runs/<run>/contract_check.json`
5. `output/agent_strategy_runs/<run>/protocol.json`
6. `output/agent_strategy_runs/<run>/runtime/run_meta/<run_id>.json`
7. `output/agent_strategy_runs/<run>/runtime/logs/backtest_<run_id>.log`
8. 必要时读取 runtime 下的净值、信号、成交和持仓明细

`summary.json` 是本轮 AI 决策导航入口，关键字段包括：

- `suggested_decision`：`iterate/reject/watch/promote_candidate`，表示 runner 的默认建议。
- `suggested_decision_reason`：为什么继续迭代、拒绝、观察或进入候选晋级。
- `suggested_decision_reasons`：机器可读的建议原因列表。
- `suggested_next_action`：下一步建议改策略、查审计、补合同，还是进入晋级复核。
- `decision_authority`：固定为 `advisory`，表示 JSON 不限制 Codex 继续阅读项目。
- `codex_override_allowed`：固定为 `true`，表示 Codex 可在说明原因后覆盖建议。
- `evidence_policy`：说明源码、日志、CSV、run metadata 和 JSON 都是一等证据。
- `contract_check`：`STRATEGY_META` 的研究契约检查。
- `universe`：本轮实际运行股票池解析结果。
- `audit`：未来函数、交易成本、数据 manifest、股票池假设等审计摘要。
- `robustness`：multi-start 等稳健性摘要。
- `artifacts`：主链协议产物路径，可继续读取完整 JSON。

如果本轮使用的是 `agent_runtime --pack`，再优先读取 `output/agent_runs/<run_id>/summary.json`、`metrics.json`、`validation_summary.json` 和 `artifacts_index.json`。

### 5.5.1 可审计证据协议

研究或论文口径下，AI 生成策略不是一次性“发现 alpha”，而是一次可审计的候选代码搜索。每个候选都应能追溯：

- 候选来源：自然语言目标、策略模块路径、生成方式（直接代码、模板填充或规格编译）；
- 搜索预算：本轮尝试次数、进入静态检查的候选数、进入回测的候选数、失败和拒绝原因；
- 预注册约束：回测窗口、股票池、硬指标门槛、停止条件和是否允许继续改策略；
- 证据链：静态检查、smoke、目标窗口回测、固定切片、分段/滚动窗口、placebo 或 future-unseen 结果；
- 证据标签：`untested`、`smoke_passed`、`target_window_passed`、`cross_window_checked`、`placebo_adjusted`、`future_unseen_monitored`、`promotion_candidate`。

失败候选也属于证据，不应在研究记录中被隐藏。若结果用于论文、晋级或对外报告，至少保留候选注册表、运行命令、run id、关键指标、失败原因和最终 evidence label。日常开发可以只记录最小闭环；宣称“发现有效策略”前必须补足 placebo、搜索预算和 future-unseen 监控等高等级证据。

AI 每轮必须记录：

- 策略模块路径；
- 候选编号或本轮搜索序号；
- 回测窗口；
- 总收益率或最终净值；
- 最大回撤；
- 胜率；
- 交易次数；
- 是否满足用户硬约束；
- 本轮失败的主要原因；
- `summary.suggested_decision`、`suggested_decision_reason` 和 `suggested_next_action`；
- 若覆盖 runner 建议，记录覆盖原因和额外证据来源；
- 当前 evidence label；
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
| `suggested_decision=iterate` | 根据 `objective.unmet` 修改排序、入场、出场或持仓配置 |
| `suggested_decision=reject` 且合同失败 | 补齐或修正 `STRATEGY_META` 的研究契约，不改主链；若覆盖建议，必须引用额外证据 |
| `suggested_decision=reject` 且审计失败 | 读取 `audit.issues` 和完整 audit artifact，先消除未来函数或股票池假设错误 |
| `suggested_decision=watch` | 目标可能已过，但 warning 未清，先补审计/稳健性证据再复跑 |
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
