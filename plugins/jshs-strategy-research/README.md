# JSHS Strategy Research

Use this Desktop only plugin to write, check, and backtest daily A-share
strategies in a local JSHS V1 workspace. It works with a development checkout
or a public V1 source release that includes `tools/update_panel_online.py`
and `tools/codex_strategy.py`.

## First run in Codex desktop

1. Install the plugin, then open the writable JSHS V1 source directory in a
   local Codex chat. A source archive works without Git.
2. Configure your TuShare access locally using `docs/full/data_onboarding.md`
   in the workspace. Run `$jshs-workspace-setup` to select a Python 3.11+
   environment and build or incrementally update the Parquet panel, stock
   catalog and trading calendar. For the first download, specify the desired
   history dates.
3. Check the reported trading-date coverage and audit result, then invoke
   `$strategy-research` with the dates, strategy and conditions you want to use.

The workflow uses the JSHS workspace's authoring contract. Strategy code owns
causal features and raw intent. The framework owns execution, tradability,
costs, risk, and net asset value. Results are historical simulations, and
JSHS strategy modules should be treated as locally executable Python code.

## Data and privacy

The plugin supplies instructions and a reference scaffold. Its Python
backtest reads data from the configured workspace and writes results under
its `output/` directory. The plugin has no hosted service or account login.
Codex processes the files and results it reads under the user's Codex
settings. The local update tool connects to the official TuShare HTTPS API
under the user's provider terms. Configure the Token in the local environment
or ignored `config/config.local.ini` so the update tool can resolve it.

## Development

The two skills are `jshs-workspace-setup` and `strategy-research`. The panel
skeleton under `skills/strategy-research/references/` is a neutral interface
example. Maintainers use `docs/agent/CODEX_PLUGIN.md` in the development
checkout for repo-marketplace testing and submission preparation.
