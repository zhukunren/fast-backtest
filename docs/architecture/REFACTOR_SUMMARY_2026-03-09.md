# 重构结果汇总（2026-03-09）

## 1. 目标与范围

本轮重构目标是收敛回测主链路的结构复杂度，重点包括：

1. 降低 `backtest` 内部隐式全局依赖。
2. 将平铺模块按领域归组，减少“同层文件过多”问题。
3. 拆出 assess 与 single 的独立实现，减少 `portfolio_runner.py` 负担。
4. 在不改变外部入口的前提下保持行为稳定。

---

## 2. 已完成改造

### 2.1 显式依赖（P0 关键进展）

`backtest/` 运行链路已不再直接调用：

- `get_config()`
- `get_strategy_spec()`
- `get_execution_policy()`
- `get_strategy_risk_config()`

主要变化：

- 新增回测上下文：`backtest/context.py`
- `run_portfolio_backtest(...)` 改为显式要求 `cfg/spec/execution_policy/risk_cfg`
- `core/pipeline_io.py` 已改为仅接受显式 `cfg`，不再隐式回退到 `get_config()`

### 2.2 backtest 子包化（P1 关键进展）

#### assess

- `backtest/assess.py` -> `backtest/evaluation/assess.py`

#### signal

- `backtest/signal_processor.py` -> `backtest/signal/processor.py`
- `backtest/signal_inputs.py` -> `backtest/signal/inputs.py`
- `backtest/signal_precheck.py` -> `backtest/signal/precheck.py`
- `backtest/board_cache.py` -> `backtest/signal/board_cache.py`

#### netvalue

- `backtest/net_value_merge.py` -> `backtest/netvalue/merge.py`
- `backtest/net_value_positions.py` -> `backtest/netvalue/positions.py`
- `backtest/net_value_plot.py` -> `backtest/netvalue/plot.py`

#### broker

- `backtest/broker.py` -> `backtest/broker/engine.py`
- `backtest/broker_runner.py` -> `backtest/broker/runner.py`
- `backtest/broker_plan.py` -> `backtest/broker/plan.py`
- `backtest/broker_market.py` -> `backtest/broker/market.py`
- `backtest/order.py` -> `backtest/broker/order.py`
- `backtest/portfolio_allocator.py` -> `backtest/broker/portfolio_allocator.py`

#### allocation（新增）

- `backtest/trading_allocator.py` -> `backtest/allocation/allocator.py`
- `backtest/trading_segment.py` -> `backtest/allocation/segment.py`
- `backtest/topn_candidates.py` -> `backtest/allocation/candidates.py`
- `backtest/trade_extraction.py` -> `backtest/allocation/trade_extraction.py`

---

## 3. 当前主链路（重构后）

```text
main.py
-> app.run_application()
-> BacktestApplication.run()
-> backtest.run_portfolio_backtest()
-> backtest/portfolio_runner.py
   -> curve: signal/processor -> allocation/allocator -> netvalue/merge
   -> assess: evaluation/assess
   -> single: single_runner
   -> broker: broker/runner
```

---

## 4. 契约与行为变化

1. `run_portfolio_backtest(...)` 现在强制显式传入 `cfg/spec/execution_policy/risk_cfg`。
2. 内部 import 路径按领域归组，旧平铺模块已迁移。
3. `assess` 逻辑位于 `backtest/evaluation/assess.py`，组合编排器只负责调度。
4. 外部入口保持不变：`backtest.run_portfolio_backtest` 仍为统一回测入口。

---

## 5. 验证结果

已执行回归：

1. `pytest -q tests --ignore=tests/test_ai_client_factory.py` -> `67 passed`
2. `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`

---

## 6. 未完成项与风险

### 6.1 仍存在全局单例调用（集中在 app/core）

`backtest/` 主链已清理，但 `app/` 与 `core/` 仍有遗留调用（例如 `app/application.py`、`core/schema.py`、`core/market_rules.py`、`core/price_cache.py`）。

### 6.2 历史文档保留旧路径

`docs/archive/` 与历史评审文档中仍保留旧模块路径，这是历史快照，非运行时风险。

---

## 7. 下一步建议（按优先级）

1. 将 `app/core` 剩余 `get_config/get_strategy_spec/get_execution_policy` 继续改为显式依赖（完成 P0）。
2. 对 `broker` 路径补充更多边界回归（缺行情、零成交、next_open 预算一致性）。
3. 按需继续收敛 facade，不需要考虑兼容旧模块和路径，避免路径再次分叉。
