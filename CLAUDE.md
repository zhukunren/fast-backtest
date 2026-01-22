# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**急速回测系统** - A high-performance stock backtesting system for rapid batch testing of trading strategies on China's A-share markets (ChiNext, Sci-Tech Innovation Board). The system features modular architecture, multi-process parallelization, and memory optimization.

## Architecture & Data Flow

```
config/
  ├─ app_config.py      # Configuration manager (INI + environment variable overrides)
  └─ config.ini         # Default settings (MySQL, strategy path, backtest range, n_jobs)

core/
  ├─ global_store.py    # In-memory cache for FAST_PIPELINE mode
  └─ strategy_spec.py   # Strategy metadata parser (TopN rules, portfolio config)

data/
  └─ data_loader.py     # MySQL/Tushare data providers with LRU caching

indicators/
  └─ indicator_utils.py # Reusable technical indicator functions (RSI, MACD, Bollinger Bands, ATR, KDJ, ADX)

strategies/
  ├─ base.py               # BaseStrategy abstract class
  ├─ strategy_loader.py    # Dynamic import (module path or file path)
  ├─ strategy_utils.py     # Validation & normalization helpers
  ├─ builtin/              # Production strategies
  │  ├─ sma_cross.py       # SMA crossing strategy
  │  ├─ rsi30_rsi75d.py    # RSI-based strategy (default)
  │  ├─ breakout_20.py     # Breakout strategy
  │  ├─ mean_reversion_rsi.py
  │  ├─ ma2_ma10.py        # Moving average
  │  ├─ trade_template_top8_4x2.py # Framework template (TopN=8, portfolio=4x2)
  │  ├─ iter_121_trade_function_jf.py # AI-generated iteration example
  │  └─ common.py          # Shared utilities (prepare_ohlcv, apply_trade_filter, etc.)
  ├─ custom/               # User-defined strategies (gitignored *.py, tracked __init__.py)
  ├─ templates/            # Strategy templates for development
  └─ generated/            # Auto-generated/experimental strategies (gitignored)

backtest/
  ├─ engine.py          # Single-stock backtest: signal generation → trade building
  ├─ signal_processor.py     # TopN extraction from all stocks
  ├─ trading_processor.py    # Rolling position allocation
  ├─ net_value_processor.py  # Portfolio daily net value calculation
  └─ portfolio.py        # Full pipeline orchestration

main.py                  # Entry point: loads strategy → runs backtest → outputs results
```

## Execution Pipeline

```
[Config] → [Load Strategy] → [Joblib Parallel Backtest]
                                 ↓
                         [All Single-Stock Signals]
                                 ↓
                         [TopN Signal Extraction]
                                 ↓
                      [Rolling Position Allocation]
                                 ↓
                      [Portfolio Net Value Curve]
                                 ↓
                      [Output: signal_data/, trade_data/, net_value_unique_date/]
```

## Common Development Commands

### Run Backtest
```bash
# With environment variable (recommended for testing different strategies)
$env:STRATEGY_MODULE="strategies.builtin.sma_cross"
python main.py

# With config file
# Edit config/config.ini [strategy] module
python main.py
```

### Clean Output Before Testing
```bash
# Clear known output folders only
$env:CLEAR_OUTPUTS="1"
python main.py

# Nuclear option: delete all .csv/.xlsx recursively (careful!)
$env:CLEAR_ALL_TABLES="1"
python main.py
```

### Syntax Check
```bash
python -m py_compile *.py
python -m py_compile strategies/*.py backtest/*.py
```

### Basic Smoke Tests
```bash
python tests/test_basic.py
```

### Verify TopN Output for a Fixed Date
```powershell
# After running backtest, check TopN allocation on a specific date (e.g., 2025-05-16)
@'
import pandas as pd
df = pd.read_csv(r"output\signal_data\merged_signals.csv")
df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y-%m-%d")
print(df[df["trade_date"] == "2025-05-16"][["trade_date", "stock_code"]].head(10))
'@ | python -
```

## Key Configuration Variables

Edit `config/config.ini` or set environment variables (env var overrides INI):

