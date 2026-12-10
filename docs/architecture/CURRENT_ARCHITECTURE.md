# 当前架构

**更新日期**: 2026-11-14

本文是主项目当前结构的事实源。历史计划不覆盖本文。

策略计算所有权：每个策略独立保存指标、公式、辅助函数与显式节点构造，正式 loader 在导入前拒绝
跨策略公式依赖。无显式图的 panel hooks 在加载阶段形成 `CompiledPanelHookPlan`，走正式执行器并验证
`FeatureBatch`，无需模板人工接图或运行异常回退。显式图缓存的 schema 2 身份强制包含策略 owner、
完整模块源码 SHA256、合同及计划 hash；不同策略不得共享特征数组或计算结果。未知源码身份时不缓存。
源码更新通过新模块字典加载捕获的源码字节，避免 `.pyc` 时间戳误命中和 reload 改变在途函数的全局环境。

正式 Web 配对验收使用完整 29-owner 冻结清单。每个 owner 独立绑定旧版/候选源码、原语义配置及有效窗口；
全量价格、股票池、日历和指数输入共享只读冻结快照。金融 exact 与逐场景耗时/内存非回退分别判断，
3 对原样保留，噪声场景可补至 7 对；原 G3 15 对门槛不变。资源不足保留待验并支持原协议续跑。

Web `/codex` 策略生产由 `web/domains/codex/routes.py`、`codex_service.py` 与独立 SDK worker 所有。
默认 native 模式通过原生工具研究。`codex_service.execute_run` 为两种模式提供同一个固定组合执行入口，
统一校验候选、执行一次回测并写入反馈和产物。已保存候选复用同一入口，项目模式在开始回测前执行内存准入。
两种模式使用 `codex_run_state.finalize` 检查取消与租约，
项目模式的结束活动与终态在同一事务中提交。后端固定条件、预算和 canonical 回测反馈，长实验和回测由后台作业执行。
`web/domains/codex/requests/request_contract.py` 管理固定请求、引擎选择与配置覆盖，`web/domains/codex/requests/contract.py` 管理候选内容、提示与回测反馈。
原生研究与项目会话的 SDK 桥共用 `web/domains/codex/execution/process_transport.py` 的响应边界、内存监测、超时与进程关闭，
各桥处理自己的控制消息和进度事件。
生成与回测/维护共享 SQLite 互斥和租约。新任务始终隔离，合格组合策略保存到仓库外个人产物库；
Codex 历史任务只读；旧受信安装分支已删除，保存统一经过隔离产物合同。普通产物的目录/批量/缓存/导出全链还需 P5 验收，使用与权限边界见 `web/README.md`。

2026-10-12 的隔离改造首批已接入显式公开作者合同、仓库外 SDK 工作目录、最小进程环境、
模型/用户结果投影和独立用户身份。任务归属由用户 ID 校验，进程 lease owner 仍只负责执行所有权。
普通账号新建/重跑仍拒绝，本人的已完成合格任务可以保存；其他维护 API 继续要求管理权限。

`strategies/isolation/` 在 Linux 容器内加载和计算候选，
主机代理通过数据协议调用原会话与交易引擎；绑定容器会话的计划与不可信节点不进入跨请求缓存。
父进程及 EOF 回调清理所属容器，资源无法确认清理时阻止新任务。预览候选位于仓库外且不能安装进可信库。
真实 SDK/容器基础闭环已有证据；基础 hook、标准图和自定义图在四个信号引擎的 curve/assess 全金融产物 exact 已通过。
实际编译图在隔离回测前执行行为探针，未来引用、列覆写和非法信号/排序值使该轮无效。
新任务候选、产物和账号目录均移出仓库；容器归属与待清理标记持久化，租约失效后确认回收才接新任务。
高级能力、Web27、正式性能及完整发布门禁仍待完成；冻结基线复现的 broker 分配缺陷已修复，175 项金融定向回归通过，原 golden 未改。
P6 原生基础闭环、无效/未达标修复、恢复/追问和取消已有真实证据；实验复用父 EOF 工作进程，输入队列等待 SDK 确认。
2026-11-14 当前源码真实模型 8 项、真实隔离专项 54 项及已保存产物回放已通过；完整本地门禁
随后按用户要求暂停，代码完成、专项通过与完整验收状态分别保留。
任务读取、归属检查、产物路径、取消和终态由 `web/domains/codex/sessions/run_state.py` 管理。
删除任务、解除对话关联和绑定已有任务使用 `SQLiteTaskStore` 的记录接口，在各自的写事务中更新任务与对话。
提交和研究控制器各自接收所需的执行回调和资源设置。页面消费个人产物响应、隔离重跑与追问/继续接口，
只展示业务能力标志。个人产物写入有进程锁，继续研究以原 revision 为条件更新同一策略；达标自动保存未完成时不能继续。
当前选择为少量团队成员使用本机 Codex、个人 Plus/Pro 登录；成员权限与任务归属仍独立。
托管认证尚未实施验收，hosted/未知部署模式拒绝模型任务；本机操作者 OAuth 不作为托管上线依据。
具体进度、证据与接续任务见 [P0–P7 执行计划](CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md)。

配套的项目分层架构图和核心函数调用关系图见
[`docs/architecture/DIAGRAMS.md`](./DIAGRAMS.md)。

V1 逐股批量信号路径已完成破坏性退役；当前运行事实和允许的策略合同只以本文为准。

当前代码 surface 已切换为 panel-native 数组合同。历史 panel-native 配对报告和冻结输入仍可在
`output/` 或外部 release 归档中核对，但生成这些报告的一次性 runner 已退役；当前性能验证统一由
`perf_smoke.py`、`hotpath_smoke.py`、结构化 profile 和 `benchmark_quant_runtime.py` 负责。

运行时由 descriptor-owned plan、`quant_runtime` 节点执行、节点缓存和统一 `RuntimeHost` 组成。
原始回退、资源不足和配对验收记录保留在对应实施计划及 Git 历史；不把历史测试计数或 quick 诊断
作为当前验收结果。当前修改须重新执行 `docs/validation/pydantic.md` 中的适用合同。

## 1. 边界

- 主项目只运行 V1 回测引擎。
- `../engine_v2/` 和 `../engine_v3/` 是位于上级目录的独立项目，不由主项目 CLI、Web、配置或策略 loader 调用。
- 完整 V1 工作区是唯一实现；公共源码候选从该工作区裁剪，不复制领域代码。
- Web 由 `server.py` 组合页面、策略、因子、运维和启动 owner，提供策略研究和因子研究两个独立工作区；
  策略 catalog/detail/compare 保持 V1 合同，因子 catalog/detail/compare 使用独立 schema、generation root
  和静态股票池 evidence。
- `quant_runtime/`、`factor_runtime/`、`factor_library/`、`web/shared/`、`web/domains/factors/` 与
  `web/frontend/src/app/` 已接入生产只读入口；因子 evaluate、PortfolioExperiment、执行引擎接线和管理操作
  仍被拒绝，不能把 M5 的 Diagnostic generation 描述为真实绩效证据。因子 Web owner 的 `config.ini`
  由 `factor_runtime.config` 统一解析，canonical hash 纳入 RunContract；配置与已发布合同不一致时
  catalog/detail/health 必须 fail closed。当前 `web/server.py` 仍同时承载策略研究与因子研究两个只读工作区的
  入口。策略队列/维护/Codex 使用 `web/tasks/progress.py` 的 progress lease，因子 typed task API 使用
  `web/shared/research_tasks.py`；两类持久化模型及其业务状态合同分别保留。
- L15–L20 的策略计算入口已统一到 descriptor-owned `StrategyPlan -> SharedStrategyPlan ->
  quant_runtime` feature nodes -> framework market features -> `SelectionBatch` 链；single 与
  fixed-rebalance 通过同一 descriptor 的 mode contract 进入既有交易执行语义。迁移捕获、矩阵和一次性
  证据登记工具不属于生产计算路径；当前 owner 合同由 Web panel/runtime 回归测试覆盖。直接
  `StrategyPlan.compile()` 与 descriptor 加载采用同一共享图或已编译 hook 合同；旧图转换、旧波次执行器、
  `shared` 别名和运行时补建计划已删除，缺失计划在准备边界拒绝。

## 2. 分层

```text
main.py
-> app/                         session/application orchestration
   -> backtest/orchestration/   mode router and composition root
      -> backtest/panel_native/ sealed panel, aligned arrays and selection
      -> backtest/decisions/    immutable decision and quote contracts
      -> backtest/engines/      six statically composed presets
      -> backtest/result/       schema-v2 run result contracts
   -> backtest/reporting/       artifact projection and explicit sources
   -> backtest/artifacts/       immutable generation publication and reading
```

目录职责：

- `app/`：单次会话编排、配置校验、策略加载、诊断、摘要和元数据。
- `app/run_protocol/`：compiled plan、research audit 和 experiment record 的协议实现；
  `app/run_protocol_artifacts.py` 直接拥有 artifact manifest、稳定编排入口与写盘/meta mutation 顺序。
- `config/`：配置 dataclass、INI/env 解析和显式覆盖。
- `strategies/`：策略运行时契约、模板、loader、元信息校验、静态分析和源码安全库。
- `strategy_library/`：CLI 和 Web 的统一源码库。`published/<名称>/config.ini` 将公开名称绑定到模块，其余后端策略保持原可见范围。
- `backtest/orchestration/`：`mode_runners.py` 分别拥有 `single/curve/assess/fixed_rebalance` 的模式执行，
  `runner.py` 只保留模式路由、共享 pipeline/engine request、生命周期和稳定 facade；
  `result_projection.py` 负责 execution/artifact/TopN 投影与净值日志，`assessment_projection.py` 负责
  显式 assessment source 到 assess summary 的分派。
- `backtest/panel_native/`：`PricePanel`、`PanelIndex`、`ColumnStore`、`PanelView`、
  `FeatureBatch`、`SignalBatch`、`SelectionBatch`、`QuoteStore`，以及数组型 market/filter/TopN 与
  最终 DataFrame 投影。
- `backtest/decisions/`：由 `SelectionBatch + QuoteStore` 构成的 engine-level `DecisionBatch`，以及共享
  `QuoteStore` 的 `TargetWeightDecision` / 策略程序 `TargetWeightProgramDecision`。
- `backtest/engines/`：`legacy/slot/slot_broker/broker/fixed_rebalance/target_weight` 六个 preset 与不可变
  内置 registry；engine 不调用策略代码，不提供运行期注册或外部发现入口。
