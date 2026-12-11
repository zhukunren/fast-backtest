# 会话、决策与引擎

## 请求、准备与提交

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

CLI、Web、作者工具与结构化验证通过同进程的 `RuntimeHost` 调用 `run_backtest_session(SessionRequest, ...)`。

会话准备、执行、诊断、完成与异常清理统一由 `src/app/backtest_session_service.py` 拥有，直接调用本模块
函数；原 workflow 文件和 11 项 `SessionWorkflowHooks` 转发已合并。公共会话 API、独立诊断 host、
取消检查和提交边界保持原合同。单次诊断由 `src/app/diagnostics_service.py` 直接调用领域报告构造函数，
并拥有写盘与元数据摘要；原 `diagnostics/single_run.py`、`reporting.py`、`snapshot.py` 已合入此模块。
有独立复跑生命周期的 `diagnostics/multi_start.py` 保留，由总服务直接注入 session runner，不再经过第二个服务对象转发。
会话工作流直接执行计算、诊断和摘要阶段，取消检查与阶段错误标识保持；无单独的阶段转发函数。
结果摘要的统计、文案与输出统一由 `src/app/run_summary_service.py` 负责。现金订单的准备、拒单和成交
归 `src/backtest/netvalue/cash_execution.py`；影子账本回放与输出归 `src/backtest/broker/shadow_costs.py`。
槽位与 broker 直接消费 `backtest.costs.ExecutionCost`。槽位在取得有效费用与现金变动后才记成交，
卖出拒绝时保留持仓并通过待卖流程重试。
评估仓位规则直接位于 `src/backtest/evaluation/assess.py`，产物来源路径映射直接位于
`src/backtest/artifacts/generation.py`，上述公共入口和金融口径保持原合同。
净值公开入口、收益率计算和 JIT 状态位于 `src/backtest/netvalue/positions.py`。现金槽位由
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
web.library.runtime
-> build V1 session overrides from the manifest-owned snapshot
-> web.execution.execute_web_backtest(...)
-> apply_config_overrides once
-> strategy_execution_port(resolved_config) yields descriptor or trusted-source marker
-> run_backtest_session(SessionRequest.from_config(...))
-> src/app/runtime bootstrap owns strategy loading and validation
-> SignalDecisionPipeline
-> complete-panel signal batch result
```

Web 的信任检查与会话请求从同一份已解析配置选择策略；隔离 descriptor 的 feature/decision 会话存活至
会话调用返回，退出时仍复核源码。Web 经 session 编排请求并读取已发布的 schema-v2 产物；策略源码的加载、合同校验和语义执行属于
`src/app/` 与 V1 session owner。Web 不直接调用 descriptor loader、解释器或语义编译器；动态组合由同一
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
`tests/web/test_web_strategy_panel_migration_runtime.py` 独立扫描可加载策略并与该清单核对。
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

## 会话内的状态与资源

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
- `config.session_config_scope()` 与 `core.runtime.flags` 通过 `ContextVar` 分别绑定当前 session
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
  股票任务直接填充预分配的独立输出区间；日期统计通过共享 `core.numerics.date_reduction` 一次建立
  分组与广播索引，只打包需要的派生列。原生归约释放 GIL，日期历史补偿状态仍在 barrier 后顺序推进。
  原始作者登记继续复制输入，未知/不安全 kernel 保持串行，失败不转入其他执行链重试，资源预算不绕过。
  原生依赖组合固定见 `constraints-ci.txt`，实际执行任务与阶段计时见 `docs/parallelization.md`。

- curve/assess 的 panel 执行只为 `feature_scope=stock` 创建完整股票历史分区线程任务；线程任务只执行
  `StrategyPlan` 的 `compute_features()`，所有 `compute_signals()` 都在主进程完整 panel 上执行，不创建逐股信号 kernel。
  第三方策略模块全局状态仍不承诺线程安全。
- `backtest.runners.batch_parallel_common` 唯一拥有 worker 规划、panel/scratch 内存估算、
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

## 引擎与账户政策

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
把同一冻结 registry 元数据传给 `core.contracts.config_validation`，发布验证与编排层不维护第二份 ID 白名单。

内置 `EngineCatalog` 在模块加载时冻结一次，供配置检查、作者预检、执行器选择和诊断子会话复用。
`EngineCatalog.from_factories(ENGINE_DEFINITIONS.values(), factories)` 接收有序定义和
`(engine_id, factory)` 配对，按定义顺序构建目录，工厂在实际装配时调用。
遗漏、多余或重复的工厂，以及重复的定义 ID，会在构建时报告。
能力字段直接来自定义。独立的同进程会话可通过 `run_backtest_session(..., engine_catalog=catalog)`
传入各自的目录；后续准备、执行和诊断沿用本次解析的执行政策。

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
`core.contracts.execution` 定义动态目标权重的交易时点与账户约束，供配置校验和运行预检共用。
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
