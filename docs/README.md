# Docs Index

This folder keeps the active project documentation. Historical reviews, reports, and superseded planning drafts are grouped in `docs/archive/README.md` so the main index stays focused on current guidance.

## Active Entry Points

- `docs/handbook.md` - Practical handbook for run flow, config, commands, and output conventions.
- `docs/architecture/CURRENT_ARCHITECTURE.md` - Current architecture map; treat this as the source of truth for code structure.
- Perf note: `python tools/perf_smoke.py` now does one warmup run by default before recording the measured sample, so the baseline check is less sensitive to Windows cold-cache noise; use `--warmup-runs 0` only when you explicitly want single-shot behavior.
- `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` - Current maintainability execution plan and active cleanup boundary.
- `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md` - Technical-debt audit and phased remediation sequence under the current no-extra-complexity constraint.
- `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md` - Formal rulebook for handling remaining structural debt.
- `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md` - Replacement-window implementation guide: baseline freeze, shadow run, rollout gates, and rollback.
- `docs/architecture/README.md` - Grouped architecture index for active architecture docs and closed execution records.
- `docs/archive/README.md` - Archive index for historical reviews, reports, and superseded drafts.

## Domain Guides

- `docs/ai/README.md` - AI strategy generation workflow and Web-layer entrypoints.
- `docs/validation/README.md` - Validation documentation index.
- `docs/validation/strategy_validation.md` - Strategy validation protocol and report workflow.
- `docs/factor_research_plan.md` - Factor-oriented research direction and experiment framing.
- `docs/factor_subsystem_implementation_plan.md` - Independent factor subsystem implementation record and status tracker.
- `docs/factor_strategy_prompt_templates.md` - Prompt templates for Codex / Claude Code factor and strategy workflows.

