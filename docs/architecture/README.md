# Architecture 文档

本目录用于放置架构说明与依赖关系图，优先阅读顺序如下。

1. `docs/architecture/CURRENT_ARCHITECTURE.md`（当前真实架构，持续维护）
2. `docs/handbook.md`（使用手册 + 主调用链）
3. `docs/graphs/`（`call_graph.*`、`module_deps.*`）
4. `docs/architecture/LAYERED_REFACTOR_2026-03-04.md`（历史重构分析）

当前回测核心链路（简版）：

```
strategies (signal)
-> backtest/engine (single stock + batch)
-> backtest/signal_processor (TopN merge/precheck/timing filters)
-> backtest/trading_allocator 或 backtest/broker_engine
-> backtest/net_value_processor
```

说明：

- `engine.py`、`signal_processor.py`、`broker_engine.py`、`net_value_processor.py` 为 facade。
- 组合编排入口在 `backtest/portfolio_runner.py`，single 模式在 `backtest/single_runner.py`。
- AI Web 层拆分说明见 `docs/ai/README.md` 与 `docs/ai/AI_ARCHITECTURE.md`。

