# Repository Guidelines

## Project Structure & Module Organization
- `main.py` orchestrates the pipeline: signal generation → TopN merge → rolling portfolio → net value.
- `backtest/` holds the batch engine and processors (`batch_engine.py`, `signal_processor.py`, `trading_processor.py`, `net_value_processor.py`, `portfolio.py`).
- `strategies/` contains base/loader/utils, templates in `strategies/templates/`, and builtin examples in `strategies/builtin/`.
- `data/`, `config/`, `core/` provide loaders, configuration, and shared helpers (strategy spec, in-memory store).
- `tests/` contains lightweight smoke and regression tests. `tools/` contains helper scripts.
- Outputs: backtest artifacts under `output/`; AI runs under `ai/output/ai_runs/`.

## Architecture Overview
```
data/ -> strategies/* -> backtest/batch_engine -> signal_processor -> trading_processor -> net_value_processor
                      -> TopN merge -> rolling portfolio -> net value
```
- `FAST_PIPELINE=1` keeps intermediate artifacts in memory via `core/global_store`.
- Batch backtest requires market cache (`performance.use_market_cache=1`).

## Build, Test, and Development Commands
- `python main.py`: run the full backtest workflow (requires DB data; Tushare may need network).
- `python -m py_compile *.py`: quick syntax check.
- `python tests/test_basic.py`: import/config/strategy smoke checks (DB required).
- `python tests/test_state_machine.py`: validates JIT vs non-JIT state machine consistency.
- `python tests/test_schema.py`: validates schema normalization rules.
- `python -m ai.cli --request "..." --name "demo"`: AI strategy generation loop.

## Coding Style & Naming Conventions
- Python, 4-space indentation; UTF-8 files; avoid emoji in logs (Windows console GBK risk).
- Prefer `snake_case` and descriptive filenames (e.g., `paper_*_data.py`).
- Determinism: always sort file lists with `sorted(os.listdir(...), key=str.casefold)` and sort by `trade_date` before any `shift()`/rolling alignment.

## Testing Guidelines
- No formal test framework; run scripts directly.
- When changing merge/trading logic, add a reproducible check and validate a fixed date slice (e.g., `tools/check_topn_slice.py --date 2025-05-16`).

## Commit & Pull Request Guidelines
- Commit messages: short, imperative, often Chinese (e.g., `fix net value curve`).
- PRs should include: problem statement, reproduction steps, determinism/cleanup notes, and any new env vars or output artifacts.

## Configuration & Output Tips
- Key env vars: `TUSHARE_TOKEN`, `CLEAR_OUTPUTS`, `CLEAR_ALL_TABLES`, `FAST_PIPELINE`, `STATE_MACHINE_JIT`, `NET_VALUE_JIT`, `LOOKBACK_DAYS`, `AI_OUTPUT_DIR`, `AI_LOG_DIR`.
- Run metadata and backtest logs are written to `output/run_meta/` and `output/logs/`; AI logs are written to `ai/output/logs/`.
- Generated data is gitignored (`output/`, `ai/output/`, `*.csv`).

## Security & Configuration Tips
- Keep secrets out of git; prefer `config/config.local.ini` or env vars for API keys/DB passwords.
- `CLEAR_ALL_TABLES=1` deletes all `*.csv`/`*.xlsx` under the repo; use only when intended.
- Run metadata masks sensitive env keys but still treat logs as internal artifacts.
