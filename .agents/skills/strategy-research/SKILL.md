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
5. Batch independent required reads and reuse already-read, unchanged contracts.
   Once the required interfaces and capabilities are clear, implement the first
   version that satisfies the user's strategy requirements and run the fixed
   backtest. Do not browse pools of past generated strategies by default.
   Expand into `strategies/API.md`, `strategies/templates/AI_STRATEGY_CONTRACT.md`,
   recipes or runtime implementation only for a specific capability question,
   conflicting contract or actual failure. NAV/drawdown scaling is documented in
   `strategies/authoring/recipes/risk_controls.md`; it does not implement exits
   based on actual position cost. Report unsupported required behavior rather
   than silently substituting a different financial rule.

## Loop

1. Freely rewrite the same strategy module. Strategy code owns causal features,
   signal intent, and candidate priority; the framework owns execution,
   tradability, portfolio state, costs, risk state, and NAV.
2. Run the same target command directly after each edit:

   ```powershell
   python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time <yyyymmdd> --end-time <yyyymmdd> [fixed options]
   ```

   A separate draft `check` is optional troubleshooting, not a prerequisite.
3. Read that run's `summary.json` first. For a valid run, read other artifacts
   only when they are useful for the next edit. For an invalid run, inspect only
   the failed stage, relevant diagnostic, and the smallest necessary source.
4. Classify and continue:
   - **Invalid:** any compile, import, runtime, causality, schema, signal, or
     market-invariant failure. Fix the same module; its performance does not count.
   - **Unmet:** the run is valid but any fixed target misses. Revise the same
     module and rerun the unchanged command.
   - **Passed:** the run is valid and every fixed target passes. Stop immediately
     and retain the current source and final run.

Do not preload or maintain candidate pools, campaigns, source hashes, mandatory
iteration notes, automatic rollback, promotion, or sealed validation. Enter a
formal validation workflow only when the user explicitly requests it.

## Finish

Report the strategy path, fixed command, final target metrics, and final output
directory. Do not present an invalid or unmet run as completion.
