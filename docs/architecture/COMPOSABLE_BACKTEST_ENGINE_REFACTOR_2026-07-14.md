# V1 装配式回测核心重构立项书

**状态**: D4 Attempt 3 failed closed; D5 release cutover not started

**立项日期**: 2026-07-14

**最近修订日期**: 2026-07-17

**当前阶段**: S0-D3 completed，D4 in progress；D5 not started

**切换性质**: breaking cutover

**兼容策略**: 主线不保留旧运行时或旧结果兼容层

> 本文保留完整立项约束和 D4/D5 验收定义。Decision、五个 preset、schema-v2 `RunResult`
> 及全消费者破坏式迁移已经落地；当前运行事实以 `docs/architecture/CURRENT_ARCHITECTURE.md`
> 为准。后端及 Web cache READY/current generation writer/reader 已启用，14 个真实策略 cache
> 已全量重建，release 隔离的完整旧 release rollback drill 也已有验证。D4 正式五引擎 32 对
> Attempt 3 已运行，但 wall/decision CI 仍有 `inconclusive`，报告为 `status=failed`；D4 仍在
> 进行中，D5 尚未开始。

## 1. 立项结论

主项目 V1 回测链改造为静态装配式架构：

```text
运行请求
-> mode / engine 能力预检
-> 决策生成
-> 回测核心 preset
-> EngineResult
-> 标准 RunResult
-> 报表 / Web / integration 消费
```

本项目最终采用一次性破坏式启用，不在默认分支长期建设兼容层：

- 不保留旧 `PortfolioRunResult` / `PortfolioArtifacts` / `PortfolioStageResult`。
- 不保留旧 accessor、facade、容器 shim 或 deprecated alias。
- 不双写旧版和新版 artifact。
- 不增加 `USE_OLD_ENGINE`、`RESULT_V1_COMPAT` 一类运行时回退开关。
- 不让主项目同时维护新旧两套 orchestrator。
- 默认分支回滚通过完整旧 release 完成，不通过主干内的双栈代码完成。

实现期间允许在专用 feature branch / worktree 中使用临时差分 adapter、characterization reader
或测试桥，同时运行旧、新路径并比较结果。临时桥不得发布、不得进入默认分支，且必须在 D4
正式候选验收前删除。合入主线时必须同时完成生产调用链、所有消费者、测试、文档和缓存
schema 的切换。

这里的“原子”指发布候选及其 artifact generation 对消费者不可见地整体切换，不要求把所有
开发工作压缩为一个不可评审的提交。feature branch 可以使用分阶段、可审查提交。

## 2. 背景与问题

当前 V1 已具备结构化结果和局部阶段对象，但 engine 语义仍泄漏到多个层次：

- `PortfolioStageRunner` 只在 broker 和 vectorized 两条路径间分支。
- `legacy`、`slot`、`slot_broker` 的差异继续存在于 allocation、netvalue、assess 和 reporting。
- `slot_broker` 的 orders、fills、risk orders、risk fills 通过 DataFrame `attrs` 隐式传递。
- `fixed_rebalance` 不需要策略，却在 session 层构造伪 Strategy 和伪 StrategySpec。
- `run_mode` 与 `portfolio.engine` 没有形成清晰的正交模型。
- 结果对象由 app、Web、integration、diagnostics 和工具广泛消费，当前结构容易继续累积可选字段和 engine 名称判断。
- 同一策略比较多个 engine 时会重复执行昂贵的逐股策略和信号生成阶段。
- 旧结果类型直接影响约 19-23 个生产/运维文件和 22 个测试文件；领域 DataFrame `attrs`
  至少存在 10 个通道并跨越 14 个生产文件，切换不是普通 DTO 重命名。
- 当前基线仍有待处置的交易语义与账本缺陷。未经过 S0 分类的旧输出不得直接成为黄金基线，
  否则可能把错误行为冻结进新合同。

当前维护性和复杂度审计均无阈值例外，因此本项目不是为消除单个超长文件或高复杂度函数立项，而是清理跨模块职责和数据合同债务。

## 3. 目标

### 3.1 必须达成

1. 策略模块只定义策略特征、原始信号、排序和策略元数据。
2. 框架统一生成标准决策输入。
3. 五个 engine 名称映射到明确、静态的 preset。
4. engine 只消费显式请求，只返回显式结构化结果。
5. app、Web、integration、reporting 只消费新的标准 `RunResult`。
6. engine 名称只在配置校验、静态 composition root 和元数据中出现。
7. 删除用于领域数据传递的 DataFrame `attrs`。
8. 以 S0 冻结后的可信基线保持同 engine 的交易语义和结果内容；已批准修正必须进入 deviation ledger。
9. 单次回测性能不得出现可确认退化。
10. 为后续“一次信号生成，多 engine 串行 A/B”提供稳定边界。
11. engine 配置形成显式、强类型且可审计的闭包，不允许完整 `AppConfig` 或隐式全局配置回流。
12. `EngineResult` 显式提供权益、执行 artifacts、评估源、诊断和耗时；消费者不得从 cfg 猜能力。
13. 多文件 artifact 以 generation 为单位原子发布，读者不得观察到混合 schema 代际。

### 3.2 非目标

- 不推广或接入 `projects/engine_v2/`、`projects/engine_v3/`。
- 不建立运行时插件发现、entry point、插件生命周期或通用 manager。
- 不要求 `legacy`、`slot`、`slot_broker`、`broker`、`fixed_rebalance` 数值一致。
- 不借架构重构顺便引入未经登记的涨跌停、T+1、成交时点、手续费、风控或资金语义变化。
- S0 已确认的正确性缺陷不属于“顺便改语义”；必须先修复再冻结，或登记为有期限的 deviation。
- 不重写策略指标计算和 panel fast path。
- 不把 `src/jshs/` 公共轻量包并入 V1 runtime。
- 不为读取旧 Web cache 或旧 artifact schema 增加 fallback。

