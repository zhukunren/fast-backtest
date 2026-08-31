# V1 Panel-Native 性能破坏性重构实施计划

Status: DONE
Document ID: V1-PNPBRP-2026-08-05
Opened: 2026-08-05
Closed: 2026-08-31
Scope: V1 curve/assess panel 决策、TopN、行情访问、组合执行、策略作者合同、共享 fixed-rebalance
行情传输和性能验收
Authority: 破坏性重构实施记录；当前运行事实仍以 `CURRENT_ARCHITECTURE.md` 为准

当前运行事实仍以 `docs/architecture/CURRENT_ARCHITECTURE.md` 为准。本文允许破坏策略 API、内部结果合同、
配置和模块边界，目标是在一次发布切换中用唯一的 panel-native 路径替换当前实现。本文不提供兼容期、
双写、shadow、fallback 或运行时后端选择。

## 0. 2026-08-06 候选实施状态

候选代码已完成 S1-S5 的一次性切换：生产 curve/assess 使用 `PricePanel`、`ColumnStore`、`PanelView`、
`FeatureBatch`、`SignalBatch`、`SelectionBatch` 和 `QuoteStore`；旧 runtime、factory adapter、逐股
行情/信号字典、旧 market-rank/signal processor/precheck 与热路径 selector 已删除。策略合同版本为
`2.0`，受管 Web 快照由 canonical strategy source 重新发布。`ArtifactPolicy.NONE` 不构造报告
DataFrame，`FULL` 只在组合执行完成后投影，二者由财务不变量测试约束。

第 12 节工具和固定输入已经落地。2026-08-06 本地校验得到：

- panel SHA-256：`204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e`；
- spec SHA-256：`b0159150d669fc3e6f3eb2f18d27cbe14d9f7aff0aa8f71f32e56e07d7f9f83e`；
- P0 单次 candidate digest：`b2c1ba82b3afca6a747c5b1c9ed6a5900f95f7e82051528c5372dd231f8b70a9`；
- 最终本地 P0 报告：`output/tools/v1_panel_native_candidate_final_20260806/report.json`；
- P0 单次 candidate：`panel_load=0.0705516s`、`decision_build=0.0840237s`、
  `engine_run=0.0218569s`、kernel `0.1058806s`、end-to-end `0.2765706s`、
  process-tree peak RSS `109268992` bytes；
- 报告明确记录 `formal_eligible=false`、`acceptance_status=candidate_only_dirty_worktree`；
- `paired` 命令在采样前以
  `formal paired A/B requires two clean worktrees; baseline_dirty=True candidate_dirty=True` 拒绝当前工作树。

候选实现最终本地门禁：`2248 tests collected`、`2248 passed`；offline smoke、LLM authoring gate
（`91 passed` 加真实 offline 回测）、固定日期 TopN slice、`perf_smoke`、`hotpath_smoke` 和 7 个受管 Web
snapshot 校验均通过。`perf_smoke` 的 kernel compare 为 `0.048s`、process-tree peak RSS 为 `110.1MiB`；
TopN slice 在 `2025-05-16` 返回 3 行。上述数字是 dirty worktree 候选校验，不具备正式 release 或性能
验收资格。

上述单次 P0 数据只证明候选工具可运行、阶段映射和 digest 产物有效，不是性能改善结论，也不能替代
P1-P5 的 15 对正式样本。该段记录 2026-08-06 的候选状态；2026-08-31 已按用户批准的精简 Web
产品验收口径关闭实现计划。完整 panel-native 全引擎 15-pair wall/RSS 协议仍作为独立发布证据维护，
不回写为本计划的已完成证据。

2026-08-19/20 迁移审计补充：当前日常 panel SHA-256 为
`2fdf9753062e82062433c191808266710be955a0b038b75605d928598271efd6`，manifest 文件 SHA-256 为
`2e3490fa3b0199ee3b9a5344a689fe880202a64d4f2ebe424ad4c2d7e2037f59`，约 16,813,463 行、5,544
只股票、最大日期 2026-08-18。它不是本节的冻结输入；未修改的 spec 仍要求 panel
`204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e` 与 manifest
`e9d8b6772d3977eaba653569b86e23c3ca5408eab5ccca4dd9210d0a27f5b4fe`，因此 `verify-inputs` 必须
继续 fail closed。

## 1. 决策与完成定义

本次重构采用以下唯一方向：

1. 一次读取并规范化行情，建立位置稳定的只读 panel；
2. 策略只返回与 panel 行位置严格对齐的派生列和布尔信号数组，不返回完整 DataFrame；
3. 市场横截面、信号过滤、可成交预检和 TopN 全程使用数组与行位置；
4. 组合引擎直接查询同一份数组型行情存储，不再接收逐股 DataFrame 字典；
5. 只在最终结果和报告边界投影 DataFrame；
6. 单次回测保持单进程。需要并发时只在单次回测之外调度相互隔离的完整 run；
7. 全部仓库策略、模板、scaffold 和受管 Web 快照一次性迁移，旧合同直接删除。

完成必须同时满足：

- curve/assess 只有一条生产执行路径，配置中不存在旧/新实现选择器；
- 热路径中不存在 `price_frames`、`signal_frames` 或完整 panel 的 split/concat/merge 往返；
- 初始规范化和外部数据对齐完成后，不再按 `trade_date + stock_code` 做行键 merge；
- 策略不能覆盖键、OHLCV、框架信号列或其他策略/框架拥有的列；
- 选股、成交、持仓、现金、费用、交易账本和净值与冻结基线精确一致；
- 在本轮批准的精简产品范围内，现有 Web 策略库结果不变且性能不降低；
- 完整正式配对 A/B 的 wall time 和峰值 RSS 门槛作为独立发布协议维护，不作为本轮实现关闭条件；
- 现有性能基线不得上调，现有正确性门禁不得放宽；
- 旧符号、旧配置、旧文档说明和兼容测试全部删除，而不是标记 deprecated。

