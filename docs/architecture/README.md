# Architecture 文档

本目录用于放置高层架构说明与依赖关系说明，便于快速定位系统边界与模块职责。

快速入口：
- 回测主链路概要：`docs/handbook.md` 第 5 节（回测流程）
- 历史完整总结：`docs/archive/COMPLETE_SYSTEM_SUMMARY.txt`
- 调用/依赖图：`docs/graphs/`（`call_graph.*`、`module_deps.*`）

核心分层（简版）：
```
strategies (信号) -> backtest/engine (单票) -> backtest/signal_processor (TopN)
                  -> trading_processor 或 broker_engine (组合/撮合)
                  -> net_value_processor (净值汇总)
```