## Replacement / V2 Track

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md` - Future-looking destructive redesign target; not the active execution plan.
- `projects/engine_v2/docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - V2 change-control rule: document first, implement against the document, update progress continuously, then commit before the next mainline.
- `projects/engine_v2/docs/ENGINE_V2_ORDER_INTERACTION_QUEUE_PLAN_2026-04-07.md` - Latest completed V2 mainline record: active-leaf-only replacement-lineage control semantics and queue interaction freeze.
- `projects/engine_v2/docs/ENGINE_V2_PRIORITY_PROVENANCE_PLAN_2026-04-08.md` - Latest completed V2 mainline record: queue-priority provenance across replacement lineages and broker-report exposure.
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md` - Recommended next-step order after Phase 3: keep Phase 4 deferred unless shadow diff produces concrete forced-closeout evidence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_PENDING_BUCKET_ORDER_PLAN_2026-04-12.md` - Latest completed V2 supporting note: extend fixed-shadow intentional-divergence coverage from the legacy `trade_function(df)` top_n funding-chain path into a real legacy adapter-generated pending-bucket release-order path, so the same complex cash-runtime blind spot still freezes even when raw shadow frames no longer prewrite `direction/score`.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_INPUT_PLAN_2026-04-12.md` - Previous completed V2 supporting note: extend fixed-shadow intentional-divergence coverage from the policy-generated top_n funding-chain path into a real legacy `trade_function(df)` -> `LegacySignalAdapter` input path, so the same blind spot still freezes even when raw shadow frames no longer prewrite `direction/score`.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_TOPN_FUNDING_CHAIN_PLAN_2026-04-11.md` - Previous completed V2 supporting note: extend fixed-shadow intentional-divergence coverage from fixed-order same-day funding-chain continuity into a real `TopNEqualWeightPortfolioPolicy` top_n-generated path, so the second policy-generated later buy now freezes the mutated funding state left by the first buy.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_SAME_DAY_MULTI_ORDER_FUNDING_CHAIN_PLAN_2026-04-11.md` - Earlier completed V2 supporting note: extend fixed-shadow intentional-divergence coverage from partial mixed-source settled-cash precedence into same-day multi-order funding-chain continuity, so the second later buy now freezes the mutated funding state left by the first buy.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLED_CASH_PRECEDENCE_PLAN_2026-04-11.md` - Previous completed V2 supporting note: extend fixed-shadow intentional-divergence coverage from pending-bucket release order into partial mixed-source `settled_cash -> pending_proceeds` consumption precedence, so later buys now freeze source priority as well as later convergence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_PENDING_BUCKET_ORDER_PLAN_2026-04-11.md` - Earlier completed V2 supporting note: extend fixed-shadow intentional-divergence coverage from mixed-source reentry into stacked pending-bucket release-order consumption, so later settlement-day cash timing now freezes alongside the later buy.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_MIXED_SOURCE_REENTRY_PLAN_2026-04-11.md` - Earlier completed V2 supporting note: extend fixed-shadow intentional-divergence coverage from a visible settlement-mix row into a hidden fill-time mixed-source reentry path, so later buys now freeze how `settled_cash + pending_proceeds` are consumed before convergence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLEMENT_MIX_RUNTIME_PLAN_2026-04-11.md` - Earlier completed V2 supporting note: extend fixed-shadow intentional-divergence coverage into partial-reuse portfolio settlement-mix runtime, so intermediate `cash + pending_proceeds` split and final settlement convergence now freeze on one multi-symbol rotation slice.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-11.md` - Earlier completed V2 supporting note: extend fixed-shadow intentional-divergence coverage into portfolio settlement-lag runtime, so intermediate ledger divergence and final settlement convergence now freeze on one multi-symbol rotation slice.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-10.md` - Previous completed V2 supporting note: extend fixed-shadow intentional-divergence coverage into settlement-lag ledger runtime, so multi-day `pending_proceeds` carry and later settlement convergence now freeze as one fixed path.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_CASH_RUNTIME_PLAN_2026-04-10.md` - Earlier completed V2 supporting note: extend fixed-shadow intentional-divergence coverage into multi-symbol same-day proceeds portfolio cash runtime, so execution parity and run-end cash-state split now freeze side by side on one rotation slice.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_PLAN_2026-04-10.md` - Earlier completed V2 supporting note: extend fixed-shadow intentional-divergence coverage into run-end `pending_proceeds` cash runtime, so a minimal cash-state split now freezes as fixed evidence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_DAY_LIMIT_RUNTIME_PLAN_2026-04-10.md` - Earlier completed V2 supporting note: extend fixed-shadow intentional-divergence coverage into buy/sell `DAY` single-bar limit-expiry runtime, so side-specific ask/bid marketability contracts now freeze as fixed evidence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_IOC_RUNTIME_PLAN_2026-04-10.md` - Earlier completed V2 supporting note: extend fixed-shadow intentional-divergence coverage into buy/sell `IOC` immediate-expiry runtime, so side-specific ask/bid marketability contracts now freeze as fixed evidence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ORDER_TYPE_TIF_RUNTIME_PLAN_2026-04-10.md` - Previous completed V2 supporting note: extend fixed-shadow intentional-divergence coverage into `FOK` insufficient-depth expiry and later-bar `GTC` limit-cross runtime, so order-type / TIF execution contracts now freeze as fixed evidence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_HIGHER_ORDER_MULTIBRANCH_ACTION_MATRIX_PLAN_2026-04-10.md` - Earlier completed V2 supporting note: close higher-order post-cancel `future + unsupported + incompatible` action-matrix coverage so the three-stage `unsupported > future > incompatible` contract now freezes across `cancel / replace / modify`.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_FUTURE_TARGET_ACTION_MATRIX_PLAN_2026-04-10.md` - Previous completed V2 supporting note: close pure `future_target` action-matrix coverage so `future_target` now also freezes across `cancel / replace / modify`.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_CLOSURE_PLAN_2026-04-10.md` - Earlier completed V2 supporting note: close fixed-shadow terminal pure target-kind action-matrix coverage so `missing_target` and `unsupported_target` now both freeze across `cancel / replace / modify`.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_ACTION_MATRIX_PLAN_2026-04-10.md` - Earlier completed V2 supporting note: extend fixed-shadow terminal pure target-kind action-matrix coverage so `missing_target` on `replace` and `unsupported_target` on `modify` also freeze as fixed post-cancel parity evidence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_MULTIBRANCH_PLAN_2026-04-10.md` - Earlier completed V2 supporting note: extend fixed-shadow terminal multi-branch crossover coverage so three-stage `unsupported > future > incompatible` and modify-action `future > incompatible` also freeze as fixed post-cancel parity evidence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_CROSSOVER_PLAN_2026-04-10.md` - Earlier completed V2 supporting note: extend fixed-shadow terminal target-resolution crossover coverage so `unsupported > future` and `future > incompatible` also freeze as fixed post-cancel parity evidence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_KIND_PLAN_2026-04-10.md` - Earlier completed V2 supporting note: extend fixed-shadow terminal target-kind coverage so `missing_target` and `unsupported_target` also freeze as post-cancel parity evidence.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_PRECEDENCE_PLAN_2026-04-09.md` - Previous completed V2 supporting note: extend fixed-shadow terminal target-resolution precedence so `future_target` and `incompatible_target` do not collapse into `inactive_target` after post-cancel terminal branches.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_BOUNDARY_PLAN_2026-04-09.md` - Earlier completed V2 supporting note: extend fixed-shadow terminal target-boundary evidence so post-cancel stale-root and cancelled-leaf `replace` requests also freeze as inactive-target rejection parity.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_POST_CANCEL_TARGET_RESOLUTION_PLAN_2026-04-09.md` - Latest completed V2 supporting note: add fixed-shadow parity evidence for post-cancel stale-root inactive-target rejection and post-cancel inactive-leaf control rejection.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_MIXED_LINEAGE_CANCEL_RUNTIME_PLAN_2026-04-09.md` - Latest completed V2 supporting note: add fixed-shadow parity evidence for same-day `modify -> replace -> cancel(new leaf)` and `replace -> modify(active leaf) -> cancel` residual continuation.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_MIXED_LINEAGE_RUNTIME_PLAN_2026-04-09.md` - Latest completed V2 supporting note: add fixed-shadow parity evidence for same-day `modify -> replace` crossover and `replace -> modify(active leaf)` residual continuation.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LINEAGE_RUNTIME_PLAN_2026-04-09.md` - Latest completed V2 supporting note: add fixed-shadow parity evidence for stale ancestor `modify` ignore and multi-replace lineage continuation.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_STALE_LINEAGE_PLAN_2026-04-09.md` - Completed V2 supporting note: add fixed-shadow parity evidence for stale ancestor `cancel` ignore and competing stale `replace` ignore, and teach the repo-local fixed-order V1 bridge the minimum stale-lineage helper.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_RUNTIME_PLAN_2026-04-09.md` - Completed V2 supporting note: fix repo-local fixed-order V1 bridge same-day control timing and add fixed-shadow parity evidence for same-day `replace -> cancel(new leaf)` and multi-revision `modify -> cancel`.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_EVENT_PLAN_2026-04-09.md` - Completed V2 supporting note: add fixed-shadow parity evidence for GTC cancel acknowledgement and in-place modify acknowledgement, and freeze a minimal `events` diff section.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_ORDER_PLAN_2026-04-09.md` - Completed V2 supporting note: add fixed-shadow parity evidence for GTC resting-priority queue and replacement-leaf priority reset.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXECUTION_GUARDRAILS_PLAN_2026-04-09.md` - Latest completed V2 supporting note: add fixed-shadow parity evidence for shared bar liquidity queue and sell-side position-limit partial fill.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_BLINDSPOTS_PLAN_2026-04-09.md` - Latest completed V2 supporting note: add fixed-shadow parity evidence for same-day multi-order cash-chain partial fill and multi-symbol rank competition.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_MULTI_SYMBOL_PROCEEDS_PLAN_2026-04-08.md` - Latest completed V2 supporting note: extend fixed shadow with a minimal multi-symbol same-day proceeds parity slice and a repo-local broker bridge.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md` - Current V2 stage-assessment note: summarize what the 68-case fixed shadow suite covers, what still remains out of scope, and why V2 is not yet ready to replace V1.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_SELL_BID_DEPTH_CASE_PLAN_2026-04-08.md` - Completed V2 supporting note: extend fixed shadow coverage with a sell-side bid-depth VWAP divergence case and freeze a written replace-gate checkpoint.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_SELL_LIQUIDITY_CASE_PLAN_2026-04-08.md` - Latest completed V2 supporting note: extend fixed shadow coverage with sell-side open-only `partial_fill_volume_cap` and `no_volume` divergence cases while Phase 4 stays deferred.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REJECTION_LIQUIDITY_CASE_PLAN_2026-04-08.md` - Latest completed V2 supporting note: extend fixed shadow coverage with open-only `partial_fill_volume_cap` and zero-volume `no_volume` divergence cases while Phase 4 stays deferred.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_V1_BRIDGE_PLAN_2026-04-08.md` - Latest completed V2 supporting note: lift the repo-local V1 bridge from summary-only payloads to minimal structured `orders` / `fills` / `rejections` / `ledger` facts.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_SUITE_STATUS_PLAN_2026-04-08.md` - Latest completed V2 supporting note: freeze suite health statuses plus divergence and bridge-gap reason summaries.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_COVERAGE_MANIFEST_PLAN_2026-04-08.md` - Latest completed V2 supporting note: freeze fixed-shadow coverage contracts and write a root-level suite manifest.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_BRIDGE_GAP_PLAN_2026-04-08.md` - Latest completed V2 supporting note: freeze unsupported-section V1 bridge gaps and extend fixed shadow coverage.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REASON_EVIDENCE_PLAN_2026-04-08.md` - Latest completed V2 supporting note: freeze reason/evidence contracts for fixed intentional-divergence shadow cases.
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASE_EXPANSION_PLAN_2026-04-08.md` - Latest completed V2 supporting note: expand fixed shadow cases with orderbook-driven intentional-divergence evidence while Phase 4 stays deferred.
- `projects/engine_v2/docs/ENGINE_V2_DIFF_DRIVEN_PAYLOAD_PLAN_2026-04-08.md` - Latest completed V2 implementation note for Phase 3: diff-driven broker-report / replay / orderbook payload hardening for CLI shadow diagnostics.
- `projects/engine_v2/docs/ENGINE_V2_CLI_SHADOW_PLAN_2026-04-08.md` - Latest completed V2 implementation note for Phase 2: repo-local CLI-only `v2_shadow` adapter, selector, and diff artifacts.
- `projects/engine_v2/docs/ENGINE_V2_CONTROL_ORDER_CORRECTNESS_PLAN_2026-04-08.md` - Completed V2 implementation note for Phase 0: reject truly invalid/incompatible control targets while preserving stale-lineage ignore.
- `projects/engine_v2/docs/ENGINE_V2_RESIDUAL_QUANTITY_POLICY_PLAN_2026-04-08.md` - Latest completed V2 implementation note for Phase 1: freeze multi-leaf residual ownership as lineage-total quantity.
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md` - Standalone V2 subproject plan rooted at `projects/engine_v2/`.
- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md` - V1/V2 baseline registry and difference-attribution note.
- V2 当前已补 bid/ask price reference、多档 orderbook depth、`Order.limit_price` + `LIMIT/IOC/FOK/GTC`、pending GTC cancel/replace/modify、same-day modify->replace crossover、replacement lineage active-leaf-only cancel/replace/modify 语义、显式 `OrderEvent` cancel/replace/modify ack、跨 bar priority / replace lineage 审计、replacement / modify priority provenance 投影、invalid / incompatible control-target 显式 rejection hardening、lineage-total residual quantity ownership、execution replay flatten payload、带 lineage/liquidity/closeout gap / residual explanation / priority provenance 扁平字段的 `broker_report` 视图、repo-local CLI-only `v2_shadow` selector / fixed shadow cases / JSON diff artifact、maintenance-burden 排序与 mixed long/short forced-closeout chain 诊断，以及 53 个 baseline cases。
- 当前 fixed shadow suite 已扩到 68 个 case，其中 expected-parity 为 42、intentional-divergence 为 26；expected-parity 已覆盖 same-day proceeds、same-day cash-chain partial fill、rank competition、shared bar liquidity queue、sell-side position-limit partial fill、GTC resting-priority queue、GTC replacement-leaf priority-reset、GTC cancel acknowledgement、GTC modify-in-place、GTC modify-then-replace-same-day、GTC modify-replace-cancel-same-day、GTC replace-modify-residual、GTC replace-modify-cancel-residual、GTC replace-cancel-stale-root-rejected、GTC replace-cancel-stale-root-replace-rejected、GTC replace-cancel-incompatible-stale-root-replace-rejected、GTC post-cancel-future-target-cancel-rejected、GTC post-cancel-future-target-modify-rejected、GTC post-cancel-future-target-replace-rejected、GTC post-cancel-future-unsupported-target-cancel-rejected、GTC post-cancel-future-incompatible-target-replace-rejected、GTC post-cancel-future-incompatible-target-modify-rejected、GTC post-cancel-future-unsupported-incompatible-target-cancel-rejected、GTC post-cancel-future-unsupported-incompatible-target-modify-rejected、GTC post-cancel-future-unsupported-incompatible-target-replace-rejected、GTC post-cancel-missing-target-cancel-rejected、GTC post-cancel-missing-target-modify-rejected、GTC post-cancel-missing-target-replace-rejected、GTC post-cancel-unsupported-target-cancel-rejected、GTC post-cancel-unsupported-target-modify-rejected、GTC post-cancel-unsupported-target-replace-rejected、GTC replace-modify-cancel-inactive-leaf-rejected、GTC replace-modify-cancel-inactive-leaf-replace-rejected、GTC replace-then-cancel-new-leaf、GTC multi-modify-then-cancel、GTC stale-cancel-ignored、GTC stale-competing-replace-ignored、GTC stale-modify-ignored 与 GTC multi-replace-chain 39 类最小 parity blind-spot slice，而 intentional-divergence 已覆盖 single-symbol run-end `pending_proceeds` carry、multi-symbol same-day proceeds run-end cash split、single-symbol settlement-lag two-day carry + later settlement convergence、portfolio same-day proceeds settlement-lag runtime divergence + final convergence、portfolio partial-reuse settlement-mix divergence + final convergence、portfolio partial-reuse mixed-source reentry divergence + final convergence、portfolio partial-reuse settled-cash-precedence divergence + final convergence、same-day multi-order funding-chain divergence + final convergence、multi-symbol top_n same-day funding-chain divergence + final convergence、legacy trade_function adapter-generated top_n same-day funding-chain divergence + final convergence、portfolio partial-reuse pending-bucket-order divergence + final convergence、legacy trade_function adapter-generated same-day proceeds pending-bucket-order divergence + final convergence、buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime。
- 当前推荐的 V2 后续顺序已推进到“Phase 0/1/2/3 完成、Phase 4 deferred”；只有当 CLI shadow 提供明确的 forced-closeout / house-rule 差异证据时，才重开更复杂的状态空间。

