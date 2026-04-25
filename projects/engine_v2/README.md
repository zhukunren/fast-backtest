# Engine V2 Standalone Project

`projects/engine_v2/` is an intentionally independent subproject that hosts the future V2 backtest kernel.

Current status:
- Standalone packaging scaffold is in place
- Core request/result/domain contracts are in place
- Legacy `trade_function(df)` -> `SignalIntent` adapter is in place
- Minimal TopN + equal-weight portfolio policy is in place
- Execution-aware price proxy and cash-constrained sizing are in place
- Reserved cash metadata plus accounting-visible `blocked_cash` / `available_cash` / `pending_proceeds` / `buying_power` / `intraday_credit_headroom` / `margin_loan` / `margin_headroom` / `maintenance_margin_requirement` / `maintenance_margin_excess` snapshots are in place
- Minimal next-open execution policy is in place
- Structured rejection records are in place
- Shared per-bar liquidity queue plus side-specific bid/ask pools are in place
- Minimal order-type / TIF semantics are in place: `LIMIT` / `IOC` / `FOK` / `GTC`
- Multi-level depth execution plus VWAP-style aggregated fill pricing are in place
- Pending GTC cancel/replace/modify semantics are in place, including multi-revision modify chains, same-day modify-then-replace crossover, active-leaf-only replacement-lineage control handling for cancel/replace/modify with stale-target ignore rules, and explicit invalid / incompatible control-target rejection hardening
- Queue-priority provenance is now explicit across replacement lineages: replace resets leaf priority, modify preserves the active leaf priority, replay / broker-report now project both target/control priority facts, and stale-lineage ignore remains distinct from true invalid-target rejection
- Residual quantity ownership is now frozen at lineage-total scope: replace / modify quantities share one contract, active leaves only own the lineage residual, and cancel / replace terminal facts plus replay / broker-report now expose minimal residual explanation fields
- Repo-local `v2_shadow` is now available through both CLI and the V2-internal Python shadow adapter, with fixed shadow cases, `v1 | v2_shadow | v2` selector modes, the new `cash_runtime_contract` / `portfolio_runtime_contract` / `ledger_runtime_contract` / `execution_runtime_contract` / `control_runtime_contract` / `runtime_contract` / `replace_gate_contract` / `exact_order_cash_runtime_contract` / `exact_order_portfolio_runtime_contract` / `exact_order_execution_runtime_contract` / `exact_order_bridge_contract` / `exact_order_multi_order_contract` selectors, and JSON artifacts for `case_manifest` / `v1_result` / `v2_result` / `shadow_diff`
- Fixed shadow coverage still includes 117 repo-local cases: 52 expected-parity slices plus 65 intentional-divergence slices; beyond the earlier control-order, cash-runtime, portfolio-runtime, order-type / TIF, orderbook, benign-surface, non-fixed open-only parity, side-specific order-intent runtime, adapter-generated multi-order runtime, exact-order funding-source runtime, exact-order settlement-runtime evidence, exact-order mixed-source reentry evidence, exact-order run-end carry evidence, exact-order same-day proceeds parity evidence, exact-order rank-competition parity evidence, exact-order broader cash-runtime bridge family, exact-order broader portfolio-runtime bridge family, exact-order broader execution-runtime bridge family, exact-order generic multi-order contract closure, the exact-order single-symbol cash-runtime base pair, and the real legacy `trade_function(df)` -> `LegacySignalAdapter` exact-order top_n same-day funding-chain slice, the suite now also machine-readably isolates both the broader runtime family itself and the top-level replace-gate family itself, so replace-gate no longer has to infer its own current boundary by stitching runtime selectors and raw suite counters together.
- Diff-driven payload hardening is now in place: `execution_replay` and `broker_report` share the minimum queue / residual / orderbook / closeout explanation fields needed by CLI shadow diagnostics, and both are persisted in `v2_result.json`
- Intentional-divergence shadow cases now also freeze explicit `reason_code` / `summary` / `evidence_checks` in `shadow_diff.json`, so missing evidence becomes an unexpected diff instead of silently passing
- Repo-local V1 shadow bridge now emits minimal structured `orders` / `fills` / `rejections` / `ledger` facts, so fixed shadow diff is no longer limited to summary/curve-only comparison
- Shadow coverage is now machine-readable: each `case_manifest.json` freezes minimal coverage axes, cash-runtime / portfolio-runtime / ledger-runtime / execution-runtime / control-runtime / runtime / replace-gate / exact-order-cash-runtime / exact-order-portfolio-runtime / exact-order-execution-runtime / exact-order-bridge / exact-order-multi-order family cases now also expose explicit contract kind/focus/summary fields, and CLI runs now also emit root-level `shadow_suite_manifest.json`
- Shadow suite health is now machine-readable too: `shadow_suite_manifest.json` now freezes case-status / comparison-status / divergence-status counters, intentional-divergence and bridge-gap reason-code summaries, plus `cash_runtime_contract_*` / `portfolio_runtime_contract_*` / `ledger_runtime_contract_*` / `execution_runtime_contract_*` / `control_runtime_contract_*` / `runtime_contract_*` / `replace_gate_contract_*` / `exact_order_cash_runtime_contract_*` / `exact_order_portfolio_runtime_contract_*` / `exact_order_execution_runtime_contract_*` / `exact_order_bridge_contract_*` / `exact_order_multi_order_contract_*` counters, and the fixed suite now reports empty `unsupported_section_counts` / `bridge_gap_reason_counts`
- Shadow gate maturity is now machine-readable as well: full-suite `v2_shadow` runs now emit `gate_assessment.replace_gate` / `adapter_gate` / `rollout_gate`, explicitly freezing that current V2 is ready as a replace-gate diagnostics line but still `not_ready` for adapter-gate and rollout-gate use
- Shadow gate progress is now machine-readable too: `gate_assessment.adapter_gate.readiness_items` and `gate_assessment.rollout_gate.readiness_items` now separate completed prerequisites from `blocked` and `deferred` items; the non-CLI adapter gap is split into `adapter_input_contract_frozen` / `adapter_output_contract_frozen` / `adapter_consumer_boundary_frozen` / `adapter_invocation_ownership_frozen`; `adapter_input_contract_frozen` now freezes `ShadowAdapterRequest` and `run_shadow_adapter`; `adapter_output_contract_frozen` now freezes `ShadowAdapterResult`; `adapter_consumer_boundary_frozen` now allows both `repo_local_cli_v2_shadow` and `repo_local_python_shadow_adapter` while keeping main-project / default-entrypoint / web / AI surfaces blocked; `adapter_invocation_ownership_frozen` now freezes `run_shadow_adapter` as the non-CLI orchestrator while CLI stdout and exit-code behavior remain owned by `main`; `fixed_shadow_only_boundary_lifted` now explicitly separates invocation boundary from runtime-surface boundary, so shadow entry is `repo_local_cli_and_python_adapter` while runtime maturity still only covers the repo-local fixed suite (`117` fixed cases = `111` runtime-contract cases + `6` baseline parity floor cases), not non-fixed input / production runtime / default-entrypoint surfaces; and `suite_wide_ledger_cash_policy_decided` freezes that suite-wide `ledger.cash` parity remains deferred-by-design
- Explicit order lifecycle events, cross-bar priority audit metadata, richer execution replay payloads, and a normalized `broker_report` view with flattened lineage / liquidity / closeout / residual fields are in place
- Depth-aware forced-closeout diagnostics plus maintenance-burden candidate ranking and house-buffer trigger classification are in place
- Public `RunSpec.sell_cash_settlement_lag` / `max_margin_loan` / `margin_interest_daily_rate` / `intraday_credit_limit` / `margin_buffer_ratio` / `long_maintenance_margin_ratio` / `short_maintenance_margin_ratio` / `house_maintenance_margin_buffer_ratio` / `short_borrow_daily_rate` / `short_borrow_rate_tiers` controls are in place
- Minimal long-only / long-short accounting engine is in place
- Minimal analytics/reporting pipeline is in place
- `run_backtest_v2()` can execute the standalone end-to-end path

