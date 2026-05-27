# Engine V2 production broker rule profile implementation execution approval contract plan

**文档状态**: completed
**创建日期**: 2026-05-02
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: limited incubation / production broker rule profile implementation execution approval contract descriptor / no execution approval granted

---

## 1. 背景

前序有限孵化已冻结 production IO 与 calendar / corporate action implementation execution approval descriptors：

- `ProductionIOImplementationExecutionApprovalContract` / `describe_production_io_implementation_execution_approval_contract()` 已可读。
- `ProductionCalendarCorporateActionImplementationExecutionApprovalContract` / `describe_production_calendar_corporate_action_implementation_execution_approval_contract()` 已可读。
- 这些 approval descriptor 仍全部是 descriptor-only：`approval_status = not_approved`，`execution_status = not_started`，`implementation_status = not_executed`。
- production runtime callable entrypoint、default entrypoint cutover 与主项目 consumer surface 仍关闭。

用户已采纳恢复有限孵化。本轮选择最小可控的一刀：冻结 broker rule profile implementation execution approval contract descriptor，用机器可读方式描述未来允许执行 broker rule profile implementation plan 前必须满足的批准前置条件、证据包、验证门、回滚守卫与禁止项。本轮仍不批准 execution，不绑定真实 broker rule provider，不打开 production runtime surface。

---

## 2. 目标

- 新增 `ProductionBrokerRuleProfileImplementationExecutionApprovalContract` 与 `describe_production_broker_rule_profile_implementation_execution_approval_contract()`。
- 明确 approval contract 仍为 descriptor-only：`approval_status = not_approved`、`execution_status = not_started`、`implementation_status = not_executed`。
- 将 `ProductionBrokerRuleProfileImplementationPlanContract` 关联到 execution approval contract。
- 将 `ProductionRuntimeImplementationBoundaryContract` 的 frozen child contracts 扩展到该 approval descriptor。
- 在 gate assessment 中新增 `production_broker_rule_profile_implementation_execution_approval_contract_frozen` readiness item 与 blocked surface evidence。
- 保持 broker rule profile provider / plan 不执行，production runtime callable entrypoint 不打开，`rollout_gate = not_ready`。

---

## 3. 本轮范围

- 修改 `src/engine_v2/adapters/production_contracts.py`。
- 修改 `src/engine_v2/adapters/runtime.py`。
- 修改 `src/engine_v2/adapters/__init__.py`。
- 修改 `src/engine_v2/adapters/gate_production_evidence.py`。
- 修改 `tests/test_runtime_adapter.py` 与必要的 gate manifest 断言。
- 更新 `README.md`、`docs/README.md`、`docs/ARCHIVE_INDEX.md` 与当前状态快照。

---

## 4. 非目标 / 不做项

- 不批准 execution，不执行 broker rule profile implementation plan。
- 不实现 broker rule profile provider，不绑定真实 fee / tax / margin / borrow / lot / tick / price-limit / account-constraint source。
- 不改变 `run_backtest_v2()`、`run_runtime_adapter()`、shadow CLI 或 artifact persistence 行为。
- 不新增 CLI / Web / AI / 主项目 consumer。
- 不打开 callable production runtime entrypoint、default entrypoint cutover 或 rollout gate。
- 不把 approval descriptor 当作执行批准；本轮只冻结批准合同的形状与必备证据。

---

## 5. 涉及文件

- `projects/engine_v2/src/engine_v2/adapters/production_contracts.py`
- `projects/engine_v2/src/engine_v2/adapters/runtime.py`
- `projects/engine_v2/src/engine_v2/adapters/__init__.py`
- `projects/engine_v2/src/engine_v2/adapters/gate_production_evidence.py`
- `projects/engine_v2/tests/test_runtime_adapter.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ARCHIVE_INDEX.md`
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-05-02.md`

---

## 6. 分步计划

1. 新增 broker rule profile execution approval 常量与 dataclass descriptor。
2. 更新 broker rule profile implementation plan descriptor 与 implementation boundary descriptor，引用 approval contract。
3. 将新 descriptor 导出到 adapters public API。
4. 更新 gate production evidence readiness items 与 blocked surface evidence。
5. 补充 runtime descriptor tests 与 gate manifest 断言。
6. 同步 README / docs 入口与当前状态快照。
7. 执行 focused 验证。

---

## 7. 实施进度

- [x] 用户同意开始有限孵化。
- [x] 新增 broker rule profile implementation execution approval descriptor。
- [x] 更新 gate production evidence 与测试断言。
- [x] 更新文档入口与当前状态。
- [x] 执行 focused 验证。

---

## 8. 验证记录

已执行：

```powershell
python -B -c "from pathlib import Path; files=['src/engine_v2/adapters/production_contracts.py','src/engine_v2/adapters/runtime.py','src/engine_v2/adapters/__init__.py','src/engine_v2/adapters/gate_production_evidence.py','tests/test_runtime_adapter.py','tests/test_cli_shadow.py']; [compile(Path(f).read_text(encoding='utf-8'), f, 'exec') for f in files]; print('syntax ok')"
```

结果：通过，输出 `syntax ok`。

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp .tmp_pytest_broker_approval_runtime
```

结果：`19 passed, 38 warnings in 3.89s`。

```powershell
python -B -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp .tmp_pytest_broker_approval_gate_elevated
```

结果：`1 passed, 2 warnings in 99.26s`。首次未提升权限运行同一测试时，业务断言未显示失败，但 pytest 在 session finish 清理 `.tmp_pytest_broker_approval_gate` 时触发 Windows `PermissionError: [WinError 5]`；提升权限重跑通过。

---

## 9. 风险与遗留项

- approval contract 不是 approval granted；它只能定义未来审批必须提交的证据。
- broker rule profile implementation plan 仍未执行，broker rule provider 仍未实现。
- rollout observability execution approval 仍需后续单独冻结。
- `production_runtime_surfaces_closed` 与 default entrypoint cutover 必须继续 blocked。

---

## 10. 完成状态

已完成。

- 新增 `ProductionBrokerRuleProfileImplementationExecutionApprovalContract` / `describe_production_broker_rule_profile_implementation_execution_approval_contract()`。
- `ProductionBrokerRuleProfileImplementationPlanContract` 与 `ProductionRuntimeImplementationBoundaryContract` 已引用该 approval descriptor。
- gate assessment 已新增 `production_broker_rule_profile_implementation_execution_approval_contract_frozen` readiness item，并在 rollout blocked evidence 中输出 approval status / execution status / validation gates / evidence requirements。
- `approval_status = not_approved`、`execution_status = not_started`、`implementation_status = not_executed`、`callable_entrypoint = not_open`、`rollout_gate = not_ready` 保持不变。
- 下一步建议：如继续孵化，只能按同样边界冻结 rollout observability implementation execution approval contract；仍不得打开 default entrypoint / production rollout。
