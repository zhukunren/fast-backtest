# Codex 策略框架能力地图

Status: active authoring reference

本文件面向需要自主生成策略的 agent。它描述当前 V1 框架能接收什么、各阶段由谁负责以及哪些能力在
标准 session 中可执行。按需接线见 `CAPABILITY_WIRING.md`；完整可运行的组合回归参考仍保留在
`capability_showcase.py`，公共合同以 `strategies/API.md` 为准。

这些能力用于确定性规则策略：可以编写因果统计量、公式、排序和条件，不用于训练或运行机器学习
预测模型。预先训练、在线拟合或将学习得到的树/权重嵌入源码，均不能绕过规则类边界。

## 先读什么

先读完整能力地图和默认模板的数据合同，再按所需能力查阅细节：

1. `strategies/API.md`：唯一公共策略 API、数据所有权和标准 runtime 合同。
2. `iterative_template.py`：实际创建策略时的默认入口；它是中性起点，不是全部能力的展示。
3. `CAPABILITY_WIRING.md`：按需查阅的独立接线，不附投资公式。确需组合代码时，再查
   `capability_showcase.py` 的相关函数，不要求生成前阅读完整示例。
4. `strategies/authoring/recipes/capability_selection.md`、`data_fields.md`、`signal_lifecycle.md` 和
   `target_weight.md`：
   按需核对能力声明、字段单位和信号所有权。

本地与 Web 均按假设和实际输入选择指标、横截面处理、市场状态与择时，先遵守用户明确选择。
能力地图的顺序、示例的指标族与排名方向、空骨架的关闭开关都不表达方法偏好。市场状态不必转成统一
买入开关；不使用横截面或额外择时也不需要额外辩护。公式、参数、日期和阈值属于示例自身，不能作为
新策略的依据。选择理由简述在现有说明中，不改变固定条件、同策略迭代、首次有效达标即停的流程。

## 能力总览

| 能力 | 作者提供 | 框架提供 | 标准 V1 session |
| --- | --- | --- | --- |
| 股票内时序 | grouped rolling、shift、pct_change、指标、事件和因果统计量 | 完整 panel 装载和行位对齐 | 支持 |
| 策略执行计划 | `Strategy` 的类型化执行 hook | `LoadedStrategyDescriptor.plan`、计划 hash 和阶段路由 | 支持 |
| 普通 `panel` features/signals | `compute_features(PanelView)`、`compute_signals(PanelView)` | `FeatureBatch`、`SignalBatch` 校验和生命周期 | 支持 |
| 动态目标权重 | `compute_features(PanelView)` 加内置分配或 `build_target_weights(context)` | account-aware target program、目标替换、下单、成交、实际持仓快照和 broker-ledger assess 投影 | `portfolio.engine=target_weight` + `curve` / `assess` |
| 统一横截面操作 | `cross_section_specs` 与显式样本规则 | 排名/百分位/计数、聚合、归一化、OLS/WLS 残差 | 支持 |
| 指数/板块择时 | 对齐的 timing signal hook 和显式代码 | 新买入过滤、板块成员过滤 | 支持，数据提供者仍是前置条件 |
| 额外行情列 | `price_columns` 与 `required_fields` | 读取和输入可用性预检 | 支持，数据源必须有列 |
| 类型化参数 | 参数类型、默认值、范围/choice 和覆盖 | 校验、合同 hash 和运行身份 | 支持 |
| NAV/回撤风控 | `risk_control` 配置 | 新仓位缩放和风险状态 | 支持 |
| PIT/reference | 数据声明和程序化输入 | point-in-time join / reference 对齐 | 标准 session 无通用 provider，fail closed |
| position policy / 其他 portfolio mode | schema、校验器和可选 hook | 需要独立组合 engine | fail closed |

“支持”表示合同和执行阶段已经接通，不表示底层数据一定存在，也不表示策略绩效。声明了输入或能力后，
运行时缺失该前置条件应失败，不能静默改走另一条路径。

## Panel 生命周期

`curve` / `assess` 的作者和运行路径固定为：

```text
normalize and seal PricePanel
-> inject declared PIT/reference inputs when the runtime supports them
-> StrategyPlan.panel_features(PanelView) -> FeatureBatch
-> inject declared cross-sectional operations
-> apply cross_section_specs
-> StrategyPlan.panel_signals(PanelView) -> SignalBatch
-> raw-signal guardrails and finalization
-> next-bar tradability, timing, TopN, portfolio, broker and NAV
```

