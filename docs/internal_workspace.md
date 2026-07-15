# Internal Workspace

This document describes the private development workspace around the public
`jshs` alpha package. The public package README intentionally avoids these
internal entry points.

## Current Boundary

- Main internal entry point: `python main.py`
- Main internal engine: `backtest.orchestration.run_backtest()` returning schema-v2 `backtest.result.RunResult`
- Strategy runtime contract: `strategies/` keeps loading, validation, templates,
  and runtime boundaries; concrete strategies live under `strategy_library/`.
- Concrete strategy modules export `class Strategy(BaseStrategy)` and implement
  `trade_function(df)`.
- Web is only for strategy-library browsing, backtests, and comparison panels.
- Codex is the only active strategy-research agent. Its canonical worker and
  campaign entry points are `tools/codex_strategy.py` and
  `tools/codex_campaign.py`; old agent runtime, OpenClaw, and MCP surfaces are
  deprecated compatibility only.
- V2 is isolated under `projects/engine_v2/`; it is not called by the main
  project config, CLI, Web UI, or strategy loader.
- Research experiments and generated Web flows are outside the current main
  system.

## Internal Quickstart

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python tests/test_offline_smoke.py
python main.py
```

Choose a strategy:

```powershell
$env:STRATEGY_MODULE="strategy_library.builtin.offline_smoke"
python main.py
```

Common settings live in `config/config.ini`. Local private settings can be
placed in `config/config.local.ini`; do not commit secrets.

## A-Share Trading Semantics

- `portfolio.engine=legacy` and `portfolio.engine=broker` are separate,
  supported V1 engines. `legacy` keeps the historical vectorized return
  semantics; `broker` uses cash, orders, fills, and ledger accounting.
- The two engines are not parity implementations, so their trades, returns,
  drawdowns, and utilization are not expected to match. Any candidate or
  baseline comparison must bind the same engine and the same resolved
  validation protocol/config/data identity.
- `broker_replay_full` is an optional cross-engine observation only. It must not
  be interpreted as a legacy/broker equality gate.
- Default signal timing: `run.signal_available_at=after_close` and
  `exec_buy_timing=next_open`, avoiding same-close execution from after-close
  signals.
- Only set both `SIGNAL_AVAILABLE_AT=before_close` and
  `EXEC_BUY_TIMING=signal_close` when signals are visible before close and can
  actually be traded.
- `portfolio.force_close_mode=mark_to_market` values open positions at the
  window-end close without generating forced liquidation trades.
- `PORTFOLIO_FORCE_CLOSE_MODE=force` reproduces legacy forced liquidation, but
  bypasses window-end tradability checks and is not recommended for strict
  A-share backtests.

## Performance Path

- `FAST_PIPELINE=1` defaults to the in-memory result path and reduces disk I/O.
- Price reads prefer explicit `cfg` and run-level `RuntimeCache` to avoid
  implicit global state.
- Local Parquet panels can be refreshed with `tools/update_panel_cache.py`.
- `SOURCE_OFF_PRELOAD=1` preloads legacy per-stock tables into a shared cache
  when `panel.source=off`, useful for old-path batch comparisons.
- Pydantic row validation is disabled by default and should be enabled for data
  audit and troubleshooting only.

## Internal Verification

Run at least:

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

When touching caches, state machines, price slicing, panel paths, batch
scheduling, net value, or Web export, also run:

```powershell
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

The hotpath gate requires an exact schema/rows/repeat/case-set match and fails
closed for missing or malformed baselines. Use `--update-baseline` only for an
explicit full baseline re-freeze, never as an automatic CI fallback.

Curated regression entry points:

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

## Related Docs

- `docs/ACTIVE_ENTRYPOINTS.md` - shortest daily internal entry points.
- `docs/handbook.md` - internal run, config, directory, strategy, and validation
  handbook.
- `docs/agent/CODEX_ONLY_WORKFLOW.md` - canonical Codex strategy workflow,
  campaign freeze, sealed holdout, and engine comparison contract.
- `docs/architecture/CURRENT_ARCHITECTURE.md` - current internal architecture.
- `docs/architecture/PROJECT_9_SCORE_READINESS.md` - score target boundaries and
  performance budget.
- `strategies/templates/README.md` - AI strategy templates, feature selection,
  and self-check checklist.
- `tools/README.md` - tool quick reference.
- `web/README.md` - strategy-library Web UI.
