# JSHS Full Workspace

Complete daily A-share backtesting workspace for strategy prototyping, batch
backtests, Web strategy-library review, and a small stable `jshs` public API.

> **Public release boundary:** this checkout is the full internal workspace. Do
> not publish the repository root or its Git history as-is. Generate and review
> the standalone public package snapshot with
> `python tools\export_public_repo.py --target output\public_repo_release --clean`,
> and follow [OPEN_SOURCE_RELEASE.md](OPEN_SOURCE_RELEASE.md) for the release checks.

This repository publishes two surfaces:

- Full workspace: V1 CLI, Web UI, data adapters, strategy library, batch tools,
  performance checks, and release gates.
- Core package: lightweight `jshs` primitives under `src/jshs` for offline
  examples and API hardening.

The public release contains API examples, not the internal `strategy_library/` or
private/generated strategy candidates. The Codex plugin carries an interface
skeleton only; it does not publish strategy research results.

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
python tools/audit_python_dependencies.py --json-out output/tools/python_dependency_audit.json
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

The `/admin` route exposes a bounded maintenance console for strategy
installation/recoverable deletion, fixed market-data and panel tasks, and
fast-forward version updates. It has no general shell or arbitrary-file API.
Uploaded Python is nevertheless trusted administrator code: the static source
screen catches common mistakes, but it is not a sandbox. When an uploaded
strategy runs, it has the Web service process's filesystem, network, and
credential privileges. Treat `WEB_ADMIN_TOKEN` as a code-execution credential
and never upload untrusted or third-party code.

Admin APIs and sensitive config, cache, log, run-event, backtest-start, and
backtest-status APIs are local-only by default and return `Cache-Control:
no-store`. Without a token, configured bind address, caller
address, and request `Host` must all be loopback. A non-loopback `WEB_HOST`
fails closed unless `WEB_ADMIN_TOKEN` is configured; remote clients send that
value in the `X-Web-Admin-Token` header. For a TLS reverse proxy, set
`WEB_PUBLIC_ORIGIN` to its exact public HTTPS origin. Authorization never derives
that origin or the caller address from `Forwarded` or `X-Forwarded-*` headers.
Sensitive browser requests must also be same-origin or come from an explicit
`WEB_CORS_ORIGINS` entry. CLI requests
without `Origin` remain supported. Remote maintenance must be placed behind
TLS or a trusted VPN/reverse proxy, use a high-entropy token, rate limiting,
and protected audit logs; never send the token over plaintext HTTP. The modern
and legacy UIs share the session token; the legacy ECharts dependency is pinned
to an exact version with SHA-384 SRI and a matching CSP source.
Uploaded strategies are displayed from the server-side `web/strategy_library/`
directory. A successful code update requires restarting the Web service.
Seven checked-in Web snapshots are instead published from canonical sources in
the root `strategy_library/` according to `web/strategy_publication_manifest.json`.
Use `python tools/publish_web_strategy_snapshots.py` to publish them and add
`--check` for a read-only verification; Web-only and admin-uploaded strategies
are outside that manifest.

The Web app persists backtest and maintenance progress, owner leases, and
mutual-exclusion records in local SQLite at `output/web/task_state.sqlite3` by
default. This is a local audit and stale-owner recovery mechanism, not a
strategy sandbox. The built-in launcher uses one process: development is
loopback-only with threaded Flask and no reloader, while production uses
Waitress with `WEB_THREADS` configurable from 1 through 64 (default 4). A remote
deployment must set `WEB_SERVE_MODE=production`, disable debug, configure a
token of at least 32 characters, and run behind the trusted TLS proxy described
above. Same-host external WSGI workers are supported only when every worker
shares `WEB_TASK_STATE_DB`; SQLite owner leases then coordinate the task slot.
Thread concurrency and task coordination do not isolate strategy code.
Untrusted-strategy execution and cross-host coordination require deployment-owned separate
processes or containers with filesystem, network, credential, and resource
controls; the application does not emulate those boundaries.

For reproducible Web frontend verification and the production build, use Node
`^20.19.0 || ^22.12.0 || >=24.0.0` (the current workspace is verified with
Node `24.6.0`):

```powershell
cd web\frontend
npm ci
npm run test:unit
npm run test:coverage:all
npm run typecheck
npm run build
```

`test:unit` keeps the stable source whitelist at per-file statements `>=90%`
and branches `>=80%`; its current aggregate is `98.65%` / `92.80%`.
`test:coverage:all` independently includes every executable TypeScript/Vue
source and fails below `60%` statements, `50%` branches, `55%` functions, or
`60%` lines. The current all-source result is `77.52%` / `65.62%` / `74.25%` /
`80.64%` across those four metrics.

