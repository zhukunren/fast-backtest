# 服务层瘦身计划（2026-04-03）

本计划承接系统瘦身主线，聚焦两块仍偏臃肿的应用层服务：

- `app/runtime_bootstrap_service.py`
- `app/strategy_validation_service.py`

目标：

- 让 bootstrap 只保留运行时装配与前置步骤 orchestration，移除分散的 metadata 状态写入职责
- 把策略验真从“大一统 service 文件”拆成可测试、可复用的协议/执行/判定/报告模块
- 继续收紧 app 层 import / API 边界，为后续功能扩展与重构留出更清晰落点

本轮原则：

- 不为旧服务内部结构保留兼容壳
- 每完成一个阶段必须先跑对应测试，再进入下一阶段
- 文档与索引随进度同步更新
- 不扩大到 Web 进度状态机或新的研究子系统改造

---

## 审计结论

### 1. `app/runtime_bootstrap_service.py`

当前问题不在体量，而在职责混杂：

1. 同时承担
   - `RuntimeContext` 构造
   - 执行策略打印/日志
   - 配置校验失败写 metadata
   - 策略加载失败写 metadata
   - 策略契约/风控契约解析
2. 失败态 metadata 写入与 `app/backtest_session_service.py` 的运行中/失败/完成态 metadata 写入分散在两个模块
3. 一旦 run metadata 结构继续演进，需要在 bootstrap 与 session 两侧同时改动，容易产生语义漂移

结论：

- 需要把 session metadata 状态迁移集中到独立 helper
- `RuntimeBootstrapService` 只保留 bootstrap orchestration 与纯前置校验/解析

### 2. `app/strategy_validation_service.py`

当前文件是典型的单文件大杂烩：

1. 同时包含
   - 协议 dataclass
   - 协议 JSON 解析
   - case 运行与路径覆盖构造
   - gate 计算
   - verdict 汇总
   - Markdown 渲染
   - JSON/Markdown 写盘
2. 单元测试只能通过 service 私有方法切入，测试颗粒度偏粗
3. 后续如果增加新的 gate kind、报告格式或多协议版本，会继续把复杂度堆到同一文件

结论：

- 应拆到 `app/strategy_validation/` 子包
- 保留薄 orchestration service 作为工具入口对接点

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 审计服务层职责并落盘计划 | `docs/architecture/SERVICE_LAYER_SLIMDOWN_PLAN_2026-04-03.md` | 文档创建完成 |
| Phase 1 | completed | 集中 session metadata 状态写入，瘦身 bootstrap/session 边界 | `app/session_metadata.py` `app/runtime_bootstrap_service.py` `app/backtest_session_service.py` | session/bootstrap 相关测试通过 |
| Phase 2 | completed | 拆分策略验真协议/执行/判定/报告模块，薄化 validation service | `app/strategy_validation/` `app/strategy_validation_service.py` `tools/validate_strategy.py` | strategy validation 相关测试通过 |
| Phase 3 | completed | 文档同步与本轮总回归 | `docs/README.md` `docs/architecture/README.md` `docs/architecture/CURRENT_ARCHITECTURE.md` `docs/validation/strategy_validation.md` | targeted pytest + offline smoke + perf smoke |
| Phase 4 | completed | 拆分 diagnostics service 内部职责，保留薄 orchestration service | `app/diagnostics/` `app/diagnostics_service.py` `tests/test_application_diagnostics.py` | diagnostics 相关测试通过 |
| Phase 5 | completed | 提取 summary 纯计算 helper，并小步函数化 bootstrap 逻辑 | `app/run_summary_support.py` `app/run_summary_service.py` `app/runtime_bootstrap_service.py` | summary/bootstrap 相关测试通过 |
| Phase 6 | completed | 同步文档并完成本轮低风险 app 层精修回归 | `docs/README.md` `docs/architecture/README.md` `docs/architecture/CURRENT_ARCHITECTURE.md` `docs/handbook.md` | targeted pytest + offline smoke + perf smoke |
| Phase 7 | pending | 对 session orchestrator 做轻整理，收口局部重复但不新增抽象层 | `app/backtest_session_service.py` `tests/test_backtest_session_service.py` | session 相关测试通过 |
| Phase 8 | pending | 文档回填与本轮 session 轻整理回归 | `docs/README.md` `docs/architecture/README.md` `docs/architecture/CURRENT_ARCHITECTURE.md` | targeted pytest + offline smoke + perf smoke |

---

## Phase 0 - 计划与范围冻结

状态：completed

输出：