## 4. 已实现方向与合同

AD-01 至 AD-09 的代码边界已经落地；最终字段以 `backtest/decisions/`、`backtest/engines/`
和 `backtest/result/` 的类型为准，本节草案保留设计历史。实现使用判别式 execution artifact 与
`SegmentAssessmentSource | LedgerAssessmentSource` 表达评估来源。AD-10 的正式性能、RSS、
长窗口和 artifact generation 预算仍由 D4 验收。

### AD-01：无兼容、原子切换

旧运行结果类型和旧 artifact schema 在最终候选中删除。所有仓库内消费者必须在同一发布候选中
迁移。旧版本数据通过旧 release 读取，新版本不承担旧数据解释责任。

feature branch 内允许使用明确标记、带删除期限且只服务差分测试的桥接代码。D4 正式验收开始时，
活动源码对临时桥、旧 reader 和旧 orchestrator 的引用必须为零。

### AD-02：静态装配，不做插件平台

支持的 engine 集合在源码中静态声明。composition root 可以使用显式 `match` 或静态 factory 表，但不得动态扫描模块、加载第三方插件或维护插件注册生命周期。

一次运行只解析一次 engine preset。逐股、逐日、逐行热循环中不得查询 catalog 或进行动态 engine 分派。

### AD-03：五个公开 preset，共享底层原语

五个 engine 是稳定的领域标识，不代表复制五套实现：

```text
legacy
= SignalDecision + ExecutionAwareAllocator + ReturnAccounting

slot
= SignalDecision + ExecutionAwareAllocator + SlotCashAccounting

slot_broker
= SignalDecision + ExecutionAwareAllocator + SlotCashAccounting + LedgerProjection

broker
= SignalDecision + BrokerPortfolioCore

fixed_rebalance
= TargetWeightDecision + RebalancePlanner + SimpleBrokerCore
```

共享模块可以包括交易日历、行情视图、成交价格规则、费用模型、风险规则和确定性排序工具。engine 实现之间不得互相 import，也不得通过修改 `cfg.portfolio.engine` 驱动共享函数内部的隐式分支。

`ExecutionAwareAllocator` 不拥有策略排名或第二次 TopN。它只能在 Decision 提供的稳定有序池中，
因停牌、涨跌停、缺行情、资金、持仓上限或分散约束执行确定性候补。候补必须保留原始全局 rank、
`source=primary|candidate` 和拒绝原因。`slot_broker` 的 ledger 当前属于从槽位现金模拟投影出的
`projected` ledger，不得标记为 broker 原生成交。

### AD-04：运行模式与 engine 正交

`single`、`curve`、`assess` 是运行模式；五个 engine 是组合执行语义。目标能力矩阵：

| 运行模式 | 是否进入组合 engine | 说明 |
| --- | --- | --- |
| `single` | 否 | 单标的策略/信号诊断 |
| `curve` | 是 | 产生组合权益曲线和执行结果 |
| `assess` | 是 | 基于明确的 engine 执行结果生成评估 |

`fixed_rebalance` 只接受 `curve`，不再通过把 engine 名称写入 `mode` 表达特殊状态。非法组合必须在读取大规模行情前失败。

`single` 不进入组合 engine。配置中的 `legacy`、`slot`、`slot_broker`、`broker` 在 single 请求中
只做合法值校验，不进入结果身份；`fixed_rebalance + single/assess` 为非法组合。`curve/assess`
都运行完整且与 mode 无关的 `EngineResult`，随后由 mode projector 构建对应 payload。当前 assess
按 engine 分支、部分路径不生成完整净值的差异必须在 S0 登记为批准的合同变化。

### AD-05：两类决策输入

```python
Decision = SignalDecision | TargetWeightDecision
```

`SignalDecision` 至少包含：

- 已规范化且稳定排序的 primary entry intents；
- 带全局 rank、来源和稳定 tie-break 的 ordered candidate pool；
- 逐标的 `per_symbol_signal_events`，明确区分 raw strategy events 与状态机接受的 entry/exit events；
- 完整交易日历；
- 所需标的集合和 market-data identity，不直接拥有可变行情对象；
- 绑定本 Decision 的 execution-policy identity；
- 策略身份、源码 hash 和信号 schema 版本；
- 信号阶段诊断和耗时。

`TargetWeightDecision` 至少包含：

- 初始目标权重；
- 可选的日期权重计划；
- 标的类型；
- 再平衡日期或频率；
- 所需标的集合和 market-data identity；
- 决策来源身份和 schema 版本。

策略模块、信号框架和 engine 的边界以 Decision 为准。engine 不得重新调用策略函数、重新执行
TopN、从 cfg 或磁盘补读候选集，也不得把 raw event 直接解释成 fill。当前
`prepare_portfolio_signals` 中的候选补读、合并和稳定排序职责必须上移到 Decision builder。

Decision 中的 diagnostics 可以保留小型表和摘要；持久化的 `DecisionArtifacts` 只能是投影，
不得持有 Decision 或全量逐股行情，避免延长行情对象生命周期。

### AD-06：显式 EngineRequest

```python
@dataclass(frozen=True, slots=True)
class EngineRequest:
    run_spec: RunSpec
    engine_spec: EngineSpec
    decision: Decision
    execution_policy: ExecutionPolicy
    allocation_policy: AllocationPolicy
    capital_policy: CapitalPolicy
    cost_policy: CostPolicy
    constraint_policy: ConstraintPolicy
    risk_policy: RiskPolicy
    window_close_policy: WindowClosePolicy
    data_policy: DataPolicy
    market_data: MarketDataView
```

约束：