| Key | Purpose | Default | Example |
|-----|---------|---------|---------|
| `STRATEGY_MODULE` | Strategy module path | From config.ini | `strategies.builtin.sma_cross` |
| `FAST_PIPELINE` | 1=memory mode (fast, no intermediate CSV), 0=file mode | 1 | `$env:FAST_PIPELINE="0"` |
| `RUN_BACKTEST` | 1=run backtest, 0=skip | 1 | |
| `COMPUTE_METRICS` | 1=compute backtest metrics, 0=signals only | 1 | |
| `N_JOBS` | Joblib processes (auto=detect CPU cores) | auto | `$env:N_JOBS="4"` |
| `CLEAR_OUTPUTS` | 1=clean known output folders before run | 0 | `$env:CLEAR_OUTPUTS="1"` |
| `CLEAR_ALL_TABLES` | 1=recursively delete all .csv/.xlsx | 0 | `$env:CLEAR_ALL_TABLES="1"` |
| `PRICE_CACHE_SIZE` | LRU cache limit for OHLCV data | 128 | |
| `AI_PROVIDER` | AI service provider (reserved for future use) | qwen | |
| `AI_MODEL` | AI model name (e.g., qwen-plus, qwen-max) | qwen-plus | `$env:AI_MODEL="qwen-max"` |
| `AI_BASE_URL` | AI service endpoint URL | Qwen compatible endpoint | |
| `AI_TEMPERATURE` | AI sampling temperature (0.0-1.0) | 0.2 | |
| `AI_MAX_TOKENS` | Max tokens for AI generation | 2500 | |
| `AI_TIMEOUT_SEC` | AI request timeout in seconds | 120 | |
| `AI_MAX_ITERS` | Max iterations for strategy refinement | 5 | |

## Strategy Development

### File Organization
- **Builtin strategies** (`strategies/builtin/*.py`): Official, production-ready strategies only
- **User strategies** (`strategies/custom/*.py`): Your experiments (gitignored)
- **Templates** (`strategies/templates/`): Starting points for new strategies (version-controlled)
- **Generated** (`strategies/generated/`): Auto-generated or AI strategies (gitignored)

### Creating a New Strategy
1. **Using Framework Template** (recommended): Copy `strategies/builtin/trade_template_top8_4x2.py` to `strategies/custom/my_strategy.py`
   - Pre-configured with TopN=8, portfolio=4x2 (adjustable via STRATEGY_META)
   - Pre-built infrastructure: limit-up protection, trade filtering, preprocessing
   - Minimal editable blocks: just add indicators and signal logic
2. **Using Basic Template**: Copy `strategies/templates/basic.py` to `strategies/custom/my_strategy.py`
   - Simpler template for custom TopN/portfolio configurations
   - Requires more manual setup
3. Modify **only the editable blocks** (marked with `<editable>` tags):
   - Indicators: Calculate technical metrics
   - TopN Features: Create ranking score
   - Timing Filter: Optional market condition filter (e.g., index-based)
   - Conditions: Buy/sell signal logic
4. Update `STRATEGY_META` if changing TopN or portfolio size
5. Run: `$env:STRATEGY_MODULE="strategies.custom.my_strategy"; python main.py`

### Strategy Interface Contract
Every strategy must:
```python
from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,                          # Stocks to select
        "sort_spec": ["-score"],              # Ranking: "-col" (desc), "col" (asc)
        "append_stock_code_tiebreaker": True, # Use stock_code for tie-breaking
        "portfolio_num_j": 5,                 # Portfolio positions
        "portfolio_num_i": 2,                 # Stocks per position
    }

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        # df has: open, high, low, close, volume, stock_code, trade_date
        # Must return df with:
        #   - "direction" column: "buy" / "sell" / ""
        #   - Ranking columns (e.g., "score") used by sort_spec
        # Signals generated on close (t), executed at next open (t+1)
        return df
```

### Template Features
- **Preprocessing**: Data normalization, date parsing, validation (read-only)
- **Index loading**: Optional cached MySQL index for market timing (e.g., CSI 300)
- **Limit-up protection**: Automatic gap-up filter by board (Main 9.8%, ChiNext 19.8%, ST 4.9%)
- **Trade sequencing**: Ensures proper buy→sell ordering

## Critical Coding Rules

### Data Processing
- **Always sort by `trade_date`** before using `shift()` or rolling windows to avoid alignment bugs
- Use `df.sort_values('trade_date', kind='mergesort').reset_index(drop=True)` for stability
- Validate no duplicate dates: `df['trade_date'].duplicated(keep=False).any()`

