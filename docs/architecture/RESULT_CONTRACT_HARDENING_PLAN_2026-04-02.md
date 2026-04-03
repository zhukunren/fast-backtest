# result contract 硬化执行计划（2026-04-02）

本文档用于跟踪本轮 `PortfolioArtifacts` / `PortfolioStageResult` / `PortfolioRunResult` 收口与消费边界清理的执行顺序、阶段目标、验收标准与验证记录。

目标：

1. 把主回测链的 result contract 统一收口到 `backtest/results.py`，删除分散在 runner/service/exporter 中的宽松 builder/helper
2. 用显式工厂与结果对象替代“传什么都能凑”的兼容拼装逻辑，降低未来重构时的隐式耦合
3. 清理 `web` / `app` 层最后一批半公开弱边界，要求导出、摘要与诊断都消费显式 `PortfolioRunResult` / `PortfolioArtifacts`
4. 补充守卫测试与文档，防止旧 helper、弱输入 fallback 与结果对象散落定义再次回流

约束：

- 继续坚持“不保留旧接口、不做兼容壳”的原则
- 每完成一个阶段，必须先通过该阶段测试再进入下一阶段
- 每个阶段完成后，必须同步更新本文档中的状态、摘要与验证记录
- 性能优先，但本轮重点是结果契约硬化与 API 边界清晰化，不再引入新的宽松 helper

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 计划落盘并锁定本轮范围 | `docs/architecture/RESULT_CONTRACT_HARDENING_PLAN_2026-04-02.md` | 文档创建完成 |
| Phase 1 | completed | 收口 result contract 定义与构造入口 | `backtest/results.py` `backtest/portfolio_runner.py` `tests/` | result contract 回归 |
| Phase 2 | completed | 清理 app/web 半公开弱边界，统一显式输入 | `app/` `web/` `tests/` | app/web 边界回归 |
| Phase 3 | completed | 更新文档索引、当前架构与守卫测试并做最终验证 | `docs/` `tests/` | 最终回归 / smoke |

---

## Phase 0 - 计划与基线

状态：completed

输出：

- 建立本执行计划文档
- 确认本轮聚焦 result contract 硬化与 app/web 半公开 helper 清理

验证：

- 无代码测试；以文档落盘为准

---

## Phase 1 - 收口 result contract 定义与构造入口

状态：completed

问题：

- `SignalPipelineResult` 仍定义在 `backtest/portfolio_runner.py`，result contract 没有集中到 `backtest/results.py`
- `build_portfolio_artifacts()` / `build_portfolio_run_result()` 仍是宽松 builder，允许调用方传入零散字段并依赖内部兜底
- `PortfolioStageResult` / `PortfolioArtifacts` 的生产逻辑散落在 runner 内部，构造路径不够清晰，后续继续裁剪字段会放大修改面

执行项：

1. 将 `SignalPipelineResult` 收口到 `backtest/results.py`
2. 为 `SignalPipelineResult` / `PortfolioStageResult` / `PortfolioArtifacts` / `PortfolioRunResult` 增加显式工厂，统一主链构造入口
3. 删除 `build_portfolio_artifacts()` / `build_portfolio_run_result()` 这类宽松 builder，并让 runner 全量改为调用显式工厂
4. 更新测试与边界守卫，冻结“result contract 只在 `backtest/results.py` 定义、主链不再依赖宽松 builder”的新边界

验收标准：

- `SignalPipelineResult` 不再定义在 `backtest/portfolio_runner.py`
- `build_portfolio_artifacts()` / `build_portfolio_run_result()` 已删除
- `PortfolioBacktestRunner` 与相关测试统一通过显式 result 工厂构造结果对象

阶段测试：

```powershell
python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_topn_trade_segments_summary.py tests/test_runtime_cache_boundaries.py -q
```

完成记录：

- 已将 `SignalPipelineResult` 从 `backtest/portfolio_runner.py` 收口到 `backtest/results.py`，result contract 定义现集中在同一模块
- 已为 `SignalPipelineResult`、`PortfolioStageResult`、`PortfolioArtifacts`、`PortfolioRunResult` 增加显式工厂，主链构造现统一通过 `with_topn()` / `without_topn()`、`from_broker_result()`、`from_merge_result()`、`from_pipeline_and_stage()`、`from_single_run()`、`from_data()`
- 已删除 `build_portfolio_artifacts()` 与 `build_portfolio_run_result()`，`PortfolioBacktestRunner`、`RunSummaryService`、`web.exporter` 与相关测试已切换到显式结果工厂
- 已补充守卫测试：`backtest.results` 不再暴露已删除的 builder，`SignalPipelineResult` 的唯一真实定义位置现固定为 `backtest.results`

验证结果：

- `python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_topn_trade_segments_summary.py tests/test_runtime_cache_boundaries.py -q` -> `26 passed`