- `backtest/result/`：schema-v2 `RunResult`、discriminated payload、显式 execution artifacts，以及
  orders 与 shadow rejections 的确定性合并；旧 `backtest/ledger_rejections.py` 薄模块已退役。
- `backtest/pipeline_result.py`：编排内部的 batch、selection、allocation 和 trade-segment 合同。
- `backtest/allocation/`：`state.py` 声明只读输入、slot/candidate 状态、诊断计数、trade-day runtime
  和 `AllocationResultProjector`，
  `transition.py` 的 `AllocationTransitionOwner` 单一拥有候选递延、可分配校验、segment 写入及 slot/day
  状态迁移；`allocator.py` 保留输入/行情准备、状态初始化和进度编排 facade。
  `trade_extraction.py` 拥有实际 TopN 段落报告与公开原始信号提取；旧 `segment.py` 适配链已退役。
- `backtest/broker/`：`plan.py` 构造静态交易计划，`execution_contracts.py` 持有逐标的 `PriceMeta`
  与执行状态 Protocol，`entry_execution.py` / `exit_execution.py` 分别拥有买卖预检、数量准备和成交提交；
  `risk_portfolio_overlay.py` 返回 typed `RiskOverlayResult`，`result.py` 的 `BrokerResultProjector` 拥有
  orders/fills/NAV/risk projection。`risk_fills.py` 将组合报价和成交交给共享的逐日回放，并输出日终及持仓快照。
  `runner.py` 向共享账户阶段提供买卖执行与日末持仓投影，现金、仓位和成交只由 `SimpleBroker` 修改。
- `backtest/execution_state_machine.py`：`ExecutionStateMachine` 保留通用日期/阶段调度；
  `AccountPhases` / `run_account_days()` 固定真实账户的结算、开盘准备、开盘卖/买、收盘卖/买、
  同日退出、日末快照和收盘决策顺序。broker、fixed-rebalance、target-weight 都使用该合同，
  不再由各 runner 决定阶段排序。`AccountDay` 记录当日首笔成交的位置，日内统计不混入前日成交。
- `backtest/portfolio_quotes.py`：统一拥有 `AccountMark`、阶段报价、账户估值和 `DailySnapshot` 构建。
  动态目标路径使用严格估值，缺有效当前/历史标记或账户状态不合法时拒绝；信号 broker 和固定调仓保留
  原有缺价回退政策。估值标记不等于允许成交，成交限制继续由相应政策和 `SimpleBroker` 检查。
- `backtest/trade_calendar.py`：统一拥有交易日期、执行日历和窗口边界校验；列表、索引及日历表使用
  同一有效日期合同，拒绝缺失值、时区、数字 epoch 和纳秒范围溢出。普通日历保留排序去重，
  固定调仓与执行状态机严格拒绝乱序或重复日期；`static_allocation_contracts` 保留已有导入入口。
- `backtest/ledger_contracts.py`：统一拥有 `OrderIntent`、`FillEvent`、`RejectEvent`、`DailySnapshot`、
  `RiskEvent` 及 order/fill/snapshot 账本不变量；P2/P3 的 broker、slot 和风险入口只通过该合同交换事件。
- `backtest/risk_ledger.py` 为 broker 和 slot-broker 准备日期及成交输入，并按状态变化、策略成交回放、
  风控调仓和日终估值的顺序推进账本。组合提供持仓快照投影，槽位提供跨槽资金划转和独立日收益投影。
- `backtest/risk_limits.py` 读取同一风控配置合同，判定净值、回撤状态及仓位上限。
  风控状态机、动态目标账户和 Broker 评估共用该判定，各自负责观察与执行时点。
  风控重建缺失持仓、执行标记或日收益时使用共享收益内核。
- `backtest/reporting/`：`diagnostic_projection.py` 单一拥有权益/交易/成交摘要、集中度和多起始点窗口
  投影；`diagnostics.py` 负责问题判定、execution 解包与稳定公共报告入口，其他 owner 负责 benchmark、
  market state、artifact 写盘和成交账本投影。
- `backtest/evaluation/`：`assess_broker_projection.py` 单一拥有 broker fills 的显式输入校验、现金流
  规范化、部分成交重建和实际交易段投影；`assess.py` 保留风险权重与摘要聚合，并通过稳定 facade 导出
  既有 assess API，避免成交重建与风险摘要互相复制。
  未使用的逐股字典汇总入口已退役，当前交易段与成交账本评估路径保持。
- `backtest/artifacts/`：frozen `ArtifactSpec` catalog、显式 `ArtifactSource`、release 隔离的
  generation staging/publish、完整性 reader 和 current 指针回切。
  行情快照与回测产物共用 `core.output_utils` 的原子 JSON 写入及原有规范字节编码。
- `data/`：行情、交易日历、股票池和 panel 数据读取；`market_data.py` 保留 reader facade，直接拥有配置和读取编排，
  `panel_contract.py` 的 `PanelContract` 单一拥有 panel 请求规范化、stock/date/OHLCV 不变量和
  manifest fail-closed 校验，`market_panel.py` 只负责 Parquet IO、过滤和 preload 编排；
  `market_data.py` 从本地 CSV 或 Parquet panel 读取单股行情，列与 OHLCV 校验由共享 frame helper 维护；
  `market_data_frames.py` 拥有列与 frame 纯构造，`market_data_l2.py` 独立拥有本地文件的 Parquet L2
  policy、窗口校验与缓存 IO。`core.panel_identity` 定义稳定 panel 数据身份，
  离线 fixture 和研究输入构造复用同一身份函数；
  `core.panel_snapshot` 负责 immutable version、`READY.json` 和 `current.json` 原子切换；
  `pit_primitives.py` 负责 bitemporal schema/行校验，`pit_providers.py` 负责历史股票池、行业和公司行为
  provider，`pit_snapshot.py` 负责 manifest/hash/文件读取，`pit_contract.py` 保留稳定 facade。
  显式 `[panel] pit_snapshot_root/pit_snapshot_id/pit_snapshot_version` 才启用 PIT provider；空值继续使用
  现有冻结 sidecar 合同。
  原 `preload_support` iterator 已内联 facade，以一出一进保持运行时模块预算不变。
- `core/`：通用基础设施，不反向依赖 app/backtest/web/data；其中 research identity 与 panel
  snapshot 只提供数据身份和发布控制面，不提供第二套回测 runtime。
- `trading/`：市场规则和信号 guardrails；`market_rules.infer_limit_pct` 单一拥有板块/ST 幅度，
  `backtest.constraints.check_execution_quote` 统一成交报价校验。分配、broker、cash、风险成交、
  fixed-rebalance 只适配成交日报价，不各自判断全天 OHLC 是否封板；全局 ST 注册表已删除。
  `backtest.execution_semantics` 定义待卖重试采用开盘报价。Legacy 与现金槽位用待卖状态表达重试，
  Broker 按证券排队。实际未成交或仍有剩余股数时继续跟踪原持仓，各账户模型拥有自己的记账。
  TopN 不再预检下一交易行，`SelectionBatch` 不含 `tradable_rows`。
  PIT provider 在加载时生成 `__universe_eligible` 和历史名称列，筛选/截面复用该掩码，行情行不删除。
- `runtime_lifecycle/`：显式进程状态 reset 边界；不参与普通 session 结果传递，也没有动态 registry。
- `web/`：策略库 UI/API。
- `quant_runtime/`：共享 RowSpace、typed stores、Feature/Label graph、plan lowering 和节点执行合同；
  panel 策略生产计划通过 descriptor-owned `SharedStrategyPlan` 消费其中的 feature nodes。因子研究仍可
  复用 typed stores，但不拥有策略交易执行链。
- `projects/factor_research/src/` 提供因子模板、定义、评价和结构化结果。Web 因子入口消费只读配置和版本化产物。
- `tools/`：验证、性能、数据维护和 CLI；应用层不依赖工具入口。
  在线行情入口 `tools/update_panel_online.py` 直接编排全量、增量、字段修复和进度；
  `panel_daily_sources`、`panel_daily_checkpoint`、`panel_daily_catalog`、`panel_daily_sink` 和
  `panel_name_history` 分别拥有分页响应、查询断点、最新证券主表/日历、有界分桶合并及历史名称。
  输出沿用单个可变 Parquet、manifest 与两个 CSV sidecar；现有快照和回测读取合同保持。
  论文 workflow 的历史结果随发布归档保存，当前研究工作线入口见 `tools/README.md`。

<a id="session-execution-contract"></a>

## 3. 主调用链

```text
main.py
-> app.run_application()
-> app.backtest_session_service.run_backtest_session()
-> app.runtime_service.get_runtime_host() -> RuntimeHost.run(RuntimeRequest, runner)
-> RuntimeBootstrapService
-> strategies.api.load_strategy_descriptor()
-> descriptor-owned StrategyPlan / SharedStrategyPlan
-> RunPreparation -> PreparedBacktest
-> backtest.orchestration.run_prepared_backtest(PreparedBacktest)
-> BacktestOrchestrator
   -> SignalDecisionPipeline
      -> read_price_panel() -> PricePanel + ColumnStore
      -> DecisionProgramExecutor -> shared feature plan -> node cache -> FeatureBatch
      -> framework market rank/aggregate and cross-section transforms
      -> descriptor.plan.panel_signals(PanelView) -> SignalBatch
      -> build_selection() -> SelectionBatch
   -> DecisionBatch | TargetWeightDecision
   -> compose_engine(engine_id).run(EngineRequest)
   -> EngineResult
-> backtest.result.RunResult
```

`run_backtest_session(SessionRequest, ...)` 是 CLI、Web、作者工具和结构化验证共用的会话入口。旧
`backtest/portfolio_runner.py`、`backtest/results.py` 及其兼容 accessors 已删除。

各入口直接调用同进程 `RuntimeHost`。未接入任何生产入口的 `app/runtime_transport.py` 与
`runtime_transport_protocol.py` 已退役；历史 L13 记录描述当时的实验，不代表当前支持独立 socket 服务。

