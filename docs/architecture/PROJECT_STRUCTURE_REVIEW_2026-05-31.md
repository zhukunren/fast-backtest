# Project Structure Review - 2026-05-31

This note records the status of the project-structure review raised on
2026-05-31. It is a triage and execution record, not the canonical architecture
map. For current structure, use `docs/architecture/CURRENT_ARCHITECTURE.md`.

## Verdict

The review is partially correct.

- Correct: the repo has real duplicated date-normalization code, and
  `engine_batch.py` remains a large orchestration module. The first safe split
  has moved panel-signal result assembly into `backtest/engine_batch_panel.py`.
- Partly correct: broad `core/` responsibility concerns are valid as a
  direction, but proposed file moves such as moving strategy runtime modules
  require import-boundary proof before implementation.
- Not adopted as-is: large directory reshuffles, dependency-injection rollout,
  and packaging changes are deferred. They carry a larger compatibility risk
  than the immediate value in this maintenance window.

## Adopted Plan

The accepted implementation path is incremental:

1. Reuse existing local helpers before adding new abstractions.
2. Only change equivalently failing date-normalization paths
   (`errors="raise"`), keeping tolerant parsing (`errors="coerce"`) unchanged.
3. Avoid moving public modules unless import-boundary tests prove the move is
   safe and worthwhile.
4. Keep every batch covered by focused pytest slices plus the offline smoke and
   fixed TopN slice checks.
5. Because this codebase is performance-sensitive, run `python tools/perf_smoke.py`
   after every code or architecture change. Add `python tools/hotpath_smoke.py`
   when touching hot paths such as price slicing, caches, state machine,
   net-value, batch scheduling, or panel paths.

## Completed In This Round

- Reused `core.invariants.ensure_trade_date_normalized()` across backtest,
  evaluation, diagnostics, broker, slot broker, shared-cache, market-timing,
  and signal helper paths.
- Added directory-scan import-boundary tests for `core`, `data`, and domain
  layers.
- Split panel-level `build_panel_signals(panel)` result assembly from
  `backtest/engine_batch.py` into `backtest/engine_batch_panel.py`, keeping
  `run_backtest_all_stocks(...)` as the public facade.
- Split batch result collection, skip diagnostics, T+1 aggregation, profile
  detail logging, and `BatchBacktestResult` construction into
  `backtest/engine_batch_collect.py`.
- Removed the remaining confirmed reverse dependencies from `core` to `data`
  by moving timing/index readers and shared-price MySQL construction into
  `data.timing_readers` and `data.shared_price_cache`.
- Removed `data` layer runtime `get_config()` fallback. Data readers now
  require explicit `cfg` or an explicitly supplied `config_loader`.
- Removed implicit config fallback from timing caches and market-rule helpers.
  Timing/board caches now require explicit cache instances and cache scopes;
  `BacktestContext` owns the run-scoped caches used by the V1 signal pipeline.
- Removed reset-registry callbacks for timing/board caches because those caches
  are no longer module-level runtime globals in the main path.
- Left special cases in place:
  - tolerant date parsing with `errors="coerce"`;
  - bottom-level helper implementations;
  - string event-date arrays used by the net-value simulator;
  - generated/custom strategy code.
- Fixed AI `BacktestExecutor` so the main run no longer forces
  `run.engine=v1`, and added a V2 result adapter that exposes the existing
  `PortfolioRunResult`-style contract to AI callers.
- Stabilized the market-state artifact-output test by making the expected
  stdout path explicit (`RUN_QUIET=0`, no `TAG_LOG_PATH`).

## Deferred

- Further large-scale splitting or rewriting of `engine_batch.py`.
- Moving `core/strategy_*` modules.
- Introducing a dependency-injection container.
- Adding a new data-source factory layer.
- Renaming public modules for naming consistency.
- Updating historical `research/` scripts that still import removed timing
  helper names from `core.market_timing`. Active `strategies/`,
  `web/strategy_library/`, `web/library.py`, and factor runner paths have been
  migrated and are guarded by import-boundary tests.

These are still candidates for a planned refactor, but should be handled under
the structural-debt guidelines and with import-boundary evidence.

## Validation

Latest local validation for this round:

```powershell
python -m pytest tests/test_batch_session_cache.py tests/test_import_boundaries.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_assess_weighting.py tests/test_assess_broker_mode.py tests/test_run_modes.py tests/test_price_frame_cache.py tests/test_market_timing.py tests/test_single_runner_plot.py tests/test_engine_helpers_copy_on_write.py tests/test_signal_payload_extra_columns.py tests/test_backtest_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_application_diagnostics.py tests/test_stage_output_writer.py -q
python -m pytest tests/test_price_frame_cache.py tests/test_market_timing.py tests/test_signal_processor_topn.py tests/test_import_boundaries.py -q
python -m pytest tests/test_import_boundaries.py tests/test_batch_session_cache.py tests/test_signal_processor_topn.py -q
python -m pytest tests/test_run_modes.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_backtest_diagnostics.py -q
python -m pytest tests/test_market_timing.py tests/test_signal_processor_topn.py tests/test_runtime_reset.py tests/test_market_rules.py tests/test_import_boundaries.py -q
python tests/test_offline_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/perf_smoke.py
python tools/hotpath_smoke.py
git diff --check
```

Performance status after the 2026-06-01 cleanup:

- Same-machine A/B against clean `HEAD=76534d3` shows this cleanup does not
  add a regression. Clean HEAD median compare was `0.472s` because offline
  smoke hit panel-auto fallback; the current working tree median compare was
  `0.112s`.
- The offline smoke environment is fixed to `PRICE_PANEL_SOURCE=off`.
- `backtest.engine_batch_panel`, panel readers, market-rank builders, and
  `SharedPriceFrameCache` are now loaded lazily on the branches that need them.
- `data/__init__.py` is a lazy facade, so simple calendar imports no longer
  pull in panel modules through `data_loader`.
- `python tools/perf_smoke.py --repeat-runs 5` still fails against the old
  2026-05-04 baseline: latest median compare `0.102s` versus baseline
  `0.075s` with a 20% tolerance. Do not rebaseline without a focused
  performance review.
- `python tools/hotpath_smoke.py --repeat 9` also passes.

The raw, broader review text is kept in
`docs/architecture/PROJECT_STRUCTURE_DETAILED_ANALYSIS.md` for traceability.
