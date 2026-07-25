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

To reproduce the CI/release evidence environment exactly, install with
the exact direct and transitive closure in `constraints-ci.txt`:

```powershell
python -m pip install pip setuptools wheel -c constraints-ci.txt
python -m pip install -r requirements.txt -c constraints-ci.txt
python -m pip install -e ".[dev]" -c constraints-ci.txt
python tools/audit_ci_constraints.py
```

Normal workspace setup intentionally keeps compatible dependency lower bounds.

MySQL authentication is fail-closed by default: the resolved configuration is
the only credential source. Local INI credential fallback is available only
when `[mysql] allow_local_auth_fallback = 1` (or
`MYSQL_ALLOW_LOCAL_AUTH_FALLBACK=1`) is explicitly set for local development.
Run metadata can collect a local-data manifest without modifying the input
directory; writing `manifest.json` beside input data additionally requires
`DATA_MANIFEST_WRITE=1`.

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

The Web UI opens on the strategy catalog, where individual or all-strategy
backtests can be started with an optional date range. Select a strategy to
inspect its metrics, equity curve, return analysis, holdings, and execution
records; rerun and export actions also remain available on the detail page.
Select two to four strategies in the catalog to open the comparison workspace.

The `/admin` route exposes a bounded maintenance console for validated strategy
installation/recoverable deletion, fixed market-data and panel tasks, and
fast-forward version updates. It does not expose arbitrary commands or file
writes. Admin APIs are loopback-only unless `WEB_ADMIN_TOKEN` is configured;
remote clients send that value in the `X-Web-Admin-Token` header.
Uploaded strategies are displayed from the server-side `web/strategy_library/`
directory. A successful code update requires restarting the Web service.
Seven checked-in Web snapshots are instead published from canonical sources in
the root `strategy_library/` according to `web/strategy_publication_manifest.json`.
Use `python tools/publish_web_strategy_snapshots.py` to publish them and add
`--check` for a read-only verification; Web-only and admin-uploaded strategies
are outside that manifest.

For reproducible Web frontend verification and the production build, use Node
`^20.19.0 || ^22.12.0 || >=24.0.0` (the current workspace is verified with
Node `24.6.0`):

```powershell
cd web\frontend
npm ci
npm run test:unit
npm run typecheck
npm run build
```

`test:unit` runs the non-interactive Vitest suite with coverage. The stable
frontend whitelist enforces per-file statement coverage of at least `90%` and
branch coverage of at least `80%`; the current aggregate report is `98.62%`
statements and `92.74%` branches. A separate measurement of all executable
frontend sources is `40.22%` statements and `32.44%` branches, so the planned
overall `60%`/`50%` gate is not enabled yet. The main remaining areas are
`App.vue`, the admin pages, `DataTable`, and ECharts components.

When `--include-web-build` is enabled, the full quality gate runs the required
frontend unit-test step before the frontend build, then audits the generated
bundle. At the current lockfile, `npm audit` reports no critical
vulnerabilities. Compatible fixes are not currently available for the Vite,
PostCSS, or ECharts advisories; do not use `npm audit fix --force` to bypass
their compatibility constraints.

The maintained product boundary is in `docs/PRODUCT_BOUNDARY.md`; full-edition
docs are in `docs/full/README.md`.
For generated-strategy research, Codex is the only active agent. Use
`tools/codex_strategy.py` for trusted-local backtest/validation workers with
`--n-jobs auto` to use all available CPU cores, and use
`tools/codex_campaign.py` for sealed-protocol pre-registration, candidate budgets, and shortlist freeze. The
canonical workflow is `docs/agent/CODEX_ONLY_WORKFLOW.md`.
Generated trade hooks and full-panel feature hooks must preserve input keys,
row order, and original OHLCV. Key-preserving feature/signal projections may
omit price columns but cannot filter rows or rewrite returned prices. Strategies
emit aligned boolean raw intent only; the V1 engine owns
next-bar tradability, A-share limits, execution, costs, holdings, and NAV.