## 2. 为什么废弃混合执行方案

被替代计划试图保留两套策略作者模型和旧公共 API，再通过私有 adapter 推断逐股可并行阶段。这条路线有
四个结构性问题：

- 任意 Python hook 可能读取模块状态、完整横截面、缓存或其他进程外对象，框架无法仅凭函数形状证明
  其纯度和进程隔离性；
- Windows `spawn` 需要序列化 DataFrame chunk，容易用 CPU 并行换来额外复制、RSS 和启动成本；
- Python 3.11/3.12 的 `ProcessPoolExecutor` 不能满足“单任务超时后可靠终止对应 worker 且不污染本轮”
  的失败语义；
- `legacy/serial/shadow/process/auto` 和 adapter 会把一次性能重构永久变成多路径维护问题。

它还把单区间切换条件依赖到未来多区间调度，扩大了范围。新方案不实现多区间，不在单次回测内部创建
进程池，也不保留任何运行时兼容入口。

## 3. 重构前实现与方向性证据

### 3.1 切换前已核对的调用链

切换前 curve/assess 信号主链为：

```text
backtest/orchestration/signal_pipeline.py
-> backtest/engine_batch.py::run_backtest_all_stocks
-> data/market_panel.py::preload_panel_ohlcv_result(split_frames=False)
-> strategies.panel::apply_panel_features
-> backtest.market_rank build/split/concat/merge
-> strategies.cross_section
-> strategies.panel::apply_panel_signals
-> backtest/engine_batch_panel.py::build_panel_signal_batch_result
-> backtest.signal.processor::run_signal_pipeline
-> backtest.decisions.contracts::SignalDecision / MarketDataView
-> backtest.engines.vectorized | backtest.engines.broker
-> backtest.allocation.allocator
```

具体浪费点：

- `strategies/templates/runtime.py` 在 feature 和 signal 阶段分别逐股 `groupby`，对每组 copy/merge，最后 concat；
- `backtest/market_rank.py` 先得到完整 rank panel，再拆成逐股字典，attach 时重新 concat 和 merge；
- `backtest/engine_batch_panel.py` 从完整 signal panel 构造逐股 signal/price frame；
- `backtest/signal/processor.py` 随后把逐股信号重新拼接后排序和 TopN；
- `backtest/signal/precheck.py` 按股票循环，并经 `PriceDataCache` 再查当前或下一根行情；
- `MarketDataView`、vectorized/broker engine 和 allocator 继续传递 `Mapping[str, DataFrame]`；
- allocator 取得逐股 DataFrame 后才重新构造 NumPy 搜索元数据。

`data/market_panel.py::_normalize_panel_frame()` 已经完成键校验、股票代码规范化、日期规范化、
`stock_code, trade_date` 稳定排序和 `RangeIndex` 重建。这是建立全程位置合同的现成边界。

### 3.2 当前方向性性能样本

计划时的现有运行记录
`output/pipeline/run_meta/20260805_210409_725786_37440_64544b42026294991cf1fcf5124d7802.json`
覆盖 1,952 只股票，窗口为 2024-01-02 至 2026-06-23，主要阶段如下：

| 阶段 | wall time |
| --- | ---: |
| `decision_build` | 6.5997 s |
| `backtest_all_stocks` | 6.1498 s |
| panel 读取 | 1.9791 s |
| 策略 feature | 0.8353 s |
| 策略 signal | 0.4800 s |

上述 panel/manifest 是 2026-08-06 计划时的方向性样本，不代表当前日常可变 panel，也不构成冻结
benchmark input。
| raw signal 处理 | 0.2203 s |
| lazy price split | 0.5945 s |
| signal split | 0.3441 s |
| TopN signal pipeline | 0.4393 s |
| portfolio engine | 1.3926 s |
| plot/result projection | 5.6807 s |

仅 price/signal split 就可见 0.9386 s，约占 `decision_build` 的 14.2%，而 feature 与 signal 计算合计
约 1.3154 s。这说明应先消除数据形状往返，再决定是否需要更底层的核优化。报告/绘图也占据显著时间，
因此必须与决策解耦，并由正式 A/B 的完整报告 case 单独约束，不能从端到端测量中消失。

该记录来自 dirty worktree，只能作为架构方向证据，不能作为正式性能基线。正式 A/B 必须使用第 12 节的
代码、数据、股票池和环境身份协议。

当前本地 panel manifest 的计划快照为：

- 文件：`data/panel_cache/stock_daily.parquet`；
- SHA-256：`204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e`；
- 16,723,839 行、5,530 只股票、重复键 0；
- 日期范围：1990-12-19 至 2026-07-22。

实施时必须重新核验实际文件 hash。hash 不同不能沿用本节数字作为配对输入。

## 4. 目标执行链

```text
read projected columns once
        |
        v
normalize keys/OHLCV + align declared external inputs once
        |
        v
seal PricePanel + PanelIndex + ColumnStore
        |
        v
strategy.compute_features(PanelView) -> FeatureBatch
        |
        v
market ranks / aggregates / cross-section -> aligned columns
        |
        v
strategy.compute_signals(PanelView) -> SignalBatch
        |
        v
framework raw-signal finalization + timing/board filters
        |
        v
position-based tradability precheck + stable TopN -> SelectionBatch
        |
        v
PanelDecision(SelectionBatch, QuoteStore)
        |
        v
sequential portfolio state engine -> PortfolioResult
        |
        v
result/report DataFrame projection and optional artifact writing
```

从 panel seal 开始，行位置就是唯一内部身份。键列只用于校验、tie-break 和最终投影，不再用于数据拼接。

## 5. 唯一内部合同

建议新增 `backtest/panel_native/`，但按下面的所有权聚合模块，避免为每个小类型建立文件：

