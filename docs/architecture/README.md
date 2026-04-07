# Architecture 文档

本目录用于放置架构说明与依赖关系图，优先阅读顺序如下。

1. `docs/architecture/CURRENT_ARCHITECTURE.md`（当前真实架构，持续维护）
2. `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md`（本轮重构结果汇总）
3. `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md`（当前生效的可维护性保留/延期执行计划）
4. `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md`（2026-04-04 技术债审计 + 细化执行方案；明确哪些债务真实存在、哪些已过时，以及“先清测试/文档、后碰运行时”的批次顺序）
5. `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md`（剩余结构性技术债正式处置准则；说明哪些债可以继续单文件内小步收口，哪些应冻结边界，哪些应明确延期，哪些必须等待替换窗口）
6. `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md`（替换窗口正式实施准则；说明 baseline 冻结、V2 独立孵化、薄 adapter、shadow run、灰度切换与单开关回滚的最小机制）
7. `docs/architecture/REFACTOR_ROADMAP_2026-03-20.md`（当前增量重构路线图与实施状态）
8. `docs/architecture/REMEDIATION_EXECUTION_PLAN_2026-04-02.md`（2026-04-02 高风险修复执行记录与阶段验证结果）
9. `docs/architecture/BOUNDARY_SLIMMING_EXECUTION_PLAN_2026-04-02.md`（research 隔离、AI/Web 边界收口与守卫测试执行记录）
10. `docs/architecture/RESEARCH_SUBSYSTEM_ISOLATION_PLAN_2026-04-02.md`（research 子系统独立入口、依赖入口、输出根与边界守卫执行记录）
11. `docs/architecture/RESEARCH_API_BOUNDARY_CLEANUP_PLAN_2026-04-02.md`（research 兼容壳删除与显式 result API 收口执行记录）
12. `docs/architecture/RESULT_CONTRACT_HARDENING_PLAN_2026-04-02.md`（result contract 集中定义、显式工厂与 app/web 严格输入边界执行记录）
13. `docs/architecture/ARTIFACT_BOUNDARY_FREEZE_PLAN_2026-04-03.md`（PortfolioArtifacts 瘦身、结果访问器统一与 public API 冻结执行记录）
14. `docs/architecture/EXECUTION_SEMANTICS_AND_VALIDATED_PACKAGE_PLAN_2026-04-03.md`（执行语义 helper 收口与 `strategies.validated` 包命名清理执行记录）
15. `docs/architecture/STAGE_BOUNDARY_AND_PERF_FREEZE_PLAN_2026-04-03.md`（组合阶段计算/输出副作用拆分与 profiling/perf freeze 执行计划）
16. `docs/architecture/SIGNAL_EVALUATION_OUTPUT_AND_HOTPATH_OPT_PLAN_2026-04-03.md`（signal/evaluation 输出收口与热路径优化执行计划）
17. `docs/architecture/STARTUP_IMPORT_AND_BOUNDARY_SLIMMING_PLAN_2026-04-03.md`（启动链优化与包边界瘦身执行计划）
18. `docs/architecture/CORE_SURFACE_AND_SCHEMA_SPLIT_PLAN_2026-04-03.md`（`core` facade 瘦身与 `core.schema` 轻/重分层执行记录）
19. `docs/architecture/ENGINE_HOTPATH_SPLIT_PLAN_2026-04-03.md`（`engine_one_stock` / `engine_batch` / `engine_metrics` 热路径拆分执行记录）
20. `docs/architecture/ENGINE_HOTPATH_PERF_RECOVERY_PLAN_2026-04-03.md`（`portfolio_runner` 冷启动导入回收、fast_pipeline 副作用清理与单标的热路径性能回收记录）
21. `docs/architecture/IMPORT_BOUNDARY_AND_HOTPATH_API_CLEANUP_PLAN_2026-04-03.md`（`portfolio_runner` facade 与 `backtest` 根包兼容导出删除记录）
22. `docs/architecture/SYSTEM_SLIMDOWN_MAINLINE_PLAN_2026-04-03.md`（系统瘦身主线：`session_overrides` 删除与 Web artifacts helper 收口记录）
23. `docs/architecture/WEB_EXECUTION_CHAIN_SLIMDOWN_PLAN_2026-04-03.md`（Web 批跑 / 策略库共享执行链收口记录）
24. `docs/architecture/SERVICE_LAYER_SLIMDOWN_PLAN_2026-04-03.md`（session metadata 收口与 strategy validation 服务拆分执行记录）
25. `docs/handbook.md`（使用手册 + 主调用链）
26. `docs/graphs/`（generated / historical snapshots，可能仍包含已删除 facade）
27. `docs/architecture/LAYERED_REFACTOR_2026-03-04.md`（历史重构分析）

