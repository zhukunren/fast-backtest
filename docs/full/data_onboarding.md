# Full Edition Data Onboarding

The full workspace supports three data modes.

## Offline Demo

Use this first. It requires no vendor token or database:

```powershell
python tests\test_offline_smoke.py
python tools\data_quality_audit.py --target offline-smoke --sample-size 200
```

## Local Parquet Panel

Prepare daily OHLCV data with at least:

- `trade_date`
- `stock_code`
- `open`
- `high`
- `low`
- `close`
- `volume`

Then build or point `panel.path` to a local Parquet dataset:

```ini
[panel]
source = parquet
path = data/panel_cache/stock_daily.parquet
```

Validate before running long jobs:

```powershell
python tools\data_quality_audit.py --target local-source
python tools\hotpath_smoke.py
```

## MySQL and TuShare

Use environment variables for secrets:

```powershell
$env:MYSQL_PASSWORD = "..."
$env:TUSHARE_TOKEN = "..."
```

Build and verify the panel:

```powershell
python tools\build_panel_parquet.py --verify
python tools\update_panel_cache.py
```

Run a fixed slice check when real data is available:

```powershell
python tools\check_topn_slice.py --date 2025-05-16 --top 10
```

Do not commit vendor data, generated panels, database dumps, or local absolute
paths.
