# Engine V2 Standalone Project

`projects/engine_v2/` is an intentionally independent subproject that hosts the future V2 backtest kernel.

## Architecture

V2 采用 **Policy-based DDD (Domain-Driven Design)** 架构，而非插件化架构。详见：

- **`docs/ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md`** - 架构总览、分层设计、与V1对比、为何不采用插件化

## Current Status

Current source of truth:

- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - current gate, allowed surfaces, blocked rollout surfaces, and debt-stop judgment.
- `docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - required workflow for every V2 mainline.
- `docs/ENGINE_V2_TEST_ORDERBOOK_CASE_SPLIT_PLAN_2026-05-05.md` - latest completed debt-stop round: orderbook / liquidity / limit-marketability case assertions now live in `tests/test_cli_shadow_orderbook_cases.py`.
- `docs/ENGINE_V2_TEST_CASH_CASE_SPLIT_PLAN_2026-05-04.md` - previous completed debt-stop round: cash / proceeds / settlement case assertions now live in `tests/test_cli_shadow_cash_cases.py`.
- `docs/ENGINE_V2_TEST_CONTROL_CASE_SPLIT_PLAN_2026-05-04.md` - previous completed debt-stop round: GTC control-order case assertions now live in `tests/test_cli_shadow_control_cases.py`.
- `docs/ENGINE_V2_TEST_SELECTOR_CONTRACT_SPLIT_PLAN_2026-05-04.md` - previous completed debt-stop round: CLI selector contract assertions now live in `tests/test_cli_shadow_selectors.py`.
- `docs/ENGINE_V2_TEST_MANIFEST_CONTRACT_SPLIT_PLAN_2026-05-04.md` - previous completed debt-stop round: full-suite manifest contract assertions now live in `tests/test_cli_shadow_manifest_contract.py`.
- `docs/ENGINE_V2_EXECUTION_CONTROL_EVENT_METADATA_SPLIT_PLAN_2026-05-03.md` - latest completed debt-stop round: no-behavior control event metadata split; priority metadata, control terminal rejection, and replace/cancel ack event builders now live in `execution/order_control.py`.
- `docs/ENGINE_V2_EXECUTION_TERMINAL_REJECTION_ORCHESTRATION_SPLIT_PLAN_2026-05-03.md` - previous completed debt-stop round: no-behavior terminal rejection orchestration split; shared next-bar preflight, FOK/zero-fill, and residual terminal rejection orchestration now live in `execution/terminal_rejections.py`.
- `docs/ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_SUBMISSION_CONTRACT_PLAN_2026-05-09.md` - latest completed limited incubation round: descriptor-only production IO grant evidence artifact manifest submission evidence submission; submission evidence submission, submission evidence, manifest, and evidence are frozen but not submitted, no approval is granted, and rollout remains closed.
- `docs/ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_SUBMISSION_EVIDENCE_CONTRACT_PLAN_2026-05-08.md` - previous completed limited incubation round: descriptor-only production IO grant evidence artifact manifest submission evidence; submission evidence, manifest, and evidence are frozen but not submitted, no approval is granted, and rollout remains closed.
- `docs/ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_SUBMISSION_ARTIFACT_MANIFEST_CONTRACT_PLAN_2026-05-08.md` - previous completed limited incubation round: descriptor-only production IO grant evidence submission artifact manifest; manifest and evidence are frozen but not submitted, no approval is granted, and rollout remains closed.
- `docs/ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_GRANT_EVIDENCE_CONTRACT_PLAN_2026-05-08.md` - previous completed limited incubation round: descriptor-only production IO approval grant evidence pack; evidence is frozen but not submitted, no approval is granted, and rollout remains closed.
- `docs/ENGINE_V2_PRODUCTION_EXECUTION_APPROVAL_GRANT_DISCUSSION_CONTRACT_PLAN_2026-05-07.md` - previous completed limited incubation round: descriptor-only execution approval grant discussion; grant sequencing is now frozen, but no approval is granted and rollout remains closed.
- `docs/ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-05-03.md` - previous completed limited incubation round: descriptor-only rollout observability implementation execution approval; approval, execution, and entrypoints remain closed.
- `docs/ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-05-02.md` - previous completed limited incubation round: descriptor-only broker rule profile implementation execution approval; approval, execution, and entrypoints remain closed.
- `docs/ENGINE_V2_DOCS_ACTIVE_ARCHIVE_STATUS_PLAN_2026-05-01.md` - completed docs hygiene round: stale `active` / `draft` history markers have been downgraded to non-active statuses and current entrypoints are compressed.
- `docs/ENGINE_V2_EXECUTION_ATTEMPT_DECISION_SPLIT_PLAN_2026-05-01.md` - previous completed debt-stop round: no-behavior attempt quantity / before-state metadata decision split; long-only and long-short cap snapshots now live in `execution/attempt_decisions.py`.
- `docs/ENGINE_V2_EXECUTION_FILL_STATE_TRANSITION_SPLIT_PLAN_2026-05-01.md` - previous completed debt-stop round: no-behavior successful-fill state transition split; long-only and long-short post-fill state mutation now lives in `execution/fill_state_transitions.py`.
- `docs/ENGINE_V2_EXECUTION_RUN_END_ORCHESTRATION_SPLIT_PLAN_2026-05-01.md` - previous completed debt-stop round: long-only and long-short run-end cash / closeout roll now lives in `execution/run_end_orchestration.py`.
- `docs/ENGINE_V2_EXECUTION_ATTEMPT_ORCHESTRATION_SPLIT_PLAN_2026-05-01.md` - previous completed debt-stop round: shared simulate entry prep, per-attempt lineage prelude, and terminal pending-control finalize now live in `execution/attempt_orchestration.py`.
- `docs/README.md` - compact current docs index.
- `docs/ARCHIVE_INDEX.md` - historical audit index for older plans and records.

## Current Status

As of 2026-04-25:

- `stage = adapter_gate_ready_rollout_gate_closed`
- `replace_gate = ready`
- `adapter_gate = ready`
- `adapter_gate_policy = ready_with_ledger_cash_caveat`
- `rollout_gate = not_ready`
- `global_expected_parity_contract = not_frozen`

V2 can be used as a repo-local diagnostics and V2-internal adapter-facing contract surface. It is still blocked for production runtime, default entrypoint cutover, and main-project consumers.

Current move: debt cleanup remains active after the descriptor incubation burst, with a new descriptor-only production IO grant evidence artifact manifest submission evidence submission incubation completed. The internal runtime surface exposes `RuntimeSurfaceContract` / `describe_runtime_surface_contract()`, and the future production surface exposes descriptor-only contracts for the surface, implementation boundary, consumer ownership, production IO adapter, production IO implementation plan, production IO implementation execution approval, production IO approval grant evidence, production IO grant evidence submission artifact manifest, production IO grant evidence artifact manifest submission evidence, production IO grant evidence artifact manifest submission evidence submission, calendar/corporate-action adapter, calendar/corporate-action implementation plan, calendar/corporate-action implementation execution approval, broker rule profile, broker rule profile implementation plan, broker rule profile implementation execution approval, rollout observability, rollout observability implementation plan, rollout observability implementation execution approval, and the cross-contract execution approval grant discussion surface. Production descriptors now live outside `runtime.py`, production gate evidence now lives outside `gate_assessment.py`, production gate details are now covered by lightweight `tests/test_gate_production_evidence.py`, shadow case factories now live under focused `shadow_cases/` family modules, pending-GTC control-order helpers and control event metadata builders now live in `execution/order_control.py`, orderbook / liquidity helpers now live in `execution/orderbook_liquidity.py`, long-only cash / margin closeout helpers now live in `execution/cash_margin_closeout.py`, long-short borrow / locate helpers now live in `execution/long_short_borrow_locate.py`, long-short maintenance closeout helpers now live in `execution/long_short_maintenance_closeout.py`, shared zero / partial fill rejection builders now live in `execution/fill_rejections.py`, shared simulate-loop entry preparation / attempt lineage prelude / pending control finalize now live in `execution/attempt_orchestration.py`, run-end cash / closeout roll orchestration now lives in `execution/run_end_orchestration.py`, successful-fill state transition helpers now live in `execution/fill_state_transitions.py`, attempt quantity / before-state metadata decision helpers now live in `execution/attempt_decisions.py`, terminal rejection orchestration now lives in `execution/terminal_rejections.py`, full-suite manifest contract assertions now live in `tests/test_cli_shadow_manifest_contract.py`, CLI selector contract assertions now live in `tests/test_cli_shadow_selectors.py`, GTC control-order case assertions now live in `tests/test_cli_shadow_control_cases.py`, cash / proceeds / settlement case assertions now live in `tests/test_cli_shadow_cash_cases.py`, orderbook / liquidity / limit-marketability case assertions now live in `tests/test_cli_shadow_orderbook_cases.py`, and docs active/archive status semantics have been normalized so stale historical plans no longer present themselves as current active docs. The callable production entrypoint remains `not_open`, artifact manifest submission evidence submission remains `not_submitted`, artifact manifest submission evidence remains `not_submitted`, the production IO grant evidence submission artifact manifest remains `not_submitted`, the production IO grant evidence remains `not_submitted`, the production execution approvals remain `not_approved` / `not_started`, the grant discussion remains descriptor-only and structured-pending, the production implementation plans remain `not_executed`, production providers and pipelines remain `not_implemented`, and explicit production/default/Web/AI/main-project surface tags are still rejected until rollout opens.

## Allowed Surfaces

- Repo-local shadow CLI: `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir <temp-dir>`
- V2 internal Python shadow adapter: `ShadowAdapterRequest` / `ShadowAdapterResult` / `run_shadow_adapter`
- V2 internal runtime adapter and descriptors: `RuntimeAdapterRequest` / `RuntimeAdapterResult` / `RuntimeSurfaceContract` / `ProductionRuntimeSurfaceContract` / `ProductionRuntimeImplementationBoundaryContract` / `ProductionRuntimeConsumerOwnershipContract` / `ProductionIOAdapterContract` / `ProductionIOImplementationPlanContract` / `ProductionIOImplementationExecutionApprovalContract` / `ProductionIOImplementationExecutionApprovalGrantEvidenceContract` / `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract` / `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract` / `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract` / `ProductionCalendarCorporateActionAdapterContract` / `ProductionCalendarCorporateActionImplementationPlanContract` / `ProductionCalendarCorporateActionImplementationExecutionApprovalContract` / `ProductionBrokerRuleProfileContract` / `ProductionBrokerRuleProfileImplementationPlanContract` / `ProductionBrokerRuleProfileImplementationExecutionApprovalContract` / `ProductionRolloutObservabilityContract` / `ProductionRolloutObservabilityImplementationPlanContract` / `ProductionRolloutObservabilityImplementationExecutionApprovalContract` / `ProductionExecutionApprovalGrantDiscussionContract` / `describe_runtime_surface_contract` / `describe_production_runtime_surface_contract` / `describe_production_runtime_implementation_boundary_contract` / `describe_production_runtime_consumer_ownership_contract` / `describe_production_io_adapter_contract` / `describe_production_io_implementation_plan_contract` / `describe_production_io_implementation_execution_approval_contract` / `describe_production_io_implementation_execution_approval_grant_evidence_contract` / `describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract` / `describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract` / `describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract` / `describe_production_calendar_corporate_action_adapter_contract` / `describe_production_calendar_corporate_action_implementation_plan_contract` / `describe_production_calendar_corporate_action_implementation_execution_approval_contract` / `describe_production_broker_rule_profile_contract` / `describe_production_broker_rule_profile_implementation_plan_contract` / `describe_production_broker_rule_profile_implementation_execution_approval_contract` / `describe_production_rollout_observability_contract` / `describe_production_rollout_observability_implementation_plan_contract` / `describe_production_rollout_observability_implementation_execution_approval_contract` / `describe_production_execution_approval_grant_discussion_contract` / `run_runtime_adapter`
- Repo-local tests and manifests under `projects/engine_v2/`

Blocked until rollout gate opens:

- Callable / implemented production runtime entrypoint and main project production runtime chain
- Submitted production IO grant evidence artifact manifest submission evidence submission, submitted artifact manifest submission evidence, submitted artifact manifest, or submitted production IO grant evidence pack
- Granted production IO implementation execution approval, executed production IO implementation plan, implemented production IO adapter, or direct production source binding
- Granted production calendar/corporate-action implementation execution approval, executed implementation plan, implemented adapter, or direct provider binding
- Granted broker rule profile implementation execution approval, executed broker rule profile implementation plan, implemented provider, or direct broker-rule binding
- Granted rollout observability implementation execution approval, executed rollout observability implementation plan, implemented pipeline, or direct monitoring / rollback binding
- Default engine entrypoint cutover
- Web / AI / production consumer integration
- Suite-wide `ledger.cash` as a global expected-parity contract

## Project Layout

```text
projects/engine_v2/
  pyproject.toml
  README.md
  docs/
  src/engine_v2/
  tests/
