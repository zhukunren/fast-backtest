# Engine V2 production rollout observability contract plan

**文档状态**: completed
**创建日期**: 2026-04-26
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production rollout observability contract descriptor / rollout remains closed

---

## 1. 背景

上一轮 `ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_CONTRACT_PLAN_2026-04-26.md` 已冻结 production broker rule profile descriptor：

- `ProductionBrokerRuleProfileContract` / `describe_production_broker_rule_profile_contract()` 已可读。
- broker rule profile 仍是 descriptor-only，`provider_entrypoint = not_implemented`，`callable_entrypoint = not_open`。
- `ProductionRuntimeImplementationBoundaryContract` 已引用 `production_broker_rule_profile_contract`。
- `rollout_gate = not_ready`，default entrypoint cutover 仍关闭。

继续孵化 V2 时，下一刀应冻结 rollout observability contract，明确生产 rollout 前需要的指标、审计、告警、回滚证据与隐私脱敏边界。该轮只冻结 descriptor，不实现 observability pipeline，也不接主项目。

---

## 2. 目标

- 新增 `ProductionRolloutObservabilityContract` 与 `describe_production_rollout_observability_contract()`。
- 明确 rollout observability 的 signal channels、audit artifacts、alert surfaces、rollback evidence、open implementation items 与 blocked callers。
- 将 production implementation boundary descriptor 引用 `production_rollout_observability_contract`。
- 在 gate assessment 中新增 `production_rollout_observability_contract_frozen` readiness item。
- 保持 `production_runtime_surfaces_closed = blocked`、`rollout_gate = not_ready` 与 default entrypoint cutover blocked。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/runtime.py`。
- 修改 `src/engine_v2/adapters/__init__.py`。
- 修改 `src/engine_v2/adapters/gate_assessment.py`。
- 修改 `tests/test_runtime_adapter.py` 与必要的 gate manifest 断言。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不实现 rollout observability pipeline。
- 不接真实日志、指标、告警、监控、审计或回滚系统。
- 不改变 runtime diagnostics、artifact persistence 或 shadow manifest 语义。
- 不接主项目 production runtime chain。
- 不打开 default engine entrypoint。
- 不新增 Web / AI / CLI 主项目 consumer。
- 不修改 `run_backtest_v2()` 或 `run_runtime_adapter()` 行为。
- 不新增 shadow case。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/runtime.py`
- `projects/engine_v2/src/engine_v2/adapters/__init__.py`
- `projects/engine_v2/src/engine_v2/adapters/gate_assessment.py`
- `projects/engine_v2/tests/test_runtime_adapter.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT_PLAN_2026-04-26.md`

---

## 6. 分步计划

1. 新增 production rollout observability 常量与 dataclass descriptor。
2. 更新 production implementation boundary descriptor，引用 rollout observability contract。
3. 将新 descriptor 导出到 adapters public API。
4. 更新 gate assessment readiness items 与 evidence。
5. 补充 runtime descriptor tests 与 gate manifest 断言。
6. 同步 README / docs 入口与当前状态快照。
7. 执行 focused 验证并提交。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前无未提交 tracked 改动；非 V2 根项目 / engine_v3 / web 改动继续忽略。
- [x] 用户同意继续孵化 V2。
- [x] 新增 production rollout observability descriptor。
- [x] 更新 production implementation boundary 与 gate assessment evidence。
- [x] 更新测试与文档入口。
- [x] 执行验证。

---

## 8. 验证记录

执行记录：

```powershell
python -m py_compile src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py src/engine_v2/adapters/gate_assessment.py tests/test_runtime_adapter.py tests/test_cli_shadow.py
```

结果：通过。

```powershell
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_rollout_observability_contract_runtime
```

结果：通过，`11 passed, 22 warnings in 0.72s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_production_rollout_observability_contract_gate
```

结果：通过，`1 passed, 2 warnings in 103.89s`。本轮沿用 `.tmp_pytest_site/sitecustomize.py` 避免 Windows pytest basetemp ACL 问题。

```powershell
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_rollout_observability_contract_core
```

结果：通过，`18 passed, 36 warnings in 0.48s`。

---

## 9. 风险与遗留项

- rollout observability contract 不是 pipeline 实现；`pipeline_entrypoint = not_implemented`，`callable_entrypoint = not_open`。
- 本轮不验证真实指标、告警或回滚链路，只冻结未来 observability / audit / rollback 责任边界。
- production IO、calendar / corporate action、broker rule profile implementation plans 仍需后续拆分。

---

## 10. 完成状态

本轮 limited incubation 已完成：

- 新增 `ProductionRolloutObservabilityContract` 与 `describe_production_rollout_observability_contract()`，冻结 production rollout observability 的 machine-readable descriptor。
- descriptor 明确 signal channels、audit artifacts、alert surfaces、rollback evidence、open items 与 blocked callers。
- `ProductionRuntimeImplementationBoundaryContract` 现引用 `production_rollout_observability_contract`，并将其记录为 frozen child contract。
- gate assessment 新增 `production_rollout_observability_contract_frozen` readiness item。
- `production_runtime_surfaces_closed` 继续保持 `blocked`，`rollout_gate.status` 继续为 `not_ready`。
- 本轮未实现 observability pipeline，未接真实监控 / 告警 / 回滚系统，未接主项目 runtime chain，未打开 default entrypoint。

下一步建议：继续孵化时先写 production IO implementation plan、calendar / corporate action implementation plan、broker rule profile implementation plan 或 rollout observability implementation plan；仍不要打开 default entrypoint cutover。