- `contracts.py`：公开于 V1 内部的只读数据合同；
- `panel.py`：规范化结果、索引、列存储、只读策略视图和行情查询；
- `market.py`：rank、aggregate 和 cross-section kernels；
- `selection.py`：信号 finalization、预检和 TopN；
- `decision.py`：从 selection 到 engine request 的装配；
- `projection.py`：结果和报告 DataFrame 的唯一投影边界。

### 5.1 `PanelIndex`

`PanelIndex` 在规范化后构造一次，至少包含：

```python
@dataclass(frozen=True, slots=True)
class PanelIndex:
    row_count: int
    stock_codes: tuple[str, ...]
    stock_id_by_row: np.ndarray       # int32[row_count]
    stock_offsets: np.ndarray         # int64[n_stocks + 1]
    trade_dates: np.ndarray           # datetime64[ns][row_count]
    date_id_by_row: np.ndarray         # int32[row_count]
    rows_by_date: np.ndarray           # int64[row_count], stable date/code permutation
    date_offsets: np.ndarray           # int64[n_dates + 1]
    next_row_by_row: np.ndarray        # int64[row_count], same stock or -1
```

`stock_offsets` 依赖规范化后的 stock-major 连续布局；`rows_by_date/date_offsets` 为横截面阶段提供 date-major
视图，不复制业务列。全部数组创建后设置为不可写。

### 5.2 `PricePanel`、`ColumnStore` 和 `PanelView`

`PricePanel` 独占规范化后的键和 OHLCV 数组；`QuoteStore` 只是它的只读查询视图，不复制数组。
`ColumnStore` 保存策略和框架追加的派生列，每列只注册一次。`PanelView` 只暴露：

- `column(name) -> np.ndarray`：只读、一维、位置对齐数组；
- `series(name) -> pd.Series`：需要 pandas 公式时的零拷贝只读视图；
- `stock_id_by_row`、`date_id_by_row`、stock slices 和 date row positions；
- 明确列目录，不暴露可修改的完整 DataFrame。

策略可以在函数内部构造只含必要列的临时 Series/DataFrame，但不能取得或返回框架拥有的完整 panel。

### 5.3 `FeatureBatch`

```python
@dataclass(frozen=True, slots=True)
class FeatureBatch:
    columns: Mapping[str, np.ndarray]
```

每列必须长度等于 `row_count`、一维、dtype 明确且列名唯一。不得返回 key、OHLCV、标准信号列，不能覆盖
既有列。框架验证后把数组设为只读并注册到 `ColumnStore`。

### 5.4 `SignalBatch`

```python
@dataclass(frozen=True, slots=True)
class SignalBatch:
    buy_raw: np.ndarray               # bool[row_count]
    sell_raw: np.ndarray              # bool[row_count]
    columns: Mapping[str, np.ndarray] # 仅 signal 阶段新增的排序/诊断列
```

策略不再调用 `finalize_signals()`，也不写 `direction`、`buy_signal` 或 `sell_signal`。框架统一拥有窗口过滤、
raw/final 信号归属、同日冲突优先级、T+1 语义和 guardrail。`direction` 字符串只在报告投影时产生。

### 5.5 `SelectionBatch`、`QuoteStore` 和 `PanelDecision`

`SelectionBatch` 至少保存：

- 通过基础过滤的 buy 行位置；
- 可成交候选行位置；
- candidate-factor 截面行位置；
- 最终 TopN 行位置；
- 各阶段按日期计数和过滤诊断。

`QuoteStore` 提供按 row position、stock slice 和 `stock_id + trade_date` 的数组查询，并直接使用
`next_row_by_row`。不存在逐股 DataFrame cache。

`PanelDecision` 持有 `SelectionBatch`、`QuoteStore`、交易日索引和必要元数据。它不持有
`selected_df`、`candidate_df`、`price_frames` 或 `signal_frames`；这些 DataFrame 只由 `projection.py`
按报告需要生成一次。`TargetWeightDecision` 也持有同一 `QuoteStore` 类型；`EngineRequest` 不再重复保存
另一份 market-data 字段，engine 只从具体 decision 读取行情。

### 5.6 全程不变量

- `(stock_code, trade_date)` 唯一，stock/date 均已规范化；
- 股票内部日期严格递增，所有 shift/rolling 使用 `stock_offsets` 或等价 stock id 分组；
- `row_count`、键位置和 OHLCV 从 seal 到 run 完成保持不变；
- 任意派生数组长度、dtype、NaN mask 和写保护状态在注册时验证；
- `next_row_by_row` 永远不能跨股票；
- date group 内 stable tie-break 最终使用规范化 `stock_code`；
- 策略输入发生 mutation、返回共享可写 base array 或覆盖列名时整轮失败；
- 未来数据、PIT、schema、信号归属和行情不变量错误仍使整轮回测无效。

## 6. 阶段所有权与禁止行为

| 阶段 | 唯一所有者 | 输入 -> 输出 | 热路径禁止行为 |
| --- | --- | --- | --- |
| 读取/规范化 | `data.market_panel` + `panel_native.panel` | source -> sealed `PricePanel` | 重复读取、逐股 frame |
| 外部输入对齐 | data-input loader | keyed source -> aligned arrays | seal 后 merge、隐式 forward fill |
| 策略特征 | strategy | `PanelView` -> `FeatureBatch` | 返回完整 panel、改写 base |
| 市场截面 | `panel_native.market` | aligned arrays -> aligned arrays | split/concat、按键 attach |
| 策略信号 | strategy | `PanelView` -> `SignalBatch` | direction 字符串、删行、重排 |
| 信号 finalization | `panel_native.selection` | raw bool arrays -> final masks | 策略自行实现框架 guardrail |
| 预检/TopN | `panel_native.selection` | row positions -> `SelectionBatch` | `PriceDataCache`、逐股 DataFrame |
| 组合 | allocation/engine | decision + quote arrays -> result arrays | `Mapping[str, DataFrame]` |
| 报告 | `panel_native.projection` | result arrays -> DataFrames/files | 反向影响决策或成交 |

