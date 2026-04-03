# research / API 边界清理执行计划（2026-04-02）

本文档用于跟踪本轮 `research/` 兼容壳清理与主回测显式 result API 收口的执行顺序、阶段目标、验收标准与验证记录。

目标：

1. 删除 `research/` 内部残余的兼容壳与历史目录形态，让 `research.strategies` / `research.searches` 成为唯一真实实现目录
2. 收紧主回测公开调用面，去掉只为历史 DataFrame / dict 习惯保留的 helper facade，统一显式 result object 契约
3. 补强守卫测试与文档，防止 research 顶层 wrapper、兼容包壳与旧 API 再次回流

约束：

- 本轮继续保持“不做兼容壳、不保留旧接口”的原则
- 每完成一个阶段，必须先通过该阶段测试再进入下一阶段
- 每个阶段完成后，必须同步更新本文档中的状态、摘要与验证记录
- 优先保证显式 result object、可读 import 边界与后续重构可维护性

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 计划落盘并建立记录格式 | `docs/architecture/RESEARCH_API_BOUNDARY_CLEANUP_PLAN_2026-04-02.md` | 文档创建完成 |
| Phase 1 | completed | 删除 research 顶层兼容 wrapper 与 slot-search 包壳，收紧 research CLI 入口发现 | `research/` `tests/` | research 边界回归 |
| Phase 2 | completed | 删除主回测旧 facade，统一显式 result object 契约 | `backtest/` `tests/` | result/API 回归 |
| Phase 3 | completed | 更新文档索引与当前架构说明，并完成最终全链回归 | `docs/` `tests/` | 最终回归 / offline smoke |

---

## Phase 0 - 计划与记录基线

状态：completed

输出：

- 建立本执行计划文档
- 明确本轮聚焦 research 兼容壳清理与 result/API 边界收口

验证：

- 无代码测试；以文档落盘为准

---

## Phase 1 - research 兼容壳清理

状态：completed

问题：

- `research/*.py` 中仍保留大量仅做 `from research.strategies... import *` 的顶层 wrapper
- `research/slot_search_*` 仍是通过 `__path__` 指向 `research/searches/*` 的兼容包壳
- `research/cli.py` 当前按顶层 `.py` 文件枚举入口，内部模块也可能被错误暴露为可运行入口

执行项：

1. 删除顶层 research 策略 wrapper，统一以 `research.strategies.*` 作为唯一策略实现路径
2. 删除 `research/slot_search_*` 兼容包壳，统一以 `research.searches.slot_search_*` 作为唯一包路径
3. 更新 research 内部 import 到真实实现路径
4. 收紧 `research/cli.py`，只发现真正定义 `main()` 的可运行入口
5. 增加守卫测试，禁止 wrapper 文案、包壳目录与错误 CLI 暴露回流

验收标准：

- `research/` 顶层不再存在“Compatibility wrapper for moved research strategy module.” 文件
- `research/slot_search_*` 顶层兼容包壳目录被删除
- `python -m research list` 只枚举真实可运行入口，不再暴露内部模块

阶段测试：

```powershell
python -m pytest tests/test_research_subsystem_boundaries.py tests/test_import_boundaries.py tests/test_research_search_modules.py tests/test_basic.py -q
```

完成记录：

- 已删除 `research/` 顶层 95 个仅做 `from research.strategies... import *` 的策略 wrapper 文件，`research.strategies.*` 现为唯一真实策略实现路径
- 已删除 `research/slot_search_notiming_t2/` 与 `research/slot_search_tighter_loosemom/` 顶层兼容包壳，`research.searches.slot_search_*` 现为唯一真实搜索包路径
- 已修正 `research/strategies/close_strength_breakout_sector_i10.py`、`research/strategies/gen1011_vcp_breakout_sector_i10.py`、`research/strategies/gen1012_gap_reclaim_sector_i10.py` 对旧顶层 wrapper 的引用
- 已收紧 `research/cli.py`：入口发现现基于 AST 仅枚举真正定义 `main()` 的顶层模块
- 已更新 `research/README.md`、`research/searches/README.md`、`research/strategies/README.md` 与守卫测试，删除关于兼容 wrapper / 兼容包壳的旧口径

验证结果：

- `python -m pytest tests/test_research_subsystem_boundaries.py tests/test_import_boundaries.py tests/test_research_search_modules.py tests/test_basic.py -q` -> `23 passed`

---

## Phase 2 - 显式 result / API 收口

状态：completed

问题：

- `run_portfolio_backtest()` 与 `merge_net_value_from_trading_dfs()` 仍保留旧的裸 DataFrame facade
- `BatchBacktestResult`、`AllocationBuildResult` 等对象仍保留 `Sequence` / `Mapping` 兼容行为，允许调用方继续按旧 list/dict 习惯消费
- `PortfolioStageRunner` 内部仍兼容 `build_trade_segments()` 返回 dict 的旧分支

执行项：

1. 删除 `backtest.run_portfolio_backtest()` / `backtest.portfolio_runner.run_portfolio_backtest()` 旧 facade
2. 删除 `backtest.netvalue.merge.merge_net_value_from_trading_dfs()` 旧 facade
3. 移除 `BatchBacktestResult` / `SignalSelectionResult` / `AllocationBuildResult` 中仅为旧调用习惯保留的容器兼容行为
4. 让主链与测试统一改为显式访问 `.summaries` / `.topn_df` / `.trading_dfs` / `NetValueMergeResult.merged_df`
5. 补充守卫测试，冻结新的公开 API 边界

