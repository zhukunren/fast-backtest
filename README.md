# JSHS Full Workspace

Complete daily A-share backtesting workspace for strategy prototyping, batch
backtests, Web strategy-library review, and a small stable `jshs` public API.

This repository publishes two surfaces:

- Full workspace: V1 CLI, Web UI, data adapters, strategy library, batch tools,
  performance checks, and release gates.
- Core package: lightweight `jshs` primitives under `src/jshs` for offline
  examples and API hardening.

The stable core API is intentionally small:

```python
from jshs import Backtest, Broker, Strategy
```

The alpha package runs offline with synthetic sample data and does not require a
database, TuShare token, Web server, notebook environment, or private config.

## Full Workspace Setup

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item config\config.example.ini config\config.local.ini
```

Start with the offline path, then run the CLI and Web app:

```powershell
python tests\test_offline_smoke.py
python main.py
python -m web
```

Default Web URL:

```text
http://127.0.0.1:5000
```

For the production Web frontend:

```powershell
cd web\frontend
npm ci
npm run build
```

Full-edition docs are in `docs/full/README.md`.
For AI-generated strategy iteration, including the default
`tools/agent_strategy_backtest.py` runner and the auditable evidence protocol,
see `docs/agent/AI_STRATEGY_FACTORY.md`.

For promotion-grade validation, use `tools/validate_strategy.py` with a protocol
from `docs/validation/` or generate a rolling walk-forward protocol:

```powershell
python tools\build_validation_protocol.py --start 20240102 --end 20260630 --out docs\validation\generated_walk_forward.json
python tools\validate_strategy.py --module strategy_library.generated.<name> --protocol docs\validation\generated_walk_forward.json
python tools\data_quality_audit.py --target panel-manifest --input data\panel_cache\stock_daily.parquet
```

## Fixed Rebalance Mode

The full workspace can run target-weight portfolio rebalancing without a stock
selection strategy. Set `portfolio.engine=fixed_rebalance` and configure
`[fixed_rebalance]` in `config/config.local.ini`:

```ini
[portfolio]
engine = fixed_rebalance
initial_capital = 1000000
lot_size = 100

[fixed_rebalance]
target_weights = {"159919.SZ":0.30,"511010.SH":0.15,"511260.SH":0.40,"518880.SH":0.075,"510170.SH":0.075}
symbol_type = etf
rebalance_frequency = month_start
```

Then run the normal workspace entry point:

```powershell
python main.py
```

For ad hoc runs, use:

```powershell
python tools\run_static_allocation_backtest.py --symbol-type etf --start 20240101 --end 20260702 --weights '{"159919.SZ":0.30,"511010.SH":0.15,"511260.SH":0.40,"518880.SH":0.075,"510170.SH":0.075}'
```

## Core API Quickstart

For core package development, install the editable package:

```powershell
pip install -e .[dev]
python -m jshs.doctor
```

```python
from pathlib import Path

from jshs import Backtest, Broker, Strategy


class MomentumStrategy(Strategy):
    def trade_function(self, data):
        df = data.copy()
        df = df.sort_values(["stock_code", "trade_date"], kind="mergesort")
        momentum = df.groupby("stock_code")["close"].pct_change(2)
        df["score"] = momentum.fillna(-1.0)
        df["buy_signal"] = momentum > 0.02
        df["sell_signal"] = momentum < -0.02
        return df


result = Backtest(
    strategy=MomentumStrategy(),
    data=Path("examples/sample_data/prices.csv"),
    broker=Broker(cash=100_000, max_positions=2),
).run()

print(result.summary())
print(result.trades)
```

Or run the bundled example:

```powershell
python examples\quickstart.py
```

## Examples

- `examples/quickstart.py` - minimal offline momentum strategy.
- `examples/custom_strategy.py` - custom moving-average strategy.
- `examples/cross_sectional_rank.py` - cross-sectional ranking by `trade_date`.
- `examples/sample_data/prices.csv` - synthetic daily OHLCV data.

## Data Contract

`jshs.load_prices()` accepts a CSV path or a pandas `DataFrame` with these
columns:

- `trade_date`
- `stock_code`
- `open`
- `high`
- `low`
- `close`
- `volume`

Rows are sorted by `trade_date` and `stock_code`. Strategies should also sort by
`stock_code` and `trade_date` before any rolling or shifting operation.
The loader rejects empty data, duplicate `trade_date`/`stock_code` rows,
invalid dates, empty codes, non-finite OHLCV values, non-positive prices,
negative volume, and inconsistent OHLC rows.

## Public API

- `Strategy` - base class for user strategies.
- `Backtest` - daily long-only backtest entry point.
- `Broker` - cash, cost, slippage, lot-size, and position-limit settings.
- `BacktestResult` - equity curve, trades, positions, metrics, and plotting.
- `load_prices` - public data normalization helper.

Public docs are in `docs/public/README.md`.
For the fixed small-package repository shape, see
`docs/public/public_repository.md`. For the reproducible local public API
benchmark, see `docs/public/benchmark.md`.

## Core Package Limits

The `jshs` package alpha intentionally focuses on a small, stable surface:

- Daily OHLCV bars only.
- Long-only examples.
- Next-open execution of prior-day signals.
- Basic commission, stamp duty, slippage, lot-size rounding, and max-position
  limits.
- No built-in database or vendor data dependency in the base install.
- No live trading adapter, minute-level engine, or generated strategy library in
  the core package.

See `docs/public/limitations.md` for details.

## Release Checks

Before promoting a public candidate, run:

```powershell
python -m ruff check src/jshs examples tests/test_public_api.py tests/test_public_benchmark_tool.py tests/test_public_contracts.py tests/test_public_release_surface.py tests/test_documentation_contracts.py tools/audit_open_source.py tools/audit_public_hygiene.py tools/audit_sample_data.py tools/benchmark_public_api.py tools/check_release_version.py tools/check_release_artifacts.py tools/export_public_repo.py tools/smoke_installed_wheel.py tools/smoke_public_snapshot.py tools/smoke_remote_install.py
python -m mypy src/jshs
python -m pytest tests/test_public_api.py tests/test_public_benchmark_tool.py tests/test_public_contracts.py tests/test_public_release_surface.py tests/test_documentation_contracts.py --cov=src/jshs --cov-report=term-missing --cov-fail-under=85 -q
python tools/audit_open_source.py
python tools/audit_public_hygiene.py
python tools/audit_sample_data.py
python tools/check_release_version.py
python tools/benchmark_public_api.py --runs 10 --warmups 2 --repeat-factor 20 --json-out output/public_benchmark.json
python tools/export_public_repo.py --target output/public_repo_check --clean
python tools/smoke_public_snapshot.py --target output/public_repo_smoke
python -m build --outdir dist_public
python tools/check_release_artifacts.py dist_public
python tools/smoke_installed_wheel.py
python tools/smoke_remote_install.py --version 0.1.0a0
python tools/audit_full_release.py
python tools/full_quality_gate.py --profile full
cd web\frontend
npm ci
npm run build
```

## Project Status

Version `0.1.0a0` is an alpha skeleton for public API hardening. APIs may change
before `0.1.0`, and changes are tracked in `CHANGELOG.md`.

Release-candidate artifacts are built by `.github/workflows/release-artifacts.yml`
on `v*` tags or manual workflow dispatch.
Release steps are documented in `docs/public/release_checklist.md`.

## License

MIT. See `LICENSE`.
