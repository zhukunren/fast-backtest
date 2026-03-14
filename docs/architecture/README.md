# Architecture 文档

本目录用于放置架构说明与依赖关系图，优先阅读顺序如下。

1. `docs/architecture/CURRENT_ARCHITECTURE.md`（当前真实架构，持续维护）
2. `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md`（本轮重构结果汇总）
3. `docs/handbook.md`（使用手册 + 主调用链）
4. `docs/graphs/`（generated / historical snapshots，可能仍包含已删除 facade）
5. `docs/architecture/LAYERED_REFACTOR_2026-03-04.md`（历史重构分析）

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
- `docs/graphs/` 与 `LAYERED_REFACTOR_2026-03-04.md` 仅作为历史辅助材料；模块命名若与当前代码冲突，以 `CURRENT_ARCHITECTURE.md` 为准。
- AI Web 层拆分说明见 `docs/ai/README.md` 与 `docs/ai/AI_ARCHITECTURE.md`。

