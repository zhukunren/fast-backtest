---
name: strategy-research
description: Create or repeatedly improve one deterministic V1 daily TopN rule strategy by editing the same module, running the repository backtest, and iterating until the user's fixed target is met. Use for rule-strategy generation, rule modification, backtest interpretation, and template A/B trials; not machine-learning training or prediction.
---

# Strategy Iteration

## Rule-only project boundary

This project produces deterministic rule strategies. Implement explicit causal
indicators, formulas, comparisons, rankings and entry/exit conditions. Do not
train or run machine-learning predictors, classifiers, regressors, fitted scoring
models, trees, boosting or neural networks, including online fitting. Training
before the backtest period does not make a predictive model admissible. Embedding
learned trees or weights in source, or marking their metadata as `rule`, does not
turn them into a rule strategy. Such attempts cannot count as qualified results.

Descriptive statistics such as volatility, correlation, beta or a historical
trend slope may inform explicit rules; they must not become a label-trained
return/win-probability predictor. Revising explicit rule parameters from backtest
feedback remains the normal authoring loop. Keep every strategy's formulas and
helper functions in its own module and never share derived results across strategies.
The product boundary is documented in `docs/PRODUCT_BOUNDARY.md` and `strategies/API.md`.

## Set Up

1. Inspect the worktree and preserve unrelated changes.
2. Convert the user's request into one fixed measurement contract: dates, data,
   universe, engine, costs, portfolio settings, metric definitions, thresholds,
   and the exact backtest command. Resolve material ambiguity before the first
   valid run; do not change this contract during iteration.
3. Continue a supplied strategy. Otherwise create exactly one module under
   `strategy_library/generated/`, using the requested comparison arm or
   `strategies/templates/iterative_template.py` as the standard interface.
4. Read `strategies/templates/FRAMEWORK_CAPABILITIES.md` for the complete capability
   map and the selected template's local data contract for the hook API. Use
   `strategies/templates/CAPABILITY_WIRING.md` for formula-free wiring when needed.
   Read formula-bearing examples, recipes or runtime source only for a selected
   capability or a concrete failure; do not preload the complete showcase.
5. Choose features, cross-sectional processing, market-state information and timing
   from the hypothesis and actual inputs. Briefly explain the choice and one
   applicable alternative in the existing description or initial explanation;
   if no alternative is usable, explain the input or mode limitation. Update the
   explanation only when the choice changes, without a separate log or approval.

### Choose capabilities from the hypothesis

Local and Web authoring follow the same selection principles. Honor explicit user
choices. No indicator family, ranking direction, cross-sectional transform,
market-state proxy or timing method is preferred or prohibited. The capability
map is an inventory, not a menu that every strategy must use or a ranked search
order. Formula examples demonstrate interfaces, not evidence for a new hypothesis.

Distinguish information scope from its role: stock history, same-date cross-section,
market aggregates and supplied reference inputs can inform selection, priority,
filtering or supported target weights. Market-state information need not become
a market-wide buy gate. No cross-sectional processing and no extra timing are valid
choices, but empty template switches are interface placeholders, not recommendations.
Use only the capabilities the hypothesis needs; do not add them to fill the map.

Check the selected engine/mode and the actual supplied inputs before enabling an
optional capability; registry availability does not prove data exists or is loaded.
The base OHLCV inputs do not restrict causal formulas to familiar technical
indicators, and do not imply that fundamental or other external inputs are supplied.
Query only relevant capabilities/fields and inspect their execution constraints.
In particular, `target_weight` rejects independent index/board timing hooks but
can use causal features from its supplied panel in `build_target_weights`;
`single` cannot treat one stock's history as a full market breadth sample.
Report missing inputs without changing the fixed data, universe or engine.

