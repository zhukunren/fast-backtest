# execution semantics / validated package 执行计划（2026-04-03）

本文档用于跟踪本轮两项后续重构：

1. 统一 `core/trade_state_machine.py` 与 `backtest/engine_metrics.py` 之间的执行语义边界，收口买卖信号解析、状态推进与窗口推导逻辑
2. 清理历史包命名与残留路径，把 `strategies.qualified` 正式收口为新的 `strategies.validated`，删除旧包名引用

目标：

- 让 `engine_metrics.py` 不再自己维护一套隐式交易状态判定/flag fallback，而是通过统一执行语义 helper 消费状态机结果
- 让单票指标、交易明细、净值曲线、summary fastpath 在同一套 trade-flag 解析入口上运行
- 删除 `strategies.qualified` 这类历史命名，改为更清晰的 `strategies.validated`
- 同步更新文档与守卫测试，避免旧边界和旧包名回流

约束：

- 不保留旧包名兼容层
- 每完成一个阶段，先通过阶段测试，再进入下一阶段
- 每个阶段完成后，必须更新本文档

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 落盘计划并锁定两项改造范围 | `docs/architecture/EXECUTION_SEMANTICS_AND_VALIDATED_PACKAGE_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 统一执行语义入口，移除 engine_metrics 内部重复 trade-flag/state fallback | `backtest/execution_semantics.py` `backtest/engine_metrics.py` `tests/` | 执行语义 / engine metrics 回归 |
| Phase 2 | completed | 将 `strategies.qualified` 重命名为 `strategies.validated` 并清理引用 | `strategies/` `app/` `web/` `research/` `tests/` | 导入 / 目录边界回归 |
| Phase 3 | completed | 更新文档、补守卫并执行最终回归 | `README.md` `docs/` `tests/` | 全链回归 / smoke |

---

## Phase 0 - 计划与范围冻结

状态：completed

输出：

- 建立本文档
- 锁定“执行语义统一 + validated 包重命名”两阶段改造范围

验证：

- 无代码测试；以文档落盘为准

---

## Phase 1 - 执行语义统一

状态：completed

问题：

- `engine_metrics.py` 仍在多个函数内分别处理 `buy_trade/sell_trade`、`direction`、`signal_df` 与 `execution_policy` 的 fallback
- 交易明细、净值曲线、summary fastpath 虽然都依赖状态机结果，但 trade-flag 解析入口分散，不利于后续继续收口
- 这会让 `trade_state_machine` 的原子状态推进与 `engine_metrics` 的消费逻辑之间形成隐性重复

执行项：

1. 在 `backtest/execution_semantics.py` 增加统一的 trade-flag 解析结果对象/辅助函数
2. 让 `build_trades_from_signals()`、`build_daily_equity_curve()`、`backtest_results()`、summary fastpath 全部改走统一 helper
3. 删除 `engine_metrics.py` 内部重复的 flag fallback 分支
4. 增加回归测试，冻结“执行语义 helper 是唯一入口”的边界

验收标准：

- `engine_metrics.py` 不再在多个函数中重复维护 trade-flag 解析逻辑
- 显式 `buy_trade/sell_trade`、`direction`、`signal_df` 三种输入路径统一通过同一 helper 进入状态机
- execution semantics / engine metrics 相关测试通过

阶段测试：

```powershell
python -m pytest tests/test_execution_semantics.py tests/test_engine_metrics_summary_only.py tests/test_p0_regressions.py tests/test_p1_regressions.py tests/test_trade_return_consistency.py tests/test_stop_loss_equity_curve.py -q
```

完成记录：

- 已在 `backtest/execution_semantics.py` 新增 `ResolvedTradeFlags`、`resolve_trade_flags()`、`resolve_trade_flags_from_frames()`，统一 trade-flag 解析、状态机消费与 entry/exit flag 生成
- `backtest/engine_metrics.py` 中的 `build_trades_from_signals()`、`build_daily_equity_curve()`、`backtest_results()` 与 summary fastpath 已切到统一 helper，不再各自维护一套 `direction / signal_df / buy_trade / sell_trade` fallback
- `engine_metrics.py` 现只负责 DataFrame 规整、交易明细/净值/指标计算；trade-flag 状态判定统一收口到 `execution_semantics.py`
- 已补测试覆盖，冻结“显式 trade flags 与 direction 路径必须走同一执行语义入口”的边界

验证结果：

- `python -m pytest tests/test_execution_semantics.py tests/test_engine_metrics_summary_only.py tests/test_p0_regressions.py tests/test_p1_regressions.py tests/test_trade_return_consistency.py tests/test_stop_loss_equity_curve.py -q` -> `19 passed`

---

## Phase 2 - validated 包重命名与历史路径清理

状态：completed

问题：

- `strategies.qualified` 仍承载生产语义，但命名带有历史迁移痕迹，可读性弱
- Web 策略库、策略验真、research proxy 与若干测试仍直接引用旧包名
- 旧包名继续存在会让后续 refactor 与文档口径长期背负历史术语

执行项：

1. 将 `strategies/qualified/` 重命名为 `strategies/validated/`
2. 全仓库更新 `strategies.qualified` -> `strategies.validated`
3. 更新 family/layout、Web 策略库、策略验真协议与 research proxy 引用
4. 增加守卫，禁止旧包名在代码侧回流

验收标准：

- 主代码、测试、research、web 不再引用 `strategies.qualified`
- `strategies/qualified/` 真实目录被删除
- 新 family 命名与文档一致

阶段测试：

```powershell
python -m pytest tests/test_batch_session_cache.py tests/test_strategy_validation_service.py web/tests/test_strategy_library_catalog.py tests/test_import_boundaries.py -q
```

完成记录：

- 已将真实目录从 `strategies/qualified/` 重命名为 `strategies/validated/`，旧目录已删除
- `strategies/layout.py`、`web/library.py`、`web/backtest_runner.py`、`web/data_reader.py`、`app/strategy_validation_service.py`、`research/strategies/*` 与相关测试已全部切换到 `strategies.validated`
- Web family 命名已同步改为 `validated / 已验证`，策略验真默认 `promotion_target` 与协议模板也已切换
- 已补 `tests/test_import_boundaries.py` 守卫，冻结“代码树内不得再出现 `strategies.qualified` 且旧目录必须不存在”的边界

验证结果：

- `python -m pytest tests/test_batch_session_cache.py tests/test_strategy_validation_service.py web/tests/test_strategy_library_catalog.py tests/test_import_boundaries.py -q` -> `41 passed`

---

## Phase 3 - 文档、守卫与最终回归

状态：completed

执行项：

1. 更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`、`docs/validation/*.md`
2. 补充边界守卫，禁止旧包名与旧执行语义 fallback 回流
3. 完成最终回归与离线 smoke

阶段测试：

```powershell
python -m pytest tests/test_execution_semantics.py tests/test_engine_metrics_summary_only.py tests/test_p0_regressions.py tests/test_p1_regressions.py tests/test_trade_return_consistency.py tests/test_stop_loss_equity_curve.py tests/test_batch_session_cache.py tests/test_strategy_validation_service.py web/tests/test_strategy_library_catalog.py tests/test_import_boundaries.py -q
python tests/test_no_signals.py
python tests/test_offline_smoke.py
```

完成记录：

- 已更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md`、`docs/validation/strategy_validation.md`、`docs/validation/pydantic.md`，统一 `strategies.validated` 命名与执行语义 helper 边界说明
- 已在 `tests/test_import_boundaries.py` 增加守卫：冻结 `engine_metrics.py` 必须通过 `execution_semantics.py` 访问执行语义 helper，禁止重新直接耦合 `core.trade_state_machine.py`
- 文档索引已补入本执行记录，便于后续继续追踪该轮 execution semantics / package cleanup 的决策与验证

验证结果：

- `python -m pytest tests/test_execution_semantics.py tests/test_engine_metrics_summary_only.py tests/test_p0_regressions.py tests/test_p1_regressions.py tests/test_trade_return_consistency.py tests/test_stop_loss_equity_curve.py tests/test_batch_session_cache.py tests/test_strategy_validation_service.py web/tests/test_strategy_library_catalog.py tests/test_import_boundaries.py -q` -> `61 passed`
- `python tests/test_no_signals.py` -> `[OK] no_signals fast_pipeline`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建执行语义统一与 validated 包重命名计划，锁定两阶段范围 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | `engine_metrics` 已统一改走 `execution_semantics` 的 trade-flag 解析 helper，交易明细/净值/summary fastpath 不再各自维护 fallback | `19 passed` |
| 2026-04-03 | Phase 2 | completed | `strategies.qualified` 已重命名为 `strategies.validated`，web/research/validation/tests 全部切到新包名，并增加旧包名回流守卫 | `41 passed` |
| 2026-04-03 | Phase 3 | completed | 文档与索引已统一切到 `strategies.validated` / `execution_semantics.py` 边界说明，并新增 `engine_metrics` 执行语义 helper 守卫；最终回归与离线 smoke 全部通过 | `61 passed` + `no_signals/offline_smoke OK` |
