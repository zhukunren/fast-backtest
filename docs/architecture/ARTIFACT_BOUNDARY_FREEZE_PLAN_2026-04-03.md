# artifact boundary freeze 执行计划（2026-04-03）

本文档用于跟踪本轮 `PortfolioArtifacts` 瘦身、诊断/摘要派生逻辑统一、以及全仓库 public API 冻结的执行顺序、阶段目标、验收标准与验证记录。

目标：

1. 把当前仍偏宽的 `PortfolioArtifacts` 收口为更清晰的嵌套结果对象，避免继续充当“全量字段袋子”
2. 把 diagnostics / summary / exporter / AI executor 中重复的结果派生逻辑收拢到 `backtest/results.py` 的显式结果对象方法
3. 增加守卫与文档，冻结新的结果对象边界，防止旧顶层字段与半公开 helper 回流

约束：

- 继续坚持“不保留旧接口、不做兼容壳”的原则
- 每完成一个阶段，必须先通过该阶段测试再进入下一阶段
- 每个阶段完成后，必须同步更新本文档中的状态、摘要与验证记录
- 优先追求清晰边界与未来可维护性；不为兼容继续保留顶层宽字段

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 计划落盘并锁定三阶段范围 | `docs/architecture/ARTIFACT_BOUNDARY_FREEZE_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 瘦身 `PortfolioArtifacts`，改为组合更小结果对象 | `backtest/results.py` `backtest/portfolio_runner.py` `tests/` | artifact/result 回归 |
| Phase 2 | completed | 统一 diagnostics / summary / exporter / AI executor 的派生逻辑 | `backtest/results.py` `app/` `web/` `ai/` `tests/` | 消费侧回归 |
| Phase 3 | completed | 冻结 public API / helper 边界，更新文档并做最终回归 | `docs/` `tests/` | 最终回归 / smoke |

---

## Phase 0 - 计划与基线

状态：completed

输出：

- 建立本执行计划文档
- 确认本轮聚焦 `PortfolioArtifacts` 瘦身、派生逻辑统一与 public API 冻结

验证：

- 无代码测试；以文档落盘为准

---

## Phase 1 - 瘦身 PortfolioArtifacts

状态：completed

问题：

- `PortfolioArtifacts` 当前仍直接暴露十余个顶层字段，结构上仍像“最终大包裹对象”
- 很多字段本质上属于不同生命周期：信号阶段产物、TopN 交易段产物、组合阶段产物被混在同一层
- 结果对象虽然已集中定义，但下游仍大量直接读取旧顶层字段，不利于继续收口边界

执行项：

1. 引入更小的嵌套结果对象，例如信号产物对象，并让 `PortfolioArtifacts` 只组合少量稳定子结果
2. 复用现有 `TradeSegmentsBuildResult` / `PortfolioStageResult`，避免在 `PortfolioArtifacts` 中继续平铺复制同类字段
3. 改造 `PortfolioBacktestRunner` 与相关测试，统一改为消费新的嵌套结构
4. 删除 `PortfolioArtifacts` 上已废弃的顶层宽字段

验收标准：

- `PortfolioArtifacts` 不再直接平铺 `backtest_summary_df` / `signal_daily_summary_df` / `return_date_with_returns_dict` / `trade_segments_summary_df` 等顶层字段
- 主链构造与消费改为显式 `artifacts.signals` / `artifacts.topn_segments` / `artifacts.stage`（或等价嵌套结果）访问
- 阶段测试通过且不引入新的循环导入

阶段测试：

```powershell
python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_topn_trade_segments_summary.py tests/test_backtest_diagnostics.py tests/test_runtime_cache_boundaries.py -q
```

完成记录：

- 已新增 `SignalArtifacts`，并让 `PortfolioArtifacts` 收口为仅组合 `merged_df`、`signals`、`topn_segments`、`stage` 四类稳定产物
- 已复用现有 `TradeSegmentsBuildResult` 与 `PortfolioStageResult`，删除 `PortfolioArtifacts` 上原先平铺的信号日报、TopN 交易段、processed/risk/cost、broker orders/fills 等顶层宽字段
- `PortfolioBacktestRunner`、`backtest/diagnostics.py`、`web/exporter.py`、`ai/backtest_executor.py` 与相关测试已切换到新的嵌套结构
- `TradeSegmentsBuildResult` 已补充 `empty()` / `from_frames()`，用于统一组装 TopN 交易段结果并避免额外宽字段回流

验证结果：

- `python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_topn_trade_segments_summary.py tests/test_backtest_diagnostics.py tests/test_runtime_cache_boundaries.py -q` -> `29 passed`

---

## Phase 2 - 统一派生逻辑

状态：completed

问题：

- `BacktestExecutor.get_summary_df()` 仍在重复判断 assess / curve 分支
- diagnostics / exporter / library 仍各自做一次 artifacts 提取与字段分发
- 虽然边界已收紧为显式输入，但结果派生逻辑仍分散在多个模块

执行项：

1. 在 `backtest/results.py` 为 `PortfolioRunResult` / `PortfolioArtifacts` 增加只读派生方法，统一 summary / stage / signal / topn 访问
2. 让 `ai/backtest_executor.py`、`backtest/diagnostics.py`、`web/exporter.py`、`web/library.py` 优先通过这些方法消费结果
3. 删除消费侧重复的判断与 fallback 分支
4. 增加测试，冻结新的“结果对象自带派生访问器”边界

验收标准：

- diagnostics / summary / exporter / executor 不再各自维护一套重复的 artifacts 派生逻辑
- 结果对象访问逻辑集中到 `backtest/results.py`
- app/web/ai 测试通过

阶段测试：

```powershell
python -m pytest tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q
```

完成记录：

- 已在 `backtest/results.py` 为 `PortfolioArtifacts` / `PortfolioRunResult` 补齐统一访问器，包括 `summary_df_or_none()`、`require_artifacts()`、`trade_segments_summary_df_or_none()`、`topn_trade_segments_summary_df_or_none()` 等结果派生入口
- `app/run_summary_service.py` 已改为通过 `PortfolioRunResult.summary_df_or_none()` 读取 assess 汇总，避免继续直接分支读取裸 `data`
- `web/exporter.py`、`web/library.py`、`web/backtest_runner.py` 已统一走 `run_result.require_artifacts()` 边界，并在缺失 artifacts 时抛出稳定的显式错误
- `backtest/portfolio_runner.py` 已切换为通过 `PortfolioArtifacts` 访问器读取实际交易段/TopN 交易段摘要，避免下游继续直连嵌套字段
- `tests/test_web_session_exports.py` 等消费侧测试已同步收口到显式 `PortfolioRunResult` 边界，删除对松散 `SimpleNamespace` 结果假对象的依赖

验证结果：

- `python -m pytest tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q` -> `22 passed`

---

## Phase 3 - public API / helper 冻结与最终验证

状态：completed

执行项：

1. 添加守卫测试，禁止旧 `PortfolioArtifacts` 顶层字段名与半公开 helper 在源码中回流
2. 更新 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`、`docs/validation/pydantic.md`
3. 完成最终组合回归与离线 smoke

