# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**急速回测系统** - A high-performance stock backtesting system for rapid batch testing of trading strategies on China's A-share markets (ChiNext, Sci-Tech Innovation Board). The system features modular architecture, multi-process parallelization, and memory optimization.

## Architecture & Data Flow

```
main.py                     # Entry point → delegates to app.run_application()

app/
  ├─ __init__.py             # Exposes run_application()
  ├─ application.py          # BacktestApplication: startup lifecycle orchestration
  ├─ runtime.py              # RuntimeContext dataclass (cfg, runtime_cache, run_id, etc.)
  └─ console.py              # WarningCollector for deferred warning output

config/
  ├─ app_config.py           # Configuration facade: INI parsing + env var overrides
  ├─ models.py               # Dataclass models (AppConfig, MysqlConfig, StrategyConfig, etc.)
  ├─ sections.py             # Section builders (build_mysql, build_backtest, etc.)
  ├─ parsing.py              # Low-level INI parsing utilities
  └─ config.ini              # Default settings

core/                        # Shared infrastructure (models, logging, utilities)
  ├─ constants.py            # Global constants
  ├─ exceptions.py           # Custom exception types
  ├─ models.py               # Core data models
  ├─ schema.py               # Data schema definitions
  ├─ validation.py           # Generic validation utilities
  ├─ config_validator.py     # Config-specific validation
  ├─ runtime_cache.py       # Minimal RuntimeCache for price frames and output cleanup
  ├─ strategy_spec.py        # StrategySpec / RiskControlSpec parser
  ├─ strategy_protocol.py    # Strategy type protocol
  ├─ strategy_runtime.py     # Strategy runtime helpers
  ├─ execution_policy.py     # ExecutionPolicy (run modes: signal/curve/full)
  ├─ market_rules.py         # A-share market rules (limit-up thresholds, boards)
  ├─ trade_state_machine.py  # Buy/sell state machine for signal sequencing
  ├─ normalizers.py          # Data normalization helpers
  ├─ data_utils.py           # DataFrame utility functions
  ├─ pipeline_io.py          # Pipeline I/O abstraction (memory vs file)
  ├─ output_utils.py         # Output directory management
  ├─ price_cache.py          # Price data cache
  ├─ returns_calculator.py   # Return calculation logic
  ├─ plotly_renderer.py      # Plotly chart rendering
  ├─ run_logger.py           # Run-level structured logger
  ├─ run_metadata.py         # Run metadata (run_id, timestamps)
  ├─ tag_logger.py           # Tag-based log output
  ├─ logging_utils.py        # Logging configuration helpers
  ├─ timing.py               # Performance timing utilities
  ├─ invariants.py           # Runtime invariant checks
  └─ reset_registry.py       # Global state reset between runs

data/                        # Data access layer
  ├─ data_loader.py          # Main data loader (MySQL/local dispatch)
  ├─ local_source.py         # Local CSV/Parquet file data source
  ├─ market_data.py          # Market data abstraction
  ├─ mysql_support.py        # MySQL connection and query helpers
  ├─ shared_price_cache.py   # Cross-process shared price cache
  ├─ trade_calendar.py       # Trading calendar (holiday-aware)
  └─ universe_utils.py       # Stock universe filtering

strategies/                  # Strategy modules own their indicator calculations
  ├─ base.py                 # BaseStrategy abstract class
  ├─ strategy_loader.py      # Dynamic import (module path or file path)
  ├─ validation.py           # Strategy contract validation helpers
  ├─ adapters.py             # Strategy adapter layer
  ├─ module_resolver.py      # Module path resolution
  ├─ builtin/                # Production strategies (version-controlled)
  │  ├─ breakout_20.py       # 20-day breakout strategy
  │  ├─ common.py            # Shared utilities (preprocess_ohlcv, finalize_signals)
  │  └─ offline_smoke.py     # Offline smoke test strategy
  ├─ custom/                 # User-defined strategies (gitignored *.py)
  ├─ templates/              # Strategy templates
  │  └─ guardrails.py        # apply_guardrails() for signal validation
  ├─ validated/              # Verified AI candidates (current validated package)
  └─ generated/              # Auto-generated/AI strategies (gitignored *.py)

backtest/                    # Backtest engine
  ├─ engine.py               # Public API facade (delegates to submodules)
  ├─ engine_batch.py         # Joblib parallel batch backtest (all stocks)
  ├─ engine_one_stock.py     # Single-stock backtest logic
  ├─ engine_metrics.py       # Trade building & equity curve from signals
  ├─ engine_helpers.py       # Shared helpers for engine modules
  ├─ portfolio_runner.py     # Full portfolio pipeline orchestration
  ├─ results.py              # Structured result dataclasses (run/stage/artifacts)
  ├─ single_runner.py        # Single-strategy runner
  ├─ risk_control.py         # Risk control (drawdown/NV-based position sizing)
  ├─ constraints.py          # Trade constraint enforcement
  ├─ costs.py                # Transaction cost model (commission, stamp tax, slippage)
  ├─ context.py              # Backtest context container
  ├─ metrics.py              # compute_max_drawdown()
  ├─ trade_calendar.py       # Backtest-specific calendar utilities
  ├─ topn_trade_segments.py  # TopN trade segment extraction
  ├─ signal/                 # Signal processing subpackage
  │  ├─ processor.py         # TopN signal extraction from all stocks
  │  ├─ precheck.py          # Pre-check signal validity
  │  ├─ inputs.py            # Signal input preparation
  │  └─ board_cache.py       # Board membership cache
  ├─ allocation/             # Position allocation subpackage
  │  ├─ allocator.py         # Rolling position allocator
  │  ├─ segment.py           # Trade segment builder
  │  ├─ candidates.py        # Allocation candidate selection
  │  ├─ reentry_policy.py    # Re-entry policy rules
  │  └─ trade_extraction.py  # Trade extraction from allocated positions
  ├─ netvalue/               # Net value calculation subpackage
  │  ├─ positions.py         # Portfolio position tracking & daily NV
  │  ├─ merge.py             # Multi-position net value merging
  │  └─ plot.py              # Net value chart rendering
  ├─ evaluation/             # Backtest evaluation subpackage
  │  ├─ assess.py            # Full assessment (20+ metrics)
  │  ├─ topn_signal_segments.py  # TopN signal segment analysis
  │  └─ trade_segment_summary.py # Trade segment summary statistics
  └─ broker/                 # Simulated broker subpackage
     ├─ engine.py            # Broker execution engine
     ├─ runner.py            # Broker-mode runner
     ├─ plan.py              # Order plan generation
     ├─ portfolio_allocator.py # Broker portfolio allocation
     ├─ market.py            # Market simulation (fills, slippage)
     └─ order.py             # Order dataclass

web/                         # Flask web UI for strategy library
  ├─ server.py               # Flask app & routes
  ├─ library.py              # Strategy library catalog & data access
  ├─ backtest_runner.py      # Web-triggered backtest execution
  ├─ data_reader.py          # Strategy file discovery & reading
  ├─ exporter.py             # Data export helpers
  ├─ templates/              # Jinja2 HTML templates
  ├─ strategy_library/       # Per-strategy config + cached results
  └─ tests/                  # Web-specific tests

ai/                          # AI strategy generation (Qwen integration)
  ├─ cli.py                  # CLI entry point
  ├─ client_factory.py       # LLM client factory
  ├─ qwen_client.py          # Qwen API client
  ├─ openai_client.py        # OpenAI-compatible client
  ├─ llm_client.py           # Abstract LLM client
  ├─ strategy_generator.py   # AI strategy code generation
  ├─ strategy_validator.py   # Generated strategy validation
  ├─ strategy_security.py    # Security sandbox for generated code
  ├─ iteration_engine.py     # Iterative refinement engine
  ├─ metrics_analyzer.py     # Backtest metrics analysis for AI feedback
  ├─ constraint_parser.py    # User constraint parsing
  ├─ dual_ai_engine.py       # Dual-AI generation engine
  ├─ web_server.py           # AI web server
  ├─ web_*.py                # AI web routes, jobs, templates, etc.
  └─ auth_system.py          # User authentication

tools/                       # Standalone utility scripts
  ├─ multi_strategy_backtest.py  # Batch multi-strategy runner
  ├─ ci_smoke.py                 # CI smoke test runner
  ├─ perf_smoke.py               # Performance benchmark
  ├─ check_topn_slice.py         # TopN output verification
  ├─ add_trade_date_indexes.py   # MySQL index helper
  └─ benchmark_ai_models.py      # AI model comparison

tests/                       # pytest test suite (50+ test files)

docs/                        # Project documentation
  ├─ architecture/           # Architecture docs & refactor history
  ├─ ai/                     # AI module documentation
  ├─ validation/             # Data validation docs
  └─ archive/                # Historical summaries
```

