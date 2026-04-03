# Engine 热路径拆分计划（2026-04-03）

本计划承接已完成的边界瘦身工作，覆盖下一轮用户已确认继续推进的 3 个热点文件拆分：

1. 拆 `backtest/engine_one_stock.py`
2. 拆 `backtest/engine_batch.py`
3. 拆 `backtest/engine_metrics.py`

目标：

- 降低单文件复杂度，减少后续功能继续堆积在 700~1200 行热路径文件中的风险
- 保持性能优先：拆分只做职责切分，不引入额外回退层、兼容壳或反射式分派
- 让单票执行、批量调度、交易/净值指标三条链路分别具备清晰的内部模块边界
- 通过阶段测试冻结新边界，避免后续重构再次回流成胖模块

约束：

- 不保留只为历史内部 helper 路径存在的兼容层；测试与仓库内调用点同步迁移
- 每完成一个阶段，先跑该阶段测试，再进入下一阶段
- 每完成一个阶段，都要更新本文档

---

## 审计结论

当前热点文件大小：

- `backtest/engine_one_stock.py`：约 760 行
- `backtest/engine_batch.py`：约 834 行
- `backtest/engine_metrics.py`：约 843 行

热点问题：

1. `engine_one_stock.py`
   - 同时承担：
     - 回测窗口解析
     - 价格读取与缺数据回退
     - 交易日历/预热告警
     - 信号与 payload 构建
     - trade function + 状态机执行
     - 指标/输出编排
   - 属于“单个 orchestrator 混合过多局部策略”的典型胖模块
2. `engine_batch.py`
   - 同时承担：
     - universe 构建
     - industry map 补全
     - worker 共享 cache proxy
     - worker 全局状态
     - backend 选择与 fallback
     - 串行/并行调度
     - 结果聚合、skip/timing 统计
   - 当前批量调度与 worker 生命周期强耦合，修改并行策略风险高
3. `engine_metrics.py`
   - 同时承担：
     - trade 明细生成
     - 日度净值构建
     - summary fastpath
     - benchmark / sharpe / info ratio / beta 等统计
     - 全量路径与 fastpath 的编排
   - trade/equity/stats/summary 混在一处，难以单独演进

结论：

