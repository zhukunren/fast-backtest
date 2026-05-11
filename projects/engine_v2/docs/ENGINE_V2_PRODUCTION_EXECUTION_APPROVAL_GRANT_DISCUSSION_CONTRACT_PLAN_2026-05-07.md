# Engine V2 production execution approval grant discussion contract plan

**文档状态**: completed
**创建日期**: 2026-05-07
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production execution approval grant discussion contract descriptor / no execution approval granted

---

## 1. 背景

前序有限孵化已经冻结了四类 implementation execution approval descriptor：

- production IO
- calendar / corporate action
- broker rule profile
- rollout observability

截至当前，这四类 approval contract 都已可读，但仓库状态文档同时明确指出：如果要继续孵化，下一步必须先进入明确的 approval grant 讨论，且不得顺手打开 default entrypoint cutover 或 rollout gate。

现状问题不是“缺少某一个 approval descriptor”，而是“缺少一个机器可读的 grant discussion surface”，用于明确：

- 哪四个 approval contract 进入 grant 讨论
- 讨论必须先满足哪些前置条件
- 讨论的顺序和议程是什么
- 本轮仍然禁止做哪些动作

因此本轮继续采用 descriptor-only 的方式，冻结一个 execution approval grant discussion contract，而不是直接授予任何 execution approval。

---

## 2. 目标

- 新增 `ProductionExecutionApprovalGrantDiscussionContract` 与 `describe_production_execution_approval_grant_discussion_contract()`。
- 明确该 contract 只表示“grant discussion 已结构化”，不表示任何 execution approval 已授予。
- 把 production runtime surface 与 implementation boundary 都连接到这个新的 discussion contract。
- 在 gate assessment / shadow manifest 中新增对应 readiness item 与 blocked evidence。
- 将 runtime surface 的 `next_required_decision` 从笼统的 rollout approval，收敛到 production IO approval grant 序列。2026-05-09 后续孵化已进一步收窄为：
  `production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt`。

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
- 新增本计划文档

---

## 4. 非目标 / 不做项

- 不授予 production IO execution approval
- 不授予 calendar / corporate action execution approval
- 不授予 broker rule profile execution approval
- 不授予 rollout observability execution approval
- 不执行任何 implementation plan
- 不绑定真实 production source / provider / monitoring / rollback 系统
- 不打开 default entrypoint cutover
- 不打开 rollout gate

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/production_contracts.py`
- `projects/engine_v2/src/engine_v2/adapters/gate_production_evidence.py`
- `projects/engine_v2/src/engine_v2/adapters/runtime.py`
- `projects/engine_v2/src/engine_v2/adapters/__init__.py`
- `projects/engine_v2/tests/test_runtime_adapter.py`
- `projects/engine_v2/tests/test_cli_shadow_manifest_contract.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT_PLAN_2026-05-07.md`

---

## 6. 分步计划

1. 在 `production_contracts.py` 中新增 grant discussion descriptor 常量与 dataclass。
2. 将 runtime surface / implementation boundary manifest 关联到新 contract。
3. 将新 descriptor 导出到 runtime re-export 与 adapters public API。
4. 在 gate production evidence 中新增 readiness item 与 blocked rollout evidence。
5. 更新 runtime adapter tests 与 shadow manifest contract tests。
6. 回写 README / docs index / 当前状态快照。
7. 执行 focused 验证。

---

## 7. 实施进度

- [x] 新增 execution approval grant discussion descriptor
- [x] 更新 runtime / gate evidence surface
- [x] 更新测试断言
- [x] 更新文档入口与当前状态
- [x] 执行 focused 验证

---

## 8. 验证记录

已执行：

```powershell
python -B -m pytest projects/engine_v2/tests/test_runtime_adapter.py -q
```

结果：通过。

```powershell
python -B -m pytest projects/engine_v2/tests/test_cli_shadow_manifest_contract.py::test_shadow_suite_manifest_summarizes_coverage_contract -q
```

结果：通过。

---

## 9. 风险与遗留项

- grant discussion contract 不是 grant；它只冻结“如何讨论 grant”。
- runtime surface 的下一步现在更明确，但 rollout gate 并未因此接近“自动打开”。
- 如果后续真的推进 approval grant，仍需逐项单独处理 evidence、validation gates 与 rollback guardrails。

---

## 10. 完成状态

已完成。

- 新增 `ProductionExecutionApprovalGrantDiscussionContract` / `describe_production_execution_approval_grant_discussion_contract()`
- gate assessment 已新增 `production_execution_approval_grant_discussion_contract_frozen`
- runtime surface / implementation boundary 已显式引用该 grant discussion contract
- `next_required_decision` 已在 2026-05-09 后续孵化中从第一步 grant 决策进一步收窄到 artifact manifest submission evidence submission receipt：`production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_receipt`
- 仍保持：
  - `approval_status = not_approved`
  - `execution_status = not_started`
  - `implementation_status = not_executed`
  - `callable_entrypoint = not_open`
  - `rollout_gate = not_ready`

下一步建议：如果继续孵化，只推进第一项 approval grant artifact manifest submission evidence submission receipt descriptor，不要同时启动真实 implementation、approval grant 或 default entrypoint cutover。
