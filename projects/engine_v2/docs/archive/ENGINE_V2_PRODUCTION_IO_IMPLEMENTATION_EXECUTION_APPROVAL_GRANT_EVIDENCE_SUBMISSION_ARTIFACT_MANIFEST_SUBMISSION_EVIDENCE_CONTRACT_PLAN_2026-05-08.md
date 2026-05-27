# Engine V2 production IO implementation execution approval grant evidence submission artifact manifest submission evidence contract plan

**文档状态**: completed
**创建日期**: 2026-05-08
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production IO grant evidence artifact manifest submission evidence descriptor / no manifest submitted / no evidence submitted / no approval granted

---

## 1. 背景

前一轮已冻结 `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract`，明确 production IO approval grant evidence 提交前的 artifact manifest 清单、字段、hash、schema reference、redaction attestation 与 rollback reference 要求。

但 artifact manifest 仍不能直接从 `not_submitted` 跳到 submitted；提交动作本身还需要一个机器可读的 submission evidence descriptor，用来冻结提交前必须具备的 schema validation report、hash integrity report、storage scope attestation、redaction review 与 rollback reference reachability。

因此本轮只冻结 artifact manifest submission evidence descriptor，不提交 submission evidence，不提交 artifact manifest，不提交 grant evidence，不授予 approval，不执行 implementation plan，也不打开 production runtime / default entrypoint。

---

## 2. 目标

- 新增 `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract` 与 `describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract()`。
- 将 production runtime surface、IO approval、grant evidence、artifact manifest 与 grant discussion 的下一步推进为 `production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission`；2026-05-09 后续孵化已进一步收窄为 `production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt`。
- 将 production rollout readiness 与 runtime closed evidence 暴露 submission evidence 的 status、required artifacts、acceptance checks、blocked actions 与 next required decision。
- 保持 `submission_evidence_status = not_submitted`、`manifest_status = not_submitted`、`evidence_status = not_submitted`、`approval_status = not_approved`、`execution_status = not_started`、`implementation_status = not_executed`、`callable_entrypoint = not_open`。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/production_contracts.py`
- 修改 `src/engine_v2/adapters/gate_production_evidence.py`
- 修改 `src/engine_v2/adapters/runtime.py`
- 修改 `src/engine_v2/adapters/__init__.py`
- 修改 `tests/test_gate_production_evidence.py`
- 修改 `tests/test_runtime_adapter.py`
- 修改 `tests/test_cli_shadow_manifest_contract.py`
- 更新 `README.md`
- 更新 `docs/README.md`
- 更新 `docs/ARCHIVE_INDEX.md`
- 更新 `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 4. 非目标 / 不做项

- 不提交 artifact manifest submission evidence
- 不提交 production IO grant evidence submission artifact manifest
- 不提交 production IO approval grant evidence
- 不授予 production IO implementation execution approval
- 不执行 production IO implementation plan
- 不实现 production IO adapter
- 不绑定真实 production source / sink
- 不打开 default entrypoint cutover
- 不打开 rollout gate

---

## 5. 实施结果

- 新增 artifact manifest submission evidence descriptor，冻结 required artifacts、acceptance checks、blocked actions、non-goals 与 open items。
- artifact manifest descriptor 现在显式关联 submission evidence contract。
- production implementation boundary frozen child contracts 现在包含 submission evidence contract。
- gate evidence 新增 `production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract_frozen` readiness item。
- runtime closed evidence 现在输出 submission evidence status、required artifacts、acceptance checks、blocked actions 与 next required decision。
- `tests/test_gate_production_evidence.py` 继续承接 production gate 细节直测；full-suite manifest 测试保留集成对齐。

---

## 6. 验证记录

已执行：

```powershell
python -B -m pytest tests/test_gate_production_evidence.py tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_submission_evidence_focused2
```

结果：通过，`27 passed`。

```powershell
python -B -m pytest tests/test_cli_shadow_manifest_contract.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_submission_evidence_manifest
```

结果：通过，`1 passed`。

```powershell
$env:PYTHONPYCACHEPREFIX=(Resolve-Path '.').Path + '\.tmp_pyc_submission_evidence'; python -m py_compile src/engine_v2/adapters/production_contracts.py src/engine_v2/adapters/gate_production_evidence.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py tests/test_runtime_adapter.py tests/test_gate_production_evidence.py tests/test_cli_shadow_manifest_contract.py
```

结果：通过。

---

## 7. 风险与遗留项

- submission evidence descriptor 不是 submission evidence submission；状态仍 `not_submitted`。
- artifact manifest 仍未提交，grant evidence 仍未提交，production IO approval 仍未授予，implementation plan 仍未执行。
- 后续 2026-05-09 已完成 artifact manifest submission evidence submission descriptor；submission evidence submission、submission evidence、manifest 与 evidence 仍未提交。
- 下一步若继续孵化，只能处理 artifact manifest submission evidence submission receipt descriptor，不应同时启动真实 provider binding、approval grant、default entrypoint cutover 或 rollout gate。

---

## 8. 完成状态

已完成。

- `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract` / `describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract()` 已可读。
- `submission_evidence_status = not_submitted`
- `manifest_status = not_submitted`
- `evidence_status = not_submitted`
- `approval_status = not_approved`
- `execution_status = not_started`
- `implementation_status = not_executed`
- `callable_entrypoint = not_open`
- `rollout_gate = not_ready`