## Execution Pipeline

```
main.py → app.BacktestApplication.run()
  │
  ├─ [Config]         config.get_config() → AppConfig
  ├─ [Validate]       core.config_validator
  ├─ [Load Strategy]  strategies.load_strategy() → BaseStrategy instance
  │
  ├─ [Parallel Backtest]   backtest.engine_batch (Joblib N_JOBS)
  │     └─ Per stock: engine_one_stock → engine_metrics
  │
  ├─ [TopN Extraction]     backtest.signal.processor
  ├─ [Position Allocation] backtest.allocation.allocator
  ├─ [Net Value Curve]     backtest.netvalue.positions + merge
  ├─ [Risk Control]        backtest.risk_control (optional)
  ├─ [Evaluation]          backtest.evaluation.assess
  │
  └─ [Output]  output/{signal_data, trade_data, net_value_unique_date, run_meta}
```

## Common Development Commands

### Run Backtest
```bash
# With environment variable
$env:STRATEGY_MODULE="strategies.builtin.breakout_20"
python main.py

# With config file — edit config/config.ini [strategy] module
python main.py
```

### Run Tests
```bash
# Full test suite
pytest

# Specific test
pytest tests/test_basic.py -v

# CI smoke
python tools/ci_smoke.py
```

### Clean Output Before Testing
```bash
$env:CLEAR_OUTPUTS="1"
python main.py
```

