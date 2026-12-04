---
name: jshs-workspace-setup
description: Install the bundled JSHS V1 workspace on a desktop computer and run the synthetic-price example, or verify an existing development checkout.
---

# Workspace Setup

## Installed Plugin

When this skill includes a `runtime/.jshs-release.json` file, run the setup
script from this skill's `scripts/` directory. Use the user's active writable
workspace as the working directory. The setup creates a `jshs-workspace/`
subdirectory unless the user chose another destination.

- Windows x64: run `powershell.exe -NoProfile -File <absolute-skill-path>/scripts/start.ps1`.
- macOS: run `/bin/sh <absolute-skill-path>/scripts/start.sh`.

Use the absolute path of the installed skill file to locate the scripts. The
setup downloads pinned uv, prepares managed Python and the V1 dependencies,
then generates sample prices and runs V1 locally. Use the desktop's ordinary
command network permission if requested. Report the JSON summary's workspace,
Python executable, cumulative return, drawdown, and result paths. Label the
example as synthetic.

For real-market research, use an existing local Parquet bundle selected by the
user. The independent JSHS TuShare collector prepares such a bundle from the
user's terminal. Refer to the distribution's local market data guide.

## Existing Development Checkout

When the runtime bundle is absent, use a full JSHS development checkout.

## Locate The Checkout

1. Treat the current working directory as the candidate repository root.
2. Confirm that all of these paths exist before running strategy commands:
   - `pyproject.toml`
   - `tools/codex_strategy.py`
   - `tests/test_offline_smoke.py`
   - `strategy_library/generated/`
   - `config/config.example.ini`
3. If the paths are missing, move to the full checkout root or ask the user to
   clone it. Do not silently substitute the plugin directory or a partial
   source tree.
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

The development checkout contains the complete V1 engine, Web code, data
adapters, research records, and runtime output. Its public source candidate is
produced by `python tools/export_full_repo.py` and must be reviewed with
`OPEN_SOURCE_RELEASE.md`. Never publish the checkout root, `output/`, local
data, or Git history directly.

## Handoff

Once the repository checks pass, keep the measurement contract fixed and invoke
`$strategy-research`. Strategy authoring always targets the complete workspace
contract; there is no alternate package implementation.