- 三个文件都值得继续拆
- 拆分优先级按单票 -> 批量 -> 指标，是因为：
  - `engine_one_stock` 位于最核心热路径，且职责最混杂
  - `engine_batch` 紧接其后，决定并行调度复杂度
  - `engine_metrics` 虽然很大，但可以在前两者稳定后独立拆出 stats / fastpath

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 落盘计划并冻结拆分边界 | `docs/architecture/ENGINE_HOTPATH_SPLIT_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 拆 `engine_one_stock`，把数据读取/窗口/信号执行 helper 移出 orchestrator | `backtest/engine_one_stock.py` `backtest/engine_one_stock_*.py` `tests/` | 单票链路回归 |
| Phase 2 | completed | 拆 `engine_batch`，分离 worker 生命周期、并行后端与 universe/helper | `backtest/engine_batch.py` `backtest/engine_batch_*.py` `tests/` | 批量调度回归 |
| Phase 3 | completed | 拆 `engine_metrics`，分离 trades/equity/stats/fastpath | `backtest/engine_metrics.py` `backtest/engine_metrics_*.py` `tests/` | 指标/执行语义回归 |
| Phase 4 | completed | 同步文档并做最终回归 | `README.md` `docs/README.md` `docs/architecture/CURRENT_ARCHITECTURE.md` `docs/handbook.md` | 最终回归 |

---

## Phase 0 - 计划与边界冻结

状态：completed

输出：

- 建立本文档
- 冻结“三大热路径文件拆分”的范围与阶段验证要求

验证：

- 文档落盘

---

## Phase 1 - 拆 `engine_one_stock`

状态：completed

执行项：

1. 把价格读取 / 回测窗口 / 交易日历 / 预热辅助从 `engine_one_stock.py` 拆到独立 helper 模块
2. 把信号 payload 构建、trade function + 状态机执行拆到独立 helper 模块
3. 让 `backtest_one_stock()` 回归为 orchestration 入口
4. 同步迁移测试到新的 helper 边界

验收标准：

- `backtest_one_stock()` 行为不变
- 单票 helper 不再全部堆在 `engine_one_stock.py`
- 相关测试通过

阶段测试：

```powershell
python -m pytest tests/test_engine_helpers_copy_on_write.py tests/test_signal_payload_extra_columns.py tests/test_batch_session_cache.py tests/test_run_modes.py -q
```

完成记录：

- 新增 `backtest/engine_one_stock_data.py`，承接：
  - 回测窗口解析
  - 价格读取与 index fallback
  - 交易日历检查
  - 预热不足统计
  - signal/price 输出写盘
- 新增 `backtest/engine_one_stock_signals.py`，承接：
  - trade_function 输出契约校验
  - raw signal 列规整
  - signal payload 构建
  - trade function + 状态机执行
- `backtest/engine_one_stock.py` 已收口为单票 orchestration 入口
- 相关测试已迁移到新 helper 边界：
  - `tests/test_engine_helpers_copy_on_write.py` -> `backtest.engine_one_stock_signals`
  - `tests/test_signal_payload_extra_columns.py` -> `backtest.engine_one_stock_signals`
  - `tests/test_batch_session_cache.py` -> `backtest.engine_one_stock_data`
- 顺手补强了 `_apply_trade_func_and_state_machine()` 的测试入口：
  - 现在可直接通过 `shift_t1_sell` / `allow_terminal_buy` 参数做单元测试
  - 主流程仍优先从 `execution_policy` 派生执行语义

验证结果：

- `python -m pytest tests/test_engine_helpers_copy_on_write.py tests/test_signal_payload_extra_columns.py tests/test_batch_session_cache.py tests/test_run_modes.py -q` -> `39 passed`

---

## Phase 2 - 拆 `engine_batch`

状态：completed

执行项：

1. 拆出 worker shared cache / worker runtime state / initializer
2. 拆出 universe / industry map / backend resolve helper
3. 让 `run_backtest_all_stocks()` 回归为批量 orchestration 入口
4. 同步迁移测试到新 helper 模块

验收标准：

- 串行、threading、loky fallback 行为保持一致
- worker 全局状态边界更清晰
- 批量链路测试通过

阶段测试：

```powershell
python -m pytest tests/test_batch_session_cache.py tests/test_runtime_cache_boundaries.py tests/test_run_modes.py -q
```

完成记录：

- 新增 `backtest/engine_batch_worker.py`，承接：
  - worker shared cache proxy
  - worker 全局状态
  - worker initializer / runtime preload
  - 单股票 worker 执行包装
- 新增 `backtest/engine_batch_support.py`，承接：
  - universe 构建
  - industry map 组装
  - backend 选择与 threading guard
- `backtest/engine_batch.py` 已收口为批量 orchestration 入口，主逻辑集中在：
  - 运行窗口解析
  - 串行/并行调度
  - 结果聚合与日志摘要
- `tests/test_batch_session_cache.py` 已迁移到新的 worker/support 边界：
  - worker 状态检查改为直接面向 `backtest.engine_batch_worker`
  - stock_basic patch 改为面向 `backtest.engine_batch_support`

验证结果：

- `python -m pytest tests/test_batch_session_cache.py tests/test_runtime_cache_boundaries.py tests/test_run_modes.py -q` -> `44 passed`

---

## Phase 3 - 拆 `engine_metrics`

状态：completed

执行项：

1. 拆出 trade 明细 / equity / stats helper
2. 拆出 summary-only fastpath
3. 保持 `backtest_results()` 为主入口，`build_trades_from_signals()` / `build_daily_equity_curve()` 为公开 helper
4. 同步迁移测试

验收标准：

- full path / summary-only fastpath / stop-loss 路径行为一致
- `engine_metrics.py` 不再同时承载 trade/equity/stats/fastpath 全部细节
- 指标相关测试通过

阶段测试：

```powershell
python -m pytest tests/test_engine_metrics_summary_only.py tests/test_execution_semantics.py tests/test_p0_regressions.py tests/test_p1_regressions.py tests/test_stop_loss_equity_curve.py -q
```

完成记录：

- 新增 `backtest/engine_metrics_trade_ops.py`，承接：
  - `build_trades_from_signals()`
  - `build_daily_equity_curve()`
  - trade/equity exec-flag summary helper
- 新增 `backtest/engine_metrics_stats.py`，承接：
  - benchmark/statistics helper
  - summary result 组装
  - trade stats fallback
- 新增 `backtest/engine_metrics_fastpath.py`，承接 summary-only fastpath
- `backtest/engine_metrics.py` 已收口为 metrics orchestration 入口，保留公开 API：
  - `build_trades_from_signals()`
  - `build_daily_equity_curve()`
  - `backtest_results()`

验证结果：

- `python -m pytest tests/test_engine_metrics_summary_only.py tests/test_execution_semantics.py tests/test_p0_regressions.py tests/test_p1_regressions.py tests/test_stop_loss_equity_curve.py -q` -> `19 passed`

---

## Phase 4 - 文档同步与最终回归

状态：completed

执行项：

1. 更新架构文档与 handbook，记录新的 helper 边界
2. 执行最终回归

阶段测试：

```powershell
python -m pytest tests/test_engine_helpers_copy_on_write.py tests/test_signal_payload_extra_columns.py tests/test_batch_session_cache.py tests/test_run_modes.py tests/test_engine_metrics_summary_only.py tests/test_execution_semantics.py tests/test_p0_regressions.py tests/test_p1_regressions.py tests/test_stop_loss_equity_curve.py -q
python tests/test_offline_smoke.py
```

完成记录：

- 已更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`
- 文档现已统一说明：
  - `engine_one_stock.py` 是单票 orchestration，细节拆到 `engine_one_stock_data.py` / `engine_one_stock_signals.py`
  - `engine_batch.py` 是批量 orchestration，worker 生命周期与 universe/backend helper 分拆到 `engine_batch_worker.py` / `engine_batch_support.py`
  - `engine_metrics.py` 是指标 orchestration，trade/equity/stats/fastpath 已拆到对应 helper 模块
