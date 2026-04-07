# Docs Index

This folder contains project documentation. Key areas:

- `docs/architecture/` - Architecture notes and module responsibilities.
- `docs/graphs/` - Generated call graphs and dependency visuals (historical snapshots, refresh with `python tools/render_graphs.py`).
- `docs/validation/` - Validation and schema notes.
- `docs/ai/` - AI workflow and web-layer architecture.
- `docs/archive/` - Historical documents and snapshots.
- `docs/factor_research_plan.md` - Proposed factor-discovery pivot: architecture, metrics, and paper experiment plan.
- `docs/factor_subsystem_implementation_plan.md` - Independent factor subsystem implementation record and status tracker.
- `docs/factor_strategy_prompt_templates.md` - Copy-ready prompts for factor development, factor iteration, and factor-driven strategy composition.
- `docs/validation/strategy_validation.md` - Structured strategy validation workflow, protocol, and report outputs.
- `docs/architecture/REFACTOR_ROADMAP_2026-03-20.md` - Incremental refactor roadmap with phased tasks and rollout order.
- `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` - Current maintainability execution plan; keeps low-risk refactors and defers framework-heavy redesign, and now includes the post-audit technical-debt cleanup backlog.
- `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md` - Detailed audit and phased cleanup plan for the current technical-debt list, explicitly constrained by “no extra system complexity” and tight performance headroom.
- `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md` - Formal handling guide for the remaining structural technical debt: what can still be cleaned incrementally, what should be frozen with guards/tests, what should stay deferred, and what must wait for a replacement window.
- `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md` - Formal implementation guide for the replacement window: baseline freeze, independent V2 maturation, thin adapters, shadow runs, rollout gates, and single-switch rollback.
- `docs/architecture/refactor_roadmap_p1_p3.md` - Scoped follow-up roadmap for allocator, stage-result contracts, and execution adapters; use with `CURRENT_ARCHITECTURE.md`.
- `docs/architecture/REMEDIATION_EXECUTION_PLAN_2026-04-02.md` - Completed high-risk remediation execution record for strategy packaging, execution semantics, research scripts, and runtime-cache slimming.
- `docs/architecture/BOUNDARY_SLIMMING_EXECUTION_PLAN_2026-04-02.md` - Ongoing maintainability slimming plan for research isolation, AI/Web session boundaries, and import/API guards.
- `docs/architecture/RESEARCH_SUBSYSTEM_ISOLATION_PLAN_2026-04-02.md` - Execution record for making `research/` a clearer standalone subsystem with its own CLI, dependency entry, and boundary guards.
- `docs/architecture/RESEARCH_API_BOUNDARY_CLEANUP_PLAN_2026-04-02.md` - Execution record for deleting research compatibility shells and removing legacy backtest facade/container APIs.
- `docs/architecture/RESULT_CONTRACT_HARDENING_PLAN_2026-04-02.md` - Execution record for centralizing result contracts, deleting permissive builders, and tightening app/web explicit-result boundaries.
- `docs/architecture/ARTIFACT_BOUNDARY_FREEZE_PLAN_2026-04-03.md` - Execution record for slimming `PortfolioArtifacts`, centralizing result accessors, and freezing the new artifact/public API boundary.
- `docs/architecture/EXECUTION_SEMANTICS_AND_VALIDATED_PACKAGE_PLAN_2026-04-03.md` - Execution record for unifying execution semantics helpers and renaming the validated strategy package.
- `docs/architecture/STAGE_BOUNDARY_AND_PERF_FREEZE_PLAN_2026-04-03.md` - Execution plan for splitting stage compute/output side effects and freezing profiling/perf contracts.
- `docs/architecture/SIGNAL_EVALUATION_OUTPUT_AND_HOTPATH_OPT_PLAN_2026-04-03.md` - Execution plan for unifying signal/evaluation artifact writes and optimizing profiled hot paths.
- `docs/architecture/STARTUP_IMPORT_AND_BOUNDARY_SLIMMING_PLAN_2026-04-03.md` - Execution plan for startup import optimization, lazy package exports, and validation-chain slimming.
- `docs/architecture/CORE_SURFACE_AND_SCHEMA_SPLIT_PLAN_2026-04-03.md` - Execution record for slimming `core` public imports and splitting `core.schema` into light/heavy layers.
- `docs/architecture/ENGINE_HOTPATH_SPLIT_PLAN_2026-04-03.md` - Execution record for splitting `engine_one_stock` / `engine_batch` / `engine_metrics` into clearer hot-path helpers.
- `docs/architecture/ENGINE_HOTPATH_PERF_RECOVERY_PLAN_2026-04-03.md` - Execution record for recovering startup/import regressions, fast-pipeline side effects, and single-stock hot-path overhead.
- `docs/architecture/IMPORT_BOUNDARY_AND_HOTPATH_API_CLEANUP_PLAN_2026-04-03.md` - Execution record for deleting `portfolio_runner` facades and the `backtest` root-package compatibility re-exports.
- `docs/architecture/SYSTEM_SLIMDOWN_MAINLINE_PLAN_2026-04-03.md` - Mainline slimming record for collapsing session-entry facades and unifying Web artifact-boundary helpers.
- `docs/architecture/WEB_EXECUTION_CHAIN_SLIMDOWN_PLAN_2026-04-03.md` - Execution record for consolidating the web batch-runner and library execution chains behind shared helpers.
- `docs/architecture/SERVICE_LAYER_SLIMDOWN_PLAN_2026-04-03.md` - Execution plan for shrinking session/bootstrap metadata coupling and splitting strategy-validation service internals.
- `research/README.md` - Research subsystem usage, `python -m research` entrypoints, dependency install path, and run-output conventions.