## V3 Track

- `projects/engine_v3/README.md` - Standalone V3 subproject overview: benchmark-first scope, independent boundary, and read order.
- `projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md` - V3 master plan and single source of truth: goals, target architecture, phases, and current execution boundary.
- `projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md` - V3 hard workflow rule: every round must be document-first, implemented against the document, progress-updated, and index-updated before the next round starts.
- `projects/engine_v3/docs/ENGINE_V3_PHASE1_CONTRACTS_SKELETON_PLAN_2026-04-11.md` - Current V3 round note: define the minimal `StrategyIR / ResearchRequest / ResearchResult` contract surface before any data plane or kernel work.
- `projects/engine_v3/docs/ENGINE_V3_PHASE0_BASELINE_SAMPLING_PLAN_2026-04-11.md` - Previous V3 round note: sample the first formal environment report plus W1/W3 V1 baselines from the frozen manifests.
- `projects/engine_v3/docs/ENGINE_V3_PHASE0_MANIFEST_FREEZE_PLAN_2026-04-11.md` - Earlier V3 round note: seed Phase 0 workload/dataset manifests from existing repo evidence, mark `offline_smoke` as negative control only, and prepare the first real baseline batch.
- `projects/engine_v3/docs/ENGINE_V3_STANDALONE_PROJECT_PLAN_2026-04-11.md` - Current V3 implementation plan with target architecture, phase gates, and bridge boundaries.
- `projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md` - Phase 0 benchmark freeze spec: real workloads, metrics, reproducibility rules, and acceptance gates.

