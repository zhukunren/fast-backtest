# Engine V2 production IO implementation execution approval grant evidence contract plan

**文档状态**: completed
**创建日期**: 2026-05-08
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production IO approval grant evidence contract descriptor / no evidence submitted / no execution approval granted

---

## 1. 背景

前序有限孵化已冻结 `ProductionExecutionApprovalGrantDiscussionContract`，并把第一项 grant 决策收敛到 production IO implementation execution approval。但直接从 grant discussion 跳到 approval grant 仍然过大：grant 之前还缺一个机器可读的 evidence pack descriptor，用于明确提交前必须具备哪些 artifact、acceptance gate 与 blocked action。

因此本轮只冻结 production IO approval grant evidence descriptor，不提交 evidence，不授予 approval，不执行 implementation plan，也不打开任何 callable entrypoint。

---

## 2. 目标

- 新增 `ProductionIOImplementationExecutionApprovalGrantEvidenceContract` 与 `describe_production_io_implementation_execution_approval_grant_evidence_contract()`。
- 将 `ProductionIOImplementationExecutionApprovalContract` 显式关联到 grant evidence contract。
- 将 production implementation boundary、gate assessment 与 shadow manifest readiness item 纳入该 descriptor。
- 将 runtime surface / grant discussion 的下一步从 approval grant 路径收窄为 evidence submission 序列；2026-05-09 后续孵化已进一步收窄为 `production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt`。
- 保持 `evidence_status = not_submitted`、`approval_status = not_approved`、`execution_status = not_started`、`implementation_status = not_executed`、`callable_entrypoint = not_open`。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/production_contracts.py`
- 修改 `src/engine_v2/adapters/gate_production_evidence.py`
- 修改 `src/engine_v2/adapters/runtime.py`
- 修改 `src/engine_v2/adapters/__init__.py`
- 修改 `tests/test_runtime_adapter.py`
- 修改 `tests/test_cli_shadow_manifest_contract.py`
- 更新 `README.md`
- 更新 `docs/README.md`
- 更新 `docs/ARCHIVE_INDEX.md`
- 更新 `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- 回写 `docs/ENGINE_V2_PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT_PLAN_2026-05-07.md`

---

## 4. 非目标 / 不做项

- 不提交 production IO approval grant evidence
- 不授予 production IO implementation execution approval
- 不执行 production IO implementation plan
- 不实现 production IO adapter
- 不绑定真实 production source / sink
- 不打开 default entrypoint cutover
- 不打开 rollout gate

---

## 5. 实施结果

- 新增 `ProductionIOImplementationExecutionApprovalGrantEvidenceContract`，冻结 required artifacts、source approval prerequisites、source evidence requirements、acceptance gates、blocked actions、non-goals 与 open items。
- `ProductionIOImplementationExecutionApprovalContract.to_manifest()` 现在包含 `grant_evidence_contract`。
- production implementation boundary 的 frozen child contracts 现在包含 `production_io_implementation_execution_approval_grant_evidence_contract`。
- gate assessment 新增 `production_io_implementation_execution_approval_grant_evidence_contract_frozen` readiness item。
- rollout closed evidence 现在暴露 IO grant evidence status、required artifacts、acceptance gates、blocked actions 与 next required decision。
- runtime surface / grant discussion next required decision 已在后续孵化中进一步收窄为 `production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt`。

---

## 6. 验证记录

已执行：

```powershell
python -B -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_v2_io_grant_evidence_runtime
```

结果：通过，`22 passed`。

```powershell
python -B -m pytest tests/test_cli_shadow_manifest_contract.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_v2_io_grant_evidence_manifest
```

结果：通过，`1 passed`。

---

## 7. 风险与遗留项

- grant evidence descriptor 不是 evidence submission；它只冻结提交要求。
- production IO approval 仍未授予，implementation plan 仍未执行。
- 后续 2026-05-08 已完成 submission artifact manifest descriptor 与 artifact manifest submission evidence descriptor，2026-05-09 已完成 artifact manifest submission evidence submission descriptor；submission evidence submission、submission evidence、manifest 与 evidence 仍未提交。
- 下一步若继续孵化，只能处理 artifact manifest submission evidence submission receipt descriptor，不应同时启动真实 provider binding、approval grant 或 default entrypoint cutover。

---

## 8. 完成状态

已完成。

- `ProductionIOImplementationExecutionApprovalGrantEvidenceContract` / `describe_production_io_implementation_execution_approval_grant_evidence_contract()` 已可读。
- `evidence_status = not_submitted`
- `approval_status = not_approved`
- `execution_status = not_started`
- `implementation_status = not_executed`
- `callable_entrypoint = not_open`
- `rollout_gate = not_ready`
