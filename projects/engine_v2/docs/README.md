# Engine V2 Docs

本目录存放 V2 独立子项目的当前状态、推进规则、计划文档与历史审计记录。

## 当前入口

1. `ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - 当前 V2 gate、允许 / 禁止 surface、技术债判断。
2. `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - V2 后续主线必须遵守的推进规则。
3. `ENGINE_V2_EXECUTION_FILL_REJECTION_SPLIT_PLAN_2026-05-01.md` - 最新已完成清债主线：无行为变更拆分 zero / partial fill rejection builders；`execution/fill_rejections.py` 承接 shared next-bar rejection metadata 与 long-only / long-short rejection mixin。
4. `ENGINE_V2_EXECUTION_LONG_SHORT_MAINTENANCE_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` - 已完成清债主线：无行为变更拆分 long-short maintenance closeout helpers；`execution/long_short_maintenance_closeout.py` 承接 forced maintenance closeout、maintenance quantity search 与 maintenance state helper mixin。
5. `ENGINE_V2_EXECUTION_LONG_SHORT_BORROW_LOCATE_SPLIT_PLAN_2026-04-28.md` - 已完成清债主线：无行为变更拆分 long-short borrow / locate helpers；`execution/long_short_borrow_locate.py` 承接 fill state、locate recall closeout、borrow capacity 与 borrow fee helper mixin。
6. `ENGINE_V2_EXECUTION_CASH_MARGIN_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` - 已完成清债主线：无行为变更拆分 cash / margin closeout helpers；`execution/cash_margin_closeout.py` 承接 long-only cash settlement、maintenance check 与 forced closeout helper mixin。
7. `ENGINE_V2_EXECUTION_ORDERBOOK_LIQUIDITY_SPLIT_PLAN_2026-04-28.md` - 已完成清债主线：无行为变更拆分 orderbook / liquidity helpers；`execution/orderbook_liquidity.py` 承接 depth pricing 与 liquidity helper mixin。
8. `ENGINE_V2_EXECUTION_CONTROL_ORDER_SPLIT_PLAN_2026-04-28.md` - 已完成清债主线：无行为变更拆分 pending-GTC control-order helpers；`execution/order_control.py` 承接 shared mixin 与 control action dataclasses。
9. `ENGINE_V2_SHADOW_CASE_FAMILY_SPLIT_PLAN_2026-04-27.md` - 已完成清债主线：无行为变更按 family 拆分 shadow case factories；`shadow_case_registry.py` 只保留 registry / compatibility entrypoint。
10. `ENGINE_V2_GATE_PRODUCTION_EVIDENCE_SPLIT_PLAN_2026-04-27.md` - 已完成清债主线：无行为变更拆分 gate production evidence；`gate_assessment.py` 只保留 gate 主流程，production rollout evidence 迁入 `gate_production_evidence.py`。
11. `ENGINE_V2_RUNTIME_PRODUCTION_DESCRIPTOR_SPLIT_PLAN_2026-04-27.md` - 已完成清债主线：无行为变更拆分 runtime production descriptor；`runtime.py` 保留薄 runtime adapter 入口与兼容 re-export。
12. `ENGINE_V2_PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-04-27.md` - 已完成有限孵化主线：production calendar / corporate action implementation execution approval descriptor；approval 仍 `not_approved`。
13. `ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-04-27.md` - 已完成有限孵化主线：production IO implementation execution approval descriptor；approval 仍 `not_approved`。
14. `ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-27.md` - 已完成有限孵化主线：production rollout observability implementation plan descriptor；execution 仍 `not_executed`。
15. `ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md` - 已完成有限孵化主线：production broker rule profile implementation plan descriptor；execution 仍 `not_executed`。
16. `ENGINE_V2_PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md` - 已完成有限孵化主线：production calendar / corporate action implementation plan descriptor；execution 仍 `not_executed`。
17. `ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md` - 已完成有限孵化主线：production IO implementation plan descriptor；execution 仍 `not_executed`。
18. `ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT_PLAN_2026-04-26.md` - 已完成有限孵化主线：production rollout observability descriptor；pipeline 仍未实现。
19. `ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_CONTRACT_PLAN_2026-04-26.md` - 已完成有限孵化主线：production broker rule profile descriptor；provider binding 仍未实现。
20. `ENGINE_V2_PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT_PLAN_2026-04-26.md` - 已完成有限孵化主线：production calendar / corporate action adapter descriptor；provider binding 仍未实现。
21. `ENGINE_V2_PRODUCTION_IO_ADAPTER_CONTRACT_PLAN_2026-04-26.md` - 已完成有限孵化主线：production IO adapter descriptor；production IO 仍未实现。
22. `ENGINE_V2_PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_PLAN_2026-04-26.md` - 已完成有限孵化主线：production runtime implementation boundary 与 consumer ownership descriptor；rollout 仍关闭。
23. `ENGINE_V2_PRODUCTION_RUNTIME_SURFACE_CONTRACT_PLAN_2026-04-26.md` - 已完成有限孵化主线：production runtime surface contract descriptor；rollout 仍关闭。
24. `ENGINE_V2_INTERNAL_RUNTIME_SURFACE_CONTRACT_PLAN_2026-04-26.md` - 已完成有限孵化主线：内部 runtime surface contract descriptor 与 rollout guardrail。
25. `ENGINE_V2_SHADOW_BRIDGE_DIFF_SPLIT_PLAN_2026-04-26.md` - 已完成 debt-stop 主线：无行为变更拆分 V1 bridge / diff builder。
26. `ENGINE_V2_SHADOW_RUNNER_ARTIFACT_SPLIT_PLAN_2026-04-26.md` - 已完成 debt-stop 主线：无行为变更拆分 shadow runner / artifact surface。
27. `ENGINE_V2_SHADOW_REGISTRY_SPLIT_PLAN_2026-04-26.md` - 已完成 debt-stop 主线：无行为变更拆分 shadow case registry。
28. `ENGINE_V2_SHADOW_CONTRACT_SPLIT_PLAN_2026-04-26.md` - 已完成 debt-stop 主线：无行为变更拆分 shadow contract / selector。
29. `ENGINE_V2_CLI_ADAPTER_SPLIT_PLAN_2026-04-26.md` - 已完成 debt-stop 主线：无行为变更拆分 CLI gate assessment。
30. `ENGINE_V2_STATUS_CLEANUP_TECH_DEBT_PLAN_2026-04-25.md` - 已完成维护主线：状态整理、临时产物清理、文档入口压缩。
31. `ENGINE_V2_ADAPTER_GATE_LEDGER_CASH_ACCEPTANCE_PLAN_2026-04-25.md` - 已完成 gate 主线：`adapter_gate = ready`，保留 `ledger.cash` caveat。
32. `ENGINE_V2_NON_FIXED_RUNTIME_ADAPTER_CONTRACT_PLAN_2026-04-25.md` - 已完成 runtime adapter contract 主线。
33. `ARCHIVE_INDEX.md` - 历史计划 / 审计文档索引。

