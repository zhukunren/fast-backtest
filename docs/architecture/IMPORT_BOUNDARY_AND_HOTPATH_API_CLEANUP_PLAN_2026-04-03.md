# Import 边界与热路径 API 清扫计划（2026-04-03）

本计划承接上一轮性能回收专项，目标不是继续做微观性能雕刻，而是删除为 profiling / 兼容 / 测试 patch 点残留的薄辅助层，把热路径重新压回更直接、更清晰的真实模块边界。

本轮原则：

- 不保留只为兼容存在的 facade / re-export
- 延迟导入边界继续保留，但只保留私有内部 resolver，不再暴露多余公共薄包装
- 每完成一步都先跑针对性测试，再进入下一步
- 文档需随进度持续更新

---

## 审计结论

当前仍值得清扫的残留层主要有两类：

1. `backtest/portfolio_runner.py` 顶层保留了一组 module-level thin wrappers
   - 这些名字主要用于上一轮 lazy import 回收时保住测试 patch 点
   - 真实调用边界已经在更细模块中稳定存在：`engine_batch`、`signal.processor`、`allocation`、`broker.runner`、`evaluation.assess`、`netvalue.merge`、`single_runner`
   - 继续保留这些 wrapper 会让 `portfolio_runner` 表面 API 比真实职责更宽
2. `backtest/__init__.py` 仍保留根包懒导出
   - 当前仓库真实调用已全部走子模块直接导入
   - 根包 re-export 只剩兼容意义，容易模糊“入口在哪个模块”的边界

结论：

- 本轮先删 `portfolio_runner` 顶层 facade
- 再删 `backtest` 根包 re-export
- 同步测试改为 patch / import 真实边界

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 落盘计划并冻结本轮 cleanup 范围 | `docs/architecture/IMPORT_BOUNDARY_AND_HOTPATH_API_CLEANUP_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 删除 `portfolio_runner` 顶层薄 facade，改为私有 lazy resolver | `backtest/portfolio_runner.py` `tests/test_run_modes.py` `tests/test_assess_broker_mode.py` | run_modes / assess / import-boundary 通过 |
| Phase 2 | completed | 删除 `backtest` 根包 re-export，统一直连真实子模块 | `backtest/__init__.py` `tests/test_basic.py` `tests/test_runtime_cache_boundaries.py` | basic / runtime-boundary / import-boundary 通过 |
| Phase 3 | completed | 最终回归、文档同步，并切回系统瘦身主线 | `docs/README.md` `docs/architecture/README.md` | targeted pytest + offline smoke + perf smoke |
| Phase 4 | completed | 对 `portfolio_runner` 做低风险 orchestration 轻整理，不触碰热路径计算 | `backtest/portfolio_runner.py` `tests/test_run_modes.py` `tests/test_assess_broker_mode.py` | run_modes / assess / import-boundary 通过 |

---

## Phase 0 - 计划与范围冻结

状态：completed

输出：

- 建立本文档
- 冻结本轮范围为：
  - `portfolio_runner` 顶层 facade 删除
  - `backtest` 根包兼容导出删除
  - 测试 patch 点/导入路径切到真实边界

验证：

- 文档落盘

---

## Phase 1 - 删除 `portfolio_runner` 顶层 facade

状态：completed

问题：

- `portfolio_runner.py` 顶层保留了 `run_backtest_all_stocks()`、`run_signal_pipeline()`、`build_trade_segments()`、`merge_net_value_result_from_trading_dfs()`、`run_single_stock()` 等一系列 wrapper
- 这些 wrapper 不再是对外稳定 API，只是为了上一轮 lazy import + test patch 的过渡层
- 它们让 `portfolio_runner` 表面上重新承担了 engine / signal / broker / netvalue 多条边界的转发职责

执行项：

1. 改为私有 lazy resolver / deps loader，仅供 `portfolio_runner` 内部 orchestration 使用
2. 删除 module-level public wrapper 名字
3. 测试改为 patch 私有 resolver 或真实子模块，而不是 patch `portfolio_runner` facade

阶段测试：

```powershell
python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_import_boundaries.py -q
```

---

完成记录：

- `backtest/portfolio_runner.py` 已删除以下 public thin wrapper：
  - `write_strategy_spec`
  - `build_trade_segments`
  - `build_all_trade_segments`
  - `write_portfolio_artifact_outputs`
  - `run_broker_portfolio`
  - `build_actual_trade_segments_from_broker`
  - `build_actual_trade_segments_summary_from_broker`
  - `build_assess_summary`
  - `evaluate_topn_signal_trade_segments`
  - `run_backtest_all_stocks`
  - `merge_net_value_result_from_trading_dfs`
  - `plot_net_value`
  - `run_single_stock`
  - `run_signal_pipeline`
- 这些调用已改为私有 lazy resolver：
  - `_load_signal_pipeline_deps()`
  - `_load_broker_stage_deps()`
  - `_load_vectorized_stage_deps()`
  - `_load_assess_mode_deps()`
  - `_load_write_strategy_spec()`
  - `_load_artifact_output_writer()`
  - `_load_single_runner()`
  - `_load_net_value_plotter()`
- `tests/test_run_modes.py`、`tests/test_assess_broker_mode.py` 已切到 patch 私有 resolver，而不是 patch `portfolio_runner` facade 名字

验证结果：

- `python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_import_boundaries.py -q` -> `40 passed`

---

## Phase 2 - 删除 `backtest` 根包 re-export

状态：completed

问题：

- `backtest/__init__.py` 仍把 `backtest_one_stock`、`backtest_all_stocks`、`backtest_results` 等名字从根包重新导出
- 当前仓库已没有生产代码依赖这些名字
- 继续保留会模糊真实入口模块，降低 import 边界的可读性

执行项：

1. 删除 `backtest` 根包的懒导出逻辑
2. 调整 smoke / boundary 测试，统一直接导入真实子模块
3. 增加守卫，冻结“根包不再提供这些兼容导出”

阶段测试：

```powershell
python -m pytest tests/test_basic.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q
```

---

## Phase 3 - 回归与主线切换

状态：completed

执行项：

1. 汇总本轮 cleanup 结果
2. 更新文档索引
3. 完成 targeted 回归与性能守门
4. 将后续工作重心切回“系统瘦身/未来扩展准备”主线

阶段测试：

```powershell
python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_basic.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

