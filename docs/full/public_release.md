# V1 Full Public Edition

This is the release contract for the complete V1 daily A-share backtesting
workspace, the project's only maintained public source surface. It includes the
Python engine, command-line workflow, data adapters, strategy API, Web service,
and Vue frontend.

## Clean install

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install --no-deps -e .
Copy-Item config\config.quickstart.ini config\config.local.ini
```

Build the Web frontend before starting the service:

```powershell
cd web\frontend
npm ci
npm run build
cd ..\..
```

The Web service defaults to `http://127.0.0.1:5000`. Prepare the local data
bundle with the daily collector before running `python main.py` or Web backtests.

## Codex desktop

Open this source directory in a local Codex desktop chat with the JSHS Strategy
Research plugin installed. Configure your own TuShare Token locally using
the [data onboarding guide](data_onboarding.md#build-and-update-the-tushare-panel).
Run `$jshs-workspace-setup` to update the Parquet panel and check its manifest
and trading-date coverage. Select the required history interval on the first install.

Invoke `$strategy-research` with the strategy, dates and execution conditions
after the updated panel covers your interval. The local authoring workflow starts
at [strategies/templates/README.md](../../strategies/templates/README.md),
and writes generated strategies and results in this workspace.

## Market data

The updater builds a local Parquet bundle containing `stock_daily.parquet`,
`stock_basic.csv`, and `trade_calendar.csv` in one directory.
The required daily columns are `trade_date`, `stock_code`, `open`, `high`,
`low`, `close`, and `volume`. Real or vendor data is not included in this
repository; users are responsible for their provider agreement and schema.

Use `python tools/update_panel_online.py --mode auto --verify` with your locally
configured TuShare access and the desired date range. The tool chooses a full
build or an incremental update based on the target panel. See [credentials and
commands](data_onboarding.md#build-and-update-the-tushare-panel).

Runtime stock selection and execution dates use the distributed sidecars;
runtime index/board timing and benchmark curves use AkShare without a token. This is
token-free, but index consumers still require network access unless a local
index fixture is provided. Never publish a maintainer token in source,
examples, fixtures, logs, or release artifacts.

## Web security

The Web service executes uploaded Python as trusted administrator code. It is
not a sandbox. Keep the service loopback-only for local use; remote deployment
requires a high-entropy `WEB_ADMIN_TOKEN`, HTTPS behind a trusted reverse proxy,
rate limiting, and an isolated process or container for untrusted strategy
code. See `docs/full/web.md` and `SECURITY.md` before exposing the service.

## Public strategy boundary

The CLI source includes the `offline_smoke` and `breakout_20` examples. The
Web catalog is intentionally seeded with the deterministic
`public_offline_smoke` demo; it has no private or generated strategy snapshots.
Generated, validated, private, and research strategies are excluded. Users can
add their own strategies under the documented strategy contract.

## Release verification

The `full-public-ci` workflow first exports committed source into
`output/full_public_ci`. It audits that candidate, installs its Python
dependencies there, and runs the complete offline and Web smoke from that
directory. The release smoke previews the TuShare updater and runs the
authoring CLI against the internal offline fixture. The smoke owns frontend
installation, both coverage configurations, type checking, and the build.
Internal checkout validation remains in `full-ci`.
Export reads raw Git blobs in a batch and keeps the existing file selection,
redaction, manifest, and single-file fallback behavior.
The candidate includes the declared runtime packages and built-in factor templates.
The public factor source under `projects/factor_research/` consists of the entrypoint,
the runtime package, and reusable templates with their configurations. The export
omits private project workloads and generated candidates, and includes the generated
factor package initializer.

From a clean exported checkout, run:

```powershell
python tools\audit_full_public_surface.py
python tools\smoke_full_public_repo.py
```

The export source is generated from tracked files only:

```powershell
python tools\export_full_repo.py --clean
```

Development exports may temporarily include the exporter-owned release files
before they are committed. Before publishing, commit the reviewed release
changes, export from a clean worktree, and verify in
`FULL_PUBLIC_RELEASE_MANIFEST.json` that `source_worktree_dirty` is `false`,
`untracked_release_inputs` is empty, and `generated_from_tracked_files` is
`true`.

Do not publish `output/`, local data, caches, `config/config.local.ini`, or the
internal repository history. Publish the contents of the exported directory as
a new repository after an independent secret and license review.
