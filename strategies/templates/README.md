# 策略模板与完整参考

本目录同时服务于两种目的：给 Codex 提供稳定的作者入口，以及提供覆盖框架能力的可执行参考。普通策略
默认从 `iterative_template.py` 开始；需要了解完整装配方式时，先读
`FRAMEWORK_CAPABILITIES.md`，再读 `capability_showcase.py`。后者是完整的 `REFERENCE_ONLY` 参考策略，
不是最小示例，也不是要求所有策略照抄的固定因子。

## 阅读顺序

1. `FRAMEWORK_CAPABILITIES.md`：面向 agent 的能力地图、生命周期、输入/输出所有权、共享特征计划和标准
   runtime 边界。
2. `capability_showcase.py`：把标准 V1 可执行的多项能力接在同一个 panel 策略中的完整代码参考。
3. `iterative_template.py`：唯一默认作者入口，适合复制到
   `strategy_library/generated/<name>.py` 后持续迭代。
4. `native_feature_graph_template.py`：股票内数组/Numba 的直接作者兼容参考；其中旧图须迁移为共享图
   后才可加载到生产 descriptor。它不是普通策略的强制入口。
5. `AI_STRATEGY_CONTRACT.md`：需要逐项核对公共 API 与禁止行为时使用。
6. `strategies/API.md`：当前唯一公共策略合同；框架实现模块不属于稳定作者 API。

## 模块角色

- `iterative_template.py`：中性、可运行的默认起点。作者在一次完整 panel DataFrame 上编写因果公式，
  batch helper 将结果投影为 panel-native 数组，`build_shared_panel_feature_graph` 将 hook 输入/输出
  显式编译进 descriptor；它刻意不打开所有可选能力。修改特征时须同步 graph 声明，信号只消费已物化特征。
- `native_feature_graph_template.py`：展示两个独立的 stock-scoped native 节点。它适合特征计算已经
  成为主要耗时、且每个节点只读取单股完整历史的策略；Graph 只描述计算，不描述线程池、分区回填或
  组合状态。内置 Numba kernel 使用持久化编译缓存，但每个新进程首次运行仍有编译成本；小 Panel
  或短任务应先比较 cold/warm 端到端耗时，再决定是否迁移。
- `capability_showcase.py`：完整能力展示。它实际配置类型化参数、额外字段、股票内 rolling/shift、
  市场 rank、市场 breadth、passthrough、横截面变换、TopN 优先级和 timing hook，并在代码与 metadata
  中说明引擎所有权和关闭的高级开关。共享图显式声明全部输出，passthrough 列保留 feature 所有权，
  `PLAN_OUTPUT_BOUNDARIES` 将新注入的 rank/aggregate/transform 列归给 market。
- `template.py`、`factor_template.py`：带公式的规则/因子参考和回归夹具，均为 `REFERENCE_ONLY`。
- `examples/`：按能力拆开的回归夹具。`minimal_momentum.py` 保留用于测试，不是 agent 的完整作者示例。
- `guardrails.py`：固定的原始信号与排序校验边界，策略不复制、不修改。

## Native Graph 使用边界

默认作者路径按有限内存设计：特征只返回两个键和下游必需派生列，信号通过浅拷贝新增列；复用
sealed panel 已有的股票/日期顺序，避免重复深拷贝与排序。共享输入及数组视图只读，临时量尽早释放。
内存优化须保持数值精度、键、行序、OHLCV、信号与候选排序；不得靠缩短回测、减少股票或降为
float32 规避预算。Web 任务的 `.codex-task/task.json` 提供实际 RSS 上限与建议余量，超限时先按
`memory_repair` 反馈修复同一策略，取得有效回测后再继续绩效优化。

