# Docs Index

This folder contains project documentation. Key areas:

- `docs/architecture/` - Architecture notes and module responsibilities.
- `docs/graphs/` - Generated call graphs and dependency visuals.
- `docs/validation/` - Validation and schema notes.
- `docs/ai/` - AI workflow and web-layer architecture.
- `docs/archive/` - Historical documents and snapshots.

Recommended reading order:

1. `docs/handbook.md` - Practical handbook (run chain, config, conventions, commands).
2. `docs/architecture/CURRENT_ARCHITECTURE.md` - Current architecture map (updated with latest run-mode split).
3. `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md` - Refactor delivery summary and status.
4. `docs/architecture/LAYERED_REFACTOR_2026-03-04.md` - Historical refactor analysis.
5. `docs/code_review.md` - Consolidated code review report (status tracking; canonical entry).
6. `docs/ai/README.md` - AI strategy generation workflow.

Recent note:
- `backtest/broker_engine.py` and `backtest/net_value_processor.py` facades were removed; use
  `backtest/broker/runner.py` and `backtest/netvalue/merge.py` directly.
- `backtest/assess.py` moved to `backtest/evaluation/assess.py`.
- `backtest/signal_processor.py` / `signal_inputs.py` / `signal_precheck.py` moved under
  `backtest/signal/`.
- `backtest/net_value_positions.py` / `net_value_merge.py` / `net_value_plot.py` moved under
  `backtest/netvalue/`.
- `backtest/broker.py` / `broker_plan.py` / `broker_market.py` / `broker_runner.py` / `order.py` /
  `portfolio_allocator.py` moved under `backtest/broker/`.
- `backtest/trading_allocator.py` / `trading_segment.py` / `topn_candidates.py` / `trade_extraction.py`
  moved under `backtest/allocation/`.
- `docs/code_review.md` is the canonical report; `docs/code_review_20260306.md` is kept as a compatibility entry.
