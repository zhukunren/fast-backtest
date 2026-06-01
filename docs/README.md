# Docs Index

This folder keeps the active project documentation. Historical reviews, reports, and superseded planning drafts are grouped in `docs/archive/README.md` so the main index stays focused on current guidance.

## Active Entry Points

- `docs/ACTIVE_ENTRYPOINTS.md` - Short daily entry map for current docs and verification commands.
- `docs/handbook.md` - Practical handbook for run flow, config, commands, output conventions, the strategy-local indicator rule, full-market cross-sectional rank precompute contract, the dedicated `[portfolio_signal_allocation]` config group for slot rotation and same-day candidate diversification including beginner-friendly concentration-reduction guidance, the current `signal_close` deferred-sell semantics, the `next_open` same-day candidate backfill semantics now aligned between slot-like engines and `broker`, the current capital-allocation / slot-semantics differences between slot-like engines and `broker`, the slot-like rolling `max_single_position_pct` semantics, and the `slot_broker` statement-output contract including synthetic risk orders/fills.
- `docs/architecture/CURRENT_ARCHITECTURE.md` - Current architecture map; treat this as the source of truth for code structure.
- `docs/architecture/PROJECT_STRUCTURE_REVIEW_2026-05-31.md` - Triage record for the 2026-05-31 structure review: documents which findings were accepted, which actions were completed, and which broad refactors remain deferred.
- `docs/architecture/PARQUET_PANEL_DATA_LAYER_PLAN_2026-05-29.md` - Active plan to reduce database maintenance cost by moving the V1 panel fast path to a local Parquet columnar dataset, while keeping MySQL `stock_daily_all` as migration/fallback input and preserving `build_panel_features(panel)` / `build_panel_signals(panel)` strategy hooks.
- `docs/architecture/PANEL_SUMMARY_TABLE_FASTPATH_PLAN_2026-05-28.md` - Active plan for the `stock_daily_all` panel fast path: summary-table panel preload, optional `build_panel_features(panel)` and `build_panel_signals(panel)` hooks, shared-memory panel cache for parallel `loky`, `[panel]` config, legacy `trade_function(df)` compatibility, benchmark tooling, rollout flags, and validation plan.
- `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md` - Repository slimness boundary: current bloat assessment, seven cleanup boundaries, and anti-bloat documentation rules.
- `docs/architecture/SLOT_BROKER_IMPLEMENTATION_PLAN_2026-04-16.md` - Active implementation plan for the new `slot_broker` mode: keep slot-level capital semantics while adding broker-style order/fill statements, Web order-ledger exposure, order-status semantics, the third-phase risk-order view, the real-strategy manual validation record, and the follow-up review fixes on slot-like single-position caps / rolling slot-equity cap semantics / Web ledger ordering.
- `docs/architecture/WEB_DAILY_HOLDINGS_REVIEW_PLAN_2026-04-17.md` - Active implementation plan for the Web daily-holdings review feature: strategy-library detail integration, richer holding fields, broker daily snapshot reuse, generic Web export parity, the follow-up holdings history table / CSV+Excel export UX, the broker-like daily account summary view with date selection, the later cost-basis / unrealized-vs-realized PnL enhancement, same-day execution-adjustment recap and stock/slot aggregate views, plus the later strict new-payload read path, non-empty-focus-date fix, invalid-cache prompt, exporter/cache refresh follow-up, scaled-share backfill fix, the final split between effective shares vs. original shares with a risk-scaling badge, the later summary de-duplication / strategy-library cache hardening round, and the newest ordinary-vs-pro display-mode simplification for lower cognitive load.
- `tools/README.md` - Tools overview and CLI quick reference for the repo-local helper scripts.
- Perf note: `python tools/perf_smoke.py` now does one warmup run by default before recording the measured sample, so the baseline check is less sensitive to Windows cold-cache noise; use `--warmup-runs 0` only when you explicitly want single-shot behavior.
- 2026-05-04 A/B upgrade note: price data now has an optional Parquet L2 cache (`PRICE_L2_CACHE=1`, `PRICE_L2_CACHE_DIR`, `PRICE_L2_CACHE_WRITE`) integrated with local OHLCV reads; MySQL OHLCV L2 requires explicit `PRICE_L2_MYSQL_MODE=write_through|read_stale`; lightweight price data-quality reports live in `core.data_quality`; JSONL run-event logging/summary helpers live in `core.run_events`; Web exposes `/api/run_events`; and `tools/hotpath_smoke.py` includes `parquet_l2_roundtrip`.
- 2026-05-04 tool entry update: `tools/ci_smoke.py` now runs curated gate by default; `tools/run_curated_regression.py --group gate` composes debt-boundary tests, Pydantic audit smoke, perf smoke, and hotpath smoke; `tools/data_quality_audit.py` is the explicit data-quality audit entry.
- 2026-05-30 panel data update: `tools/update_panel_cache.py` is the daily Parquet panel refresh entrypoint; default `main.py` now uses `[panel] source=auto` and prefers `data/panel_cache/stock_daily` when its manifest passes validation.
- 2026-06-01 structure-boundary cleanup: `core` no longer owns data-reader helpers or MySQL shared-cache construction; use `data.timing_readers` and `data.shared_price_cache` for those responsibilities. Config-dependent data readers require an explicit keyword-only `cfg`; tests/tools that intentionally inject a loader must spell `cfg=None, config_loader=...`. Timing/board caches are run-scoped through `BacktestContext` instead of module-level globals.
- 2026-06-01 quality-system update: use `tools/quality_gate.py` as the unified gate, `tools/real_backtest_acceptance_matrix.py` for fixed real-strategy/window/panel acceptance, `tools/strategy_static_check.py` for LLM/template strategy guardrails, and `tools/performance_budget.py` for structured performance budgets.
- `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` - Current maintainability execution plan and active cleanup boundary.
- `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md` - Technical-debt audit and phased remediation sequence under the current no-extra-complexity constraint, including the 2026-05-03 non-V2/non-AI recheck that downgraded test env/sample cleanup to helper usage rules, added the `_codex_run/` scratch ignore boundary, and the 2026-05-04 batch-runner/global-state cleanup plus debt gate/data-audit/perf/hotpath/price-cache refactor follow-up.
- `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md` - Formal rulebook for handling remaining structural debt.
- `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md` - Replacement-window implementation guide: baseline freeze, shadow run, rollout gates, and rollback.
- `docs/architecture/V1_CLI_EXIT_CODE_PLAN_2026-04-08.md` - V1 CLI exit-code hardening note: `python main.py` now exposes stable soft-failure exit codes while V2 CLI stays separate.
- `docs/architecture/README.md` - Grouped architecture index for active architecture docs and closed execution records.
- `docs/archive/README.md` - Archive index for historical reviews, reports, and superseded drafts.

