# Strategy Templates

This folder contains the canonical template used for AI or manual strategy creation.

## Template
- `template.py`: TopN derived from portfolio 5x2 starter with clear `<editable>` blocks.
- Imports shared helpers from `strategies/strategy_utils.py` (do not duplicate these).
- State machine runs in the backtest engine; strategies only emit RAW signals.
- JIT applies when `performance.state_machine_jit=1` (no shift warnings).
- Disable JIT via `STATE_MACHINE_JIT=0` or config to restore shift logging.

## How to Use
1. Copy the template to `strategies/builtin/` (tracked) or `strategies/generated/` (temporary).
2. Edit only the `<editable>` blocks plus `STRATEGY_META`. Enable timing via `STRATEGY_META["use_index_timing"]`.
3. Risk control is configured in `STRATEGY_META["risk_control"]` with independent `enable_nv` / `enable_dd` toggles.
4. Point the runner to your module:
   ```powershell
   $env:STRATEGY_MODULE="strategies.builtin.my_strategy"
   python main.py
   ```

## Editable Blocks
- `indicators`: compute rolling indicators (no future data).
- `topn_features`: compute ranking columns used by `sort_spec` (required).
- `timing`: optional index timing filter.
- `conditions`: define `buy_cond` / `sell_cond`.

## Rules
- Do not edit the signal generation block.
- Shift warnings are available only in non-JIT mode.
- Always sort by `trade_date` before any rolling or shift.
- TopN sorting appends `stock_code` as the final stable tie-breaker.
- `sort_spec` is required; its columns must exist in the returned df and be numeric.
- Strategies must output `buy_signal_raw/sell_signal_raw`; the engine will derive final signals.
- `build_time_ok(stock_code)` should return an index df with `time_ok`, and `apply_timing_filter` aligns it to the stock df.
- Execution semantics: buy at next-day open, sell at signal-day close; next-day sell signals are shifted to avoid T+1 violations.
