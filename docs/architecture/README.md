# Architecture 文档

本目录用于放置高层架构说明与依赖关系说明，便于快速定位系统边界与模块职责。

快速入口：
- 回测主链路概要：`docs/handbook.md` 第 5 节（回测流程）
- 历史完整总结：`docs/archive/COMPLETE_SYSTEM_SUMMARY.txt`
- 调用/依赖图：`docs/graphs/`（`call_graph.*`、`module_deps.*`）
- 分层重构分析：`docs/architecture/LAYERED_REFACTOR_2026-03-04.md`

核心分层（简版）：
```
strategies (信号) -> backtest/engine (单票) -> backtest/signal_processor (TopN)
                  -> trading_processor 或 broker_engine (组合/撮合)
                  -> net_value_processor (净值汇总)
```

说明：`backtest/signal_processor.py`、`backtest/trading_processor.py`、`backtest/broker_engine.py`、`backtest/net_value_processor.py`、`backtest/engine.py` 已改为 facade，具体实现分散在同目录的 `signal_*` / `trading_*` / `broker_*` / `net_value_*` / `engine_*` 模块中。

AI Web 层也已开始拆分：`ai/web_server.py` 的通用能力已迁移到 `ai/web_models.py`、`ai/web_utils.py`、`ai/web_templates.py`、`ai/web_results.py`、`ai/web_jobs.py`、`ai/web_generation.py`；任务类路由已迁移到 `ai/web_routes_jobs.py`，策略类路由已迁移到 `ai/web_routes_strategy.py`，页面/登录/静态资源路由已迁移到 `ai/web_routes_pages.py`。

