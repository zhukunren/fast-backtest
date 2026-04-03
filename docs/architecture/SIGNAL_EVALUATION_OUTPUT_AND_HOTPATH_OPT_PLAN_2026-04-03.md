# signal/evaluation 输出收口与热路径优化执行计划（2026-04-03）

本文档用于跟踪本轮两项连续改造：

1. 把剩余 `signal / evaluation` 阶段的 CSV 写盘副作用从低层计算函数中移出，统一收口到单独 writer
2. 修复 profiling 入口的阶段耗时缺失问题，并基于可复现基线执行一轮真实热路径优化

目标：

- 让 `run_backtest_all_stocks()`、`run_signal_pipeline()`、`build_all_trade_segments()`、`evaluate_topn_signal_trade_segments()` 只负责计算与结构化结果返回，不再直接写 `backtest_summary.csv`、`merged_signals.csv`、`signal_input_report.csv`、`signal_daily_summary.csv`、`all_trade_dates*.csv`、`topn_trade_segments*.csv`
- 把 signal/evaluation/stage 三层输出写盘统一到单点 writer，减少文件名、目录和覆盖语义分散在多处维护
- 让 `tools/profile_backtest.py` 在离线 smoke 场景下稳定拿到 `PortfolioRunResult.stage_timings_sec`
- 在有阶段耗时和 baseline 的前提下，对真实热路径做一次可验证的性能优化，而不是继续依赖主观猜测

约束：

- 不保留只为旧低层写盘副作用存在的兼容接口
- 每完成一个阶段，先通过该阶段测试，再进入下一阶段
- 每个阶段完成后，必须更新本文档

---

## 审计结论

当前仍存在的分散输出与 profiling 缺口如下：

1. `backtest/engine_batch.py`
   - 仍在低层直接写 `backtest_summary.csv`
2. `backtest/signal/processor.py`
   - 仍在低层直接写 `signal_input_report.csv`
   - 仍在低层直接写 `signal_daily_summary.csv`
   - 仍在低层直接写 `merged_signals.csv`
   - 仍在低层直接写 `merged_signals_candidates.csv`
3. `backtest/allocation/trade_extraction.py`
   - 仍在低层直接写 `all_trade_dates.csv`
   - 仍在低层直接写 `all_trade_dates_report.csv`
   - 仍在低层直接写 `topn_trade_segments.csv`
   - 仍在低层直接写 `topn_trade_segments_summary.csv`
4. `backtest/evaluation/topn_signal_segments.py`
   - 仍在低层直接写 `topn_trade_segments.csv`
   - 仍在低层直接写 `topn_trade_segments_summary.csv`