### Web UI
```bash
python -m web
```

## Key Configuration Variables

Edit `config/config.ini` or set environment variables (env var overrides INI):

| Key | Purpose | Default | Example |
|-----|---------|---------|---------|
| `STRATEGY_MODULE` | Strategy module path | From config.ini | `strategies.builtin.breakout_20` |
| `FAST_PIPELINE` | 1=memory mode (fast), 0=file mode | 1 | `$env:FAST_PIPELINE="0"` |
| `OFFSET_DAYS` | Warmup trading days for indicators | 0 | `$env:OFFSET_DAYS="250"` |
| `COMPUTE_METRICS` | 1=compute metrics, 0=signals only | 1 | |
| `N_JOBS` | Joblib processes (auto=CPU cores) | auto | `$env:N_JOBS="4"` |
| `CLEAR_OUTPUTS` | 1=clean output folders before run | 0 | `$env:CLEAR_OUTPUTS="1"` |

## Strategy Development

### File Organization
- **Builtin** (`strategies/builtin/*.py`): Production strategies (version-controlled)
- **Custom** (`strategies/custom/*.py`): User experiments (gitignored)
- **Generated** (`strategies/generated/`): AI/auto-generated (gitignored)
- **Validated** (`strategies/validated/`): Verified AI candidates (current package)

### Creating a New Strategy
1. Copy `strategies/builtin/breakout_20.py` to `strategies/custom/my_strategy.py`
2. Modify `STRATEGY_META` and `trade_function()`
3. Run: `$env:STRATEGY_MODULE="strategies.custom.my_strategy"; python main.py`

