# 当前架构

**更新日期**: 2026-07-17

本文是主项目当前结构的事实源。历史计划不覆盖本文。

## 1. 边界

- 主项目只运行 V1 回测引擎。
- `projects/engine_v2/` 和 `projects/engine_v3/` 是独立项目，不由主项目 CLI、Web、配置或策略 loader 调用。
- `src/jshs/` 是独立的轻量公共包 surface，不是 V1 runtime 的替代入口。
- Web 只保留策略库能力。
- `integrations/` 只能依赖主系统稳定入口；`app/` 不得反向依赖 adapter 或 `tools/`。

## 2. 分层

```text
main.py
-> app/                         session/application orchestration
   -> backtest/orchestration/   mode router and composition root
      -> backtest/decisions/    immutable decision contracts
      -> backtest/engines/      five statically composed presets
      -> backtest/result/       schema-v2 run result contracts
      -> backtest/reporting/    artifact projection and output paths
      -> backtest/artifacts/    immutable generation publication and reading
```

目录职责：

- `app/`：单次会话编排、配置校验、策略加载、诊断、摘要和元数据。
- `config/`：配置 dataclass、INI/env 解析和显式覆盖。
- `strategies/`：策略运行时契约、模板、loader、元信息校验、静态分析和源码安全库。
- `strategy_library/`：具体策略实现，按 `builtin/generated/custom/validated` 分层。
- `backtest/orchestration/`：`single/curve/assess` 路由、信号 pipeline 和 engine composition root。
- `backtest/decisions/`：`SignalDecision`、`TargetWeightDecision` 和只读 `MarketDataView`。
- `backtest/engines/`：`legacy/slot/slot_broker/broker/fixed_rebalance` 五个 preset；engine 不调用策略代码。
- `backtest/result/`：schema-v2 `RunResult`、discriminated payload 和显式 execution artifacts。
- `backtest/pipeline_result.py`：编排内部的 batch、selection、allocation 和 trade-segment 合同。
- `backtest/reporting/`：诊断、benchmark、market state、artifact 写盘和成交账本投影。
- `backtest/artifacts/`：活动 artifact catalog、release 隔离的 generation staging/publish、完整性 reader 和 current 指针回切。
- `data/`：行情、交易日历、股票池和 panel 数据读取；`market_data.py` 保留 reader facade/MySQL 编排，`market_data_l2.py` 独立拥有 Parquet L2 policy、窗口校验与缓存 IO。
- `core/`：通用基础设施，不反向依赖 app/backtest/web/data。
- `trading/`：市场规则和信号 guardrails。
- `runtime_lifecycle/`：显式进程状态 reset 边界；不参与普通 session 结果传递，也没有动态 registry。
- `integrations/`：OpenClaw/agent adapter，不拥有领域实现。
- `src/jshs/`：可单独安装、测试和发布的轻量公共 API。
- `web/`：策略库 UI/API。
- `tools/`：验证、性能、数据维护和 CLI；应用层不依赖工具入口。

## 3. 主调用链

```text
main.py
-> app.run_application()
-> app.backtest_session_service.run_backtest_session()
-> RuntimeBootstrapService
-> strategies.load_strategy()
-> backtest.orchestration.run_backtest()
-> BacktestOrchestrator
   -> SignalDecisionPipeline
   -> SignalDecision | TargetWeightDecision
   -> compose_engine(engine_id).run(EngineRequest)
   -> EngineResult
-> backtest.result.RunResult
```

`run_backtest_session_with_overrides()` 是 Web 和测试复用的同一 V1 session facade。旧
`backtest/portfolio_runner.py`、`backtest/results.py` 及其兼容 accessors 已删除。

### 3.1 会话状态

- `config.session_config_scope()` 通过 `ContextVar` 绑定当前 session 配置。
- run 级行情、诊断和缓存状态由 `BacktestContext`、`EngineServices` 与 `RuntimeCache` 显式传递。
- session 主链不调用进程级 reset，也没有仓库级 session `RLock`。
- `runtime_lifecycle.reset.reset_runtime_state()` 只用于测试、批任务和显式生命周期边界；调用点持有固定函数清单并延迟导入目标，领域模块没有导入期自注册副作用。
- adapter 可以按自身部署约束串行请求；同进程并发仍要求策略实现不修改模块级可变状态。

## 4. 决策与 Engine 合同

`SignalDecisionPipeline` 是唯一调用批量策略与 TopN 信号处理的组合层。engine 接收：