## Domain Guides

- `docs/agent/README.md` - Agentization docs index: current phase/batch status, recommended reading order, and the canonical entrypoint for Codex-native implementation work.
- `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md` - Active hard rule for agentization work: document first, implement against the roadmap, and update progress/indexes every round.
- `docs/agent/RUNBOOK.md` - Current Codex runbook: recommended reading order, command order, write boundaries, artifact-reading sequence, the preferred `preflight -> offline-smoke -> validate/backtest` flow during Stage 1, and the guarded-promotion evidence workflow with default artifact auto-discovery, ambiguity guardrails, and explicit override refs.
- `docs/agent/CLI_CONTRACT.md` - Current `agent_runtime` CLI contract: supported commands, common JSON fields, the first `compare-runs` payload rules, validation/backtest precheck fast-fail semantics, and guarded promotion with structured `smoke / topn_slice / regression` evidence, explicit `evidence-ref`, default artifact auto-discovery fields, and ambiguity reporting.
- `docs/agent/MCP_CONTRACT.md` - Current `agent_runtime` MCP-style contract: minimal tool catalog, stdio JSON-RPC subset, the rule that MCP stays on top of the same runtime logic, shared validation/backtest error semantics, `promote_candidate`, and the promotion evidence/evidence-ref checklist with default artifact auto-discovery and ambiguity reporting.
- `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md` - Current strategy lifecycle boundary doc: responsibilities and promotion rules for `generated / validated / builtin`.
- `docs/agent/archive/DRY_RUN_2026-04-22.md` - Archived first dry-run note for the Codex-native path and follow-up verification of the `preflight` / `offline-smoke` fast path.
- `docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md` - Current freeze decision for the agentization track: freeze-by-default scope, allowed maintenance-only changes, and the exact triggers that justify resuming development.
- `docs/ai/CODEX_NATIVE_ROADMAP_2026-04-22.md` - Current three-stage agentization roadmap: short-term Codex-native repo, mid-term repo-local MCP/CLI runtime, and long-term sidecar agent service only after productization triggers appear.
- `docs/ai/README.md` - AI strategy generation workflow and Web-layer entrypoints.
- `docs/validation/README.md` - Validation documentation index.
- `docs/validation/pydantic.md` - Runtime/Pydantic validation guidance, including the Web strategy-library V2 API `{ ok, data, error, meta }` envelope and a pointer to Engine V2 `RuleProfileSpec` DSL validation.
- `docs/validation/v2_llm_generation_cases.json` - V2 signal+rule LLM generation acceptance cases used by `tools/v2_llm_generation_acceptance.py`.
- `docs/validation/strategy_validation.md` - Strategy validation protocol and report workflow.
- `projects/factor_research/README.md` - Standalone factor research project entrypoint.
- `projects/factor_research/factor_research_plan.md` - Factor-oriented research direction and experiment framing.
- `projects/factor_research/factor_subsystem_implementation_plan.md` - Independent factor subsystem implementation record and status tracker.
- `projects/factor_research/factor_strategy_prompt_templates.md` - Prompt templates for Codex / Claude Code factor and strategy workflows.
- `integrations/agent_runtime/README.md` - Stage-2 skeleton for the future canonical agent runtime namespace, migration principles, and the current transition CLI commands including `preflight` / `offline-smoke` / guarded `promote` with evidence checklist and default smoke/slice/regression artifact discovery.
- `integrations/openclaw/README.md` - Standalone OpenClaw integration surface: CLI bridge, strategy workflow, local HTTP adapter, and MCP design note.
- `integrations/openclaw/OPENCLAW_OPERATOR_GUIDE.md` - OpenClaw operator guide: recommended call order, prompt protocol, override rules, and trusted JSON fields.