### Strategy Interface Contract
```python
from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],        # Ranking: "-col" (desc), "col" (asc)
        "portfolio_num_j": 5,           # Portfolio positions
        "portfolio_num_i": 2,           # Stocks per position
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        # Input:  open, high, low, close, volume, stock_code, trade_date
        # Output: buy_signal_raw, sell_signal_raw (bool), direction ("buy"/"sell"/""),
        #         ranking columns (e.g., "score") matching sort_spec
        # Signals on close(t), executed at next open(t+1)
        return df
```

### Shared Utilities
- `strategies.builtin.common`: `preprocess_ohlcv()`, `finalize_signals()`
- Indicator calculations should stay inside each strategy module; do not add a shared indicator helper library.
- `core.dataframe_utils`: Column normalization and OHLCV validation
- `core.market_timing`: Timing filters, board membership, index/board data helpers
- `strategies.validation`: `validate_sort_spec_columns()` strategy contract checks
- `strategies.templates.guardrails`: `apply_guardrails()` signal validation

## Critical Coding Rules

### Data Processing
- **Always sort by `trade_date`** before `shift()` or rolling windows
- Use `df.sort_values('trade_date', kind='mergesort').reset_index(drop=True)`
- Validate no duplicate dates: `df['trade_date'].duplicated(keep=False).any()`

### Output Files
- Do **not** commit generated files: `.gitignore` excludes `*.csv`, `output/`, etc.
- Deterministic output: use `sorted(..., key=str.casefold)` for file lists

### Logging
- **No emoji in print logs**: Windows consoles are GBK-encoded
- Use ASCII-safe messages for production code

### Environment & Paths
- Project root: `Path(__file__).resolve().parent` in `main.py`
- Config paths: relative to `repo_root` in `app_config.py`
- Always use `Path()` for cross-platform compatibility

## Testing

The project uses **pytest** with 50+ test files in `tests/`.

```bash
pytest                              # Full suite
pytest tests/test_basic.py -v       # Single file
python tools/ci_smoke.py            # CI smoke
python tools/perf_smoke.py          # Performance benchmark
```

### Validation Workflow
1. Run with `CLEAR_OUTPUTS=1`
2. Fix a test date (e.g., 2025-05-16)
3. Compare TopN allocation with known-good baseline

## Commit Guidelines

- **Imperative, short messages** (one line), often in Chinese per project history
- Example: "修复净值曲线计算" (Fix net value curve calculation)
- Update CLAUDE.md if adding env vars or changing architecture

## Known Pitfalls

1. **Stale CSV files**: Run with `CLEAR_OUTPUTS=1` before re-running
2. **Non-deterministic sorting**: Always `sort_values()` + `reset_index()` before shifting
3. **Index misalignment**: Market index date range must cover strategy date range
4. **Signal filtering**: Buy/sell signals must not overlap (use `apply_trade_filter()`)
5. **Limit-up edge cases**: China `*ST` prefix = 4.9% limit; ChiNext/STAR = 19.8%

## Performance Tips

- **FAST_PIPELINE=1**: ~2-3x speedup by skipping CSV I/O
- **N_JOBS=auto**: Joblib detects CPU cores; override for restricted environments
- **Batch size**: See `Joblib` config in `app_config.py`

## AI Strategy Framework (Qwen Integration)

The `ai/` module provides AI-driven strategy generation via Qwen (OpenAI-compatible API):
- **Config**: `config/config.ini` `[ai]` section + env vars (`AI_PROVIDER`, `AI_MODEL`, etc.)
- **Pipeline**: `cli.py` -> `iteration_engine.py` -> `strategy_generator.py` -> validation -> backtest
- **Web UI**: Standalone Flask server in `ai/web_server.py`
- **Output**: Generated strategies in `ai/output/ai_runs/{timestamp}_{name}/`
