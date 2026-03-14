# Docs Index

This folder contains project documentation. Key areas:

- `docs/architecture/` - Architecture notes and module responsibilities.
- `docs/graphs/` - Generated call graphs and dependency visuals.
- `docs/validation/` - Validation and schema notes.
- `docs/ai/` - AI workflow and web-layer architecture.
- `docs/archive/` - Historical documents and snapshots.

Recommended reading order:

1. `docs/handbook.md` - Practical handbook (run chain, config, conventions, commands).
2. `docs/architecture/CURRENT_ARCHITECTURE.md` - Current architecture map (explicit strategy runtime / state machine canonical path).
3. `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md` - Refactor delivery summary and current validation status.
4. `docs/architecture/LAYERED_REFACTOR_2026-03-04.md` - Historical refactor analysis.
5. `docs/code_review.md` - Consolidated code review report (status tracking; canonical entry).
6. `docs/ai/README.md` - AI strategy generation workflow.

Recent note:
- Signal pipeline public entry is `backtest/signal/processor.py:run_signal_pipeline()`; older docs mentioning `save_signal_data()` are historical.
- TopN 交易段报告开关统一为 `run.build_topn_trade_segments_report`；旧的 `build_trade_segments` 配置名已废弃。
- `clear_memory_outputs()` now only clears `MemoryStore`; caller-specific strategy timing cache cleanup stays in app/web/ai entry layers.
- App-level global reset no longer hardcodes reset imports; `core/reset_registry.py` loads and runs registered reset callbacks.
- `BacktestContext.strategy` now uses `core/strategy_protocol.py:StrategyLike` instead of `Any`.
- `_run_portfolio_stage()` now returns `backtest/portfolio_stage.py:PortfolioStageResult`, so curve/assess share one portfolio-stage result contract.
- Runner normalizes `trade_days` once to `pd.DatetimeIndex` before portfolio/evaluation stages; downstream modules should treat it as an already-normalized contract.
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
- Strategy runtime is now explicit: use `core/strategy_runtime.py` plus
  `get_strategy_spec(module=strategy)` / `get_strategy_risk_config(module=strategy)`.
- Trade state machine lives only in `core/trade_state_machine.py`; `backtest/state_machine.py` has been removed.
- `MemoryStore` only exposes nested namespaces: `store.signals`, `store.prices`, `store.portfolio`.
- `docs/code_review.md` is the canonical report; `docs/code_review_20260306.md` is kept as a compatibility entry.
- `docs/graphs/` contains generated/historical snapshots and may lag behind `CURRENT_ARCHITECTURE.md`; treat the architecture doc as source of truth.
