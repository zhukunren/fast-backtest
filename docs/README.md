# Docs Index

This folder contains project documentation. Key areas:

- `docs/architecture/` - Architecture notes and module responsibilities.
- `docs/graphs/` - Generated call graphs and dependency visuals (historical snapshots).
- `docs/validation/` - Validation and schema notes.
- `docs/ai/` - AI workflow and web-layer architecture.
- `docs/archive/` - Historical documents and snapshots.
- `docs/factor_research_plan.md` - Proposed factor-discovery pivot: architecture, metrics, and paper experiment plan.
- `docs/factor_subsystem_implementation_plan.md` - Independent factor subsystem implementation record and status tracker.

Recommended reading order:

1. `docs/handbook.md` - Practical handbook (run chain, config, conventions, commands).
2. `docs/architecture/CURRENT_ARCHITECTURE.md` - Current architecture map.
3. `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md` - Refactor delivery summary.
4. `docs/code_review.md` - Code review report (all items fixed, kept for traceability).
5. `docs/ai/README.md` - AI strategy generation workflow.
6. `docs/factor_research_plan.md` - Factor-oriented research pivot for paper planning.
7. `docs/factor_subsystem_implementation_plan.md` - Factor domain implementation phases and completed status.

Notes:
- Signal pipeline public entry is `backtest/signal/processor.py:run_signal_pipeline()`.
- `docs/handbook.md` 中的输出章节已包含主程序回测诊断文件 `output/run_meta/<run_id>_diagnostics.json`。
- `app/diagnostics_service.py` 负责主程序回测结束后的诊断后处理，并已拆分为单次回测诊断与多起始点复跑诊断两层。
- 诊断配置已从 `[ai]` 独立到 `config/config.ini` 的 `[diagnostics]` section。
- 因子研究子系统采用独立 `factors/` + `factorlab/` 分层，并通过 `tools/evaluate_factor.py` 作为独立入口，不嵌入主回测链。
- `docs/graphs/` contains historical snapshots and may lag; treat `CURRENT_ARCHITECTURE.md` as source of truth.
- `web/` module provides a Flask-based strategy library browser and backtest runner (see `web/README.md`).
