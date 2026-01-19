# Repository Guidelines

## Project Structure & Module Organization
- `main.py` orchestrates the pipeline: signal generation -> Top10 merge -> rolling "paper" portfolio -> net value.
- Backtest workflow lives in `backtest/` (engine, signal/trading/net value processors, portfolio runner).
- Data/config/core: `data/` (MySQL/Tushare loaders), `config/` (app_config + config.ini), `core/` (strategy_spec + global_store).
- Strategies: `strategies/` (base/loader), `strategies/strategy_utils.py` (shared helpers), templates in `strategies/templates/template.py`, builtins in `strategies/builtin/`, and temporary experiments in `strategies/generated/`.
- Indicators: `indicators/indicator_utils.py` for reusable indicator helpers.
- Generated data is gitignored under `output/` and `*.csv`.

## Build, Test, and Development Commands
- `python main.py`: run the full workflow. Requires local data sources (e.g., MySQL) and may need network access for Tushare.
- `python -m py_compile *.py`: fast syntax check before committing.
- `python tests/test_basic.py`: basic import/config/strategy smoke checks (DB required for data tests).
- `python -m ai.strategy_workflow --request "..."`: generate/iterate strategies with Qwen based on natural language goals.
- PowerShell env vars:
  - `$env:TUSHARE_TOKEN="..."` or `$env:TS_TOKEN="..."` for the trading calendar.
  - `$env:CLEAR_OUTPUTS="1"` to clean known output folders.
  - `$env:CLEAR_ALL_TABLES="1"` to delete all `.csv/.xlsx` recursively (dangerous).
  - `$env:PRICE_CACHE_SIZE="128"` to tune the price cache in `paper_trading_data.py`.

## Coding Style & Naming Conventions
- Python with 4-space indentation; UTF-8 source files.
- Prefer `snake_case` and descriptive filenames such as `paper_*_data.py`.
- Avoid emoji in `print()` logs (Windows consoles may be GBK and throw `UnicodeEncodeError`).
- Keep determinism: always sort input file lists with `sorted(os.listdir(...), key=str.casefold)` and sort by `trade_date` before any `shift()` or rolling alignment.

## Testing Guidelines
- No formal test framework. When changing trading/merge logic, add a small reproducible check (script or documented steps) and validate a fixed date slice (e.g., 2025-05-16 Top10 allocation).
- To avoid stale outputs, run with `CLEAR_OUTPUTS=1` when validating changes.

## Commit & Pull Request Guidelines
- Commit messages: short, imperative, one line; project history often uses Chinese. Example: "fix net value curve".
- PRs should include a problem statement, reproduction steps, determinism/cleanup notes, and any new env vars or output artifacts.

## Data & Git Hygiene
- Do not commit generated outputs; `.gitignore` excludes `*.csv` and the data folders listed above.
