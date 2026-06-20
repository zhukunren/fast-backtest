# Data Guide

The alpha public API accepts a CSV path or pandas DataFrame. Required columns:

- `trade_date`
- `stock_code`
- `open`
- `high`
- `low`
- `close`
- `volume`

`jshs.load_prices()` normalizes `trade_date`, casts prices and volume to
numeric values, checks required columns, and sorts by `trade_date` then
`stock_code`.

The public loader rejects data with:

- zero rows.
- invalid `trade_date` values.
- empty `stock_code` values.
- null, non-numeric, infinite, or non-finite OHLCV values.
- duplicate `trade_date` and `stock_code` rows.
- non-positive `open`, `high`, `low`, or `close` prices.
- negative `volume`.
- inconsistent OHLC rows where `high` is below any of `open`, `low`, or `close`,
  or `low` is above any of `open`, `high`, or `close`.

Extra columns are preserved for strategy use, but they are not required by the
public runner.

Example:

```python
from jshs import load_prices

prices = load_prices("examples/sample_data/prices.csv")
print(prices.head())
```

The sample data is synthetic and only intended for examples and smoke tests.
It includes:

- `examples/sample_data/prices.csv` - daily OHLCV bars.
- `examples/sample_data/universe.csv` - matching synthetic stock metadata.

Validate sample data before a public release:

```powershell
python tools\audit_sample_data.py
```