- `RunSpec`：mode 和日期范围；
- `EngineSpec`：engine id、受限 runtime config 和可选策略合同；
- `Decision`：信号选择或目标权重；
- execution/risk policy；
- 只读 market-data view；
- run-scoped services。

`compose_engine()` 只允许五个已登记 id。`fixed_rebalance` 只接受 `curve`；非法 mode/engine
组合在运行前失败。`legacy/slot/slot_broker` 使用 vectorized preset，`broker` 使用账本
preset，`fixed_rebalance` 使用目标权重 preset。

engine id 元组由 `core.portfolio_engine.PORTFOLIO_ENGINE_IDS` 唯一拥有，catalog 只负责 id 到 preset
的静态映射。preset 通过 `SegmentAssessmentSource` 或 `LedgerAssessmentSource` 显式声明评估输入；
evaluation 不读取配置中的 engine 名称。close/cash 记账与是否收集账本同样由 preset 传入净值原语。

## 5. 结果合同

`run_backtest()` 返回 schema version 2 的 `RunResult`：

- `identity/request/diagnostics/timings_sec/provenance/duration_sec` 是 run 级事实；
- `CurvePayload` 持有 decision artifacts、equity curve、metrics 和 execution；
- `AssessPayload` 持有 summary、decision artifacts 和 execution；
- `SinglePayload` 持有单票 frame；
- `VectorizedExecutionArtifacts` 显式持有 trading/processed frames、交易段、风控和成本表；
- `LedgerExecutionArtifacts` 显式持有 orders、fills、risk orders/fills、rejections、daily state 和 position snapshots；
- `RebalanceExecutionArtifacts` 显式持有权益、订单、成交、日状态和持仓。

读侧按 payload/execution 类型收窄后读取字段。运行结果不再使用可选容器、反射 accessor 或
`DataFrame.attrs` 传递账本事实。

## 6. 热路径与缓存

```text
SignalDecisionPipeline
-> engine_batch.backtest_all_stocks()
-> signal.processor.run_signal_pipeline()
-> SignalDecision
-> VectorizedPreset | BrokerPreset | FixedRebalancePreset
-> netvalue / ledger execution
-> RunResult
-> reporting
```

- 数据源、交易日历和股票池函数显式接收 `cfg`。
- engine 只接收受限 `EngineRuntimeConfig`，不调用 `get_config()`。
- `FAST_PIPELINE=1` 下结果通过 dataclass 传递，不把结果镜像进缓存，也不发布 result generation。
- mode-specific 重依赖延迟导入。
- `RuntimeCache` 为单 run 容器；共享行情缓存有明确 owner/cleanup 生命周期。

### 6.1 可选运行时导入边界

- `legacy + curve` 黄金路径不得加载 broker preset、slot-broker 账本投影、现金执行、
  fixed rebalance、single 或 assess 专属模块。
- 可选 engine 的包级公开 API 使用惰性导出；共享模块只允许在确认进入对应行为分支后导入
  可选实现，不能通过 `__init__.py` 重导出把整套实现带入默认路径。
- `tests/test_runtime_import_footprint.py` 运行真实离线回测并检查禁入模块，同时把 V1 本地模块
  数量门禁为 `117`。该预算只允许降低；提高预算必须先记录新增产品职责和不可复用现有边界的原因。

## 7. Web 与输出

`web/execution.py` 调用 session facade，只接受 `RunResult`。`web/exporter.py` 从显式
payload/execution 生成净值、交易、订单、持仓和 market-state JSON。CSV 输出由
`backtest.reporting.write_run_result_outputs()` 统一投影，并返回本次实际写入的精确路径集合。

V1 后端写盘产物使用 `v1-schema-v2` release 隔离目录：先写
`.staging/<run_id>`，校验 catalog/schema/size/hash，写入 `manifest.json` 与 `READY.json`，再 rename
为 immutable `generations/<run_id>`，最后原子替换 `current.json`。reader 会同时验证
manifest/READY/current 身份、协议版本和文件 hash；旧 READY generation 可用显式管理命令回切。

direct `run_backtest()` 在 reporting 完成后发布 `scope=run_result_only`；application session 延迟到
run metadata、compiled plan、research audit、robustness 和 artifact manifest 全部完成，再发布
`scope=session_complete`。协议失败时 session fail closed，旧 current 不变。完成后仍会追加的
`run_log`/`run_events` 是 `external_append_only`，不进入 immutable generation。

