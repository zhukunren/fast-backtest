# API Reference

Current alpha exports:

- `Strategy`: base class for public strategies.
- `Backtest`: daily long-only runner.
- `Broker`: cash, cost, slippage, lot-size, and max-position settings.
- `BacktestResult`: equity curve, trades, positions, metrics, and `plot()`.
- `load_prices`: CSV/DataFrame daily OHLCV loader.
- `BacktestError`, `DataError`, `StrategyError`: public exceptions.
- `__version__`: package version.

The alpha runner executes `buy_signal` and `sell_signal` from day `t` at day
`t+1` open. It is intentionally small; internal root modules are not public API.
