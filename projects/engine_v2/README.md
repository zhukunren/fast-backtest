# Engine V2 Standalone Project

`projects/engine_v2/` is an intentionally independent subproject that hosts the future V2 backtest kernel.

## Architecture

V2 采用 **Policy-based DDD (Domain-Driven Design)** 架构，而非插件化架构。详见：

- **`docs/ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md`** - 架构总览、分层设计、与V1对比、为何不采用插件化

## Current Status

Current source of truth:

- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - current gate state, allowed surfaces, real-data acceptance, and semantic-gap triage.
- `docs/ENGINE_V2_PRODUCTION_ROLLOUT_IMPLEMENTATION_2026-05-18.md` - rollout implementation mainline for production IO, calendar / corporate action, broker rule, observability, approval, and default entrypoint cutover.
- `docs/ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md` - main-project consumer cutover and V1 rollback policy.
- `docs/ENGINE_V2_ADAPTER_STRUCTURE_CLEANUP_IMPLEMENTATION_2026-05-18.md` - production adapter boundary split and rule runtime naming alignment.
- `docs/ENGINE_V2_RULE_PROFILE_PRODUCTIZATION_IMPLEMENTATION_2026-05-18.md` - rule-generation productization, validation, templates, compiler, and single-path runtime integration.
- `docs/ENGINE_V2_FIXED_SLOT_SIZING_IMPLEMENTATION_2026-05-20.md` - fixed-slot TopN sizing correction from portfolio equity with live buying-power cap, plus side-specific `buy_timing/sell_timing` implementation notes.
- `docs/ENGINE_V2_GRID_REBALANCE_RULE_IMPLEMENTATION_2026-05-21.md` - production `grid_rebalance` rule implementation, including base entry, grid add/reduce, add-count metadata, and fixed-slot capacity handling.
- `docs/ENGINE_V2_NATIVE_PANEL_STRATEGY_IMPLEMENTATION_2026-05-31.md` - current native strategy implementation for Codex/template panel signals that bypass the legacy `trade_function(df)` adapter while keeping rules in RuleProfileSpec.
- `docs/ENGINE_V2_PANEL_PRICE_FASTPATH_IMPLEMENTATION_2026-05-30.md` - current performance implementation for reusing the root panel / Parquet price layer in the native V2 runner.
- `docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - required V2 change workflow.
- `docs/README.md` - compact current docs index.
- `docs/ARCHIVE_INDEX.md` - historical audit index for older plans and records.

## Main-Project Boundary

As of 2026-06-18:

- V2 remains an independent subproject under `projects/engine_v2/`.
- The repository root project still defaults to the V1 engine.
- V2 is not called by the root CLI, Web app, config, or strategy loader.
- Root-project entrypoints such as `app/engine_v2_session_runner.py` and `[run] engine=v2` are not present and must not be described as current behavior.
- Historical gate labels such as `rollout_gate_ready` are V2-subproject records only; they are not approval to wire V2 into the root project.

Current V2 status should be read from `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`. The active project-level constraint remains `global_expected_parity_contract = not_frozen`: V2 can support standalone diagnostics and implementation work, but full V1 parity and root cutover are not claimed here.

## Allowed Surfaces

- Repo-local shadow CLI: `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir <temp-dir>`
- V2 internal Python shadow adapter: `ShadowAdapterRequest` / `ShadowAdapterResult` / `run_shadow_adapter`
- V2 internal runtime adapter and descriptors: `RuntimeAdapterRequest` / `RuntimeAdapterResult` / `RuntimeSurfaceContract` / `ProductionRuntimeSurfaceContract` / `ProductionRuntimeImplementationBoundaryContract` / `ProductionRuntimeConsumerOwnershipContract` / `ProductionIOAdapterContract` / `ProductionIOImplementationPlanContract` / `ProductionIOImplementationExecutionApprovalContract` / `ProductionIOImplementationExecutionApprovalGrantEvidenceContract` / `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestContract` / `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceContract` / `ProductionIOImplementationExecutionApprovalGrantEvidenceSubmissionArtifactManifestSubmissionEvidenceSubmissionContract` / `ProductionCalendarCorporateActionAdapterContract` / `ProductionCalendarCorporateActionImplementationPlanContract` / `ProductionCalendarCorporateActionImplementationExecutionApprovalContract` / `ProductionBrokerRuleProfileContract` / `ProductionBrokerRuleProfileImplementationPlanContract` / `ProductionBrokerRuleProfileImplementationExecutionApprovalContract` / `ProductionRolloutObservabilityContract` / `ProductionRolloutObservabilityImplementationPlanContract` / `ProductionRolloutObservabilityImplementationExecutionApprovalContract` / `ProductionExecutionApprovalGrantDiscussionContract` / `describe_runtime_surface_contract` / `describe_production_runtime_surface_contract` / `describe_production_runtime_implementation_boundary_contract` / `describe_production_runtime_consumer_ownership_contract` / `describe_production_io_adapter_contract` / `describe_production_io_implementation_plan_contract` / `describe_production_io_implementation_execution_approval_contract` / `describe_production_io_implementation_execution_approval_grant_evidence_contract` / `describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_contract` / `describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_contract` / `describe_production_io_implementation_execution_approval_grant_evidence_submission_artifact_manifest_submission_evidence_submission_contract` / `describe_production_calendar_corporate_action_adapter_contract` / `describe_production_calendar_corporate_action_implementation_plan_contract` / `describe_production_calendar_corporate_action_implementation_execution_approval_contract` / `describe_production_broker_rule_profile_contract` / `describe_production_broker_rule_profile_implementation_plan_contract` / `describe_production_broker_rule_profile_implementation_execution_approval_contract` / `describe_production_rollout_observability_contract` / `describe_production_rollout_observability_implementation_plan_contract` / `describe_production_rollout_observability_implementation_execution_approval_contract` / `describe_production_execution_approval_grant_discussion_contract` / `run_runtime_adapter`
- Standalone production runtime: `ProductionRuntimeRequest` / `ProductionRuntimeResult` / `ProductionRuntimeApproval` / `run_production_runtime`
- Standalone interleaved runner: `run_backtest_v2_interleaved`
- Production runner mode constants: `PRODUCTION_RUNNER_MODE_BATCH` / `PRODUCTION_RUNNER_MODE_INTERLEAVED` / `PRODUCTION_RUNNER_MODES`
- V2-internal production-style entrypoints: `run_default_engine_entrypoint` / `run_web_runtime` (not wired into the root project)
- Repo-local tests and manifests under `projects/engine_v2/`

## Current Constraints

- The root project remains V1-only; do not add root V2 integration while real-data semantic gaps remain under triage.
- Suite-wide `ledger.cash` is not a global expected-parity contract.
- `global_expected_parity_contract = not_frozen`; V2 can run the production-style chain, but full V1 parity is not claimed.
- Historical descriptor and gate-evidence docs are audit records; do not infer current gate state from them without checking `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`.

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
python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/gates/assessment.py src/engine_v2/adapters/gates/production_evidence.py src/engine_v2/adapters/shadow_contracts.py src/engine_v2/adapters/shadow_case_registry.py src/engine_v2/adapters/shadow_cases/__init__.py src/engine_v2/adapters/shadow_cases/builders.py src/engine_v2/adapters/shadow_cases/basic.py src/engine_v2/adapters/shadow_cases/control.py src/engine_v2/adapters/shadow_cases/cash.py src/engine_v2/adapters/shadow_cases/microstructure.py src/engine_v2/adapters/shadow_cases/trade_function.py src/engine_v2/adapters/shadow_runner.py src/engine_v2/adapters/shadow_v1_bridge.py src/engine_v2/adapters/shadow_diff.py src/engine_v2/adapters/shadow_utils.py src/engine_v2/adapters/shadow.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/runtime_surfaces.py src/engine_v2/adapters/production_contracts.py src/engine_v2/execution/terminal_rejections.py src/engine_v2/execution/attempt_decisions.py src/engine_v2/execution/fill_state_transitions.py src/engine_v2/execution/run_end_orchestration.py src/engine_v2/execution/attempt_orchestration.py src/engine_v2/execution/fill_rejections.py src/engine_v2/execution/long_short_maintenance_closeout.py src/engine_v2/execution/long_short_borrow_locate.py src/engine_v2/execution/cash_margin_closeout.py src/engine_v2/execution/orderbook_liquidity.py src/engine_v2/execution/order_control.py src/engine_v2/execution/simulator.py src/engine_v2/execution/long_short_simulator.py tests/test_cli_shadow.py tests/test_cli_shadow_cash_cases.py tests/test_cli_shadow_orderbook_cases.py tests/test_cli_shadow_control_cases.py tests/test_cli_shadow_manifest_contract.py tests/test_cli_shadow_selectors.py tests/test_runtime_adapter.py tests/test_execution_policy.py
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
- For in-scope code changes, do not optimize for the smallest diff by default; prefer the cleanest boundary and structure that avoids accumulating technical debt and structural debt.
- For any future root-project consumer cutover, first update the root architecture docs and boundary tests, then route CLI / validation / Web through a shared session engine selector. The current root default is V1, and this README must not claim a V2 root default before those contracts exist.
- Do not infer current gate state from old `ENGINE_V2_*_PLAN_*.md` files unless the current status document points to them.
- Only `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`, `docs/ARCHIVE_INDEX.md`, and `docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` should retain `active*` statuses; other docs should be completed or historical records.
- Keep local outputs in ignored directories such as `.tmp*/`, `tmp*/`, `manual_*/`, or `out/`; promote durable evidence into tests or docs before cleanup.
