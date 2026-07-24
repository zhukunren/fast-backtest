# Engine V2 破坏性替换方案（详细清单）

**文档状态**: historical draft
**创建日期**: 2026-04-05  
**定位**: 面向高收益破坏性重构的目标方案  
**是否为当前生效计划**: 否。当前生效计划仍是 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md`

---

## 1. 文档目的

本文档回答两个问题：

1. 如果**接受破坏性重构**、接受接口和迁移成本，收益最高的方案是什么？
2. 为什么当前回测系统的很多边界即使继续瘦身，也只能改善表象，而不能从根上降低复杂度？

本文档不追求“兼容现有接口”，而是给出一个**统一订单驱动执行内核 + 统一账本模型 + 统一结果派生链**的替换方案。

---

## 2. 结论先行

收益最高的方案不是“把现有阶段流水线插件化”，而是：

**直接重建一套以 `orders / fills / positions / cash / equity / pnl` 为中心的统一回测内核，并把当前 `legacy / slot / broker` 三套执行语义全部并入一个 simulator/accounting 模型。**

这意味着：

- `curve / assess / single` 不再是三条核心执行链，而是同一结果的三种视图
- `legacy / slot / broker` 不再是三套组合内核，而是同一执行内核上的不同 policy
- `buy_signal_raw / sell_signal_raw` 不再是唯一策略契约，策略改为输出意图或目标仓位
- `netvalue/merge.py` 风格的“净值表拼接”不再是主事实来源，主事实来源改为 ledger
- `PortfolioRunResult` 风格的结果对象不再夹带历史 artifact 形状和兼容读法，而是只保留结构化事实

---

## 3. 为什么现有边界本身就不对

这里的“边界不对”，不是说当前拆分没有价值，而是说**当前切分轴线不是最终低复杂度系统该采用的轴线**。

### 3.1 `curve / assess / single` 是展示边界，不是执行边界

当前主链把运行模式直接放进主 orchestrator，导致 `backtest/portfolio_runner.py` 同时承担：

- 主回测入口
- 单票与组合分发
- assess 汇总分支
- 净值曲线分支
- plot 触发
- artifact 输出触发
- profiling 计时挂载

这类边界的问题是：

- “我要看什么结果”与“系统如何执行交易”被绑死
- 每新增一种结果视图，都容易影响主执行链
- 单票和组合共享的执行语义无法自然复用

**正确边界**应是：

- 执行内核只负责生成事实：订单、成交、持仓、账本
- `curve` / `assess` / `single` 全部降级为 reporter / analytics view

### 3.2 `legacy / slot / broker` 是历史实现边界，不是领域边界

当前 `portfolio.engine=legacy|slot|broker` 其实是在表达三种历史实现路径，而不是三种本质不同的金融领域对象。

问题在于：

- `legacy`、`slot`、`broker` 都在尝试回答同一个问题：如何从候选信号推导持仓和收益
- 但它们在不同文件里维护不同的账户语义和现金语义
- 导致 `allocator.py`、`broker/runner.py`、`netvalue/merge.py` 之间同时存在“相似但不相同”的资金与交易解释

**正确边界**应是：

- 一个统一的 portfolio construction 层，负责把意图变成目标仓位或订单
- 一个统一的 execution simulator，负责成交
- 一个统一的 accounting engine，负责账本更新
- `legacy`、`slot`、`broker` 只保留为 migration label 或少量 policy 变体

### 3.3 当前“signal -> allocation -> net value”主轴对研究友好，但不是终局交易内核

现有主链非常适合 long-only 研究型回测：

```text
single/batch signal
-> TopN merge
-> allocation
-> net value merge
```

但这个主轴有一个根本问题：它把“买卖信号”和“资产/账户事实”混成了同一层级。

后果是：

- 一旦进入 short/margin/futures/options，就很难继续靠“净值表拼接”表达真实经济过程
- 成交、部分成交、借券、保证金、逐日盯市，都无法自然落在现有边界里
- 评估层和执行层不得不互相补丁式读取中间 DataFrame

**正确边界**应是：

```text
intent
-> portfolio construction
-> orders
-> fills
-> accounting ledger
-> analytics
```

### 3.4 `buy/sell` 布尔交易语义太窄

当前状态机和执行语义围绕：

- `buy_trade`
- `sell_trade`
- `direction`

这对于 A 股日频 long-only 足够，但它不是终局语义。它的问题不是“写得不够优雅”，而是：

- 天然偏向单资产 long-only
- 很难表达 target weight / rebalance / hedge leg
- 很难表达 `short_sell / buy_to_cover`
- 很难表达订单生命周期与成交失败原因

**正确边界**应是：

- 策略输出 `SignalIntent` 或 `TargetIntent`
- 执行层输出 `Order` / `Fill`
- 账本层输出 `PositionLot` / `DailyLedgerSnapshot`

### 3.5 `results.py` 现在冻结的是“消费侧友好形状”，不是“核心事实模型”

当前 `backtest/results.py` 的进步很大，但它解决的是：

- app/web/ai 不要乱摸裸字段
- artifacts 访问器统一
- 结果对象显式化

这仍然是**消费边界优化**，不是**领域事实统一**。

问题是：

- `PortfolioArtifacts` 仍然围绕 `merged_df / signals / topn_segments / stage`
- 这些对象更接近“报表中间结果”，不是交易事实
- 一旦主内核从 long-only research pipeline 切到 account simulator，`artifacts` 仍会显得别扭

**正确边界**应是：

- 核心结果先保存事实：orders、fills、order_events、rejections、ledger、positions_end
- diagnostics / DataFrame / CSV / UI payload 全部从事实派生

这条边界在 `projects/engine_v2/` 独立子项目里已经有了最小落地证明：`RunResult` 现显式携带 `orders / fills / events / rejections / ledger / positions_end`，而 `execution_replay`、modify acknowledgment、forced-closeout 解释字段都只是这些事实的派生视图。

### 3.6 app/backtest/web/export 的边界仍然是在为核心缺少稳定领域事实擦屁股

当前 app/web/ai 侧已经做了不少边界收口，但这些收口主要在“避免重复读取和回退逻辑”。

问题仍在：

- 会话层需要理解旧 run mode
- Web 导出要理解 artifacts 有无
- summary/diagnostics 仍在消费“组合产物对象”

根因不是这些 service 拆得不够细，而是**核心结果不是 ledger-first 的稳定事实结构**。

### 3.7 IO 策略、性能开关、输出副作用泄漏进了核心执行模型

例如：

- `FAST_PIPELINE`
- artifact writer
- stage outputs
- run_mode 决定执行分支

这些在当前状态下已比以前收口很多，但仍说明：

- 计算核心和输出策略没有完全正交
- 系统需要知道“是否落盘”才能决定某些代码路径

**正确边界**应是：

- 核心计算无副作用
- 导出、缓存、目录、Web payload、图表都属于 adapter

---

## 4. 错误边界与正确边界对照表

| 当前边界 | 为什么不对 | 正确边界 |
|---|---|---|
| `curve / assess / single` | 按展示结果切主链 | 按事实生成与事实派生切分 |
| `legacy / slot / broker` | 按历史实现方式分核心内核 | 统一 simulator/accounting，模式退化为 policy |
| `buy/sell/direction` | 过于贴近 long-only 单资产 | intent -> order -> fill -> ledger |
| `signal -> allocation -> netvalue` | 对研究友好，但不是真实交易事实链 | portfolio construction -> execution -> accounting |
| `PortfolioArtifacts` | 偏向导出/消费形状 | `RunResult` 保存领域事实 |
| `run_mode` 驱动主逻辑 | 视图影响执行 | reporter/view 独立 |
| `FAST_PIPELINE` 影响主链行为 | IO 与计算未完全分离 | 核心无副作用，adapter 决定是否导出 |

---

## 5. Engine V2 目标边界

Engine V2 的切分轴线如下：

```text
strategy
-> portfolio
-> execution
-> accounting
-> analytics
-> adapters
```

### 5.1 strategy

负责生成投资意图，不负责成交、不负责资金、不负责净值。

### 5.2 portfolio

负责：

- 候选排序
- TopN 截断
- 权重计算
- 风险覆盖
- 暴露约束
- 生成目标仓位或订单请求

### 5.3 execution

负责：

- 订单生成
- 可成交性判断
- 滑点
- 手续费
- 税费
- 部分成交
- 成交失败原因

### 5.4 accounting

负责：

- 持仓 lot 更新
- 现金变化
- 已实现/未实现盈亏
- 逐日权益
- 敞口
- 保证金/借券成本（后续扩展）

### 5.5 analytics

负责：

- curve view
- assess view
- single symbol view
- diagnostics
- trade summary
- benchmark compare

### 5.6 adapters

负责：

- CLI
- Web
- AI
- MySQL/CSV 读取
- 导出
- 文档展示

---

## 6. Engine V2 目录规划

建议直接新建 `engine_v2/`，而不是继续在 `backtest/` 旧目录里深改。

```text
engine_v2/
  api/
    __init__.py
    models.py
    runner.py
    errors.py

  domain/
    __init__.py
    enums.py
    instruments.py
    intents.py
    orders.py
    fills.py
    positions.py
    ledger.py
    snapshots.py

  data/
    __init__.py
    bundle.py
    calendar.py
    price_panel.py
    providers.py
    benchmark.py
    universe.py
    corporate_actions.py

  strategy/
    __init__.py
    protocol.py
    legacy_signal_adapter.py
    target_adapter.py

  portfolio/
    __init__.py
    context.py
    normalizer.py
    rankers.py
    sizers.py
    constraints.py
    overlays.py
    rebalance.py
    order_builder.py

  execution/
    __init__.py
    simulator.py
    tradability.py
    fill_model.py
    slippage.py
    fees.py
    taxes.py
    borrow.py
    margin.py
    rejections.py

  accounting/
    __init__.py
    book.py
    lot_matcher.py
    valuation.py
    pnl.py
    snapshots.py

  analytics/
    __init__.py
    curve.py
    assess.py
    trade_log.py
    diagnostics.py
    attribution.py
    reporters.py

  adapters/
    __init__.py
    app.py
    cli.py
    web.py
    ai.py
    mysql.py
    csv_export.py
    plotting.py
