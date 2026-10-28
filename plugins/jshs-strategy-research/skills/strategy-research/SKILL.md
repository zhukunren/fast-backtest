---
name: strategy-research
description: Author or improve one daily TopN strategy in a complete JSHS checkout using a fixed backtest contract.
---

# Strategy Research

Use this skill only from the root of a complete JSHS checkout. Begin with
`$jshs-workspace-setup` when the workspace has not been verified.

## Set Up

1. Inspect the worktree and preserve unrelated changes.
2. Convert the request into one fixed measurement contract: date window, data
   identity, universe, engine, costs, portfolio settings, metric definitions,
   thresholds, and the exact backtest command. Resolve material ambiguity before
   the first valid run and do not change the contract during iteration.
3. Continue a supplied strategy when one exists. Otherwise create exactly one
   module under `strategy_library/generated/`, using the requested comparison
   arm or `strategies/templates/iterative_template.py` as the standard interface.
4. Read `strategies/templates/FRAMEWORK_CAPABILITIES.md` for the complete capability
   map and the selected template's data contract for the hook API. Use
   `strategies/templates/CAPABILITY_WIRING.md` for formula-free wiring when needed.
   Read formula-bearing examples, recipes or runtime source only for a selected
   capability or a concrete failure; do not preload the complete showcase.
   The bundled `references/panel_strategy_skeleton.py` is an interface example,
   not a strategy to publish or benchmark.
5. Choose features, cross-sectional processing, market-state information and timing
   from the hypothesis and actual inputs. Briefly explain the choice and one
   applicable alternative in the existing description or initial explanation;
   if no alternative is usable, explain the input or mode limitation. Update the
   explanation only when the choice changes, without a separate log or approval.

## Choose Capabilities From the Hypothesis

Local and Web authoring follow the same selection principles. Honor explicit user
choices. No indicator family, ranking direction, cross-sectional transform,
market-state proxy or timing method is preferred or prohibited. The capability
map is an inventory, not a recommended combination or a ranked search order.
Formula examples demonstrate interfaces, not evidence for a new hypothesis.
No cross-sectional processing and no extra timing are valid choices; empty
template switches are interface placeholders, not recommendations.

Distinguish information scope from its role in selection, priority, filtering or
supported target weights. Market-state information need not become a market-wide
buy gate. Confirm engine/mode support and actual inputs; registry availability
does not prove data is supplied. Base OHLCV does not restrict formulas to familiar
technical indicators or imply external data exists. `single` cannot supply a full
market cross-section; `target_weight` rejects independent index/board timing hooks
but can use the supplied panel in `build_target_weights`. Report missing inputs
without changing the fixed data, universe or engine. These choices add no mandatory
comparison runs, candidate pool or pass criteria.

Custom cross-sectional formulas are not limited to the built-in operations.
Declare `feature_scope="cross_section"` and use a DataFrame feature hook through
`compute_feature_batch`, or `compute_features(PanelView) -> FeatureBatch` directly.
Author-owned aligned outputs reach subsequent decisions without extra built-in declarations. Read `strategies/templates/CAPABILITY_WIRING.md` when needed.
Use causal same-date samples and history, verify actual inputs, explicitly apply
the intended universe/eligibility mask, and fill results back to every original row.
Do not assume the DataFrame has an ordinary eligibility column; pass the mask from
the outer `panel.universe_eligible` if required. Supplied framework eligibility
columns remain protected. Do not overwrite framework outputs or read later injected columns
from features. Explicit graphs declare real dependencies, date scope and halo;
cross-stock state cannot run in stock partitions. Preserve resource budgets and
do not claim automatic parallelism. `single` and `fixed_rebalance` do not support
this full-panel feature entry. These choices add no runs or pass criteria.

Framework cross-sections use only `cross_section_specs`, compiled into the existing
FeatureGraph date stage. `CrossSectionSpec` covers ranks, aggregates, normalization
and descriptive OLS/WLS exposure residuals. Defaults are uniform across execution;
select statistical variants explicitly. Reuse `CrossSectionSampleSpec` and
`cross_section_sample_mask` for custom samples. Retired declarations are rejected,
not translated. Consult the complete field contract in `CAPABILITY_WIRING.md`.
When requested, `--panel-debug-stock` projects one stock after full-panel computation;
it never narrows the universe or adds a performance target or mandatory backtest.

## Iteration Loop

1. Revise the same strategy module. Strategy code owns causal features, signal
   intent, and candidate priority. The framework owns execution, tradability,
   portfolio state, costs, risk state, and NAV.
2. Run the unchanged target command after every edit:

```powershell
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time <yyyymmdd> --end-time <yyyymmdd> [fixed options]
```

3. Read that run's `summary.json` first, including `metrics` and
   `diagnostics_summary`. For a valid run, inspect other
   artifacts only when they help the next edit. For an invalid run, inspect the
   failed stage, its diagnostic, and the smallest necessary source.
4. Classify each run:
   - **Invalid:** compile, import, runtime, causality, schema, signal, or market
     invariant failure. Fix the same module; its performance does not count.
   - **Unmet:** the run is valid but any fixed target misses. Distinguish observed
     selection/portfolio, timing, holding/exit and cost evidence from possible causes.
     Briefly explain the main issue and intended edit in the existing description;
     revise the same module and rerun the unchanged command. Do not mechanically
     add indicators, ranks or market filters solely because targets were missed.
   - **Passed:** the run is valid and every fixed target passes. Stop and retain
     the current source and final run.

Missing diagnostics mean not collected, not zero. Timing switches do not measure
embedded market gates or establish timing contribution. A changed strategy name
does not establish independent logic. These observations add no mandatory runs.

Do not create candidate pools, campaigns, source hashes, mandatory iteration
notes, automatic rollback, promotion, or sealed validation for the ordinary
workflow. Enter formal validation only when the user explicitly asks for it.

## Required Gates For Framework Changes

When changing a strategy template, scaffold, authoring capability, public strategy
API, static checker, or Codex authoring tool, run:

```powershell
python tools/llm_authoring_gate.py
python tools/perf_smoke.py
```

Add `python tools/hotpath_smoke.py` when the change touches hot paths, market
slicing, caches, state machines, NAV, batch scheduling, or panel execution. A
generated strategy's ordinary iteration is validated by its fixed target
backtest; it does not require a performance smoke unless shared framework code
changed.

## Open-Source Hygiene

Keep `.env`, credentials, local data, `output/`, and private run artifacts out
of commits. Check the public release boundary before sharing the repository. A
backtest result is not investment advice and must be independently validated.

## Finish

Report the strategy path, fixed command, final target metrics, and final output
directory. Never present an invalid or unmet run as completion.