Project layout:

```text
projects/engine_v2/
  pyproject.toml
  README.md
  docs/
  src/engine_v2/
  tests/
```

V2 docs:
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md`
- `projects/engine_v2/docs/ENGINE_V2_ORDER_INTERACTION_QUEUE_PLAN_2026-04-07.md`
- `projects/engine_v2/docs/ENGINE_V2_PRIORITY_PROVENANCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_FIXED_BOUNDARY_RUNTIME_SURFACE_PLAN_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_NON_CLI_ADAPTER_API_PLAN_2026-04-25.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEDGER_CASH_POLICY_DECISION_PLAN_2026-04-24.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_FIXED_BOUNDARY_LIFT_PLAN_2026-04-23.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_INVOCATION_OWNERSHIP_PLAN_2026-04-23.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_OUTPUT_CONTRACT_PLAN_2026-04-23.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_INPUT_CONTRACT_PLAN_2026-04-23.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_CONSUMER_BOUNDARY_PLAN_2026-04-22.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_NON_CLI_ADAPTER_CONTRACT_PLAN_2026-04-22.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_ROLLOUT_GATE_PLAN_2026-04-22.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_GATE_CHECKLIST_PLAN_2026-04-22.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEDGER_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-22.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXECUTION_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_BRIDGE_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_TOPN_FUNDING_CHAIN_PLAN_2026-04-21.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_NEXT_HIGH_ROI_BLIND_SPOT_SELECTION_PLAN_2026-04-20.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_MULTI_ORDER_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_SINGLE_SYMBOL_CASH_RUNTIME_PLAN_2026-04-21.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDERBOOK_PRICE_PATH_CLOSURE_PLAN_2026-04-21.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_LIMIT_MARKETABILITY_CLOSURE_PLAN_2026-04-20.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_OPEN_ONLY_LIQUIDITY_CLOSURE_PLAN_2026-04-20.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_OPEN_ONLY_LIQUIDITY_RUNTIME_PLAN_2026-04-20.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDERBOOK_PRICE_PATH_PLAN_2026-04-20.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_LIMIT_MARKETABILITY_RUNTIME_PLAN_2026-04-17.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_RANK_COMPETITION_PARITY_PLAN_2026-04-17.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_PARITY_SURFACE_PLAN_2026-04-17.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_RUN_END_CARRY_PLAN_2026-04-17.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_MIXED_SOURCE_REENTRY_PLAN_2026-04-15.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_SETTLEMENT_RUNTIME_PLAN_2026-04-15.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_FUNDING_SOURCE_RUNTIME_PLAN_2026-04-15.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ORDERBOOK_PRICE_PATH_PLAN_2026-04-14.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_RUN_END_CARRY_PLAN_2026-04-14.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_BUY_ZERO_VOLUME_PLAN_2026-04-14.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_BUY_VOLUME_CAP_PLAN_2026-04-14.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SELL_ZERO_VOLUME_PLAN_2026-04-14.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SELL_VOLUME_CAP_PLAN_2026-04-13.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SELL_BID_DEPTH_PLAN_2026-04-13.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ASK_SPREAD_CASH_LIMIT_PLAN_2026-04-13.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_MIXED_SOURCE_REENTRY_PLAN_2026-04-12.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLEMENT_MIX_RUNTIME_PLAN_2026-04-12.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-12.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLED_CASH_PRECEDENCE_PLAN_2026-04-12.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_PENDING_BUCKET_ORDER_PLAN_2026-04-12.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_INPUT_PLAN_2026-04-12.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_TOPN_FUNDING_CHAIN_PLAN_2026-04-11.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_SAME_DAY_MULTI_ORDER_FUNDING_CHAIN_PLAN_2026-04-11.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLED_CASH_PRECEDENCE_PLAN_2026-04-11.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_PENDING_BUCKET_ORDER_PLAN_2026-04-11.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_MIXED_SOURCE_REENTRY_PLAN_2026-04-11.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLEMENT_MIX_RUNTIME_PLAN_2026-04-11.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-11.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_CASH_RUNTIME_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_DAY_LIMIT_RUNTIME_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_IOC_RUNTIME_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ORDER_TYPE_TIF_RUNTIME_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_HIGHER_ORDER_MULTIBRANCH_ACTION_MATRIX_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_FUTURE_TARGET_ACTION_MATRIX_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_CLOSURE_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_MULTIBRANCH_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_CROSSOVER_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_KIND_PLAN_2026-04-10.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_PRECEDENCE_PLAN_2026-04-09.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_BOUNDARY_PLAN_2026-04-09.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_MIXED_LINEAGE_RUNTIME_PLAN_2026-04-09.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LINEAGE_RUNTIME_PLAN_2026-04-09.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_STALE_LINEAGE_PLAN_2026-04-09.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_RUNTIME_PLAN_2026-04-09.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_EVENT_PLAN_2026-04-09.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_ORDER_PLAN_2026-04-09.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXECUTION_GUARDRAILS_PLAN_2026-04-09.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_BLINDSPOTS_PLAN_2026-04-09.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_MULTI_SYMBOL_PROCEEDS_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_SELL_BID_DEPTH_CASE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_SELL_LIQUIDITY_CASE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REJECTION_LIQUIDITY_CASE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_V1_BRIDGE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_SUITE_STATUS_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_COVERAGE_MANIFEST_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_BRIDGE_GAP_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REASON_EVIDENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASE_EXPANSION_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_DIFF_DRIVEN_PAYLOAD_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_CLI_SHADOW_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_CONTROL_ORDER_CORRECTNESS_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_RESIDUAL_QUANTITY_POLICY_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