会话准备、执行、诊断、完成与异常清理统一由 `app/backtest_session_service.py` 拥有，直接调用本模块
函数；原 workflow 文件和 11 项 `SessionWorkflowHooks` 转发已合并。公共会话 API、独立诊断 host、
取消检查和提交边界保持原合同。单次诊断由 `app/diagnostics_service.py` 直接调用领域报告构造函数，
并拥有写盘与元数据摘要；原 `diagnostics/single_run.py`、`reporting.py`、`snapshot.py` 已合入此模块。
有独立复跑生命周期的 `diagnostics/multi_start.py` 保留，由总服务直接注入 session runner，不再经过第二个服务对象转发。
会话工作流直接执行计算、诊断和摘要阶段，取消检查与阶段错误标识保持；无单独的阶段转发函数。
结果摘要的统计、文案与输出统一由 `app/run_summary_service.py` 负责。现金订单的准备、拒单和成交
归 `backtest/netvalue/cash_execution.py`；影子账本回放与输出归 `backtest/broker/shadow_costs.py`。
槽位与 broker 直接消费 `backtest.costs.ExecutionCost`。槽位在取得有效费用与现金变动后才记成交，
卖出拒绝时保留持仓并通过待卖流程重试。
评估仓位规则直接位于 `backtest/evaluation/assess.py`，产物来源路径映射直接位于
`backtest/artifacts/generation.py`，上述公共入口和金融口径保持原合同。
净值公开入口、收益率计算和 JIT 状态位于 `backtest/netvalue/positions.py`。现金槽位由
`cash_accounting.py` 投影持仓、资金、净值及成交账本，现金日内执行仍由 `cash_lifecycle.py` 编排。
收益率与现金槽位共用交易请求和行情准备，旧式收益率依据实际成交列扣费。

会话工作流直接调用 bootstrap 的既有关键字合同：`build_runtime` 接收 `run_id/output_root`，
`load_strategy_or_fail` 接收 `reload_module`。公开会话总是先形成 `SessionRequest`，显式携带运行身份
与输出根，并禁止模块重载。注入实现与装饰器必须接受并转发这些参数，不通过签名探测或异常回退
省略参数；策略加载归准备阶段直接编排。

`SessionRequest` 保存一个 `RuntimeRequest`、冻结的股票范围与可选的已解析执行值，配置、产物政策和预加载策略描述符
从该请求读取。适配器先调用 `apply_config_overrides()`，再用 `SessionRequest.from_config()` 构造
请求；已有完整 RuntimeRequest 的调用方直接使用 `SessionRequest(runtime)`。配置缺失或未解析的
产物政策会被拒绝，入口不再接收第二份 cfg、策略实例、descriptor、资源、缓存或 overrides。
预加载描述符在宿主计划解析与会话执行中是同一对象；未预加载的策略继续由 bootstrap 加载。
CLI 和作者工具直接调用既定合同，不探测签名决定是否传递宿主或产物政策。诊断复跑先形成新请求，
用独立 RuntimeHost 执行并在成功或失败后关闭，避免重新进入父请求的串行锁。

准备阶段将政策、策略、运行时能力要求、股票池和 PIT 输入写入 `RunPreparation`。
`RuntimeContext.finish_preparation()` 只允许成功完成一次，并用不可变的 `PreparedBacktest`
替换准备状态；后续代码无法再次取得可写准备记录。应用上下文与计算上下文共享同一个准备结果，
其配置、策略、计划和股票池的读取属性不再各自存储一份业务字段。
计算入口 `run_prepared_backtest()` 只为本次调用创建账户、时序缓存和净值运行时，不重新加载或编译策略。
离线、profile、批量和验收工具也直接使用 `prepare_backtest()` 后执行；已移除
`run_backtest()` / `create_backtest_context()` 混合入口。嵌入式作者 hook 和 single 的补充编译
只在准备边界发生；需要独立上下文的调用方使用 `create_prepared_context(prepared)`。

取消通过 `RunControl` 的明确回调进入计算层，提交准入由输出 owner 调用；宿主资源仍负责执行缓存和并行预算。
应用上下文的请求与执行缓存从已绑定资源读取，不再独立绑定第二份引用。资源准入先于会话内部准备，
`prepare_backtest` 阶段结束后再次检查取消，再进入计算。日志、元数据和诊断继续由应用上下文拥有。
`run_prepared_backtest()` 不取得输出目录锁、不写策略合同/CSV、不绘图，也不提交 generation。
`ArtifactPolicy` 在这个入口只控制内存中的报告明细，`FULL` 也只返回 `RunResult`；行情读取和显式日志仍正常执行。
`BacktestContext` 不再保存延期发布标志。`EngineRuntimeConfig` 和 `EngineServices` 不携带输出路径，
broker 消费调用者注入的 logger，不在引擎入口自行创建输出日志。

会话在计算完成后显式调用 `stage_session_result()`，再收集诊断、输出摘要并进入完成提交；
应用输出锁覆盖这段生命周期。共享 `project_run_result_artifacts()` 从结果写盘与绘图，并返回追加投影耗时的结果。
`SinglePayload` 携带信号、行情和交易表；单股 CSV 从这些表写出，不再扫描可能属于上一轮的平面文件。
低层 `backtest_one_stock(write_outputs=True)` 仍保留独立调用合同；主计算入口始终关闭这个写盘分支。
离线与批量工具自行拥有输出要求，在计算后显式调用同一投影并传入执行时使用的 RunControl。
会话即使不请求金融产物，仍保留运行日志、元数据和诊断；无输出目录副作用的边界是准备后的计算入口。

执行适配器只构造执行请求，执行异常由会话工作流统一发布失败状态；日志、控制台、事件、
失败元数据和警告汇总分别尝试，次生错误附加到原异常，不替换原始执行异常。阶段事件的
`stage_error` 写入同样保留操作异常。已失败的元数据不再重复发布。
完成元数据和 generation 提交成功后，完成日志/通知的异常不回写失败状态；generation 发布
本身仍严格失败并执行原有 abort 协议，发布失败的报告错误也不覆盖发布异常。

manifest 产品的 Web curve 调用链为：

```text
web.library_runtime
-> build V1 session overrides from the manifest-owned snapshot
-> web.execution.execute_web_backtest(...)
-> apply_config_overrides once
-> strategy_execution_port(resolved_config) yields descriptor or trusted-source marker
-> run_backtest_session(SessionRequest.from_config(...))
-> app/runtime bootstrap owns strategy loading and validation
-> SignalDecisionPipeline
-> complete-panel signal batch result
```

Web 的信任检查与会话请求从同一份已解析配置选择策略；隔离 descriptor 的 feature/decision 会话存活至
会话调用返回，退出时仍复核源码。Web 经 session 编排请求并读取已发布的 schema-v2 产物；策略源码的加载、合同校验和语义执行属于
`app/` 与 V1 session owner。Web 不直接调用 descriptor loader、解释器或语义编译器；动态组合由同一
session owner 路由到 `target_weight`，策略库回测与详情采用 `curve`。

V1 有四条策略或组合决策路径；策略阶段统一由已加载 descriptor 的 `StrategyPlan` 承载：

- 信号型 `curve/assess`：要求 V1 session owner 加载的 strategy 通过 `StrategyPlan` 提供
  `compute_features(PanelView) -> FeatureBatch` 和 `compute_signals(PanelView) -> SignalBatch`，返回与
  sealed panel 逐行对齐的一维数组；
- `single`：要求 strategy 提供 `build_single_signals(frame)`，只处理指定单股；
- `fixed_rebalance`：只读取声明式配置的目标权重，不构建信号，也不调用策略
  `build_target_weights(context)`。
- `target_weight`：支持受限的 `curve/assess`；执行 descriptor-owned 无 signal 动态 panel plan，在每个调仓日以
  实际账户 context 生成绝对目标，并于下一交易日开盘经共享 broker 执行。`assess` 从实际 fills 和窗口末
  实际持仓标记生成 ledger assessment source。

