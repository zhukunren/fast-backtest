# Strategy Guide

A public strategy subclasses `jshs.Strategy` and implements `trade_function`.

The input is a pandas DataFrame with daily rows. The returned DataFrame must
preserve row count, preserve the input `trade_date` and `stock_code` row set,
preserve the input OHLCV values, and contain:

- `buy_signal`: boolean-compatible buy intent.
- `sell_signal`: boolean-compatible sell intent.
- `score`: numeric ranking value. Higher scores are bought first when cash or
  position slots are limited.

Boolean-compatible signals are `True`, `False`, `1`, `0`, or null values. Null
signals are treated as `False`. Other values raise `StrategyError`.

If `score` is missing, the runner uses `0.0` for every row. Non-numeric or
infinite scores are treated as the lowest rank.

Rules:

- Sort by `stock_code` and `trade_date` before rolling, shifting, or ranking.
- Do not use future data such as `shift(-1)` to create signals.
- Keep required OHLCV columns and their values unchanged. Row order may change.
- Keep examples offline; database and vendor data adapters belong in optional
  extras.

Execution rules:

- Signals generated on day `t` execute at day `t+1` open.
- Sell signals run before buy signals.
- A row with both buy and sell intent is treated as sell-only.
- Sell signals without an open position are ignored.
- Duplicate buy signals for an existing position are ignored.
- Buy orders that cannot fill at least one configured lot are ignored.
- Positions without a bar on a given day use their most recent known close for
  valuation.

See:

```powershell
python examples\custom_strategy.py
python examples\cross_sectional_rank.py
```
