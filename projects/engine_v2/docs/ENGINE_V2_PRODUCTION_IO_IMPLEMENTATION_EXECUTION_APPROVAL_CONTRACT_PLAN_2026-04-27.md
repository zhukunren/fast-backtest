# Engine V2 production IO implementation execution approval contract plan

**文档状态**: completed
**创建日期**: 2026-04-27
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production IO implementation execution approval contract descriptor / no execution approval granted

---

## 1. 背景

上一轮 `ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-27.md` 已冻结 rollout observability implementation plan descriptor：

- `ProductionRolloutObservabilityImplementationPlanContract` / `describe_production_rollout_observability_implementation_plan_contract()` 已可读。
- observability implementation plan 仍是 descriptor-only，`implementation_status = not_executed`，`implementation_entrypoint = not_implemented`，`callable_entrypoint = not_open`。
- `rollout_gate = not_ready`，default entrypoint cutover 仍关闭。

当前状态快照已明确：若继续孵化，只能围绕 production IO / calendar / broker / observability implementation execution approval 继续拆 contract；不得打开 default entrypoint 或 production rollout。本轮选择最小可控的一刀：冻结 production IO implementation execution approval contract descriptor，用机器可读方式描述未来允许执行 production IO implementation plan 前必须满足的批准前置条件、证据包、验证门、回滚守卫与禁止项。

---

## 2. 目标

- 新增 `ProductionIOImplementationExecutionApprovalContract` 与 `describe_production_io_implementation_execution_approval_contract()`。
- 明确 approval contract 仍为 descriptor-only：`approval_status = not_approved`、`execution_status = not_started`、`implementation_status = not_executed`。
- 将 `ProductionIOImplementationPlanContract` 关联到 execution approval contract。
- 将 `ProductionRuntimeImplementationBoundaryContract` 的 frozen child contracts 扩展到该 approval descriptor。
- 在 gate assessment 中新增 `production_io_implementation_execution_approval_contract_frozen` readiness item 与 blocked surface evidence。
- 保持 production IO adapter / plan 不执行，production runtime callable entrypoint 不打开，`rollout_gate = not_ready`。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/runtime.py`。
- 修改 `src/engine_v2/adapters/__init__.py`。
- 修改 `src/engine_v2/adapters/gate_assessment.py`。
- 修改 `tests/test_runtime_adapter.py` 与必要的 gate manifest 断言。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不批准 execution，不执行 production IO implementation plan。
- 不实现 production IO adapter，不绑定真实 production source / sink / DB。
- 不改变 `run_backtest_v2()`、`run_runtime_adapter()`、shadow CLI 或 artifact persistence 行为。
- 不新增 CLI / Web / AI / 主项目 consumer。
- 不打开 callable production runtime entrypoint、default entrypoint cutover 或 rollout gate。
- 不把 approval descriptor 当作执行批准；本轮只冻结批准合同的形状与必备证据。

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
- `projects/engine_v2/docs/ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-04-27.md`

---

## 6. 分步计划

1. 新增 production IO execution approval 常量与 dataclass descriptor。
2. 更新 production IO implementation plan descriptor 与 implementation boundary descriptor，引用 approval contract。
3. 将新 descriptor 导出到 adapters public API。
4. 更新 gate assessment readiness items 与 blocked surface evidence。
5. 补充 runtime descriptor tests 与 gate manifest 断言。
6. 同步 README / docs 入口与当前状态快照。
7. 执行 focused 验证并提交。

---

## 7. 实施进度

- [x] 确认上一轮已提交，`projects/engine_v2` 当前 tracked 状态干净。
- [x] 用户同意继续孵化 V2。
- [x] 新增 production IO implementation execution approval descriptor。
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
python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_io_implementation_execution_approval_contract_runtime
```

结果：`16 passed, 32 warnings in 1.54s`。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_production_io_implementation_execution_approval_contract_gate
```

结果：`1 passed, 2 warnings in 122.03s`。

```powershell
python -m pytest tests/test_contracts.py tests/test_runner_pipeline.py -q -p no:cacheprovider --basetemp .tmp_pytest_production_io_implementation_execution_approval_contract_core
```

结果：`18 passed, 36 warnings in 0.52s`。

```powershell
git diff --check -- README.md docs/README.md docs/ARCHIVE_INDEX.md docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md docs/ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-04-27.md src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py src/engine_v2/adapters/gate_assessment.py tests/test_runtime_adapter.py tests/test_cli_shadow.py
```

结果：通过；仅报告 Windows 工作区 LF/CRLF 提示。

---

## 9. 风险与遗留项

- approval contract 不是 approval granted；它只能定义未来审批必须提交的证据。
- production IO implementation plan 仍未执行，production IO adapter 仍未实现。
- calendar / corporate action、broker rule profile、rollout observability 的 execution approval 仍需后续单独冻结。
- `production_runtime_surfaces_closed` 与 default entrypoint cutover 必须继续 blocked。

---

## 10. 完成状态

已完成并准备提交。

- 新增 `ProductionIOImplementationExecutionApprovalContract` / `describe_production_io_implementation_execution_approval_contract()`。
- `ProductionIOImplementationPlanContract` 与 `ProductionRuntimeImplementationBoundaryContract` 已引用该 approval descriptor。
- gate assessment 已新增 `production_io_implementation_execution_approval_contract_frozen` readiness item，并在 rollout blocked evidence 中输出 approval status / execution status / validation gates / evidence requirements。
- `approval_status = not_approved`、`execution_status = not_started`、`implementation_status = not_executed`、`callable_entrypoint = not_open`、`rollout_gate = not_ready` 保持不变。
- 下一步建议：如继续孵化，只能按同样边界冻结 calendar / corporate action、broker rule profile 或 rollout observability 的 execution approval contract；仍不得打开 default entrypoint / production rollout。
