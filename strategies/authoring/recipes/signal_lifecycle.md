# Signal lifecycle

Use this recipe to decide what a strategy hook should produce and what must stay in the framework.

## Author-owned stages

1. Build causal features from information available at the signal timestamp.
2. Produce aligned boolean entry and exit conditions.
3. Produce every numeric column referenced by `sort_spec`. A buy condition means candidate eligibility; a sort value controls same-day TopN priority, not position weight.
4. Pass conditions to the fixed runtime. A standard strategy returns them from `build_strategy_signals()`. A panel strategy calls `trading.signal_guardrails.finalize_signals()`.

Return the condition Series unchanged. Do not use `.astype(bool)` or rebuild them with a replacement index before the public guardrail: arbitrary strings can become truthy and an index rebuild can hide a misaligned signal. The guardrail accepts only bool, 0/1, or null values and requires the exact working-frame index.

The fixed `TemplateRuntime` normalizes and sorts each per-stock frame by `trade_date` before it calls the
rule/factor/fallback author hooks. Code outside that verified path must sort before `shift()`, `rolling()`, or
`pct_change()`. Whole-panel code must sort working groups by `stock_code`/`trade_date`, then restore every
input key, row order, and price value before it returns.

## Framework-owned stages

The framework converts raw entry and exit intent into the backtest lifecycle. It owns index and board timing filters, board membership, TopN allocation, next-bar tradability, suspension and volume checks, price-limit rules, holdings, cash, costs, fills, NAV, and portfolio risk scaling.

Timing and membership block new buys. They do not instruct the strategy to liquidate an existing holding. NAV and drawdown controls scale new exposure; they do not create an exit rule.

Do not write `direction`, `buy_signal_raw`, `sell_signal_raw`, `buy_signal`, `sell_signal`, or `next_up_limit_ok`. Do not reproduce a matching engine, position state machine, or next-open calculation in a strategy module.

## Panel contract

`build_panel_features()` receives the complete price panel and returns the same keys, row count, row order, and OHLCV values with feature columns added. It may sort a working copy for grouped calculations, but it must restore original order before returning.

`build_panel_signals()` may return the complete enriched panel or a key-preserving projection. Conditions must align exactly to the returned frame. Use the public `finalize_signals()` function for signal columns. The per-stock `trade_function()` remains a required fallback. The panel signal path requires a full price-panel source and `--override panel.use_signal_hook=true` (INI: `[panel] use_panel_signal_hook=1`; environment: `PRICE_PANEL_USE_PANEL_SIGNAL_HOOK=1`); otherwise the runner stays on the per-stock path.