```

---

## 7. 当前文件到 V2 的详细替换清单

这一节不是“可以顺手迁移”的建议，而是**明确说明哪些旧边界应该被替换掉**。

### 7.1 app 层

| 当前文件 | 当前职责 | 问题 | V2 去向 |
|---|---|---|---|
| `app/backtest_session_service.py` | 会话 orchestrator + 调主 runner + 状态写入 | 仍需理解旧 run mode/result 结构 | 只保留为 adapter；内部改为构造 `EngineRequest` 并调用 `engine_v2.api.runner.run_backtest_v2()` |
| `app/runtime_bootstrap_service.py` | 配置加载、策略解析、执行策略装配 | 与旧 backtest context 强耦合 | 继续保留，但输出改为 `EngineRequest` 所需对象 |
| `app/run_summary_service.py` | 输出摘要 | 不应依赖旧 artifacts 形状 | 改为消费 `RunResult` + analytics views |
| `app/diagnostics_service.py` | 诊断 orchestrator | 诊断仍受旧结果结构限制 | 改为消费 `ledger/fills/orders` 派生诊断 |

### 7.2 backtest 主编排

| 当前文件 | 当前职责 | 问题 | V2 去向 |
|---|---|---|---|
| `backtest/portfolio_runner.py` | 主 orchestrator | 同时承载 mode 分支、artifact、plot、timing、empty handling | 整体退役；职责拆入 `engine_v2.api.runner`、`analytics.reporters`、`adapters.plotting` |
| `backtest/context.py` | BacktestContext | 仍围绕旧主链参数组织 | 改为 `RunSpec` / `EngineRequest` / `PortfolioContext` / `ExecutionContext` |
| `backtest/results.py` | 嵌套结果对象 | 核心结果仍偏 artifact/report | 改为 `RunResult` 事实对象 |

### 7.3 单票/批量信号链

| 当前文件 | 当前职责 | 问题 | V2 去向 |
|---|---|---|---|
| `backtest/engine_one_stock.py` | 单票 orchestration | 单票执行与组合执行分成两条世界线 | 单票视图从统一 `RunResult` 派生，不再保留独立主链 |
| `backtest/engine_one_stock_data.py` | 读数据、窗口、预热检查 | 数据读取与旧 signal payload 输出耦合 | 分拆到 `engine_v2.data.*` |
| `backtest/engine_one_stock_signals.py` | trade_function 输出规整 + 状态机 | buy/sell 语义过窄 | `engine_v2.strategy.legacy_signal_adapter` 作为迁移桥接，终局由 intent 协议取代 |
| `backtest/engine_batch.py` | 批量 orchestration | batch 入口与 portfolio 主链存在重复职责 | 迁移到 `engine_v2.api.runner` 内部统一调度 |
| `backtest/engine_batch_worker.py` | worker/preload/shared cache | 与旧 batch 流程强绑定 | 视性能需要保留为 adapter/helper，但不再定义领域语义 |
| `backtest/engine_batch_support.py` | universe/backend helper | 可保留部分工具职责 | 分拆到 `engine_v2.data.universe` 或 adapter |

### 7.4 signal / allocation / broker / netvalue

| 当前文件 | 当前职责 | 问题 | V2 去向 |
|---|---|---|---|
| `backtest/signal/processor.py` | 信号汇总、TopN、择时过滤、预检 | 既是信号层，又包含组合构建前置规则 | 拆分到 `strategy intent normalizer` + `portfolio rank/filter` + `execution tradability` |
| `backtest/allocation/allocator.py` | slot/legacy 分配与交易段构建 | 同时承担调仓策略、约束、价格检查、交易段写回 | 拆到 `portfolio.sizers/constraints/rebalance/order_builder` |
| `backtest/allocation/reentry_policy.py` | 再入策略 | 当前是 slot 语义的一部分 | 变为 rebalance policy 或持仓重建 policy |
| `backtest/portfolio_signals.py` | allocator/broker 共用信号预处理 | 说明边界已穿透 | 拆回 `portfolio.normalizer` |
| `backtest/broker/runner.py` | broker 主执行循环 | 这是最接近 V2 的部分，但仍与旧结果/配置耦合 | 演进为 `execution.simulator` |
| `backtest/broker/plan.py` | 交易计划与数据准备 | 计划与执行混杂 | 拆到 `portfolio.order_builder` + `execution.tradability` |
| `backtest/netvalue/merge.py` | 净值合并 | 以净值表为核心而非账本为核心 | 整体退役；改为 `accounting.book + analytics.curve` |
| `backtest/netvalue/positions.py` | 持仓收益计算 | 可保留部分估值逻辑 | 下沉到 `accounting.valuation` |

### 7.5 evaluation / diagnostics / outputs

| 当前文件 | 当前职责 | 问题 | V2 去向 |
|---|---|---|---|
| `backtest/evaluation/assess.py` | assess 汇总 | assess 绑定旧 stage 结果 | 改为 `analytics.assess` |
| `backtest/evaluation/topn_signal_segments.py` | TopN 信号交易段分析 | 建立在旧交易段抽取语义上 | 改为 ledger/fills 派生分析 |
| `backtest/evaluation/trade_segment_summary.py` | 交易段汇总 | 应从成交和 lot 事实派生 | 改为 `analytics.trade_log` |
| `backtest/artifact_outputs.py` | run artifact 写盘 | 核心与导出仍有牵连 | 改为 `adapters.csv_export` |
| `backtest/stage_outputs.py` | stage 文件写盘 | stage 视角不是终局事实边界 | 改为 adapter-only |

### 7.6 core

| 当前文件 | 当前职责 | 问题 | V2 去向 |
|---|---|---|---|
| `core/trade_state_machine.py` | long-only 状态机 | 交易语义过窄 | 退到 legacy strategy adapter；V2 核心不以它为中心 |
| `backtest/execution_semantics.py` | trade flag 解析 | 为旧交易语义服务 | 迁移期保留，终局淡化 |
| `core/returns_calculator.py` | 收益率计算 | 部分逻辑仍是净值后处理导向 | 改为 `analytics.curve` 的 helper |
| `core/runtime_cache.py` / `core/price_cache.py` | 缓存 | 可保留为性能层 | 仅保留为 data adapter，不进入领域建模 |

### 7.7 Web / AI / tools

| 当前文件 | 当前职责 | 问题 | V2 去向 |
|---|---|---|---|
| `web/execution.py` | Web 执行 helper | 仍需理解旧结果对象 | 改为 adapter 消费 `RunResult` |
| `web/exporter.py` | 导出 | 依赖旧 artifacts | 改为 `adapters.csv_export` 的 Web 包装 |
| `ai/backtest_executor.py` | AI 回测入口 | 仍依赖旧 summary/artifacts 结构 | 改为 adapter 消费统一 analytics view |
| `tools/check_topn_slice.py` | TopN 切片验证 | 短期保留 | 迁移后应新增 `orders/fills/ledger` 基线校验工具 |
| `tools/perf_smoke.py` | 性能 smoke | 短期保留 | 增加 V2 专用 baseline |

---

## 8. Engine V2 核心契约

### 8.1 运行输入

```python
@dataclass(frozen=True)
class RunSpec:
    start_date: str
    end_date: str
    universe: tuple[str, ...]
    benchmark: str | None
    frequency: str
    execution_timing: str
    initial_cash: float