## 当前 Gate 快照

- `stage = adapter_gate_ready_rollout_gate_closed`
- `replace_gate = ready`
- `adapter_gate = ready`
- `adapter_gate_policy = ready_with_ledger_cash_caveat`
- `rollout_gate = not_ready`
- `global_expected_parity_contract = not_frozen`

V2 当前只能作为 repo-local diagnostics 与 V2 内部 adapter-facing contract 使用；production runtime callable entrypoint、default entrypoint cutover、主项目 CLI / web / AI 消费面仍关闭。当前已回到清债优先：production descriptor 已从 `runtime.py` 拆到 `production_contracts.py`，production gate evidence 已从 `gate_assessment.py` 拆到 `gate_production_evidence.py`，shadow case factories 已从 `shadow_case_registry.py` 拆到 `shadow_cases/` family modules，pending-GTC control-order helpers 已从 `simulator.py` 拆到 `execution/order_control.py`，orderbook / liquidity helpers 已从 `simulator.py` 拆到 `execution/orderbook_liquidity.py`，long-only cash / margin closeout helpers 已从 `simulator.py` 拆到 `execution/cash_margin_closeout.py`，long-short borrow / locate helpers 已从 `long_short_simulator.py` 拆到 `execution/long_short_borrow_locate.py`，long-short maintenance closeout helpers 已从 `long_short_simulator.py` 拆到 `execution/long_short_maintenance_closeout.py`，zero / partial fill rejection builders 已从两个 simulator 主文件拆到 `execution/fill_rejections.py`。此前有限孵化新增的 `RuntimeSurfaceContract` / `describe_runtime_surface_contract()`、`ProductionRuntimeSurfaceContract` / `describe_production_runtime_surface_contract()`、`ProductionRuntimeImplementationBoundaryContract` / `describe_production_runtime_implementation_boundary_contract()`、`ProductionRuntimeConsumerOwnershipContract` / `describe_production_runtime_consumer_ownership_contract()`、`ProductionIOAdapterContract` / `describe_production_io_adapter_contract()`、`ProductionIOImplementationPlanContract` / `describe_production_io_implementation_plan_contract()`、`ProductionIOImplementationExecutionApprovalContract` / `describe_production_io_implementation_execution_approval_contract()`、`ProductionCalendarCorporateActionAdapterContract` / `describe_production_calendar_corporate_action_adapter_contract()`、`ProductionCalendarCorporateActionImplementationPlanContract` / `describe_production_calendar_corporate_action_implementation_plan_contract()`、`ProductionCalendarCorporateActionImplementationExecutionApprovalContract` / `describe_production_calendar_corporate_action_implementation_execution_approval_contract()`、`ProductionBrokerRuleProfileContract` / `describe_production_broker_rule_profile_contract()`、`ProductionBrokerRuleProfileImplementationPlanContract` / `describe_production_broker_rule_profile_implementation_plan_contract()`、`ProductionRolloutObservabilityContract` / `describe_production_rollout_observability_contract()` 与 `ProductionRolloutObservabilityImplementationPlanContract` / `describe_production_rollout_observability_implementation_plan_contract()` 仍只是 descriptor；`callable_entrypoint = not_open`、production IO 与 calendar / corporate action execution approval 仍 `not_approved`、IO、calendar / corporate action、broker rule profile 与 rollout observability implementation plan 仍 `not_executed`、provider / adapter / pipeline entrypoint 仍 `not_implemented`，显式 production/default/Web/AI/main-project surface tag 仍被拒绝。