外部辅助数据、参考序列、行业和板块成员只能在 seal 前通过一个显式、验证过的 indexer 对齐。对齐必须验证
唯一键、PIT 可见时间、缺失策略和输出长度；不能把 DataFrame merge 留在策略或市场阶段。

## 7. 关键算法设计

### 7.1 Market rank、aggregate 和 cross-section

- 使用 `rows_by_date/date_offsets` 取得每日行位置；
- rank 对每个声明源列生成位置对齐数组，并精确保留现有 ascending、pct、method、NaN 和最小样本语义；
- 同值时使用稳定排序，最终 `stock_code` tie-break 与当前 TopN 口径一致；
- aggregate 在 date group 上计算一次，再按位置 scatter；
- winsorize/zscore/neutralize 直接读取注册列并写新数组；neutralize 可以循环真实分组，但不得复制完整 panel；
- 首版以精确一致为先，只有 profile 证明为热点后才把独立数值 kernel 改为 NumPy/Numba。

`MarketRankStore.frames_by_stock`、`_split_by_stock()` 和 attach merge 全部删除。

### 7.2 Raw signal finalization

框架把 `SignalBatch.buy_raw/sell_raw` 与 eval window、signal availability、index/board timing 和声明式过滤
组合成最终 bool mask。冲突、窗口边界和 T+1 规则只实现一次。热路径不创建 `direction` object array。

### 7.3 可成交预检

预检以 buy row positions 为输入：

- `signal_close` 查询当前行；`next_open` 读取 `next_row_by_row[position]`；
- `-1` 表示同股票无 next bar，严格遵循 `require_next_bar`；
- next row 即使存在，也必须落在本轮允许的执行窗口内，否则按缺少可执行 next bar 处理；
- 停牌/无量、涨跌停、板块限幅和缺行情规则直接读取 quote arrays；
- 输出保留通过位置和按原因计数，不按股票 groupby，不 concat 过滤结果；
- 对当前/下一行的每种边界建立真值表测试，防止跨股、跨窗口或最后一行错误。

### 7.4 稳定 TopN

TopN 只处理通过过滤的 row positions：

- sort spec 在执行前解析为类型化列引用；
- 逐 key 反向做稳定间接排序，显式实现升/降序和 NaN-last；
- `stock_code` 是最终稳定 tie-break；
- 按 `date_offsets` 或候选 date id 取得 `candidate_n` 和 `top_n`；
- candidate backfill 使用位置集合，不重新拼 DataFrame；
- 只有 `selected/candidate/daily_summary` 报告请求时才投影对应窄表。

首版不得使用会改变稳定性或 NaN 语义的 `argpartition`。后续若引入，必须以属性测试证明与稳定全排序完全
一致后才替换。

### 7.5 QuoteStore 与组合状态机

vectorized 和 broker preset 都改为接收 `PanelDecision`：

- allocator 以 stock id、signal row position 和预计算 quote offsets 构建交易请求；
- 当前 `_build_price_meta()` 中从逐股 DataFrame 提取的 dates/OHLCV/sell positions 改为 QuoteStore view；
- 组合状态仍按交易日串行推进，现金、slot、T+1、费用和强平不能并行；
- 交易记录先追加到类型化列 buffer，结束后一次构造 ledger/equity DataFrame；
- `AllocationBuildResult.trading_dfs` 改为数组型 `PortfolioResult`，净值模块直接消费该结果；
- slot-broker 与 vectorized 共享行情访问和结果投影，但保留各自成交语义。

fixed-rebalance 的目标权重、频率和成交规则不变，但 `fixed_rebalance_runner`、rebalance preset 和 static
allocation 同步改为查询 `QuoteStore`。这样共享 engine contract 中不再为了 fixed 模式保留
`Mapping[str, DataFrame]`。

### 7.6 输出与 `FAST_PIPELINE`

curve/assess 的决策始终在内存完成。删除信号文件作为决策输入的 fallback，以及 `FAST_PIPELINE`/
`run.fast_pipeline` 对执行路径的选择。是否写报告由调用方传入的 `ArtifactPolicy` 决定，并发生在
`PortfolioResult` 已完成之后；关闭写盘不能改变任何决策、成交或结果对象。逐股 metrics 和 TopN segment
报告直接查询 QuoteStore：逐股 metrics 保持当前“全部有买入信号股票”的覆盖，TopN segment 使用最终选择
位置；二者都不能为了可选报告预先拆分全市场。正式性能报告同时保存 `ArtifactPolicy.none` 的回测内核和
`ArtifactPolicy.full` 的端到端结果。

## 8. 明确删除清单

切换提交必须删除或彻底改写以下内容，不留转发 shim：

| 当前内容 | 最终动作 |
| --- | --- |
| `TemplateRuntime`、`_LegacyTemplateRuntime`、`create_template_runtime` | 删除 |
| rule/factor 与 direct full-panel 两套 panel 作者路径 | 合并为第 9 节唯一协议 |
| panel 策略的 `create_strategy_class` 适配层 | 删除；panel 模块直接导出新协议 `Strategy` |
| `build_panel_features(panel) -> DataFrame` | 替换为 `compute_features(PanelView) -> FeatureBatch` |
| `build_panel_signals(panel) -> DataFrame`、`finalize_signals()` 策略调用 | 替换为 `compute_signals(PanelView) -> SignalBatch` |
| `backtest/engine_batch_panel.py` 的 split/metrics 装配 | 删除，职责进入新执行链和报告投影 |
| `BatchBacktestResult.signal_frames/price_frames` | 删除 |
| `SignalPipelineResult.signal_frames/price_frames` | 删除 |
| `MarketRankStore.frames_by_stock` 和 rank attach merge | 删除 |
| curve/assess 的 signal file/dict concat 输入 | 删除 |
| `core/caching/price_data_cache.py` 及全部生产调用点 | 删除 |
| `MarketDataView`、`price_frames/from_frames` | 删除，由 `QuoteStore` 替换 |
| `EngineRequest.market_data` 重复字段 | 删除；行情只由具体 decision 持有 |
| engine/allocator/broker 的 `price_frames` 参数 | 删除 |
| `DECISION_SCHEMA_VERSION = 2` 和旧 complete-spec schema | 直接升级，不提供旧 schema reader |
| `FAST_PIPELINE`、`run.fast_pipeline` 执行分支 | 删除 |
| `panel_split_by_stock`、lazy split 等失效遥测 | 删除或替换为新阶段名 |
| 旧 API 专项测试和兼容 fixture | 删除并改写为新合同测试 |