所有 panel 行按 `stock_code`, `trade_date` 稳定升序 seal。每个 feature 或 signal 数组是一维、与 panel
行数相同并按原始位置对齐；框架列、键和 OHLCV 不能被策略覆盖，也不能返回与基础数组共享的可写存储。

### 作者拥有的部分

- 用信号时点已经可知的信息构造因果特征。
- 生成与 panel 行严格对齐的 raw `buy_raw` / `sell_raw` 意图。
- 生成 `sort_spec` 引用的有限数值列，决定同日候选优先级。
- 在 metadata 中声明真实输入、能力和研究合同。

### 引擎拥有的部分

- 最终信号、交易日窗口、next-bar 成交、停牌/无量/涨跌停、T+1、冲突处理和 TopN。
- 现金、持仓、费用、成交、组合分配、风险状态、净值和结果 artifact。
- 指数/板块 timing 的新买入过滤以及 board membership 的候选过滤。

`buy_cond=True` 只表示候选资格，不代表已经买入；`sort_spec` 不是仓位权重。策略不得写
`direction`、`buy_signal_raw`、`sell_signal_raw`、`buy_signal`、`sell_signal` 或
`next_up_limit_ok`，也不得在 hook 内实现组合状态机、撮合、费用或 NAV。

## `execution_mode` 与 profile

`STRATEGY_META["execution_mode"]` 必须明确选择模式：

- 普通 `panel`：提供 `compute_features(panel: PanelView) -> FeatureBatch` 和
  `compute_signals(panel: PanelView) -> SignalBatch`；这是普通 TopN `curve` / `assess` 的 panel 信号入口。
- 动态 `panel`：当 `portfolio_construction.mode="target_weight"` 时，提供 `compute_features`，不提供
  `compute_signals`、`build_single_signals` 或 `SIGNAL_KERNEL`。它只能由 `portfolio.engine=target_weight`
  的 `curve` 或 `assess` runner 消费；内置分配读取 feature 输出，`allocation_method="custom"` 则额外
  提供 `build_target_weights(context)`。
- `single`：提供 `build_single_signals(frame)`，只接收单票 frame；它不隐式回退到 panel。
- `fixed_rebalance`：读取声明式再平衡配置；当前 V1 不调用策略的 `build_target_weights()`。

在 `panel` 模式中，作者仍可选择组织 profile：

| profile | 作者组织方式 | 适用情况 |
| --- | --- | --- |
| `rule` | `feature_engine`、`entry_exit_rules`、`priority_score` + batch helper | 规则、事件和组合条件清晰 |
| `factor` | `factor_engine`、`factor_entry_exit_rules` + batch helper | 因子值和横截面优先级清晰 |
| `panel` | 直接使用 `PanelView` 与 NumPy/pandas 位置数组 | 整个 panel 向量化或跨股票计算确实重要 |

profile 只改变代码组织，不限制确定性规则的指标、公式、函数数量或策略复杂度。三者最后都进入同一个
`StrategyPlan -> panel-native` lifecycle；不要自行拆成逐股票 signal hook，也不要在策略中实现进程、
分区、数组回填或输出清理。

## `feature_scope` 与多核

所有 panel 策略都应显式写出 scope，即使 `"stock"` 是解析默认值：

| `feature_scope` | 允许的 feature 状态 | 运行和验证影响 |
| --- | --- | --- |
| `"stock"` | 只使用当前股票自身的完整历史 | 大 panel 可按股票边界分区；每个 worker 保留该股票全部历史，并执行单股隔离测试 |
| `"cross_section"` | 可读取完整 panel 的横截面状态 | 不创建股票分区 worker；显式 date/date_group 节点仍可按日期块并行，并需完整 panel、输入顺序和 prefix causality 验证 |

`stock` 不等于“只能使用 OHLCV”。它可以使用声明的额外列，也可以在 feature 合并后使用框架的
声明式横截面操作。关键区别是：feature 自己是否读取其他股票的状态。

并行边界如下：

- 复合策略通过 `FeatureGraph` 为每个节点声明 `stock`、`date`、`date_group` 或 `row` scope；
- 股票内 rolling/shift/pct_change 保留完整股票历史并按股票并行；
- 市场聚合、排名、横截面变换可在完整日期截面内按日期块并行；
- 只有显式声明 `deterministic=True`、`parallel_safe=True` 且使用非 Python backend 的节点进入并行 wave；
- 普通 Pandas/NumPy hook 可以继续执行，但保持顺序，不会因线程数配置被强制并发；
- `feature_scope="cross_section"` 仍作为策略级提示，不应为了使用多核而错误声明为 `stock`；
- 所有 signal、selection、allocation、broker、现金、持仓、风险和 NAV 计算必须遵守各自的状态边界。
- allocation、broker、现金、持仓、风险和 NAV 跨交易日有状态，始终按交易日顺序执行。
- 多策略批量回测可以在策略之间并行；不要把外层策略并行与 panel worker 盲目叠加。