验收标准：

- 主回测与净值合并公开入口只保留显式 result object 版本
- 调用方不再依赖 result object 的 list/dict 兼容行为
- `PortfolioStageRunner` 不再存在旧返回类型兼容分支

阶段测试：

```powershell
python -m pytest tests/test_run_modes.py tests/test_net_value_merge.py tests/test_end_to_end_consistency.py tests/test_slot_cash_regressions.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_group_cap.py tests/test_allocator_slot_assignment_mode.py tests/test_window_end_next_open.py tests/test_explicit_pipeline_data_flow.py tests/test_batch_session_cache.py tests/test_runtime_cache_boundaries.py tests/test_e2e_smoke_single_mode.py -q
```

完成记录：

- 已删除 `backtest.portfolio_runner.run_portfolio_backtest()` 与 `backtest.run_portfolio_backtest` 旧 facade，主回测公开入口统一收口为 `run_portfolio_backtest_result()`
- 已删除 `backtest.netvalue.merge.merge_net_value_from_trading_dfs()` 与 `backtest.netvalue.merge` / `backtest.netvalue` 中对应导出，净值合并公开入口统一收口为 `merge_net_value_result_from_trading_dfs()`
- 已移除 `BatchBacktestResult` 的 `Sequence` 兼容、`SignalSelectionResult` 的迭代兼容，以及 `AllocationBuildResult` 的 `Mapping` 兼容；调用方现统一显式访问 `.summaries` / `.topn_df` / `.trading_dfs`
- 已移除 `PortfolioStageRunner` 中对 `build_trade_segments()` 返回 dict 的兼容分支，主链只消费显式 `AllocationBuildResult`
- 已同步更新相关测试与调用方，并新增守卫：旧 facade 不再导出、result object 不再伪装成 list/dict 容器

验证结果：

- `python -m pytest tests/test_run_modes.py tests/test_net_value_merge.py tests/test_end_to_end_consistency.py tests/test_slot_cash_regressions.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_group_cap.py tests/test_allocator_slot_assignment_mode.py tests/test_window_end_next_open.py tests/test_explicit_pipeline_data_flow.py tests/test_batch_session_cache.py tests/test_runtime_cache_boundaries.py tests/test_e2e_smoke_single_mode.py -q` -> `76 passed`

---

## Phase 3 - 文档收口与最终验证

状态：completed

执行项：

1. 更新 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`
2. 同步 research 子系统与显式 result API 的最终口径
3. 完成最终回归与离线 smoke

验收标准：

- 文档索引、当前架构与使用手册一致反映 research 真实目录边界与显式 result API
- research 边界守卫、主回测 result API 回归与 smoke 同时通过

阶段测试：

```powershell
python -m pytest tests/test_research_subsystem_boundaries.py tests/test_research_search_modules.py tests/test_import_boundaries.py tests/test_run_modes.py tests/test_net_value_merge.py tests/test_batch_session_cache.py tests/test_runtime_cache_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q
python tests/test_no_signals.py
python tests/test_offline_smoke.py
```

完成记录：

- 已更新 `docs/README.md` 与 `docs/architecture/README.md`，补充 `RESEARCH_API_BOUNDARY_CLEANUP_PLAN_2026-04-02.md` 索引，并同步 research 兼容壳删除与显式 result API 收口口径
- 已更新 `docs/architecture/CURRENT_ARCHITECTURE.md`，明确 research 真实实现路径、CLI 入口发现规则、显式 result object 契约，以及 `run_portfolio_backtest_result()` / `merge_net_value_result_from_trading_dfs()` 的唯一公开入口地位
- 已更新 `docs/handbook.md` 与 `docs/validation/pydantic.md`，同步 legacy/slot 合并链路与公开 runner 协议的新口径
- 已完成 research 边界守卫、主回测 result API、AI/Web 会话边界与离线 smoke 最终验证

验证结果：

- `python -m pytest tests/test_research_subsystem_boundaries.py tests/test_research_search_modules.py tests/test_import_boundaries.py tests/test_run_modes.py tests/test_net_value_merge.py tests/test_batch_session_cache.py tests/test_runtime_cache_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q` -> `73 passed`
- `python tests/test_no_signals.py` -> `[OK] no_signals fast_pipeline`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-02 | Phase 0 | completed | 创建 research / API 边界清理执行计划，定义 research 兼容壳清理、显式 result API 收口与最终文档回归三阶段顺序 | 文档落盘 |
| 2026-04-02 | Phase 1 | completed | research 顶层策略 wrapper 与 slot-search 包壳已删除；CLI 仅暴露真实可运行入口，research 真实实现路径已收口到 `research.strategies.*` / `research.searches.*` | `23 passed` |
| 2026-04-02 | Phase 2 | completed | 主回测与净值合并旧 facade 已删除，Batch/Signal/Allocation result object 不再暴露 list/dict 兼容行为，主链与测试已切到显式属性访问 | `76 passed` |
| 2026-04-02 | Phase 3 | completed | 文档索引、当前架构、handbook 与 validation 口径已完成收口；research 边界、result API 与离线 smoke 最终回归通过 | `73 passed` + `test_no_signals.py` + `test_offline_smoke.py` |
