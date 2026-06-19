# Sample Data

This directory contains a tiny synthetic daily OHLCV panel for public API
examples. It is not investment data and should only be used for smoke tests,
documentation, and quickstart validation.

Files:

- `prices.csv` - synthetic daily OHLCV bars.
- `universe.csv` - synthetic stock metadata for the sample panel.

Run the sample-data audit before promoting a public release candidate:

```powershell
python tools\audit_sample_data.py
```