When `--include-web-build` is enabled, the full quality gate runs the required
whitelist and all-source coverage steps before the frontend build, then audits
the generated bundle. `python tools/audit_frontend_dependencies.py` separately
checks the complete and production-only lockfile scopes against a zero-vulnerability
policy and fails closed on registry, JSON, count, or exit-status errors. Both
scopes are currently at zero after upgrading Vite, PostCSS, Vue, and ECharts;
do not use `npm audit fix --force` to bypass compatibility constraints.

The maintained product boundary is in `docs/PRODUCT_BOUNDARY.md`; full-edition
docs are in `docs/full/README.md`.
For generated-strategy production, Codex is the only active agent. The default
contract is `.agents/skills/strategy-research/SKILL.md`: keep the measurement
conditions fixed, revise one module under `strategy_library/generated/`, run
`tools/codex_strategy.py backtest ...`, and stop when every target
passes. `strategies/templates/iterative_template.py` is the unique default code
entrypoint. Its ordinary rule/factor hooks operate once on the complete panel,
using stable `stock_code` grouping for every time-series calculation; batch helpers
write their results into the mandatory panel-native array contract. Use the
expert `scaffold --profile panel` path only for genuine whole-market
vectorization or cross-stock computation. Formula-bearing templates and examples
marked `REFERENCE_ONLY` are regression references, not structures to copy.
Capabilities, scaffold, fields inspection, and a separate draft check are optional.
Campaign, promotion, and sealed validation are explicit research workflows
documented in `docs/agent/CODEX_ONLY_WORKFLOW.md`. The current campaign state
machine binds the entry strategy file and sealed protocol only; it must not be
treated as full hypothesis freezing until dependency/config/window/data/engine/task
identity and time-series statistical calibration are implemented.
Complete-panel author formulas preserve input keys, row count, and original
OHLCV, and restore deterministic `stock_code`, `trade_date` order. Direct array hooks return immutable row-aligned `FeatureBatch` and
`SignalBatch` arrays without replacing panel keys or prices. Strategies emit aligned
boolean raw intent only; the V1 engine owns
next-bar tradability, A-share limits, execution, costs, holdings, and NAV.
Strategy modules import author-facing contracts and tools only from
`strategies.api`; see `strategies/API.md` for the complete lifecycle and the
explicit boundary of advanced capabilities.
Every `sort_spec` value on a buy-candidate row must be a finite, non-boolean
real number; numeric strings, NaN, and infinities fail instead of being coerced.

The active V1 inventory contains 49 runtime modules: 47 panel, one single, and
one fixed-rebalance. All 47 panel modules are checked for full-pipeline execution,
input-order invariance, stock isolation, and prefix causality. The 21 active Web
strategies also complete the real Web execution chain on the local panel's valid
date range. There are no `_add_features()` or `_add_market_source_features()`
compatibility aliases and no signal-stage feature fallback; framework-declared
market outputs and final signal/tradability state remain framework-owned.

Optional authoring discovery commands expose current runtime and configured-data
status without becoming preconditions for a normal OHLCV strategy:

```powershell
python tools\codex_strategy.py fields --configured
python tools\codex_strategy.py capabilities --runtime v1 --available-only
python tools\codex_strategy.py capabilities --runtime v1 --id <capability> --json
python tools\codex_strategy.py scaffold --name <name> --profile <rule|factor|panel> --runtime v1
```

Scaffold generation rejects capabilities unavailable on the selected runtime.
`--allow-unavailable-runtime` is only for schema work or a separately supplied
programmatic runtime; it does not make that module executable in the standard
V1 session.

For Codex validation, use the trusted-local worker with a protocol from
`docs/validation/`; a rolling walk-forward protocol can still be generated by
the underlying deterministic tool:

```powershell
python tools\build_validation_protocol.py --start 20240102 --end 20260630 --out docs\validation\generated_walk_forward.json
python tools\codex_strategy.py validate --module strategy_library.generated.<name> --protocol docs\validation\generated_walk_forward.json
python tools\data_quality_audit.py --target panel-manifest --input data\panel_cache\stock_daily.parquet
```

V1 centralizes incomplete required OHLCV handling in
`data.incomplete_ohlcv`. `panel.incomplete_ohlcv_policy=drop_warn` is the
compatible default: invalid rows are dropped only after an
`[OHLCV_INCOMPLETE]` structured diagnostic records input, kept, and dropped
counts, required columns, and a bounded deterministic sample. `reject` fails on
the first non-empty set of incomplete rows. Both policies fail when every row
is invalid. Panel builds also persist the aggregate diagnostic in the adjacent
`.manifest.json` file.