外层策略 supervisor 会按可用内存限制独立子进程数量；默认每个策略进程预留 2 GiB、主进程预留 1 GiB，
可用 `OUTER_WORKER_MEMORY_RESERVE_MB` 调整单进程预留。子进程固定 `KERNEL_THREADS=1`，避免嵌套过量并发。

策略模块内部的 native 迁移遵循同一边界：先用 `iterative_template.py` 建立 Pandas/NumPy oracle，再
用 `native_feature_graph_template.py` 或 `FeatureGraph + StandardStockKernel` 表达已经证明为纯股票内
的热点。`NativeStockFeatureKernel` 适合把多个相关 rolling/shift/pct_change 公式合并为一次数组扫描，
但它不是把任意 Python builder 标记成并行代码的开关。每个节点都必须返回固定列顺序、固定 dtype 和
完整 panel 行对齐数组；无关中间列不应为了方便留在大 Panel 的长期 store 中。

内置 Numba/native kernel 使用持久化编译缓存，但新进程首次调用仍可能付出编译成本。作者和 benchmark
必须区分 cold-start 与 warm-run；小 Panel 或简单公式可能不值得迁移，最终判断以相同输入下的端到端 wall
和 financial digest exact 对比为准。

复合时序/横截面策略应拆成 `stock -> barrier -> date/date_group -> barrier -> signal`。股票节点不得
直接读取别的股票或未来日期；日期节点不得被放进股票分区；signal 阶段不得回调 feature builder。需要
历史窗口的 date 节点必须声明足够 `halo`，并验证日期块边界与完整 panel 的逐列结果一致。

因此，单个策略是否从多核收益取决于各节点 wave 的工作量、panel 行数、股票/日期数量、内存和 I/O；小
panel 或简单公式通常会被线程调度和合并开销抵消。先用 `KERNEL_THREADS=1` 固定结果，再用 2 或 4 做
等价性和耗时对比。没有显式安全节点的阶段保持顺序。

## 特征与市场能力

### 股票内时序

在 DataFrame profile 中，先按 `stock_code`, `trade_date` 做稳定排序，再用
`df.groupby("stock_code", sort=False)` 进行 `rolling`、`shift` 或 `pct_change`。保留全部行，不能以
`dropna()` 删除 warm-up 行；用显式缺失条件让框架过滤无效候选。数组 profile 可使用
`panel.stock_id_by_row`、`panel.stock_slice()` 或等价的股票边界逻辑。

### 统一横截面操作

`cross_section_specs` 是排名、聚合、标准化、去极值和 OLS/WLS 中性化的唯一声明入口。
`CrossSectionSpec` 校验各操作字段，共用 `CrossSectionSampleSpec` 的股票池、掩码、缺失值和分组规则。
排名通过一个 `rank` 操作按需输出名次、百分位及有效样本数，统一默认平均并列名次；其他合法口径显式选择。
`std/zscore` 统一默认 `ddof=0`。中性化支持连续及类别暴露、正权重、截距、最小样本数和秩亏处理。

声明编译为现有 FeatureGraph 日期节点；同一内核供串行与并行调用，日期分块保留资格掩码。
旧声明和执行入口已删除，已有策略显式迁移原数学参数，运行时不提供自动转换或按入口分流。
完整字段与默认值见 `CAPABILITY_WIRING.md`“统一横截面声明与样本准备”。输入不足不能伪造行业、暴露或权重。

### 自定义横截面特征

声明 `feature_scope="cross_section"`，在默认模板的 `_compute_panel_features(df)` 中新增自有对齐列，
或直接实现 `compute_features(PanelView) -> FeatureBatch`。自有特征不要求启用市场层或加入 passthrough；
内置操作不是公式白名单。`date_id_by_row/date_rows` 可定位同日完整截面，股票内历史仍须分组排序。
统计母体、资格掩码、缺失值、并列值与分母由作者显式定义；不假定 DataFrame 存在普通资格列，
需要时从外层 `panel.universe_eligible` 传入，已有框架资格列保持只读。结果回填原行，保持因果性、键、OHLCV 和阶段所有权。
feature 不能读取稍后注入的框架结果；signal 或受支持的目标权重路径消费已生成的自有列。
显式图完整声明依赖、日期范围和 halo，跨股票状态不得进入 stock 分区；资源预算仍有效。
入口形状与完整边界见 `CAPABILITY_WIRING.md`“自定义横截面计算”。`single/fixed_rebalance` 不提供该入口。

