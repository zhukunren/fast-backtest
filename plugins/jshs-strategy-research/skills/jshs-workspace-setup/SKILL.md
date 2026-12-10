---
name: jshs-workspace-setup
description: Set up or refresh a local JSHS V1 A-share data bundle from TuShare before using the strategy-research workflow in Codex desktop.
---

# Workspace Setup

Use a local Codex desktop chat with the publicly distributed JSHS V1 source or
the development checkout open as its workspace.

## Locate The Checkout

1. Start at the current workspace root. Confirm that these paths exist:
   - `pyproject.toml`
   - `requirements.txt`
   - `constraints-ci.txt`
   - `tools/update_panel_online.py`
   - `tools/data_quality_audit.py`
   - `tools/codex_strategy.py`
   - `strategy_library/generated/`
   - `config/config.example.ini`
   - `strategies/templates/README.md`
2. If the paths are missing, locate an existing compatible workspace or ask
   for the V1 release linked by the publisher.
3. Read root `AGENTS.md` and inspect Git status when available. A source
   archive works without Git metadata. Preserve the user's existing files.

## Bootstrap

Use the project's working Python 3.11 or newer environment if it already has
the dependencies. Otherwise create a local virtual environment from the
workspace root. On Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -c constraints-ci.txt
```

On macOS or Linux use `.venv/bin/python` for installation and subsequent
commands. Use the same interpreter for updating, verification and backtesting.

## Update TuShare data

Follow `docs/full/data_onboarding.md` for the TuShare update workflow. The user
configures their own TuShare Token in the local `TUSHARE_TOKEN` environment or
the ignored `config/config.local.ini`. Keep the Token outside the chat,
commands, logs and artifacts. The updater resolves it locally and sends it to
TuShare's HTTPS API.

1. Resolve the user's intended mutable Parquet path from the task or
   `panel.path`. Use the same path for the update, audit and later backtest.
2. When creating the first panel, use the requested history dates and include
   the strategy's warm-up period when known. Ask for the history interval if
   the task does not establish it. For a regular refresh of an existing panel,
   let the collector derive the start from its manifest. Use `--start-date`
   for an explicitly requested backfill and choose an end within the available
   completed market sessions.
3. Preview the plan with `--dry-run`, then run `tools/update_panel_online.py`
   with the same parameters, `--mode auto` and `--verify`. Pass `--output`
   explicitly. If an existing panel lacks a compatible manifest, `auto`
   reports the failure. Preserve it and use a new mutable destination for an
   authorized rebuild.
4. Run the manifest audit on the actual updated panel:

```powershell
python tools/data_quality_audit.py --target panel-manifest --input "data/panel_cache/stock_daily.parquet"
```

Use the selected panel path in place of the example. Report the update mode,
panel path, earliest and latest actual trading days, row count and audit
result. Base readiness on the completed download, actual coverage and audit.
If access, coverage or the audit fails, report the relevant TuShare or
local-data issue before proceeding with a backtest for the affected interval.

## Handoff

Proceed with `$strategy-research` on the verified Parquet panel, stock catalog
and trading calendar. Use the chosen panel for the fixed authoring contract
and all iterations of the task.
