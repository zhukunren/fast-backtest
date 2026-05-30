# Active Entrypoints

This file is the short, current entry map. Use `docs/README.md` only when you need the full index.

## Read First

- `docs/handbook.md` - run flow, config, output conventions.
- `docs/architecture/CURRENT_ARCHITECTURE.md` - current code structure.
- `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` - active cleanup boundary.
- `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md` - repository slimness boundary and anti-bloat rules.
- `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md` - structural-debt rules.
- `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md` - strategy lifecycle rules.

## Verify

```powershell
python tools/ci_smoke.py
python tools/run_curated_regression.py --group gate
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/data_quality_audit.py --target local-source
python tools/update_panel_cache.py
```

## When To Use Which Tool

- Change trading, merge, execution, or cache behavior: run `tools/run_curated_regression.py --group gate`.
- Change core local hot paths: run `tools/hotpath_smoke.py`.
- Change data-source parsing or fallback behavior: run `tools/data_quality_audit.py`.
- Refresh V1 Parquet panel data before real backtests: run `tools/update_panel_cache.py`.
- Change strategy protocol or promotion rules: read `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md` first.