当前回测核心链路（简版）：

```
strategies (signal)
-> backtest/engine_one_stock + backtest/engine_batch
-> backtest/signal/processor (TopN merge/precheck/timing filters)
-> backtest/allocation/allocator 或 backtest/broker/runner
-> backtest/netvalue/merge
```

说明：

- 2026-04 那组“全面架构改造”长文档已删除；当前需要执行的计划以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为准。
- 如果要讨论“剩余结构性技术债到底该继续清还是应该停住并延期”，请优先阅读 `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md`；它是当前关于结构债处置方式的正式准则。
- 如果要讨论“替换窗口应该如何真正落地”，请优先阅读 `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md`；它定义了 baseline、shadow run、灰度与回滚的最小机制。
- 技术债清单的逐项真伪审计与细化批次顺序，统一收口到 `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md`；主计划仍只保留“做/不做什么”的高层约束。
- 单票与批量入口已收口到 `engine_one_stock.py`、`engine_batch.py`；组合编排在 `portfolio_runner.py` 内部完成信号阶段与组合阶段调度。
- 组合编排入口在 `backtest/portfolio_runner.py`，single 模式在 `backtest/single_runner.py`。
- `app/__init__.py:run_application()` 现只做薄入口，主执行链通过 `app/backtest_session_service.py` 协调 `runtime_bootstrap_service.py`、`diagnostics_service.py`、`run_summary_service.py` 与运行元数据写入。
- `app/__init__.py:run_application()` 现通过私有 lazy loader 在调用时解析 config/session 依赖；纯 `import app` 不会再提前装载 session/backtest 链。
- `main.py` 与 `web/__main__.py` 也已切到 lazy entry loader；纯导入入口模块不会再提前装载 app 或 Flask 服务链。
- `tools/validate_strategy.py`、`tools/evaluate_factor.py` 与 `tools/check_topn_slice.py` 也已切到轻量导入边界；纯导入工具模块不会再提前拉起 config/app/factorlab/pandas 重依赖，且 `check_topn_slice.py` 在默认信号产物不存在时会继续尝试 `_compare_results/current|clean`。
- `backtest/results.py` 继续保留嵌套 result object，但 `PortfolioRunResult` / `PortfolioArtifacts` 已补充常用访问器；净值曲线读侧优先走 `net_value_df_or_none()` / `require_net_value_df()`，curve 摘要判定优先走 `has_curve_summary_metrics()`，读侧不再重复手写 `sum_net_value` 与空结果检查。
- `app/diagnostics/`、`app/run_summary_support.py`、`ai/backtest_executor.py` 与 `web/execution.py` 现也统一通过 `PortfolioRunResult.net_value_df_or_none()` / `require_net_value_df()` / `has_curve_summary_metrics()` 与 `artifacts_or_none()` 读取回测结果，减少直接使用裸 `result.data` / `result.artifacts`。
- `config/loader_utils.py` 现集中处理环境变量别名优先级与轻量 CSV/env 读取；`OFFSET_DAYS/LOOKBACK_DAYS`、`TUSHARE_TOKEN/TS_TOKEN`、prefix/horizon 拆分等都已统一走 helper，当前 dataclass + INI 模型保持不变。
- `config/sections_runtime.py` 现也继续在 `build_backtest()` / `build_run()` / `build_performance()` / `build_strategy()` 内收口 section 级 helper；paths/runtime 常用 env/default 读取不再散落在 loader 内部。
- `config/sections_integrations.py` 现也已在 `mysql` / `tushare` / `ai` / `diagnostics` / `factors` loader 内补齐同类 section helper；custom env alias、provider 默认值与 clamp 语义保持不变。
- `config/sections_trading.py` 也已在文件内收口 section 级 pick helper；交易成本、组合与交易约束 loader 的重复 `pick_*` 样板进一步减少。
- `config/overrides.py` 现也把 path/tuple/grouping 覆盖解析拆成私有 helper；同一 section 内的覆盖会按 dataclass 字段顺序应用，`paths.data_root` 与 `paths.signal_data` 这类相关路径覆盖不再意外依赖旧 base path。
- `config/app_config.py` 现也把 config root、候选 ini 路径与 section 编排拆成私有 helper；`tushare` 继续显式复用 `backtest` 配置对象，section 级错误包装语义保持不变。
- `config/models.py` 现补了显式 `__all__`；`config/__init__.py` 直接复用该导出集合来稳定包级 dataclass re-export，避免 package export 名单继续双份维护。
- `config/parsing.py` 现也把 int/float 共用解析与 blank path 处理收口到私有 helper；`resolve_path()` 的空路径语义改为显式表达，并由 helper 测试冻结。
- `config/loader_utils.py` 现也把数值 bounds clamp 收口到私有 helper；测试侧优先依赖公开 `config` 包导出，而不是继续直连 `config.app_config` 的 dataclass 名字。
- 测试分层当前继续采用 marker 渐进收口，不做测试目录大迁移；推荐入口为 `python -m pytest -m unit -q`、`python -m pytest -m integration -q` 与 `python -m pytest -m e2e -q`，核心分层样例由 `tests/test_pytest_marker_contracts.py` 冻结。
- 当前 marker 样例已覆盖 config/tool entrypoint、import/runtime boundary、app diagnostics、AI executor、web execution/export，以及 core state machine、engine fastpath、engine copy-on-write signal path、signal precheck/payload extra columns/no-signals、segment contracts/order、trade return consistency、trading allocator、net value merge/positions next-open/close-jit、broker allocator/cost/plan/weighting/same-day rebuy/edge regressions、signal TopN pipeline、TopN signal segments、TopN trade segment summary 等高价值模块；这条主线已基本收口，后续仅在新增核心边界出现时再补点状样例。
- `pytest.ini` 现提供 `unit` / `integration` / `e2e` / `slow` 最小分组 marker；当前测试目录结构不动，只增加筛选入口。
- 固定快速回归清单建议分三组执行：

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```
- `tools/run_curated_regression.py` 现作为固定快速回归入口的单点 source of truth；如需串行执行三组，可直接运行 `python tools/run_curated_regression.py --group all`，如需查看底层 pytest 命令可加 `--dry-run`。
- `tests/test_documentation_contracts.py` 现冻结 `docs/README.md`、本文件与当前生效计划中的固定快速回归入口说明，避免文档索引与回归入口说明继续漂移。
- `tests/test_runtime_cache_boundaries.py` 现继续冻结 consumer 层访问边界：`app/`、`ai/`、`web/`、`tools/`、`tests_support/`、`research/` 不应再直接读取裸 `result.data` / `result.artifacts`。
- `tools/perf_smoke.py` 现优先比较 `profile.elapsed_sec`，并仅把外层 subprocess 总耗时作为附加观测值保留，减少 Windows 冷态启动抖动对性能 smoke 的误报；同时支持 `PERF_SMOKE_TMP_ROOT` / `PERF_SMOKE_OUTPUT_ROOT` 覆盖 perf 临时目录与结果输出目录。
- `tools/profile_backtest.py` 现会在 offline smoke 结构化计时前预热 runner/import 栈，尽量让 `profile.elapsed_sec` 更聚焦真实回测路径，而不是一次性模块导入成本。
- `app/runtime_bootstrap_service.py` 继续保持前置 bootstrap 入口；config failure / strategy load failure / run-start 摘要的局部重复已收口到私有 helper，非 quiet 输出也统一走 `ctx.raw_print`，但没有新增新的 app 分层。
- `app/backtest_session_service.py` 现同时承接基础会话入口与配置覆盖入口；AI/Web 不再依赖额外的 `session_overrides` facade。
- `app/backtest_session_service.py` 继续保持单一 orchestrator；本轮继续把 strategy contract 绑定、running metadata callback 与 completed outcome 收口到私有 helper，没有再增加新的 session 分层。
- `app/session_metadata.py` 现统一承接 running/failed/completed run metadata 写盘；bootstrap 与 session 已删除分散的状态拼装逻辑，Web/AI/strategy validation 也统一通过 metadata read helper 解析失败原因与状态。
- `backtest/constraints.py` 中 `HardRuleConstraint.check()` 不再是静默放行的空兼容壳；非热路径兼容调用现会安全委托给 `check_meta()` 或 `is_tradable()`，且 `meta` / `idx` 必须成对提供，而 allocator 热路径仍直接调用 `check_meta()`。
- `core/reset_registry.py` 仍仅保留兼容/测试 fallback 角色；按名字执行未知 callback 时，错误信息现会附带当前可用 callback 名单，单个 callback 名也可直接以字符串传入而不会再被误拆成逐字符执行。
- `ai/auth_system.py` 的旧明文密码迁移兼容现只处理合法用户记录；损坏条目会被跳过而不是在启动时打断迁移，格式损坏的 `pbkdf2_sha256$...` 也不会回退成明文比较，坏 `created_at` 与损坏用户记录上的 VIP 升降级也不会再打断认证流程。
- `app/diagnostics_service.py` 已瘦身为薄 orchestration 入口；单次诊断、多起始点复跑、snapshot 与写盘 helper 已拆到 `app/diagnostics/` 子包，其中 `app/diagnostics/multi_start.py` 继续集中管理 rerun cfg 与 report kwargs。
- `app/run_summary_service.py` 现复用 `app/run_summary_support.py` 中的纯计算 helper；service 自身只保留输出 orchestration。
- `app/strategy_validation_service.py` 已瘦身为薄 orchestration 入口；协议 loader、case runner、gate verdict 与报告写盘已拆到 `app/strategy_validation/` 子包。
- `ai/web_jobs.py` 现通过私有 job-state helper 统一后台回测/VIP 任务的状态切换、progress payload 与错误收尾，继续保持单文件执行链，不新增新的 web/ai service 层。
- `ai/web_routes_jobs.py` 现本地承接 legacy `/api/status` payload 组装，并复用共享 job lookup / result payload cache helper；`/api/jobs/<id>/status` 与结果 payload 中的文件列表也统一按大小写无关顺序输出，减少前端/测试侧抖动。
- `ai/web_server.py` 现把作业态与登录限流态收口到模块私有 state object；路由装配与 runtime wiring 保持不变，但不再平铺维护多组 `JOB_*` / `USER_LAST_*` / `LOGIN_*` 模块级变量。
- `ai/log_viewer.py` 的日志文件枚举现统一按大小写无关顺序返回，命令行 `--list` 与测试环境下的输出不再依赖文件系统大小写排序差异。
- `web/data_reader.py` 现对 `run_meta` 的 stem fallback 采用“最新 `run_id` + 稳定排序扫描”规则；策略库读取历史模块名结果时不再依赖文件扫描顺序。
- `data/` 仅保留运行时数据域；研究策略、扫描脚本已迁到 `research/`，共享辅助模块已收敛到 `research/common/`。
- `core/shared_price_cache.py` 现承接共享价格缓存；非 `research/` 代码不再静态 import `research`。
- `research/` 现提供 `python -m research list|run <entry>` 独立入口与 `research/requirements.txt` 单独依赖入口；研究输出根目录统一经由 `core.runtime_layout.get_research_runs_root()`，CLI 仅暴露真实 `main()` 入口。
- `research/` 已增加静态导入守卫：研究代码不得静态 import `app` / `ai` / `web` / `tools` / `tests` / `tests_support`，仅复用稳定底层契约。
- `research/` 顶层策略 wrapper 与 `research/slot_search_*` 包壳已删除；`research.strategies.*` 与 `research.searches.*` 是唯一真实实现路径。
- 运行时策略模块加载只接受 `class Strategy(BaseStrategy)`；模板风格文件通过 `strategies.factory.create_strategy_class(...)` 导出该契约。
- `BatchBacktestResult`、`SignalSelectionResult`、`AllocationBuildResult`、`TradeSegmentsBuildResult`、`SignalPipelineResult`、`PortfolioStageResult`、`PortfolioArtifacts`、`PortfolioRunResult` 现统一定义在 `backtest/results.py`；这些 result object 不再暴露 list/dict 兼容外壳。
- 运行时缓存已收敛为轻量 `RuntimeCache`；主链 runner 不再接受旧缓存形参，`create_backtest_context()` 仅在内部按需创建最小运行时缓存。
- 结果对象现统一通过显式工厂构造：`SignalPipelineResult.with_topn()/without_topn()`、`PortfolioStageResult.from_*()`、`PortfolioArtifacts.from_*()`、`PortfolioRunResult.from_data()`；主链已删除宽松 builder。
- `PortfolioArtifacts` 顶层现只保留 `merged_df + signals + topn_segments + stage` 四类稳定产物；摘要/诊断/导出统一通过 `PortfolioRunResult.summary_df_or_none()`、`PortfolioRunResult.require_artifacts()` 与 `PortfolioArtifacts.*_or_none()` 访问派生结果。
- 组合阶段结果对象现已显式携带 broker orders/fills，以及 legacy/slot 的 processed/risk/cost 产物；最终 `PortfolioRunResult` 进一步显式挂载 `PortfolioArtifacts`，诊断与 Web 导出主链优先消费该对象而非回读任何旧缓存镜像。
- `backtest/artifact_outputs.py` 现作为 run artifact 写盘总入口；`backtest/stage_outputs.py` 继续负责组合 stage 文件落盘，signal / evaluation / allocator / broker / netvalue 低层函数已去除写盘副作用。
- `backtest/allocation/allocator.py` 继续保持单文件热路径；交易段结束位置、segment 写回、group-cap 递延候选选择、group-cap 配置解析、初始槽位行构造、日级 slot 准备、日级 signal queue、slot schedule priming、slot 开仓判定、slot/day 收尾、price meta 构造与约束/分散摘要日志已收口到私有 helper，主循环仍保留 `check_meta()` / `check_group()` fast path 与局部变量绑定。
- `backtest/signal/processor.py` 现把策略解析与 `core.market_timing` 装载延后到 index/board filter 真正需要时；普通 TopN 路径，以及已提供 `time_ok` / `board_time_ok` 的历史信号结果，不再无条件触发策略解析，且预计算 timing 标记现会做显式真假值归一化，不再把字符串 `"False"` 误判成 `True`。
- `core/market_timing.py` 与 `backtest/signal/board_cache.py` 现也对策略返回的 `time_ok` / `board_time_ok` 做显式真假值归一化；字符串 `"0"` / `"false"` 不会再被底层 `astype(bool)` 误判，非法值会尽早报错而不是静默放行。
- `core/timing_flags.py` 现作为 timing 标记归一化的共享 helper；`signal/processor.py`、`core/market_timing.py` 与 `backtest/signal/board_cache.py` 共用同一套真假值解析逻辑，但继续保留各自原有的异常类型边界。
- `core/market_timing.py` 现也会在 timing frame 入缓存前完成列校验、日期归一化、稳定排序、真假值归一化与重复 trade_date 去重；后续命中 cache 时不再重复携带未规范化的原始 timing 数据。
- `PortfolioRunResult.stage_timings_sec` 与 `tools/profile_backtest.py` 现提供结构化 profiling 入口；`tools/perf_smoke.py` baseline 已可携带阶段耗时载荷，profile 入口会显式打开阶段计时。
- `core/returns_calculator.py`、`core/trade_state_machine.py` 与 `backtest/netvalue/positions.py` 的 numba 路径已改为按需懒加载；当 `NET_VALUE_JIT=0` / `STATE_MACHINE_JIT=0` 时，不再为一次普通回测额外引入 numba 启动成本。
- `backtest.allocation` / `backtest.netvalue` / `backtest.evaluation` 的包级导出已切到懒加载；纯包导入不会再提前装载重子模块。
- `backtest/portfolio_runner.py` 现也收口为模式级延迟导入：纯导入只保留 `context/results/trade_calendar` 轻依赖，broker/assess/single/plot/artifact writer 会按运行模式再解析。
- `backtest/portfolio_runner.py` 本轮继续保持单文件主编排；signal empty/topn empty 返回、curve/assess 的 pipeline-only 结果、assess TopN 评估兜底与 curve plot 触发逻辑已进一步收口到私有 helper，但没有引入新的调度层。
- `config/sections.py` 保留稳定 re-export 边界，内部已拆成 runtime / integrations / trading 三个 loader 模块，新增守卫测试覆盖 tushare / factors / portfolio / trade_constraints 常见配置口径。
- `core.schema` 现只负责轻量 schema attrs / sort helper / `SignalSchema`；`core.dataframe_schema` 承接 `normalize_*` DataFrame 规范化重逻辑。
- `core.validation.py` 已改为按需导入 `pydantic` 与 `core.models`；默认 `pydantic_validate=0` 时，`import core.schema` 与 `import core.dataframe_schema` 都不会触发 Pydantic 模型构建链。
- `backtest/engine_one_stock.py`、`backtest/engine_batch.py`、`backtest/engine_metrics.py` 现只保留 orchestration；单票数据读取、batch worker 生命周期、trade/equity/stats fastpath 已拆到独立 helper 模块。
- AI 回测执行器与 Web 导出器也已切到显式结果链：`ai/backtest_executor.py` 与 `web/exporter.py` 直接消费 `PortfolioRunResult` / `PortfolioArtifacts`，不再暴露旧缓存调用面；`web/exporter.export_run()` 不再对空输入做弱 fallback。
- `web/execution.py` 现作为 Web 共享执行 helper：统一承接会话执行、artifacts 校验、导出触发与 `completed/no_signal/config_failed/failed` 状态判定。
- `web/backtest_runner.py` 与 `web/library.py` 通过 `web.execution.execute_web_backtest()` 复用同一条 Web 执行链；Web JSON 导出继续在 Web 调用层显式触发，不再作为 session 隐式副作用。
- `web/run_result_payloads.py` 现统一承接 Web 批跑/策略库后台结果 payload 骨架；批跑与策略库不再分别维护相同的 failed/no-signal 结果字典形状。
- `web/progress_state.py` 现统一承接 Web 批跑/策略库后台 progress-state 骨架、运行中快照与完成态 elapsed 计算；两条后台执行链不再分别维护相同 progress 逻辑。
- `web/exporter.require_explicit_artifacts()` 现作为 Web 层统一的 artifacts 边界校验 helper；`web/backtest_runner.py` 与 `web/library.py` 不再重复维护本地 `_require_artifacts()`。
- `web/exporter.py` 现在同时承载共享 payload builder，`web/library.py` 复用同一套导出构建逻辑，避免两处重复 JSON 组装。
- `backtest/execution_semantics.py` 现作为 `core.trade_state_machine.py` 与 `backtest/engine_metrics.py` 之间的唯一执行语义 helper 层，统一 trade flag 解析与 entry/exit window 口径。
- `strategies/validated/` 是通过协议验真的 AI 策略真实目录；旧 `strategies.qualified` 命名已删除。
- `docs/graphs/` 仅作为历史辅助材料；模块命名若与当前代码冲突，以 `CURRENT_ARCHITECTURE.md` 为准。
- AI Web 层说明见 `docs/ai/README.md` 与 `docs/ai/AI_ARCHITECTURE.md`。
- Web 策略库浏览器说明见 `web/README.md`。