The full V1 workspace statically supports `legacy`, `slot`, `slot_broker`,
`broker`, and `fixed_rebalance`. The session path builds an explicit Decision,
runs one preset through `EngineRequest` / `EngineResult`, and returns a
schema-v2 `RunResult`; orders, fills, risk fills, and position snapshots are
explicit artifacts rather than `DataFrame.attrs` metadata. Engine trades and
metrics are not expected to match. Compare candidates only when engine,
protocol, resolved config, data identity, and date window are the same. The
default protocol's `broker_replay_full` case is an optional cross-engine
observation, not a parity requirement.

The five IDs, lazy factories, supported modes, strategy requirements, and
decision kinds come from one immutable built-in registry. V1 does not scan for
engines or expose runtime, config-driven, entry-point, or Web registration.

## Atomic V1 Artifacts

Disk-writing V1 runs publish backend outputs as immutable, release-isolated
generations under `output/artifact_generations/v1-schema-v2/`. A direct
`run_backtest()` publishes a `run_result_only` generation after its reporting
outputs are complete. The application session defers publication until run
metadata, compiled plan, research audit, robustness, and artifact manifest are
also complete, then publishes a `session_complete` generation.

Writers emit an explicit catalog key with each source path. Frozen artifact
specs verify the key's allowed exact/template path and cardinality as well as
catalog ownership, schema, size, and SHA-256 before
creating `manifest.json` and `READY.json`, renaming into `generations/<run_id>`,
and atomically replacing `current.json`. Readers reject invalid versions,
identities, paths, catalog keys, key/path mismatches, cardinality, sizes, and
hashes. Paths no longer infer semantic keys in the production chain. `run_log` and `run_events`
remain `external_append_only` because they can grow after completion.
`ArtifactPolicy.NONE` does not materialize report DataFrames or publish a result
generation; `ArtifactPolicy.FULL` projects and publishes artifacts only after
portfolio execution. Both policies use the same selection and financial engine.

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

## Codex Companion Plugin

The repository also contains the skills-only `jshs-strategy-research` Codex companion at `plugins/jshs-strategy-research/`. It requires a complete checkout and does not bundle the engine, market data, credentials, or `output/`. Start with [docs/agent/CODEX_PLUGIN.md](docs/agent/CODEX_PLUGIN.md) and [OPEN_SOURCE_RELEASE.md](OPEN_SOURCE_RELEASE.md).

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

Public docs are indexed from `docs/public/README.md`.
The public snapshot boundary and release procedure are maintained in
`OPEN_SOURCE_RELEASE.md`; the full workspace intentionally keeps the internal
release details outside the exported package.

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
python -m ruff check src/jshs examples tests/test_public_api.py tests/test_public_benchmark_tool.py tests/test_public_contracts.py tests/test_public_release_surface.py tests/test_public_documentation_contracts.py tools/audit_ci_constraints.py tools/audit_python_dependencies.py tools/audit_open_source.py tools/audit_public_hygiene.py tools/audit_sample_data.py tools/benchmark_public_api.py tools/check_release_version.py tools/check_release_artifacts.py tools/release_artifact_metadata.py tools/export_public_repo.py tools/smoke_installed_wheel.py tools/smoke_public_snapshot.py tools/smoke_remote_install.py
python -m mypy src/jshs
python -m pytest tests/test_public_api.py tests/test_public_benchmark_tool.py tests/test_public_contracts.py tests/test_public_release_surface.py tests/test_public_documentation_contracts.py --cov=src/jshs --cov-report=term-missing --cov-fail-under=85 -q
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
python tools/smoke_remote_install.py --version 0.1.0a1
python tools/audit_full_release.py
python tools/audit_ci_constraints.py
python tools/audit_python_dependencies.py --json-out output/tools/python_dependency_audit.json
python tools/audit_maintainability.py
python tools/audit_complexity.py
python tools/llm_authoring_gate.py
python -m mypy --config-file mypy-v1-contracts.ini
$fullGateSha = git rev-parse HEAD
$fullGateReport = "output/tools/full_quality_gate/full-$fullGateSha.json"
python tools/full_quality_gate.py --profile full --include-web-build --include-topn-slice --json-out $fullGateReport
python tools/validate_full_gate_report.py $fullGateReport --expected-profile full --expected-commit $fullGateSha --require-web-build --require-topn-slice
```

The V1 panel-native breaking refactor has a separate reproducible benchmark.
Fixed inputs and hashes live under `tools/benchmarks/v1_panel_native/`; the
candidate command is local evidence only and always reports
`formal_eligible=false`:

```powershell
python tools/benchmark_v1_panel_native.py verify-inputs
python tools/benchmark_v1_panel_native.py candidate --cases P0 --warmups 0 --repeats 1
python tools/benchmark_v1_panel_native.py paired `
  --baseline-worktree <baseline-clean-worktree> `
  --candidate-worktree <candidate-clean-worktree>
