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

## Scheduled Validation

`.github/workflows/nightly-long-window.yml` runs the fixed 2024-01-01 through
2025-12-31 window at 02:30 Asia/Shanghai on business days. It uses the
`self-hosted`, `windows`, and `long-window-data` runner labels because the
runner must own `data/panel_cache/stock_daily.parquet`, its matching manifest,
and private local configuration. The profile reads selected stock codes from
the Parquet manifest rather than enumerating MySQL tables.

The workflow deliberately does not use `--allow-skip-on-error`. A missing
snapshot, unavailable MySQL instance, invalid credentials, or failed profile
must fail the job. It uploads the wrapper report and profile JSON from
`output/tools/long_window_validation/` on every run for diagnosis.

## Frozen V1 D4 Evidence

The 2026-07-17 V1 backend cutover used an external fail-closed harness rather
than the generic nightly wrapper. Its tracked index is
`docs/architecture/V1_D4_D5_RELEASE_EVIDENCE_2026-07-17.md`.

- Runtime candidate: `0aa2cc8694f91a718fb8d72751ef0a3d00937304`.
- Baseline: `c2c98c0667d89b2b0da27b4fc2830a23728709ae`.
- Panel SHA-256:
  `4de9a39439d41c4f3b69a63e676cffbc4dc481d1f3df1a0e61a9704e0ec68930`.
- Calendar SHA-256:
  `0ef7be00fd51bae29e9242ae3935c6ce0ca4ee28045b01b4209c3db887594095`.
- 20/100/500 stock-code SHA-256:
  `a14c6461779ded9eb836295a52fad1b7aab43d8cb548b8f9b1b81ecd7b550231`,
  `bf33c124ffb4b6d8cf06cc143dcc78b6fc4f4654e12edc5889c4ef771d053890`,
  `849c260f2ab580c9186969ac3f5c48d76daba03068a2244ba6e3d7f17f20e01f`.
- Five-engine canonical window: `2025-01-02..2025-03-31`, 20 stocks.
- Legacy long window: `2024-01-02..2025-12-31`, 500 stocks.
- TopN `2025-05-16`: expected missing slice; `2025-05-20`:
  `300061.SZ`, score `2.333572211451217`.

The final release performance matrix preserves all formal source reports and
their local failures. It does not treat the nightly wrapper as equivalent
evidence and does not permit missing local data to become a skip.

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

The `mysql_real` case supports either local MySQL or a configured Parquet
panel. Secrets must come from environment variables such as `MYSQL_PASSWORD`;
do not commit local credentials or generated reports.