- 不把完整 `AppConfig` 当作 engine API。
- 不把完整 `BacktestContext` 当作 engine API。
- 不携带已经无用的 `trade_func`。
- engine 包内不得调用 `get_config()`、读取 session 全局状态，或通过 helper 间接取得完整 cfg。
- `EngineSpec` 必须是带 discriminator 的配置闭包，不得退化成换名后的 `AppConfig`。
- DataFrame / ndarray 只通过预规范化的只读引用传递，不在请求构造阶段深拷贝。
- `MarketDataView` 是 EngineRequest 唯一的行情事实源；其 identity 必须与 Decision 声明一致。
- cache 的填充和规范化必须在构造 EngineRequest 前完成。engine 不得修改 Decision、只读行情映射
  或底层 DataFrame；测试模式使用运行前后内容指纹检查，必要写操作采用局部 copy-on-write。
- 只在请求边界进行一次 schema、日期和确定性校验。

上述 policy 可以在 D0 冻结时按所有权合并为嵌套对象，但每项配置必须有唯一 owner、完整字段表和
配置闭包测试。任何 engine 深层函数对完整 cfg 的读取都会使 D1 退出失败。

### AD-07：显式 EngineResult、AssessmentSource 和 RunResult

engine 返回 mode 无关的结果：

```python
@dataclass(frozen=True, slots=True)
class EngineResult:
    engine_id: EngineId
    capabilities: EngineCapabilities
    equity_curve: DataFrame | None
    metrics: CommonMetrics
    execution: VectorizedExecutionArtifacts | LedgerExecutionArtifacts | RebalanceExecutionArtifacts
    assessment_source: SegmentAssessmentSource | LedgerAssessmentSource | None
    diagnostics: EngineDiagnostics
    timings: StageTimings
```

`AssessmentSource` 是 assess 的唯一输入。assess 不得读取 cfg、检查 engine 名称，或根据某个可选
DataFrame 是否存在来猜评估算法。

目标结果采用单一外壳和判别联合 payload，避免巨型可选字段容器：

```python
@dataclass(frozen=True, slots=True)
class RunResult:
    schema_version: int
    status: Literal["completed", "no_signal"]
    mode: Literal["single", "curve", "assess"]
    identity: RunIdentity
    request_summary: RunRequestSummary
    payload: CurvePayload | AssessPayload | SinglePayload
    diagnostics: RunDiagnostics
    timings: StageTimings
    provenance: RunProvenance
```

三个 payload 必须各自携带稳定的 `kind` discriminator，且与顶层 `mode` 一致。配置失败、运行异常
和取消不构造伪 `RunResult`，由显式 `BacktestSessionOutcome.failure`、session metadata 和异常边界
表达。消费者不得再通过“是否存在净值曲线”推断 completed/no_signal/failed。

`status="no_signal"` 仍返回对应 mode 的规范化空 payload、诊断、身份和耗时，不使用 `payload=None`。

`CurvePayload` 包含：

- `kind="curve"`；
- engine 标识和能力；
- `SignalDecisionArtifacts | TargetWeightDecisionArtifacts`；
- 标准权益曲线；
- 公共指标；
- `VectorizedExecutionArtifacts | LedgerExecutionArtifacts | RebalanceExecutionArtifacts`；
- engine 专属诊断。

`AssessPayload` 包含 `kind="assess"`、engine 标识和能力、DecisionArtifacts、标准评估摘要、
评估交易投影、AssessmentSource 身份和评估诊断。它不持有完整 EngineResult。

`SinglePayload` 包含 `kind="single"`、标的身份、规范化信号/价格投影、单标的交易与指标、诊断；
其 engine 标识固定为 `None`，不得构造组合 EngineRequest。

标准化只统一真实共有的语义：运行身份、权益曲线、公共指标、数据身份、配置身份和耗时。没有真实订单的 engine 不得合成 broker 订单来填充统一字段。

### AD-08：artifact schema 破坏式升级

切换版本先在 D1 建立完整 artifact catalog，再决定每个活动 schema 是否升级。catalog 至少覆盖：

- run metadata；
- artifact manifest 和 run events；
- compiled plan；
- research audit；
- robustness report；
- net value；
- trades；
- fills ledger；
- daily holdings；
- market state；
- Web strategy cache layout 及其各 JSON payload。

cache layout version 与单个 payload schema version 必须分开。不能假设所有活动 schema 当前都是 `1`，
也不能无差别把全部常量改成 `2`。新 reader 只接受 catalog 中为本 release 声明的版本；旧缓存
必须归档并重建，不实现 v1-to-v2 运行时 fallback。

多文件输出采用 generation 发布协议：先写临时 generation 目录并完成校验，最后写 manifest/READY，
再通过目录 rename 或 current-generation 指针原子切换。不得先覆盖 `meta.json` 再逐个更新其余文件，
避免消费者读取混合代际内容。

截至 2026-07-15，V1 后端协议已由 `backtest/artifacts/` 实现：release id 为
`v1-schema-v2`，staging、immutable generation 和 current pointer 分别位于
`output/artifact_generations/v1-schema-v2/.staging/<run_id>`、`generations/<run_id>` 与
`current.json`。writer 在切换前校验 catalog/schema/size/hash 以及 manifest/READY 身份；reader
拒绝路径穿越、未登记 catalog key、非法版本和内容篡改。direct run 发布
`run_result_only`，application session 在所有协议文件完成后发布 `session_complete`；协议失败时旧
current 不变。`run_log`/`run_events` 是 `external_append_only`，不进入 immutable hash 集。

