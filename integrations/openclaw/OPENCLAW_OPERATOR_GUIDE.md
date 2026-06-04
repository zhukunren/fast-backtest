# OpenClaw Operator Guide

This guide is the practical contract for driving the repo from OpenClaw. It focuses on call order, prompt shape, and the JSON fields OpenClaw should rely on.

## 1. Scope

Use this guide when OpenClaw needs to:

- inspect whether the repo-local adapter is healthy
- scaffold a strategy file into `strategy_library/generated/`
- validate a strategy before backtesting it
- run one backtest and read a compact JSON summary
- repeat the edit -> validate -> backtest loop without touching the default V1 CLI

This guide does not change the main runtime chain. The default production entry remains `python main.py`.

## 2. Recommended call order

### Existing strategy module

1. `health`
2. `validate`
3. `backtest`
4. inspect `ok/status/reason/summary_preview/net_value_preview`
5. only if needed, rerun `backtest` with explicit overrides

### New generated strategy

1. `workflow init`
2. let OpenClaw edit `strategy_library/generated/openclaw_<name>.py`
3. `workflow run` or `workflow full`
4. if validation fails, fix the strategy first
5. only promote manually after a human review

### Why this order

- `health` proves the adapter and template files are present
- `validate` catches strategy contract and gate issues before a full backtest loop
- `backtest` is only useful once validation output is understandable
- the generated strategy file stays inside the repo and does not need `ALLOW_UNSAFE_STRATEGY_PATH=1`

## 3. Recommended OpenClaw prompts

### Prompt A: health check

```text
Run the repo-local OpenClaw health check and summarize whether the adapter, templates, and protocol file are available.
Use: python integrations/openclaw/cli_adapter.py health
Return the parsed JSON and a one-line status.
```

### Prompt B: initialize a strategy

```text
Create a generated strategy scaffold named demo_alpha from the basic template.
Use: python integrations/openclaw/strategy_workflow.py init --strategy-name demo_alpha --template basic
Then open the generated file path and edit only the strategy logic sections.
```

### Prompt C: validate then backtest

```text
Validate and then backtest strategy_library.generated.openclaw_demo_alpha for 20250102-20250331.
Use the OpenClaw workflow helper first; if validation fails, stop and explain the failing gates.
If validation passes, return the backtest JSON summary with final_net_value, max_drawdown, and run_id.
```

### Prompt D: rerun with overrides

```text
Backtest strategy_library.generated.openclaw_demo_alpha with explicit overrides.
Use:
python integrations/openclaw/cli_adapter.py backtest --module strategy_library.generated.openclaw_demo_alpha --start-time 20250102 --end-time 20250331 --override run.run_mode=\"curve\" --override portfolio.engine=\"legacy\"
Parse the JSON and summarize status, reason, and the first rows from net_value_preview.
```

## 4. Commands OpenClaw should prefer

### Health

```powershell
python integrations/openclaw/cli_adapter.py health
```

### Validate one module

```powershell
python integrations/openclaw/cli_adapter.py validate `
  --module strategy_library.builtin.offline_smoke
```

### Backtest one module

```powershell
python integrations/openclaw/cli_adapter.py backtest `
  --module strategy_library.builtin.offline_smoke `
  --start-time 20250102 `
  --end-time 20250331
```

### Init generated strategy

```powershell
python integrations/openclaw/strategy_workflow.py init `
  --strategy-name demo_alpha `
  --template basic
```

### Full loop

```powershell
python integrations/openclaw/strategy_workflow.py full `
  --strategy-name demo_alpha `
  --template basic `
  --start-time 20250102 `
  --end-time 20250331
```

### Local HTTP mode

```powershell
python integrations/openclaw/local_http_adapter.py --host 127.0.0.1 --port 8765
```

## 5. JSON fields OpenClaw should trust

### Shared fields

- `ok`: overall boolean success
- `module`: strategy module that was requested
- `status`: high-level status such as `completed`, `failed`, or `skipped`
- `reason`: failure reason or skip reason when available

### Validation fields

- `decision`: validation verdict such as `PROMOTE`, `REJECT`, or equivalent
- `summary`: compact gate summary from the validation report
- `json_report`: path to the full machine-readable report
- `markdown_report`: path to the human-readable report

### Backtest fields

- `run_id`: V1 run id for traceability
- `final_net_value`
- `max_drawdown`
- `signal_stock_count`
- `duration_sec`
- `summary_preview`
- `net_value_preview`
- `stage_timings_sec`
- `log_path`

### Workflow fields

- `scaffold`: scaffold step result
- `validation`: nested validation payload
- `backtest`: nested backtest payload

## 6. Failure handling rules

### Validation failure

If `validate` or `workflow run/full` returns:

- `ok=false`
- `decision=REJECT`

then OpenClaw should stop the run, inspect `summary`, and fix the strategy before starting another backtest.

### Backtest failure

If `backtest` returns:

- `ok=false`
- `status=failed`

then OpenClaw should inspect `reason` first, then `log_path`, and only then retry with a narrower hypothesis.

### Unsupported path

Do not ask OpenClaw to load arbitrary external strategy files by default. Keep the file under:

- `strategy_library/generated/`
- `strategy_library/custom/`
- or a tracked module path inside `strategies/`

That avoids requiring `ALLOW_UNSAFE_STRATEGY_PATH=1`.

## 7. Override encoding

The CLI adapter accepts repeated `--override key=value` items.

Parsing rule:

- JSON literals are parsed when possible
- `true` / `false` become booleans
- other values stay as strings

Examples:

```powershell
--override run.run_mode=\"curve\"
--override portfolio.engine=\"legacy\"
--override run.compute_metrics=true
--override portfolio.max_positions=10
```

## 8. Verified offline smoke example

The adapter was verified against the repo's offline smoke fixture using:

- module: `strategy_library.builtin.offline_smoke`
- window: `20250102` -> `20250331`

Observed backtest summary:

- `status=completed`
- `final_net_value=1.247766181562825`
- `max_drawdown=0.0875020130831232`
- `signal_stock_count=1`
- `net_value_rows=63`

The same run also showed why OpenClaw should not assume `validate -> ok=true` for every working strategy: the baseline `offline_smoke` strategy can backtest successfully while still failing the promotion-oriented validation gates.
