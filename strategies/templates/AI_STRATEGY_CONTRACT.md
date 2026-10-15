# AI 策略作者合同

Status: active deep reference

这是给 agent 逐项核对的合同摘要。完整能力和限制见
`strategies/templates/FRAMEWORK_CAPABILITIES.md`，全能力代码 wiring 见
`strategies/templates/capability_showcase.py`，字段和执行事实以 `strategies/API.md` 为准。

## Authoring paths

普通 TopN 的 `curve` / `assess` 信号入口始终是完整 panel：

- 默认 `rule` / `factor` 从 `iterative_template.py` 开始，在一次完整 panel DataFrame 上写 grouped
  时序公式；`compute_feature_batch()` / `compute_signal_batch()` 各只调用公式一次。
- 专家 `panel` profile 直接实现 `compute_features(PanelView) -> FeatureBatch` 和
  `compute_signals(PanelView) -> SignalBatch`，只在全市场向量化或跨股票计算确实重要时使用。
- 动态目标权重同样是 `execution_mode="panel"`，但只实现 `compute_features`；它不声明
  `compute_signals`、TopN 排序或槽位 metadata。仅当 `portfolio.engine=target_weight` 与 `run_mode` 为
  `curve` 或 `assess` 时，内置分配或 `build_target_weights(context)` 才会被调用。
- `capability_showcase.py` 不是第三种执行路径，而是把多个标准 V1 声明和作者 hook 放在一起的完整参考。

策略模块只能从 `strategies.api` 导入公共作者接口，并导出零参数 `Strategy`。`execution_mode` 必须是
`panel`、`single` 或 `fixed_rebalance` 之一；动态策略使用既有的 `panel` 值而不是新 execution mode。
三种 mode 互斥，不存在隐式 fallback。

## Panel lifecycle

```text
完整行情 panel
-> 声明的 PIT/reference inputs
-> compute_features -> FeatureBatch
-> market rank/breadth injection
-> cross_section_transform_specs
-> compute_signals -> SignalBatch
-> framework finalization / precheck / TopN / broker
```

`FeatureBatch` 的每个列数组，以及普通信号路径中 `SignalBatch.buy_raw` 和 `sell_raw`，都必须是一维、长度等于 sealed panel
行数且按位置对齐。策略不得覆盖键、OHLCV、框架列或共享可写底层数组。公式可以添加任意因果指标、
函数、类、模型和公共 API 调用，但必须保持输入行数、键、行序和原始 OHLCV。

使用 `compute_feature_batch()` 时，DataFrame builder 可返回两个键列与派生特征，无需带回 OHLCV；
返回的原始输入列必须保持原值，行数、键和行序必须对齐。helper 保留基础 panel，只提取派生列；
`FEATURE_GRAPH.output_names` 只声明这些派生输出及其顺序。这与禁止修改原始行情是同一个合同。

## feature_scope 与 FeatureGraph

panel metadata 必须显式写 `feature_scope`。所有生产 panel 策略必须绑定共享 `Strategy.FEATURE_GRAPH`：
普通特征 hook 使用 `build_shared_panel_feature_graph`，按真实输入列和完整有序输出列装配；直接声明
节点时使用 `SharedFeatureGraph` / `SharedFeatureNodeSpec` / `SharedBaseRef` / `SharedFeatureRef`。
旧版 `FeatureGraph.add` 仅供作者兼容观察，不可用于生产 descriptor；缺少共享计划不能通过回测。

- `feature_scope="stock"`：默认说明 feature 可以按完整股票历史组织；rolling、shift、pct_change 等
  必须按股票边界处理。
- `feature_scope="cross_section"`：说明 feature 本身可以读取完整 panel 的横截面状态，不能错误按股票
  切分；如果拆成显式 date/date_group 节点，仍可按完整交易日截面并行。
- `SharedFeatureGraph` 可以把同一策略拆成 `stock`、`date`、`date_group`、`row` 和 `panel` 节点；每个节点分别声明
  输入、lookback/warmup/halo、dtype、backend、deterministic 和 parallel_safe。

需要数组级热点时，可从公共 API 使用 `StandardStockKernel` 或 `NativeStockFeatureKernel`。后者适合
把多个股票内公式合并为一个纯数组 kernel；它必须返回固定顺序、固定 dtype、完整 panel 对齐的列，且
不能读取组合状态、文件、网络或未声明输入。`native_feature_graph_template.py` 是直接作者/native
兼容参考，旧图迁移到共享图后才能用于生产 descriptor；普通策略使用已装配共享图的 `iterative_template.py`。

`stock` 节点可在完整股票历史上并行，`date/date_group` 节点可在完整交易日截面上并行，纯 `row/date`
signal 节点可按独立块并行。节点之间存在 barrier；组合分配、broker、风险和 NAV 的所有权不变，并始终
按交易日顺序提交。

内置 Numba/native kernel 使用持久化编译缓存，但新进程首次调用仍可能承担编译成本。native 迁移必须分别
测量 cold-start 和 warm-run；短任务或小 Panel 可能因编译、调度和合并开销变慢，不能只根据 native kernel
的局部耗时判断收益。

Graph 已物化特征后，signal hook 只能消费这些列和框架注入列；不得为了生成信号再次执行完整 feature
builder，也不得因为分块而丢失股票历史或日期 halo。

## Metadata wiring

