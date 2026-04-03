# 系统瘦身主线计划（2026-04-03）

本计划标志着本轮工作从“性能回收专项”切回“系统瘦身与未来扩展准备”主线。目标不是继续追逐微观性能，而是继续删除中间转发层、收紧 orchestration/service 边界，并为后续持续重构与功能扩展降低耦合成本。

本轮原则：

- 优先删除只为兼容或拼装存在的应用层/服务层薄 facade
- 优先统一真实入口，避免同一职责在多个 service/web 模块重复实现
- 每完成一步都先跑针对性测试，再进入下一步
- 文档需随进度持续更新

---

## 审计结论

当前最值得先清理的 orchestration/service 残留点有两类：

1. `app/session_overrides.py`
   - 当前仅承担 `apply_config_overrides()` + `run_backtest_session()` 的一层薄包装
   - AI/Web 上层都经由该 facade 进入会话执行链
   - 这使 `app` 层同时存在两个 session 入口模块：`backtest_session_service.py` 与 `session_overrides.py`
2. Web 侧显式结果解析仍有重复
   - `web/exporter.py` 已具备 artifacts 显式校验逻辑
   - `web/backtest_runner.py` 与 `web/library.py` 又各自维护一份 `_require_artifacts()`，造成重复边界判断

结论：

- Phase 1：把 `run_backtest_session_with_overrides()` 并回 `app/backtest_session_service.py`，删除 `app/session_overrides.py`
- Phase 2：把 Web 侧 artifacts 显式校验统一收口到 `web/exporter.py`

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 落盘系统瘦身主线计划并冻结第一批边界清理范围 | `docs/architecture/SYSTEM_SLIMDOWN_MAINLINE_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 删除 `app/session_overrides.py`，统一到单一 session service 入口 | `app/backtest_session_service.py` `app/session_overrides.py` `ai/` `web/` `tests/` | session/AI/Web/import-boundary 通过 |
| Phase 2 | completed | 统一 Web artifacts 显式校验入口，删除重复 helper | `web/exporter.py` `web/backtest_runner.py` `web/library.py` `tests/` | web/export 回归通过 |
| Phase 3 | completed | 文档同步与主线第一阶段总回归 | `docs/README.md` `docs/architecture/README.md` `docs/architecture/CURRENT_ARCHITECTURE.md` | targeted pytest + offline smoke + perf smoke |

---

## Phase 0 - 计划与范围冻结

状态：completed

输出：

- 建立本文档
- 冻结第一阶段系统瘦身范围：
  - 删除 `app/session_overrides.py`
  - 收口 Web artifacts 校验 helper

验证：

- 文档落盘

---

## Phase 1 - 单一 session service 入口

状态：completed

问题：

- `app/backtest_session_service.py` 已是主会话编排服务
- `app/session_overrides.py` 只是把 `apply_config_overrides()` 再转发给 `run_backtest_session()`
- AI/Web 因此依赖了一个额外 facade，而不是直接依赖真实 service

执行项：

1. 在 `app/backtest_session_service.py` 内直接提供 `run_backtest_session_with_overrides()`
2. 删除 `app/session_overrides.py`
3. AI/Web/import-boundary/test 全部切到新的真实入口

阶段测试：

```powershell
python -m pytest tests/test_session_override_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_import_boundaries.py -q
```

完成记录：

- `run_backtest_session_with_overrides()` 已并回 `app/backtest_session_service.py`
- `app/session_overrides.py` 已删除
- `ai/backtest_executor.py`、`web/backtest_runner.py`、`web/library.py` 已直接依赖真实的 `app.backtest_session_service`
- `tests/test_session_override_boundaries.py` 与 `tests/test_import_boundaries.py` 已切到新的真实入口

验证结果：

- `python -m pytest tests/test_session_override_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_import_boundaries.py -q` -> `31 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`

---

## Phase 2 - 统一 Web artifacts 校验入口

状态：completed

问题：

- `web/exporter.py` 已掌握 artifacts 显式校验的唯一语义
- `web/backtest_runner.py` 与 `web/library.py` 又各自保留本地 `_require_artifacts()`
- 这类重复 helper 会让 Web 服务边界再次散开

执行项：

1. 在 `web/exporter.py` 提供公开的 artifacts 解析 helper
2. 删除 `web/backtest_runner.py` / `web/library.py` 的本地重复实现
3. 保持 Web 侧“缺少 artifacts 快速失败”的契约不变

阶段测试：

```powershell
python -m pytest tests/test_web_session_exports.py web/tests/test_library_regressions.py -q
```

完成记录：

- `web/exporter.py` 已将 artifacts 显式校验 helper 收口为公开的 `require_explicit_artifacts()`
- `web/backtest_runner.py` 与 `web/library.py` 已删除本地 `_require_artifacts()` 重复实现
- Web 侧缺失 artifacts 时仍保持快速失败，但错误语义已统一由 `web/exporter.py` 单点维护

验证结果：

- `python -m pytest tests/test_web_session_exports.py web/tests/test_library_regressions.py -q` -> `9 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py` -> `0.590s`, `within tolerance`

---

## Phase 3 - 回归与后续入口

状态：completed

执行项：

1. 同步文档索引与当前架构说明
2. 完成主线第一阶段 targeted 回归
3. 明确下一轮系统瘦身入口

阶段测试：

```powershell
python -m pytest tests/test_session_override_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_import_boundaries.py web/tests/test_library_regressions.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

完成记录：

- 已同步 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`
- 系统瘦身主线第一阶段已经完成：
  - `app/session_overrides.py` 删除
  - 配置覆盖会话入口并回 `app/backtest_session_service.py`
  - Web artifacts 校验 helper 收口到 `web/exporter.py`
- 下一轮可继续围绕更大的 orchestration/service 模块开展瘦身，例如：
  - `web/backtest_runner.py` / `web/library.py` 的批跑与缓存执行链再收口
  - `app/runtime_bootstrap_service.py` / `app/strategy_validation_service.py` 的职责再切分

最终验证结果：

- `python -m pytest tests/test_session_override_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_import_boundaries.py web/tests/test_library_regressions.py -q` -> `37 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py` -> `0.598s`, `within tolerance`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 创建系统瘦身主线计划，冻结 `session_overrides` 删除与 Web artifacts helper 收口范围 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | `run_backtest_session_with_overrides()` 已并回 `app/backtest_session_service.py`，`app/session_overrides.py` 已删除，AI/Web/import-boundary 已切到真实 service 入口 | `31 passed` + `offline smoke OK` |
| 2026-04-03 | Phase 2 | completed | Web artifacts 显式校验已统一收口到 `web/exporter.py:require_explicit_artifacts()`，`web/backtest_runner.py` / `web/library.py` 的本地重复 helper 已删除 | `9 passed` + `perf_smoke within tolerance` |
| 2026-04-03 | Phase 3 | completed | 文档索引与当前架构说明已同步，系统瘦身主线第一阶段 targeted 回归 / offline smoke / perf smoke 全部通过 | `37 passed` + `offline smoke OK` + `perf_smoke within tolerance` |