Web strategy cache 已迁移到各策略独立的 `web_cache/artifact_generations/v1-schema-v2/`，并复用
manifest/READY/current、hash 校验和原子激活原语；reader 不读取 manifest 外文件，也不回退旧
平面 cache。2026-07-16 的真实数据演练完成 14/14 全量重建，耗时 `1085.47s`、generation 总大小
`25,261,630 bytes`、进程树峰值 RSS `8,317,964,288 bytes`。管理工具的 generation activate 仍
不是旧 engine/release 开关，也不构成完整旧 release rollback drill。

### AD-09：V2/V3 继续隔离

主项目不得 import `projects/engine_v2/` 或 `projects/engine_v3/`。可以参考独立项目中的 Policy/Protocol 经验，但所有 V1 合同必须由 V1 自己拥有。`docs/architecture/CURRENT_ARCHITECTURE.md` 是切换前事实源。

### AD-10：性能是合并门禁

抽象只能发生在批量阶段边界。禁止：

- 每行或每日 Protocol 分派；
- request/result 构建时复制全量 panel；
- 每个 engine 重复规范化同一 Decision；
- 为所有 engine 无条件构建 orders/fills/diagnostics；
- import composition root 时立即加载所有 engine 重模块；
- 在标准结果阶段重新扫描逐股日线数据。

端到端预算之外必须独立测量 `decision_build`、`engine_run`、`result_projection` 和 artifact projection。
否则总耗时由逐股策略阶段主导时，engine 后半段即使严重退化也可能被总墙钟掩盖。

## 5. 目标调用链

```text
main.py / Web / integration
-> app.run_backtest_session()
-> build_run_request()
-> route_run_mode()
   -> single: build SinglePayload
   -> curve/assess:
      -> compose_engine(engine_id)  # 轻量解析，不加载行情
      -> validate_capability_matrix()
      -> build_decision()
         -> signal strategy: SignalDecision
         -> fixed rebalance: TargetWeightDecision
      -> build EngineRequest
      -> engine.run(EngineRequest) -> EngineResult
      -> project CurvePayload / AssessPayload
      -> build RunResult
-> write versioned artifacts
-> consumers read RunResult only
```

允许 engine factory 延迟 import 具体实现，以保留当前轻量导入边界。

## 6. Engine 能力矩阵

| Engine | Decision | 核心实现族 | 现金账本 | Ledger kind | AssessmentSource |
| --- | --- | --- | --- | --- | --- |
| `legacy` | Signal | vectorized | 否 | `none` | `segment` |
| `slot` | Signal | slot allocator | 槽位现金 | `none` | `segment` |
| `slot_broker` | Signal | slot allocator + ledger projection | 槽位现金 | `projected` | `segment`（D0 冻结） |
| `broker` | Signal | broker portfolio | 全局现金 | `native` | `ledger` |
| `fixed_rebalance` | TargetWeight | rebalance + SimpleBroker | 全局现金 | `native` | `none` |

如果实现阶段发现能力矩阵与当前真实行为不符，必须先修订本文并获得确认，不能在代码中静默扩展。

## 7. 目标所有权

建议目标模块职责如下，具体文件名可在不改变边界的前提下调整：

```text
backtest/
  orchestration/     # run mode 路由、decision 构建、engine 装配
  decisions/         # SignalDecision / TargetWeightDecision 合同
  engines/           # engine 合同、静态 catalog、具体 preset
  policies/          # engine 显式配置闭包和各领域 policy
  result/            # 新 RunResult、payload、schema 和指标投影
  artifacts/         # artifact catalog、generation writer 和 reader
  allocation/        # TopN/slot 分配共享原语
  broker/            # broker 与 SimpleBroker 共享原语
  netvalue/          # 无 engine 名称判断的权益/记账原语
  reporting/         # 只消费 RunResult，不读取 cfg 推断能力
```

具体 preset 可以继续组合现有纯函数，不要求把 `ExecutionAwareAllocator`、accounting 或 projection
全部实现成类/Protocol。只保留薄的 `Engine.run(request) -> EngineResult` 边界。共享原语应移到
中立模块；具体 engine 不得 import 另一 engine 的私有函数。

切换后删除或替换：

- `backtest/portfolio_runner.py` 的旧编排实现；
- `backtest/results.py` 的旧结果类型；
- `_BrokerStageAdapter`、`_VectorizedStageAdapter`、`PortfolioStageRunner`；
- `_FixedRebalanceStrategy` 和 `_fixed_rebalance_contract()`；
- 以 `portfolio.engine` 为条件的 netvalue/assess/reporting 分支；
- `slot_fills_df`、`slot_orders_df`、`risk_fills_df`、`risk_orders_df`、`daily_position_snapshots` 等领域 attrs 通道；
- Web 对旧 `PortfolioArtifacts` 的构造与恢复代码。

允许保留仅用于性能不变量的轻量 attrs，例如“已按日期排序”或“已规范化”标记，但必须记录名称、所有者和失效条件，且不得携带 DataFrame 或领域事件集合。

## 8. 无兼容切换策略

### 8.1 开发方式

- 使用专用 feature branch / worktree。
- 中间提交可以逐步建立新结构，并允许只在 feature branch 存在的差分 adapter、characterization
  reader 和测试桥；不得发布或合入默认分支形成双栈。
- 最终切换提交必须删除旧结构，而不是将旧结构标记 deprecated。
- 禁止通过长期 feature flag 隐藏旧实现。
- 临时桥必须集中放置、标注 owner 和删除阶段，并由结构测试保证 D4 候选中引用为零。

### 8.2 消费者迁移

同一切换必须覆盖：

- `app/` session、summary、diagnostics、protocol artifacts；
- `backtest/reporting/`；
- `web/` execution、export、library cache、holdings；
- `integrations/`；
- 受支持的 `tools/`；
- 全部 active tests；
- 活动文档。

D1 必须先生成仓库内外消费者清单。仓库外 consumer 若无法与主项目同步部署，必须明确旧 release
保留期限和访问旧 artifact 的方式；不能假设 Git 仓库内引用为零就代表部署已完成。