当前生产调用点均位于 signal precheck、allocation、broker 和 TopN evaluation。它们全部迁移到
`QuoteStore` 后直接删除 `PriceDataCache`，不保留同名 facade 或仅供测试使用的旧 cache 合同。

不得新增 panel compute/runtime backend 的选择器或等价物：`panel_compute_mode`、`legacy`、`serial`、
`shadow`、`process`、`use_new_panel`、`fallback_to_old`。`panel.source` 只有 `parquet`；
`auto/summary_table` 已删除，不提供运行时兼容回退。数据库 materialization 与回测读取是两个明确
步骤，版本回退只通过 Git/发布物整体回滚。

## 9. 唯一策略作者协议与迁移

所有 panel 策略导出零参数 `Strategy`，实现同一个协议：

```python
class Strategy:
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        close = pd.Series(panel.column("close"), copy=False)
        momentum = close.groupby(panel.stock_id_by_row, sort=False).pct_change(20)
        return FeatureBatch(columns={"momentum": momentum.to_numpy(copy=False)})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        momentum = panel.column("momentum")
        return SignalBatch(
            buy_raw=np.asarray(momentum > 0.1, dtype=bool),
            sell_raw=np.asarray(momentum < 0.0, dtype=bool),
            columns={"score": momentum},
        )
```

`STRATEGY_META`、descriptor、PIT 数据声明和 sort spec 可以保留，但 hook 名称、输入和返回类型直接升级。
`strategy_contract_version` 固定升级到 `2.0`，complete-spec schema 升级到 `3.0`，
`DECISION_SCHEMA_VERSION` 升级到 `3`；不提供旧 schema reader 或 v1/v2 runtime 分支。旧上传策略在 loader
处以“unsupported panel contract”明确失败。

计划时的文本扫描发现 12 个 `create_template_runtime` 调用文件（包含 Web snapshot），且受管 Web 发布 manifest
有 7 个权威 source/snapshot 对。S0 必须通过真实 loader 生成排序后的完整迁移清单，不能只依赖 grep。

迁移顺序固定为：

1. 更新唯一 panel 模板、scaffold、静态检查和公共 API 导出；
2. 迁移 `strategy_library/builtin`；
3. 迁移 `strategy_library/generated` 和其他仓库受管策略；
4. 对 manifest 中的 Web 产品先迁移 canonical source；
5. 校验 Web `config.ini` 直引 canonical module，描述与缓存 hash 绑定同一个根源码；
6. 迁移不受 manifest 管理但仍属于产品面的 Web-only 策略；
7. 真实 loader 枚举全部活动策略，旧 hook 和旧 helper 引用必须为零。

策略业务公式、阈值、排序、metadata 和交易语义不得借迁移改变。每个策略迁移前后保存 feature/signal/TopN
canonical digest；任何差异先修策略迁移，不能进入性能调优。

### 9.1 LLM 策略生产能力保持门禁

唯一作者合同的切换不能以降低 LLM 根据模板生成策略或调用工具的能力为代价。仓库提供固定入口：

```powershell
python tools/llm_authoring_gate.py
```

该门禁是后续版本的永久工程合同，至少同时验证：

1. rule、factor、panel 三种 scaffold 只生成 `compute_features` / `compute_signals` 新合同，且作者依赖
   只从 `strategies.api` 导入；
2. scaffold 可 compile、通过 draft check，并由真实作者合同测试执行逐股和 full-panel 计算；
3. 权威模板、骨架、capability registry、作者 API、handbook、工具说明和 strategy-research skill 不教授
   已退役 hook/runtime；
4. `backtest`、`validate`、`capabilities`、`fields`、`scaffold`、`check` 六个
   `tools/codex_strategy.py` canonical 命令持续可调用，JSON 输出合同由专项测试约束；
5. agent backtest worker 继续生成可解析的 `summary.json`、`static_check.json` 和
   `execution_stages.json`，失败阶段和迭代反馈不能退化为无结构异常；
6. 至少一个真实 panel-native 策略通过 loader 和 deterministic offline V1 回测链。

`tools/full_quality_gate.py` 必须保留该步骤；release audit 必须把门禁工具列为必需文件。任何模板、
scaffold、authoring capability、策略公共 API、静态检查、Codex 策略 CLI 或作者文档变更都必须运行此
门禁。不得通过删除测试、缩小 profile/命令集合、只验证 `--help`、mock 掉 offline engine 或恢复旧兼容
合同使其通过。新增命令和能力可以扩展集合，但不能移除上述既有能力。

## 10. 实施阶段与原子切换

实施在独立分支完成。S1-S4 的新模块只能由聚焦测试直接调用，不能通过生产配置选择；该分支在 S5 前
不可发布。基线始终由独立 worktree 运行，不在候选代码中保留旧执行器。

### S0：冻结身份、金标准和迁移清单

代码动作：

- 新增 `tools/benchmark_v1_panel_native.py` 和版本化 benchmark spec；
- 从真实 loader 输出排序后的活动策略清单、contract hash、canonical source 和 snapshot 关系；
- 提交固定 universe、交易日历、行业/板块输入及其 SHA-256；
- 记录 baseline commit、clean status、Python/依赖、CPU、内存、panel manifest 和实际文件 hash；
- 对第 12 节全部 case 保存 keys、features、market columns、signals、selection、trades、ledger、equity digests；
- 单独记录每阶段 wall、process CPU 和完整子进程树 peak RSS。