Quick checks:

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_smoke
```

Implemented so far:
- Contract-first public API (`RunSpec`, `ShortBorrowRateTier`, `EngineRequest`, `RunResult`)
- Standalone package/test layout under `projects/engine_v2/`
- `LegacySignalAdapter` that bridges current one-stock legacy strategies into V2 `SignalIntent`s
- `TopNEqualWeightPortfolioPolicy` that converts ranked long-only intents into minimal order requests
- `TopNEqualWeightPortfolioPolicy` now sizes against execution-aware price proxies, applies configured margin-buffered overnight headroom on day-zero sizing, and records portfolio-stage cash rejections plus `reserved_cash`
- `LongOnlyNextOpenExecutionPolicy` with volume/limit checks, fee/slippage/tax handling, structured execution rejections, explicit cancel/replace/modify acknowledgment events, replacement lineage metadata, multi-revision in-place GTC modify handling, same-day modify->replace crossover semantics, active-leaf-only cancel/replace/modify targeting on replacement lineages, stale-ancestor/stale-competing-target ignore behavior, explicit priority provenance for replace-vs-modify queue semantics, lineage-total residual ownership across replace/modify/cancel, pending-proceeds buying power, public settlement-lag support, shared per-bar liquidity queueing, cross-bar priority audit metadata, side-specific bid/ask reference prices, multi-level depth consumption, `LIMIT` / `IOC` / `FOK` / `GTC`, depth replay metadata, basic margin-loan buying power, intraday credit, margin-buffer gating, maintenance-margin gating, later-date forced liquidation, maintenance-burden-ranked closeout selection, house-buffer closeout trigger classification, and cash/volume/position-limit partial fill support
- `LongShortNextOpenExecutionPolicy` / `LongShortAccountingPolicy` with blocked short-sale proceeds, `BUY_TO_COVER`, short-side market value, collateral release, maintenance-margin gating, house maintenance buffer, margin-call `BUY_TO_COVER` / `SELL` liquidation, mixed long/short closeout chains, execution-order-preserving same-day accounting, house-buffer trigger diagnostics, locate-recall closeouts, daily borrow-fee accrual, same-bar borrow-availability queueing via `short_borrow_available`, cross-day locate headroom via `short_locate_available`, tiered borrow pricing via `short_borrow_rate_tiers`, and depth-aware forced-closeout cash/liquidity diagnostics
- `LongOnlyAccountingPolicy` with FIFO lots, daily close valuation, frozen-cash release bookkeeping, pending-proceeds settlement tracking, intraday-credit netting, margin-loan repayment on settled proceeds, daily financing accrual, maintenance-margin requirement/excess snapshots, and `RunSpec`-driven cash release
- `DefaultAnalyticsPolicy` plus a working `run_backtest_v2()` pipeline with rejection diagnostics, order-event logs, flattened execution replay payloads for stage/priority/lineage/control/residual/forced-closeout facts, and a normalized `broker_report` that now projects attempted dates, lineage paths, target/control lineage, target/control priority provenance, lineage residual explanation, bar liquidity, closeout executable gaps, and depth-consumption detail
- Repo-local CLI-only shadow tooling in `projects/engine_v2/src/engine_v2/adapters/cli.py`, including fixed case registry, repo-local V1 single-stock + broker bridges, selector modes `v1 | v2_shadow | v2`, artifact writer, and `engine-v2-shadow` console entrypoint
- Shared diff-driven payload projection in `projects/engine_v2/src/engine_v2/analytics/payload_projection.py`, keeping `execution_replay` / `broker_report` aligned on queue, residual, orderbook, and closeout explanation fields
- Fixed intentional-divergence shadow cases now also include single-symbol run-end `pending_proceeds` carry, multi-symbol same-day proceeds run-end cash split, a legacy `trade_function(df)` adapter-generated multi-symbol same-day proceeds run-end cash split where the final BBB sell still remains in `pending_proceeds` / `buying_power` at run end after `LegacySignalAdapter` rebuilds effective signals from raw frames with no prewritten `direction/score`, single-symbol settlement-lag two-day carry plus later settlement convergence, portfolio same-day proceeds settlement-lag runtime divergence plus final convergence, a partial-reuse settlement-mix portfolio row with both settled cash and `pending_proceeds`, a later partial-reuse mixed-source reentry that consumes both settled cash and `pending_proceeds`, a partial mixed-source settled-cash-precedence path, a same-day multi-order funding-chain slice where the second later buy inherits the first buy's mutated funding state, a legacy `trade_function(df)` adapter-generated same-day multi-order funding-chain slice where the same mutated state is preserved through exact-quantity passthrough order emission, a real top_n-generated same-day funding-chain slice where the second policy-generated later buy inherits the earlier buy's mutated funding state, a stacked pending-bucket partial-reuse path that preserves release-date consumption order before later settlement convergence, a legacy `trade_function(df)` adapter-generated pending-bucket-order slice, a legacy `trade_function(df)` adapter-generated settled-cash-precedence slice, a legacy `trade_function(df)` adapter-generated settlement-lag-runtime slice, a legacy `trade_function(df)` adapter-generated partial-reuse settlement-mix-runtime slice, a legacy `trade_function(df)` adapter-generated partial-reuse mixed-source-reentry slice where the later CCC buy still exposes and fully consumes `settled_cash + pending_proceeds`, a legacy `trade_function(df)` adapter-generated single-symbol ask-spread cash-limit slice, a legacy `trade_function(df)` adapter-generated single-symbol buy open-only volume-cap hold slice, a legacy `trade_function(df)` adapter-generated single-symbol buy zero-volume hold slice, a legacy `trade_function(df)` adapter-generated single-symbol sell bid-depth round-trip slice, and a legacy `trade_function(df)` adapter-generated single-symbol sell open-only volume-cap slice, alongside buy/sell `DAY` and `IOC` not-marketable runtime, `FOK` insufficient-depth, later-bar `GTC`, multi-level depth VWAP, and bid/ask round-trip spread evidence, so CLI shadow no longer treats known divergence as only price/depth drift
- Shadow reason/evidence contracts in `shadow_diff.json`, so known divergences now carry explicit rationale and machine-checkable V2 evidence paths
- Repo-local V1 structured bridge for fixed shadow cases, plus legacy trade_function adapter-generated hold / open-only round-trip / neutral bid-ask / multi-symbol same-day proceeds / multi-symbol rank-competition parity slices, neighboring ask-spread / volume-cap / zero-volume / bid-depth / pure-orderbook divergence slices, and now also adapter-generated FOK / resting GTC plus side-specific IOC/DAY limit-marketability runtime branches, exact-quantity multi-order cash-chain / funding-chain runtime branches, exact-order order-intent runtime branches, exact-order side-specific limit-marketability runtime branches, exact-order funding-source runtime branches, exact-order settlement-runtime branches, an exact-order mixed-source reentry branch, an exact-order run-end carry branch, an exact-order same-day proceeds parity branch, and an exact-order rank-competition parity branch, widen coverage and lift shadow diff out of summary/curve-only comparison while also proving the shared adapter path can carry a more representative order-intent + exact-order runtime surface without turning benign same-day proceeds reuse into a spurious diff, degrading policy-generated exact-order intent back into default market/DAY behavior, or collapsing exact-order ask/bid marketability semantics back into legacy open-price fills
- Fixed shadow rejection/liquidity cases now also freeze open-only `partial_fill_volume_cap` and zero-volume `no_volume` divergence evidence, so the suite no longer depends only on orderbook-spread-driven divergence
- Fixed shadow sell-side liquidity cases now also freeze sell-leg `partial_fill_volume_cap` and sell-leg `no_volume` divergence evidence, so open-only rejection/liquidity coverage is no longer buy-side-only
- Fixed shadow now also freezes sell-side bid-depth VWAP evidence and a standalone replace-gate assessment note, so depth-driven orderbook divergence is no longer buy-side-only and current replacement maturity has a single written checkpoint
- Fixed shadow intentional-divergence coverage now also includes single-symbol run-end `pending_proceeds` carry, multi-symbol same-day proceeds run-end cash split, a legacy `trade_function(df)` adapter-generated multi-symbol same-day proceeds run-end cash split where the final BBB sell still remains in `pending_proceeds` / `buying_power` at run end after `LegacySignalAdapter` rebuilds effective signals from raw frames with no prewritten `direction/score`, single-symbol settlement-lag two-day carry plus later settlement convergence, portfolio same-day proceeds settlement-lag runtime divergence plus final convergence, a partial-reuse settlement-mix portfolio row with both settled cash and `pending_proceeds`, a later partial-reuse mixed-source reentry that consumes both settled cash and `pending_proceeds`, a partial mixed-source settled-cash-precedence path, a same-day multi-order funding-chain slice where the second later buy inherits the first buy's mutated funding state, a legacy `trade_function(df)` adapter-generated same-day multi-order funding-chain slice where the same mutated state is preserved through exact-quantity passthrough order emission, a real top_n-generated same-day funding-chain slice where the second policy-generated later buy inherits the earlier buy's mutated funding state, a stacked pending-bucket partial-reuse path that preserves release-date consumption order before later settlement convergence, a legacy `trade_function(df)` adapter-generated pending-bucket-order slice, a legacy `trade_function(df)` adapter-generated settled-cash-precedence slice, a legacy `trade_function(df)` adapter-generated settlement-lag-runtime slice, a legacy `trade_function(df)` adapter-generated partial-reuse settlement-mix-runtime slice, a legacy `trade_function(df)` adapter-generated partial-reuse mixed-source-reentry slice where the later CCC buy still exposes and fully consumes `settled_cash + pending_proceeds`, a legacy `trade_function(df)` adapter-generated single-symbol ask-spread cash-limit slice, a legacy `trade_function(df)` adapter-generated single-symbol buy open-only volume-cap hold slice, a legacy `trade_function(df)` adapter-generated single-symbol buy zero-volume hold slice, a legacy `trade_function(df)` adapter-generated single-symbol sell bid-depth round-trip slice, and a legacy `trade_function(df)` adapter-generated single-symbol sell open-only volume-cap slice, alongside buy/sell `DAY` and `IOC` immediate expiry evidence, `FOK` full-or-kill expiry, and later-bar `GTC` resting-limit cross evidence, so replace-gate no longer depends only on price/liquidity divergence to expose core order-type / TIF runtime differences
- Fixed shadow parity coverage now also includes shared-liquidity-queue, sell-side position-limit, GTC resting-priority, and GTC replace-priority-reset slices alongside the earlier same-day proceeds / cash-chain partial-fill / rank-competition portfolio slices, so replace-gate evidence is no longer limited to one portfolio pattern, one guardrail type, or one control-order cut
- Fixed shadow parity coverage now also includes post-cancel stale-root replace rejection and post-cancel cancelled-leaf replace rejection, so terminal inactive-target evidence is no longer only frozen for `cancel` / `modify` actions while `replace` stays implicit
- Fixed shadow parity coverage now also includes post-cancel incompatible-target precedence and future-target precedence, so terminal target-resolution no longer collapses every late control request into `inactive_target`
- Fixed shadow parity coverage now also includes post-cancel missing-target and unsupported-target cancel rejection, so terminal target-kind evidence no longer stops at `inactive / incompatible / future` while `missing / unsupported` stay only in runtime contract text
- Fixed shadow parity coverage now also includes post-cancel future-target modify rejection, future-target replace rejection, missing-target modify rejection, missing-target replace rejection, unsupported-target modify rejection, unsupported-target replace rejection, future-unsupported crossover, future-incompatible crossover, future-incompatible modify precedence, and future-unsupported-incompatible cancel / modify / replace multi-branch evidence, so terminal target-resolution no longer relies on classification-order code alone for pure `future / missing / unsupported` action invariance or two-way precedence and now also freezes a closed pure `future_target` action matrix, a closed `missing / unsupported` target-kind × action matrix, plus a closed higher-order `unsupported > future > incompatible` action matrix across `cancel / replace / modify`
- Machine-readable shadow coverage contracts in `case_manifest.json` plus root-level `shadow_suite_manifest.json`, so fixed shadow coverage is no longer tracked only in README text; cash-runtime family, portfolio-runtime family, execution-runtime family, control-runtime family, exact-order broader cash-runtime family, exact-order broader portfolio-runtime family, exact-order broader execution-runtime family, exact-order broader bridge family, and exact-order generic multi-order family cases now all carry explicit contract kind/focus metadata
- Machine-readable shadow suite health contracts in `shadow_suite_manifest.json`, including case/comparison status counts, intentional-divergence reason summaries, bridge-gap reason summaries, cash-runtime contract closure counts/focus breakdown, portfolio-runtime contract closure counts/focus breakdown, execution-runtime contract closure counts/focus breakdown, control-runtime contract closure counts/focus breakdown, exact-order cash-runtime contract closure counts/focus breakdown, exact-order portfolio-runtime contract closure counts/focus breakdown, exact-order execution-runtime contract closure counts/focus breakdown, exact-order bridge contract closure counts/focus breakdown, and exact-order generic multi-order contract closure counts/focus breakdown
- Reproducible V1/V2 baseline cases in `projects/engine_v2/tests/baseline_cases.py` (now 53 cases covering same-day sell-proceeds reuse, run-end pending proceeds, configurable settlement lag, shared-bar liquidity queueing, side-specific pools, bid/ask price reference, multi-level depth VWAP, `FOK`, later-bar `GTC`, GTC replace, multi-revision GTC modify + cancel, same-day modify->replace crossover, cross-bar resting priority, cancel acknowledgement, active-leaf replacement-lineage stale-target ignores, explicit invalid/incompatible control-target rejection, same-day replace->cancel(new leaf), replacement-leaf priority reset, modify-preserved leaf priority, lineage-total replace residual, lineage-total replace->modify residual, in-place GTC modify, replacement lineage chains, mixed long/short forced-closeout chains, house-buffer-triggered long closeouts, maintenance-burden-ranked closeouts, locate-recall residual branches, and short borrow pricing tiers)
