# 重构结果汇总（2026-03-09）

## 1. 目标与范围

本轮重构目标是收敛回测主链路的结构复杂度，重点包括：

1. 降低 `backtest` 内部隐式全局依赖。
2. 将平铺模块按领域归组，减少“同层文件过多”问题。
3. 拆出 assess 与 single 的独立实现，减少 `portfolio_runner.py` 负担。
4. 在不改变外部入口的前提下保持行为稳定。
5. 在不保留旧兼容层的前提下，优先清理性能相关技术债务。

---

## 2. 已完成改造

### 2.1 显式依赖（P0 关键进展）

`backtest/` 运行链路已不再直接调用：

- `get_config()`
- `get_execution_policy()`

主要变化：

- 新增回测上下文：`backtest/context.py`
- `BacktestContext` 显式携带 `strategy`
- `run_portfolio_backtest(...)` 改为显式要求 `cfg/spec/execution_policy/risk_cfg`，并显式透传 `strategy`
- `core/pipeline_io.py` 已改为仅接受显式 `cfg`，不再隐式回退到 `get_config()`
- `core/strategy_spec.py` 现在只接受 `module=strategy` 显式解析，不再维护全局 strategy module cache
- `core/strategy_runtime.py` 负责运行时策略解析与按模块缓存加载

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

### 2.3 兼容层收口（2026-03-14）

- `core/trade_state_machine.py` 成为唯一状态机实现。
- `backtest/state_machine.py` 兼容包装层已删除。
- `strategies/strategy_utils.py` 不再承载状态机实现，只保留策略辅助逻辑。
- `backtest/signal/processor.py` 的主入口已明确为 `run_signal_pipeline()`；TopN 交易段提取由 `portfolio_runner.py` 显式编排，不再作为 signal pipeline 的隐式副作用。
- `core/global_store.MemoryStore` 删除扁平兼容属性，只保留：
  - `store.signals`
  - `store.prices`
  - `store.portfolio`
- `core.global_store.clear_memory_outputs()` 仅清理 `MemoryStore`；策略 timing cache 清理由 app/web/ai 调用方显式负责。
- 相关测试与调用方已全部切换到显式 `strategy` 与新状态机路径。

---

## 3. 当前主链路（重构后）

```text
main.py
-> app.run_application()
-> BacktestApplication.run()
-> load_strategy()
-> get_strategy_spec(module=strategy) / get_strategy_risk_config(module=strategy)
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
2. 策略元信息解析必须显式传入 `module=strategy`；旧的全局 strategy module API 已移除。
3. 状态机入口固定为 `core.trade_state_machine`；旧的 `backtest.state_machine` 路径已移除。
4. `MemoryStore` 必须通过 `store.signals / store.prices / store.portfolio` 访问。
5. 内部 import 路径按领域归组，旧平铺模块已迁移。
6. `assess` 逻辑位于 `backtest/evaluation/assess.py`，组合编排器只负责调度。
7. 外部入口保持不变：`backtest.run_portfolio_backtest` 仍为统一回测入口。

---

## 5. 验证结果

已执行回归：

1. `pytest -q tests --ignore=tests/test_ai_client_factory.py` -> `139 passed`
2. `python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`
3. `python -m compileall app backtest core data ai tools strategies` -> passed

---

## 6. 未完成项与风险

### 6.1 仍存在配置单例调用（集中在 app/core）

`backtest/` 主链与策略运行时已清理，但 `app/` 与 `core/` 仍会在启动或工具层使用 `get_config()`；这属于启动配置阶段，而非回测热路径。

### 6.2 历史文档保留旧路径

`docs/archive/`、部分 generated graph 与历史评审文档中仍保留旧模块路径，这是历史快照，非运行时风险。`CURRENT_ARCHITECTURE.md` 为当前唯一权威架构说明。

---

## 7. 下一步建议（按优先级）

1. 将 `app/core` 中非热路径但仍依赖 `get_config()` 的工具函数继续收口到显式依赖。
2. 对 `broker` 路径补充更多边界回归（缺行情、零成交、next_open 预算一致性）。
3. 需要新增运行模式或策略协议时，继续坚持显式上下文与分层内聚，不再恢复兼容 facade。
