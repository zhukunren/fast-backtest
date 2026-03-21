# Architecture 文档

本目录用于放置架构说明与依赖关系图，优先阅读顺序如下。

1. `docs/architecture/CURRENT_ARCHITECTURE.md`（当前真实架构，持续维护）
2. `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md`（本轮重构结果汇总）
3. `docs/architecture/REFACTOR_ROADMAP_2026-03-20.md`（当前增量重构路线图与实施状态）
4. `docs/handbook.md`（使用手册 + 主调用链）
5. `docs/graphs/`（generated / historical snapshots，可能仍包含已删除 facade）
6. `docs/architecture/LAYERED_REFACTOR_2026-03-04.md`（历史重构分析）

当前回测核心链路（简版）：

```
strategies (signal)
-> backtest/engine (single stock + batch)
-> backtest/signal/processor (TopN merge/precheck/timing filters)
-> backtest/allocation/allocator 或 backtest/broker/runner
-> backtest/netvalue/merge
```

说明：

- `engine.py`、`signal/processor.py` 为聚合入口；组合编排已直接依赖 `broker/runner.py`、`netvalue/merge.py`。
- 组合编排入口在 `backtest/portfolio_runner.py`，single 模式在 `backtest/single_runner.py`。
- `app/application.py` 已收口为生命周期编排，执行细节拆分到 `runtime_bootstrap_service.py`、`backtest_execution_service.py`、`diagnostics_service.py`、`run_summary_service.py`、`artifact_export_service.py`。
- `data/` 仅保留运行时数据域；研究策略、扫描脚本已迁到 `research/`，共享辅助模块已收敛到 `research/common/`。
- 运行时策略模块加载只接受 `class Strategy(BaseStrategy)`；模板风格文件通过 `strategies.factory.create_strategy_class(...)` 导出该契约。
- 组合阶段结果对象现已显式携带 broker orders/fills，以及 legacy/slot 的 processed/risk/cost 产物；最终 `PortfolioRunResult` 进一步显式挂载 `PortfolioArtifacts`，诊断与 Web 导出主链优先消费该对象而非回读 `MemoryStore`。
- `web/backtest_runner.py` 与 `web/library.py` 也已切到 `run_portfolio_backtest_result()`，策略库缓存导出优先消费显式 artifacts。
- `web/exporter.py` 现在同时承载共享 payload builder，`web/library.py` 复用同一套导出构建逻辑，避免两处重复 JSON 组装。
- `docs/graphs/` 仅作为历史辅助材料；模块命名若与当前代码冲突，以 `CURRENT_ARCHITECTURE.md` 为准。
- AI Web 层说明见 `docs/ai/README.md` 与 `docs/ai/AI_ARCHITECTURE.md`。
- Web 策略库浏览器说明见 `web/README.md`。
