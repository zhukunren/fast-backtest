# JSHS Strategy Research

Use this Desktop only plugin to screen A-shares, query historical strategy win
rates, and write and backtest daily strategies in a local JSHS V1 workspace. It works with a development checkout
or a public V1 source release that includes `tools/update_panel_online.py`
and `tools/codex_strategy.py`.

## First run in Codex desktop

1. Install the plugin, then open the writable JSHS V1 source directory in a
   local Codex chat. A source archive works without Git.
2. For a new data download, configure your TuShare access locally using `docs/full/data_onboarding.md`
   in the workspace. Run `$jshs-workspace-setup` to select a Python 3.11+
   environment and build or incrementally update the Parquet panel, stock
   catalog and trading calendar. For the first download, specify the desired
   history dates.
3. With a local panel or completed run, ask in Chinese, for example “上周五哪些股票的收盘价突破了此前 20 日高点？”
   or “这次回测有多少笔交易，胜率是多少？” The market research skill can also be selected
   as `$jshs-market-research`. Use `$strategy-research` for strategy authoring and improvement.

The workflow uses the JSHS workspace's authoring contract. Strategy code owns
causal features and raw intent. The framework owns execution, tradability,
costs, risk, and net asset value. Results are historical simulations, and
JSHS strategy modules should be treated as locally executable Python code.

## Data and privacy

The plugin supplies skills, read-only research helpers and a reference scaffold. Its Python
backtest reads data from the configured workspace and writes results under
its `output/` directory. The plugin has no hosted service or account login.
Codex processes the files and results it reads under the user's Codex
settings. The local update tool connects to the official TuShare HTTPS API
under the user's provider terms. Configure the Token in the local environment
or ignored `config/config.local.ini` so the update tool can resolve it.

## Development

Each skill lives under `skills/` with its own description and UI metadata. The panel
skeleton under `skills/strategy-research/references/` is a neutral interface
example. Maintainers use `docs/agent/CODEX_PLUGIN.md` in the development
checkout for repo-marketplace testing and submission preparation.