5. `tools/profile_backtest.py` + `tests_support/offline_smoke_support.py`
   - profile 工具默认走离线 smoke，但 smoke 环境把 `PROFILE_TIMING=0` 写死，导致 profile JSON 中 `stage_timings_sec` 为空，无法直接指导热路径优化

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 落盘计划并冻结范围 | `docs/architecture/SIGNAL_EVALUATION_OUTPUT_AND_HOTPATH_OPT_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 统一 signal/evaluation/stage 输出 writer，删除低层分散写盘 | `backtest/engine_batch.py` `backtest/signal/processor.py` `backtest/allocation/trade_extraction.py` `backtest/evaluation/topn_signal_segments.py` `backtest/portfolio_runner.py` `backtest/artifact_outputs.py` `tests/` | signal/output 边界回归 |
| Phase 2 | completed | 修复 structured profiling 入口并做热路径优化 | `tests_support/offline_smoke_support.py` `tools/profile_backtest.py` `tools/perf_smoke.py` `core/returns_calculator.py` `core/trade_state_machine.py` `backtest/netvalue/positions.py` `backtest/engine_metrics.py` `tests/` | profile/perf 回归 |
| Phase 3 | completed | 文档同步与最终回归 | `README.md` `docs/README.md` `docs/architecture/README.md` `docs/architecture/CURRENT_ARCHITECTURE.md` `docs/handbook.md` | 全链回归 / smoke |

---

## Phase 0 - 计划与范围冻结

状态：completed

输出：

- 建立本文档
- 冻结“signal/evaluation 输出收口 + profiling 修复 + 热路径优化”的范围

验证：

- 无代码测试；以文档落盘为准

---

## Phase 1 - 统一 signal/evaluation/stage 输出写盘

状态：completed

问题：

- signal/evaluation 输出文件的写盘逻辑仍散落在 `engine_batch.py`、`signal/processor.py`、`allocation/trade_extraction.py`、`evaluation/topn_signal_segments.py`
- `PortfolioBacktestRunner` 已经是组合编排单点，但 signal/evaluation 结果还没有像 stage outputs 一样统一从结果对象写盘
- `trade_extraction.py` 与 `topn_signal_segments.py` 同时维护 `topn_trade_segments*.csv` 的写盘逻辑，后续文件名调整或覆盖语义调整会继续重复修改

执行项：

1. 新增统一 artifact writer，统一承接 signal/evaluation/stage 的输出写盘
2. 删除 `run_backtest_all_stocks()` 内部 `backtest_summary.csv` 写盘
3. 删除 `run_signal_pipeline()` 内部 signal report / daily summary / merged signals / candidate signals 写盘
4. 删除 `build_all_trade_segments()` 内部 `all_trade_dates*.csv` 与 `topn_trade_segments*.csv` 写盘
5. 删除 `evaluate_topn_signal_trade_segments()` 内部 `topn_trade_segments*.csv` 写盘
6. 在 `PortfolioBacktestRunner` 统一根据 `PortfolioArtifacts` 写盘，覆盖 curve / assess / no-topn 等路径
7. 增加边界测试，冻结“低层计算函数不得直接 `to_csv()`”的新边界

验收标准：

- 低层 signal/evaluation 计算函数只返回 DataFrame/result object，不直接写 CSV
- `PortfolioBacktestRunner` 成为 signal/evaluation/stage 产物写盘的唯一主链入口
- 输出文件名与目录规则集中定义在单一 writer 模块
- 边界测试能阻止低层模块重新引入 `to_csv()` 副作用

阶段测试：

```powershell
python -m pytest tests/test_signal_processor_topn.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_run_modes.py tests/test_stage_output_writer.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q
```

完成记录：

- 已新增 `backtest/artifact_outputs.py`，统一承接 signal/evaluation/stage 三层产物写盘，并复用 `backtest/stage_outputs.py`
- `run_backtest_all_stocks()` 已删除内部 `backtest_summary.csv` 写盘，改为只返回 `BatchBacktestResult.summary_df`
- `run_signal_pipeline()` 已删除 `signal_input_report.csv`、`signal_daily_summary.csv`、`merged_signals.csv`、`merged_signals_candidates.csv` 的直接写盘
- `build_all_trade_segments()` 已删除 `all_trade_dates*.csv` 与 `topn_trade_segments*.csv` 的直接写盘
- `evaluate_topn_signal_trade_segments()` 已删除 `topn_trade_segments*.csv` 的直接写盘
- `PortfolioBacktestRunner.run()` 现统一调用 `write_portfolio_artifact_outputs()`；curve / assess / no-topn 路径都走同一 writer 入口
- 已补 `tests/test_stage_output_writer.py` 的 artifact writer 用例，并在 `tests/test_runtime_cache_boundaries.py` 增加“低层 signal/evaluation 模块不得直接 `to_csv()`”静态守卫

验证结果：

- `python -m pytest tests/test_signal_processor_topn.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_run_modes.py tests/test_stage_output_writer.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q` -> `47 passed`

---

## Phase 2 - profiling 修复与热路径优化

状态：completed

问题：

- `tools/profile_backtest.py` 当前无法稳定给出 `stage_timings_sec`
- 没有结构化阶段耗时时，很难判断优化应该优先落在 signal merge、trade extraction、allocator、broker 还是 net value merge
- 当前 `tools/perf_smoke.py` 虽然已经基于 profile 工具，但 profile payload 不完整

执行项：

1. 让离线 smoke 支持由 profile 工具显式打开 `PROFILE_TIMING`
2. 更新 `tools/profile_backtest.py` / `tools/perf_smoke.py`，确保 profile JSON 与 baseline 都包含真实 `stage_timings_sec`
3. 基于 profile 数据定位本轮最值得处理的热路径
4. 对选中的热路径做性能优化，并补回归测试
5. 更新 `tools/perf_baseline.json`

验收标准：

- `tools/profile_backtest.py` 输出的 `stage_timings_sec` 非空且稳定
- 至少完成一处可解释、可验证的真实热路径优化
- `tools/perf_smoke.py` baseline 更新后稳定通过

阶段测试：

```powershell
python -m pytest tests/test_profile_backtest_tool.py tests/test_backtest_session_metadata.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q
python tools/perf_smoke.py --update-baseline
python tools/perf_smoke.py
```

完成记录：

- `tests_support/offline_smoke_support.py` 已支持由调用方显式打开 `PROFILE_TIMING`；`tools/profile_backtest.py` 现固定以 `profile_timing=True` 运行 offline smoke，结构化 profile JSON 不再出现空 `stage_timings_sec`
- `core/returns_calculator.py` 已改为按需懒加载 numba JIT，并新增 `prefer_jit`；当 `NET_VALUE_JIT=0` 时，不再触发 `compute_positions_and_returns()` 的 numba 导入与首次编译
- `core/trade_state_machine.py` 已改为仅在 `STATE_MACHINE_JIT=1` 时按需装载 state-machine JIT，实现未启用时不再引入 numba 启动成本
- `backtest/netvalue/positions.py` 的 close JIT 路径也已改为按需懒加载；未启用 `net_value_jit` 时不会在模块导入期加载 numba
- `backtest/engine_metrics.py` 与 `backtest/netvalue/positions.py` 现显式按配置透传 `prefer_jit/use_jit`，避免“配置关闭 JIT，但底层仍偷偷启用 JIT”的热路径回流
- 已补 `tests/test_profile_backtest_tool.py`、`tests/test_returns_calculator.py`、`tests/test_state_machine.py` 守卫，冻结“JIT disabled 时不得触发懒加载器”的边界
- 本轮 perf baseline 已刷新：`tools/perf_baseline.json` 当前记录 `perf_smoke.elapsed_sec=0.7079s`，内层 profile `elapsed_sec=0.2406s`，`stage_timings_sec` 已稳定包含 `backtest_all_stocks / run_signal_pipeline / build_trade_segments / merge_net_value`

验证结果：

- `python -m pytest tests/test_profile_backtest_tool.py tests/test_backtest_session_metadata.py tests/test_engine_metrics_summary_only.py tests/test_net_value_merge.py tests/test_run_modes.py tests/test_execution_semantics.py tests/test_state_machine.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py tests/test_returns_calculator.py -q` -> `53 passed`
- `python tools/profile_backtest.py --case offline_smoke` -> `stage_timings_sec` 非空，示例 `elapsed_sec=0.2482s`
- `python tools/perf_smoke.py --update-baseline` -> `baseline updated`
- `python tools/perf_smoke.py` -> `within tolerance`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`