Panel 日常 cache 与正式 freeze 分层：`tools/manage_panel_snapshots.py freeze` 复制并完整 hash panel，
形成 immutable `versions/<dataset_id>`；benchmark 的 `freeze-inputs` 不替代该复制，只把已选冻结版本
以及 universe/calendar/board 写入版本化 spec；不保留旧的 materialize 别名。

退出条件：基线可从一个 clean worktree 重复运行两次，全部金融 digest 相同；禁止更新
`tools/perf_baseline.json` 或 `tools/hotpath_baseline.json`。

### S1：PanelIndex、ColumnStore 和 QuoteStore

代码动作：

- 让读取边界生成 sealed `PricePanel`；
- 实现 stock/date offsets、date permutation 和 same-stock next row；
- 实现只读列注册、mutation 检查和 quote lookup；
- 把外部输入对齐移动到 seal 前；
- 增加随机缺日、停牌、短历史和乱序输入的属性测试。

退出条件：索引/行情查询与冻结基线逐行一致，任何输出数组都不复制 base OHLCV。

### S2：唯一策略合同和全量策略迁移

代码动作：

- 实现 `PanelView`、`FeatureBatch`、`SignalBatch` 验证；
- 一次升级 strategy/complete-spec/decision schema，并删除旧 schema 解析分支；
- 更新唯一模板、scaffold、loader、descriptor、静态检查和 authoring 文档；
- 迁移 S0 清单中的全部仓库策略；
- 发布并校验 7 个受管 Web snapshot；
- 删除策略侧标准信号 finalization 和旧 runtime/factory panel adapter。
- 接入并通过第 9.1 节 LLM 策略生产能力保持门禁。

退出条件：真实 loader 的全部活动策略只暴露新 hook；逐策略 feature/raw-signal digest 精确一致；旧 API
引用扫描为零。

### S3：Market、signal finalization、precheck 和 TopN

代码动作：

- 用 aligned market arrays 替换 rank store split/attach；
- 改写 cross-section 输出为列数组；
- 实现框架 raw-signal finalization；
- 用 row-position quote gather 改写 precheck；
- 用稳定间接排序和 date groups 改写 candidate/TopN；
- 报告投影移出决策计时区间。

退出条件：market 列、最终信号、每个过滤原因、candidate 和 TopN 键/顺序精确一致；新代码中无按键 merge
和逐股 frame 字典。

### S4：组合引擎与结果投影

代码动作：

- 删除 `MarketDataView` 和 `EngineRequest.market_data`，signal/target-weight decision 直接持有 `QuoteStore`；
- vectorized、broker、allocator、trade extraction 和 net value 使用数组型 decision/result；
- fixed-rebalance runner、rebalance preset 和 static allocation 使用同一 QuoteStore 查询合同；
- 将逐股 price metadata 改为共享 panel offsets；
- 将交易和净值 DataFrame 构造集中到最终 projection；
- 删除 curve/assess 的 file signal fallback 和 `FAST_PIPELINE` 路由。

退出条件：两种 engine 的成交、费用、现金、持仓、ledger 和 equity 精确一致；决策是否写盘不影响任何
digest。

### S5：唯一生产切换与删除

代码动作：

- `SignalDecisionPipeline` 只调用新 pipeline；
- 一次删除第 8 节所有旧字段、函数、配置和测试；
- 增加静态退役扫描，禁止旧符号重新出现；
- 运行完整迁移清单和两个 engine 的端到端回归；
- 不引入 feature flag、fallback 或 shadow。

退出条件：生产导入图只有一条 panel-native 路径；从任意支持配置都无法进入旧实现。此时才允许进入正式
性能验收。

### S6：按 profile 优化核并完成验收

仅允许优化正式 profile 证明占时显著的 kernel。优先顺序为：减少分配和 dtype 转换、NumPy 分组 kernel、
Numba 数值循环；不引入新的 DataFrame engine 或单次回测进程池。

退出条件（完整发布协议）：第 11、12 节全部门禁通过。任一优化造成金融 digest 变化必须回退该优化，
不能用容差放行。本轮实现按精简 Web 产品验收关闭，完整发布协议不因本计划关闭而删除。

### S7：更新当前事实并关闭计划

更新 `CURRENT_ARCHITECTURE.md`、`docs/handbook.md`、`strategies/API.md`、模板说明、配置示例、
`docs/validation/pydantic.md` 和所有受影响索引。按本轮批准的精简 Web 产品验收，代码、删除扫描、
Web 策略结果不变和性能不降低证据均通过后，将本文状态改为 `DONE`；完整正式 A/B 仍单独维护。

## 11. 正确性测试与固定门禁

至少新增以下聚焦测试：

- `tests/test_panel_native_index.py`：唯一键、stock/date offsets、缺日和 next-row 边界；
- `tests/test_panel_native_contracts.py`：长度、dtype、列所有权、写保护和 mutation 失败；
- `tests/test_panel_native_market.py`：rank/aggregate/tie/NaN/winsorize/zscore/neutralize；
- `tests/test_panel_native_selection.py`：raw finalization、预检真值表、稳定 TopN 和 candidate backfill；
- `tests/test_panel_native_quote_store.py`：按位置、股票和日期 lookup；
- `tests/test_panel_native_portfolio_parity.py`：T+1、涨跌停、停牌、费用、slot、强平和净值；
- `tests/test_panel_native_fixed_rebalance_parity.py`：共享 QuoteStore 切换前后的权重、成交、费用和净值；
- `tests/test_strategy_panel_contract_inventory.py`：全部活动策略加载和旧 hook 为零；
- `tests/test_retired_panel_paths.py`：旧符号、配置和生产 import 为零。
- `tests/test_strategy_authoring_llm_gate.py`：作者材料、scaffold profile、公共导入、canonical CLI 和
  full-gate 接线保持不退化。