### 8.3 数据和缓存

- 切换版本启动前清理或归档旧 Web strategy cache。
- 新版本重新回测并生成 catalog 声明的新版 artifact generation。
- 不自动迁移旧 pickle、CSV、JSON 或 DataFrame attrs。
- 发布说明必须明确旧 artifact 只能由旧 release 读取。
- 新旧 generation 使用 release 隔离目录；新版 writer 完成全部文件和 manifest 校验后才切换 READY/current 指针。
- D4 必须测量缓存全量重建耗时、磁盘占用和失败恢复，不能只验证单文件 writer。

### 8.4 回滚

- 切换前建立 annotated Git tag，并保存对应依赖约束和必要的基线产物。
- 回滚部署完整旧 release，而不是在新 release 中选择旧 engine runtime。
- 新旧 schema 输出目录必须按 release 隔离，避免回滚后读取新 schema。
- 记录前后端/integration 同步部署顺序、旧 artifact 保留期限、缓存备份位置和恢复命令。
- D4 至少执行一次真实 rollback drill：部署候选、生成新 generation、回退旧 release，并确认旧 release
  不会读取或覆盖新 generation。

## 9. 实施阶段

### S0：语义稳定与可信基线

交付：

- 已知语义缺陷清单和 deviation ledger；
- 每项缺陷的影响 engine/mode、当前行为、修复或保留决定、新预期、owner 和期限；
- 至少覆盖 raw/accepted/executed 信号边界、严格缺行情、窗口末/T+1、风控费用与权益守恒、
  未平仓 assess 口径和 OHLC 契约；
- 未受影响场景的 characterization fixtures；
- 批准修复场景的新预期测试和共有守恒测试；
- clean baseline commit、固定依赖、数据 manifest/hash、配置 hash 和策略源码 hash。

退出条件：不存在未分类的高优先级正确性问题；未受影响场景有可信旧基线，批准修复场景有新预期；
任何有意保留的 deviation 都有明确 owner、理由和截止条件。

### D0：方向确认与合同冻结（reopened）

交付：

- 本立项书和 S0 deviation ledger；
- 五 engine 能力矩阵；
- `Decision`、`EngineRequest`、`EngineResult`、`AssessmentSource`、`RunResult` 字段级草案；
- raw events、accepted events、entry intents、候补和 fills 的术语及唯一 owner；
- MarketDataView 所有权、生命周期、identity 和 mutation policy；
- engine 配置闭包及 policy 所有权表；
- 完整 attrs inventory、artifact catalog、generation 发布协议；
- mode x engine 能力矩阵、空结果和失败边界；
- 切换、缓存、部署和回滚政策；
- 规范化比较/hash 规则及正式基线计划。

退出条件：上述合同无未决项，架构索引同步完成，并由 owner 明确批准。完成前不得恢复
`D0 completed` 状态。

### D1：合同与测试先行

交付：

- `Decision`、`EngineRequest`、`EngineResult`、`AssessmentSource`、`RunResult` 最终类型；
- 每个 DataFrame 的必需列、dtype、排序和唯一键；
- 五 engine 配置闭包测试，engine 包对 `AppConfig`、`BacktestContext`、`get_config()` 的依赖为零；
- 3 x 5 mode/engine 参数化能力矩阵测试；
- 五 engine 参数化 contract tests；
- MarketDataView 输入不可变和运行前后内容指纹测试；
- 离散事件精确比较、数值列容差比较和 canonical hash 工具；
- artifact catalog、generation 原子发布和版本拒绝测试；
- 新旧差分 runner；
- engine/stage 配对性能和整个子进程树峰值 RSS 工具。

此阶段在 feature branch 上完成，不向主线增加未使用的新抽象。

退出条件：合同测试、差分工具和性能工具均能对缺失 baseline、case 集不一致、无效 schema 或噪声
不确定性 fail closed；D2 不需要再决定字段归属。

### D2：决策与 engine 实现

交付：

- SignalDecision 构建；
- TargetWeightDecision 构建；
- legacy/slot/slot_broker/broker/fixed_rebalance 五个 preset；
- 静态 composition root；
- engine 结果显式化；
- `AssessmentSource` 显式化；
- 共享执行原语去除具体 engine 私有 import；
- feature branch 差分 adapter，仅供旧、新路径对比。

此阶段先让新路径产出显式 artifacts，不提前删除仍由旧消费者读取的 attrs。

退出条件：五 engine 在固定小数据集上通过未受影响场景基线；批准修复场景通过新预期；
Decision/MarketDataView 可被多个 engine 串行复用且输入指纹不变。

### D3：标准结果与全消费者迁移

交付：

- 新 `RunResult`；
- app/Web/integration/reporting/tools 全量迁移；
- artifact catalog 声明的新版本 backend writer/reader；
- backend generation writer/reader；Web cache 重建流程在 D3 显式保留，并已于 2026-07-16 完成 D4 Web 子项；
- app/Web/integration/reporting 对领域 attrs 的读取全部迁移到显式 artifacts；
- 新消费者不再引用旧结果类型或从 cfg 推断能力。

退出条件：除集中隔离的 feature-branch 差分 harness 外，活动消费者对旧结果类型、旧 reader 和领域
attrs 的引用为零；新 backend generation 端到端可读。Web cache 全量迁移和重建不计入 D3
完成证据，其 D4 子项已于 2026-07-16 单独验收。

### D4：最终候选清理、真实数据验收与性能收口

交付：

