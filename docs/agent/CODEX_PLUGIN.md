# Codex Companion Plugin

`jshs-strategy-research` is a Desktop only Codex plugin for a writable local
JSHS V1 workspace. It supports the development checkout and a curated public V1
source release with the strategy authoring CLI.

## What Is Distributed

The plugin ZIP contains:

- `.codex-plugin/plugin.json` at the ZIP root;
- one square icon, used in the directory and composer;
- `jshs-workspace-setup`, which builds or refreshes the user's TuShare panel and audits it;
- `strategy-research`, which runs the fixed single-module authoring loop;
- one reference-only panel strategy skeleton for interface discovery;
- the plugin README and the project's MIT license.

The curated source release supplies the engine and CLI. Users run the daily
collector with their own authorized TuShare account and local credentials.
The development repository provides `marketplace.json` for local testing.

## Installation Shape

### Desktop user

1. Open the publisher's V1 source release in a local Codex chat. The workspace
   root should contain `tools/update_panel_online.py`, `tools/codex_strategy.py`
   and `strategies/templates/README.md`.
2. Install the plugin from the directory when available. Configure the TuShare
   Token on the user's machine as described in [data onboarding](../full/data_onboarding.md),
   then run `$jshs-workspace-setup` to update and audit the data.
3. Invoke `$strategy-research` with the desired dates and conditions once
   the local panel covers the requested period.

### Repo marketplace for development

In Codex desktop, select **JSHS Local Plugins** from the local marketplace for
this checkout. For CLI testing run the following from the development root:

```powershell
codex plugin marketplace add (Get-Location).Path
codex plugin add jshs-strategy-research@jshs-local
codex plugin list
```

The two repo marketplace descriptors live at `.agents/plugins/marketplace.json`
and `marketplace.json`. Start a new local chat to use the installed version.

## Compatibility Contract

The plugin assumes:

- Python 3.11 or newer;
- the dependencies in `requirements.txt`;
- the canonical commands in `tools/codex_strategy.py`;
- a writable checkout for generated strategies and run outputs;
- access to the TuShare data used by the collector;
- a mutable Parquet panel with its manifest, `stock_basic.csv` and
  `trade_calendar.csv` in the same directory after an update.

Treat strategies as trusted local Python code.

## Release Checklist

From a committed checkout, run `python tools/build_codex_plugin.py --output <new-directory>`. The report records each ZIP's SHA-256 and the source revision. Submit `jshs-strategy-research.zip` for the desktop plugin. The separately installable [workspace kit](../../projects/plugin_workspace/README.md) and [terminal collector](../full/plugin_local_market_data.md) are companion artifacts.

Before submitting the plugin archive:

- make an audited V1 public source release available using the
  [open-source release guide](../OPEN_SOURCE_RELEASE.md);
- run `python -m pytest tests/release/test_codex_plugin_bundle.py -q` and run
  `tools/smoke_full_public_repo.py` in the exported source;
- validate the plugin manifest, verify the ZIP has `.codex-plugin/plugin.json`
  at its root, include the referenced icon and skills with the MIT license,
  and inspect the file list for credentials, data, and runtime artifacts;
- test a fresh desktop installation against the compatible V1 release;
- provide the publisher's public product and installation page, published
  privacy policy, and support contact, then submit the ZIP from a verified
  developer organization through the [OpenAI Plugins dashboard](https://platform.openai.com/plugins).

For submission fields and the Desktop only flag, see the
[OpenAI submission guide](https://developers.openai.com/plugins/deploy/submission)
and [desktop-only plugins](https://developers.openai.com/plugins/deploy/desktop-only).
