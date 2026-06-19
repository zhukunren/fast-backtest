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

Example:

```python
from jshs import load_prices

prices = load_prices("examples/sample_data/prices.csv")
print(prices.head())
```

The sample data is synthetic and only intended for examples and smoke tests.