Recommended reading order:

1. `docs/handbook.md` - Practical handbook (run chain, config, conventions, commands).
2. `docs/architecture/CURRENT_ARCHITECTURE.md` - Current architecture map.
3. `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` - Current active keep/defer execution plan.
4. `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md` - Technical-debt audit and phased remediation order.
5. `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md` - Formal structural-debt handling rules.
6. `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md` - Replacement-window implementation guide.
7. `docs/architecture/README.md` - Grouped architecture index and historical execution-record entry point.
8. `docs/ai/README.md` - AI strategy generation workflow.
9. `docs/validation/strategy_validation.md` - Strategy validation protocol and formal report workflow.
10. `docs/factor_subsystem_implementation_plan.md` - Factor-domain implementation phases and current status.
11. `docs/archive/README.md` - Historical reviews, reports, and superseded planning drafts.

Notes:
- `docs/architecture/CURRENT_ARCHITECTURE.md` is the source of truth for current structure; use it before relying on historical execution notes.
- `docs/architecture/README.md` keeps active architecture docs separated from closed execution records.
- `docs/archive/README.md` keeps historical reviews, reports, and superseded drafts out of the active path.
- `docs/graphs/` contains historical snapshots and may lag; treat `CURRENT_ARCHITECTURE.md` as the source of truth.
- 2026-04-04 这轮技术债清单的真假审计与批次顺序，统一记录在 `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md`；当前生效约束仍以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为准。
- 当前固定快速回归入口建议分三组维护：

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

- `tools/run_curated_regression.py` is the curated regression runner and the single source of truth for the fixed quick-regression groups; use `--group all` for the serial full pass and `--dry-run` to inspect the underlying pytest commands.
- `tests/test_documentation_contracts.py` 现冻结 `docs/README.md`、`docs/architecture/README.md` 与当前生效计划中的固定快速回归入口说明，避免索引与回归入口说明继续漂移。
