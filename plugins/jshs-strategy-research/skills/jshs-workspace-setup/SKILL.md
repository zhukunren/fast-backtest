---
name: jshs-workspace-setup
description: Prepare and verify a complete JSHS checkout before using the strategy-research workflow.
---

# Workspace Setup

This plugin is a companion to the complete JSHS repository. Start here when the
current thread has not yet established that the working directory is a full
checkout.

## Locate The Checkout

1. Treat the current working directory as the candidate repository root.
2. Confirm that all of these paths exist before running strategy commands:
   - `pyproject.toml`
   - `tools/codex_strategy.py`
   - `tests/test_offline_smoke.py`
   - `strategy_library/generated/`
   - `config/config.example.ini`
3. If the paths are missing, move to the full checkout root or ask the user to
   clone it. Do not silently substitute the plugin directory or the public
   `src/jshs` snapshot.
4. Inspect `git status --short` and preserve unrelated user changes.

## Bootstrap

Use the repository's documented environment. On Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Do not install private data adapters or add credentials to the plugin. Keep
database tokens, Web admin tokens, vendor configuration, and absolute data paths
in local ignored files or environment variables.

## Verify

Run the smallest deterministic check first:

```powershell
python tests/test_offline_smoke.py
python tools/codex_strategy.py --help
```

If either check fails, classify the environment problem before authoring a
strategy. A missing database or market-data credential is not a reason to copy
one into the repository.

## Public Boundary

The full workspace contains internal engines, Web code, data adapters, research
records, and runtime output. The public release is produced by
`python tools/export_public_repo.py` and must be reviewed with
`OPEN_SOURCE_RELEASE.md`. Never publish the checkout root, `output/`, local
data, or Git history as a public package.

## Handoff

Once the repository checks pass, keep the measurement contract fixed and invoke
`$strategy-research`. If the user only needs the small public `jshs` API, use
the public documentation instead of loading the full-workspace strategy workflow.