完整组合请直接参考 `capability_showcase.py`。常用声明的语义如下：

- `required_fields` 记录真实依赖；基础 OHLCV 之外的输入必须同时在 `price_columns` 请求加载。
- `sort_spec` 只引用作者生成的非布尔有限数值列，用于同日 TopN 候选优先级，不是仓位权重。
- `portfolio_num_j * portfolio_num_i` 推导 TopN，不要另写冲突的 `top_n`。
- `use_market_features=True` 必须配置 rank 或 aggregate；当前解析合同对 rank specs 要求完整的
  `feature_col/rank_col/pct_col/count_col/ascending`。
- `market_rank_specs` 的 source 必须由 feature hook 产生；框架按交易日注入 rank、pct 和 count。
- `market_aggregate_specs` 的 source 必须是作者产生的股票级列；框架按交易日注入 `mean`、`sum`、
  `median`、`count`、`min`、`max` 或 `std` 结果。
- `market_feature_passthrough_cols` 只传递作者生成的源列，不能单独打开 market feature 层。
- `cross_section_transform_specs` 在 market injection 后运行，支持 rank、pct_rank、winsorize、
  zscore、winsorized_zscore 和带 `exposure_cols` 的 neutralize。

动态目标权重的 metadata 改用以下边界：`portfolio_construction.mode="target_weight"`，不填写
`sort_spec`、`top_n` 或 `portfolio_num_j/i`；它声明 close decision、next-open execution 和 next-session
retry。`allocation_method="equal_weight"`、`score_weight` 或 `inverse_volatility` 使用 feature 输出；
`allocation_method="custom"` 必须实现 `build_target_weights(context)`。该 hook 返回绝对账户权重，
`{}` 是清仓意图，`None` 是没有新目标。`TargetWeightContext` 的市场切片、目标、实际权重、持仓和账户
字段均为只读快照，策略不能在其中维护状态。

## Signal contract

- `buy_cond=True` 只表示进入候选池，`sell_cond=True` 只表示退出意图。
- `sort_spec` 只决定同日候选排序；TopN、持仓权重、成交和费用属于框架。
- 不要写 `direction`、`buy_signal_raw`、`sell_signal_raw`、`buy_signal`、`sell_signal` 或
  `next_up_limit_ok`。
- 不要使用未来数据：禁止负向 shift、负向 pct_change、centered rolling、未来窗口和 next-open 价格。
- 不要在 feature hook 中删除 warm-up 行，不要在 stock-local 公式中直接伪造交易日横截面排名。
- 不要在策略 hook 内启动 CLI、网络请求、子进程或写运行产物。

## Optional capabilities and runtime boundary

只有假设确实需要时才声明可选能力；声明后缺少输入或 hook 必须直接失败：

```powershell
python tools/codex_strategy.py fields --configured
python tools/codex_strategy.py capabilities --runtime v1 --available-only
python tools/codex_strategy.py capabilities --runtime v1 --id <capability> --json
```

`build_index_timing_signal` / `build_board_timing_signal` 返回对齐 bool Series；timing 和 board membership
只过滤新买入，不能暗示平仓。`risk_control` 只声明引擎级新仓位缩放。动态目标权重支持
`portfolio.engine=target_weight` 的 `curve` 和 `assess`：两者都在收盘后决策、下一官方交易日开盘处理买卖，
并由引擎处理 T+1、可交易性、现金与重试。`curve` 输出账户曲线；`assess` 从实际 broker fills 与标记
账户账本生成评估，不能把它解释成 TopN signal 评估。PIT auxiliary、reference series、`position_policy`、
择时/板块、risk overlays 与其他 portfolio engine/mode 组合仍 fail closed，不能用策略代码自行补出第二条组合路径。

动态作者先查询并使用受约束入口：

```powershell
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode curve --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --runtime v1 --portfolio-engine target_weight --run-mode curve --capability target_weight_decision
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode assess --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --runtime v1 --portfolio-engine target_weight --run-mode assess --capability target_weight_decision
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20250102 --end-time 20250331 --target-weight-assess --override portfolio.max_single_position_pct=0.3
```

生成骨架后，以 `strategy_library.generated.target_weight_reference` 对照 API、产物和时序合同；它是动态
路径的参考，不应把普通 TopN `capability_showcase.py` 改造成目标权重策略。Web catalog 的同名 reference
adapter 只支持 curve，不能把 CLI 的 assess 合同扩展到 Web。

## Iteration contract

普通策略只维护一个 `strategy_library/generated/<name>.py`，固定日期、数据、股票池、费用和目标，
每次修改后重复同一条 backtest 命令：

```powershell
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20240101 --end-time 20260630
```

先读 `summary.json`：Invalid 必须修复合同，Unmet 继续修改同一文件，Passed 才停止。campaign、promotion
和 sealed validation 只有在用户明确要求时才进入流程。模板或 authoring surface 改动必须运行
`python tools/llm_authoring_gate.py` 和 `python tools/perf_smoke.py --quick`。

native 迁移的验收必须按同一 Panel/PIT、配置、窗口和 execution policy 先做 worker=1 oracle 对比，再做
2/4 worker 对比。feature、市场列、raw buy/sell、candidate priority、selection、成交、持仓、净值和
metrics 都以 semantic digest exact 为准；`allclose`、净值相同或交易数量相同不能替代结果一致性。
