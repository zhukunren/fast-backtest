# Full Edition Data Onboarding

The full workspace supports three data modes.

## Local-Price Smoke

Use this first. It embeds prices, the stock catalog, and the trading calendar,
so it requires no token, database, or external price file:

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

The panel directory must also contain `stock_basic.csv` and
`trade_calendar.csv`. Runtime never derives a calendar from panel dates. Set
`LOCAL_DATA_DIR`/`SAMPLE_DATA_DIR` to replace the full local bundle, or use
`STOCK_BASIC_PATH` and `TRADE_CALENDAR_PATH` for individual sidecars. Index and
board timing use AkShare unless a deterministic local index fixture is available.

Validate before running long jobs:

```powershell
python tools\data_quality_audit.py --target local-source
python tools\hotpath_smoke.py
```

## Maintainer Build: TuShare to Panel

Use environment variables for secrets:

```powershell
$env:MYSQL_PASSWORD = "..."
$env:TUSHARE_TOKEN = "..."
```

Build and verify the panel locally from MySQL:

```powershell
python tools\build_panel_parquet.py --db stock_data --verify
```

This command fetches the normal-listing A-share catalog and open trading days
from TuShare, reads prices from local MySQL tables, and writes the Panel plus
both sidecars. This path is intended for local development and fast full
rebuilds.

The Web maintenance path uses `tools/update_panel_online.py --mode auto` and
does not require MySQL. Both initial and incremental builds use the full-market
`daily(trade_date=...)` endpoint for each open trading date. Incremental builds
start after the existing manifest `max_trade_date`; initial builds start at the
configured calendar boundary. TuShare calls use a minimum interval and
exponential retry; tune them with `PANEL_TUSHARE_MIN_INTERVAL_SEC`,
`PANEL_TUSHARE_RETRY_ATTEMPTS`, and `PANEL_TUSHARE_RETRY_DELAY_SEC` when required
by the account's rate limits.

Incremental preparation reads only the manifest and Parquet footer. Each daily
response is saved immediately under `.<panel filename>.daily-staging`, with a
schema/request signature, row count and SHA-256. A retry reuses validated past
dates; current dates, empty responses and corrupt checkpoints are fetched again.
Completed dates survive failed runs and dry runs. Successful publication removes
only this run's checkpoints.

The existing single-file Panel remains the runtime input. Incremental merging
reads history in bounded batches, carries stock boundaries between batches and
lets new rows replace matching stock/date keys. It requires contiguous,
stock-major history; incompatible cross-batch order fails without replacing the
existing file. With `--verify` (always used by Web), the temporary result is
checked in batches before replacing the Panel. Merge and verification print row
progress. Newly downloaded dates are still concatenated in memory, so an initial
full-history build needs memory for all incoming data during final normalization.

Run a fixed slice check when real data is available:

```powershell
python tools\check_topn_slice.py --date 2025-05-16 --top 10
```

Do not commit vendor data, generated panels, database dumps, or local absolute
paths.