```

## Quick Checks

From `projects/engine_v2/`:

```powershell
New-Item -ItemType Directory -Force .tmp_pyc | Out-Null
$env:PYTHONPYCACHEPREFIX=(Resolve-Path '.tmp_pyc').Path
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py src/engine_v2/adapters/gate_production_evidence.py src/engine_v2/adapters/shadow_contracts.py src/engine_v2/adapters/shadow_case_registry.py src/engine_v2/adapters/shadow_cases/__init__.py src/engine_v2/adapters/shadow_cases/builders.py src/engine_v2/adapters/shadow_cases/basic.py src/engine_v2/adapters/shadow_cases/control.py src/engine_v2/adapters/shadow_cases/cash.py src/engine_v2/adapters/shadow_cases/microstructure.py src/engine_v2/adapters/shadow_cases/trade_function.py src/engine_v2/adapters/shadow_runner.py src/engine_v2/adapters/shadow_v1_bridge.py src/engine_v2/adapters/shadow_diff.py src/engine_v2/adapters/shadow_utils.py src/engine_v2/adapters/shadow.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/runtime_surfaces.py src/engine_v2/adapters/production_contracts.py src/engine_v2/execution/terminal_rejections.py src/engine_v2/execution/attempt_decisions.py src/engine_v2/execution/fill_state_transitions.py src/engine_v2/execution/run_end_orchestration.py src/engine_v2/execution/attempt_orchestration.py src/engine_v2/execution/fill_rejections.py src/engine_v2/execution/long_short_maintenance_closeout.py src/engine_v2/execution/long_short_borrow_locate.py src/engine_v2/execution/cash_margin_closeout.py src/engine_v2/execution/orderbook_liquidity.py src/engine_v2/execution/order_control.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_cli_shadow.py tests/test_cli_shadow_cash_cases.py tests/test_cli_shadow_orderbook_cases.py tests/test_cli_shadow_control_cases.py tests/test_cli_shadow_manifest_contract.py tests/test_cli_shadow_selectors.py tests/test_runtime_adapter.py tests/test_execution_policy.py
python -m pytest tests/test_cli_shadow_manifest_contract.py -q
python -m pytest tests/test_cli_shadow_selectors.py -q
python -m pytest tests/test_cli_shadow_control_cases.py -q
python -m pytest tests/test_cli_shadow_cash_cases.py -q
python -m pytest tests/test_cli_shadow_orderbook_cases.py -q
python -m pytest tests -q
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow_smoke
```

From repo root, prefix paths with `projects/engine_v2/`.

## Documentation Policy

- Treat `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md` as the current V2 status snapshot.
- Treat `docs/README.md` as the compact current-docs index and `docs/ARCHIVE_INDEX.md` as historical audit only.
- Treat `docs/ARCHIVE_INDEX.md` as the historical audit index.
- Do not infer current gate state from old `ENGINE_V2_*_PLAN_*.md` files unless the current status document points to them.
- Only `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`, `docs/ARCHIVE_INDEX.md`, and `docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` should retain `active*` statuses; other docs should be completed or historical records.
- Keep local outputs in ignored directories such as `.tmp*/`, `tmp*/`, `manual_*/`, or `out/`; promote durable evidence into tests or docs before cleanup.