- 删除旧 runner、旧结果类、旧 reader、领域 attrs 和全部临时桥接；
- 对清理后的最终代码候选重新生成全部正确性和性能证据；
- 五 engine 真实策略结果 hash 对比；
- 默认性能关键 engine 的配对 benchmark；
- 其他 engine 的代表窗口 benchmark；
- 峰值 RSS 对比；
- 长窗口和固定 TopN slice；
- 输出 generation、Web cache 和 integration 端到端验证；
- 缓存全量重建演练和真实 rollback drill。

退出条件：最终候选不存在旧结构或临时桥；正确性、结构、性能、RSS、长窗口、artifact 和回滚
门禁全部通过。D4 之后不得再修改运行时代码；任何运行时代码变化都必须重跑 D4。

截至 2026-07-17，Web cache 14/14 全量重建与真实旧 release rollback drill 已通过；回滚验证
旧 release 不读取、不写入 schema-v2，并且候选 generation 在回滚前后的树 hash 不变。五引擎
32 对 Attempt 3 已运行，但正式报告为 `status=failed`、`evidence_ok=false`，因此 D4 尚未完成。
报告位于 `output/tools/v1_d4/strict_formal_final_20260717.json`。

Attempt 3 后已冻结更严格的输入与环境 guard：panel-backed 本地交易日历、同逻辑 CPU affinity、
运行期全机 CPU 有效性门槛和整对重试。单 engine 探索结果显示 guard 能显著收窄噪声，但探索
报告不能追溯性地改变 Attempt 3，也不能作为 D4 完成证据。

### D5：原子切换

交付：

- 更新 `CURRENT_ARCHITECTURE.md`、handbook、README 和验证文档；
- annotated cutover tag；
- release notes 和旧缓存清理说明；
- 部署新 release、切换 current generation 并观察；
- 默认分支一次性启用已通过 D4 的候选。

D5 只执行发布和文档切换，不再承担删除旧架构或修改 runtime 的工作。

## 10. 正确性门禁

### 10.1 可信基线与同 engine 行为

比较前先读取 S0 deviation ledger：

- 未受影响场景要求同 engine 的离散事件、schema 和 canonical hash 精确一致；
- 已批准修复场景不得与错误旧 hash 对齐，必须按登记的新预期和守恒不变量验收；
- 离散事件、日期、代码、数量、状态和拒绝原因精确比较；
- 浮点权益、费用和指标使用 D0 冻结的 dtype、规范化舍入和绝对/相对容差，禁止直接依赖
  pandas 对象的非规范化字节表示。

每个 engine 必须固定并比较：

- 权益曲线行数、列 schema 和内容 hash；
- 最终净值、累计收益、最大回撤；
- TopN / Decision 内容 hash；
- 实际交易段及汇总 hash；
- orders、fills、positions、rejections 和 daily state（适用时）；
- 风控、费用和资金利用率；
- 首尾交易日期和窗口末处理；
- 数据、策略、配置和代码身份。

每个适用场景还必须验证：

- raw events、accepted events、entry intents 和 fills 不混用；
- `cash + position_value == equity`，且逐笔重放全部策略/风控 fills 后与报告权益一致；
- `transaction_cost.enable=False` 时所有路径费用为零；
- T+1、intraday 和三种窗口末模式符合冻结合同；
- 严格缺行情模式下，损坏、权限、缓存错误不得降级为允许缺失；
- `mark_to_market` 未平仓持仓不伪造成已平仓交易；
- `AssessmentSource` 与 engine capability 一致，assess 不按 engine 名称分支。

跨 engine 不做数值 parity gate，只验证共有不变量，例如日期单调、无 NaT、权益有限、账本恒等式和确定性。

### 10.2 确定性

- 文件列表按 `str.casefold` 排序。
- rolling/shift 前按 `trade_date` 排序。
- 横截面排序必须有稳定 tie-break。
- engine 不得修改 Decision 或行情输入。
- canonical hash 必须固定列顺序、dtype、时区、NaN 表示、浮点规则和排序键。
- 同进程重复运行和独立进程运行均产生相同 canonical hash。
- 复用同一 Decision 依次运行多个 engine 后，Decision 和 MarketDataView 内容指纹保持不变。

### 10.3 结构

切换时必须满足：

- 活动源码对旧 `PortfolioRunResult`、`PortfolioArtifacts`、`PortfolioStageResult` 的引用为零；
- engine 执行路径之外不存在按 engine 名称分派算法的代码；
- reporting 不从 cfg 推断结果能力；
- 领域 DataFrame attrs 引用为零；
- 临时差分 adapter、characterization reader 和旧 orchestrator 引用为零；
- engine 包对完整 `AppConfig`、`BacktestContext`、`get_config()` 和 session 全局状态依赖为零；
- mode/engine capability 在构建 Decision 或读取大规模行情前完成校验；
- `RunResult` 及其 DecisionArtifacts 不持有全量逐股行情或运行期 Decision；
- artifact catalog 中每个活动产物都有 owner、schema version、reader、writer 和 generation 规则；
- 主项目对 V2/V3 import 为零；
- mode-specific 重模块继续延迟 import；
- maintainability 和 complexity 预算仍为零例外。

## 11. 性能门禁

### 11.1 固定原则

- 基准必须同策略、同代码列表、同 Parquet hash、同日期、同配置、同 Python/pandas。
- 每个 probe 必须从已哈希 Parquet panel 的 `trade_date` 生成排序、去重的本地
  `trade_calendar.csv`，把 calendar frame 快照和文件 hash 纳入 input identity；禁止每轮远端
  查询交易日。
- 两版串行运行并按 AB/BA 交错顺序配对，不并发争用资源。
- 旧、新 release 各用独立进程预热；每个 probe 先执行 1 次同进程丢弃 warmup。
- 每个配对样本的内部计时迭代下限为 `legacy=3`、`slot=6`、`slot_broker=6`、
  `broker=3`、`fixed_rebalance=12`。
