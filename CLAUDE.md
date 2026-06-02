# CLAUDE.md

This file gives repository-specific guidance for Claude Code and other coding agents.

## Project

急速回测 is a performance-first daily A-share backtesting system. The main project only runs the V1 engine.

Current boundaries:

- Main CLI: `python main.py`
- Main runner: `backtest.portfolio_runner.run_portfolio_backtest_result()`
- Strategy contract: `class Strategy(BaseStrategy)` with `trade_function(df)`
- Web: strategy library only
- V2: `projects/engine_v2/` only, independent from the main project
- Research scripts and generated Web workflows are not part of the main system

## Architecture

```text
main.py
app/                     # session orchestration, diagnostics, summary, metadata
config/                  # dataclass config, INI/env parsing, explicit overrides
core/                    # shared infrastructure, schema, logging, metadata
core/caching/            # RuntimeCache, PriceDataCache, SharedPriceFrameCache, Parquet L2
runtime_lifecycle/       # process-level reset boundaries
trading/                 # market rules and signal guardrails
strategies/              # builtin/custom/generated/validated/templates
data/                    # market data, local source, MySQL, calendar, universe, panel
backtest/                # V1 engine: batch, single-stock, TopN, allocation, broker, net value
web/                     # strategy-library Flask/Vue UI
tools/                   # smoke, perf, data, strategy validation helpers
tests/                   # pytest suite
projects/engine_v2/      # standalone V2 project, no main-project imports
```

Main flow:

```text
main.py
-> app.run_application()
-> app.backtest_session_service.run_backtest_session()
-> app.runtime_bootstrap_service.RuntimeBootstrapService
-> strategies.load_strategy()
-> backtest.portfolio_runner.run_portfolio_backtest_result()
```

## Strategy Contract

```python
from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,
        "sort_spec": ["-score"],
    }

    def trade_function(self, df):
        return df
```

Rules:

- Sort by `trade_date` before every `shift()` or rolling calculation.
- Strategy emits raw signals; the engine runs the state machine.
- `sort_spec` columns must exist and be numeric/sortable.
- Use `strategies/templates/template.py` as the only current main-project template.
- Run `python tools/strategy_static_check.py <strategy.py>` before promoting a strategy.

## Caches

- `RuntimeCache`: run-scoped, single-process price frames and diagnostics.
- `PriceDataCache`: single-object price read facade.
- `SharedPriceFrameCache`: cross-process shared-memory frame cache; owner cleans up.
- `PriceParquetL2Cache`: local persistent L2 cache.

Do not add compatibility shims under root `core/` for removed cache/reset/state-machine modules.

## Web

`web/` is only a strategy library:

- catalog/detail/compare
- strategy-library backtest execution through V1 session facade
- JSON exports from `PortfolioArtifacts`

Do not reintroduce generated terminal routes, replacement-engine routes, or a separate Web backtest runner.

## Verification

Required after code or architecture changes:

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

Required when touching cache, state machine, panel, batch scheduling, net value, Web export, or hot paths:

```powershell
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

Useful focused tests:

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py tests/test_runtime_artifact_boundaries.py tests/test_documentation_contracts.py -q
python -m pytest tests/test_backtest_session_service.py tests/test_web_execution.py web/tests/test_library_regressions.py -q
```

## Coding Rules

- Keep hot-path changes simple and explicit.
- Prefer existing helpers over new abstraction.
- Do not add compatibility for deleted AI, research, V2 bridge, or old core cache modules.
- Do not commit generated CSV/XLSX/output artifacts.
- Keep file lists deterministic with `sorted(..., key=str.casefold)`.
- Avoid emoji in console/log output.