先用默认模板完成一条正确的完整 panel 回测；只有 profile 明确是股票内纯计算、Panel 足够大且
`KERNEL_THREADS=1` 与 native graph 的 raw signal/financial digest 已经 exact 一致时，才迁移
`FEATURE_GRAPH`。生产图使用 `SharedFeatureGraph` / `SharedFeatureNodeSpec`；常用股票内 rolling、shift、
pct_change 使用共享图的标准 operation。`StandardStockKernel` 属于直接作者兼容参考；多个相关数组
公式可以封装为 `NativeStockFeatureKernel`，但 kernel 必须只读取声明的只读输入，并返回固定顺序、固定
dtype、与 panel 行一一对应的输出列。

复合策略的推荐结构是：

```text
stock-local time-series node(s)
    -> barrier
same-date date/date_group node(s), when required
    -> barrier
compute_signals / pure signal kernel
    -> framework selection, portfolio, broker and NAV
```

跨股票或跨日期状态不能放进 stock 节点。date 节点必须看到完整交易日截面；跨日期 rolling 必须声明
`halo` 或使用等价的前缀状态。信号函数只能消费已经物化的特征和框架注入列，不得再次调用 feature
builder，否则会重复计算、覆盖输入列，或改变结果所有权。

## 迁移与验收

1. 固定同一 Panel/PIT、配置、窗口、股票池和 execution policy，先保存迁移前 digest。
2. 为每个节点写清 `inputs`、`outputs`、`scope`、`lookback`、`warmup`、`halo`、`backend`、
   `deterministic` 和 `parallel_safe`；输出列只保留后续信号/市场阶段真正需要的列。
3. 先比较 feature、market/rank、raw buy/sell 和 candidate priority；再比较 selection、orders、
   fills、positions、cash、equity、trades 和 metrics 的 semantic digest。
4. 结果 exact 通过后，使用相同 workload 交错测量 1 worker 与 2/4 workers 的端到端 wall、backtest
   wall、RSS/USS/working set 和阶段耗时。`--quick` 只验证命令链，不构成性能通过。
5. 任一 financial digest 变化、节点边界不清或 working set 退化时，回到顺序路径或修正 Graph，不能
   通过放宽比较容差、缩短窗口或删除候选行来验收。

## 一个执行合同

普通 TopN `curve` / `assess` 使用完整 panel 的执行链：

```text
sealed PricePanel
-> declared PIT/reference inputs (when a compatible runtime supplies them)
-> compute_features(PanelView) -> FeatureBatch
-> market ranks and date aggregates
-> cross_section_transform_specs
-> compute_signals(PanelView) -> SignalBatch
-> finalization, tradability, TopN, portfolio, broker and NAV
```

`rule` / `factor` profile 通过 `compute_feature_batch()` 和 `compute_signal_batch()` 组织 DataFrame 公式；
专家 `panel` profile 直接返回 `FeatureBatch` / `SignalBatch`。两种 profile 进入同一个 runtime，不拆成
逐股信号路径。

加载后，所有策略都先编译为 `LoadedStrategyDescriptor.plan`。`StrategyPlan` 是唯一的策略阶段 owner：
它固定执行模式、验证类型化 hook，并为后续 kernel/compiler 提供稳定的 plan hash。作者不需要直接接触
底层数组布局、进程调度或缓存文件；这些是 runtime 实现细节，不是新的策略能力限制。

## feature_scope

panel 策略应显式声明 `STRATEGY_META["feature_scope"]`：

| 值 | feature 阶段允许读取的状态 | 大 panel 行为 | 验证重点 |
| --- | --- | --- | --- |
| `"stock"` | 当前股票自身的完整历史 | 可按股票边界分区；每个 worker 保留该股票的全部历史 | 完整 panel、prefix causality、单股特征隔离 |
| `"cross_section"` | 完整 panel 的横截面状态 | 不做股票特征分区，顺序执行 | 完整 panel、prefix causality、横截面合同 |

`feature_scope="stock"` 并不禁止后续的市场 rank、breadth 或声明式横截面变换；这些阶段会在所有股票
特征合并后由框架执行。只有 feature 本身需要跨股票状态时才选择
`feature_scope="cross_section"`。scope 不改变 hook 签名，也不改变键、行序、OHLCV 或 raw signal 合同。