```

```python
@dataclass(frozen=True)
class EngineRequest:
    run_spec: RunSpec
    strategy: Strategy
    market_data: MarketDataBundle
    portfolio_policy: PortfolioPolicy
    execution_policy: ExecutionPolicy
    accounting_policy: AccountingPolicy
    analytics_policy: AnalyticsPolicy
```

### 8.2 策略意图

#### 候选信号

```python
@dataclass(frozen=True)
class SignalIntent:
    trade_date: str
    symbol: str
    side: str
    score: float
    strength: float | None
    metadata: Mapping[str, Any]
```

#### 目标仓位

```python
@dataclass(frozen=True)
class TargetIntent:
    trade_date: str
    symbol: str
    target_weight: float
    metadata: Mapping[str, Any]
```

### 8.3 执行事实

```python
@dataclass(frozen=True)
class Order:
    order_id: str
    trade_date: str
    symbol: str
    side: str
    quantity: float
    order_type: str
    tif: str
    reason: str
```

```python
@dataclass(frozen=True)
class Fill:
    fill_id: str
    order_id: str
    trade_date: str
    symbol: str
    side: str
    quantity: float
    price: float
    gross_amount: float
    fees: float
    slippage: float
    taxes: float
```

### 8.4 账本事实

```python
@dataclass(frozen=True)
class PositionLot:
    symbol: str
    side: str
    open_date: str
    quantity: float
    cost_basis: float
