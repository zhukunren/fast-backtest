# Strategy Guide

A public strategy subclasses `jshs.Strategy` and implements `trade_function`.

The input is a pandas DataFrame with daily rows. The returned DataFrame must
preserve row count and contain:

- `buy_signal`: boolean-compatible buy intent.
- `sell_signal`: boolean-compatible sell intent.
- `score`: numeric ranking value. Higher scores are bought first when cash or
  position slots are limited.

Rules:

- Sort by `stock_code` and `trade_date` before rolling, shifting, or ranking.
- Do not use future data such as `shift(-1)` to create signals.
- Keep examples offline; database and vendor data adapters belong in optional
  extras.

See:

```powershell
python examples\custom_strategy.py
python examples\cross_sectional_rank.py
```