## 能力选择

完整 wiring 见 `capability_showcase.py`。选择能力时遵循以下边界：

- 普通股票内指标只需 grouped `rolling` / `shift` / `pct_change`，无需先查询 capability。
- 同日横截面排名使用 `use_market_features=True` + `market_rank_specs`；日期宽度、均值、计数等使用
  `market_aggregate_specs`。源列必须由完整 panel feature hook 产生，不能在股票内公式中伪造 rank。
- `market_feature_passthrough_cols` 只注入作者生成的源列，不会单独激活市场特征层。
- `cross_section_transform_specs` 支持 `rank`、`pct_rank`、`winsorize`、`zscore`、
  `winsorized_zscore` 和带 `exposure_cols` 的 `neutralize`。
- `use_index_timing`、`use_board_timing`、`require_board_member` 只影响新买入；板块 timing 仍需显式
  `board_index_codes`，现有持仓由引擎管理。
- `risk_control` 是引擎级新仓位缩放；策略不要实现现金、持仓或净值状态。
- 动态目标权重是受限的独立路径：`execution_mode="panel"` +
  `portfolio_construction.mode="target_weight"`，只提供 `compute_features`，不提供信号、`sort_spec` 或
  TopN 槽位 metadata。它可由 `portfolio.engine=target_weight` 的 `curve` 或 `assess` runner 执行，并固定
  close decision、next-open execution 和 T+1。`curve` 投影账户曲线；`assess` 用实际 broker fills 和标记
  账户账本生成交易段评估。
- PIT/reference、position policy、risk overlays、择时/板块、grouping 和其余 portfolio
  construction/engine 组合仍 fail closed；`target_weight` 的 `curve` / `assess` 是这里唯一的动态例外。
  不要在可执行 showcase 中伪装为已接通。

## Agent 工作流

1. 一次完成技能规定的必读资料、`FRAMEWORK_CAPABILITIES.md`、完整 `capability_showcase.py` 和所选
   模板的阅读；独立读取合并，未变化的资料不重复读取。
2. 普通策略复制 `iterative_template.py` 到唯一活动的
   `strategy_library/generated/<name>.py`，或按明确理由使用 `scaffold --profile panel`。动态目标权重先
   查询 `target_weight_decision`，再使用带 `--portfolio-engine target_weight --run-mode curve` 或
   `--run-mode assess` 的 panel scaffold，并参考 `strategy_library.generated.target_weight_reference`；Web catalog
   adapter 保持 curve-only。
3. 只在需要额外字段、市场、择时、板块、PIT、横截面或组合能力时查询注册表；声明输入后缺失数据应
   直接失败，不依赖静默降级。
4. 固定回测窗口、数据、股票池、费用和目标，反复运行同一条 backtest 命令；先读
   `summary.json`，无效就修复合同，有效但未达标就继续修改同一文件。

接口与必要能力明确后就实现符合用户要求的第一版并回测，不默认批量浏览历史 generated 策略。
仅在具体能力用法不明确、合同冲突或真实运行失败时进一步定位 `strategies/API.md`、
`AI_STRATEGY_CONTRACT.md`、对应 recipe 或最小范围实现。NAV/回撤缩放直接参考
`strategies/authoring/recipes/risk_controls.md`，不能把新仓位缩放替换成基于持仓成本的止损。

```powershell
python tools/codex_strategy.py fields --configured
python tools/codex_strategy.py capabilities --runtime v1 --available-only
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode curve --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --runtime v1 --portfolio-engine target_weight --run-mode curve --capability target_weight_decision
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode assess --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --runtime v1 --portfolio-engine target_weight --run-mode assess --capability target_weight_decision
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20250102 --end-time 20250331 --target-weight-assess --override portfolio.max_single_position_pct=0.3
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20240101 --end-time 20260630
```

`check`、`scaffold` 和 capability 查询是按需工具，不是普通 OHLCV 策略回测的前置条件。完整 authoring
验证由 `python tools/llm_authoring_gate.py` 统一覆盖。
