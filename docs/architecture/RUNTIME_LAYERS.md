# 运行时分层与共享能力

- 主项目只运行 V1 回测引擎。
- `../engine_v2/` 和 `../engine_v3/` 是位于上级目录的独立项目，不由主项目 CLI、Web、配置或策略 loader 调用。
- 完整 V1 工作区是唯一实现；公共源码候选从该工作区裁剪，不复制领域代码。
- Web 由 `server.py` 组合页面、策略、因子、运维和启动 owner，提供策略研究和因子研究两个独立工作区；
  策略 catalog/detail/compare 保持 V1 合同，因子 catalog/detail/compare 使用独立 schema、generation root
  和静态股票池 evidence。
- `src/quant_runtime/`、`factor_runtime/`、`factor_library/`、`web/shared/`、`web/domains/factors/` 与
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

```text
main.py
-> src/app/                         session/application orchestration
   -> src/backtest/orchestration/   mode router and composition root
      -> src/backtest/panel_native/ sealed panel, aligned arrays and selection
      -> src/backtest/decisions/    immutable decision and quote contracts
      -> src/backtest/engines/      six statically composed presets
      -> src/backtest/result/       schema-v2 run result contracts
   -> src/backtest/reporting/       artifact projection and explicit sources
   -> src/backtest/artifacts/       immutable generation publication and reading
```

目录职责：

- `src/app/`：单次会话编排、配置校验、策略加载、诊断、摘要和元数据。
- `src/app/run_protocol/`：compiled plan、research audit 和 experiment record 的协议实现；
  `src/app/run_protocol_artifacts.py` 直接拥有 artifact manifest、稳定编排入口与写盘/meta mutation 顺序。
- `config/`：配置 dataclass、INI/env 解析和显式覆盖。
- `strategies/`：策略运行时契约、模板、loader、元信息校验、静态分析和源码安全库。
- `strategy_library/`：CLI 和 Web 的统一源码库。`published/<名称>/config.ini` 将公开名称绑定到模块，其余后端策略保持原可见范围。
- `src/backtest/orchestration/`：`mode_runners.py` 分别拥有 `single/curve/assess/fixed_rebalance` 的模式执行，
  `runner.py` 只保留模式路由、共享 pipeline/engine request、生命周期和稳定 facade；
  `result_projection.py` 负责 execution/artifact/TopN 投影与净值日志，`assessment_projection.py` 负责
  显式 assessment source 到 assess summary 的分派。
- `src/backtest/panel_native/`：`PricePanel`、`PanelIndex`、`ColumnStore`、`PanelView`、
  `FeatureBatch`、`SignalBatch`、`SelectionBatch`、`QuoteStore`，以及数组型 market/filter/TopN 与
  最终 DataFrame 投影。
- `src/backtest/decisions/`：由 `SelectionBatch + QuoteStore` 构成的 engine-level `DecisionBatch`，以及共享
  `QuoteStore` 的 `TargetWeightDecision` / 策略程序 `TargetWeightProgramDecision`。
- `src/backtest/engines/`：`legacy/slot/slot_broker/broker/fixed_rebalance/target_weight` 六个 preset 与不可变
  内置 registry；engine 不调用策略代码，不提供运行期注册或外部发现入口。
- `src/backtest/result/`：schema-v2 `RunResult`、discriminated payload、显式 execution artifacts，以及
  orders 与 shadow rejections 的确定性合并；旧 `src/backtest/ledger_rejections.py` 薄模块已退役。
- `src/backtest/pipeline_result.py`：编排内部的 batch、selection、allocation 和 trade-segment 合同。
- `src/backtest/allocation/`：`state.py` 声明只读输入、slot/candidate 状态、诊断计数、trade-day runtime
  和 `AllocationResultProjector`，
  `transition.py` 的 `AllocationTransitionOwner` 单一拥有候选递延、可分配校验、segment 写入及 slot/day
  状态迁移；`allocator.py` 保留输入/行情准备、状态初始化和进度编排 facade。
  `trade_extraction.py` 拥有实际 TopN 段落报告与公开原始信号提取；旧 `segment.py` 适配链已退役。
- `src/backtest/broker/`：`plan.py` 构造静态交易计划，`execution_contracts.py` 持有逐标的 `PriceMeta`
  与执行状态 Protocol，`entry_execution.py` / `exit_execution.py` 分别拥有买卖预检、数量准备和成交提交；
  `risk_portfolio_overlay.py` 返回 typed `RiskOverlayResult`，`result.py` 的 `BrokerResultProjector` 拥有
  orders/fills/NAV/risk projection。`risk_fills.py` 将组合报价和成交交给共享的逐日回放，并输出日终及持仓快照。
  `runner.py` 向共享账户阶段提供买卖执行与日末持仓投影，现金、仓位和成交只由 `SimpleBroker` 修改。