## 历史文档清理规则

- 旧的 `ENGINE_V2_*_PLAN_*.md` 文件保留为审计链路，不再作为当前事实入口。
- 当前事实优先读 `ENGINE_V2_CURRENT_STATUS_2026-04-25.md`、manifest contract 与测试断言。
- 如需物理移动或删除历史文档，必须先更新交叉引用和 `ARCHIVE_INDEX.md`，再跑文档 / shadow 回归。

## 快速验证

从 `projects/engine_v2/` 执行：

```powershell
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py src/engine_v2/adapters/gate_production_evidence.py src/engine_v2/adapters/shadow_contracts.py src/engine_v2/adapters/shadow_case_registry.py src/engine_v2/adapters/shadow_cases/__init__.py src/engine_v2/adapters/shadow_cases/builders.py src/engine_v2/adapters/shadow_cases/basic.py src/engine_v2/adapters/shadow_cases/control.py src/engine_v2/adapters/shadow_cases/cash.py src/engine_v2/adapters/shadow_cases/microstructure.py src/engine_v2/adapters/shadow_cases/trade_function.py src/engine_v2/adapters/shadow_runner.py src/engine_v2/adapters/shadow_v1_bridge.py src/engine_v2/adapters/shadow_diff.py src/engine_v2/adapters/shadow_utils.py src/engine_v2/adapters/shadow.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/runtime_surfaces.py src/engine_v2/adapters/production_contracts.py src/engine_v2/execution/fill_rejections.py src/engine_v2/execution/long_short_maintenance_closeout.py src/engine_v2/execution/long_short_borrow_locate.py src/engine_v2/execution/cash_margin_closeout.py src/engine_v2/execution/orderbook_liquidity.py src/engine_v2/execution/order_control.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_cli_shadow.py tests/test_runtime_adapter.py tests/test_execution_policy.py
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q
python -m pytest tests -q
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow_smoke
```
