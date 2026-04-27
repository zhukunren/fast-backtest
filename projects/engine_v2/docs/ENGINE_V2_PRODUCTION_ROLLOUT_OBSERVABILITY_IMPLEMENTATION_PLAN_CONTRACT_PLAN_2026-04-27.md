# Engine V2 production rollout observability implementation plan contract plan

**文档状态**: completed
**创建日期**: 2026-04-27
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production rollout observability implementation plan contract descriptor / no pipeline implementation

---

## 1. 背景

上一轮 `ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md` 已冻结 production broker rule profile implementation plan descriptor：

- `ProductionBrokerRuleProfileImplementationPlanContract` / `describe_production_broker_rule_profile_implementation_plan_contract()` 已可读。
- broker rule profile implementation plan 仍是 descriptor-only，`implementation_status = not_executed`，`implementation_entrypoint = not_implemented`，`callable_entrypoint = not_open`。
- `ProductionBrokerRuleProfileContract` 已引用 `production_broker_rule_profile_implementation_plan_contract`。
- `rollout_gate = not_ready`，default entrypoint cutover 仍关闭。

继续孵化 V2 时，下一刀应冻结 rollout observability implementation plan contract descriptor，用机器可读形式描述未来 signal pipeline、audit artifact、alert threshold、rollback evidence store、redaction policy 与 rollout decision record 的实现阶段、工作项、验证门、回滚约束与禁止调用方。本轮仍不实现 observability pipeline，不绑定真实 monitoring / alert / rollback 系统，不打开生产 runtime surface。

---

## 2. 目标

- 新增 `ProductionRolloutObservabilityImplementationPlanContract` 与 `describe_production_rollout_observability_implementation_plan_contract()`。
- 明确 rollout observability implementation plan 的 phases、required work items、validation gates、rollback constraints、blocked callers 与 non-goals。
- 将 `ProductionRolloutObservabilityContract` 关联到该 implementation plan contract。
- 将 `ProductionRuntimeImplementationBoundaryContract` 的 frozen child contracts 扩展到该 plan descriptor。
- 在 gate assessment 中新增 `production_rollout_observability_implementation_plan_contract_frozen` readiness item 与 evidence。
- 保持 `implementation_status = not_executed`、`callable_entrypoint = not_open`、`production_runtime_surfaces_closed = blocked`、`rollout_gate = not_ready`。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/runtime.py`。
- 修改 `src/engine_v2/adapters/__init__.py`。
- 修改 `src/engine_v2/adapters/gate_assessment.py`。
- 修改 `tests/test_runtime_adapter.py` 与必要的 gate manifest 断言。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不实现 production rollout observability pipeline。
- 不读取、写入、绑定任何真实 monitoring、alert、audit、rollback 或 incident system。
- 不改变 `run_backtest_v2()`、`run_runtime_adapter()`、shadow CLI 或 artifact persistence 行为。
- 不新增 CLI / Web / AI / 主项目 consumer。
- 不打开 callable production runtime entrypoint、default entrypoint cutover 或 rollout gate。
- 不把 plan descriptor 当作实现完成信号；本轮只冻结 plan contract。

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
- `projects/engine_v2/docs/ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-27.md`

---

## 6. 分步计划

1. 新增 rollout observability implementation plan 常量与 dataclass descriptor。
2. 更新 rollout observability descriptor 与 implementation boundary descriptor，引用 plan contract。
3. 将新 descriptor 导出到 adapters public API。
4. 更新 gate assessment readiness items 与 blocked surface evidence。
5. 补充 runtime descriptor tests 与 gate manifest 断言。
6. 同步 README / docs 入口与当前状态快照。
7. 执行 focused 验证并提交。

---

## 7. 实施进度

- [x] 确认 V2 子项目当前 tracked 状态干净；非 V2 / engine_v3 改动继续不触碰。
- [x] 用户同意继续孵化 V2。
- [x] 新增 rollout observability implementation plan descriptor。
- [x] 更新 gate assessment evidence 与测试断言。
- [x] 更新文档入口与当前状态。
- [x] 执行验证。

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py src/engine_v2/adapters/gate_assessment.py tests/test_runtime_adapter.py tests/test_cli_shadow.py
```

结果：通过。

```powershell
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_rollout_observability_implementation_plan_contract_runtime
```

结果：`15 passed, 30 warnings in 0.60s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_production_rollout_observability_implementation_plan_contract_gate
```

结果：`1 passed, 2 warnings in 109.38s`。

```powershell
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_rollout_observability_implementation_plan_contract_core
```

结果：`18 passed, 36 warnings in 0.64s`。

```powershell
git diff --check -- README.md docs/README.md docs/ARCHIVE_INDEX.md docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md docs/ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-27.md src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py src/engine_v2/adapters/gate_assessment.py tests/test_runtime_adapter.py tests/test_cli_shadow.py
```

结果：通过；仅报告 Windows 工作区 LF/CRLF 提示。

---

## 9. 风险与遗留项

- implementation plan contract 不是 observability pipeline 实现；它只能作为下一轮拆分实现前的冻结计划。
- 未来仍需单独实现 signal collection、audit artifact persistence、alert threshold policy、rollback evidence store、redaction policy 与 rollout decision logging。
- production IO、calendar / corporate action、broker rule profile execution approval 仍需后续单独审批。
- `production_runtime_surfaces_closed` 与 default entrypoint cutover 必须继续 blocked。

---

## 10. 完成状态

已完成并准备提交。

- 新增 `ProductionRolloutObservabilityImplementationPlanContract` / `describe_production_rollout_observability_implementation_plan_contract()`。
- `ProductionRolloutObservabilityContract` 与 `ProductionRuntimeImplementationBoundaryContract` 已引用该 plan descriptor。
- gate assessment 已新增 `production_rollout_observability_implementation_plan_contract_frozen` readiness item，并在 rollout blocked evidence 中输出 implementation status / entrypoint / validation gates / required work items。
- `implementation_status = not_executed`、`implementation_entrypoint = not_implemented`、`callable_entrypoint = not_open`、`rollout_gate = not_ready` 保持不变。
- 下一步建议：停止继续追加 descriptor 链，或只做 scoped execution approval contract；仍不得打开 default entrypoint / production rollout。