- `src/backtest/execution_state_machine.py`：`ExecutionStateMachine` 保留通用日期/阶段调度；
  `AccountPhases` / `run_account_days()` 固定真实账户的结算、开盘准备、开盘卖/买、收盘卖/买、
  同日退出、日末快照和收盘决策顺序。broker、fixed-rebalance、target-weight 都使用该合同，
  不再由各 runner 决定阶段排序。`AccountDay` 记录当日首笔成交的位置，日内统计不混入前日成交。
- `src/backtest/portfolio_quotes.py`：统一拥有 `AccountMark`、阶段报价、账户估值和 `DailySnapshot` 构建。
  动态目标路径使用严格估值，缺有效当前/历史标记或账户状态不合法时拒绝；信号 broker 和固定调仓保留
  原有缺价回退政策。估值标记不等于允许成交，成交限制继续由相应政策和 `SimpleBroker` 检查。
- `src/backtest/trade_calendar.py`：统一拥有交易日期、执行日历和窗口边界校验；列表、索引及日历表使用
  同一有效日期合同，拒绝缺失值、时区、数字 epoch 和纳秒范围溢出。普通日历保留排序去重，
  固定调仓与执行状态机严格拒绝乱序或重复日期；`static_allocation_contracts` 保留已有导入入口。
- `src/backtest/ledger_contracts.py`：统一拥有 `OrderIntent`、`FillEvent`、`RejectEvent`、`DailySnapshot`、
  `RiskEvent` 及 order/fill/snapshot 账本不变量；P2/P3 的 broker、slot 和风险入口只通过该合同交换事件。
- `src/backtest/risk/ledger.py` 为 broker 和 slot-broker 准备日期及成交输入，并按状态变化、策略成交回放、
  风控调仓和日终估值的顺序推进账本。组合提供持仓快照投影，槽位提供跨槽资金划转和独立日收益投影。
- `src/backtest/risk/limits.py` 读取同一风控配置合同，判定净值、回撤状态及仓位上限。
  风控状态机、动态目标账户和 Broker 评估共用该判定，各自负责观察与执行时点。
  风控重建缺失持仓、执行标记或日收益时使用共享收益内核。
- `src/backtest/reporting/`：`diagnostic_projection.py` 单一拥有权益/交易/成交摘要、集中度和多起始点窗口
  投影；`diagnostics.py` 负责问题判定、execution 解包与稳定公共报告入口，其他 owner 负责 benchmark、
  market state、artifact 写盘和成交账本投影。
- `src/backtest/evaluation/`：`assess_broker_projection.py` 单一拥有 broker fills 的显式输入校验、现金流
  规范化、部分成交重建和实际交易段投影；`assess.py` 保留风险权重与摘要聚合，并通过稳定 facade 导出
  既有 assess API，避免成交重建与风险摘要互相复制。
  未使用的逐股字典汇总入口已退役，当前交易段与成交账本评估路径保持。
- `src/backtest/artifacts/`：frozen `ArtifactSpec` catalog、显式 `ArtifactSource`、release 隔离的
  generation staging/publish、完整性 reader 和 current 指针回切。
  行情快照与回测产物共用 `core.runtime.output` 的原子 JSON 写入及原有规范字节编码。
- `data/`：行情、交易日历、股票池和 panel 数据读取；`market_data.py` 保留 reader facade，直接拥有配置和读取编排，
  `panel_contract.py` 的 `PanelContract` 单一拥有 panel 请求规范化、stock/date/OHLCV 不变量和
  manifest fail-closed 校验，`market_panel.py` 只负责 Parquet IO、过滤和 preload 编排；
  `market_data.py` 从本地 CSV 或 Parquet panel 读取单股行情，列与 OHLCV 校验由共享 frame helper 维护；
  `market_data_frames.py` 拥有列与 frame 纯构造，`market_data_l2.py` 独立拥有本地文件的 Parquet L2
  policy、窗口校验与缓存 IO。`core.panel.identity` 定义稳定 panel 数据身份，
  离线 fixture 和研究输入构造复用同一身份函数；
  `core.panel.snapshot` 负责 immutable version、`READY.json` 和 `current.json` 原子切换；
  `pit_primitives.py` 负责 bitemporal schema/行校验，`pit_providers.py` 负责历史股票池、行业和公司行为
  provider，`pit_snapshot.py` 负责 manifest/hash/文件读取，`pit_contract.py` 保留稳定 facade。
  显式 `[panel] pit_snapshot_root/pit_snapshot_id/pit_snapshot_version` 才启用 PIT provider；空值继续使用
  现有冻结 sidecar 合同。
  原 `preload_support` iterator 已内联 facade，以一出一进保持运行时模块预算不变。
- `src/core/`：通用基础设施，不反向依赖 src/app/backtest/web/data；其中 research identity 与 panel
  snapshot 只提供数据身份和发布控制面，不提供第二套回测 runtime。