```

Formal P1-P5 acceptance requires two independent clean worktrees, exact
canonical financial digest equality, paired wall-time samples, and process-tree
peak RSS measurements. A dirty-worktree run fails closed and cannot establish a
baseline. See the refactor plan's section 12 and `tools/README.md` for the full
protocol.

The SoftwareX paper evaluates the repository's actual user-supervised,
Codex-operated rule-strategy workflow. The original longitudinal case fixes one
historical objective and mutable generated module; a post-hoc audit verifies 22
unique candidates, 21 source transitions, their states and timing, and two user
events. A later amended campaign removes task-level candidate and search-time
ceilings, carries six related rule families through 28 valid development
candidates to six first passages, then evaluates every unchanged terminal source
once on sealed 2024-2025 data. None passes the sealed joint objectives. These
observations are not represented as zero-intervention autonomy, future
profitability, independent replication, or a human-productivity comparison.
The supporting 162-sample contract benchmark uses a deliberately narrow generic
Python compile/one-execution comparator: it detects 0/108 modeled faults versus
JSHS's 108/108, while both accept 54/54 clean controls. This isolates domain
fault visibility and is not an agent-feedback or alternative-backtester result.

Verify the primary frozen identities:

```powershell
Get-FileHash -Algorithm SHA256 tools/paper_experiments/protocol_longitudinal_search_20260812.json
Get-FileHash -Algorithm SHA256 tools/paper_experiments/protocol_workflow_trace_audit_20260814.json
Get-FileHash -Algorithm SHA256 tools/paper_experiments/protocol_prospective_multitask_workflow_20260814.json
Get-FileHash -Algorithm SHA256 tools/paper_experiments/amendment_prospective_multitask_open_ended_20260814.json
Get-FileHash -Algorithm SHA256 strategy_library/generated/codex_paper_2021_2025_target_search.py
Get-FileHash -Algorithm SHA256 strategy_library/generated/codex_prospective_*_20260814.py
Get-FileHash -Algorithm SHA256 data/panel_cache/stock_daily.parquet
```

Replay the frozen first-passage source, rerun the supporting contract and
performance experiments, and measure the actual backtest command:

```powershell
python -m tools.paper_experiments.workflow_trace_audit `
  --output output/paper_experiments/reproduction/workflow_trace_audit.json

python -m tools.paper_experiments.prospective_multitask_workflow `
  --evidence-root output/paper_experiments/prospective_multitask_workflow_20260814 `
  audit

python tools/paper_experiments/final_strategy_replay.py `
  --protocol tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json `
  --output-dir output/paper_experiments/reproduction/final_strategy_replay_v2

python tools/run_paper_experiments.py contracts `
  --protocol tools/paper_experiments/protocol_contract_benchmark_20260812.json `
  --output-dir output/paper_experiments/reproduction/contracts

python tools/run_paper_experiments.py performance `
  --protocol tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json `
  --output-dir output/paper_experiments/reproduction/performance

python tools/paper_experiments/real_workflow_scaling.py `
  --protocol tools/paper_experiments/protocol_real_workflow_scaling_20260812.json `
  --output-dir output/paper_experiments/reproduction/real_workflow_scaling
```

The interactive 22-iteration search and six-task campaign are audited from
their frozen or amended protocols, per-candidate records, complete traces,
terminal sources, and sealed evidence; the audits recheck retained evidence but
do not regenerate adaptive Codex decisions. Internal performance claims require exact output
parity for all 20 pairs in each of seven cases. See
`docs/paper_submission/supplementary_material.md` for hashes, full results,
reproduction commands, and limitations.
The staged third-party procedure is
`docs/paper_submission/independent_reproduction_protocol.md`; the evaluated
release exports it as root `REPRODUCING.md` and runs cache-disabled offline
checks before any authorized market panel is added.

Both performance gates fail closed. `hotpath_smoke.py` requires the canonical
schema, benchmark parameters, and complete four-case set to match
`tools/hotpath_baseline.json`; missing, malformed, partial, or non-positive
measurements fail. Schema v2 uses three benchmark rounds, five wall-time batches
of at least 100 ms per case and round, explicit warmups, GC isolation, and the
minimum per-call sample; process CPU time is retained as diagnostics. Baselines
are refreshed only by the explicit maintenance command
`python tools/hotpath_smoke.py --update-baseline`.

## Project Status

Version `0.1.0a1` is an alpha package for public API hardening. APIs may change
before `0.1.0`, and changes are tracked in `CHANGELOG.md`.

Release-candidate artifacts are built by `.github/workflows/release-artifacts.yml`
on `v*` tags or manual workflow dispatch. Release steps and the export boundary
are documented in `OPEN_SOURCE_RELEASE.md`.

## License

MIT. See `LICENSE`.
