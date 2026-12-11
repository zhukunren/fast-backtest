# Full Edition Engine Boundary

The full workspace exposes the V1 daily backtesting system as the user-facing
runtime.

V1 includes:

- `main.py`
- `src/app/`
- `src/backtest/`
- `src/core/`
- `data/`
- `src/runtime_lifecycle/`
- `strategies/`
- `strategy_library/`
- `src/trading/`
- `web/`
- supported `tools/`

`../engine_v2/` and `../engine_v3/` remain independent sibling project tracks.
They are not selected by the main CLI, Web routes, configuration, or strategy
loader.

For user-facing documentation, describe the V1 flow first. Treat V2/V3 as
experimental or independent unless a future release deliberately promotes them.