- `src/trading/`：市场规则和信号 guardrails；`market_rules.infer_limit_pct` 单一拥有板块/ST 幅度，
  `backtest.constraints.check_execution_quote` 统一成交报价校验。分配、broker、cash、风险成交、
  fixed-rebalance 只适配成交日报价，不各自判断全天 OHLC 是否封板；全局 ST 注册表已删除。
  `backtest.execution_semantics` 定义待卖重试采用开盘报价。Legacy 与现金槽位用待卖状态表达重试，
  Broker 按证券排队。实际未成交或仍有剩余股数时继续跟踪原持仓，各账户模型拥有自己的记账。
  TopN 不再预检下一交易行，`SelectionBatch` 不含 `tradable_rows`。
  PIT provider 在加载时生成 `__universe_eligible` 和历史名称列，筛选/截面复用该掩码，行情行不删除。
- `app.runtime_reset` 在显式重置时组装 V1 引擎、行情与策略清理函数，CLI 和 worker 共用。`core.runtime.reset` 按顺序执行传入的回调并汇总异常。`runtime_lifecycle.reset` 保留原有公开调用方式。
- `web/`：策略库 UI/API。
- `src/quant_runtime/`：共享 RowSpace、typed stores、Feature/Label graph、plan lowering 和节点执行合同；
  panel 策略生产计划通过 descriptor-owned `SharedStrategyPlan` 消费其中的 feature nodes。因子研究仍可
  复用 typed stores，但不拥有策略交易执行链。
- `projects/factor_research/src/` 提供因子模板、定义、评价和结构化结果。Web 因子入口消费只读配置和版本化产物。
- `tools/`：验证、性能、数据维护和 CLI；应用层不依赖工具入口。
  在线行情入口 `tools/update_panel_online.py` 直接编排全量、增量、字段修复和进度；
  `panel_daily_sources`、`panel_daily_checkpoint`、`panel_daily_catalog`、`panel_daily_sink` 和
  `panel_name_history` 分别拥有分页响应、查询断点、最新证券主表/日历、有界分桶合并及历史名称。
  输出沿用单个可变 Parquet、manifest 与两个 CSV sidecar；现有快照和回测读取合同保持。
  论文 workflow 的历史结果随发布归档保存，当前研究工作线入口见 `tools/README.md`。

## 策略计算与共享合同

策略计算所有权：每个策略独立保存指标、公式、辅助函数与显式节点构造，正式 loader 在导入前拒绝
跨策略公式依赖。无显式图的 panel hooks 在加载阶段形成 `CompiledPanelHookPlan`，走正式执行器并验证
`FeatureBatch`，无需模板人工接图或运行异常回退。显式图缓存的 schema 2 身份强制包含策略 owner、
完整模块源码 SHA256、合同及计划 hash；不同策略不得共享特征数组或计算结果。未知源码身份时不缓存。
源码更新通过新模块字典加载捕获的源码字节，避免 `.pyc` 时间戳误命中和 reload 改变在途函数的全局环境。

实际主体/日线入口/Web/因子归属以 `MODULE_OWNERSHIP.md` 的入口和消费者表为准。
`core.numerics.array_ops` 收敛两侧相同语义的分组、参考 rolling、排名与拓扑排序；不同 EMA、列存储所有权、
标签日历与信号阶段保持独立。`backtest.risk.execution` 和 `backtest.costs.fill_totals` 供组合与
slot 风险账本共同使用，各账本继续维护自己的估值与仓位约束。

Web 公式与 CLI 共用 `strategy_library/`，公开目录只枚举带发布配置的条目。
Web 详情通过实际页面组件挂载，
已移除无消费者的旧策略卡片及三个仅转发 props 的页面层；CSS 只移除确定被覆盖的声明。

因子配置读取共用 `core.factor_config`；可选模板路由消费 `core.contracts.factor_authoring.FactorAuthoring`，
由 host 显式提供因子拥有的服务。两个可选 blueprint 工厂要求 `authoring=`，Web 不反向导入
因子实现。因子 CLI 共用该服务合同，默认 Web 主站仍只挂载只读因子工作区。


`strategies/cross_section_contract.py` 统一声明横截面方法及专属字段，直接构造、元数据解析和公共方法目录共用这份声明。
公共样本规则由 `strategies/cross_section_policy.py` 提供，`strategies/cross_section_ops.py` 复用日期分组、
排序和最小二乘原语，在同一内核处理缩尾与标准化。
`strategies/cross_section.py` 在加载时构建 `SharedStrategyPlan.cross_section_plan`；执行仍使用现有
FeatureGraph 编译器和日期分块执行器，资格掩码随分块传递。旧分散声明和两份执行代码已删除。
`run.panel_debug_stock` 只控制完整计算后的结果投影；不会改变股票池、决策或成交。

## 作者与工具维护边界

本地和隔离作者直接复用 `core.panel.contracts`、`core.contracts.signal_intent`、`strategies.frame_compute`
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