```

```python
@dataclass(frozen=True)
class DailyLedgerSnapshot:
    trade_date: str
    cash: float
    market_value_long: float
    market_value_short: float
    gross_exposure: float
    net_exposure: float
    realized_pnl: float
    unrealized_pnl: float
    equity: float
```

### 8.5 统一结果对象

```python
@dataclass(frozen=True)
class RunResult:
    run_id: str
    request: EngineRequest
    orders: tuple[Order, ...]
    fills: tuple[Fill, ...]
    events: tuple[OrderEvent, ...]
    ledger: tuple[DailyLedgerSnapshot, ...]
    positions_end: tuple[PositionLot, ...]
    rejections: tuple[OrderRejection, ...]
    diagnostics: Mapping[str, Any]
```

---

## 9. 分阶段实施规划（详细）

下面的规划假设：

- 接受破坏性重构
- 接受先并行开发 `engine_v2/`
- 接受最终删掉旧主链而不是无限兼容

建议周期：**8-12 周**

### Phase 0 - 冻结 V1 基线（3-5 天）

**目标**

- 把当前系统从“正在被不断整理的主线”冻结成 V1 baseline
- 明确哪些结果是迁移期间必须对齐的

**清单**

- [ ] 固化 long-only 日频股票场景的核心回归样例
- [ ] 固化 offline smoke 基线
- [ ] 固化 `check_topn_slice.py --date 2025-05-16 --top 10`
- [ ] 固化 perf smoke baseline
- [ ] 补一份 V1 领域语义说明：资金、持仓、交易成本、停牌/涨跌停规则
- [ ] 明确 V1 中哪些结果是“近似语义”而不是严格金融语义

**产出**

- `tests/baselines/*` 更新或补齐
- `docs/architecture/CURRENT_ARCHITECTURE.md` 引用的 V1 基线说明
- 一份 V1 行为冻结清单

**退出标准**

- 任意人可稳定复现实验基线

### Phase 1 - 搭建 V2 契约骨架（4-6 天）

**目标**

- 在不碰旧主链的前提下，搭建 `engine_v2/` 空骨架和领域对象

**清单**

- [ ] 创建 `engine_v2/api`
- [ ] 创建 `engine_v2/domain`
- [ ] 创建 `engine_v2/data`
- [ ] 创建 `engine_v2/strategy`
- [ ] 创建 `engine_v2/portfolio`
- [ ] 创建 `engine_v2/execution`
- [ ] 创建 `engine_v2/accounting`
- [ ] 创建 `engine_v2/analytics`
- [ ] 定义 `RunSpec` / `EngineRequest` / `RunResult`
- [ ] 定义 `SignalIntent` / `TargetIntent`
- [ ] 定义 `Order` / `Fill` / `PositionLot` / `DailyLedgerSnapshot`

**产出**

- `engine_v2/` 目录与 dataclass/Protocol 契约
- 契约测试文件

**退出标准**

- 能在测试中构造最小 `EngineRequest` 与空 `RunResult`

### Phase 2 - data layer 与 legacy strategy adapter（5-7 天）

**目标**

- 打通 V2 读取日频行情与 legacy 策略桥接

**清单**

- [ ] 从当前 `data/` 与 `backtest/engine_one_stock_data.py` 提炼只读 provider
- [ ] 封装 `MarketDataBundle`
- [ ] 抽出 trading calendar provider
- [ ] 实现 `legacy_signal_adapter`，把旧 `trade_function(df)` 输出转为 `SignalIntent`
- [ ] 明确 legacy adapter 只服务迁移，不是终局核心协议
- [ ] 保证 adapter 内完成旧 `buy/sell/direction` 到意图的转换

**产出**

- `engine_v2.data.*`
- `engine_v2.strategy.legacy_signal_adapter`

**退出标准**

- 对一个现有策略模块，可得到规范化 intent 流

### Phase 3 - portfolio construction（7-10 天）

**目标**

- 将 TopN、等权、候选过滤、行业/持仓上限约束转入统一 portfolio 层

**清单**

- [ ] 实现 `IntentNormalizer`
- [ ] 实现 `TopNRankPolicy`
- [ ] 实现 `EqualWeightSizingPolicy`
- [ ] 实现 `MaxPositionsConstraint`
- [ ] 实现 `MaxSingleWeightConstraint`
- [ ] 实现 `TradabilityPrecheckConstraint`
- [ ] 实现 target 到 order request 的 builder
- [ ] 把现有 `signal/processor.py` 和 `allocation/allocator.py` 中与 portfolio 构建相关的逻辑拆出映射表

**产出**

- `portfolio.normalizer`
- `portfolio.rankers`
- `portfolio.sizers`
- `portfolio.constraints`
- `portfolio.order_builder`

**退出标准**

- long-only TopN 等权场景可稳定生成 order requests

### Phase 4 - execution simulator（8-12 天）

**目标**

- 构建唯一执行内核

**清单**

- [ ] 实现 `ExecutionSimulator`
- [ ] 支持 next-open / close
- [ ] 支持停牌/无量/涨跌停拒单
- [ ] 支持手续费/印花税/滑点
- [ ] 支持 lot size
- [ ] 支持 reject reason
- [ ] 支持 partial fill skeleton（第一阶段可先全成/全拒）
- [ ] 输出 `Order` / `Fill`

**产出**

- `execution.simulator`
- `execution.tradability`
- `execution.slippage`
- `execution.fees`
- `execution.taxes`

**退出标准**

- 对给定 order requests 和行情切片，能稳定生成 fills/rejects

### Phase 5 - accounting engine（7-10 天）

**目标**

- 从 fills 推导统一账本

**清单**

- [ ] 实现持仓 lot 模型
- [ ] 实现现金变化
- [ ] 实现 realized pnl
- [ ] 实现 unrealized pnl
- [ ] 实现逐日 mark-to-market
- [ ] 实现 `DailyLedgerSnapshot`
- [ ] 支持 long-only 完整闭环
- [ ] 预留 short / margin 字段，但第一阶段可不启用

**产出**

- `accounting.book`
- `accounting.lot_matcher`
- `accounting.valuation`
- `accounting.pnl`

**退出标准**

- `fills -> ledger` 可以稳定跑通

### Phase 6 - analytics/reporters（5-8 天）

**目标**

- 让 `curve / assess / single` 从核心执行链退出

**清单**

- [ ] 用 ledger 构建权益曲线
- [ ] 用 fills/lots 构建交易汇总
- [ ] 构建 assess summary
- [ ] 构建 single symbol view
- [ ] 构建 diagnostics payload
- [ ] 提供 DataFrame reporter

**产出**

- `analytics.curve`
- `analytics.assess`
- `analytics.trade_log`
- `analytics.reporters`

**退出标准**

- 不依赖旧 `run_mode` 主分支即可导出三类视图

### Phase 7 - V1/V2 对照与差异解释（5-8 天）

**目标**

- 明确哪些差异是 bug，哪些差异是语义升级

**清单**

- [ ] 对齐 offline smoke
- [ ] 对齐固定 TopN 切片
- [ ] 对齐一组 curated regression 用例
- [ ] 记录 V1/V2 的差异原因
- [ ] 区分“必须对齐”和“允许升级”

**产出**

- 差异对照表
- V2 基线说明文档

**退出标准**

- 核心 long-only 场景差异已被解释

### Phase 8 - adapter 接入 app/web/ai（5-8 天）

**目标**

- 让 app/web/ai 都消费 `RunResult`

**清单**

- [ ] `app` 接入 `run_backtest_v2()`
- [ ] Web 批跑/单次执行改为消费 V2 reporters
- [ ] AI executor 改为消费 V2 reporters
- [ ] CSV/plot/export 从 adapter 层派生
- [ ] 保留一段并行切换开关期

**产出**

- `adapters.app`
- `adapters.web`
- `adapters.ai`
- `adapters.csv_export`

**退出标准**

- CLI/Web/AI 至少一条主链已可走 V2

### Phase 9 - 切换与删除旧主链（4-7 天）

**目标**

- 清理“双内核并存”的长期维护成本

**清单**

- [ ] 宣布 V2 为默认引擎
- [ ] 删除 `curve / assess / single` 对主链执行分支的主导地位
- [ ] 删除 `legacy / slot / broker` 的核心并行实现
- [ ] 删除旧 artifacts 主依赖
- [ ] 将旧 `backtest/*` 标记为 legacy 或迁出
- [ ] 更新文档和测试入口

**产出**

- 主入口切换
- 清理 PR 清单

**退出标准**

- 仓库中只剩一个核心执行内核

---

## 10. 里程碑与决策闸门

### Gate A - 能否继续？

位于 Phase 2 结束后。

判定问题：

- legacy adapter 能否稳定把现有策略转成 intent？
- 是否已经证明 V2 契约能承载当前 long-only 主场景？

若答案是否，则终止大重构，回到增量瘦身路线。

### Gate B - 值不值得切换？

位于 Phase 5 结束后。

判定问题：

- execution + accounting 是否已经形成完整闭环？
- 是否已经不再需要 `netvalue/merge.py` 风格主事实链？

若答案是否，则不继续接 Web/AI。

### Gate C - 能否删旧主链？

位于 Phase 8 结束后。

判定问题：

- app/web/ai 是否已经全部消费 `RunResult`
- 是否还有关键功能依赖旧 artifacts

若答案是，则进入最终切换。

---

## 11. 测试与验证规划

### 11.1 必跑回归

迁移过程中，以下命令应继续保留：

```powershell
python tests/test_offline_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
python -m pytest tests/test_documentation_contracts.py -q
```

### 11.2 V2 专属新基线

需要新增：

- `orders` 基线
- `fills` 基线
- `ledger` 基线
- `curve view` 基线
- `assess view` 基线

### 11.3 差异分类

每一处 V1/V2 差异必须归类为：

- `bug_in_v2`
- `bug_in_v1_exposed`
- `acceptable_semantic_upgrade`
- `known_gap_not_yet_implemented`

---

## 12. 配置重构规划

当前配置的部分问题在于它表达的是旧执行模式，而不是新引擎请求。

### 12.1 应保留的配置

- 日期范围
- 股票池/标的范围
- 执行时机
- 交易成本
- 风险约束
- 数据源

### 12.2 应删除或降级的配置

- `portfolio.engine=legacy|slot|broker`
- 以 artifacts 为导向的细碎开关
- 把 run mode 当作核心执行语义的配置

### 12.3 V2 建议配置结构

```ini
[run]
start_date = 2024-01-01
end_date = 2025-12-31
frequency = daily

[strategy]
module = strategy_library.builtin.xxx
interface = legacy_signal

[portfolio]
rank_policy = topn
top_n = 10
size_policy = equal_weight
max_positions = 10
max_single_weight = 0.1

[execution]
timing = next_open
lot_size = 100

[cost]
commission_rate = 0.0003
stamp_duty_rate = 0.0005
slippage_bps = 5

[data]
price_provider = local_csv
calendar_provider = local
```

---

## 13. 文档与沟通规划

如果启动此方案，至少需要同步新增/更新：

- `docs/architecture/CURRENT_ARCHITECTURE.md`
- `docs/architecture/README.md`
- `docs/README.md`
- `docs/handbook.md`
- `README.md`（若主入口切换）
- `docs/validation/pydantic.md`（若 V2 契约和验证边界落地）

---

## 14. 风险清单

### 高风险

- 重构周期长
- 双内核并存期间认知负担上升
- V1/V2 差异解释成本高
- Web/AI 侧切换晚了会形成第二波迁移成本

### 中风险

- 过早设计 futures/options，导致第一阶段失控
- 过早追求 plugin ecosystem，推迟统一内核落地
- 对 long-only 历史近似语义解释不清

### 低风险

- 文档索引同步
- 增量 reporter 适配

---

## 15. 明确不建议做的事情

为了避免“花了大成本却没有真正换底座”，以下做法不建议采用：

- 不建议先做一套大而全的 plugin manager
- 不建议继续围绕 `portfolio_runner.py` 做 facade 式拆分
- 不建议同时保留 `legacy / slot / broker` 三套长期并存
- 不建议把 V2 继续建模成 `MarketData -> SignalData -> AllocationData -> ExecutionData -> EvaluationData` 的阶段容器系统
- 不建议先追求第三方插件生态，再去统一执行与账本语义

---

## 16. 最终建议

如果目标是：

- 长期降低复杂度
- 原生支持多空/对冲/保证金/多资产
- 让 Web/AI/CLI 共享一套稳定核心结果
- 让后续新增功能的边际成本持续下降

那么应该选择：

**统一 simulator + accounting 的 Engine V2 替换方案**

而不是继续把现有 V1 流水线做成“更可插拔的旧架构”。

---

## 17. 与当前文档的关系

- `projects/engine_v2/docs/PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md`：描述的是“阶段插件化”的思路
- 本文档：描述的是“统一执行与账本内核”的替换思路

二者只能二选一作为长期主线。  
如果追求最高长期收益，应优先选择本文档方案。
