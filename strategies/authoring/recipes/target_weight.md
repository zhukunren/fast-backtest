# Dynamic Target Weights

Use `target_weight_decision` only for an account-driven absolute-weight program.
It is not a variation of TopN selection and it must not be added to a normal
signal strategy after the fact.

## Supported Contract

The current runtime accepts these two result modes on one execution route:

```text
execution_mode=panel
portfolio_construction.mode=target_weight
portfolio.engine=target_weight
run.run_mode=curve | assess
after_close decision -> next official-session open execution -> T+1 settlement
```

`curve` projects the daily account equity curve. `assess` executes the same
target program and derives assessment segments from actual broker fills and
the marked account ledger; it does not synthesize a TopN signal assessment.

Use a complete Parquet daily panel. Implement `compute_features()` and either:

- set `allocation_method` to `equal_weight`, `score_weight`, or
  `inverse_volatility` with the required feature columns; or
- set `allocation_method="custom"` and implement
  `build_target_weights(context) -> Mapping[str, float] | None`.

The dynamic strategy must not define `compute_signals()`, `build_single_signals()`,
`sort_spec`, `top_n`, `portfolio_num_j`, or `portfolio_num_i`.

## Target Meaning

Each returned value is an absolute fraction of current account equity, not a
relative ranking score and not a weight that the framework will silently
normalize to full exposure.

- Return `{}` or all-zero weights to replace the current target with a
  liquidation target.
- Return `None` to publish no new target. The engine retains the prior target
  and any retryable intent.
- Return only non-negative finite weights for known symbols. Cash, maximum
  gross exposure, single-name caps, turnover, lots, fees, affordability and
  T+1 sellability remain engine-owned.
- Read `context.actual_weights` as the marked actual account and
  `context.last_target_weights` as the previous intended target. They are not
  interchangeable.

The context is a close snapshot. Do not access future bars, next-open prices,
broker internals, files, network data, or mutable global account state.

## Current Limits

The engine rejects NAV/drawdown overlays, `position_policy`, PIT auxiliary or
reference series, index/board timing or membership, signal grouping and
`position_size_method` overrides. It also rejects daily-volume participation
limits because final daily volume is not observable at the next open. Opening
availability and price-limit checks remain engine-owned.

Use the scaffold and executable reference instead of copying a TopN template:

```powershell
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode curve --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --capability target_weight_decision --runtime v1 --portfolio-engine target_weight --run-mode curve
python tools/codex_strategy.py compile --module strategy_library.generated.<name> --json
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20250102 --end-time 20250331 --target-weight-curve --override portfolio.max_single_position_pct=0.3
python tools/codex_strategy.py capabilities --runtime v1 --portfolio-engine target_weight --run-mode assess --id target_weight_decision --json
python tools/codex_strategy.py scaffold --name <name> --profile panel --capability target_weight_decision --runtime v1 --portfolio-engine target_weight --run-mode assess
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time 20250102 --end-time 20250331 --target-weight-assess --override portfolio.max_single_position_pct=0.3
```

`strategy_library/generated/target_weight_reference.py` is the smallest
executable reference. Inspect target, intent, fill, actual-position and daily
account artifacts after a run; do not treat target rows as realized holdings.
`--target-weight-curve` and `--target-weight-assess` are mutually exclusive;
each fixes its run mode and the same after-close/next-open/T+1 contract, and
rejects conflicting execution overrides. Strategy-specific concentration,
gross-exposure and cash limits remain explicit configuration choices. The `0.3`
override above matches the reference target. The Web catalog adapter for
`target_weight_reference` remains curve-only; `assess` is available through the
engine and CLI/programmatic route, not that Web reference.