- 正式默认 `cpu_affinity_index=2`，旧、新 release 固定到同一逻辑 CPU；子进程固定单线程数学库
  环境并在 Windows 使用 `ABOVE_NORMAL` 优先级。
- 性能进程启动前等待全机 CPU 不高于 20%，最长等待 600 秒，超时 fail closed；延长等待不放宽
  启动门槛。
- 运行期间每 100ms 采样全机 CPU；有效样本必须同时满足 `mean<=35%`、`p95<=50%`。任一
  release 无效时保留本次目录并重试整对；每对最多尝试 10 次，耗尽后 fail closed。
- 同时报告中位数、普通均值、去极值均值、标准差、变异系数和峰值 RSS。
- 正式 wall 使用两版同义的 `RunResult.duration_sec`；分别报告 `decision_build`、
  `engine_run`、`result_projection` 和 artifact projection。
- RSS 以 10ms 间隔覆盖完整子进程树并保留已发现的短命子进程，而不只采样主 Python 进程。
- 先完成全部无落盘 wall/stage/RSS 配对，再按每个 engine、每个 release 各 3 次运行真实
  artifact writer；artifact 样本必须与性能样本保持输入身份和 canonical 结果一致。
- 不以最快单次样本作结论。
- 基线缺失、损坏、case 集不一致或统计结论不确定时必须 fail closed。

### 11.2 合并阈值

- 正式命令默认 32 组配对样本；合同最低为 15 组。低于 15 组只能作为探索 smoke，不能据此
  通过 2% 门禁。
- wall-clock 中位数退化不得超过 2%。
- 去掉各自最快/最慢后的均值退化不得超过 2%。
- 四个 signal engine 的 `decision_build` 受同一 2% 预算约束。旧 release 没有可比的
  `TargetWeightDecision` 边界，因此 `fixed_rebalance` decision 仍报告但不单独 gated；其总 wall、
  engine 增量、RSS、语义和确定性仍是硬门禁。
- `engine_run + result_projection` 的中位增量不得超过 `max(基线的 10%, 0.020s)`；D1 可以基于
  更稳定证据收紧，但不得放宽到足以掩盖 engine 阶段倍增。
- 峰值 RSS 增长不得超过 5%。
- engine request/result 构建不得出现全量 panel 深拷贝。
- `perf_smoke.py` 和 `hotpath_smoke.py` 必须通过，且 baseline case 集必须与实际 case 集完全一致。
- 触及行情切片、缓存、状态机、净值或 panel 时必须补固定 TopN slice。

正式报告使用精确二项分布 order-statistic 配对中位数 95% CI。CI 触及或跨越门槛时结论均为
`inconclusive`，必须增加样本或降低环境噪声，不能按通过处理。阈值失败即阻止切换。不能通过
放宽默认 budget、删除慢样本或提高 smoke tolerance 解决。

## 12. 当前参考基线

以下数据用于立项可行性判断，不替代 D1 在实施基准提交上重新冻结的正式 baseline：

- 真实全宇宙策略运行中，完整中位耗时约 `14.548s`。
- `backtest_all_stocks` 阶段中位约 `13.740s`。
- `build_trade_segments + merge_net_value` 中位合计约 `0.191s`。
- 说明主要成本在逐股策略、特征和信号阶段，而非 engine 装配函数调用。
- 2026-07-15 离线 `perf_smoke` 7 次聚焦复测中位数为 `0.053s`，对比 `0.054s` baseline 通过
  20% 时间预算；完整子进程树中位峰值 RSS 为 `91.0 MiB`，对比约 `90.1 MiB` baseline 通过 5% 预算。
- `hotpath_smoke` 的 schema-v2 canonical baseline 已覆盖四项，并固定 3 轮 x 5 个至少 100ms 的墙钟批量样本、3 次预热、循环 GC 隔离、最小单位调用耗时和进程 CPU 诊断协议；schema、rows、rounds、repeat、协议或 case 集不一致、缺失/损坏 baseline、非法样本和非法 tolerance 均 fail closed，只有显式完整 `--update-baseline` 才能刷新。
- engine/result/architecture/generation 聚焦测试：`115 passed`。
- maintainability audit：硬超限 `0`，advisory `68` 个文件 / `53,253` 行。
- complexity audit：硬热点 `0`，advisory `42` / excess `221` / max `29`。
- D4 正式五引擎 32 对 Attempt 3：`status=failed`、`evidence_ok=false`。候选/基线身份稳定；
  五引擎语义、输入身份、确定性、RSS、`engine_run + result_projection` 和 artifact writer 执行
  均通过，固定 TopN、Web 14/14 supporting evidence 与真实 rollback drill 也通过。
- Attempt 3 engine 状态：`broker`、`fixed_rebalance` 整体通过；`legacy`、`slot`、
  `slot_broker` 的 wall 与 gated decision 均为 `inconclusive`。三者 wall CI 分别为
  `[0.9413, 1.0268]`、`[0.9443, 1.0206]`、`[0.9664, 1.0281]`，decision CI 分别为
  `[0.9476, 1.0321]`、`[0.9735, 1.0470]`、`[0.9836, 1.0422]`；均触及或跨越 1.02 门槛。
- 新 guard 的 `slot_broker` 15 对探索报告位于
  `output/tools/v1_d4/explore_guarded_slot_broker_15_20260717.json`：paired wall 中位比
  `0.9740`、CI 上界 `0.9882`、CV `0.0178`；paired decision 中位比 `0.9922`、CI 上界
  `1.0055`、CV `0.0175`。15 对中 5 对发生环境重试，最高到第 3 次。报告是
  `status=smoke_only`，只覆盖单 engine，不能完成 D4。