For Codex validation, use the trusted-local worker with a protocol from
`docs/validation/`; a rolling walk-forward protocol can still be generated by
the underlying deterministic tool:

```powershell
python tools\build_validation_protocol.py --start 20240102 --end 20260630 --out docs\validation\generated_walk_forward.json
python tools\codex_strategy.py validate --module strategy_library.generated.<name> --protocol docs\validation\generated_walk_forward.json
python tools\data_quality_audit.py --target panel-manifest --input data\panel_cache\stock_daily.parquet
```

The full V1 workspace statically supports `legacy`, `slot`, `slot_broker`,
`broker`, and `fixed_rebalance`. The session path builds an explicit Decision,
runs one preset through `EngineRequest` / `EngineResult`, and returns a
schema-v2 `RunResult`; orders, fills, risk fills, and position snapshots are
explicit artifacts rather than `DataFrame.attrs` metadata. Engine trades and
metrics are not expected to match. Compare candidates only when engine,
protocol, resolved config, data identity, and date window are the same. The
default protocol's `broker_replay_full` case is an optional cross-engine
observation, not a parity requirement.

## Atomic V1 Artifacts

Disk-writing V1 runs publish backend outputs as immutable, release-isolated
generations under `output/artifact_generations/v1-schema-v2/`. A direct
`run_backtest()` publishes a `run_result_only` generation after its reporting
outputs are complete. The application session defers publication until run
metadata, compiled plan, research audit, robustness, and artifact manifest are
also complete, then publishes a `session_complete` generation.

Writers stage and verify catalog ownership, schema, size, and SHA-256 before
creating `manifest.json` and `READY.json`, renaming into `generations/<run_id>`,
and atomically replacing `current.json`. Readers reject invalid versions,
identities, paths, catalog keys, sizes, and hashes. `run_log` and `run_events`
remain `external_append_only` because they can grow after completion. The
in-memory `FAST_PIPELINE=1` path does not publish a result generation.

```powershell
python tools\inspect_run_artifacts.py --generation-root output current
python tools\manage_artifact_generations.py --output-root output list
python tools\manage_artifact_generations.py --output-root output inspect current
python tools\manage_artifact_generations.py --output-root output activate <generation-id>
```

`activate` only atomically moves the generation pointer; it is not an engine
runtime switch or a substitute for a real release rollback drill. Web strategy
caches now use independent schema-v2 immutable generations under each strategy's
`web_cache/` root; readers verify manifest ownership, size, and SHA-256 before
following the atomic `current` pointer.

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
python tools/audit_ci_constraints.py
python tools/audit_maintainability.py
python tools/audit_complexity.py
python -m mypy --config-file mypy-v1-contracts.ini
python tools/full_quality_gate.py --profile full --include-web-build --json-out output/tools/full_quality_gate/local-full.json
```

Both performance gates fail closed. `hotpath_smoke.py` requires the canonical
schema, benchmark parameters, and complete four-case set to match
`tools/hotpath_baseline.json`; missing, malformed, partial, or non-positive
measurements fail. Schema v2 uses three benchmark rounds, five wall-time batches
of at least 100 ms per case and round, explicit warmups, GC isolation, and the
minimum per-call sample; process CPU time is retained as diagnostics. Baselines
are refreshed only by the explicit maintenance command
`python tools/hotpath_smoke.py --update-baseline`.

## Project Status

Version `0.1.0a0` is an alpha skeleton for public API hardening. APIs may change
before `0.1.0`, and changes are tracked in `CHANGELOG.md`.

Release-candidate artifacts are built by `.github/workflows/release-artifacts.yml`
on `v*` tags or manual workflow dispatch.
Release steps are documented in `docs/public/release_checklist.md`.

## License

MIT. See `LICENSE`.
