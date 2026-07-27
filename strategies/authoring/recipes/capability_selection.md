# Capability selection

Select only the capabilities required by the hypothesis. The registry is the machine-readable source for hooks, metadata, dependencies, and prerequisites.

## Decision map

- Use `time_series_rules` when every feature and condition can be computed from one stock's history. Leave `use_market_features=False`.
- Use `market_rank` when a rule needs a same-date cross-sectional rank or percentile. Return one causal source feature per stock; the framework builds rank, percentile, and count columns after joining the market.
- Use `market_breadth` when a rule needs a same-date aggregate such as a ratio, sum, median, or count. Return the per-stock source column; the framework performs the date aggregate.
- Use `market_passthrough` to inject extra source columns from the market-feature pass. It requires `market_rank` or `market_breadth`, because passthrough alone does not activate the market-feature layer.
- Use `index_timing` to block new buys by an index history signal.
- Use `board_membership` to restrict candidates to explicit board constituents.
- Use `board_timing` to block new buys by explicit board-index signals. It does not imply membership.
- Use `nav_risk` or `drawdown_risk` for engine-owned new-position scaling. Keep exits in the signal rules.
- Use the `panel` profile only when whole-market vectorization or cross-stock computation materially helps. `panel_features` and `panel_signals` are independent framework capabilities; the profile includes both by default so Codex can implement a complete fast path, but either hook can operate without calling the other.

For a feature-only panel scaffold, pass `--without-capability panel_signals`; for a signal-only scaffold,
pass `--without-capability panel_features`. At least one panel capability must remain.

## Required wiring

When any market rank or breadth capability is selected, set `use_market_features=True`, declare the matching specs, and return all declared source and passthrough columns from `build_market_features()`.

Every declared rank/aggregate source, output, and passthrough must use an author-owned derived column name.
`trade_date`, `stock_code`, OHLCV, standard signal columns, `next_up_limit_ok`, and framework-internal
`__...__` names are reserved because the market-feature attachment stage must never replace engine-owned data.
Copy a raw field into a derived name such as `mf_close_level` before ranking or aggregation.

`market_aggregate_specs[].agg` accepts `mean`, `sum`, `median`, `count`, `min`, `max`, or `std`.
Sources are coerced to numeric and pandas-style aggregates exclude `NaN`; `count` counts non-null source rows.
For a breadth ratio over every available row, emit explicit `0/1` values instead of leaving false observations
as `NaN`, otherwise the denominator becomes the date's non-null subset.

The framework may call the profile's per-stock feature engine while preparing market-feature sources, before
any `market_*` aggregate has been injected. Keep that base feature engine computable without aggregate output;
consume the injected market breadth in entry/exit rules or in a later stage that sees the enriched frame.

When board timing is enabled without membership, `board_index_codes` still cannot be empty. Membership and timing may share the same explicit board list but remain independent switches.

The timing runtimes load only their declared columns. Keep the scaffold defaults unless a timing formula needs another available source field; then update `index_timing_columns` or `board_timing_columns` together with the hook.

A `build_panel_signals()` hook is not automatically active. For CLI overrides use
`--override panel.use_signal_hook=true`; the equivalent INI key is `[panel] use_panel_signal_hook=1`, and the
environment key is `PRICE_PANEL_USE_PANEL_SIGNAL_HOOK=1`. A full price-panel source is also required. With the
switch off or without that source, execution uses the per-stock `trade_function()` fallback.

Do not enable a switch speculatively. An enabled switch with an empty spec, placeholder hook, or absent data source is a contract error, not a no-op.