- 建立本文档
- 冻结本轮范围：
  - session metadata helper 收口
  - bootstrap service 职责收缩
  - strategy validation service 拆分为子模块
  - 文档索引与当前架构同步

验证：

- 文档落盘

---

## Phase 1 - session metadata 收口

状态：completed

执行项：

1. 提取 session metadata helper，统一 running / failed / completed 三类状态写入
2. 让 `RuntimeBootstrapService` 的 config failure / strategy load failure 走统一 helper
3. 让 `app/backtest_session_service.py` 删除重复 metadata 拼装逻辑

阶段测试：

```powershell
python -m pytest tests/test_application_assess_summary.py tests/test_session_override_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_backtest_session_metadata.py -q
```

完成记录：

- 已新增 `app/session_metadata.py`，统一承接 `running/failed/completed` 三类 run metadata 写入
- `app/runtime_bootstrap_service.py` 的 config failure / strategy load failure 已切到共享 helper
- `app/backtest_session_service.py` 已删除本地重复 metadata 拼装逻辑，诊断/摘要/完成态统一复用 helper
- `tests/test_backtest_session_metadata.py` 已切到新的 helper 边界，冻结阶段耗时仍会写入完成态 metadata

验证结果：

- `python -m pytest tests/test_application_assess_summary.py tests/test_session_override_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_backtest_session_metadata.py -q` -> `13 passed`

---

## Phase 2 - strategy validation 子模块拆分

状态：completed

执行项：

1. 抽出协议 dataclass 与 JSON loader
2. 抽出 case 执行与结果序列化
3. 抽出 gate 计算 / verdict 汇总 / Markdown 渲染 / 报告写盘
4. 保留 `StrategyValidationService` 作为薄 orchestration 层，对 `tools/validate_strategy.py` 暴露稳定入口

阶段测试：

```powershell
python -m pytest tests/test_strategy_validation_service.py tests/test_import_boundaries.py -q
```

完成记录：

- 已新增 `app/strategy_validation/` 子包：
  - `models.py`：协议 dataclass
  - `protocol.py`：协议 JSON loader / serializer
  - `runner.py`：case 执行、路径覆盖与结果序列化
  - `gates.py`：gate 计算与 verdict 汇总
  - `reporting.py`：JSON/Markdown 报告写盘
- `app/strategy_validation_service.py` 已瘦身为薄 orchestration 入口，继续为 `tools/validate_strategy.py` 提供稳定 service API
- `tests/test_strategy_validation_service.py` 与 `tests/test_import_boundaries.py` 已补守卫，冻结“薄 service + 子模块拆分”的边界

验证结果：

- `python -m pytest tests/test_strategy_validation_service.py tests/test_import_boundaries.py -q` -> `27 passed`

---

## Phase 3 - 文档与总回归

状态：completed

执行项：

1. 同步 docs 索引、当前架构与策略验真说明
2. 跑本轮 targeted regression
3. 为下一轮更大的 service/orchestration 瘦身准备入口

阶段测试：

```powershell
python -m pytest tests/test_application_assess_summary.py tests/test_session_override_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_strategy_validation_service.py tests/test_import_boundaries.py tests/test_backtest_session_metadata.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

完成记录：

- 已同步 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md` 与 `docs/validation/strategy_validation.md`
- `docs/validation/pydantic.md` 也已补充策略验真实现边界说明，避免验证文档索引继续指向旧单文件结构
- 本轮服务层瘦身已完成：
  - session metadata 写盘收口到 `app/session_metadata.py`
  - `RuntimeBootstrapService` 删除分散的失败态 metadata 拼装
  - `StrategyValidationService` 内部逻辑拆分到 `app/strategy_validation/` 子包
- 下一轮可继续沿 app/service 主线瘦身，例如：
  - `app/runtime_bootstrap_service.py` 内部继续函数化，压缩日志/打印辅助
  - `app/diagnostics_service.py` / `app/run_summary_service.py` 的 orchestration 进一步拆薄

最终验证结果：

- `python -m pytest tests/test_application_assess_summary.py tests/test_session_override_boundaries.py tests/test_backtest_executor_diagnostics.py tests/test_web_session_exports.py tests/test_strategy_validation_service.py tests/test_import_boundaries.py tests/test_backtest_session_metadata.py -q` -> `40 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py` -> `within tolerance`

---

## Phase 4 - diagnostics helper 拆分

状态：completed

执行项：

1. 把单次诊断、多起始点复跑、snapshot 与写盘逻辑从 `app/diagnostics_service.py` 中拆开
2. 保留 `BacktestDiagnosticsService` 作为薄 orchestration 入口
3. 增加 import boundary / 细颗粒度测试，冻结新的 helper 边界