## 输入字段与单位

基础日线输入是 `trade_date`、`stock_code`、`open`、`high`、`low`、`close`、`volume`。字段目录位于
`strategies/authoring/fields.py`，常用可选列包括：

| 字段 | 单位/类型 | 声明方式 |
| --- | --- | --- |
| `amount` | `CNY_thousand` | 同时加入 `price_columns` 和研究审计用的 `required_fields` |
| `net_mf_amount` | `CNY_ten_thousand` | 同上 |
| `net_amount_rate`、`pct_chg` | `percentage_point` | 数值口径不是小数收益率，使用前换算并记录 |
| `pre_close` | `CNY` | 只有确实需要时声明 |
| `stock_name` | nullable string | 只有确实需要时声明 |

`price_columns` 请求运行时加载列，`required_fields` 记录策略真实依赖；声明并不保证每行非空。缺失的
必需字段、错误单位处理和不完整 OHLCV 行必须由运行时诊断，策略不能用别名或静默回退掩盖。

## 类型化参数

在 `strategy_parameter_specs` 中为每个可覆盖参数声明 `type`、`default`，数值参数可声明 `min`/`max`，
`choice` 参数声明非空 `choices`。`runtime_parameters` 只允许覆盖已声明项。支持的类型为 `bool`、`int`、
`float`、`str` 和 `choice`。

参数在加载时解析，错误类型、越界、未知覆盖和非法 choice 直接失败；解析结果写入完整合同和
`contract_hash`。生产参数要按业务量纲圆整后再参与信号计算，不能只在报告层四舍五入。

## Timing、板块与风险

`build_index_timing_signal(index_df)` 和 `build_board_timing_signal(board_df)` 只返回与输入 index 对齐的
bool Series。`use_index_timing=True` 时必须有 `index_code`；`use_board_timing=True` 时必须有显式
`board_index_codes`。`require_board_member=True` 是成员过滤，和 board timing 是两个独立开关。

这些过滤只阻止新买入，不会要求策略主动清算现有持仓。timing hook 使用的窗口也必须是因果的；指数和
板块数据由 runtime reader 提供，不要在策略 hot path 启动 CLI、网络请求或写文件。

`risk_control.enable_nv` / `enable_dd` 启用引擎级新仓位缩放。策略只声明阈值和 ratios，不维护 NAV、
回撤或持仓状态，也不把风控结果写进标准 signal 列。

## 高级合同与动态目标权重

PIT auxiliary、reference series、`position_policy` 和未适配的 `portfolio_construction` 的 schema、解析器和
程序化工具已经存在，但标准 session 没有通用 provider 或执行 engine。声明这些能力会在 runtime preflight
中明确失败。

动态 absolute target weights 是已经接通的例外，但其边界很窄：仅 `portfolio.engine=target_weight`、
`run_mode` 为 `curve` 或 `assess`、`execution_mode="panel"` 和 `portfolio_construction.mode="target_weight"`。两种模式
都固定在收盘后决策、下一个官方交易日开盘执行，并由引擎维护 T+1、现金、可交易性、重试以及目标与实际
账户差异；策略不得实现 broker、账户或补仓状态机。`curve` 投影账户曲线；`assess` 以实际 broker fills
和标记账户账本投影交易段评估，不能回落为 TopN signal 评估。`fixed_rebalance`、普通 signal engine、
盘中/盘后固定价卖出、风险覆盖、择时/板块、`position_policy`、PIT/reference 输入和 grouping 仍 fail closed。
Web catalog 的 `target_weight_reference` adapter 仍只暴露 curve，CLI/programmatic assess 不增加 Web assess 路径。

需要其他高级能力时，先查询 runtime 状态；不要把 `--allow-unavailable-runtime` 当成标准回测开关，也不要
在普通 TopN 策略中自行实现第二套组合执行。

这些 schema 的字段形状如下，仅用于自备程序化 runtime 或未来独立 engine 的合同设计：

