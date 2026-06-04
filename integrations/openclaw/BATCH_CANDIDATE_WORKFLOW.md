# Batch Candidate Workflow

This is the OpenClaw example for batch candidate exploration.

It is intentionally small and reproducible:

1. generate several repo-local candidate strategy modules
2. run validation for each candidate
3. run backtest for each candidate on the offline smoke fixture
4. rank candidates by successful backtest completion and `final_net_value`
5. return one JSON payload that OpenClaw can reason over

## Command

```powershell
python integrations/openclaw/batch_candidate_example.py
```

## Candidate set

The current example generates three candidates:

- `openclaw_batch_fast_exit`
- `openclaw_batch_balanced`
- `openclaw_batch_slow_exit`

Each one uses the same simple class-based runtime contract but changes:

- `entry_step`
- `hold_days`
- `phase`

That is enough to produce different backtest behavior on the same offline fixture.

## Ranking rule

The example ranks candidates by:

1. `backtest.ok`
2. `backtest.final_net_value` descending

Validation results are still preserved per candidate, but validation is not used as the ranking key in this example because the offline smoke fixture is intentionally too small for promotion-oriented gates.

## Output shape

The JSON payload includes:

- `winner`
- `candidates`
- `candidate_count`
- `generated_kept`
- `note`

Each candidate entry includes:

- `slug`
- `module`
- `strategy_path`
- `entry_step`
- `hold_days`
- `phase`
- `validation`
- `backtest`
- `rank`

## Current verified result

The batch example was run against the repo's offline smoke fixture and selected:

- winner: `openclaw_batch_balanced`
- winner `final_net_value = 1.1560060155694938`
- winner `max_drawdown = 0.07143481505886758`

The exact values can drift if the offline fixture changes, but the important point is that OpenClaw receives a compact, ranked JSON payload without scraping console logs.

## Cleanup behavior

By default, the example removes the generated candidate files after the batch completes.

This keeps the repo clean while still proving that OpenClaw can:

- create candidate modules under `strategy_library/generated/`
- execute them through the V1 session service
- compare several candidate outcomes in one pass