### Output Files
- Do **not** commit generated files: `.gitignore` excludes `*.csv`, `output/`, `signal_data/`, etc.
- Deterministic output requires consistent sorting: use `sorted(..., key=str.casefold)` for file lists
- For reproducibility in FAST_PIPELINE mode, save `strategy_spec.json` alongside results

### Logging
- **Avoid emoji in print logs**: Windows consoles are often GBK-encoded → `UnicodeEncodeError`
- Use ASCII-safe messages for production code

### Environment & Paths
- Project root is detected via `Path(__file__).resolve().parent` in `main.py`
- Config paths are relative to `repo_root` in `app_config.py`
- Always use `Path()` for cross-platform compatibility (Windows backslash handling)

## Testing & Validation

### No Formal Test Framework
Use small reproducible checks when modifying:
- Signal generation logic
- TopN merging
- Trade sequencing
- Net value calculations

### Validation Workflow
1. Run with `CLEAR_OUTPUTS=1` to remove stale outputs
2. Fix a test date (e.g., 2025-05-16)
3. Compare TopN allocation and return_date files with known-good baseline
4. Check for consistency (same signals, same positions, same returns)

### Common Validation Queries
```python
# Check TopN consistency
import pandas as pd
signals = pd.read_csv("output/signal_data/merged_signals.csv")
date_slice = signals[signals["trade_date"] == "2025-05-16"]
print(date_slice[["stock_code", "score"]].sort_values("score", ascending=False).head(10))

# Check portfolio net value
net_value = pd.read_csv("output/net_value_unique_date/merged_net_value_with_sum.csv")
print(net_value[["trade_date", "portfolio_return", "portfolio_net_value"]].tail(20))

# Check trading details for a position
trades = pd.read_csv("output/trade_data/000001.SZ_trades.csv")
print(trades[["entry_date", "entry_price", "exit_date", "exit_price", "return_pct"]])
```

## Commit Guidelines

- Use **imperative, short messages** (one line), often in Chinese following project history
- Example: "修复净值曲线计算" (Fix net value curve calculation)
- Include **problem statement** and **validation notes** for non-trivial changes
- If adding new environment variables, update this CLAUDE.md and README.md
- If modifying `strategies/builtin/`, ensure original strategies still pass reproducibility tests

## Known Pitfalls

1. **Stale CSV files**: Delete `output/` and run with `CLEAR_OUTPUTS=1` before re-running
2. **Non-deterministic sorting**: Always `sort_values()` + `reset_index()` before shifting
3. **Index misalignment**: Market index date range must cover strategy date range
4. **Memory explosion**: Reduce `PRICE_CACHE_SIZE` if OOM errors occur during batch backtest
5. **Signal filtering**: Ensure buy/sell signals don't overlap (use `apply_trade_filter()`)
6. **Limit-up edge cases**: Review ST stock definitions; China uses `*ST` prefix for warning

## Performance Tips

- **FAST_PIPELINE=1**: ~2-3× speedup vs. file mode by skipping CSV I/O
- **N_JOBS=auto**: Joblib detects CPU cores; override for restricted environments
- **Data caching**: LRU cache on OHLCV data (default 128 stock slots)
- **Batch size tuning**: See `Joblib` config in `app_config.py` for `batch_size` parameter

## AI Strategy Framework (Qwen Integration)

Configuration infrastructure for AI-driven strategy generation is in place:
- **Provider**: Qwen (compatible OpenAI API) via DashScope
- **Configuration**: All AI settings in `config/config.ini` under `[ai]` section and environment variables
- **Key Settings**:
  - `api_key` / `api_key_env`: API authentication (default env var: `QWEN_API_KEY`)
  - `model`: Model selection (qwen-plus, qwen-max, etc.)
  - `temperature`: Creativity level (0.0-1.0, default 0.2)
  - `max_tokens`: Output length limit (default 2500)
  - `max_iters`: Max refinement iterations (default 5)
  - `output_dir`: Strategy output directory (default: `ai/output/ai_runs/`)

**Status**: AI workflow modules (`ai/strategy_workflow.py`, `ai/qwen_client.py`) are currently disabled but can be restored from git history. Configuration framework remains active for future implementation.

**When Enabled**: AI-generated strategies would be placed in `ai/output/ai_runs/{timestamp}_{name}/` with structured iteration tracking and can optionally be promoted to `strategies/builtin/` for production use.
