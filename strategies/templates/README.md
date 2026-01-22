# Strategy Templates

This folder contains the canonical template used for AI or manual strategy creation.

## Template
- `template.py`: TopN=10, portfolio 5x2 starter with clear `<editable>` blocks.
- Imports shared helpers from `strategies/strategy_utils.py` (do not duplicate these).
- State machine auto-selects JIT when `performance.state_machine_jit=1` (no shift warnings).
- Disable JIT via `STATE_MACHINE_JIT=0` or config to restore shift logging.

## How to Use
1. Copy the template to `strategies/builtin/` (tracked) or `strategies/generated/` (temporary).
2. Edit only the `<editable>` blocks plus `STRATEGY_META`. Enable timing via `use_index_timing` inside the `timing` block.
3. Point the runner to your module:
   ```powershell
   $env:STRATEGY_MODULE="strategies.builtin.my_strategy"
   python main.py
   ```

## Editable Blocks
- `indicators`: compute rolling indicators (no future data).
- `topn_features`: compute ranking columns used by `sort_spec`.
- `timing`: optional index timing filter.
- `conditions`: define `buy_cond` / `sell_cond`.

## Rules
- Do not edit the signal generation block.
- Shift warnings are available only in non-JIT mode.
- Always sort by `trade_date` before any rolling or shift.
- `sort_spec` columns must exist in the returned df and be numeric.