Recommended reading order:

1. `docs/handbook.md` - Practical handbook (run chain, config, conventions, commands).
2. `docs/architecture/CURRENT_ARCHITECTURE.md` - Current architecture map.
3. `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md` - Refactor delivery summary.
4. `docs/code_review.md` - Code review report (all items fixed, kept for traceability).
5. `docs/ai/README.md` - AI strategy generation workflow.
6. `docs/factor_research_plan.md` - Factor-oriented research pivot for paper planning.
7. `docs/factor_subsystem_implementation_plan.md` - Factor domain implementation phases and completed status.
8. `docs/factor_strategy_prompt_templates.md` - Prompt templates for Codex / Claude Code workflows.
9. `docs/validation/strategy_validation.md` - Strategy validation protocol and formal report workflow.
10. `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` - Current active keep/defer execution plan for maintainability work, including the remaining technical-debt cleanup priorities after the 2026-04-04 audit.
11. `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md` - Detailed technical-debt audit and phased remediation sequence under the current “no added complexity / perf headroom tight” constraint.
12. `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md` - Formal rulebook for handling the remaining structural debt after the low-risk line and `strategy_loader` line were archived; use this before reopening any deferred structural item.
13. `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md` - Formal implementation guide for the replacement window, including shadow mode, adapter boundaries, rollout phases, hard gates, and rollback requirements.
14. `docs/architecture/REFACTOR_ROADMAP_2026-03-20.md` - Current incremental refactor execution plan.
15. `docs/architecture/refactor_roadmap_p1_p3.md` - Supplemental scoped roadmap aligned to the current repository state.
16. `docs/architecture/REMEDIATION_EXECUTION_PLAN_2026-04-02.md` - Completed step-by-step remediation record for the 2026-04-02 cleanup round.
17. `docs/architecture/BOUNDARY_SLIMMING_EXECUTION_PLAN_2026-04-02.md` - Current execution record for research isolation and AI/Web boundary slimming.
18. `docs/architecture/RESEARCH_SUBSYSTEM_ISOLATION_PLAN_2026-04-02.md` - Research subsystem isolation phases, validation commands, and completion log.
19. `docs/architecture/RESEARCH_API_BOUNDARY_CLEANUP_PLAN_2026-04-02.md` - Research compatibility-shell cleanup and explicit result-API cleanup record.
20. `docs/architecture/RESULT_CONTRACT_HARDENING_PLAN_2026-04-02.md` - Result-contract hardening record for explicit factories and app/web strict-input cleanup.
21. `docs/architecture/ARTIFACT_BOUNDARY_FREEZE_PLAN_2026-04-03.md` - Artifact-boundary freezing record for nested `PortfolioArtifacts` and unified result accessors.
22. `docs/architecture/EXECUTION_SEMANTICS_AND_VALIDATED_PACKAGE_PLAN_2026-04-03.md` - Execution-semantics boundary unification and `strategies.validated` package cleanup record.
23. `docs/architecture/STAGE_BOUNDARY_AND_PERF_FREEZE_PLAN_2026-04-03.md` - Stage compute/output boundary cleanup and profiling/perf freeze execution plan.
24. `docs/architecture/SIGNAL_EVALUATION_OUTPUT_AND_HOTPATH_OPT_PLAN_2026-04-03.md` - Signal/evaluation artifact-write unification and hot-path optimization record.
25. `docs/architecture/STARTUP_IMPORT_AND_BOUNDARY_SLIMMING_PLAN_2026-04-03.md` - Startup import optimization and boundary-slimming record.
26. `docs/architecture/CORE_SURFACE_AND_SCHEMA_SPLIT_PLAN_2026-04-03.md` - `core` facade slimming and schema light/heavy split record.
27. `docs/architecture/ENGINE_HOTPATH_SPLIT_PLAN_2026-04-03.md` - Engine hot-path split record for single/batch/metrics orchestration cleanup.
28. `docs/architecture/ENGINE_HOTPATH_PERF_RECOVERY_PLAN_2026-04-03.md` - Perf-recovery record for mode-specific lazy imports, fast-pipeline side-effect cleanup, and single-stock hot-path recovery.
29. `docs/architecture/IMPORT_BOUNDARY_AND_HOTPATH_API_CLEANUP_PLAN_2026-04-03.md` - Import-boundary cleanup record for removing `portfolio_runner` thin facades and `backtest` root-package re-exports.
30. `docs/architecture/SYSTEM_SLIMDOWN_MAINLINE_PLAN_2026-04-03.md` - Mainline slimming record for removing `app/session_overrides.py` and centralizing Web artifact-boundary helpers.
31. `docs/architecture/WEB_EXECUTION_CHAIN_SLIMDOWN_PLAN_2026-04-03.md` - Web execution-chain slimming record for centralizing batch/library session execution and status resolution.
32. `docs/architecture/SERVICE_LAYER_SLIMDOWN_PLAN_2026-04-03.md` - Execution record for centralizing session metadata updates and splitting strategy-validation internals into `app/strategy_validation/`.

