# Engine V2 production IO implementation execution approval grant evidence submission artifact manifest contract plan

**文档状态**: completed
**创建日期**: 2026-05-08
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production IO grant evidence submission artifact manifest descriptor / no evidence submitted / no approval granted

---

## 1. 背景

前一轮已冻结 `ProductionIOImplementationExecutionApprovalGrantEvidenceContract`，明确第一项 production IO approval grant 前需要哪些 evidence pack。但 evidence pack 不能直接从 `not_submitted` 跳到 submitted；还缺一个机器可读的 artifact manifest descriptor，用来约束提交前的 artifact index、hash、schema contract reference、redaction attestation 与 rollback reference。

因此本轮只冻结 submission artifact manifest descriptor，不提交 manifest，不提交 evidence，不授予 approval，不执行 implementation plan，也不打开 production runtime / default entrypoint。

---

## 2. 目标

- 新增 `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract` 与 `describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract()`。
- 将 production runtime surface、IO approval、grant evidence 与 grant discussion 的下一步推进为 artifact manifest submission 序列；2026-05-09 后续孵化已进一步收窄为 `production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt`。
- 将 production rollout readiness 与 runtime closed evidence 暴露 submission artifact manifest 的 status、sections、artifact fields、acceptance checks 与 blocked actions。
- 新增轻量 production gate 直测，减少 future descriptor 孵化对 full-suite manifest 测试的依赖。
- 保持 `manifest_status = not_submitted`、`evidence_status = not_submitted`、`approval_status = not_approved`、`execution_status = not_started`、`implementation_status = not_executed`、`callable_entrypoint = not_open`。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/production_contracts.py`
- 修改 `src/engine_v2/adapters/gate_production_evidence.py`
- 修改 `src/engine_v2/adapters/runtime.py`
- 修改 `src/engine_v2/adapters/__init__.py`
- 新增 `tests/test_gate_production_evidence.py`
- 修改 `tests/test_runtime_adapter.py`
- 修改 `tests/test_cli_shadow_manifest_contract.py`
- 更新 `README.md`
- 更新 `docs/README.md`
- 更新 `docs/ARCHIVE_INDEX.md`
- 更新 `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`

---

## 4. 非目标 / 不做项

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

- 新增 submission artifact manifest descriptor，冻结 required artifacts、manifest sections、artifact fields、acceptance checks、blocked actions、non-goals 与 open items。
- gate evidence 新增 `production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract_frozen` readiness item。
- runtime closed evidence 现在输出 submission artifact manifest status、sections、artifact fields、acceptance checks、blocked actions 与 next required decision。
- 新增 `tests/test_gate_production_evidence.py`，直接覆盖 `build_production_gate_contracts()`、`build_production_rollout_readiness_items()`、`build_adapter_boundary_*_evidence()` 与 `build_production_runtime_surfaces_closed_evidence()`。
- full-suite manifest 测试保留集成抽样；production gate 细节真相转移到轻量 direct tests。

---

## 6. 验证记录

已执行：

```powershell
python -B -m pytest tests/test_gate_production_evidence.py -q -p no:cacheprovider --basetemp .tmp_pytest_gate_production_evidence
```

结果：通过，`3 passed`。

```powershell
python -B -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_runtime_adapter_submission_manifest
```

结果：通过，`23 passed`。

```powershell
$env:PYTHONPYCACHEPREFIX=(Resolve-Path '.').Path + '\.tmp_pyc_submission_manifest'; python -m py_compile src/engine_v2/adapters/production_contracts.py src/engine_v2/adapters/gate_production_evidence.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py tests/test_gate_production_evidence.py tests/test_runtime_adapter.py tests/test_cli_shadow_manifest_contract.py
```

结果：通过。

---

## 7. 风险与遗留项

- submission artifact manifest descriptor 不是 manifest submission；状态仍 `not_submitted`。
- evidence pack 仍未提交，production IO approval 仍未授予，implementation plan 仍未执行。
- 后续 2026-05-08 已完成 artifact manifest submission evidence descriptor，2026-05-09 已完成 artifact manifest submission evidence submission descriptor；submission evidence submission、submission evidence、manifest 与 evidence 仍未提交。
- 下一步若继续孵化，只能处理 artifact manifest submission evidence submission receipt descriptor，不应同时启动真实 provider binding、approval grant、default entrypoint cutover 或 rollout gate。

---

## 8. 完成状态

已完成。

- `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract` / `describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract()` 已可读。
- `manifest_status = not_submitted`
- `evidence_status = not_submitted`
- `approval_status = not_approved`
- `execution_status = not_started`
- `implementation_status = not_executed`
- `callable_entrypoint = not_open`
- `rollout_gate = not_ready`