完成记录：

- `backtest/__init__.py` 已删除根包 lazy re-export 逻辑，根包现只保留最小 package 标识
- `tests/test_basic.py` 已改为直接导入 `backtest.engine_batch.run_backtest_all_stocks`
- `tests/test_runtime_cache_boundaries.py` 已新增守卫：
  - `backtest` 根包不得再暴露 `backtest_one_stock`
  - `backtest` 根包不得再暴露 `backtest_all_stocks`
  - `backtest` 根包不得再暴露 `build_trades_from_signals`
  - `backtest` 根包不得再暴露 `build_daily_equity_curve`
  - `backtest` 根包不得再暴露 `backtest_results`
  - `backtest` 根包不得再暴露 `compute_max_drawdown`
- `tests/test_import_boundaries.py` 已新增守卫：
  - `import backtest` 不得重新触发 `engine_batch` / `engine_one_stock` / `engine_metrics` 装载
  - `import backtest` 不得再暴露旧兼容导出
- 已同步 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`
- 本轮 cleanup 完成后，下一步工作重心切回系统瘦身与未来扩展准备主线

最终验证结果：

- Phase 2：
  - `python -m pytest tests/test_basic.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q` -> `38 passed`
- 最终回归：
  - `python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_basic.py tests/test_runtime_cache_boundaries.py tests/test_import_boundaries.py -q` -> `56 passed`
  - `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py` -> `0.597s`, `within tolerance`

---

## Phase 4 - `portfolio_runner` orchestration 轻整理

状态：completed

背景：

- 在完成 facade / import boundary 清扫后，`backtest/portfolio_runner.py` 仍然是主回测 orchestration 单点
- 当前目标不是继续拆热路径，也不是新增新的 manager / facade / coordinator，而是小步压平 mode 分支中的局部重复
- 原则仍然是：
  - 不改 signal / allocation / broker / netvalue 的底层计算逻辑
  - 不新增公共 API
  - 不破坏既有 lazy import 边界

执行项：

1. 只整理 `PortfolioBacktestRunner` 内部 orchestration
2. 提炼私有 helper，减少 curve / assess / single 模式分支中的重复解包与 dispatch
3. 保持 `run_portfolio_backtest_result()` 与 `PortfolioBacktestRunner` 的公开边界不变

阶段测试：

```powershell
python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_import_boundaries.py -q
```

完成记录：

- 已新增私有 `_StageInputs`，统一封装 `top10_df/trade_days/candidate_df/price_frames`，减少 curve / assess 两条链中重复解包与 stage 调用
- 已新增私有 `_build_assess_stock_scope()`，把 assess 股票范围提取收口成单点 helper，避免这类“格式化 + 去重”逻辑继续散落在 orchestration 主链里
- `PortfolioBacktestRunner.run()` 已拆成更清晰的内部步骤：
  - `_run_mode_result()`
  - `_run_single_mode_result()`
  - `_finalize_result()`
- 本轮没有新增任何新的 public facade；`run_portfolio_backtest_result()` 仍是唯一公开 runner 入口
- 本轮也没有触碰 signal / broker / netvalue / assess 的底层计算函数，只整理了 orchestration 层的 mode dispatch 与参数传递
- `tests/test_assess_broker_mode.py` 已新增 `_build_assess_stock_scope()` 守卫，冻结当前 assess 股票范围抽取语义

验证结果：

- `python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_import_boundaries.py -q` -> `46 passed`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建 import 边界与热路径 API 清扫计划，冻结 `portfolio_runner` facade 与 `backtest` 根包 re-export 清理范围 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | `portfolio_runner` 顶层 facade 已删除，内部改用私有 lazy resolver；对应测试 patch 点已切到 resolver | `40 passed` |
| 2026-04-03 | Phase 2 | completed | `backtest` 根包 lazy re-export 已删除，smoke / boundary 测试已切到真实子模块，并补上“根包无兼容导出”的守卫 | `38 passed` |
| 2026-04-03 | Phase 3 | completed | 文档索引与当前架构说明已同步，最终 targeted 回归、offline smoke 与 perf smoke 全部通过；工作重心切回系统瘦身主线 | `56 passed` + `offline smoke OK` + `perf_smoke within tolerance` |
| 2026-04-03 | Phase 4 | completed | `portfolio_runner` 继续保持单文件 orchestration，但已通过 `_StageInputs` / `_run_mode_result()` / `_finalize_result()` 等私有 helper 压平 mode 分支重复逻辑，且未触碰热路径计算 | `46 passed` |
