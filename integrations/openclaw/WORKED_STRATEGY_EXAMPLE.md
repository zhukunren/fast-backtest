# Worked Strategy Example

This is the concrete, reproducible OpenClaw example for this repo.

It shows the full loop:

1. scaffold a generated strategy from the canonical template
2. let the agent edit the generated file into a concrete strategy
3. validate the module
4. backtest the module against the offline smoke fixture
5. read the compact JSON payload instead of scraping console logs

## Command

```powershell
python integrations/openclaw/worked_example.py
```

## What the script does

- creates or overwrites `strategy_library/generated/openclaw_demo_alpha.py`
- starts from the normal `strategy_workflow init`-style scaffold path
- simulates the OpenClaw edit step by writing a small runnable strategy body
- prepares the offline smoke fixture under a temporary local-data root
- runs:
  - `run_validation("strategy_library.generated.openclaw_demo_alpha")`
  - `run_backtest("strategy_library.generated.openclaw_demo_alpha", "20250102", "20250331")`
- prints one final JSON payload

## Why this example matters

This example is intentionally practical:

- it proves OpenClaw can create a repo-local generated strategy
- it proves the generated strategy can be executed through the adapter
- it proves the adapter now emits clean JSON without extra console noise
- it shows that "validation reject" and "backtest completed" are two different signals

## Expected shape of the result

The JSON payload includes:

- `scaffold`
- `validation`
- `backtest`
- `strategy_path`
- `note`

The important interpretation rule is:

- if `backtest.ok=true`, the strategy ran through the V1 session service
- if `validation.ok=false`, the strategy failed the promotion-oriented protocol, not necessarily the runtime contract

## Current verified behavior

The worked example was verified on the repo's offline smoke fixture and produced:

- `module = strategy_library.generated.openclaw_demo_alpha`
- `backtest.status = completed`
- `backtest.final_net_value = 1.1560060155694938`
- `backtest.max_drawdown = 0.07143481505886758`
- `backtest.signal_stock_count = 1`
- `backtest.net_value_rows = 63`
- a non-empty `net_value_preview`
- a stable `run_id`, `log_path`, and `stage_timings_sec`

Validation may still return `REJECT` on this fixture because:

- the fixture only contains one tradable sample stock
- the default validation protocol expects stronger diversification and trade-count behavior than this toy fixture can satisfy

That behavior is expected and should be surfaced to OpenClaw instead of being hidden.