阶段测试：

```powershell
python -m pytest tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_import_boundaries.py -q
```

完成记录：

- 已新增 `app/diagnostics/` 子包：
  - `single_run.py`：单次回测诊断生成
  - `multi_start.py`：多起始点复跑配置与稳健性摘要
  - `snapshot.py`：轻量诊断 snapshot 提取
  - `reporting.py`：诊断 JSON 写盘与 metadata 回填
- `app/diagnostics_service.py` 已瘦身为薄 orchestration 层，仅负责串联 helper
- `app/strategy_validation/runner.py` 已直接依赖 `app.diagnostics.snapshot`，不再通过 diagnostics service 间接取 snapshot helper
- `tests/test_application_diagnostics.py` 已补充 snapshot 细颗粒度测试，并把 patch 点切到真实 helper 模块
- `tests/test_import_boundaries.py` 已新增守卫，冻结 diagnostics service 必须继续依赖拆分后的 helper 模块

验证结果：

- `python -m pytest tests/test_application_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_import_boundaries.py -q` -> `34 passed`

---

## Phase 5 - summary helper 与 bootstrap 小步函数化

状态：completed

执行项：

1. 抽出 `RunSummaryService` 的 assess 聚合与 curve 摘要纯计算 helper
2. 让 `RunSummaryService` 只保留输出 orchestration
3. 对 `RuntimeBootstrapService` 做小步函数化，只提炼纯 helper，不改变 bootstrap 总体入口

阶段测试：

```powershell
python -m pytest tests/test_application_assess_summary.py tests/test_topn_trade_segments_summary.py tests/test_import_boundaries.py -q
```

完成记录：

- 已新增 `app/run_summary_support.py`：
  - `build_assess_summary_metrics()`
  - `build_assess_summary_lines()`
  - `build_curve_summary_lines()`
  - `build_result_meta_payload()`
- `app/run_summary_service.py` 已改为消费纯计算 helper，自身只保留控制台输出 orchestration
- `app/runtime_bootstrap_service.py` 已提炼 `_build_runtime_layout()`、`_emit_config_validation_messages()`、`_risk_threshold_order_warning()` 与 `_strategy_contract_summary()` 等纯 helper
- `tests/test_application_assess_summary.py` 已新增对 `build_assess_summary_metrics()` 的细颗粒度断言
- `tests/test_import_boundaries.py` 已新增守卫，冻结 `RunSummaryService` 必须继续通过 `run_summary_support` 复用纯 helper

验证结果：

- `python -m pytest tests/test_application_assess_summary.py tests/test_topn_trade_segments_summary.py tests/test_import_boundaries.py -q` -> `37 passed`

---

## Phase 6 - 文档同步与低风险回归

状态：completed

执行项：

1. 同步 docs 索引、handbook 与当前架构说明
2. 跑本轮 app 层精修 targeted regression
3. 用 offline smoke 与 perf smoke 确认 maintainability 改动未引入性能回退

阶段测试：

