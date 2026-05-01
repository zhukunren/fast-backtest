# Engine V2 Standalone Project

`projects/engine_v2/` is an intentionally independent subproject that hosts the future V2 backtest kernel.

Current source of truth:

- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - current gate, allowed surfaces, blocked rollout surfaces, and debt-stop judgment.
- `docs/ENGINE_V2_EXECUTION_FILL_REJECTION_SPLIT_PLAN_2026-05-01.md` - completed debt-stop round: no-behavior zero / partial fill rejection split; shared rejection builders now live in `execution/fill_rejections.py`.
- `docs/ENGINE_V2_EXECUTION_LONG_SHORT_MAINTENANCE_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` - completed debt-stop round: no-behavior long-short maintenance closeout split; forced maintenance closeout and maintenance check helpers now live in `execution/long_short_maintenance_closeout.py`.
- `docs/ENGINE_V2_EXECUTION_LONG_SHORT_BORROW_LOCATE_SPLIT_PLAN_2026-04-28.md` - completed debt-stop round: no-behavior long-short borrow / locate split; fill state, locate recall, borrow capacity, and borrow fee helpers now live in `execution/long_short_borrow_locate.py`.
- `docs/ENGINE_V2_EXECUTION_CASH_MARGIN_CLOSEOUT_SPLIT_PLAN_2026-04-28.md` - completed debt-stop round: no-behavior execution cash / margin closeout split; long-only cash settlement and maintenance closeout helpers now live in `execution/cash_margin_closeout.py`.
- `docs/ENGINE_V2_EXECUTION_ORDERBOOK_LIQUIDITY_SPLIT_PLAN_2026-04-28.md` - completed debt-stop round: no-behavior execution orderbook / liquidity split; depth pricing and liquidity helpers now live in `execution/orderbook_liquidity.py`.
- `docs/ENGINE_V2_EXECUTION_CONTROL_ORDER_SPLIT_PLAN_2026-04-28.md` - completed debt-stop round: no-behavior execution control-order split; pending-GTC control helpers now live in `execution/order_control.py`.
- `docs/ENGINE_V2_SHADOW_CASE_FAMILY_SPLIT_PLAN_2026-04-27.md` - completed debt-stop round: no-behavior shadow case family split; `shadow_case_registry.py` is now a thin registry / compatibility entrypoint and concrete factories live under `shadow_cases/`.
- `docs/ENGINE_V2_GATE_PRODUCTION_EVIDENCE_SPLIT_PLAN_2026-04-27.md` - completed debt-stop round: no-behavior gate production evidence split; `gate_assessment.py` now delegates production rollout evidence to `gate_production_evidence.py`.
- `docs/ENGINE_V2_RUNTIME_PRODUCTION_DESCRIPTOR_SPLIT_PLAN_2026-04-27.md` - completed debt-stop round: no-behavior runtime production descriptor split; `runtime.py` remains a thin runtime adapter entrypoint with compatibility re-exports.
- `docs/ENGINE_V2_PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-04-27.md` - completed limited-incubation line: production calendar/corporate-action implementation execution approval descriptor; approval remains not approved.
- `docs/ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_EXECUTION_APPROVAL_CONTRACT_PLAN_2026-04-27.md` - completed limited-incubation line: production IO implementation execution approval descriptor; approval remains not approved.
- `docs/ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-27.md` - completed limited-incubation line: production rollout observability implementation plan descriptor; execution remains not executed.
- `docs/ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md` - completed limited-incubation line: production broker rule profile implementation plan descriptor; execution remains not executed.
- `docs/ENGINE_V2_PRODUCTION_CALENDAR_CORPORATE_ACTION_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md` - completed limited-incubation line: production calendar/corporate-action implementation plan descriptor; execution remains not executed.
- `docs/ENGINE_V2_PRODUCTION_IO_IMPLEMENTATION_PLAN_CONTRACT_PLAN_2026-04-26.md` - completed limited-incubation line: production IO implementation plan descriptor; execution remains not executed.
- `docs/ENGINE_V2_PRODUCTION_ROLLOUT_OBSERVABILITY_CONTRACT_PLAN_2026-04-26.md` - completed limited-incubation line: production rollout observability descriptor; pipeline remains unimplemented.
- `docs/ENGINE_V2_PRODUCTION_BROKER_RULE_PROFILE_CONTRACT_PLAN_2026-04-26.md` - completed limited-incubation line: production broker rule profile descriptor; provider binding remains unimplemented.
- `docs/ENGINE_V2_PRODUCTION_CALENDAR_CORPORATE_ACTION_ADAPTER_CONTRACT_PLAN_2026-04-26.md` - completed limited-incubation line: production calendar/corporate-action adapter descriptor; provider binding remains unimplemented.
- `docs/ENGINE_V2_PRODUCTION_IO_ADAPTER_CONTRACT_PLAN_2026-04-26.md` - completed limited-incubation line: production IO adapter descriptor; production IO remains unimplemented.
- `docs/ENGINE_V2_PRODUCTION_RUNTIME_IMPLEMENTATION_BOUNDARY_PLAN_2026-04-26.md` - completed limited-incubation line: production runtime implementation boundary and consumer ownership descriptors; rollout still closed.
- `docs/ENGINE_V2_PRODUCTION_RUNTIME_SURFACE_CONTRACT_PLAN_2026-04-26.md` - completed limited-incubation line: production runtime surface contract descriptor, with rollout still closed.
- `docs/ENGINE_V2_INTERNAL_RUNTIME_SURFACE_CONTRACT_PLAN_2026-04-26.md` - completed limited-incubation line: internal runtime surface contract descriptor and rollout guardrails.
- `docs/ENGINE_V2_SHADOW_BRIDGE_DIFF_SPLIT_PLAN_2026-04-26.md` - completed debt-stop round 5: no-behavior V1 bridge / diff split.
- `docs/ENGINE_V2_SHADOW_RUNNER_ARTIFACT_SPLIT_PLAN_2026-04-26.md` - completed debt-stop round 4: no-behavior shadow runner / artifact split.
- `docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - required workflow for every V2 mainline.
- `docs/ENGINE_V2_SHADOW_REGISTRY_SPLIT_PLAN_2026-04-26.md` - completed debt-stop round 3: no-behavior shadow case registry split.
- `docs/ENGINE_V2_SHADOW_CONTRACT_SPLIT_PLAN_2026-04-26.md` - completed debt-stop round 2: no-behavior shadow contract / selector split.
- `docs/ENGINE_V2_CLI_ADAPTER_SPLIT_PLAN_2026-04-26.md` - completed debt-stop round 1: no-behavior gate-assessment split.
- `docs/README.md` - compact docs index.

## Current Status

As of 2026-04-25:

- `stage = adapter_gate_ready_rollout_gate_closed`
- `replace_gate = ready`
- `adapter_gate = ready`
- `adapter_gate_policy = ready_with_ledger_cash_caveat`
- `rollout_gate = not_ready`
- `global_expected_parity_contract = not_frozen`

V2 can be used as a repo-local diagnostics and V2-internal adapter-facing contract surface. It is still blocked for production runtime, default entrypoint cutover, and main-project consumers.

Current move: debt cleanup remains active after the descriptor incubation burst. The internal runtime surface exposes `RuntimeSurfaceContract` / `describe_runtime_surface_contract()`, and the future production surface exposes descriptor-only contracts for the surface, implementation boundary, consumer ownership, production IO adapter, production IO implementation plan, production IO implementation execution approval, calendar/corporate-action adapter, calendar/corporate-action implementation plan, calendar/corporate-action implementation execution approval, broker rule profile, broker rule profile implementation plan, rollout observability, and rollout observability implementation plan. Production descriptors now live outside `runtime.py`, production gate evidence now lives outside `gate_assessment.py`, shadow case factories now live under focused `shadow_cases/` family modules, pending-GTC control-order helpers now live in `execution/order_control.py`, orderbook / liquidity helpers now live in `execution/orderbook_liquidity.py`, long-only cash / margin closeout helpers now live in `execution/cash_margin_closeout.py`, long-short borrow / locate helpers now live in `execution/long_short_borrow_locate.py`, long-short maintenance closeout helpers now live in `execution/long_short_maintenance_closeout.py`, and shared zero / partial fill rejection builders now live in `execution/fill_rejections.py`. The callable production entrypoint remains `not_open`, the production IO and calendar/corporate-action execution approvals remain `not_approved`, the production IO, calendar/corporate-action, broker rule profile, and rollout observability implementation plans remain `not_executed`, production providers and pipelines remain `not_implemented`, and explicit production/default/Web/AI/main-project surface tags are still rejected until rollout opens.

## Allowed Surfaces

- Repo-local shadow CLI: `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir <temp-dir>`
- V2 internal Python shadow adapter: `ShadowAdapterRequest` / `ShadowAdapterResult` / `run_shadow_adapter`
- V2 internal runtime adapter and descriptors: `RuntimeAdapterRequest` / `RuntimeAdapterResult` / `RuntimeSurfaceContract` / `ProductionRuntimeSurfaceContract` / `ProductionRuntimeImplementationBoundaryContract` / `ProductionRuntimeConsumerOwnershipContract` / `ProductionIOAdapterContract` / `ProductionIOImplementationPlanContract` / `ProductionIOImplementationExecutionApprovalContract` / `ProductionCalendarCorporateActionAdapterContract` / `ProductionCalendarCorporateActionImplementationPlanContract` / `ProductionCalendarCorporateActionImplementationExecutionApprovalContract` / `ProductionBrokerRuleProfileContract` / `ProductionBrokerRuleProfileImplementationPlanContract` / `ProductionRolloutObservabilityContract` / `ProductionRolloutObservabilityImplementationPlanContract` / `describe_runtime_surface_contract` / `describe_production_runtime_surface_contract` / `describe_production_runtime_implementation_boundary_contract` / `describe_production_runtime_consumer_ownership_contract` / `describe_production_io_adapter_contract` / `describe_production_io_implementation_plan_contract` / `describe_production_io_implementation_execution_approval_contract` / `describe_production_calendar_corporate_action_adapter_contract` / `describe_production_calendar_corporate_action_implementation_plan_contract` / `describe_production_calendar_corporate_action_implementation_execution_approval_contract` / `describe_production_broker_rule_profile_contract` / `describe_production_broker_rule_profile_implementation_plan_contract` / `describe_production_rollout_observability_contract` / `describe_production_rollout_observability_implementation_plan_contract` / `run_runtime_adapter`
- Repo-local tests and manifests under `projects/engine_v2/`

Blocked until rollout gate opens:

- Callable / implemented production runtime entrypoint and main project production runtime chain
- Granted production IO implementation execution approval, executed production IO implementation plan, implemented production IO adapter, or direct production source binding
- Granted production calendar/corporate-action implementation execution approval, executed implementation plan, implemented adapter, or direct provider binding
- Executed broker rule profile implementation plan, implemented provider, or direct broker-rule binding
- Executed rollout observability implementation plan, implemented pipeline, or direct monitoring / rollback binding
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
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gate_assessment.py src/engine_v2/adapters/gate_production_evidence.py src/engine_v2/adapters/shadow_contracts.py src/engine_v2/adapters/shadow_case_registry.py src/engine_v2/adapters/shadow_cases/__init__.py src/engine_v2/adapters/shadow_cases/builders.py src/engine_v2/adapters/shadow_cases/basic.py src/engine_v2/adapters/shadow_cases/control.py src/engine_v2/adapters/shadow_cases/cash.py src/engine_v2/adapters/shadow_cases/microstructure.py src/engine_v2/adapters/shadow_cases/trade_function.py src/engine_v2/adapters/shadow_runner.py src/engine_v2/adapters/shadow_v1_bridge.py src/engine_v2/adapters/shadow_diff.py src/engine_v2/adapters/shadow_utils.py src/engine_v2/adapters/shadow.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/runtime_surfaces.py src/engine_v2/adapters/production_contracts.py src/engine_v2/execution/fill_rejections.py src/engine_v2/execution/long_short_maintenance_closeout.py src/engine_v2/execution/long_short_borrow_locate.py src/engine_v2/execution/cash_margin_closeout.py src/engine_v2/execution/orderbook_liquidity.py src/engine_v2/execution/order_control.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_cli_shadow.py tests/test_runtime_adapter.py tests/test_execution_policy.py
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q
python -m pytest tests -q
$env:PYTHONPATH=(Resolve-Path 'src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow_smoke
```

From repo root, prefix paths with `projects/engine_v2/`.

## Documentation Policy

- Treat `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md` as the current V2 status snapshot.
- Treat `docs/ARCHIVE_INDEX.md` as the historical audit index.
- Do not infer current gate state from old `ENGINE_V2_*_PLAN_*.md` files unless the current status document points to them.
- Keep local outputs in ignored directories such as `.tmp*/`, `tmp*/`, `manual_*/`, or `out/`; promote durable evidence into tests or docs before cleanup.
