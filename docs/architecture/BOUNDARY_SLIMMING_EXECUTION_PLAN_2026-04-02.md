# 边界瘦身执行计划（2026-04-02）

本文档用于跟踪本轮“可维护性减负”执行顺序、边界目标、阶段验收与验证记录。

目标：

1. 强化 `research/` 与生产主链的隔离，避免共享运行时能力继续沉积在研究域
2. 收紧 `ai/` 与 `web/` 对主回测契约的依赖边界，统一经由应用层会话入口编排
3. 固化新的 import / API 守卫，防止 `research` 渗透、旧边界回流与重复配置胶水重新出现

约束：

- 本轮继续保持“不做兼容层、不保留旧接口”的原则
- 每完成一步修改，必须先通过该步骤定义的测试，再进入下一步
- 每个阶段完成后，都要同步更新本文档中的状态、摘要与验证记录
- 以边界清晰、未来可拆分为优先；不为临时便利牺牲长期模块分层

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 计划落盘并建立记录格式 | `docs/architecture/BOUNDARY_SLIMMING_EXECUTION_PLAN_2026-04-02.md` | 文档创建完成 |
| Phase 1 | completed | 将共享运行时能力从 `research/` 抽离，建立研究域隔离守卫 | `core/` `research/` `tools/` `tests/` | 研究/批量缓存相关回归 |
| Phase 2 | completed | 收口 AI/Web 回测会话入口，去掉对主回测底层契约的直接拼装 | `app/` `ai/` `web/` `tests/` | AI/Web 会话与导出回归 |
| Phase 3 | completed | 补强 import/API 守卫并做最终全链回归 | `tests/` `docs/` | 边界守卫回归 / offline smoke |

---

## Phase 0 - 计划与记录基线

状态：completed

输出：

- 建立本执行计划文档
- 明确本轮以“research 隔离 / AI-Web 边界 / 守卫测试”为核心

验证：

- 无代码测试；以文档落盘为准

---

## Phase 1 - research 边界隔离

状态：completed

问题：

- `tools/` 与测试仍直接依赖 `research.common.shared_price_cache`，说明研究域仍承载生产侧共享运行时能力
- 这会使 `research/` 无法进一步外置，也会放大仓库噪音与依赖方向混乱

执行项：

1. 将 `SharedPriceFrameCache` 迁移到非研究域共享位置
2. 更新 `research/`、`tools/`、`tests/` 对共享价格缓存的导入
3. 删除研究域中不应被生产侧引用的共享运行时模块
4. 增加 import 守卫，确保非 `research/` 代码不再静态 import `research`

验收标准：

- `app/`、`ai/`、`backtest/`、`core/`、`tools/`、`web/`、`tests_support/` 不再静态依赖 `research`
- 共享价格缓存能力位于主代码域，而非研究域

阶段测试：

```powershell
python -m pytest tests/test_batch_session_cache.py tests/test_research_search_modules.py tests/test_import_boundaries.py -q
```

完成记录：

- 已将 `SharedPriceFrameCache` 从 `research/common/shared_price_cache.py` 迁移到 `core/shared_price_cache.py`
- `tools/multi_strategy_backtest.py`、`tests/test_batch_session_cache.py` 与相关 `research/` 脚本已切换到 `core.shared_price_cache`
- 已删除 `research/common/shared_price_cache.py`，避免生产侧继续通过 `research/` 获取共享运行时能力
- 已在 `tests/test_import_boundaries.py` 增加守卫：非 `research/` 代码静态 import `research` 将直接失败

验证结果：

- `python -m pytest tests/test_batch_session_cache.py tests/test_research_search_modules.py tests/test_import_boundaries.py -q` -> `35 passed`

---

## Phase 2 - AI / Web 会话边界收口

状态：completed

问题：

- `ai/backtest_executor.py` 仍直接拼装 `run_portfolio_backtest_result()` 所需底层契约，并显式触达 `core.execution_policy` / `core.strategy_spec`
- `web/backtest_runner.py` 与 `web/library.py` 仍重复做 “`get_config()` + `apply_config_overrides()` + `run_backtest_session()`” 胶水编排

执行项：

1. 在 `app/` 提供统一的“基于 overrides 运行会话”入口
2. 让 `ai/backtest_executor.py` 改为只通过应用层会话入口运行回测
3. 让 `web/backtest_runner.py` 与 `web/library.py` 复用统一入口，删除重复配置拼装逻辑
4. 为 AI/Web 增加边界测试，防止重新直连底层 runner / spec / policy 解析

