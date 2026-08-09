# JSHS Strategy Research Codex Plugin

This is a skills-only Codex companion for the JSHS full workspace. It teaches Codex how
to prepare a complete checkout and run the repository's deterministic strategy-authoring
workflow.

The plugin is intentionally not a standalone backtesting package. It does not contain
the engine, market data, generated output, credentials, MCP servers, or the internal
Git history. Users must obtain a complete JSHS checkout and install its Python
dependencies separately.

## Scope

The plugin provides two skills:

- `jshs-workspace-setup` checks that the current directory is a complete checkout,
  bootstraps the local Python environment, and runs a safe offline smoke.
- `strategy-research` keeps one fixed measurement contract while iterating one
  strategy module under `strategy_library/generated/`.
- `skills/strategy-research/references/panel_strategy_skeleton.py` is the only
  strategy-shaped source bundled for interface discovery; generated strategies
  and research results remain local checkout assets.

The strategy skill preserves the repository's ownership boundary: strategy code owns
causal features and raw intent; the framework owns tradability, execution, costs,
portfolio state, risk state, and NAV.

## Use With A Full Checkout

From a clean clone:

```powershell
git clone https://github.com/zhukunren/fast-backtest.git
Set-Location fast-backtest
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python tests\test_offline_smoke.py
```

Open Codex in the checkout root, then invoke `$jshs-workspace-setup` before the first
strategy task. The plugin must not be run from its own `plugins/jshs-strategy-research/`
directory.

## Local Plugin Development

The repository ships a repo-local marketplace descriptor at `marketplace.json` in the
checkout root for environments that support an explicit local marketplace path. If a
Codex installation requires the conventional `.agents/plugins/marketplace.json`
location, copy that descriptor to that location and keep its source path
`./plugins/jshs-strategy-research`.

After changing a local plugin, update its Codex cachebuster and reinstall it through
the selected local marketplace, then start a new thread so the new skills are loaded.

## Safety And Public Release

Treat any uploaded or generated strategy as trusted Python code. Do not commit
`.env`, tokens, database URLs, `output/`, local data, or private run artifacts.
The public release remains the curated `jshs` snapshot described by
`OPEN_SOURCE_RELEASE.md`; this companion plugin is an additional source-controlled
workflow and does not change that boundary.

Backtest metrics are research evidence, not investment advice. Validate data
licensing, point-in-time availability, execution assumptions, costs, and survivorship
before relying on a result.