Notes:
- Signal pipeline public entry is `backtest/signal/processor.py:run_signal_pipeline()`.
- `docs/handbook.md` 中的输出章节已包含主程序回测诊断文件 `output/run_meta/<run_id>_diagnostics.json`。
- `app/` 应用层已收口为 bootstrap / session / diagnostics / summary 几个明确入口，CLI 薄入口现直接收口到 `app/__init__.py:run_application()`。
- `app/__init__.py:run_application()` 现通过私有 lazy loader 在调用时解析 `get_config()` 与 session service；纯 `import app` 不会再提前拉起 config/session/backtest 链。
- `main.py` 与 `web/__main__.py` 现也使用同类 lazy entry loader；纯导入入口模块不会提前装载 app 或 Flask 服务链。
- `tools/validate_strategy.py`、`tools/evaluate_factor.py` 与 `tools/check_topn_slice.py` 现也保持轻量导入边界；纯导入工具模块不会提前拉起 config/app/factorlab/pandas 重依赖，且 `check_topn_slice.py` 在默认 `paths.signal_data` 缺失时会继续回退检查 `_compare_results/current|clean`。
- 2026-04-04 这轮技术债清单的真假审计与批次顺序，统一记录在 `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md`；当前生效约束仍以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为准。
- `backtest/results.py` 继续保持嵌套结果契约，但 `PortfolioRunResult` / `PortfolioArtifacts` 已补充常用读侧访问器；净值曲线读侧优先走 `net_value_df_or_none()` / `require_net_value_df()`，curve 摘要判定优先走 `has_curve_summary_metrics()`，不再让 `app/`、`web/`、`ai/` 在消费侧重复维护 `sum_net_value` 与空结果检查。
- `app/diagnostics/`、`app/run_summary_support.py`、`ai/backtest_executor.py` 与 `web/execution.py` 现也统一通过 `PortfolioRunResult.net_value_df_or_none()` / `require_net_value_df()` / `has_curve_summary_metrics()` 与 `artifacts_or_none()` 读取显式结果，进一步减少直接访问 `result.data` / `result.artifacts`。
- `config/loader_utils.py` 现集中承接环境变量别名优先级（如 `OFFSET_DAYS/LOOKBACK_DAYS`、`TUSHARE_TOKEN/TS_TOKEN`）以及轻量 CSV/env 读取 helper，保持现有 dataclass + INI 语义不变。
- `config/sections_runtime.py` 现也继续在 `build_backtest()` / `build_run()` / `build_performance()` / `build_strategy()` 内收口 section 级 helper；`build_paths()` 与常用 env/default 读取不再散落成重复 `pick_*` 样板。
- `config/sections_integrations.py` 现也已在 `mysql` / `tushare` / `ai` / `diagnostics` / `factors` loader 内统一 section 级 helper；custom env alias、provider 默认值与 clamp 逻辑保持原状。
- `config/sections_trading.py` 也已在文件内收口 section 级 pick helper；`transaction_cost` / `portfolio` / `trade_constraints` loader 的重复 `pick_*` 样板进一步减少。
- `config/overrides.py` 现也把 path/tuple/grouping 的覆盖解析拆成私有 helper；同一 section 内的覆盖会按 dataclass 字段顺序应用，`paths.data_root` 与 `paths.signal_data` 这类相关路径覆盖不再意外依赖旧 base path。
- `config/app_config.py` 现也把 config root、候选 ini 路径与 section 编排拆成私有 helper；`tushare` 继续显式复用 `backtest` 配置对象，错误包装语义保持不变。
- `config/models.py` 现补了显式 `__all__`；`config/__init__.py` 直接复用该导出集合来稳定包级 dataclass re-export，避免重复维护模型名列表。
- `config/parsing.py` 现也把 int/float 共用解析与 blank path 处理收口到私有 helper；`resolve_path()` 的空路径语义改为显式表达，并由 helper 测试冻结。
- `config/loader_utils.py` 现也把数值 bounds clamp 收口到私有 helper；测试侧优先依赖公开 `config` 包导出，而不是继续直连 `config.app_config` 里的 dataclass 名字。
- 测试分层当前继续采用 marker 渐进收口，不做目录大迁移；推荐入口为 `python -m pytest -m unit -q`、`python -m pytest -m integration -q` 与 `python -m pytest -m e2e -q`，核心分层样例由 `tests/test_pytest_marker_contracts.py` 冻结。
- 当前 marker 样例已覆盖 config/tool entrypoint、import/runtime boundary、app diagnostics、AI executor、web execution/export，以及 core state machine、engine fastpath、engine copy-on-write signal path、signal precheck/payload extra columns/no-signals、segment contracts/order、trade return consistency、trading allocator、net value merge/positions next-open/close-jit、broker allocator/cost/plan/weighting/same-day rebuy/edge regressions、signal TopN pipeline、TopN signal segments、TopN trade segment summary 等高价值回归模块，后续仅在新增核心边界出现时再按同一模式补点状样例。
- `pytest.ini` 现声明 `unit` / `integration` / `e2e` / `slow` marker；仓库暂不迁移测试目录，只做最小分层和筛选入口。
- 固定快速回归清单建议分三组执行：

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```
- `tools/run_curated_regression.py` 现作为固定快速回归入口的单点 source of truth；如需串行执行三组，可直接运行 `python tools/run_curated_regression.py --group all`，如需查看底层 pytest 命令可加 `--dry-run`。
- `tests/test_documentation_contracts.py` 现冻结 `docs/README.md`、`docs/architecture/README.md` 与当前生效计划中的固定快速回归入口说明，避免索引与回归入口说明继续漂移。
- `tests/test_runtime_cache_boundaries.py` 现额外冻结 `app/`、`ai/`、`web/`、`tools/`、`tests_support/`、`research/` 消费层不得直接读取裸 `result.data` / `result.artifacts`；优先通过 `PortfolioRunResult` 访问器读取显式结果。
- `tools/perf_smoke.py` 现优先使用结构化 `profile.elapsed_sec` 作为性能比较口径，避免 Windows subprocess 冷启动波动把 smoke 结果误判成真实回归；总耗时 `elapsed_sec` 仍会继续记录到输出 JSON，并支持 `PERF_SMOKE_TMP_ROOT` / `PERF_SMOKE_OUTPUT_ROOT` 覆盖 perf 临时目录与结果输出目录。
- `tools/profile_backtest.py` 现会在启动 offline smoke 结构化计时前预热 runner/import 栈，尽量让 `profile.elapsed_sec` 聚焦真实回测路径，而不是一次性模块导入成本。
- `app/runtime_bootstrap_service.py` 继续保持前置装配入口；config 校验失败、策略加载失败与 run-start 摘要的局部重复已收口到私有 helper，非 quiet 输出也统一走 `ctx.raw_print`，并由 `tests/test_runtime_bootstrap_service.py` 冻结边界。
- `app/backtest_session_service.py` 现同时承接基础会话入口 `run_backtest_session()` 与配置覆盖入口 `run_backtest_session_with_overrides()`；AI/Web 不再依赖额外的 `session_overrides` facade。
- `app/backtest_session_service.py` 现作为 CLI / Web 共用会话入口；Web 批跑与策略库缓存链已不再通过环境变量拼装回测配置，Web JSON 导出也已收口到 Web 调用层显式触发。
- `app/backtest_session_service.py` 在本轮继续保持单一 orchestrator；已把 strategy contract 绑定、running metadata callback 与 completed outcome 收口到私有 helper，没有再新增 facade / manager / service 层。
- 2026-04 那组“全面架构改造”长文档已删除；当前只保留 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 作为生效计划。
- `app/session_metadata.py` 现作为 session run metadata 的单点 helper；`RuntimeBootstrapService` 与 `backtest_session_service` 不再各自拼装 running/failed/completed 状态，Web/AI/strategy validation 也统一通过 `read_session_meta_status()` / `read_session_meta_reason()` 读取失败态元数据。
- `core/runtime_reset.py` 现作为主执行链显式运行时 reset 入口；`core/reset_registry.py` 仅保留兼容/测试 fallback 角色。
- `backtest/constraints.py` 中 `HardRuleConstraint.check()` 不再是“永远成功”的空兼容壳；非热路径兼容调用现会安全委托给 `check_meta()` 或 `is_tradable()`，且 `meta` / `idx` 必须成对提供，allocator 热路径仍直接走 `check_meta()`。
- `core/reset_registry.py` 在按名字执行未知 callback 时，报错现会携带当前可用 callback 名单，便于排查兼容/测试 fallback 配置问题；单个 callback 名也可直接按字符串传入，而不会被误拆成逐字符执行。
- `ai/auth_system.py` 的旧明文密码迁移兼容现只处理合法的用户 dict 记录；损坏条目会被跳过而不是在启动时打断迁移，格式损坏的 `pbkdf2_sha256$...` 也不会再回退成明文比较成功，坏 `created_at` 与损坏用户记录上的 VIP 升降级也不会再打断认证流程。
- `backtest/allocation/allocator.py` 现也把 group-cap 配置解析、日级 slot 准备、日级 signal queue、slot schedule priming、slot 开仓判定、slot/day 收尾、price meta 构造与候选分配主循环统一收口到私有 helper；主循环不再混写 `avail_by_day_idx` 出队、next-date 判定、slot 排序、staggered reentry 开口判定、空槽补行/重排队、price meta 构造与候选价格检查/segment 写回分支。
- `backtest/signal/processor.py` 现会显式归一化预计算的 `time_ok` / `board_time_ok` 标记；历史信号里的 `"false"` / `"0"` 不会再被当成真值，且板块过滤会区分“全部取数失败”与“过滤结果本来就全 False”。
- `core/market_timing.py` 与 `backtest/signal/board_cache.py` 现也会显式归一化策略返回的 timing 标记；`"false"` / `"0"` 不会再在底层对齐或缓存阶段被误判成真值，非法值会直接报错。
- `core/timing_flags.py` 现作为 timing 标记归一化的共享 helper；`processor` / `market_timing` / `board_cache` 不再各自维护一份真假值解析逻辑，错误类型仍按原调用点保持 `ValueError` 或 `DataValidationError`。
- `core/market_timing.py` 现还会在 timing frame 入缓存前完成列校验、日期归一化、稳定排序和重复 trade_date 去重；后续命中 timing cache 时拿到的是已规范化数据。
- `app/diagnostics_service.py` 现保持薄 orchestration 入口；单次诊断、多起始点复跑、snapshot 与写盘 helper 已拆到 `app/diagnostics/`，其中 `app/diagnostics/multi_start.py` 统一承接 multi-start rerun config 与 diagnostics kwargs 展开。
- `app/run_summary_service.py` 继续作为控制台摘要入口，但 assess 汇总计算、curve 模式结果 payload 与摘要行拼装已收口到 `app/run_summary_support.py`。
- `app/strategy_validation_service.py` + `app/strategy_validation/` + `tools/validate_strategy.py` 现提供统一策略验真入口；service 只保留 orchestration，协议/执行/gate/reporting 已拆到子模块。
- `ai/web_jobs.py` 现通过私有 job-state helper 统一后台任务的 `running/error/done` 状态、progress payload 与错误收尾逻辑，避免回测任务与 VIP 任务双份维护同类状态机代码。
- `ai/web_routes_jobs.py` 现本地承接 legacy `/api/status` payload 组装，并复用共享 job lookup / result payload cache helper；`/api/jobs/<id>/status` 与结果 payload 中的文件列表也统一按大小写无关顺序输出，降低前端与测试抖动。
- `ai/web_server.py` 现把作业态与登录限流态收口到模块私有 state object；路由 wiring 继续复用原有 runtime，但不再平铺维护多组 `JOB_*` / `USER_LAST_*` / `LOGIN_*` 模块级变量。
- `ai/log_viewer.py` 的日志文件枚举现统一按大小写无关顺序返回，命令行 `--list` 与测试环境下的文件列表输出不再依赖文件系统大小写排序差异。
- `web/data_reader.py` 现对 `run_meta` 的 stem fallback 采用“最新 `run_id` + 稳定排序扫描”规则；策略库读取历史模块名结果时不再依赖文件扫描顺序。
- 诊断配置已从 `[ai]` 独立到 `config/config.ini` 的 `[diagnostics]` section。
- 因子研究子系统采用独立 `factors/` + `factorlab/` 分层，并通过 `tools/evaluate_factor.py` 作为独立入口，不嵌入主回测链。
- `data/` 现只保留运行时数据访问模块；研究策略、搜索脚本已迁到 `research/`，共享 helper 进一步收敛到 `research/common/`。
- `core/shared_price_cache.py` 现承接共享价格帧缓存能力；生产侧与测试不再从 `research/` 引用共享运行时模块。
- `research/` 现进一步分为 `research/strategies/`、`research/search_*.py`、`research/searches/`、`research/probes/`、`research/common/` 和 `research/_runs/`；`tools/` 不再承载研究搜索实现，顶层研究入口统一通过 `python -m research list|run <entry>` 暴露，且 CLI 仅枚举真正定义 `main()` 的入口。
- `research/requirements.txt` 现作为 research 子系统单独依赖入口；研究运行产物根目录统一经由 `core.runtime_layout.get_research_runs_root()`。
- `research/` 已增加静态导入边界守卫：研究代码不得静态 import `app`、`ai`、`web`、`tools`、`tests`、`tests_support`。
- `research/` 顶层策略 wrapper 与 `research/slot_search_*` 包壳已删除；`research.strategies.*` 与 `research.searches.*` 现为唯一真实实现路径。
- 运行时策略加载已收口为 `class Strategy(BaseStrategy)`；`research/common/strategy_proxy.py` 是唯一保留按路径/pyc 装配研究策略的内部桥接点。
- 组合阶段结果对象已完全替代旧缓存回读路径作为 broker / allocator / netvalue 阶段产物交换介质；broker orders/fills 与 legacy/slot processed/risk/cost 结果均已显式挂在阶段 result 对象上。
- `legacy/slot` 净值合并也已补充结构化 merge result；阶段结果对象现可显式携带 processed/risk/cost 产物。
- 运行结果现已显式挂载 `PortfolioArtifacts`；其顶层只保留 `merged_df + signals + topn_segments + stage` 四类稳定产物，主程序诊断、AI 诊断、Web 导出统一通过 `PortfolioRunResult.summary_df_or_none()` / `require_artifacts()` 与 `PortfolioArtifacts.*_or_none()` 访问派生结果；`RuntimeCache` 仅保留运行时价格缓存与输出清理职责。
- 批量回测/信号流水线/交易段/净值合并现已形成完整显式数据流；`run_portfolio_backtest_result()` 与 `merge_net_value_result_from_trading_dfs()` 现为唯一公开执行入口，旧裸 DataFrame facade 已删除。
- `BatchBacktestResult`、`SignalSelectionResult`、`AllocationBuildResult` 不再伪装成 list/dict 容器，调用方统一显式访问 `.summaries` / `.topn_df` / `.trading_dfs`。
- Web 批跑与策略库缓存链也已切到 `run_portfolio_backtest_result()` + `PortfolioRunResult.artifacts`。
- `SignalPipelineResult` / `PortfolioStageResult` / `PortfolioArtifacts` / `PortfolioRunResult` 已集中定义在 `backtest/results.py`，主链统一通过显式工厂构造结果对象。
- `web/exporter.export_run()` 现只接受显式 `PortfolioArtifacts`，或携带 `artifacts` 的 `PortfolioRunResult`；`web/exporter.require_explicit_artifacts()` 已作为 Web 层统一 artifacts 边界校验 helper；`RunSummaryService.print_final_summary()` 也只接受显式 `PortfolioRunResult`。
- `web/execution.py` 现统一承接 Web 批跑与策略库的共享执行链：会话执行、artifacts 校验、导出触发与 `completed/no_signal/config_failed/failed` 状态判定不再在 `web/backtest_runner.py` 与 `web/library.py` 双份维护。
- `web/run_result_payloads.py` 现统一承接 Web 批跑与策略库后台任务的结果字典骨架与 duration 回填；`web/backtest_runner.py` 与 `web/library.py` 不再双份维护相同 payload 形状。
- `web/progress_state.py` 现统一承接 Web 批跑与策略库后台任务的 progress-state 空对象、运行中快照与完成态 elapsed 回填；`web/backtest_runner.py` 与 `web/library.py` 不再双份维护相同 progress 逻辑。
- `backtest/artifact_outputs.py` 现作为 run artifact 写盘总入口；signal / evaluation / allocator / broker / netvalue 低层函数已收口为纯计算 + 结构化结果返回，其中 `backtest/stage_outputs.py` 负责 stage 文件落盘。
- `backtest/allocation/allocator.py` 继续保持单文件热路径，但交易段结束位置、segment 写回、group-cap 递延候选选择、group-cap 配置解析、初始槽位行构造、日级 signal queue、slot schedule priming、slot 开仓判定、slot/day 收尾、price meta 构造与约束/分散摘要日志都已收口到私有 helper；主循环仍保留 `check_meta()` / `check_group()` fast path 与局部变量绑定。
- `backtest/signal/processor.py` 现把策略解析与 `core.market_timing` 装载延后到 index/board filter 真正需要时；普通 TopN 路径，以及已提供 `time_ok` / `board_time_ok` 的历史信号结果，不再无条件触发策略解析。
- `PortfolioRunResult.stage_timings_sec` + `tools/profile_backtest.py` 现提供结构化阶段耗时入口；`tools/perf_smoke.py` 的 baseline 记录已包含 profiling 载荷，profile 入口会显式打开阶段计时。
- `backtest.allocation` / `backtest.netvalue` / `backtest.evaluation` 的包级导出已切到懒加载；`core.validation.py` 也已改为仅在 `pydantic_validate=1` 时按需装载 `pydantic` / `core.models`。
- `backtest/portfolio_runner.py` 现进一步按运行模式延迟解析 broker / assess / single / plot / artifact writer 依赖；`FAST_PIPELINE=1` 下不会再写 `strategy_spec.json` 或触发 artifact writer。
- `backtest/portfolio_runner.py` 本轮继续保持单文件主编排，只通过私有 helper 收口 signal empty/topn empty 返回、curve/assess 的 pipeline-only 结果、assess TopN 评估失败兜底与 curve plot 触发逻辑；没有新增公共 API，也没有改热路径计算。
- `config/sections.py` 现保留稳定 re-export 边界，内部已拆成 runtime / integrations / trading loader 模块，并由 `tests/test_config_sections.py` 冻结常见 env/default 守卫。
- `core.schema` 现只保留轻量 schema attrs / sort helper / `SignalSchema`；`normalize_signal_frame()` / `normalize_price_frame()` / `normalize_trade_output()` 已迁到 `core.dataframe_schema`。
- `backtest/engine_one_stock.py`、`backtest/engine_batch.py`、`backtest/engine_metrics.py` 已收口为 orchestration 入口；数据读取、worker 生命周期、trade/equity/stats fastpath 细节已拆到各自 helper 模块。
- `ai.BacktestExecutor` 默认不再要求预建任何历史缓存容器。
- Web 策略库的运行态目录已统一迁到 `output/library/`，不再把缓存/源码快照放在 `web/` 源码树下。
- `strategies/` 已恢复为直接目录布局：`builtin/`、`generated/`、`validated/` 即真实实现目录；`strategies/catalog/` 兼容层已移除。
- `backtest/execution_semantics.py` 现作为执行语义 helper 单点：统一 trade flag 解析、entry/exit flag/window 推导与 `engine_metrics.py` 的消费边界。
- AI Web 前端构建产物已统一迁到 `output/ui/ai_frontend_dist/`，不再放在 `ai/` 源码树下。
- AI 迭代输出默认目录已统一为 `output/ai_runs/`。
- AI 日志默认目录已统一为 `output/logs/ai/`，不再写入 `ai/` 源码树。
- `config.apply_config_overrides()` + `core.runtime_flags.py` 已用于替代 Web 运行期对 `STRATEGY_MODULE` / `RUN_QUIET` / `TAG_LOG_PATH` 等全局环境状态的直接写入。
- 已补充 `tests/test_offline_smoke_baseline.py` + `tests/baselines/offline_smoke_curve_baseline.json`，用于冻结离线样本的信号/净值口径。
- `docs/handbook.md` 已补充 `[portfolio].slot_assignment_mode=fixed|round_robin`、`enable_group_diversify=0|1` 与 `[portfolio].diversify_group_by/max_per_group_per_day/group_cap_fallback`，用于说明 legacy/slot 的槽位顺序与“自定义列 + cap”同日候选分散控制；其中 `diversify_group_by=industry` 会从 `stock_basic` / `pro.stock_basic` 自动映射补列。
- `backtest/portfolio_signals.py` 现作为 allocator / broker 共用的组合信号预处理入口，统一排序、候补合并与末日 `next_open` 过滤口径。
- Web 仪表盘导出与策略库缓存导出已共享同一套 payload builder，重复导出逻辑已收敛。
- `docs/graphs/` contains historical snapshots and may lag; treat `CURRENT_ARCHITECTURE.md` as source of truth.
- 历史/归档文档中的路径示例已按当前目录结构做过基础对齐；若与现行代码仍有冲突，以 `docs/handbook.md` 和 `docs/architecture/CURRENT_ARCHITECTURE.md` 为准。
- `docs/architecture/refactor_roadmap_p1_p3.md` 现为补充性路线图，不替代 `CURRENT_ARCHITECTURE.md` 与 `REFACTOR_ROADMAP_2026-03-20.md`。
- `web/` module provides a Flask-based strategy library browser and backtest runner (see `web/README.md`).
