# Docs Index

This folder contains project documentation. Key areas:

- `docs/architecture/` - Architecture notes and module responsibilities.
- `docs/graphs/` - Generated call graphs and dependency visuals (historical snapshots).
- `docs/validation/` - Validation and schema notes.
- `docs/ai/` - AI workflow and web-layer architecture.
- `docs/archive/` - Historical documents and snapshots.
- `docs/factor_research_plan.md` - Proposed factor-discovery pivot: architecture, metrics, and paper experiment plan.

Recommended reading order:

1. `docs/handbook.md` - Practical handbook (run chain, config, conventions, commands).
2. `docs/architecture/CURRENT_ARCHITECTURE.md` - Current architecture map.
3. `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md` - Refactor delivery summary.
4. `docs/code_review.md` - Code review report (all items fixed, kept for traceability).
5. `docs/ai/README.md` - AI strategy generation workflow.
6. `docs/factor_research_plan.md` - Factor-oriented research pivot for paper planning.

Notes:
- Signal pipeline public entry is `backtest/signal/processor.py:run_signal_pipeline()`.
- `docs/graphs/` contains historical snapshots and may lag; treat `CURRENT_ARCHITECTURE.md` as source of truth.
- `web/` module provides a Flask-based strategy library browser and backtest runner (see `web/README.md`).
