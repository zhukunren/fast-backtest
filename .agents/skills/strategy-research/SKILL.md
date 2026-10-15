---
name: strategy-research
description: Create or repeatedly improve one V1 daily TopN strategy by editing the same module, running the repository backtest, and iterating until the user's fixed target is met. Use for strategy generation, strategy modification, backtest interpretation, and template A/B trials.
---

# Strategy Iteration

## Set Up

1. Inspect the worktree and preserve unrelated changes.
2. Convert the user's request into one fixed measurement contract: dates, data,
   universe, engine, costs, portfolio settings, metric definitions, thresholds,
   and the exact backtest command. Resolve material ambiguity before the first
   valid run; do not change this contract during iteration.
3. Continue a supplied strategy. Otherwise create exactly one module under
   `strategy_library/generated/`, using the requested comparison arm or
   `strategies/templates/iterative_template.py` as the standard interface.
4. Read `strategies/templates/FRAMEWORK_CAPABILITIES.md` and the complete
   `strategies/templates/capability_showcase.py` before authoring so the agent
   can see the framework's available wiring. Treat the selected template's
   local data contract as the standard hook API. Read deeper runtime source or
   recipes only when the chosen strategy path or a specific failure requires it.
   The showcase is a reference, not a strategy to publish or benchmark.
5. Before writing the first formula, briefly explain whether extra timing is
   needed, why the chosen information fits the strategy hypothesis, and why it
   is preferable to one applicable alternative. Honor explicit user choices;
   if no alternative is usable, explain the input or mode limitation. Record
   the conclusion in the existing strategy description or initial explanation,
   and update it only when the choice changes. Do not add a separate log or
   approval step.

### Choose timing from the hypothesis

These equally valid references are optional, not a ranked list or a required
experiment matrix; other legal methods remain available:

- **No extra timing:** retain stock signals and portfolio rules when they
  already express the intended state; preserve execution constraints and costs.
- **Index trend:** describe an explicitly chosen index using its causal moving
  average or return history when the hypothesis depends on that market/style.
  Confirm the timing hook, symbol, fields and historical input first.
- **Market breadth:** aggregate the fraction of rising stocks or stocks above
  their own causal moving averages when broad participation matters. Keep the
  fixed universe and specify the denominator and missing-value treatment.
- **Volatility:** use stock-local historical return dispersion for contraction
  or expansion hypotheses; market aggregation requires the complete cross-section.
- **Activity:** compare volume with its own history when trading participation
  matters; market aggregation needs the complete cross-section, and amount
  requires a separately declared and available field.

Market breadth is neither a default nor prohibited. The showcase and existing
strategies demonstrate wiring, not evidence that their filters fit a new hypothesis.
Check the selected engine/mode and the actual supplied inputs before enabling an
optional capability; registry availability does not prove data exists or is loaded.
Query only relevant capabilities/fields and inspect their execution constraints.
In particular, `target_weight` rejects independent index/board timing hooks but
can use causal features from its supplied panel in `build_target_weights`;
`single` cannot treat one stock's history as a full market breadth sample.
Report missing inputs without changing the fixed data, universe or engine.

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
timing contribution without comparison evidence, or repeatedly add breadth
thresholds solely because return/drawdown targets were missed. When reusing a
market-filter family, explain its fit to the current hypothesis; a different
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
