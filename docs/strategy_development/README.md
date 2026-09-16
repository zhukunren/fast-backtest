# 策略开发指南

本指南用于让 Codex agent 从完整框架能力出发生成日线 TopN 或动态目标仓位策略。它不再用最小代码片段代表完整 API；
请先阅读 `strategies/templates/FRAMEWORK_CAPABILITIES.md`，再把
`strategies/templates/capability_showcase.py` 当作多能力装配参考。当前唯一公共作者合同是
`strategies/API.md`。

## 入口选择

| 需求 | 作者入口 | 说明 |
| --- | --- | --- |
| 普通规则或因子策略 | `strategies/templates/iterative_template.py` | 唯一默认起点；完整 panel DataFrame + batch helper |
| 动态绝对目标仓位 | capability/scaffold + `strategy_library/generated/target_weight_reference.py` | 标准 CLI 的 `portfolio.engine=target_weight`、`curve/assess`；Web reference 仅 `curve`，不从 TopN 模板改造 |
| 一次查看多项 V1 能力 | `strategies/templates/capability_showcase.py` | `REFERENCE_ONLY` 完整参考，不是固定策略假设 |
| 专家数组实现 | `python tools/codex_strategy.py scaffold --profile panel` | 直接使用 `PanelView`、`FeatureBatch`、`SignalBatch` |
| 按能力回归 | `strategies/templates/examples/` | 夹具和测试用途；不能代表完整作者能力 |

`template.py` 和 `factor_template.py` 也是 `REFERENCE_ONLY` 公式参考。示例中的指标、日期和阈值都不是
生产约束，也不应替代本轮策略的研究假设。

## 运行模式与生命周期

`STRATEGY_META["execution_mode"]` 必须明确为 `panel`、`single` 或 `fixed_rebalance`：

- 普通 TopN `panel` 同时实现 `compute_features(panel: PanelView) -> FeatureBatch` 和
  `compute_signals(panel: PanelView) -> SignalBatch`，用于 `curve` / `assess`。
- 动态 `target_weight` 仍使用 `execution_mode="panel"`，但只实现 `compute_features`，然后使用内置
  allocation 或 `build_target_weights(context)`。它不得定义 `compute_signals`、`sort_spec`、`top_n` 或
  `portfolio_num_j/i`；只在 `portfolio.engine=target_weight`、`run_mode=curve/assess` 下执行。checked-in
  Web reference 仍只运行 `curve`。
- `single` 只实现 `build_single_signals(frame)`，只接收单票 frame，不回退到 panel。
- `fixed_rebalance` 读取声明式再平衡配置；标准 V1 不调用策略 `build_target_weights()`。

普通 TopN panel 的固定阶段是：

```text
sealed PricePanel
-> declared PIT/reference inputs
-> compute_features -> FeatureBatch
-> market rank/breadth injection
-> cross_section_transform_specs
-> compute_signals -> SignalBatch
-> finalization / tradability / TopN / portfolio / broker / NAV
```

动态 target-weight panel 的独立阶段是：

```text
sealed PricePanel
-> compute_features -> FeatureBatch
-> built-in allocation or build_target_weights(close account context)
-> frozen target -> next official-open orders / T+1 / shared broker / NAV
```

普通策略作者只负责因果特征、raw 买卖意图、排序优先级和真实输入声明。动态策略作者则负责因果特征和
绝对目标公式，不负责订单、现金、持仓、费用或重试。两条路径的键、行序、OHLCV、成交、现金、费用、
T+1、涨跌停、风险状态和净值均由框架负责。

## `feature_scope` 与并行

panel metadata 要显式写 `feature_scope`：

- `"stock"`：feature 只读取当前股票的历史。稳定排序后按 `stock_code` 做 grouped rolling、shift、
  pct_change；大 panel 满足阈值时，可通过节点图在完整股票边界上并行。
- `"cross_section"`：feature 可以读取完整 panel 横截面状态，不做股票分区并行；可通过显式 date/date_group
  节点按日期块并行，并接受完整 panel/prefix causality 验证。

即使是 `feature_scope="stock"`，market rank、market breadth、passthrough 和声明式横截面变换仍必须看到
完整日期截面；它们可以在日期块内并行。普通 TopN 的 `compute_signals()` 只有声明纯 signal kernel 时才并行，组合、
broker、风险和 NAV 始终保持交易日顺序。并行化能否获益取决于各 wave 的工作量、内存和调度成本，应先用
`KERNEL_THREADS=1` 固定结果，再与 2 或 4 核做确定性和耗时对比。

