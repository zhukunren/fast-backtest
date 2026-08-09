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
4. Read the selected template's local data contract as the hook API. Load
   additional capabilities or framework source only when the chosen strategy path
   or a concrete failure requires it. The bundled `references/panel_strategy_skeleton.py`
   is an interface example, not a strategy to publish or benchmark.

## Iteration Loop

1. Revise the same strategy module. Strategy code owns causal features, signal
   intent, and candidate priority. The framework owns execution, tradability,
   portfolio state, costs, risk state, and NAV.
2. Run the unchanged target command after every edit:

```powershell
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time <yyyymmdd> --end-time <yyyymmdd> [fixed options]
```

3. Read that run's `summary.json` first. For a valid run, inspect other
   artifacts only when they help the next edit. For an invalid run, inspect the
   failed stage, its diagnostic, and the smallest necessary source.
4. Classify each run:
   - **Invalid:** compile, import, runtime, causality, schema, signal, or market
     invariant failure. Fix the same module; its performance does not count.
   - **Unmet:** the run is valid but any fixed target misses. Revise the same
     module and rerun the unchanged command.
   - **Passed:** the run is valid and every fixed target passes. Stop and retain
     the current source and final run.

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
