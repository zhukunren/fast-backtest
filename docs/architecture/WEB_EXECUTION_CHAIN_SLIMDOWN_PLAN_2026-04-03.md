# Web 执行链瘦身计划（2026-04-03）

本计划承接系统瘦身主线，聚焦 `web/backtest_runner.py` 与 `web/library.py` 的批跑/缓存执行链。目标是删除重复 orchestration，把“会话执行 + 显式 artifacts 校验 + 导出 + 状态判定”收口到统一的 Web 执行 helper。

本轮原则：

- 不保留同一职责在 `web/backtest_runner.py` 与 `web/library.py` 的双份实现
- 优先抽取共享执行 helper，而不是继续新增 facade
- 每完成一步都先跑对应测试，再进入下一步
- 文档需随进度持续更新

---

## 审计结论

当前重复点主要集中在：

1. `_run_single_strategy()` 与 `_run_single()`
   - 都在做：
     - `get_config(reload=True)`
     - `run_backtest_session_with_overrides(...)`
     - 读取 `outcome.result` / `outcome.ctx.meta`
     - `require_explicit_artifacts(run_result=...)`
     - `export_run(...)`
     - 按 `merged_df` / `meta.extra.status` 判定 `completed/no_signal/config_failed/failed`
2. 两个模块各自维护批跑后的结果字典组装
   - 字段不同，但核心状态判定与执行链相同
3. 重复 orchestration 已开始影响维护
   - 上一轮才刚统一 artifacts 校验 helper
   - 如果不继续收口，后续很容易在 batch runner / library cache 两条链上再次出现语义漂移

结论：

- 先抽一个共享 `web.execution` helper，统一会话执行、状态判定与导出
- 再让 `web/backtest_runner.py` 与 `web/library.py` 只保留各自的“结果字段映射”和“缓存写入”

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 落盘计划并冻结本轮 Web 执行链瘦身范围 | `docs/architecture/WEB_EXECUTION_CHAIN_SLIMDOWN_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 抽取共享 Web 执行 helper，并让 batch runner 先接入 | `web/execution.py` `web/backtest_runner.py` `tests/test_web_session_exports.py` | web session/export 测试通过 |
| Phase 2 | completed | 让 library 执行链接入共享 helper，删除剩余重复逻辑 | `web/library.py` `web/tests/test_library_regressions.py` | library 回归通过 |
| Phase 3 | completed | 文档同步与本轮总回归 | `docs/README.md` `docs/architecture/README.md` `docs/architecture/CURRENT_ARCHITECTURE.md` | targeted pytest + offline smoke + perf smoke |

---

## Phase 0 - 计划与范围冻结

状态：completed

输出：

- 建立本文档
- 冻结本轮范围：
  - 抽取共享 Web 执行 helper
  - `web/backtest_runner.py` / `web/library.py` 改为消费共享 helper
  - 不在本轮继续碰 Web 进度状态机与 catalog 读取逻辑

验证：

- 文档落盘

---

## Phase 1 - 共享 Web 执行 helper

状态：completed

问题：

- `web/backtest_runner.py:_run_single_strategy()` 仍手写整条执行链
- 这部分逻辑与 `web/library.py:_run_single()` 高度重复

执行项：

1. 新增共享 `web.execution` helper
2. 先让 `web/backtest_runner.py` 接入，验证批跑路径语义不变
3. 保留当前 `start_backtest()` 进度状态机，避免本轮改动过宽

阶段测试：

```powershell
python -m pytest tests/test_web_session_exports.py -q
```

完成记录：

- 已新增 `web/execution.py`
  - `WebExecutionResult`
  - `execute_web_backtest()`
- 共享 helper 已统一收口：
  - `run_backtest_session_with_overrides(...)`
  - `require_explicit_artifacts(...)`
  - `export_run(...)`
  - `completed/no_signal/config_failed/failed` 状态判定
- `web/backtest_runner.py:_run_single_strategy()` 已切到消费 `execute_web_backtest()`
- `tests/test_web_session_exports.py` 中 batch runner 相关测试已改为 patch `backtest_runner.execute_web_backtest`

验证结果：

- `python -m pytest tests/test_web_session_exports.py -q` -> `3 passed`

---

## Phase 2 - library 执行链接入共享 helper

状态：completed

问题：

- `web/library.py:_run_single()` 与 batch runner 的重复执行链仍保留
- library 只应保留：
  - 读取策略库配置
  - cache 输出
  - library 特有状态字段整理

执行项：

1. 改为调用共享 `web.execution` helper
2. 删除 library 内部重复的会话执行/状态判定代码
3. 保持 `_export_cache()` 与 library 自有 cache 行为不变

阶段测试：

```powershell
python -m pytest tests/test_web_session_exports.py web/tests/test_library_regressions.py -q
```

完成记录：

- `web/library.py:_run_single()` 已切到消费 `web.execution.execute_web_backtest()`
- library 现在只保留：
  - 策略库配置读取
  - library 专属 cache 写盘
  - library 状态字段整理
- library 内部已删除与 batch runner 重复的会话执行 / artifacts 校验 / 导出 / 状态判定链
- `tests/test_web_session_exports.py` 中的 library 成功路径已改为通过共享 `web.execution` helper 验证导出行为

验证结果：

- `python -m pytest tests/test_web_session_exports.py web/tests/test_library_regressions.py -q` -> `9 passed`

---

## Phase 3 - 文档与回归

状态：completed

执行项：

1. 更新索引与当前架构说明
2. 完成本轮 targeted 回归
3. 为下一轮更大 Web/service 瘦身准备入口

阶段测试：

```powershell
python -m pytest tests/test_web_session_exports.py web/tests/test_library_regressions.py tests/test_import_boundaries.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

完成记录：

- `docs/README.md` 已登记本轮 Web 执行链瘦身文档，并补充 `web/execution.py` 的共享职责说明
- `docs/architecture/README.md` 已补充本轮计划索引，并同步当前架构摘要中的 Web 执行链收口说明
- `docs/architecture/CURRENT_ARCHITECTURE.md` 已登记 `web/execution.py`、`web/backtest_runner.py`、`web/library.py` 的最新职责边界
- `docs/handbook.md` 的目录总览已补充 `web/execution.py`
- `tests/test_import_boundaries.py` 已同步到新的 Web 边界：入口模块依赖 `web.execution`，由后者独占 `app.backtest_session_service` 依赖

验证结果：

- `python -m pytest tests/test_session_override_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_import_boundaries.py web/tests/test_library_regressions.py -q` -> `37 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py` -> `0.539s within tolerance`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建 Web 执行链瘦身计划，冻结 batch runner / library 共享执行链收口范围 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | 已抽取 `web.execution.execute_web_backtest()` 并接入 `web/backtest_runner.py`；batch runner 相关测试已切到共享 helper | `3 passed` |
| 2026-04-03 | Phase 2 | completed | `web/library.py` 已切到共享 `web.execution.execute_web_backtest()`；剩余重复执行/状态判定逻辑已删除 | `9 passed` |
| 2026-04-03 | Phase 3 | completed | 已同步 docs 索引、当前架构与 handbook，并完成本轮 targeted regression | `37 passed` + offline smoke + perf smoke |