---

## Phase 2 - 清理 app/web 半公开弱边界

状态：completed

问题：

- `web/exporter.py:resolve_artifacts()` 仍会从 `run_result.data` 或空输入隐式拼出 `PortfolioArtifacts`，边界过于宽松
- `RunSummaryService.print_final_summary()` 仍接受裸 `DataFrame` 并内部回退为 `PortfolioRunResult`，应用层摘要接口未彻底收口
- `app` / `web` 层还有少量 helper 继续暴露“弱输入 -> 强结果”的兼容行为，容易在未来继续扩散半公开 API

执行项：

1. 收紧 `web.exporter`：导出链只接受显式 `PortfolioArtifacts` 或带 `artifacts` 的 `PortfolioRunResult`
2. 收紧 `RunSummaryService` 与相关 app 侧入口，只消费显式 `PortfolioRunResult`
3. 删除只为弱输入 fallback 存在的 helper / 公开导出，并补充边界守卫测试
4. 更新 library / diagnostics / executor 相关测试，确保上层只走显式结果对象

验收标准：

- `web.exporter` 不再从裸 `run_result.data` 或空输入回填 artifacts
- `RunSummaryService.print_final_summary()` 不再接受裸 `DataFrame`
- app/web 侧边界测试明确守卫新的显式输入契约

阶段测试：

```powershell
python -m pytest tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q
```

完成记录：

- 已收紧 `web/exporter.py`：导出链现在只接受显式 `PortfolioArtifacts`，或携带 `artifacts` 的 `PortfolioRunResult`；原先弱输入 fallback 与 `resolve_artifacts()` 已删除
- 已收紧 `RunSummaryService.print_final_summary()`：应用层摘要接口现在只接受显式 `PortfolioRunResult`，不再接受裸 `DataFrame`
- 已收紧 `web/library.py` 与 `web/backtest_runner.py`：library cache/web batch export 现都会在缺失 `PortfolioArtifacts` 时立即失败，而不是继续走弱边界 fallback
- 已新增守卫测试，覆盖 exporter 缺 artifacts 快速失败、web batch 缺 artifacts 失败，以及 library helper 的显式 artifacts 约束

验证结果：

- `python -m pytest tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q` -> `22 passed`

---

## Phase 3 - 文档收口与最终验证

状态：completed

执行项：

1. 更新 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`
2. 同步 result contract 的真实定义位置、显式工厂入口与 app/web 新边界
3. 完成最终守卫测试与离线 smoke

验收标准：

- 文档与代码一致反映 result contract 集中定义与 app/web 显式输入边界
- result contract、app/web 消费边界、offline smoke 同时通过

阶段测试：

```powershell
python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_topn_trade_segments_summary.py tests/test_runtime_cache_boundaries.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q
python tests/test_no_signals.py
python tests/test_offline_smoke.py
```

完成记录：

- 已更新 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`、`docs/validation/pydantic.md`，同步 result contract 集中定义、显式工厂入口与 app/web 严格输入边界
- 已补充守卫测试：`web.exporter` 不再暴露 `resolve_artifacts()`，`RunSummaryService.print_final_summary()` 不再保留 `result_or_data` 弱输入形态，`export_run()` 保持显式 `run_result` 入口
- 最终回归中暴露了 `backtest/results.py` 对 `broker.result` / `netvalue.result` 的导入环；已改为仅在 `TYPE_CHECKING` 下引用类型，避免再次触发包初始化循环
- 当前 result contract 清理、app/web 边界收口与离线 smoke 均已通过最终验证

验证结果：

- `python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_topn_trade_segments_summary.py tests/test_runtime_cache_boundaries.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q` -> `49 passed`
- `python tests/test_no_signals.py` -> `[OK] no_signals fast_pipeline`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-02 | Phase 0 | completed | 创建 result contract 硬化执行计划，锁定 `backtest/results.py` 收口、app/web 弱边界清理与最终文档回归三阶段顺序 | 文档落盘 |
| 2026-04-02 | Phase 1 | completed | `SignalPipelineResult` 已收口到 `backtest/results.py`；宽松 builder 已删除；runner、summary、exporter 与测试已切到显式结果工厂 | `26 passed` |
| 2026-04-03 | Phase 2 | completed | `web/exporter`、`web/library`、`web/backtest_runner` 与 `RunSummaryService` 已完成显式输入收口；缺失 `PortfolioArtifacts` / `PortfolioRunResult` 现会快速失败 | `22 passed` |
| 2026-04-03 | Phase 3 | completed | 文档索引、当前架构、handbook 与 validation 已同步显式 result 工厂与 app/web 严格输入边界；守卫测试与 smoke 最终通过，并修复了 `backtest/results.py` 的导入环 | `49 passed` + `test_no_signals.py` + `test_offline_smoke.py` |
