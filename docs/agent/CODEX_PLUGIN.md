# Codex Companion Plugin

This repository includes `jshs-strategy-research`, a skills-only Codex companion
for the complete JSHS workspace.

## What Is Distributed

The plugin contains only:

- a manifest under `plugins/jshs-strategy-research/.codex-plugin/plugin.json`;
- `jshs-workspace-setup`, which verifies the checkout and offline smoke;
- `strategy-research`, which runs the fixed single-module authoring loop;
- one reference-only panel strategy skeleton for interface discovery;
- a repo-local marketplace descriptor at `marketplace.json`.

It deliberately excludes the backtest engine, real or vendor market data,
database configuration, `output/`, and credentials.
The engine remains in the complete checkout and its curated full-public source
export.

## Installation Shape

The plugin is intended to be installed from a local checkout:

1. Clone the complete repository and install its Python dependencies.
2. Add the checkout as a local marketplace using the Codex CLI's explicit
   marketplace command when required by the host.
3. Install `jshs-strategy-research@jshs-local`.
4. Open a new Codex thread in the checkout root and run
   `$jshs-workspace-setup`.

The conventional repo marketplace path is
`.agents/plugins/marketplace.json`. The repository also keeps an equivalent
root-level `marketplace.json` so a host can add the checkout as an explicit local
marketplace even when it does not allow marketplace metadata under `.agents`.
Copy the descriptor to the conventional path when the target host requires it.

## Desktop Installation

Run these commands from the complete checkout in a normal desktop terminal:

```powershell
New-Item -ItemType Directory -Force .agents\plugins | Out-Null
Copy-Item marketplace.json .agents\plugins\marketplace.json -Force
codex plugin marketplace add (Get-Location).Path
codex plugin add jshs-strategy-research@jshs-local
codex plugin list
```

The first two commands are only needed because this repository keeps the descriptor at
the root for hosts that cannot write the protected `.agents` directory. Start a new
Codex thread in the checkout root after installation.

## Compatibility Contract

The plugin assumes:

- Python 3.11 or newer;
- the dependencies in `requirements.txt`;
- the canonical commands in `tools/codex_strategy.py`;
- a writable checkout for generated strategies and run outputs;
- a local `stock_basic.csv` and `trade_calendar.csv` sidecar for curve/assess and
  local-price smoke; no TuShare token or database is required for that fixture.
- a TuShare token and MySQL are required only when a maintainer builds a new
  distributable panel with `tools/build_panel_parquet.py`.

It does not claim to sandbox uploaded Python. Treat strategies as trusted local
code and use process or container isolation for untrusted workloads.

## Release Checklist

Before publishing a GitHub repository or plugin archive:

- run `python tools/audit_full_release.py` and the full-public source checks;
- run the plugin validator from the Codex plugin-creator skill;
- run `python tests/test_codex_plugin_bundle.py`;
- inspect the bundle list for secrets, local paths, data, and generated artifacts;
- test installation from a clean clone, not from the developer's cached plugin.

Keep the plugin version and marketplace entry aligned. Use the Codex cachebuster
helper for local iteration instead of hand-editing marketplace metadata.