验收标准：

- AI 回测执行器不再直接依赖 `backtest.portfolio_runner.run_portfolio_backtest_result()`
- Web 运行入口不再直接依赖 `app.backtest_session_service` + `config.apply_config_overrides()` 组合胶水
- AI / Web 继续优先消费 `BacktestSessionOutcome` / `PortfolioRunResult` / `PortfolioArtifacts`

阶段测试：

```powershell
python -m pytest tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py web/tests/test_library_regressions.py tests/test_import_boundaries.py -q
```

完成记录：

- 已新增 `app/session_overrides.py:run_backtest_session_with_overrides()`，由应用层统一承接 `apply_config_overrides()` + `run_backtest_session()` 组合胶水
- `ai/backtest_executor.py` 已改为只通过应用层会话 facade 运行回测，不再直接依赖 `backtest.portfolio_runner.run_portfolio_backtest_result()`、`core.execution_policy`、`core.strategy_spec` 或 `strategies.load_strategy`
- `web/backtest_runner.py` 与 `web/library.py` 已改为复用 `run_backtest_session_with_overrides()`，删除重复的配置覆盖 + 会话启动拼装代码
- 已在 `tests/test_import_boundaries.py` 增加守卫：AI 执行器不得重新直连低层 runner/spec/policy；Web 入口不得重新回到 `app.backtest_session_service` 直连模式

验证结果：

- `python -m pytest tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py web/tests/test_library_regressions.py tests/test_import_boundaries.py -q` -> `19 passed`

---

## Phase 3 - 守卫测试与最终回归

状态：completed

问题：

- 即使当前边界已清理，后续也容易因为便利性再次把 `research`、旧缓存命名或低层 runner 直接引回上层

执行项：

1. 补充边界守卫测试，冻结新的导入方向
2. 同步更新 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`
3. 完成最终全链回归与 smoke

验收标准：

- 边界守卫可阻止 `research` 反向渗透生产代码
- AI / Web 层与主回测底层契约之间存在清晰且可测试的应用层边界

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_batch_session_cache.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q
python tests/test_no_signals.py
python tests/test_offline_smoke.py
```

完成记录：

- 已新增 `tests/test_session_override_boundaries.py`，冻结 `app/session_overrides.py` facade 与共享价格缓存新归属位置
- 已更新 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`，同步 `core/shared_price_cache.py` 与 `app/session_overrides.py` 的新边界
- 已将最终回归矩阵扩展到 `tests/test_session_override_boundaries.py`，确保边界文档、守卫测试与主链实现一致

验证结果：

- `python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_session_override_boundaries.py tests/test_batch_session_cache.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py web/tests/test_library_regressions.py -q` -> `51 passed`
- `python -m pytest ...`（全链回归清单）`-> 180 passed`
- `python tests/test_no_signals.py` -> `[OK] no_signals fast_pipeline`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-02 | Phase 0 | completed | 创建边界瘦身执行计划，定义 research 隔离、AI/Web 会话收口与守卫测试三阶段实施顺序 | 文档落盘 |
| 2026-04-02 | Phase 1 | completed | `SharedPriceFrameCache` 已迁入 `core/`，`research/` 不再承载生产侧共享运行时能力；并新增“非 research 代码禁止静态 import research”守卫 | `tests/test_batch_session_cache.py` `tests/test_research_search_modules.py` `tests/test_import_boundaries.py` |
| 2026-04-02 | Phase 2 | completed | 应用层新增 overrides 会话 facade；AI 执行器与 Web 运行入口均已切到应用层会话编排，并新增对应 import 守卫 | `tests/test_backtest_executor_diagnostics.py` `tests/test_web_session_exports.py` `web/tests/test_library_regressions.py` `tests/test_import_boundaries.py` |
| 2026-04-02 | Phase 3 | completed | 已补 `session_overrides` / `shared_price_cache` 守卫测试并刷新架构文档；最终全链回归与 smoke 均通过 | `tests/test_import_boundaries.py` `tests/test_runtime_cache_boundaries.py` `tests/test_session_override_boundaries.py` `tests/test_batch_session_cache.py` `tests/test_backtest_executor_diagnostics.py` `tests/test_web_session_exports.py` `web/tests/test_library_regressions.py` `tests/test_no_signals.py` `tests/test_offline_smoke.py` |
