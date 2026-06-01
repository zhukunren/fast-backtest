# Architecture 文档

本目录保留当前有效的架构说明，以及已经完成但仍有回溯价值的执行记录。历史审查、专题报告与 superseded 草案统一放在 `docs/archive/README.md`，避免继续混入主架构入口。

## 当前生效文档

- `docs/architecture/CURRENT_ARCHITECTURE.md`（当前真实架构，持续维护）
- `docs/architecture/PROJECT_STRUCTURE_REVIEW_2026-05-31.md`（2026-05-31 结构审查核验与处理记录；2026-06-01 已完成 core/data/config 显式边界收口、显式缓存生命周期与 import boundary 守卫；当前架构事实仍以 `CURRENT_ARCHITECTURE.md` 为准，原始详细分析见 `PROJECT_STRUCTURE_DETAILED_ANALYSIS.md`）
- `docs/architecture/PARQUET_PANEL_DATA_LAYER_PLAN_2026-05-29.md`（当前新增数据层计划：MySQL 退为迁移/兼容入口，本地 Parquet panel 作为 V1 批量回测主数据源，保留 `build_panel_features(panel)` / `build_panel_signals(panel)` 策略接口）
- `docs/architecture/PANEL_SUMMARY_TABLE_FASTPATH_PLAN_2026-05-28.md`（MySQL `stock_daily_all` panel 快路径执行记录，现作为 Parquet 迁移前置和兼容路径参考）
- `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md`（仓库瘦身边界：入口收口、子系统状态标注与防回潮规则）
- `docs/architecture/SLOT_BROKER_IMPLEMENTATION_PLAN_2026-04-16.md`（`slot_broker` 新模式实施方案：保留槽位资金语义并补券商账单产物，现已扩展到 Web risk-order 视图、真实策略验收记录，以及审查后回修的仓位上限 / 账单排序口径）
- `docs/architecture/WEB_DAILY_HOLDINGS_REVIEW_PLAN_2026-04-17.md`（Web 每日持仓回看实施方案：先接入策略库详情页，再扩充字段，补齐 broker 与通用导出口径，并追加历史表 + CSV/Excel 导出交互、券商式日级账户摘要、成本价 / 浮动盈亏 / 已实现盈亏口径、当日成交调仓摘要与股票/槽位汇总视图，以及后续“只读新版 payload + 初始焦点日优先定位到最近非空持仓日”的收口修正、无效缓存提示、导出链路回修、缩放股数回填、有效股数 / 原始股数拆分与风控缩放标签、最近一轮摘要去重与策略库缓存安全加固，以及最新一轮普通/专业模式降认知负担改造）
- `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md`（当前生效的可维护性保留/延期执行计划）
- `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md`（2026-04-04 技术债审计 + 细化执行方案；2026-05-03 非 V2 / 非 AI 复审后，测试 env/sample 清理降级为 helper 使用规则，并补 `_codex_run/` scratch ignore 边界；2026-05-04 批量 runner 已接入 policy/runtime/price-cache-adapter 收口并保留 `auto` / `serial` / `loky` / `threading`，全局状态已收口为显式 state object；后续新增 debt gate、Pydantic audit、hotpath baseline 与价格缓存公共切片底座）
- `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md`（剩余结构性技术债正式处置准则）
- `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md`（替换窗口正式实施准则）
- `docs/architecture/V1_CLI_EXIT_CODE_PLAN_2026-04-08.md`（V1 CLI 非零退出语义最小实施方案；V2 CLI 继续独立孵化）

## Replacement / V2 相关文档

- `projects/engine_v2/README.md`（V2 独立子项目概览）
- `projects/engine_v2/docs/README.md`（V2 文档索引；集中列出 replacement plan、standalone plan、baseline diff 与相关未来引擎草案）

## 已完成但仍保留的执行记录

以下文档仍保留在本目录，供回溯具体执行批次使用：

- `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md`
- `docs/architecture/REFACTOR_ROADMAP_2026-03-20.md`
- `docs/architecture/refactor_roadmap_p1_p3.md`
- `docs/architecture/REMEDIATION_EXECUTION_PLAN_2026-04-02.md`
- `docs/architecture/BOUNDARY_SLIMMING_EXECUTION_PLAN_2026-04-02.md`
- 以及 2026-04-02 / 2026-04-03 那批 `*_PLAN_YYYY-MM-DD.md` 执行记录

当前回测核心链路（简版）：

```text
strategies (signal)
-> backtest/engine_one_stock + backtest/engine_batch
-> backtest/signal/processor (TopN merge/precheck/timing filters)
-> backtest/allocation/allocator 或 backtest/broker/runner
-> backtest/netvalue/merge
```

说明：

- 当前需要执行的计划以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为准。
- 如果要讨论“剩余结构性技术债到底该继续清还是应该停住并延期”，请优先阅读 `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md`。
- 如果要讨论“替换窗口应该如何真正落地”，请优先阅读 `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md`。
- 如果要跟踪 V2 独立项目进度，请阅读 `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`；如果要先看总览，请从 `projects/engine_v2/docs/README.md` 进入。
- 历史审查、专题报告、旧草案请统一从 `docs/archive/README.md` 进入，不再从本目录 README 平铺展开。
- `docs/graphs/` 属于历史辅助材料；若与代码冲突，以 `docs/architecture/CURRENT_ARCHITECTURE.md` 为准。
- 固定快速回归清单建议分三组执行：

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

- `tools/run_curated_regression.py` 现作为固定快速回归入口的单点 source of truth；如需串行执行三组，可直接运行 `python tools/run_curated_regression.py --group all`，如需查看底层 pytest 命令可加 `--dry-run`。
- 日常最短入口见 `docs/ACTIVE_ENTRYPOINTS.md`。
- 新增债务守卫入口：`python tools/run_curated_regression.py --group gate` 串起 debt-boundary tests、Pydantic audit smoke、perf smoke 与 hotpath smoke；本地 CI 入口 `python tools/ci_smoke.py` 默认也会运行该 gate。
- `tests/test_documentation_contracts.py` 现冻结 `docs/README.md`、本文件与当前生效计划中的固定快速回归入口说明，避免文档索引与回归入口说明继续漂移。