## Replacement / V2 Track

- `projects/engine_v2/docs/README.md` - Compact current V2 docs index and status entrypoint.
- `projects/engine_v2/docs/ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md` - Active V2 root-project consumer cutover record: root default remains `run.engine=v2`, V1 rollback remains explicit through `RUN_ENGINE=v1` / `[run] engine=v1`, and the live V2 path uses `app/engine_v2_session_runner.py` with native Engine V2 request/result objects.
- `projects/engine_v2/docs/ENGINE_V2_NATIVE_PANEL_STRATEGY_IMPLEMENTATION_2026-05-31.md` - Active V2 native strategy implementation: LLM-template panel signals generate V2 intents directly, trading rules stay in RuleProfileSpec, and `tools/v2_signal_acceptance_matrix.py` / `tools/v2_native_rule_combo_matrix.py` validate tracked signal/rule template combinations.
- `projects/engine_v2/docs/ENGINE_V2_LLM_RULE_GENERATION_IMPROVEMENT_2026-05-31.md` - Active V2 LLM rule-generation improvement record: machine-readable capability registry / JSON override contract plus production `score_weighted_topn`, `pyramid_add`, `rebalance_to_target`, `risk_overlay_reduce`, hold-days exit, take-profit/stop-loss managed exits, trailing stop, same-symbol re-entry cooldown, V2-native rule combo validation, and signal+rule joint pipeline.
- `projects/engine_v2/docs/ENGINE_V2_PANEL_PRICE_FASTPATH_IMPLEMENTATION_2026-05-30.md` - Active V2 performance implementation: reuse the root panel / Parquet price layer in `app/engine_v2_session_runner.py` before falling back to per-symbol MySQL reads.
- `projects/engine_v2/docs/ENGINE_V2_GRID_REBALANCE_RULE_IMPLEMENTATION_2026-05-21.md` - Latest V2 rule-productization record for `cn_a_share_grid_v1` and `GridRebalancePortfolioPolicy`.
- `projects/engine_v2/docs/ENGINE_V2_AI_RULE_DSL_DESIGN_2026-05-20.md` - Current AI rule DSL boundary: AI emits constrained rule DSL, V2 compiler validates and lands production-safe rules.
- `projects/engine_v2/docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - Current V2 gate, allowed surfaces, and remaining caveats.
- `projects/engine_v2/docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - V2 change-control rule.
- `projects/engine_v2/docs/ARCHIVE_INDEX.md` - Historical V2 plan and audit index. Most completed shadow, execution split, test split, production IO/rollout contract, and debt-stop records now live under `projects/engine_v2/docs/archive/` and should not be treated as current facts.
## V3 Track