canonical digest 固定为 schema v1：

- header 编码 stage、列顺序、列名、logical dtype、shape 和 row count；
- 整数、布尔、浮点和 `datetime64[ns]` 转为 C-contiguous little-endian bytes；
- 缺失 bitmap 单独编码，浮点 NaN payload 规范成同一 quiet-NaN 后再编码，有限值 bit pattern 不做容差；
- 字符串先规范为 UTF-8，再按 `uint64 length + bytes` 编码；mapping key 按 `str.casefold` 排序；
- 对 header、bitmap 和 value bytes 顺序计算 SHA-256，并在不一致时额外输出首个 stage/column/row 差异。

digest 生成、首差异定位和报告写入均在性能计时外，但输入必须是该次被测 run 的实际内存结果，不能从
另一个缓存 artifact 代替。

精确一致定义：

| 产物 | 比较规则 |
| --- | --- |
| keys、row positions、日期、股票代码 | dtype、长度、值和顺序完全相同 |
| OHLCV | dtype、IEEE 值和 NaN mask 完全相同 |
| feature/market/sort 列 | dtype、值、NaN mask 完全相同 |
| raw/final signal、过滤原因 | bool/枚举逐元素完全相同 |
| candidate/TopN | 键、顺序和每日数量完全相同 |
| fills/trades/ledger | 行、顺序、价格、数量、费用和原因完全相同 |
| holdings/cash/equity/net value | 每日逐字段完全相同 |
| 仅展示文本/路径/计时 | 不纳入金融 digest，但单独校验 schema |

框架、架构和 panel 热路径改动每阶段必须运行直接相关测试；S5/S6 固定运行：