验收标准：

- 代码与文档一致反映新的 artifacts 嵌套结构与结果派生入口
- 旧顶层 artifact 字段与弱 helper 有明确守卫
- 最终回归与 smoke 通过

阶段测试：

```powershell
python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_topn_trade_segments_summary.py tests/test_backtest_diagnostics.py tests/test_runtime_cache_boundaries.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q
python tests/test_no_signals.py
python tests/test_offline_smoke.py
```

完成记录：

- 已扩展 `tests/test_runtime_cache_boundaries.py`，冻结 `PortfolioArtifacts` 新边界：顶层字段必须保持为 `merged_df + signals + topn_segments + stage`，并要求 `PortfolioRunResult` / `PortfolioArtifacts` 访问器持续存在
- 已新增源码树守卫，禁止 `app/ai/backtest/core/data/research/strategies/tools/web` 回流旧 `artifacts.backtest_summary_df` / `artifacts.trade_segments_summary_df` 等平铺字段访问
- 已同步刷新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`、`docs/validation/pydantic.md`，统一口径为嵌套 `PortfolioArtifacts` + 结果对象访问器
- 已完成阶段回归与 smoke，确认 app/web/ai/runner 侧边界收口后主链功能未回退

验证结果：

- `python -m pytest tests/test_runtime_cache_boundaries.py -q` -> `7 passed`
- `python -m pytest tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_topn_trade_segments_summary.py tests/test_backtest_diagnostics.py tests/test_runtime_cache_boundaries.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q` -> `53 passed`
- `python tests/test_no_signals.py` -> `[OK] no_signals fast_pipeline`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建 artifact boundary freeze 执行计划，锁定 artifacts 瘦身、派生逻辑统一与 public API 冻结三阶段顺序 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | `PortfolioArtifacts` 已收口为 `merged_df + signals + topn_segments + stage` 四类产物，诊断/导出/AI 与相关测试已切换到嵌套结构 | `29 passed` |
| 2026-04-03 | Phase 2 | completed | `PortfolioRunResult` / `PortfolioArtifacts` 已成为 summary/artifacts 派生访问的唯一入口，app/web 测试夹具同步冻结为显式结果对象 | `22 passed` |
| 2026-04-03 | Phase 3 | completed | 已补 artifact 边界守卫测试并刷新 README/架构/验证文档；最终回归与离线 smoke 全部通过 | `53 passed` + smoke |