装配式架构对单 engine 运行不承诺加速。潜在性能收益来自复用同一 SignalDecision 运行多个
engine；该能力只能在输入不可变和内存预算验证后启用。以上数字只用于说明架构方向可行，
不单独构成 D4 正式证据；上述 32 对报告按冻结协议 fail closed，不能据此完成 D4。

## 13. 风险登记

| 风险 | 级别 | 处置 |
| --- | --- | --- |
| 错误旧行为被黄金 hash 固化 | 阻断 | S0 deviation ledger；关键缺陷先修复再冻结 |
| SignalDecision 缺少退出事件或候补身份 | 阻断 | 冻结四层事件术语、逐标的事件 schema 和有序候补池 |
| 结果对象被大量消费者引用 | 高 | D3 迁移全部消费者；D4 删除旧类型后再验收 |
| slot_broker 依赖隐式 attrs | 高 | 先建立显式 projected ledger，再与消费者同阶段删除 attrs |
| Decision/Request 双行情事实源 | 高 | 行情只由 EngineRequest 持有；identity 与 Decision 绑定 |
| EngineSpec 配置闭包不完整 | 高 | policy 所有权表、深层配置依赖审计和闭包测试 |
| Web cache 与 artifact schema 断裂 | 高 | artifact catalog、generation 原子发布、归档和全量重建 |
| assess 口径按 engine 分支 | 高 | EngineResult 输出 AssessmentSource，assess 只消费显式源 |
| fixed_rebalance 伪策略路径 | 中 | TargetWeightDecision + 独立 session 路由 |
| 新边界造成 DataFrame 复制 | 高 | 引用传递、输入不可变测试、RSS gate |
| eager import 增加启动成本 | 中 | lazy factory + import boundary test |
| V1 重构与 V2 概念混淆 | 中 | 禁止跨项目 import，事实源与立项文档分离 |
| 总墙钟掩盖 engine 局部退化 | 高 | stage 级配对预算、95% CI 和 fail-closed baseline |
| 无兼容导致切换失败面扩大 | 高 | 临时差分桥、release 隔离目录、完整旧 release 回滚演练 |

## 14. 工作量估算

| 工作包 | 估算 |
| --- | ---: |
| S0 语义缺陷分类、修复与可信基线 | 8-15 人日 |
| D0/D1 合同、schema、artifact catalog、差分和性能工具 | 6-10 人日 |
| D2 Decision、五 preset、显式 EngineResult 和 composition root | 12-18 人日 |
| D3 全消费者、attrs 和 generation schema 迁移 | 10-15 人日 |
| D4 最终清理、真实 A/B、RSS、长窗口、缓存和回滚演练 | 8-12 人日 |
| D5 发布切换、tag 和文档 | 2-4 人日 |
| **完整合计** | **46-74 人日** |

若 S0 已由独立项目完成并冻结可信语义，纯架构迁移约为 `32-48` 人日。原 `23-38` 人日只适合
缩小首期范围，例如先完成 `legacy/slot/slot_broker`，不适合五 engine、全部消费者和全部
artifact 一次切换。一名熟悉交易域的工程师约需 10-15 周；两名资深工程师并行并保留串行验收，
约需 6-9 个日历周。

## 15. 完成定义

只有同时满足以下条件，本项目才能标记完成：

- 五 engine 均由同一静态 composition root 装配；
- signal 和 target-weight 两类 Decision 合同稳定；
- S0 deviation ledger 已关闭或每个保留项均有 owner 和期限；
- raw events、accepted events、entry intents、候补和 fills 的所有权清晰且有 contract tests；
- MarketDataView 是唯一行情事实源，可安全串行复用于多个 engine；
- engine 配置闭包完整，运行路径不读取完整 AppConfig/BacktestContext/全局配置；
- EngineResult 和 AssessmentSource 是 curve/assess 的唯一执行结果边界；
- 新 `RunResult` 是 app/Web/integration/reporting 唯一结果入口；
- 旧结果类、旧 runner、兼容 accessor、双写和旧 reader 已删除；
- 领域 DataFrame attrs 已删除；
- 临时差分 adapter 和 characterization reader 已删除；
- 新 artifact generation 已原子发布，旧 cache 已归档并完成重建；
- 同 engine 结果门禁、性能门禁、RSS 门禁和长窗口验证通过；
- 最终清理候选上的 D4 全部门禁与真实 rollback drill 均通过；
- `CURRENT_ARCHITECTURE.md` 已更新为新事实；
- 回滚 tag、依赖约束和发布说明齐全；
- 默认分支不存在临时 feature flag、TODO 兼容层或未设期限的迁移代码。

## 16. 项目状态

| 阶段 | 状态 |
| --- | --- |
| S0 语义稳定与可信基线 | completed；固定真实数据、策略身份和 closed deviation ledger 已绑定 |
| D0 方向确认与合同冻结 | completed；schema-v2 合同由类型与结构测试冻结 |
| D1 合同与测试先行 | completed；Decision/Engine/RunResult 和 fail-closed 边界门禁已落地 |
| D2 决策与 engine 实现 | completed；五个 preset 与静态 composition root 已落地 |
| D3 标准结果与消费者迁移 | completed；旧 runner/result/accessor 已删除，attrs 账本事实和 backend generation writer/reader 已迁移 |
| D4 最终候选清理、真实数据和性能验收 | in progress；Attempt 3 的身份、语义、确定性、RSS、engine/result 增量、supporting 与 rollback 通过，但 legacy/slot/slot_broker wall/decision CI inconclusive，报告 status=failed |
| D5 发布切换 | not started |

S0-D3 已完成，D4 仍在进行中。下一步是在不覆盖 Attempt 3 产物的前提下，用新的唯一输出目录
补充正式证据，直到冻结门禁给出通过结论；D5 在此之前不得开始。任何运行时代码改动都会使
现有 D4 证据失效并要求重跑。