```powershell
python tests/test_offline_smoke.py
python tools/llm_authoring_gate.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

随后运行项目完整质量门禁。现有 smoke 是防回退门禁，不代替第 12 节真实配对 A/B。

## 12. 正式性能 A/B 协议

### 12.1 固定输入

S0 新增并提交：

```text
tools/benchmarks/v1_panel_native/spec.json
tools/benchmarks/v1_panel_native/universe_growth_1952_20260805.txt
tools/benchmarks/v1_panel_native/trade_calendar_20210104_20260623.parquet
tools/benchmarks/v1_panel_native/industry_board_snapshot_20260805.parquet
```

`universe_growth_1952_20260805.txt` 从上述真实 run metadata 的 resolved universe 提取，按 `str.casefold`
排序。benchmark 禁止重新查询 stock_basic 或动态解析股票池。spec 必须记录每个文件 SHA-256、panel
manifest SHA-256、panel 实际 SHA-256、策略 source hash、配置 hash 和依赖版本。

正式 spec 同时保留 panel raw content SHA、manifest raw file SHA、canonical manifest SHA、`dataset_id`、
`semantic_fingerprint` 和 `source_config_hash`。当前 manifest contract 为 schema-v3，并要求 nested
`source_config`；schema-v2/flat 旧 manifest 不做运行时兼容，普通 session 只 metadata fallback 并 warning，
strict validation、freeze 和 `verify-inputs` 直接失败。canonical identity 排除 `created_at_utc`、路径、
输出名和 provenance；`verify-inputs` 每次重新计算所有冻结文件的 raw SHA，并交叉检查 manifest 的内容声明。

正式 case 固定为：

| Case | 策略 | eval window | offset | engine | 目的 |
| --- | --- | --- | ---: | --- | --- |
| P0 | `strategy_library/builtin/offline_smoke.py` | 2025-01-02..2025-03-31 | 0 | vectorized | CI 正确性/小负载 |
| P1 | `strategy_library/builtin/offline_smoke.py` | 2024-01-02..2026-06-23 | 250 | vectorized | 低公式成本、暴露框架开销 |
| P2 | `strategy_library/generated/codex_post_burst_quiet_reclaim.py` | 2024-01-02..2026-06-23 | 250 | vectorized | rank/aggregate/TopN |
| P3 | 同 P2 | 2021-01-04..2026-06-23 | 250 | vectorized | 长窗口 wall/RSS |
| P4 | 同 P2 | 2024-01-02..2026-06-23 | 250 | broker | broker/ledger/组合路径 |
| P5 | 同 P2 | 2024-01-02..2026-06-23 | 250 | vectorized + full artifacts | 绘图/报告端到端路径 |

P1-P5 使用同一固定 1,952 股票 manifest。P1-P4 关闭 artifact 写入，P5 在独立临时输出目录生成当前完整
报告和净值图；spec 必须固定 baseline 配置与候选 `ArtifactPolicy` 的语义映射。若某策略在 S0 迁移前本身
无法有效运行，必须在 S0 用另一个已跟踪、覆盖同类能力的策略替换，并把选择和 source hash 固化到 spec；
S1 开始后不得更换 case 来改善结果。

### 12.2 代码与环境身份

- baseline 和 candidate 位于两个独立 clean worktree；
- 报告记录 commit、tree hash，且 `git status --porcelain` 必须为空；
- 不允许以当前 dirty tree 直接建立正式 baseline；
- 若必须包含未提交的前置修改，先形成一个可复现 baseline commit，不能只记录 `dirty=true`；
- pre-panel-native 代码可从 `f56c006` 及其候选链恢复，但这些 commit 未跟踪旧 `data/panel_cache`
  文件。旧冻结 panel 需从外部归档恢复；若改用当前 panel，必须显式 freeze 新输入、建立 clean baseline
  并重跑 P0-P5，不能继承 2026-08-06 evidence。
- 两边使用同一个 Python executable、lockfile、环境变量白名单、只读数据文件和 benchmark spec；
- 记录 OS、CPU 型号、物理/逻辑核、内存、Python/pandas/NumPy/Numba/PyArrow 版本；
- 每次 run 使用新子进程，不共享 Python runtime cache；不主动清 OS page cache，但用配对顺序抵消影响；
- `PYTHONHASHSEED` 和所有项目随机种子固定，BLAS/Numba 线程数记录并保持一致。

### 12.3 采样和置信区间

每个 P1-P5 case：

1. baseline 和 candidate 各预热 3 次，不计时；
2. 采集 15 个配对样本，奇数 pair 顺序为 baseline/candidate，偶数 pair 为 candidate/baseline；
3. 每次记录 `panel_load`、`decision_build`、`engine_run`、`projection`、`artifact_write`、不含 reporting
   的 backtest kernel、完整 end-to-end、process CPU 和完整子进程树 peak RSS；
4. 对每对计算 `r_i = candidate / baseline`；
5. 对 `log(r_i)` 做 10,000 次 paired bootstrap，固定 seed `20260805`；
6. 报告 `exp(mean(log(r_i)))`、中位 ratio 和 percentile bootstrap 的单侧 95% 上界；
7. digest 计算和 JSON 写入在计时区间外执行。

计时边界不得因候选实现调整：`panel_load` 从数据源读取调用前到 sealed panel 完成；`decision_build` 从
策略 feature 前到 `SelectionBatch` 完成；`engine_run` 从 portfolio engine 进入到 `PortfolioResult` 完成；
backtest kernel 从 `panel_load` 前到 `engine_run` 后，包含两者及全部必要中间工作；完整 end-to-end 从应用
run 入口到所有请求的 artifact 关闭。不能把规范化、校验、预检、metrics 或结果计算移到相应计时边界外
来达标。

工具必须保存全部原始样本，不能只保存最佳值或删异常值。机器被抢占、进程退出、输入 hash 改变或金融
digest 不同会使整组 A/B 无效，不能当作慢样本丢弃。

### 12.4 性能通过线

正确性精确一致是先决条件。之后必须同时满足：

- P1-P4 的 `decision_build` ratio 几何均值单侧 95% 上界 `<= 0.80`；
- P1-P4 的不含 reporting backtest kernel ratio 几何均值单侧 95% 上界 `<= 0.85`；
- P2-P5 的 peak RSS ratio 几何均值单侧 95% 上界 `<= 0.90`；
- P5 的完整端到端 wall ratio 单侧 95% 上界 `<= 0.95`；
- 任一单 case 的 wall 或 RSS 中位 ratio 不得 `> 1.03`；
- `python tools/perf_smoke.py` 和 `python tools/hotpath_smoke.py` 仍使用现有基线并通过；
- 不得通过提高 baseline、放宽 tolerance、缩小 universe/window 或关闭真实功能达标。

若正确性已通过但性能未达标，回到 profile，优化占比最高的已测 kernel；不得恢复旧路径、添加 mode 或
把未达标结果描述为完成。

## 13. 失败语义

- 输入 hash、键唯一性、排序、dtype 或 panel index 不合法：build/freeze/formal validation/benchmark 前失败；
  普通 session 不做整文件 SHA-256，但 snapshot 控制面损坏仍 fail closed；
- 策略缺新 hook、返回旧 DataFrame、长度错误、mutation 或覆盖列：整轮失败；
- 外部数据重复键、PIT 违规或缺失超出声明：seal 前失败；
- market、signal、precheck、TopN 或 portfolio 任一不变量失败：整轮失败；
- 不允许捕获候选异常后重跑旧实现；
- 不允许从内存信号回退到历史 CSV/XLSX；
- 失败结果不得写成成功 artifact，不得发布部分 snapshot；
- 唯一生产恢复方式是回滚完整发布物或 Git commit。

## 14. 范围边界

本计划不包含：

- V2/V3 或外部 engine 插件；
- 新行情格式、Parquet 分区重建或数据库迁移；
- 单次回测内逐股/逐日/逐阶段多进程；
- 多区间语义、window 合并或跨 window 特征复用；
- fixed-rebalance 的目标权重、再平衡频率或金融语义；其共享行情传输仍纳入本计划；
- 修改策略业务阈值、选股公式、TopN 规则或交易语义；
- 为性能结果关闭校验、费用、预检、交易约束或报告所需的结果计算。

独立完整 run 的批量调度可以在本计划外使用受控进程数；每个 run 仍执行本文唯一单进程路径，且不能共享
可变策略、组合或缓存状态。

## 15. 停止规则与最终检查表

任一阶段出现金融 digest 差异，立即停止后续阶段并修复当前层。不得用下游结果“看起来相同”、浮点容差、
兼容分支或基线更新掩盖差异。

计划关闭前逐项确认：

- [ ] S0 旧 spec/panel 的完整正式输入仍需外部恢复或重新冻结；该项属于独立发布协议，不是本轮精简
  Web 产品收口条件；
- [x] 所有活动策略和 Web snapshot 已迁移到唯一合同；
- [x] panel seal 后没有 row-key merge；
- [x] 生产 import 图没有逐股 frame 字典路径；
- [x] 旧 runtime、hook、config 和 fallback 引用为零；
- [x] 两种 signal engine、fixed-rebalance 和 ArtifactPolicy 的候选财务不变量测试通过；
- [ ] 正式配对 wall/RSS 门槛全部通过；
- [x] 离线、perf、hotpath、TopN slice、canonical Web source 合同和完整 pytest 门禁通过；
- [x] 27 个 Web 策略 owner 的结果/缓存健康、迁移回归和精简性能不回退验证通过；
- [x] LLM 策略生产能力门禁通过，且仍由 full quality gate 和 release audit 强制执行；
- [x] 当前事实、使用、策略 API、模板、验证、benchmark 用法和索引文档已同步；
- [x] 本文状态改为 `DONE`；完整正式 15-pair A/B 继续作为独立发布协议维护。

本文是该重构的实施与关闭记录。任何需要兼容模式、逐股进程池或第二条 panel 路径的需求必须另立方案，
不能回填到本计划；完整正式 A/B 按独立发布协议执行。