- `projects/engine_v3/README.md` - Frozen standalone V3 subproject overview: benchmark-first scope, independent boundary, implemented surface, and read order.
- `projects/engine_v3/docs/README.md` - Compact V3 docs index: current frozen entrypoints plus archive boundary.
- `projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md` - V3 master plan and single source of truth: goals, target architecture, phases, and current execution boundary.
- `projects/engine_v3/docs/ENGINE_V3_INCUBATION_STATUS_2026-04-12.md` - Frozen incubation checkpoint for the closed "manifest + contracts + fixture runtime + placeholder bridge/CLI" milestone.
- `projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md` - V3 hard workflow rule: every resumed round must be document-first, implemented against the document, progress-updated, and index-updated before the next round starts.
- `projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md` - Phase 0 benchmark freeze spec: real workloads, metrics, reproducibility rules, and acceptance gates.
- `projects/engine_v3/docs/archive/README.md` - Historical V3 Phase 0-4 round-note index. Archived phase plans should not be treated as current execution entrypoints.
Recommended reading order:

1. `docs/handbook.md` - Practical handbook (run chain, config, conventions, commands).
2. `docs/architecture/CURRENT_ARCHITECTURE.md` - Current architecture map.
3. `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` - Current active keep/defer execution plan.
4. `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md` - Technical-debt audit and phased remediation order.
5. `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md` - Formal structural-debt handling rules.
6. `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md` - Replacement-window implementation guide.
7. `docs/architecture/README.md` - Grouped architecture index and historical execution-record entry point.
8. `docs/agent/README.md` - Agentization docs index and current phase/batch status.
9. `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md` - Agentization hard workflow rule.
10. `docs/agent/RUNBOOK.md` - Current Codex runbook.
11. `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md` - Strategy lifecycle boundary doc.
12. `docs/ai/README.md` - AI strategy generation workflow.
13. `docs/validation/strategy_validation.md` - Strategy validation protocol and formal report workflow.
14. `projects/factor_research/factor_subsystem_implementation_plan.md` - Factor-domain implementation phases and current status.
15. `docs/archive/README.md` - Historical reviews, reports, and superseded planning drafts.

Notes:
- `docs/architecture/CURRENT_ARCHITECTURE.md` is the source of truth for current structure; use it before relying on historical execution notes.
- `docs/architecture/README.md` keeps active architecture docs separated from closed execution records.
- `docs/archive/README.md` keeps historical reviews, reports, and superseded drafts out of the active path.
- `docs/graphs/` contains historical snapshots and may lag; treat `docs/architecture/CURRENT_ARCHITECTURE.md` as the source of truth.
- 2026-04-04 这轮技术债清单的真假审计与批次顺序，统一记录在 `docs/architecture/TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md`；2026-05-03 非 V2 / 非 AI 复审后，测试 env/sample 两条不再作为独立清债主线，当前生效约束仍以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为准。
- 当前固定快速回归入口建议分三组维护：

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

- `tools/run_curated_regression.py` is the curated regression runner and the single source of truth for the fixed quick-regression groups; use `--group all` for the serial full pass and `--dry-run` to inspect the underlying pytest commands.
- Debt/audit/perf gate: use `python tools/run_curated_regression.py --group gate --dry-run` to inspect the exact debt-boundary, validation-audit, and perf commands before running them.
- `tests/test_documentation_contracts.py` 现冻结 `docs/README.md`、`docs/architecture/README.md` 与当前生效计划中的固定快速回归入口说明，避免索引与回归入口说明继续漂移。