```python
# PIT auxiliary data: every row needs a real availability timestamp.
"auxiliary_data_specs": [{
    "dataset": "fundamental_snapshot",
    "fields": ["book_to_price"],
    "key_columns": ["stock_code"],
    "available_at_column": "available_at",
    "available_at_output_col": "fundamental_available_at",
    "join_policy": "asof_backward",  # or "exact"
    "required": True,
}],

# Reference series: the runtime supplies a bitemporal series for the symbol.
"reference_series_specs": [{
    "name": "benchmark",
    "symbol": "000300.SH",
    "fields": ["close"],
    "output_prefix": "benchmark_",
    "join_policy": "asof_backward",
}],

# Engine-owned position policy; no state machine belongs in the strategy.
"position_policy": {
    "min_hold_days": 3,
    "max_hold_days": 60,
    "stop_loss_return": -0.08,
    "take_profit_return": 0.20,
    "trailing_drawdown": -0.10,
    "cooldown_after_exit_days": 2,
},

# Use mode="top_n" for the normal signal path. Other modes need a compatible
# portfolio engine and are not consumed by the standard V1 session.
"portfolio_construction": {
    "mode": "fixed_weight",
    "rebalance_frequency": "daily",
    "rebalance_dates": [],
    "cash_buffer": 0.05,
    "max_single_weight": 0.20,
    "max_turnover": 0.50,
    "normalize_weights": True,
},
```

动态 engine 的 `TargetWeightContext` 提供只读的 `trade_date`、`market_slice`、已解析 parameters、
`actual_weights`、`last_target_weights`、持仓、可卖数量、成本、标记价、现金和权益。
`build_target_weights(context)` 只返回 `symbol -> non-negative absolute weight`：`{}` 表示清仓目标，`None`
表示不创建新目标并保留当前 target/retry 状态。权重校验、现金、换手、成交、费用和持仓仍归 engine。
`position_policy`、非 `top_n` 且非 `target_weight` 的 portfolio mode 不能加入标准 showcase，除非对应 runtime
capability 已经明确可用。

## 发现与验证命令

```powershell
python tools/codex_strategy.py fields --configured
python tools/codex_strategy.py capabilities --runtime v1 --available-only
python tools/codex_strategy.py capabilities --runtime v1 --id cross_section --json
python tools/codex_strategy.py scaffold --name <name> --profile <rule|factor|panel> --runtime v1
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode curve --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --runtime v1 --portfolio-engine target_weight --run-mode curve --capability target_weight_decision
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode assess --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --runtime v1 --portfolio-engine target_weight --run-mode assess --capability target_weight_decision
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20250102 --end-time 20250331 --target-weight-assess --override portfolio.max_single_position_pct=0.3
python tools/codex_strategy.py check --module strategy_library.generated.<name>
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20240101 --end-time 20260630
```

普通策略的固定循环是修改同一个 `strategy_library/generated/<name>.py` 并重复同一条 backtest 命令；先读
`summary.json`，把运行分类为 Invalid、Unmet 或 Passed。模板/authoring surface 变更必须运行：

```powershell
python tools/llm_authoring_gate.py
python tools/perf_smoke.py --quick
python tools/verify_changed.py
```

native 策略迁移的最小验收顺序是：固定 worker=1 记录 feature、cross-section、signal、selection 和
financial digest；再在相同输入下比较 2/4 workers。最终验收以 semantic financial digest exact 为准，
不能用最终净值、交易数量或 `allclose` 替代；浮点差异即使很小，也必须确认不会改变阈值、排序、成交或
结果 artifact。

## 按需组合回归参考

先用 `CAPABILITY_WIRING.md` 核对独立接口。确需组合代码时，`capability_showcase.py` 的对应关系如下；
这不是生成前的阅读清单，也不推荐其中的经济假设：

- `STRATEGY_META`：panel、`feature_scope="stock"`、额外字段、TopN、三组 rank、两组 breadth、passthrough、
  三组 cross-section transform、类型化参数和 timing/risk 开关。
- `feature_engine()`：股票内 grouped 时序计算及额外字段的输入、输出位置。
- `market_feature_sources()`：只生成因果 `mf_*` 源列，不做日内横截面聚合。
- `_compute_panel_features()`：一次完整 panel feature 调用。
- `_compute_panel_signals()`：消费框架注入的 rank、aggregate、passthrough 和 transform，生成 raw intent
  与有限的 TopN priority。
- `build_index_timing_signal()` / `build_board_timing_signal()`：完整 timing hook 形状，默认关闭以保持
  本地 fixture 自包含。
- `Strategy`：只通过 `strategies.api` 装配 `FeatureBatch` / `SignalBatch` 和 timing wrapper。

如果策略只需要普通 OHLCV，不要把 showcase 中的全部开关照搬进去；动态目标权重策略也不要从该 TopN
showcase 复制 signal、`sort_spec` 或槽位 metadata。先查询 `target_weight_decision`，用带 engine/run-mode 的
scaffold 生成骨架，并以 `strategy_library.generated.target_weight_reference` 为可执行合同参考。
