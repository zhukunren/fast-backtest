# stage boundary / perf freeze 执行计划（2026-04-03）

本文档用于跟踪下一轮两项连续改造：

1. 继续收口 `broker / allocation / netvalue` 的剩余边界，把“阶段计算”和“输出副作用”彻底拆开，删除最后一批历史 helper / fallback
2. 建立可复用的性能基线与热路径 profiling 入口，把阶段耗时纳入显式结果与 run metadata，并补齐 API/边界守卫

目标：

- 让 `build_trade_segments()`、`run_broker_portfolio()`、`merge_net_value_result_from_trading_dfs()` 只做阶段计算与结构化结果返回，不再夹带输出目录清理、CSV 写盘、磁盘回读 fallback
- 把阶段输出写盘统一收口到单独 writer，避免 allocator / broker / netvalue 各自维护一套输出副作用
- 删除 broker assess 相关“缺显式 fills 时回退读 `portfolio_fills.csv`”的历史逻辑，统一改为显式 `fills_df`
- 让 `PortfolioRunResult` / run metadata 能显式携带阶段耗时，提供稳定的 profiling / baseline 采集入口
- 为新边界补测试守卫，冻结签名与导入边界，避免后续重构回流

约束：

- 不保留为旧副作用路径服务的兼容接口
- 每完成一个阶段，先通过该阶段测试，再进入下一阶段
- 每个阶段完成后，必须更新本文档

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 落盘计划并冻结范围 | `docs/architecture/STAGE_BOUNDARY_AND_PERF_FREEZE_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 阶段计算/输出副作用拆分；删除 broker assess 文件 fallback | `backtest/allocation/allocator.py` `backtest/broker/runner.py` `backtest/netvalue/merge.py` `backtest/evaluation/assess.py` `backtest/stage_outputs.py` `backtest/portfolio_runner.py` `tests/` | stage boundary 回归 |
| Phase 2 | completed | 增加阶段耗时结果契约、profiling 入口与性能基线守卫 | `backtest/results.py` `backtest/portfolio_runner.py` `app/backtest_session_service.py` `tools/perf_smoke.py` `tools/profile_backtest.py` `tests/` | perf/profile 回归 |
| Phase 3 | completed | 更新文档与最终回归 | `README.md` `docs/` `tests/` | 全链回归 / smoke |

---

## Phase 0 - 计划与范围冻结

状态：completed

输出：

- 建立本文档
- 冻结“stage compute/output 拆分 + perf freeze”两阶段改造范围

验证：

- 无代码测试；以文档落盘为准

---

## Phase 1 - 阶段计算 / 输出副作用拆分

状态：completed

问题：

- `build_trade_segments()` 仍保留 `clear_outputs`，并在 allocator 内部直接清空/写入 `return_date/`
- `run_broker_portfolio()` 与 `merge_net_value_result_from_trading_dfs()` 仍在低层函数内直接写 `merged_net_value_with_sum.csv`、`portfolio_orders.csv`、`portfolio_fills.csv`、`return_date_with_returns/*.csv`、风控/summary CSV
- `backtest.evaluation.assess` 仍保留“缺显式 fills 时回退读 `portfolio_fills.csv`”的历史 helper，broker assess 还没有完全冻结为显式 `fills_df`
- 这些路径让 low-level stage API 同时承担“计算 + 输出 + fallback”，边界仍不够干净

执行项：

1. 新增统一的 stage output writer，把 `PortfolioStageResult` 写盘逻辑从 allocator / broker / netvalue 移出
2. 删除 `build_trade_segments()` 的 `clear_outputs` 与内部清目录/写 CSV 副作用
3. 删除 `merge_net_value_result_from_trading_dfs()` 的 `output_folder/detail_output_folder` 与内部写盘副作用
4. 删除 `run_broker_portfolio()` 的内部写盘副作用
5. 删除 broker assess 的文件回退 helper，统一要求显式 `fills_df`
6. 补边界守卫，冻结“阶段计算 API 不再暴露写盘/清目录参数，broker assess 不再依赖磁盘 fills”边界

验收标准：

- allocator / broker / netvalue 的公开计算函数只返回结构化结果，不再直接写输出文件
- `PortfolioBacktestRunner` 成为组合阶段写盘副作用的唯一主路径入口
- `build_assess_summary_from_broker()`、broker 实际交易段 helper 不再从磁盘回读 fills
- 测试覆盖新 stage writer 与 broker fills 显式契约

阶段测试：

```powershell
python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py tests/test_assess_broker_mode.py tests/test_broker_edge_regressions.py tests/test_broker_weighting_merge.py tests/test_broker_same_day_rebuy.py tests/test_window_end_next_open.py tests/test_trading_allocator_basic.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_stage_output_writer.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q
```

完成记录：

- 已新增 `backtest/stage_outputs.py`，统一承接 `PortfolioStageResult` 的写盘逻辑；组合阶段输出副作用不再散落在 allocator / broker / netvalue 内部
- `build_trade_segments()` 已删除 `clear_outputs` 与内部清目录/写 CSV 逻辑，只返回 `AllocationBuildResult`
- `run_broker_portfolio()` 已删除净值/订单/成交写盘副作用，只返回 `BrokerPortfolioResult`
- `merge_net_value_result_from_trading_dfs()` 已删除 `output_folder/detail_output_folder` 与内部明细/净值/风控 summary 写盘逻辑，只返回 `NetValueMergeResult`
- `PortfolioBacktestRunner` 已切为在主路径统一调用 `write_portfolio_stage_outputs()`，broker/legacy/slot 的 stage write side effects 收口到单点
- `backtest.evaluation.assess.load_assess_broker_fills()` 已删除磁盘回退；broker assess / 实际交易段 helper 统一要求显式 `fills_df`
- 已补 `tests/test_stage_output_writer.py` 与 `tests/test_runtime_cache_boundaries.py` 守卫，冻结“阶段计算 API 不再暴露写盘/清目录参数，broker assess 不再依赖磁盘 fills”的边界

验证结果：

- `python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py tests/test_assess_broker_mode.py tests/test_broker_edge_regressions.py tests/test_broker_weighting_merge.py tests/test_broker_same_day_rebuy.py tests/test_window_end_next_open.py tests/test_trading_allocator_basic.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_stage_output_writer.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q` -> `68 passed`

---

## Phase 2 - 阶段耗时契约 / profiling / baseline

状态：completed

问题：

- `profile_timing=1` 当前只在日志里打印文本摘要，没有进入显式结果对象或 run metadata
- `tools/perf_smoke.py` 只有总耗时基线，没有稳定的阶段拆分观测入口
- 当前还缺少“阶段耗时契约”和“profile 工具入口”的 API 守卫

执行项：

1. 让 `PortfolioRunResult` 显式携带阶段耗时结果
2. 让 run metadata 在完成态写入阶段耗时摘要
3. 增加单独的 profile 入口（例如 `tools/profile_backtest.py`），用于离线 smoke 的阶段耗时/总耗时采集
4. 增强 `tools/perf_smoke.py`，让基线记录能包含结构化 profiling 信息
5. 增加守卫测试，冻结 `PortfolioRunResult` 与 perf/profile 入口边界

验收标准：

- 不需要翻日志也能从显式结果/metadata 读取阶段耗时
- perf smoke baseline 记录包含总耗时与阶段耗时
- 阶段耗时相关 API 有测试守卫，避免后续回退成纯日志输出

阶段测试：

```powershell
python -m pytest tests/test_run_modes.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_run_metadata_git.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q
python tools/perf_smoke.py --update-baseline
python tools/perf_smoke.py
```

完成记录：

- `PortfolioRunResult` 已新增 `stage_timings_sec` 与 `stage_timings_or_empty()`，阶段耗时不再只是日志文本
- `PortfolioBacktestRunner` 现会把 `StageTimer` 快照显式挂到最终 `PortfolioRunResult`
- `app/backtest_session_service.py` 已在 completed run metadata 中写入 `extra.stage_timings_sec`
- 已新增 `tools/profile_backtest.py`，提供 `offline_smoke` 的结构化 profiling 入口
- `tools/perf_smoke.py` 已切到默认调用 `tools/profile_backtest.py --case offline_smoke`，baseline 记录会同时携带 profiling 载荷
- 已补 `tests/test_profile_backtest_tool.py`、`tests/test_backtest_session_metadata.py` 与 `tests/test_runtime_cache_boundaries.py` 守卫，冻结 profiling/result contract 边界

验证结果：

- `python -m pytest tests/test_run_modes.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_run_metadata_git.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py tests/test_profile_backtest_tool.py tests/test_backtest_session_metadata.py -q` -> `43 passed`
- `python tools/perf_smoke.py --update-baseline` -> `OK`
- `python tools/perf_smoke.py` -> `within tolerance`

---

## Phase 3 - 文档与最终回归

状态：completed

执行项：

1. 更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`
2. 补充 profiling / stage output writer / 阶段耗时契约说明
3. 执行最终回归与离线 smoke

阶段测试：

```powershell
python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py tests/test_assess_broker_mode.py tests/test_broker_edge_regressions.py tests/test_broker_weighting_merge.py tests/test_broker_same_day_rebuy.py tests/test_window_end_next_open.py tests/test_trading_allocator_basic.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_stage_output_writer.py tests/test_run_modes.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_run_metadata_git.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py tests/test_profile_backtest_tool.py tests/test_backtest_session_metadata.py -q
python tests/test_no_signals.py
python tests/test_offline_smoke.py
```

完成记录：

- 已更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`、`docs/validation/pydantic.md`，统一 stage output writer、结构化阶段耗时与 perf/profile 工具口径
- 文档现已明确：组合阶段低层 API 只做计算，`backtest/stage_outputs.py` 是写盘单点；`PortfolioRunResult.stage_timings_sec` 与 `tools/profile_backtest.py` 是 profiling 单点
- 已完成最终回归与离线 smoke，确认本轮 stage boundary / perf freeze 改造主链稳定

验证结果：

- `python -m pytest tests/test_end_to_end_consistency.py tests/test_net_value_merge.py tests/test_assess_broker_mode.py tests/test_broker_edge_regressions.py tests/test_broker_weighting_merge.py tests/test_broker_same_day_rebuy.py tests/test_window_end_next_open.py tests/test_trading_allocator_basic.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_stage_output_writer.py tests/test_run_modes.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_run_metadata_git.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py tests/test_profile_backtest_tool.py tests/test_backtest_session_metadata.py -q` -> `91 passed`
- `python tests/test_no_signals.py` -> `[OK] no_signals fast_pipeline`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建 stage boundary / perf freeze 计划，冻结“阶段计算/输出拆分 + 性能基线/profiling”范围 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | 已把 allocator / broker / netvalue 的写盘副作用收口到 `backtest/stage_outputs.py`，并删除 broker assess 的磁盘 fills fallback | `68 passed` |
| 2026-04-03 | Phase 2 | completed | 已把阶段耗时显式挂到 `PortfolioRunResult` 与 run metadata，新增 `tools/profile_backtest.py`，并让 `perf_smoke` baseline 携带 profiling 载荷 | `43 passed` + `perf_smoke OK` |
| 2026-04-03 | Phase 3 | completed | 文档已统一切到 stage output writer / stage timings / profile tool 口径，最终回归与离线 smoke 全部通过 | `91 passed` + `no_signals/offline_smoke OK` |