动态账户的净值和回撤上限由 `TargetWeightRisk` 读取实际收盘权益并计算。`TargetOrderBook` 通过同一 broker
在下一官方交易日开盘执行有效目标及风险减仓。`curve` 与 `assess` 共用实际订单、成交和持仓。
配置、重试与恢复买入的条件见[目标权重风控合同](../../strategies/templates/reference/target_weight.md#实际账户-navdd-风控)。

rule/factor scaffold 在一次完整 panel DataFrame 上表达 rolling/shift 公式，要求先按
`stock_code`, `trade_date` 稳定排序并使用 grouped 操作；batch helper 只调用一次并写入与 panel 对齐的
`FeatureBatch` / `SignalBatch`。panel scaffold 直接读取 `PanelView`。V1 不存在批量逐股策略 callback、
逐股 DataFrame buffer、隐式 callable 解析、per-stock market-rank 注入或 panel 失败后的回退路径。
Web 与 CLI 使用同一合同；Web manifest 只决定快照所有权，不改变 backtest 路由。

panel 策略通过 `feature_scope` 声明 feature 阶段的状态边界。`stock` 只允许股票内特征，并以完整
panel 中的单股结果对照独立单股输入；`cross_section` 可以读取完整 panel 的横截面状态，不适用单股
等价断言。两种 scope 都必须通过完整 panel 流水线、输入顺序不变和 prefix causality 验证，并保持
输入键、行序与 OHLCV 不变。

活动策略、执行模式和能力实例数由 `tools/audit_module_inventory.py` 从实际 descriptor 生成，
当前数量读取其 JSON 报告的 `counts.strategies`；不在架构文档保存总数副本。
`tests/test_web_strategy_panel_migration_runtime.py` 独立扫描可加载策略并与该清单核对。
信号型 panel 执行完整流水线、输入顺序不变和 prefix causality 验证；`feature_scope=stock`
另外检查单股特征隔离，动态目标程序使用专用的 close-decision/next-open 账本合同。
Web 与 CLI 对同一策略解析到唯一源码；本次合并对同名冲突采用原 Web 版。

列所有权固定为三段：`feature_scope=stock` 的 `compute_features` 只生成股票内派生列，
`feature_scope=cross_section` 可以生成完整 panel 横截面状态；声明式市场源和框架根据
`cross_section_specs` 的所有输出归统一横截面阶段所有，由现有 FeatureGraph 日期节点执行；
`compute_signals` 消费前两段结果，只返回 raw bool 意图及排序分数。策略不得重新计算框架声明输出，
不得在信号阶段回调特征构建器，也不得写 `direction`、最终买卖列、`next_up_limit_ok` 或自行读取
next-open。`tools/retired_panel_path_gate.py` 对这些所有权、已删除 helper、逐股 fallback 和跨模块私有
helper 做静态阻断。

### 3.1 会话状态

- `RuntimeHost.run(request, runner)` 串行执行同进程账户会话，给 runner 提供执行缓存、资源预留和取消控制。
  策略计划由已加载的 descriptor 持有，行情快照由行情准备及对应的读取缓存管理。
- 宿主在资源预留前和调用 runner 前检查取消。重复关闭只触发一次清理，活跃会话在退出时释放预留，
  同宿主嵌套运行会立即拒绝。执行缓存成功清空后才解绑计费，清空失败时缓存仍计入预算。
  宿主记录清理异常，保留原回测异常，并释放显式预留的输入预算。
- `runtime_lifecycle.reset.reset_runtime_state()` 负责显式进程状态重置，逐项尝试所有回调及策略收尾，
  再传播原异常或异常组。
- `BacktestContext` 将宿主取消句柄转换为 `EngineServices.cancellation_check`；引擎只消费零参检查
  回调，不导入应用宿主。共享执行状态机在交易阶段之间检查，动态目标仓位在每日执行与策略决策之间
  检查；信号计算在 feature/market/signal/selection 边界检查，向量化净值在槽位会计与风险处理之间检查。
  已运行的单个计算内核或并行波次执行到边界，不能宣称任意指令点中断或固定取消延迟。
- `CancellationToken.begin_completion()` 与 `cancel()` 原子竞争：取消先发生时拒绝提交；会话在最终
  元数据/generation 提交前关闭取消窗口，后续 `cancel()` 返回 False。关闭宿主仍禁止新请求并在当前
  调用收尾后释放资源，已进入提交的结果不因关闭而变成取消。提交自身失败仍传播原始错误并计为失败。
  取消异常计入 cancelled，其他执行异常即使同时存在取消请求也计入 failed。取消/失败只中止本 run 的
  暂存 generation；取消元数据为 `cancelled`、终态事件为 `run_cancelled`，CLI 返回 130。
- `config.session_config_scope()` 与 `core.runtime_flags` 通过 `ContextVar` 分别绑定当前 session
  配置和 quiet/tag-log flags，不默认回写进程环境。
- `BacktestContext` 为每个 session 独立持有 timing/board/trade-calendar cache、
  `TradeStateRuntime` 和 `NetValueRuntime`；可由调用方显式注入有界 `ExecutionCache` 复用带完整 identity
  的纯节点结果，但不存在隐式全局 `RuntimeCache` 或逐股 price-frame cache。
  engine 所需的净值运行时、logger、run id 和取消检查通过 `EngineServices` 显式贯通。
- `RuntimeHost` 只为执行缓存保留一个聚合 resident hold。`ResourceRequest.cache_bytes` 是运行前预留估计；
  节点结果的真实留存字节在写入、替换、LRU eviction、节点失效和 `clear()` 时同步调整预算，
  不再按历史请求永久占用预算。
- `ExecutionCache` 默认最多保留 128 个节点，节点字节预算仍为 64 MiB；节点数和字节数同时限制 LRU。
  历史 feature/signal 整批缓存、三种旧批次键及恢复/发布接口已删除；特征命中后仍重新执行信号阶段。
  数组长度、列顺序、归属与 bool mask 校验由实际 ColumnStore 边界承担。
  `FeatureStore` 内部可借用该缓存已冻结、独立拥有且 dtype 匹配的只读数组，避免缓存命中后的第二次复制；
  作者 `register()` 仍复制输入，dtype 转换仍生成独立数组。缓存清空或淘汰不改变已返回结果的寿命。
- 共享 feature plan 的输出边界不再整体禁用融合：请求的中间列、export、alias 和多消费者仍是保留边界。
  当缓存未提供或节点缓存身份缺失时可融合同一行的纯算术链；有效节点缓存身份仍走逐节点缓存，保留独立失效与复用。
  融合维持逐算子的 dtype、NaN 和舍入顺序，只减少中间 store 登记与复制，尚不是一次遍历的机器码融合。
  本次源码快照、阶段 profile 和诊断数据保存于 `output/tools/performance_tuning_20261003/`；
  合成特征诊断和离线结果对照不替代 Web27 的真实窗口验收，正式重试仍受 4.5 GiB 启动内存保护。
- `quant_runtime.planning.node_execution` 统一拥有节点缓存身份与批次寿命，`parallel_execution` 按节点 scope
  调度完整股票历史块或安全日期批次。混合 stock/date 策略不再因全局 feature_scope 而把全部特征留在串行区。
  股票任务直接填充预分配的独立输出区间；日期统计通过共享 `core.date_reduction` 一次建立
  分组与广播索引，只打包需要的派生列。原生归约释放 GIL，日期历史补偿状态仍在 barrier 后顺序推进。
  原始作者登记继续复制输入，未知/不安全 kernel 保持串行，失败不转入其他执行链重试，资源预算不绕过。
  原生依赖组合固定见 `constraints-ci.txt`，实际执行任务与阶段计时见 `docs/parallelization.md`。
- 2026-10-04 的依赖升级采用 Numba 0.68.0 / llvmlite 0.50.0，支持当前 Python 3.12 的 NumPy 2.5.3；
  CI 保留 NumPy 2.4.6 以覆盖 Python 3.11。原生后端导入、专项 exact 与作者门禁均须按升级后环境重新验证。
  安装与支持范围见 `README.md`，锁定闭包与依赖漏洞审计仍使用既有 required gate。
- curve/assess 的 panel 执行只为 `feature_scope=stock` 创建完整股票历史分区线程任务；线程任务只执行
  `StrategyPlan` 的 `compute_features()`，所有 `compute_signals()` 都在主进程完整 panel 上执行，不创建逐股信号 kernel。
  第三方策略模块全局状态仍不承诺线程安全。
- `backtest.engine_batch_parallel_common` 唯一拥有 worker 规划、panel/scratch 内存估算、
  `ParallelExecutionPlan` 和资源预留；`engine_batch_parallel_support` 只负责分区资格、股票范围、任务执行和位置合并。
  `engine_batch_support` 在并行路径按需导入两者，分区任务直接提交实现函数，不经 `engine_batch` 私有转发。
  panel source/path/preload 的读取入口由 `data.market_panel` 唯一拥有，`engine_batch` 不再保留未使用的行情转发 facade。
  线程配置由 `engine_batch_support.execute_panel_plan` 一次解析为 worker 数量与自动调度标记；
  planner 只对已解析数量应用阈值和资源预算。内存估算只接收 `panel_frame`，不另传调用方预估字节数。
  `backtest.context.validate_panel_context` 唯一拥有 descriptor/strategy/plan/shared-plan/hook 的 panel
  上下文校验；调用方只指定是否需要信号，共享规则统一抛出 `DataValidationError`，批量入口转为
  `ConfigurationError`。异常转换留在调用边界，规则不按调用方切换提示文案。
  无消费者的 `engine_batch_parallel_plan` / `engine_batch_runtime` 兼容入口已删除。
- `backtest.netvalue.merge` 直接调用 accounting 和 risk artifact owner，并在调用处显式传入
  现金/收盘会计构造器与风控函数；公共合并入口保留，内部不再通过仅转发参数的私有函数。
- run logger 由创建方持有并在成功、早退和异常路径统一关闭；run id 包含进程 id 和随机 nonce。
- session 主链不调用进程级 reset，也没有仓库级 session `RLock`。
- `runtime_lifecycle.reset.reset_runtime_state()` 只用于测试、批任务和显式生命周期边界；调用点持有固定函数清单并延迟导入目标，领域模块没有导入期自注册副作用。
- adapter 可以按自身部署约束串行请求；同进程并发仍要求策略实现不修改模块级可变状态。

<a id="execution-policies"></a>

## 4. 决策与 Engine 合同

真实账户在每个交易日开始先推进 `SimpleBroker` 的结算日期，释放前日买入库存；当日买入是否可卖
继续由原 `enforce_t1` 政策决定。阶段之间检查取消，异常后不会生成当日快照或下一期策略决策；
已中断的账户由会话丢弃，不能解释为撤回已经发生的内存成交。

固定调仓通过不可变 `RebalancePlan` 在开盘冻结目标数量与现金预留，买卖分派到配置指定的开/收盘阶段。
同一时点先卖后买，收盘卖出资金不能支持此前的开盘买入；原本只在调仓日重新计划的行为保持。
动态目标的 `TargetSnapshot` 复制并封存权重与资格集，`TargetOrderBook` 分别处理开盘卖出和买入，
`OpenOrderAttempt` 明确记录两侧完成状态；买入不得越过卖出阶段，执行中不能替换目标，失败阶段不能
从半处理候选继续。当日幂等、跨日重试和冻结剩余数量保持原合同。
信号 broker 继续持有 `pending_exits` 和已成交信号周期；`same_day_exits` 保留原收盘建仓后处理同日退出的
顺序，没有改成新的盘中撮合模型。三种策略意图的寿命各自明确，成交与记账继续共用 `SimpleBroker`。

`SignalDecisionPipeline` 是唯一调用批量策略与 TopN 信号处理的组合层。engine 接收：

- `RunSpec`：日期范围；
- `EngineSpec`：engine id、显式 `CalculationPolicy`、已准入的操作能力、受限 runtime config 和可选策略合同；
- `Decision`：信号选择或目标权重；信号决策直接携带 `SelectionBatch + QuoteStore`，目标权重决策
  也携带同一种只读 `QuoteStore`；
- execution/risk policy；
- run-scoped services。

会话入口在资源准入前解析 `ResolvedExecution`，经 `SessionRequest.execution` 传入 `RunPreparation`，
`finish_preparation()` 将同一对象交给 `PreparedBacktest.execution`；显式提供的解析结果先校验配置与声明一致。
它声明 `data_scope`、decision kind/source、account model、calculation kind、report kind、API version 和操作支持。
准备阶段拒绝未支持的模式/模型组合；执行前继续检查
策略计划、时点、风险及能力兼容性。路由读取准备结果，不再次从可变 cfg 的 engine/run_mode 推导。
旧模式是配置适配入口，内部计算请求不含报告选择；报告需求由 orchestration 消费。

策略股票池在启用历史 ST 过滤或使用 PIT 时，`PreparedBacktest` 冻结买入资格要求，并在
`EngineRequest` 的 runtime config 中传给执行层。请求装配校验 `QuoteStore` 的资格列和行数，
风控回补复用同一要求检查成交日的布尔资格。固定权重配置与单股入口使用各自的数据合同。

`backtest.engines.contracts.ENGINE_DEFINITIONS` 单一声明六个 engine id、decision kind/source 和逐模式
`ExecutionProfile`，不依赖具体引擎。`registry.ENGINE_REGISTRY` 将同一份不可变 definition 与惰性 factory
绑定；准备上下文只依赖政策定义，不能经工厂回到执行层。supported modes、requires-strategy、
execution kinds 都从政策派生。registry 及 profile 映射构建为
`MappingProxyType`，不扫描目录、环境、安装包或 entry point，也没有 `register_engine()`。配置组合层
把同一冻结 registry 元数据传给 `core.config_validator`，发布验证与编排层不维护第二份 ID 白名单。

内置 `EngineCatalog` 在模块加载时冻结一次，供配置检查、作者预检、执行器选择和诊断子会话复用。
`EngineRegistration` 将 definition 和延迟工厂配对，能力字段直接从 definition 读取。
`run_backtest_session(..., engine_catalog=catalog)` 支持显式传入静态目录。

账户类别只说明金融模型。`ExecutionProfile.supports_reentry_rebalance` 默认关闭，当前只在两个现金
槽位预设的 curve 模式显式开启。准备阶段检查用户请求；装配阶段将声明与执行器公开的实现能力校验，
实际请求还携带本轮准入值。新现金槽位实现不能仅凭账户类别获得此操作，行为正确性继续由槽位专项验证。
复权安全检查消费 `ResolvedExecution.calculation`，最低佣金提示使用已声明账户语义。

作者投影是数据消费者：宿主向 `RuntimeEnvironment.standard_v1(execution=...)`、带引擎作用域的
`capability_payload` / scaffold 及公开作者合同显式传入解析结果，作者模块不再查询引擎定义或工厂。
裸能力目录仍支持不绑定引擎的查询；提供 engine/mode 标签时必须同时提供一致的 execution。
CLI、Web 和 Strategy Lab 在各自入口完成解析，策略模块的公开计算接口及 canonical 命令保持。

Web 的 `StrategyExecutionPlan` 由解析结果和部署隔离方式确定 session roles；内存预留、实际会话
创建及关闭消费同一计划。worker 在创建隔离会话前复验声明版本、模式、角色和会话集合，并将已验证的
执行值送入标准 session，可信 worker 也通过 canonical 子进程传递并复验冻结政策。展示、登录和产品开放
范围仍归 Web 所有。新 run_metadata 和 summary 携带 execution_profile，
有效性检查拒绝它与固定请求政策不一致；旧 summary 的解析只留在工具边界。

产物要求直接来自 `ctx.execution`。执行与发布边界检查结果类型及身份；FULL generation 的必需文件
缺失时终止发布、清理暂存并保留旧 current。不能根据实际结果缺少字段反向降低必需产物要求。
`core.execution_policy` 定义动态目标权重的交易时点与账户约束，供配置校验和运行预检共用。
CLI 和 Web 作者入口通过 `backtest.engines.contracts.build_target_weight_overrides()` 生成配置覆盖，
保留选定的同类 engine id、冻结政策与原有冲突拒绝。运行预检复验实际准备好的执行策略。

新增复用现有决策/账户合同的预设时，声明新的 engine id、`EngineDefinition` 与 factory 注册，并补充
该预设的行为测试；公共消费者无需新增名称分支。若向 Web 开放，仍须在 `ENGINE_LABELS` 显式登记
展示文案与产品范围，参数和模式能力继续来自上述政策。新决策或账户语义需扩展对应合同与实现，
不能借用已有名称绕过兼容性校验。此扩展方式保留静态装配，不引入目录扫描或运行期插件注册。

`compose_engine()` 保留稳定入口并执行 registry lookup 与 factory identity 校验。`fixed_rebalance`
只接受 `curve`；非法 mode/engine 组合在准备时失败。`legacy/slot/slot_broker` 使用 vectorized preset，
`broker` 使用账本 preset，`fixed_rebalance` 使用配置目标权重 preset，`target_weight` 使用策略目标权重
账本 preset。`target_weight` 以 `after_close -> next_open` 和 T+1 运行 `curve/assess`，支持策略声明的实际账户
净值和回撤上限。其账户引擎始终返回实际 fills、净值和持仓。`assessment_projection.project_ledger_assessment`
随后为 `assess` 生成交易段与摘要，复用同一计算结果。严格开盘可交易性只使用开盘阶段可用信息；
日成交量参与率因依赖日终量而明确拒绝。factory 内部才导入具体 preset，
registry import 不加载可选 engine。preset 通过 `SegmentAssessmentSource` 或
`LedgerAssessmentSource` 显式声明评估输入；evaluation 不读取配置中的 engine 名称。目标权重解析、
行情装载和 decision 构建分别是 `fixed_rebalance` 与动态 `target_weight` 的显式领域逻辑。

`CalculationPolicy` 保留四种账户模型：single-stock、close-returns、cash-slots、shared-cash。
`legacy` 曲线聚合收盘收益，`slot` 曲线聚合现金槽位，`slot_broker` 曲线增加槽位账本；三者的旧 `assess`
均使用 segments 计算和 signal-assessment 报告，不会被重构升级为实际账户模拟。
`broker/target_weight` 使用 shared-cash ledger，曲线和账本评估复用相同计算政策；
`fixed_rebalance` 使用 shared-cash rebalance。vectorized preset 由显式政策选择记账与账本产物，
不按 engine 名称或 run mode 分支。`slot_broker.execution_kinds` 因此准确派生为
`{"vectorized", "ledger"}`，分别覆盖其评估和曲线结果。
本轮解析值附在 `RunResult.diagnostics.values["execution_profile"]`，已有 CSV 与 payload 金融口径保持。

## 5. 结果合同

`run_prepared_backtest()` 返回 schema version 2 的 `RunResult`：

- `identity/request/diagnostics/timings_sec/provenance/duration_sec` 是 run 级事实；
- `CurvePayload` 持有 decision artifacts、equity curve、metrics 和 execution；
- `AssessPayload` 持有 summary、decision artifacts 和 execution；
- `SinglePayload` 持有单票 frame；
- `VectorizedExecutionArtifacts` 显式持有 trading/processed frames、交易段、风控和成本表；
- `LedgerExecutionArtifacts` 显式持有 orders、fills、risk orders/fills、rejections、daily state 和
  position snapshots；`backtest.result.contracts.merge_ledger_rejections` 统一合并普通未成交订单和
  shadow rejection，`portfolio_rejections.csv` 是其独立审计投影。
- `RebalanceExecutionArtifacts` 显式持有权益、订单、成交、日状态和持仓。

读侧按 payload/execution 类型收窄后读取字段。运行结果不再使用可选容器、反射 accessor 或
`DataFrame.attrs` 传递账本事实。

<a id="panel-ownership"></a>

## 6. 热路径与缓存

```text
SignalDecisionPipeline
-> engine_batch.run_backtest_all_stocks()
-> data.market_panel.read_price_panel()
-> PricePanel.from_frame() + PanelIndex + ColumnStore
-> strategy.compute_features(PanelView) -> FeatureBatch
-> optional array-native market features / cross-section transforms
-> strategy.compute_signals(PanelView) -> SignalBatch
-> build_selection() -> SelectionBatch
-> DecisionBatch(SelectionBatch, QuoteStore)
-> VectorizedPreset | BrokerPreset | FixedRebalancePreset
-> netvalue / ledger execution
-> RunResult
-> result/artifact DataFrame projection
```

- 数据源、交易日历和股票池函数显式接收 `cfg`；运行时从 panel 同目录或显式环境覆盖读取
  `trade_calendar.csv` 和 `stock_basic.csv`，不调用 TuShare，也不从已加载 panel 推导日历。
  指数行情优先使用 `LOCAL_DATA_DIR` 中的测试 fixture，否则由 AkShare 在线读取。
- engine 只接收受限 `EngineRuntimeConfig`，不调用 `get_config()`。
- 配置中没有旧/新热路径选择器；curve/assess 只有 panel-native 生产路径。
- mode-specific 重依赖延迟导入。
- 初次 DataFrame 规范化和声明式外部数据对齐后，策略、市场特征、信号 finalization、可成交预检、
  TopN 和组合执行通过只读数组及行位置传递；热路径不构造逐股 `price_frames` / `signal_frames`，
  不做 split/concat/merge 往返。DataFrame 只在结果、指标和 artifact 边界按需投影。
- `ArtifactPolicy.NONE` 不创建 daily summary、selected、candidate 或 backtest-summary DataFrame；
  `ArtifactPolicy.FULL` 在组合执行完成后才做这些投影和写盘。是否执行引擎只检查
  `SelectionBatch` 长度，两种 policy 的成交、费用、现金、持仓和净值必须完全一致。
- TopN 先用主排序键 `argpartition` 保留候选边界和完整并列组，再对小集合执行稳定多键排序；
  非有限值仍排在有限值之后，最终 tie-break 仍是 panel 的规范 stock/date 行序。
- panel 行情在单次 run 内由 `PricePanel` 持有；`ColumnStore` 拒绝覆盖 key、OHLCV、框架信号列或
  已登记派生列，并把数组封为只读。`QuoteStore` 复用同一 `PanelIndex` 提供 stock/date/next-row
  位置查询，vectorized、broker、allocator、netvalue 与 fixed-rebalance 不再接收逐股行情字典。
- E06 的输入与借用边界由现有 `core.panel_storage`、`quant_runtime.row_space` 和 typed stores 拥有。
  外部 DataFrame 在 PricePanel 边界复制；映射 snapshot 继续以只读 memmap 进入原租约流程。
  `load_and_seal_panel()` 返回计算好的内存字节数，数组执行不再持有仅供估算内存的 DataFrame；
  并行调度只接收非负整数的字节数，旧 frame 参数和未知估算回退已移除，内存门槛未放宽。
- 共享策略执行使用 `RowSpace.from_panel()`，在同一 PricePanel 内取得同一 RowSpace 对象，位置数组
  与 PanelIndex 为同一数组；默认全体可用 mask 是只读标量的广播视图，不新增按行常驻缓冲区。
  因子输入通过相同 PanelIndex 构造算法建立布局，保留原 int64 id；策略布局保留 int32 id。
  日期集合在索引内复用，资产/日期查询是索引视图，避免为每一行建立 Python tuple/dict 条目。
- `with_horizons()` 复用基础索引，精确匹配日历上的目标日期与股票键；缺目标行情记为 -1。
  RowSpace.identity 的 schema 2 包含布局、掩码、日历与目标映射内容；因子评估对同一 RowSpace
  直接复用，对不同实例仍校验完整身份，不能只凭相同主键接受不同资格或可用性政策。
- `PanelIndex.identity_hash` 使用 schema 2 的数组字节、dtype 和实际排列，生产节点缓存消费该身份。
  旧“股票/日期集合加 offsets”的摘要不能继续产生缓存命中。
  `NodeCacheKey` 的字段与序列化协议保持，冻结依赖后计算一次 digest；后续字典查找不重复序列化。
- 作者登记的数组仍复制；内部已封存 FeatureStore 输出经专用入口借用到 panel ColumnStore。
  只读 view 若有可写 ndarray/bytearray 父存储仍被借用入口拒绝。typed store 的 memory_bytes 对切片
  计入完整底层存储并去重，既有节点缓存的发布/清空事务和 snapshot 租约计费逻辑保持。
- `data.incomplete_ohlcv` 是读取和构建边界唯一的不完整必需 OHLCV 策略 owner。默认 `drop_warn`
  在丢弃前生成结构化、确定性诊断；`reject` 遇到任一不完整行失败；全部行无效在两种模式下均失败。
  诊断进入 DataFrame attrs，panel builder 的聚合输入/保留/丢弃计数及有界样本进入相邻 manifest。
- `backtest.netvalue.merge_processing` 通过显式 cash/close/risk callable 接收 accounting owner；
  `merge.py` 不再用运行时 `setattr` 改写模块全局。PIT、risk accounting、daily snapshot 和 Web
  projection 都在各自 owner 中完成，再在稳定 artifact schema 边界投影。
- metrics trade projection 由 prepare、普通交易窗、stop-loss 状态机和结果投影四段组成；
  summary 纯计算位于 `backtest/metrics/engine_metrics_stats.py`，顶层交易构建不再持有长状态机。
- slot-broker risk fills 通过延迟 facade 进入专用投影模块；strategy fill replay、每日目标仓位、
  风控原因和单笔 delta 分离，影子现金/股数由统一状态迁移更新。
- direct broker 的买卖、风险和结果 owner 共享只读 `PriceMeta` 和最小 `BrokerExecutionState` Protocol；
  限制条件拒绝只追加订单审计，不改变现金、持仓或 fills。accepted order 仍由 `SimpleBroker` 原子更新
  现金、持仓、手续费和 fills；`BrokerResultProjector` 再按 typed `RiskOverlayResult` 投影风险账本，
  runner 固定执行 open sell -> open buy -> close sell -> close buy -> intraday/window close。
- batch orchestration 必须使用唯一受支持的 `panel.source=parquet`、同一 strategy/session descriptor 和两个 panel-native
  hooks；缺任一前置条件会明确失败。横截面 rank/aggregate 在已登记 feature 数组上按位置计算，之后
  统一进入 `SignalBatch`、`SelectionBatch`、TopN 和 `DecisionBatch`。旧 worker、backend plan、
  `MarketDataView`、逐股收集器、通用 runtime/price cache adapter 和旧 panel runtime 已删除，并由
  `test_retired_panel_paths.py` 与 `test_web_strategy_panel_migration.py` 防止恢复。
- 多策略批量入口 `tools/multi_strategy_backtest.py` 调度有界常驻 worker，每个 target 仍使用独立策略和账户。
  timeout/Ctrl+C 清理所属进程树；结果逐项进入 SQLite 账本并追加摘要 CSV，schema-v2 checkpoint 只保存计数。
  默认 `ArtifactPolicy.NONE`；共享范围仅限原始行情和索引，具体生命周期与恢复见[并行化指南](../parallelization.md)。
- rolling allocator 由 `AllocationInputs`、`AllocationState`、`AllocationDiagnostics` 明确区分
  只读输入、slot/candidate 状态与计数；`AllocationTransitionOwner` 按原始候选顺序执行递延、约束、
  segment 写入和单 slot/单交易日迁移，`AllocationResultProjector` 统一投影 frame、诊断和约束摘要；
  facade 只准备输入/行情并编排进度。

### 6.1 Panel 数据身份与冻结快照

稳定 panel identity 由 `dataset_id`、`content_sha256`、`semantic_fingerprint`、
`source_config_hash` 和 canonical manifest hash 组成。运行时返回的 `manifest_sha256` 是 canonical
manifest hash；`READY.json` 的 `manifest_file_sha256` 和 benchmark spec 的
`panel_manifest.sha256` 才是 manifest 原始字节 hash。`content_sha256` 是 Parquet 文件字节 hash；
`semantic_fingerprint` 去掉内容 hash 和 volatile provenance 后描述 schema、覆盖范围和构建语义，
不是逐行逻辑数据 digest。`dataset_id` 绑定 semantic fingerprint 与内容 hash。

`created_at_utc`、`path`、`output`、`manifest_path` 和 `provenance` 只用于溯源，不参与稳定 identity。
同一逻辑数据换目录或只改变生成时间时 identity 不变；重新编码导致文件字节变化时 identity 会变化。
日常 flat `data/panel_cache/stock_daily.parquet` 是可变 cache；snapshot root 的
`versions/<dataset_id>/stock_daily.parquet` 才是明确冻结版本。

普通 session 的 compiled plan 使用 `verify_content=False`，只读取当前 schema-v3 manifest 或 READY/current
身份，不会每次扫描整个 panel。schema-v2 或缺少 nested `source_config` 的旧 manifest 只能作为
metadata fallback 并发 warning；不能 freeze 或进入 strict validation/benchmark，必须先重建。manifest
缺失、schema/覆盖范围无效以及 schema-v3 已声明稳定字段与 canonical 推导不一致时，普通运行只发
warning；strict validation、freeze 和 benchmark 仍 fail closed。snapshot 的 READY/current/manifest/size
不一致也仍 fail closed。
panel build、snapshot freeze、snapshot activate、promotion/sealed 的正式 strategy validation 和 benchmark
`verify-inputs` 执行完整内容 SHA-256。SHA-256 只用于回测可复现性、版本追踪和缓存完整性，不是
恶意篡改防护；项目不引入签名或 HMAC。

snapshot freeze 先在 `<root>/.staging/<uuid>` 写完整 panel、manifest 和 READY，再整体 rename 到
`versions/<dataset_id>`；activate 先完整校验内容，最后原子替换 `current.json`。失败不会暴露 staging，
也不会改变旧 current。当前工作树已具备该能力，但 `data/panel_snapshots` 尚未形成正式冻结版本。

### 6.2 可选运行时导入边界

- `legacy + curve` 黄金路径不得加载 broker preset、slot-broker 账本投影、现金执行、
  fixed rebalance、single 或 assess 专属模块。
- 可选 engine 的包级公开 API 使用惰性导出；共享模块只允许在确认进入对应行为分支后导入
  可选实现，不能通过 `__init__.py` 重导出把整套实现带入默认路径。
- `tests/test_runtime_import_footprint.py` 运行真实离线回测并检查禁入模块；V1 本地模块数量上限
  唯一定义在该测试的 `LEGACY_RUNTIME_MODULE_BUDGET`，迁移依据也在同一位置维护。
  `assessment_projection` 保持惰性且不进入 legacy+curve footprint，后续预算仍只允许降低。

## 7. Web 与输出

`web/execution.py` 调用 session facade，只接受 `RunResult`。`web/exporter.py` 从显式
payload/execution 生成净值、交易、订单、持仓和 market-state JSON。CSV 输出由
`backtest.reporting.write_run_result_outputs()` 统一投影，并返回本次实际写入的精确路径集合。

每日持仓投影由 `web/export_holdings.py` 保留稳定入口并负责 execution 分派；内部
`web/holdings/common.py`、`slot_like.py`、`broker.py` 和 `target_weight.py` 分别拥有共享规范化/账户汇总、
slot/legacy processed-frame、ledger snapshot/fill，以及动态目标/实际账户投影。动态 payload 以
`portfolio_mode=target_weight` 和版本化 `dynamic_portfolio` 将目标、实际仓位、现金、偏离与拒单原因分开，
不把目标表伪装成持仓表。实现模块保持单向依赖，
不通过包级 compatibility re-export 暴露内部 helper。

命令行大批量执行由 `tools/_support/strategies/strategy_batch_runner.py` 持有有限 worker 进程；
`strategy_batch_ledger.py` 以任务行为单位持久化源码身份、状态和结果，schema-v2 checkpoint 只投影计数。
`strategy_batch_worker.py` 从父进程管道接收冻结配置，每项通过既有 `prepare_backtest` / `run_prepared_backtest`
执行独立策略与账户；不注入跨策略特征缓存。`data/batch_panel_inputs.py` 显式拥有只读行情映射及租约，
经 `BacktestContext.market_inputs` 进入原 panel 准备边界，复用既有 `PanelHotStore`，标准配置仍为 parquet。
无 PIT/声明式附加数据的输入可直接复用封存行情与目录注解；需要逐项对齐时复制原始输入，再走既有对齐与封存流程。
映射留存受字节/数量预算约束，磁盘默认最多 16 种输入视图，额外形状仍通过 canonical Parquet reader 执行。
这些资源只覆盖受信本地批量任务，不能替代 Web 任意代码隔离或改变作者公式所有权。

策略库元数据与运行时边界分别由以下 owner 管理：`web/library_metadata_contract.py` 负责本地源码
identity、目录边界和描述 manifest 的 schema/hash 校验；`web/library_metadata.py` 保留目录级 facade，
`web/library_runtime.py` 保留单策略执行、缓存 identity、日期预检和失败状态发布。
批量提交统一进入 `web.library_queue_runtime.submit_library_backtest`。Web 查询和取消按 SQLite 队列的 task id 定位，
维护互斥响应直接从同一个队列读取活跃任务。

Web API 使用 `web/backtest_queue.py` 在同一 SQLite task store 中持久化独立 task id、有限队列和
跨本机 WSGI 进程的 worker 槽位；排队及运行请求均与维护任务互斥。同一策略不能重复入队。
过期任务由 `SQLiteTaskStore` 在准入和槽位事务中核对。队列通过 `SharedProgressState.start_task`
注册排队租约，并在同一事务内检查维护互斥、容量和策略去重。等待重启期间阻止新请求入队。
`web/library_queue_runtime.py` 调度 `web/library_worker_process.py` 的独立子进程，并按请求输入顺序
提交结果；`web/library_worker.py` 在同一请求内复用基础配置、股票列表和一个有界 RuntimeHost。
进程消息由 `web/library_worker_contract.py` 的 version 1 setup/job/shutdown/result 合同拥有，编码和接收
均校验版本、字段、日期、预算及有限数值；重复 JSON 键和非有限 JSON 常量被拒绝。子进程拒绝 task 不匹配
及重放 job，父进程验证结果的 task/job/name 后才消费文件。队列通过 `LibraryWorkerHandle` /
`LibraryWorkerFactory` Protocol 调度；worker 通过 `TaskLease.worker_binding()` 与
`SharedProgressState.attach_worker()` 传递所有权，使用公开的 `run_library_strategy` / `publish_library_failure`
执行和发布失败。状态存储通过 `task_store` 暴露，租约导出和重新附着都检查当前 owner。
Codex 和回测队列共用 task store 的取消事务。事务核对 task id 和调用方权限，保留原心跳时间，包括
时间戳只保存在 SQLite 列中的旧记录。回测队列在事务内先将已过期的任务记为执行失败，再处理活跃任务的取消。
业务通过 state 读取任务，预算、幂等与终态更新通过 `TaskLease.mutate()` 进入已有 owner 事务。
Web 请求和交易日自动回测在所属进程结束后共用 `WebBacktestQueue.finish()`。该入口通过
`TaskLease.finalize()` 在同一写事务内检查租约、读取取消标记、保存终态及清零活动 worker 数。
后台进度由显式任务租约写入。Codex 保存或安装后的元数据更新在同一事务内核对已结束的任务 ID。
Codex 正式回测与实验通过 `web/domains/codex/execution/worker_process.py` 启动同一种 worker。父端统一结束进程树和关闭管道。
具名沙箱先登记再启动，进程启动或写诊断报告失败也会确认回收。策略生产、追问和诊断共用内存等待与取消检查。
追问的 FIFO/序列与队列上限仍由业务回调判定，存储 owner 执行原子的行更新；隔离恢复先按原顺序
删除具名容器，再在事务内核对 owner 与名称并清除 pending 标志，冲突不提交空事务。
每次策略执行仍使用新的 session/context，worker 不跨请求复用，每项结束收集循环引用。
策略库默认 1 个 worker、6 GiB 进程预算，内部线程为 1；只有外层上限为 1 时才接受显式内部线程配置。
`web/worker_memory.py` 读取 Windows 可提交额度；准入同时保留物理启动余量与完整 commit 预算，
未知 commit 回到完整物理预算。父进程监测进程树 RSS、私有 commit、Windows 历史峰值和持续系统压力，
结果中的 `worker.memory` 记录用量与峰值。内存未知或预算不足时不启动新进程，
超时和取消均清理所属进程树，清理完成后释放槽位及维护互斥。配置与 API 见 `web/README.md`。

策略分析助手的模型会话身份、诊断结果和回复状态由 `web.strategy_assistant_store` 写入。
各项写入使用 `TaskLease.read_owned` 在同一事务检查租约时效与所有权，并核对在途任务和取消状态。
请求编号在 `reserve_turn` 的写入事务内复核。请求已登记时返回已有会话，只有成功登记新请求才启动模型。
诊断下载使用已登记在回复中的结果。请求去重清单负责调度。
每轮 SDK 桥在处理诊断回测前关闭，任务退出统一释放持有的租约。

两段导出保留：`execute_web_backtest()` 先调用 `export_run()` 写本轮 Web 数据，随后
`_run_single()` 在有效 task lease 内保存策略 CSV 并发布正式 immutable generation。
取消请求与 publication 的 owner 检查在 SQLite 事务内排序；过期或已取消 owner 不能更新正式缓存。
成功的历史 generation 不因当前源码或配置变化失效；版本差异单独展示，artifact schema/hash 校验继续 fail closed。
激活发布和只记录尝试共用暂存、校验与安装。目录、详情、健康检查和缓存管理通过
`web.cache_generation.read_web_cache_state()` 绑定同一次激活的当前代与最近尝试。管理检查复核磁盘上的
manifest 与产物。激活时尝试记录随 `current.json` 原子提交，独立尝试文件用于未激活记录和摘除指针时保留历史。
失败发布的兜底清理在策略目录锁内比对代次、manifest 哈希与激活 ID，同一代重新激活也能保护新指针。
这些 owner 不复制 catalog/detail/health 或 schema-v2 缓存语义，也不提供不可信策略沙箱。

策略库洞察实现位于 `web/insights/`：`metrics.py` 负责派生指标，
`strategy_analysis.py` 负责策略/市场态分析和增强比较，`holding_review.py` 负责持仓交易复盘，
`health.py` 负责源码与缓存健康状态。四个模块由 `server.py`、任务 owner 和报表入口按职责直接
调用；生产包不存在聚合 `web.library` facade，也不通过 compatibility re-export 暴露第二套实现。

Web catalog、详情、缓存身份、健康检查和执行均使用发布配置声明的源码。仓库策略引用统一库模块，上传包可声明包内相对路径。发布和部署执行信任是两个不同的决定。运行时按条目的配置和源码
进入对应的统一执行路径。活动 Web 产品源码不定义或调用 `_add_features()`、
`_add_market_source_features()`，不暴露逐股批量信号函数，也没有信号阶段特征回退。2026-08-07 使用
本地 Parquet 的有效窗口 `2026-01-01..2026-07-22` 经真实
`web.library_runtime._run_single -> web.execution.execute_web_backtest` 链隔离复测，结果为
`21 completed / 0 failed / 0 config_failed`。

### 7.1 Web maintenance and artifact publication

维护路由直接调用 `web/maintenance_data.py` 和 `web/repository_update.py`，
分别执行固定的数据/panel 任务与 GitHub fast-forward 更新，
`web/strategy_admin_service.py` 负责校验、安装、覆盖归档和可恢复删除策略，
`web/maintenance_common.py` 保存共享任务原语。`web/request_security.py` 为 admin、策略 config、cache 删除、
日志、run-event、回测启动和状态 API 提供同一授权并禁止缓存
边界：默认要求 loopback 绑定、loopback 调用与 loopback 请求 Host，对外绑定或经反向代理对外服务
必须配置 `WEB_ADMIN_TOKEN`。TLS 反代用 `WEB_PUBLIC_ORIGIN` 显式声明公开同源，授权不信任代理转发头；
浏览器敏感请求还可来自 `WEB_CORS_ORIGINS` 显式 allowlist。Vue 会话 token 保存在 session storage；
前端 bundle 与 CSP 合同由构建门禁锁定。该边界不提供通用命令或任意文件 API。
策略上传的 AST/合同检查只是可信管理员代码的静态风险筛查，不是沙箱；上传策略执行时继承 Web
服务进程的文件、网络和凭据权限，因此 token 等价于代码执行凭据。远程维护要求 TLS 或受控 VPN/
可信反向代理、高熵 token、限速和受保护审计日志；不可信代码执行不在当前产品边界内。

回测/维护进度、owner lease 和互斥记录由 `web.tasks.progress` 持久化到本地 SQLite；
队列调度器与独立 worker 只通过
`TaskLease` 写状态，策略状态读取必须携带提交时返回的 task id，不存在无 task id 的全局进度 API。
该存储服务本地审计、stale-owner 恢复和写入所有权检查，
不把线程并发解释为策略隔离。development 限制 loopback，启用 threaded Flask 并固定
`use_reloader=False`；production 拒绝 debug、短 token 和 dev frontend，使用 Waitress，线程数由
`WEB_THREADS` 控制（默认 4、范围 1 至 64），并清除不可信代理头。同机外部 WSGI worker 共享
`WEB_TASK_STATE_DB` 时由 SQLite owner lease 和事务互斥协调；跨主机协调以及不可信策略的文件、网络、
凭据和资源隔离只能由部署层独立进程、容器或外部服务提供。SQLite、静态检查、线程池和 owner lease
均不是策略沙箱。

Codex 项目任务使用提交后结束回合的串行回测协议：宿主机保存源码快照并确认提交，
释放项目会话进程树后执行固定条件回测，再恢复同一线程提供反馈。待执行请求及已提交结果
保存在不可由项目代理写入的宿主机日志中，通过 `request_id` 去重；恢复先处理待执行请求。
内存未知或不足时在任务总时长内排队，保留源码快照且不消耗策略修复次数。
项目会话和正式回测各自的进程树内存上限、准入余量及取消/租约保护继续生效。

V1 后端 writer 在写入点返回包含 physical path、stable relative path、catalog key 和 required 的
`ArtifactSource`。`ArtifactSpec` 冻结 owner、schema、writer/reader、generation rule、media type、
受限 exact/template path rule 和 cardinality；路径只正向验证显式 key，不再决定语义。生产
`app/`、reporting/runtime 和 Web 主链不调用路径反推 adapter。

写盘产物继续使用 `v1-schema-v2` release 隔离目录：先写 `.staging/<run_id>`，校验
key/path/cardinality/catalog/schema/size/hash，写入 `manifest.json` 与 `READY.json`，再 rename
为 immutable `generations/<run_id>`，最后原子替换 `current.json`。reader 会同时验证
manifest/READY/current 身份、协议版本和文件 hash；旧 READY generation 可用显式管理命令回切。
`activate` 只证明既有 generation 的 reader/writer、hash 和 current 指针原语；它不切换旧代码、依赖、
配置或 schema，也不是完整 release rollback。完整回滚证据属于独立的发布流程。
本轮没有改变 manifest shape、`GENERATION_PROTOCOL_VERSION=1` 或 `RELEASE_ID=v1-schema-v2`。

工具显式调用 `project_run_result_artifacts(defer_publish=False, ...)` 在 reporting 完成后发布
`scope=run_result_only`；application session 延迟到
run metadata、compiled plan、research audit、robustness 和 artifact manifest 全部完成，再发布
`scope=session_complete`。协议失败时 session fail closed，旧 current 不变。完成后仍会追加的
`run_log`/`run_events` 是 `external_append_only`，不进入 immutable generation。

Web strategy cache 已在每个 `strategy_library/published/<name>/web_cache/` 下切换到同一
`v1-schema-v2` generation 协议。成功、无信号和失败结果都原子发布；reader 固定一次逻辑读取的
generation，只读取 manifest 登记文件并拒绝旧平面 cache fallback。当前产品运行的 `failed` 或
`config_failed` generation 会替换 current 指针并遮蔽同配置旧成功 cache，catalog/curve 不再把旧成功
显示为本次成功。2026-07-16 已完成 14/14
真实策略全量重建与严格健康检查，耗时 `1085.47s`、generation 总大小 `25,261,630 bytes`、
进程树峰值 RSS `8,317,964,288 bytes`。READY generation 的显式回切只验证 cache reader/writer
原语，仍不能替代独立的旧 release rollback 验收。

2026-07-24 的 Web 产品 V1 clean release 已完成独立验收：最终候选
`82817a77f8b8a3ecf6b310732ca99efcfee9a28e` 在 clean worktree 下通过 full quality
gate、14/14 Web cache 重建、`legacy + slot_broker` 两个产品 engine 的真实数据 A/B，
以及旧 Web release rollback drill。该结论只覆盖 Web 策略库产品面；历史五引擎 formal
历史全引擎 release protocol 仍作为归档证据保留，不因本产品验收而改变。

## 8. 验证边界

- 架构：`test_import_boundaries.py`、`test_layer_ownership_boundaries.py`、
  `test_panel_native_contracts.py`、`test_panel_native_index.py`、`test_panel_native_selection.py`、
  `test_panel_native_quote_store.py`、`test_retired_panel_paths.py`、`test_artifact_generation.py`、
  `test_engine_registry.py` 和 `test_run_protocol_artifacts.py`。
- 运行时依赖：`test_runtime_import_footprint.py` 对真实 `legacy + curve` 路径执行可选模块禁入和模块数量预算门禁。
- LLM 策略生产能力：`tools/llm_authoring_gate.py` 是永久门禁，以确定性自动化代理验证 rule、factor、
  panel scaffold/template 仍能生成并执行当前 `strategies.api` 合同，capability 与作者文档不教授已退役
  surface，`backtest/validate/capabilities/fields/scaffold/check` 六个 canonical 命令和结构化 worker
  artifacts 保持可用，并至少完成一轮真实 offline V1 回测。它不依赖外部模型的随机输出；验证的是 LLM
  所依赖的模板、契约、反馈和工具闭环。`run_curated_regression.py --group gate` 与
  `full_quality_gate.py` 必须持续包含该步骤；full gate 只在该步骤使用 `--skip-offline-smoke`，因为随后
  固定单独运行同一真实 offline smoke。未来版本可以增加 profile、命令或能力，但不得删除既有集合、
  缩小测试面、用 mock 替代真实引擎阶段或恢复旧兼容合同来使门禁通过。
- 正确性：`required` 集合运行 `tests + web/tests -m "not external_evidence"`、离线 baseline 和不低于 75%
  的全局语句/分支联合覆盖率；外部验证测试带 `external_evidence` marker，由独立
  `additional` 定时/手工工作流运行，不参与普通产品 push/PR 结果；
  `config/coverage-groups-v1.json` 当前审计 371 个 tracked 或未忽略 untracked 产品文件，其中 315 个唯一
  归入六组，56 个 generated、Web 快照或 Web 测试文件具名排除。2026-08-07 fresh
  statement/branch/combined 为 `27247/31876 (85.48%)`、`7666/10870 (70.52%)`、
  `34913/42746 (81.68%)`，活动 overall floor 为 `84.70 / 70.30 / 81.05`；策略组实测
  `83.98 / 65.30 / 79.34`，floor 提高到 `83.80 / 65.10 / 79.10`。PIT、目标权重、行为因果性、
  trade segment 和不完整 OHLCV 均有直接契约测试，不再靠排除获得覆盖率。
- 策略迁移：`test_web_strategy_panel_migration_runtime.py` 固定 78 个直接定义的源码 owner、模式/能力实例计数，以及
  73 个信号型 panel 策略的完整流水线、输入顺序不变和 prefix causality；动态目标仓位由专用账本回归覆盖，
  并仅对 `feature_scope=stock` 执行单股特征隔离；`test_retired_panel_paths.py` 固定无逐股
  fallback、无旧 helper、无跨阶段回调和框架列所有权。真实 Web 21 策略 smoke 是数据支持的运行证据，
  不替代这些确定性合同测试。
- 类型：V1 合同和渐进 Mypy 分别由 `config/mypy-v1-contracts.ini` 与 `config/mypy-v1-progressive.ini` 界定范围。
  渐进检查覆盖净值、现金账本、共享风控执行、Web 队列和任务存储等模块。
- 维护性：纳入审计范围的代码执行 1200 行/复杂度 30 硬红线。超过 500 行的文件和超过 15 的复杂度计入汇总告警。
  Codex 策略生产面（具体策略、`strategies/authoring/**`、`strategies/templates/**`、
  `strategies/static_check.py`、策略 schema/protocol、canonical authoring/runner 工具和专项测试）
  优先保证策略表达、能力组合与检查完整性，不受 size/complexity 棘轮；精确路径
  由 `tools/_support/validation/maintainability_scope.py` 定义。源码安全、未来数据/因果性、schema、标准信号归属、
  行情不变量、coverage、性能和研究治理仍是硬门禁。
- 性能：`perf_smoke.py` 同时门禁回测内核耗时和完整子进程树峰值 RSS，基线缺失时 fail closed；`hotpath_smoke.py` 固定 schema-v2、rows、3 轮 x 5 个至少 100ms 的墙钟批量样本、预热/GC 协议和四项完整 case 集，使用每轮及跨轮最小单位调用耗时过滤单向调度噪声，并保留进程 CPU 诊断。`profile_backtest.py` 和 `benchmark_quant_runtime.py` 提供结构化 profile 与候选因子 workload 诊断。缺失、损坏、非法测量和 baseline 不一致均 fail closed；历史 panel-native 配对结果只作为归档证据，不再有对应的当前 runner。
- 交付：`required` gate 包含依赖闭包、后端分组 coverage、渐进类型检查、前端逐文件 coverage 单测、
  build/bundle、canonical Web source 合同、release audit 和工作树身份检查；`additional` gate 包含
  canonical perf/hotpath 和外部证据合同。报告显式绑定 `gate_set`，validator 拒绝集合混用；启用 Web 门禁时
  固定先运行单测，再构建和审计 bundle。固定 TopN 作为报告证据时，执行端
  `--include-topn-slice` 与校验端 `--require-topn-slice` 必须成对启用；目标日期 `rows >= top` 才是
  `topn_slice_ok`，零行和不足 `top` 分别是 `topn_slice_missing`、`topn_slice_incomplete`，均非零退出。
- 证据报告：full gate 输出 portable schema v2；Python 使用可执行文件 SHA256/大小 token，临时
  产物使用 `gate-tmp://`，已复算的 TopN 来源使用 `repo://`。validator 递归拒绝宿主绝对路径，
  但本地 JSON 仍不是签名或第三方 attestation。
- 历史恢复边界：pre-panel-native 代码可从 Git commit `f56c006` 恢复；候选链为
  `6f45740 -> 6321d84 -> aba47ed`，保留于 `codex/v1-panel-native-formal-candidate-20260806`。
  这些 commit 均未跟踪 `data/panel_cache`，所以旧冻结 panel 不能从 Git 恢复；只能从外部归档取回，
  或显式建立新的冻结输入并重跑完整 evidence series。

主命令：

```powershell
python tools/llm_authoring_gate.py
python tools/full_quality_gate.py --profile ci --gate-set required --include-web-build
```

## 业务边界与共享能力

实际主体/日线入口/Web/因子归属以 `MODULE_OWNERSHIP.md` 的入口和消费者表为准。
`core.array_ops` 收敛两侧相同语义的分组、参考 rolling、排名与拓扑排序；不同 EMA、列存储所有权、
标签日历与信号阶段保持独立。`backtest.risk_execution` 和 `backtest.costs.fill_totals` 供组合与
slot 风险账本共同使用，各账本继续维护自己的估值与仓位约束。

Web 公式与 CLI 共用 `strategy_library/`，公开目录只枚举带发布配置的条目。
Web 详情通过实际页面组件挂载，
已移除无消费者的旧策略卡片及三个仅转发 props 的页面层；CSS 只移除确定被覆盖的声明。

因子配置读取共用 `core.factor_config`；可选模板路由消费 `core.factor_authoring.FactorAuthoring`，
由 host 显式提供因子拥有的服务。两个可选 blueprint 工厂要求 `authoring=`，Web 不反向导入
因子实现。因子 CLI 共用该服务合同，默认 Web 主站仍只挂载只读因子工作区。


`strategies/cross_section_contract.py` 统一声明横截面方法及专属字段，直接构造、元数据解析和公共方法目录共用这份声明。
公共样本规则由 `strategies/cross_section_policy.py` 提供，`strategies/cross_section_ops.py` 复用日期分组、
排序和最小二乘原语，在同一内核处理缩尾与标准化。
`strategies/cross_section.py` 在加载时构建 `SharedStrategyPlan.cross_section_plan`；执行仍使用现有
FeatureGraph 编译器和日期分块执行器，资格掩码随分块传递。旧分散声明和两份执行代码已删除。
`run.panel_debug_stock` 只控制完整计算后的结果投影；不会改变股票池、决策或成交。

## 作者与工具维护边界

本地和隔离作者直接复用 `core.panel_contracts`、`core.signal_intent`、`strategies.frame_compute`
和声明式参数合同。隔离层只适配收到的数组和数据协议，主机仍执行独立的金融合同复验。

工具的入口类别、特殊验证规则和维护性豁免集中在 `config/module_inventory.json`；验证规划器与维护性
审计读取同一记录，`tools/INDEX.md` 从该登记及模块 docstring 生成。内部实现按现有职责目录维护，
不为分类新增命令包装层。Web 策略测试比较实际目录与部署清单，不写死策略数量。

`backtest.artifacts` 按公开名称加载实际实现。读取产物政策不会连带加载发布、保留清理和输出锁模块；
公开导出仍由原模块拥有，运行时导入预算保持原有上限。

标准 `PanelConfig` 只接受 `parquet`。底层 hot reader 仍须显式提供 `source="hot"` 和 `hot_root`；
本地批量 CLI 通过显式 `BatchPanelInputs` 使用同一映射存储，不增加 hot 配置值。Web 保留原数据路径。
PIT 快照的数据身份与可用时间校验仍是正式数据合同；
策略级 auxiliary/reference 注入及 position policy 的声明合同不代表标准 session 已接通，能力目录和
preflight 继续明确其运行时可用性，不能静默忽略声明。

服务器整合另提供显式 `WEB_CODEX_EXECUTION_MODE=project`，其工作区、诊断、暂停恢复与资源保护仍通过主线请求/任务/回测合同接入。默认 native 入口与私有产物库保持原生工具语义；部署、策略迁移和验证范围见 `SERVER_MAIN_INTEGRATION_2026-11-09.md`。

Web 生产页面通过 `/api/codex/capabilities` 读取产品开放名单及每个模式的输入协议。应用层从执行政策派生输入类型、模型要求和调仓频率；新增同语义预设登记后，前端直接消费该协议。缺少协议时禁止提交，历史任务仍保留原条件。
