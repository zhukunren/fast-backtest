# 行情面板、数据身份与缓存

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
- E06 的输入与借用边界由现有 `core.panel.storage`、`quant_runtime.row_space` 和 typed stores 拥有。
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
  summary 纯计算位于 `src/backtest/metrics/engine_metrics_stats.py`，顶层交易构建不再持有长状态机。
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

## Panel 数据身份与冻结快照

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

## 可选运行时导入边界

- `legacy + curve` 黄金路径不得加载 broker preset、slot-broker 账本投影、现金执行、
  fixed rebalance、single 或 assess 专属模块。
- 可选 engine 的包级公开 API 使用惰性导出；共享模块只允许在确认进入对应行为分支后导入
  可选实现，不能通过 `__init__.py` 重导出把整套实现带入默认路径。
- `tests/architecture/test_runtime_import_footprint.py` 运行真实离线回测并检查禁入模块；V1 本地模块数量上限
  唯一定义在该测试的 `LEGACY_RUNTIME_MODULE_BUDGET`，迁移依据也在同一位置维护。
  `assessment_projection` 保持惰性且不进入 legacy+curve footprint，后续预算仍只允许降低。