## 能力装配

完整 metadata 和公式顺序在 `capability_showcase.py` 中逐项可见。生成策略时按假设选择能力：

- 股票内时序：用 grouped `rolling` / `shift` / `pct_change`，保留所有 warm-up 行。
- 市场排名：声明 `use_market_features=True` 和 `market_rank_specs`，让 feature hook 产生因果源列，
  由框架注入 rank、percentile 和 count。
- 市场宽度：声明 `market_aggregate_specs`，源列建议显式使用 0/1，以保持完整可用行分母。
- passthrough：声明 `market_feature_passthrough_cols` 传递作者源列；它不能单独激活市场层。
- 横截面变换：声明 `cross_section_transform_specs`，支持 rank、pct_rank、winsorize、zscore、
  winsorized_zscore 和 neutralize。
- 指数/板块择时：实现对齐 bool timing hook，配置显式指数或板块代码；它只阻止新买入。
- 额外字段：将真实依赖同时记录在 `required_fields` 和 `price_columns`，并核对字段单位。
- 类型化参数：在 `strategy_parameter_specs` 声明类型、默认值、范围或 choices，覆盖只能使用已声明名。
- 引擎风控：只声明 `risk_control` 的参数，不在策略内维护持仓或 NAV 状态。

PIT/reference 和 `position_policy` 仍是未适配的高级合同。`portfolio_construction.mode=target_weight`
是受限例外：先查询 `target_weight_decision` capability，并只在 target-weight `curve/assess` 配置下生成策略。
严格路径固定为收盘决策、下一官方交易日开盘执行和 T+1；日终成交量参与率、NAV/DD 风控、择时/板块、
auxiliary/reference、grouping 与 `position_size_method` 覆盖仍 fail closed。不要以
`--allow-unavailable-runtime` 代替 provider 或组合 engine，也不要在 TopN 策略中自行实现第二套执行路径。

## Agent 工作流

1. 读取 `FRAMEWORK_CAPABILITIES.md`、`capability_showcase.py` 和 `strategies/API.md`，明确数据依赖、
   scope、执行模式和引擎所有权。
2. 复制 `iterative_template.py` 到唯一活动文件
   `strategy_library/generated/<name>.py`；只有需要完整数组向量化时才使用 panel scaffold。
3. 写出完整研究 metadata 和策略公式；不要从 `minimal_momentum.py` 或其他回归夹具推断能力边界。
4. 固定日期窗口、数据身份、股票池、引擎、费用、组合设置和目标指标。
5. 每轮只修改同一个策略文件，运行不变的 backtest 命令，先读取 `summary.json`：
   Invalid 修复合同，Unmet 继续研究，所有目标 Passed 后停止。

```powershell
python tools/codex_strategy.py fields --configured
python tools/codex_strategy.py capabilities --runtime v1 --available-only
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode curve --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --capability target_weight_decision --runtime v1 --portfolio-engine target_weight --run-mode curve
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20250102 --end-time 20250331 --target-weight-curve --override portfolio.max_single_position_pct=0.3
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20250102 --end-time 20250331 --target-weight-assess --override portfolio.max_single_position_pct=0.3
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20240101 --end-time 20260630
```

普通 OHLCV 策略不需要预先运行 capabilities 或 scaffold；它们是按需发现工具。不要在策略 hook 中运行
CLI、网络请求、子进程或写文件。

## 验证

模板、scaffold、authoring capability、公共策略 API、静态检查或作者文档发生变化时，必须执行：

```powershell
python tools/llm_authoring_gate.py
python tools/perf_smoke.py --quick
python tools/verify_changed.py
```

策略模块普通迭代由本轮真实 backtest 验证；修改热路径、行情切片、缓存、状态机、净值、批量调度或
panel 执行时，再运行 `python tools/hotpath_smoke.py --quick`。CI 负责完整质量门禁。

## 相关文档

- `strategies/API.md`：唯一公共作者合同。
- `strategies/templates/FRAMEWORK_CAPABILITIES.md`：完整能力、字段、并行和 runtime 边界。
- `strategies/templates/capability_showcase.py`：完整标准 V1 代码 wiring。
- `strategies/templates/README.md`：模板角色和阅读顺序。
- `strategies/authoring/recipes/`：能力选择、字段、生命周期和常见失败。
- `.agents/skills/strategy-research/SKILL.md`：Codex 单策略迭代合同。
