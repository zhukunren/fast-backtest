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

The daily collector writes the mutable Parquet file used by `panel.path`, both
CSV sidecars and the manifest. Use explicit environment credentials:

```powershell
$env:TUSHARE_TOKEN = "..."
python tools\update_panel_online.py --mode full `
  --start-date 20240101 --end-date 20251231 `
  --output data/panel_cache/stock_daily.parquet --dry-run
python tools\update_panel_online.py --mode full `
  --start-date 20240101 --end-date 20251231 `
  --output data/panel_cache/stock_daily.parquet --workers auto --max-bucket-rows 200000 --verify
```

Choose the required dates and keep `--output` aligned with `panel.path`. The
user clears old data before rebuilding; this command does not perform that
cleanup. A dry run returns a plan without credentials, network access or data
publication. The target is a mutable `.parquet` file, not a frozen version.

`auto` selects full or incremental from file existence. Incremental mode
requires the existing manifest and defaults to rechecking five open trading
days. `repair --fields adj_factor` updates a named raw field on existing keys;
official upper and lower price limits must be repaired together. The three
`enrich-*` modes are aliases for named-field repair.

Default collection adds reference close, adjustment factor, historical names,
official price limits, money flow and share capital. Volume is converted to
shares at import; amount remains CNY thousand, money flow CNY ten thousand and
share capital ten thousand shares. Historical names are aligned by security
identity and interval, without filling missing history from today's catalog.

Per-query checkpoints stay in `.<panel filename>.daily-staging/<protocol-id>/`.
Full retries can reuse valid historical responses. Incremental and repair
requests refresh selected dates; current-day, incomplete or corrupt cached
responses are not reused. Date fragments and recursive stock-prefix buckets
keep full and incremental merging bounded. `--workers` and `--max-bucket-rows`
control concurrency and materialization. A single symbol exceeding the row
budget fails rather than disabling the memory boundary.

Input, key, ordering and OHLCV checks run during collection and merging.
`--verify` adds a reread of the written candidate. Publication replaces each
CSV, Parquet and manifest file separately; an interrupted publication requires
checking their consistency before recovery. Checkpoints remain outside the
runtime input. `--progress-json` exposes progress to the maintenance console.

Delivery validation uses synthetic fixtures. Real historical builds and migration
comparisons require their own evidence. The project no longer requires a database
service or SQL driver. Build and update the local bundle with the daily collector:

```powershell
python tools/update_panel_online.py --mode full --verify
```

`tools/build_panel_parquet.py` is a compatibility CLI for the same collector.
Additional single-symbol fields use `panel.daily_fields` / `PRICE_PANEL_DAILY_FIELDS`.
See [the tool guide](../../tools/README.md#panel-重建与更新) for modes,
field sources and retries. Do not commit vendor data, generated panels,
database dumps or local credentials.
