# Long-Window Validation

Long-window validation is the reproducible evidence path for real-data runs that
are too expensive or environment-specific for the default smoke suite.

## Local Or Nightly Command

```powershell
python tools/run_long_window_validation.py --case mysql_real --start-date 20240101 --end-date 20251231 --stock-limit 500 --json-out output/tools/long_window_validation/latest.json
```

Use `--allow-skip-on-error` only on developer machines where MySQL or panel data
is intentionally unavailable:

```powershell
python tools/run_long_window_validation.py --allow-skip-on-error
```

CI or nightly jobs should omit `--allow-skip-on-error`, so missing data,
misconfigured credentials, or performance-budget failures stop the run.

## Performance Budget

Pass a budget file when the run should enforce elapsed or stage limits:

```powershell
python tools/run_long_window_validation.py --budget docs/validation/performance_budget.example.json --baseline output/tools/long_window_validation/baseline.json
```

The wrapper writes:

- a profile JSON from `tools/profile_backtest.py`;
- an optional budget JSON from `tools/performance_budget.py`;
- a top-level long-window report containing commands, paths, return codes, and
  final status.

## Data Requirements

The default `mysql_real` case depends on local MySQL or configured panel data.
Secrets must come from environment variables such as `MYSQL_PASSWORD`; do not
commit local credentials or generated reports.