Web strategy cache 已在每个 `web/strategy_library/<name>/web_cache/` 下切换到同一
`v1-schema-v2` generation 协议。成功、无信号和失败结果都原子发布；reader 固定一次逻辑读取的
generation，只读取 manifest 登记文件并拒绝旧平面 cache fallback。2026-07-16 已完成 14/14
真实策略全量重建与严格健康检查，耗时 `1085.47s`、generation 总大小 `25,261,630 bytes`、
进程树峰值 RSS `8,317,964,288 bytes`。READY generation 的显式回切只验证 cache reader/writer
原语，不能替代完整旧 release rollback。D4 release harness 已另行包含真实旧 release drill：
旧 release 不读取、不写入 schema-v2，候选 generation 在回滚前后的树 hash 保持不变。

## 8. 验证边界

- 架构：`test_import_boundaries.py`、`test_layer_ownership_boundaries.py`、`test_runtime_cache_boundaries.py`、`test_artifact_generation.py` 和 `test_run_protocol_artifacts.py`。
- 运行时依赖：`test_runtime_import_footprint.py` 对真实 `legacy + curve` 路径执行可选模块禁入和模块数量预算门禁。
- 正确性：完整 `tests + web/tests`、离线 baseline 和 75% 语句/分支联合覆盖率。
- 类型：严格 V1 contract Mypy（当前 13 个合同文件）与独立公共包 Mypy。
- 维护性：1200 行/复杂度 30 硬红线保持零例外；500 行债务棘轮为 `68 / 53,253`，复杂度
  15 棘轮为 `42 / excess 221 / max 29`。
- 性能：`perf_smoke.py` 同时门禁回测内核耗时和完整子进程树峰值 RSS，基线缺失时 fail closed；`hotpath_smoke.py` 固定 schema-v2、rows、3 轮 x 5 个至少 100ms 的墙钟批量样本、预热/GC 协议和四项完整 case 集，使用每轮及跨轮最小单位调用耗时过滤单向调度噪声，并保留进程 CPU 诊断。缺失、损坏、参数/协议/case 不一致及非法测量同样 fail closed，且只允许显式更新 baseline。另有可选固定 TopN slice。离线门禁不替代真实数据旧/新候选的配对 RSS 验收。
- 交付：依赖闭包、前端 build/bundle、release audit 和带工作树身份检查的 full gate。

### 8.1 D4 正式证据状态

正式协议已冻结：默认 32 对、合同最低 15 对，旧/新 release 按 AB/BA 交错且分别预热；每个
probe 丢弃 1 次同进程 warmup，五引擎的内部迭代下限依次为 `3/6/6/3/12`。wall 与适用的
decision 门槛为 2%，RSS 门槛为 5%，`engine_run + result_projection` 增量门槛为
`max(旧版中位数的 10%, 20ms)`；10ms 完整进程树 RSS 和精确二项 order-statistic 配对中位数
CI 都 fail closed，CI 触及门槛即 `inconclusive`。无落盘性能配对完成后，才按每 release、
每 engine 各 3 次运行 artifact writer。

每个 probe 从已哈希 panel 的排序去重 `trade_date` 生成本地 `trade_calendar.csv`，并把 calendar
快照与文件 hash 纳入 input identity，运行期间不查询远端交易日。正式默认
`cpu_affinity_index=2`，两版固定同一逻辑 CPU，Windows 使用 `ABOVE_NORMAL`。运行期每 100ms
采样全机 CPU，只有 `mean<=35%` 且 `p95<=50%` 才有效；任一 release 无效会保留目录并重试
整对，每对最多 10 次后 fail closed。10ms RSS 协议保持不变。

Attempt 3 报告绑定候选/基线身份并位于
`output/tools/v1_d4/strict_formal_final_20260717.json`。其身份、五引擎语义/输入身份/确定性/RSS、
engine/result 增量、artifact writer 执行、TopN/Web supporting evidence 与真实 rollback 均通过；
`broker`、`fixed_rebalance` 整体通过。但 `legacy`、`slot`、`slot_broker` 的 wall 与 gated
decision CI 均触及或跨越 1.02 门槛，状态为 `inconclusive`，所以报告为 `status=failed`、
`evidence_ok=false`。当前 D4 是 `in progress`，D5 仍是 `not started`。

新 guard 的 `slot_broker` 15 对探索报告
`output/tools/v1_d4/explore_guarded_slot_broker_15_20260717.json` 中，paired wall 为
`0.9740`、CI 上界 `0.9882`、CV `0.0178`，paired decision 为 `0.9922`、CI 上界 `1.0055`、
CV `0.0175`；5 对发生重试，最高到第 3 次。该报告仅为 `smoke_only`，不能完成 D4。

主命令：

```powershell
python tools/full_quality_gate.py --profile ci --include-web-build
```