Custom cross-sectional formulas are not limited to the built-in operations.
For a panel feature that reads other stocks, declare `feature_scope="cross_section"`
and implement `_compute_panel_features(df)` through `compute_feature_batch`, or
`compute_features(PanelView) -> FeatureBatch` directly. Author-owned aligned output
columns reach signals without extra built-in declarations. Use
`CAPABILITY_WIRING.md` for the entrypoint and boundaries only when needed.
Keep same-date samples and historical windows causal; declare actual inputs and
apply the intended universe/eligibility mask explicitly. Do not assume an ordinary
eligibility column exists in the DataFrame; pass `panel.universe_eligible` from the
outer hook when needed. Any supplied framework eligibility column stays protected. Preserve
all input rows and return one-dimensional aligned outputs under unique names.
Feature code cannot read later framework-injected outputs; signals consume features.
Explicit graphs must declare dependencies, complete date scopes and required halo;
do not put cross-stock state in stock partitions. Complex formulas remain subject
to memory budgets, not an indicator whitelist. `single` and `fixed_rebalance` do
not acquire a full-panel feature hook by declaring this scope.

Framework cross-sections use only `cross_section_specs`, compiled into the existing
FeatureGraph date stage. `CrossSectionSpec` covers ranks, aggregates, normalization
and descriptive OLS/WLS exposure residuals. Defaults are uniform across execution;
select statistical variants explicitly. Reuse `CrossSectionSampleSpec` and
`cross_section_sample_mask` for custom samples. Retired declarations are rejected,
not translated. Consult the complete field contract in `CAPABILITY_WIRING.md`.
When requested, `--panel-debug-stock` projects one stock after full-panel computation;
it never narrows the universe or adds a performance target or mandatory backtest.

This selection step adds no mandatory comparison runs, candidate pool or pass
criteria. Keep the fixed command and same strategy; stop at the first valid run
that meets every user target.

## Loop

1. Freely rewrite the same strategy module. Strategy code owns causal features,
   signal intent, and candidate priority; the framework owns execution,
   tradability, portfolio state, costs, risk state, and NAV.
2. Run the same target command directly after each edit:

   ```powershell
   python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time <yyyymmdd> --end-time <yyyymmdd> [fixed options]
   ```

   A separate draft `check` is optional troubleshooting, not a prerequisite.
3. Read that run's `summary.json` first, including `metrics` and
   `diagnostics_summary`. The diagnostic sections cover selection/concentration,
   declared timing, recorded holding spans, and transaction costs. For a valid
   run, read other artifacts only when they are useful for the next edit. For an invalid run, inspect only
   the failed stage, relevant diagnostic, and the smallest necessary source.
4. Classify and continue:
   - **Invalid:** any compile, import, runtime, causality, schema, signal, or
     market-invariant failure. Fix the same module; its performance does not count.
   - **Unmet:** the run is valid but any fixed target misses. Separate observed
     facts from possible causes. Assess selection/portfolio, timing, holding/exit,
     and transaction-cost evidence before deciding what to change; keep the cause
     unresolved when evidence is insufficient. Briefly record the issue, evidence,
     intended edit, expected benefit and tradeoff in the existing description.
     Prefer edits addressing the main issue; explain necessary coupled changes.
     Then revise the same module and rerun the unchanged command.
   - **Passed:** the run is valid and every fixed target passes. Stop immediately
     and retain the current source and final run.

Missing or non-finite diagnostic values mean not collected, not zero. Framework
timing flags do not establish the effect of embedded market gates. Do not claim
timing contribution without comparison evidence, or mechanically add indicators,
ranks or market filters solely because targets were missed. When reusing a
feature or filter family, explain its fit to the current hypothesis; a different
strategy name does not demonstrate independent logic. Investigate turnover and
execution structure when costs matter, while preserving the fixed fee settings.
These observations are advisory: they add no mandatory comparison runs or pass
criteria, and never justify using invalid performance as evidence.

Do not preload or maintain candidate pools, campaigns, source hashes, mandatory
iteration notes, automatic rollback, promotion, or sealed validation. Enter a
formal validation workflow only when the user explicitly requests it.

## Finish

Report the strategy path, fixed command, final target metrics, and final output
directory. Do not present an invalid or unmet run as completion.