---

## Phase 3 - 文档同步与最终回归

状态：completed

执行项：

1. 更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`
2. 更新输出写盘单点、profiling 入口与 perf baseline 说明
3. 执行最终回归与离线 smoke

阶段测试：

```powershell
python -m pytest tests/test_signal_processor_topn.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_run_modes.py tests/test_stage_output_writer.py tests/test_profile_backtest_tool.py tests/test_backtest_session_metadata.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q
python tests/test_offline_smoke.py
```

完成记录：

- 已更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`，统一切到 `backtest/artifact_outputs.py` 的 artifact writer 口径
- 文档现已明确：`tools/profile_backtest.py` 会显式打开阶段计时；`tools/perf_smoke.py` baseline 会稳定携带 `stage_timings_sec`
- 文档现已补充：`core/returns_calculator.py`、`core/trade_state_machine.py`、`backtest/netvalue/positions.py` 的 numba 路径改为按需懒加载，`NET_VALUE_JIT=0` / `STATE_MACHINE_JIT=0` 时不再支付额外启动成本
- 已执行最终回归与 smoke，确认本轮 signal/evaluation 输出收口与 hot-path 优化主链稳定

验证结果：

- `python -m pytest tests/test_signal_processor_topn.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_stage_output_writer.py tests/test_profile_backtest_tool.py tests/test_backtest_session_metadata.py tests/test_engine_metrics_summary_only.py tests/test_net_value_merge.py tests/test_run_modes.py tests/test_execution_semantics.py tests/test_state_machine.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py tests/test_returns_calculator.py -q` -> `71 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py` -> `within tolerance`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建 signal/evaluation 输出收口与热路径优化计划，冻结范围与阶段验收标准 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | 已把 signal/evaluation/stage 输出写盘统一收口到 `backtest/artifact_outputs.py`，并删除低层分散 `to_csv()` 副作用 | `47 passed` |
| 2026-04-03 | Phase 2 | completed | 已修复 profile 入口的阶段耗时采集，并把 returns/state-machine/netvalue close JIT 改为按需懒加载，刷新 perf baseline | `53 passed` + `perf_smoke OK` |
| 2026-04-03 | Phase 3 | completed | 已同步 README/architecture/handbook 文档并完成最终回归 | `71 passed` + `offline_smoke/perf_smoke OK` |