- `tests/test_import_boundaries.py` 已按新边界更新，改为校验：
  - `engine_metrics.py` 继续走 `resolve_trade_flags_from_frames()`
  - `engine_metrics_fastpath.py` 继续走 `resolve_trade_flags()`
  - 两侧都不得回退到 `core.trade_state_machine` 直连
- 热路径拆分后的 perf smoke 仍在容差内，无新增性能回退

验证结果：

- `python -m pytest tests/test_import_boundaries.py tests/test_engine_helpers_copy_on_write.py tests/test_signal_payload_extra_columns.py tests/test_batch_session_cache.py tests/test_run_modes.py tests/test_engine_metrics_summary_only.py tests/test_execution_semantics.py tests/test_p0_regressions.py tests/test_p1_regressions.py tests/test_stop_loss_equity_curve.py tests/test_runtime_cache_boundaries.py -q` -> `87 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py` -> `within tolerance`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建 Engine 热路径拆分计划，冻结 `engine_one_stock` / `engine_batch` / `engine_metrics` 的阶段拆分边界 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | 单票回测已拆成 orchestration + data helper + signal/state helper；相关测试已迁移到新边界 | `39 passed` |
| 2026-04-03 | Phase 2 | completed | 批量回测已拆成 orchestration + worker lifecycle + universe/backend helper；批量缓存与并行回归通过 | `44 passed` |
| 2026-04-03 | Phase 3 | completed | 指标链已拆成 orchestration + trade/equity helper + stats helper + fastpath；执行语义与回归测试通过 | `19 passed` |
| 2026-04-03 | Phase 4 | completed | 文档与 import-boundary 守卫已同步到新 helper 边界；最终回归、offline smoke 与 perf smoke 全部通过 | `87 passed` + `offline_smoke/perf_smoke OK` |
