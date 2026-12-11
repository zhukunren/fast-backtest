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
If the strategy filters by board membership, supply an authorized
`data/ths_index_member_dict.json` with the board codes and constituent lists
required by the strategy.

Validate before running long jobs:

```powershell
python tools\data_quality_audit.py --target local-source
python tools\hotpath_smoke.py
```

## Build and update the TuShare panel

The daily collector writes the mutable Parquet file used by `panel.path`, both
CSV sidecars and the manifest. Use your own authorized TuShare account. The
collector uses `daily`, `trade_cal`, `stock_basic`, `adj_factor`, `daily_basic`,
`moneyflow`, `stk_limit` and `namechange`. Check the required access for your
account with [TuShare's interface permissions](https://tushare.pro/document/1?doc_id=108).

Daily price records define the panel's stock and trading-date keys. The collector
fills `stock_name` from the `namechange` interval in effect on that date. When
`exclude_st=1`, the backtest uses the recorded daily name and excludes rows with
unknown names from the eligible universe.

For an open Codex desktop workspace, set the Token yourself in the ignored
`config/config.local.ini` file. Merge this section into any existing overrides:

```ini
[tushare]
token = <your local TuShare Token>
```

For a terminal update, configure `TUSHARE_TOKEN` in that shell. For example, in
PowerShell 7 use `$env:TUSHARE_TOKEN = Read-Host "TuShare Token" -MaskInput`.
The collector resolves the credential locally and connects to TuShare over
HTTPS. Keep the Token outside chat, command arguments and shared artifacts.
An inherited environment Token takes precedence over the local file.

For the first panel, choose an explicit historical range covering your backtest
and warm-up period. Preview the plan, then use the same dates and output to
perform the update:

```powershell
python tools\update_panel_online.py --mode auto `
  --start-date 20240101 --end-date 20251231 `
  --output data/panel_cache/stock_daily.parquet --dry-run
python tools\update_panel_online.py --mode auto `
  --start-date 20240101 --end-date 20251231 `
  --output data/panel_cache/stock_daily.parquet --verify
```

Match `--output` to the mutable path configured under `panel.path`. For a rebuild,
create a new bundle in its own directory and switch the backtest path after the
audit. `--dry-run` shows the plan before any provider request or file publication.

For subsequent updates, omit the initial start date to use the existing manifest:

```powershell
python tools\update_panel_online.py --mode auto --output data/panel_cache/stock_daily.parquet --verify
python tools\data_quality_audit.py --target panel-manifest --input data/panel_cache/stock_daily.parquet
```

`auto` selects full or incremental from file existence. Incremental mode
requires the existing manifest and defaults to rechecking five open trading
days. Use `--start-date` with a specific interval for a historical backfill.
Read the reported maximum trading date to see how far the provider data extends.
`repair --fields adj_factor` updates a named raw field on existing keys;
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

`tools/build_panel_parquet.py` is a compatibility CLI for the same collector.
Additional single-symbol fields use `panel.daily_fields` / `PRICE_PANEL_DAILY_FIELDS`.
See [the tool guide](../../tools/README.md#panel-重建与更新) for modes,
field sources and retries. Do not commit vendor data, generated panels,
database dumps or local credentials.