```powershell
python -m pytest tests/test_application_diagnostics.py tests/test_application_assess_summary.py tests/test_topn_trade_segments_summary.py tests/test_backtest_executor_diagnostics.py tests/test_import_boundaries.py tests/test_session_override_boundaries.py tests/test_web_session_exports.py tests/test_backtest_session_metadata.py tests/test_strategy_validation_service.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

完成记录：

- 已同步 `docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md` 与 `docs/handbook.md`
- 文档已登记本轮新增边界：
  - `app/diagnostics/` 子包
  - `app/run_summary_support.py`
  - `RuntimeBootstrapService` 仅做小步函数化，不触碰热路径计算
- 本轮精修继续遵循“薄 orchestration + 纯 helper”的 app 层策略，没有回流为单个大 service 文件

最终验证结果：

- `python -m pytest tests/test_application_diagnostics.py tests/test_application_assess_summary.py tests/test_topn_trade_segments_summary.py tests/test_backtest_executor_diagnostics.py tests/test_import_boundaries.py tests/test_session_override_boundaries.py tests/test_web_session_exports.py tests/test_backtest_session_metadata.py tests/test_strategy_validation_service.py -q` -> `52 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py` -> `0.511s within tolerance`

---

## Phase 7 - session orchestrator 轻整理

状态：completed

执行项：

1. 保留 `app/backtest_session_service.py` 作为唯一 session orchestrator
2. 只收口局部重复，不新增 facade / manager / service 层
3. 为轻整理后的 orchestrator 增加最小守卫测试

阶段测试：

```powershell
python -m pytest tests/test_backtest_session_service.py tests/test_session_override_boundaries.py tests/test_import_boundaries.py tests/test_web_session_exports.py tests/test_backtest_executor_diagnostics.py -q
```

完成记录：

- `app/backtest_session_service.py` 仍保持单一主入口 `run_backtest_session()`
- 已新增 `_outcome()` 与 `_write_session_running_metadata()` 两个私有 helper，用于收口：
  - 空 outcome / 成功 outcome 构造
  - running metadata 写入的重复参数拼装
- diagnostics 与 summary 现在共用同一个局部 `ensure_meta()` callback，不再在 session 主链中写两份重复 lambda
- 本轮没有新增任何新的 service / facade / manager；session 复杂度只做局部压平，没有继续扩张抽象层数
- 已新增 `tests/test_backtest_session_service.py`，冻结：
  - 成功路径会复用同一个 running metadata callback
  - 配置校验失败仍会快速返回空 outcome

验证结果：

- `python -m pytest tests/test_backtest_session_service.py tests/test_session_override_boundaries.py tests/test_import_boundaries.py tests/test_web_session_exports.py tests/test_backtest_executor_diagnostics.py -q` -> `37 passed`

---

## Phase 8 - 文档回填与 session 回归

状态：completed

执行项：

1. 同步 session 轻整理的边界说明
2. 跑 targeted regression + smoke
3. 再次确认未引入性能回退

阶段测试：

```powershell
python -m pytest tests/test_backtest_session_service.py tests/test_application_diagnostics.py tests/test_application_assess_summary.py tests/test_backtest_executor_diagnostics.py tests/test_import_boundaries.py tests/test_session_override_boundaries.py tests/test_web_session_exports.py tests/test_backtest_session_metadata.py tests/test_strategy_validation_service.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

完成记录：

- 已同步 `docs/README.md`、`docs/architecture/README.md` 与 `docs/architecture/CURRENT_ARCHITECTURE.md`
- 文档已明确：`app/backtest_session_service.py` 继续作为单一 orchestrator，本轮只做轻整理，不继续新增分层
- session 轻整理后，app 层仍保持“薄 orchestration + 纯 helper”策略，但没有把主 session 链切碎成多文件跳转

最终验证结果：

- `python -m pytest tests/test_backtest_session_service.py tests/test_application_diagnostics.py tests/test_application_assess_summary.py tests/test_backtest_executor_diagnostics.py tests/test_import_boundaries.py tests/test_session_override_boundaries.py tests/test_web_session_exports.py tests/test_backtest_session_metadata.py tests/test_strategy_validation_service.py -q` -> `49 passed`
- `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
- `python tools/perf_smoke.py` -> `0.513s within tolerance`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-03 | Phase 0 | completed | 完成服务层职责审计，确认本轮聚焦 session metadata 收口与 strategy validation 子模块拆分 | 文档落盘 |
| 2026-04-03 | Phase 1 | completed | `app/session_metadata.py` 已收口 running/failed/completed metadata 写入，bootstrap/session 重复逻辑已删除 | `13 passed` |
| 2026-04-03 | Phase 2 | completed | `app/strategy_validation/` 子包已承接协议/执行/gate/reporting，`StrategyValidationService` 已瘦身为薄 orchestration | `27 passed` |
| 2026-04-03 | Phase 3 | completed | 文档索引、验证文档与当前架构已同步，本轮 targeted regression / offline smoke / perf smoke 全部通过 | `40 passed` + `offline smoke OK` + `perf_smoke within tolerance` |
| 2026-04-03 | Phase 4 | completed | `app/diagnostics_service.py` 已瘦身为薄 orchestration，单次诊断 / 多起始点复跑 / snapshot / 写盘已拆到 `app/diagnostics/` | `34 passed` |
| 2026-04-03 | Phase 5 | completed | `RunSummaryService` 已切到 `app/run_summary_support.py` 纯 helper，`RuntimeBootstrapService` 仅做小步函数化 | `37 passed` |
| 2026-04-03 | Phase 6 | completed | docs 索引与当前架构已同步，本轮 app 层精修 targeted regression / offline smoke / perf smoke 全部通过 | `52 passed` + `offline smoke OK` + `perf_smoke within tolerance` |
| 2026-04-03 | Phase 7 | completed | `app/backtest_session_service.py` 只做轻整理：收口 outcome / running metadata 重复逻辑，并复用同一个 `ensure_meta()` callback | `37 passed` |
| 2026-04-03 | Phase 8 | completed | session 轻整理后的文档与回归已完成，继续保持单一 orchestrator 且未引入性能回退 | `49 passed` + `offline smoke OK` + `perf_smoke within tolerance` |
