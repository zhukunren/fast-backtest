# 当前项目架构（2026-03-15）

本文档描述当前主干代码的实际分层与调用链，作为 `docs/handbook.md` 的架构补充。

## 1. 分层总览

```
main.py
  -> app/                     # 应用生命周期编排
    -> config/               # 配置加载与环境变量覆盖
    -> core/                 # 通用上下文/异常/日志/运行元数据/策略运行时
    -> strategies/           # 策略函数与策略元信息
    -> backtest/             # 回测域逻辑（单票/组合/净值/评估）
      -> data/               # 行情与交易日历读取
  -> web/                    # 策略库浏览器与回测 Web 服务
  -> ai/                     # AI 策略生成框架
  -> tools/                  # 辅助脚本（性能、批测、核验）
```

## 2. 显式运行时契约

- `app/application.py` 负责加载策略实例，并显式解析：
  - `get_strategy_spec(module=strategy)`
  - `get_strategy_risk_config(module=strategy)`
- `backtest/context.py` 的 `BacktestContext` 显式携带：
  - `cfg`
  - `spec`
  - `execution_policy`
  - `risk_cfg`
  - `store`
  - `strategy`（`core/strategy_protocol.py:StrategyLike`）
- `backtest/run_result.py` 定义 `PortfolioRunResult`；`PortfolioBacktestRunner.run()` 返回结构化结果，应用层统一做最终摘要展示与元数据落盘。
- `backtest/portfolio_stage.py` 定义 `PortfolioStageResult`；组合阶段统一返回 `merged_df` / `trading_dfs` / `trade_segments_df` / `trade_segments_summary_df`，不再按 legacy/broker 暴露不同形态。
- `core/strategy_runtime.py` 负责 worker 侧策略解析与缓存，只保留"按模块名加载"的运行时缓存。
- `core/global_store.py` 的 `MemoryStore` 只保留嵌套命名空间：
  - `store.signals`
  - `store.prices`
  - `store.portfolio`
- `core/global_store.clear_memory_outputs()` 只负责清理 `MemoryStore`，不再跨层清理 `strategies` 里的 timing cache。
- `core/reset_registry.py` 统一管理运行期全局 reset；应用层只调用 `reset_all()`，具体模块通过注册回调参与清理。
- `core/trade_state_machine.py` 是唯一的交易状态机实现。

## 3. 主入口链路

```
main.py
-> app.run_application()
-> BacktestApplication.run()
-> load_strategy()
-> get_strategy_spec(module=strategy) / get_strategy_risk_config(module=strategy)
-> backtest.run_portfolio_backtest()
-> PortfolioBacktestRunner.run()
-> run_mode 分支（curve | assess | single）
```

说明：`PortfolioBacktestRunner` 负责业务阶段调度与运行期观测；最终控制台摘要、元数据更新与 web 导出由 `app/application.py` 统一负责。

## 4. 三种运行模式

### 4.1 `curve`（组合净值模式）

```
PortfolioBacktestRunner._run_curve_mode()
-> _run_signal_pipeline()
   -> backtest_all_stocks()
   -> run_signal_pipeline()
   -> build_all_trade_segments()   # 可选，由 run.build_topn_trade_segments_report 控制
   -> normalize_trade_days_index() # runner 层统一规范化 trade_days
-> _run_portfolio_stage()
   -> build_trade_segments() + merge_net_value_from_trading_dfs()   # legacy/slot
   -> 或 run_broker_portfolio()                                     # broker
-> plot_net_value()（可选）
```

返回：净值 DataFrame（包含 `trade_date`, `sum_net_value`）。

### 4.2 `assess`（平均每笔收益评估）

```
PortfolioBacktestRunner._run_assess_mode_result()
-> _run_signal_pipeline(compute_metrics_override=False)
-> _run_portfolio_stage()
-> _build_assess_summary_from_segments()   # legacy/slot
   或 _build_assess_summary_from_broker()  # broker
```

返回：评估汇总 DataFrame（含加权/未加权平均每笔收益率）。

### 4.3 `single`（单票模式，`signal` 别名）

```
PortfolioBacktestRunner.run()
-> backtest.single_runner.run_single_stock()
-> backtest_one_stock(return_payload=True)
-> 组装净值输出 + 画图（可选）
```

返回：单票净值 DataFrame（`trade_date`, `sum_net_value`）。
图形：净值曲线 + 买卖点信号图（可用时）。

## 5. 性能优先的热路径

```
engine_batch.backtest_all_stocks()
-> engine_one_stock.backtest_one_stock()
-> engine_helpers._apply_trade_func_and_state_machine()
   -> strategy.trade_function(df)
   -> core.trade_state_machine.apply_trade_state_machine()
-> signal.processor.run_signal_pipeline()
-> allocation/allocator.py 或 broker/runner.py
-> netvalue/merge.py
```

设计要点：

- 行情读取、交易日历、股票池辅助函数均改为显式接收 `cfg`，避免热路径隐式全局查找。
- 状态机和策略解析从 `strategies.strategy_utils` / 全局 cache 中解耦，减少跨层隐式依赖。
- `FAST_PIPELINE=1` 下所有中间产物优先写入 `MemoryStore`，不做不必要落盘。

## 6. backtest 目录职责

- `portfolio_runner.py`: 组合模式编排入口（curve/assess/single 分发）。
- `context.py`: 回测显式上下文（cfg/spec/execution_policy/risk_cfg/store/strategy/logger/run_id）。
- `portfolio_stage.py`: 组合阶段统一结果对象（`PortfolioStageResult`）。
- `run_result.py`: 结构化回测结果与最终汇总字段。
- `single_runner.py`: single 模式执行与绘图。
- `topn_trade_segments.py`: TopN 交易段报告编排。
- `trade_calendar.py`: 交易日归一化（`normalize_trade_days_index()`）。
- `constraints.py`: 回测约束条件。
- `costs.py`: 交易成本模型。
- `metrics.py`: 基础回测指标。
- `risk_control.py`: 净值/回撤控仓风控。

### engine 子模块

- `engine.py`: 引擎门面（导出 `backtest_one_stock`、`backtest_all_stocks` 等）。
- `engine_one_stock.py`: 单票回测主流程。
- `engine_batch.py`: 批量回测调度。
- `engine_metrics.py`: 交易/净值指标构建。
- `engine_helpers.py`: 单票热路径辅助（trade_function 执行、状态机、输出规范化）。

### signal 子包

- `signal/processor.py`: 信号汇总、TopN 排序、板块过滤、可成交预检；主入口为 `run_signal_pipeline()`。
- `signal/inputs.py`: 信号输入读取与交易日辅助。
- `signal/precheck.py`: TopN 买入可成交预检。
- `signal/board_cache.py`: 板块择时缓存。

### allocation 子包

- `allocation/allocator.py`: TopN 滚动持仓分配（legacy/slot）。
- `allocation/segment.py`: 单交易段提取细节。
- `allocation/candidates.py`: TopN 候补信号加载。
- `allocation/trade_extraction.py`: 从信号提取交易段（供 signal 侧产物）。
- `allocation/reentry_policy.py`: 再入策略规则。

### broker 子包

- `broker/engine.py`: Broker 核心引擎。
- `broker/plan.py`: 交易计划与数据加载。
- `broker/market.py`: 行情取价工具。
- `broker/runner.py`: 主执行循环。
- `broker/order.py`: 订单模型。
- `broker/portfolio_allocator.py`: Broker 组合分配。

### netvalue 子包

- `netvalue/positions.py`: 持仓收益计算。
- `netvalue/merge.py`: 净值合并。
- `netvalue/plot.py`: 净值绘图。

### evaluation 子包

- `evaluation/assess.py`: assess 模式计算（segments / broker fills）。
- `evaluation/topn_signal_segments.py`: TopN 信号交易段分析。
- `evaluation/trade_segment_summary.py`: 交易段汇总报表。

## 7. core 目录职责

- `strategy_spec.py`: 解析 `STRATEGY_META` 与风控配置。
- `strategy_runtime.py`: 解析 `strategy` / `trade_func` / `strategy_module_name`，供批量与单票运行时复用。
- `strategy_protocol.py`: `StrategyLike` 协议定义。
- `trade_state_machine.py`: 交易状态机、T+1 统计、JIT/Python 路径选择。
- `global_store.py`: 内存产物容器与输出清理。
- `execution_policy.py`: 买卖执行时机策略解析。
- `reset_registry.py`: 全局 reset 回调注册与执行。
- `run_metadata.py`: 运行元数据构建与写入。
- `config_validator.py`: 配置校验规则。
- `schema.py` / `models.py`: Pydantic 数据模型与运行时校验。
- `normalizers.py`: 数据归一化工具。
- `price_cache.py`: 行情缓存。
- `market_rules.py`: 市场规则（涨停幅度等）。
- `constants.py`: 全局常量。
- `exceptions.py`: 异常类定义。
- `invariants.py`: 不变式检查。
- `validation.py`: Pydantic 校验开关与抽样。
- `returns_calculator.py`: 收益率计算。
- `output_utils.py`: 输出文件清理。
- `logging_utils.py` / `run_logger.py` / `tag_logger.py`: 日志工具。
- `pipeline_io.py`: 管线 IO 辅助。
- `data_utils.py`: 数据工具。
- `timing.py`: 计时工具。
- `plotly_renderer.py`: Plotly 渲染器配置。

## 8. 其他模块

### web/（策略库浏览器）

- `server.py`: Flask 服务入口。
- `library.py`: 策略库管理（扫描、注册、展示）。
- `data_reader.py`: 策略数据读取（信号、净值、元数据）。
- `backtest_runner.py`: Web 端回测执行。
- `exporter.py`: 数据导出。
- `strategy_library/`: 已注册策略的输出数据。
- `templates/`: HTML 模板。

### tools/（辅助脚本）

- `multi_strategy_backtest.py`: 多策略批量回测。
- `check_topn_slice.py`: TopN 切片核验。
- `perf_smoke.py`: 性能 smoke 测试。
- `ci_smoke.py`: CI smoke 测试。
- `benchmark_ai_models.py`: AI 模型基准测试。
- `add_trade_date_indexes.py`: 数据库索引工具。

### strategies/qualified/（验证通过的 AI 策略）

存放经过验证的 AI 生成策略文件（已从旧 `qualified_functions/` 迁移），可被 `tools/multi_strategy_backtest.py` 批量执行。

## 9. 关键轻量契约

- 策略契约：`StrategyLike` 只要求暴露 `trade_function(df) -> DataFrame`。
- 组合阶段契约：`PortfolioStageResult` 让 curve/assess 共用一套返回结构。
- 交易日契约：`trade_days` 在 runner 层统一归一化为 `pd.DatetimeIndex`。

## 10. 对外稳定接口

- 应用入口：`main.py`
- 回测入口：`backtest.run_portfolio_backtest(...)`
- 配置入口：`config.get_config()`

以上接口保持稳定，内部模块可以继续增量重排。

## 11. 输出目录结构

```
output/
  signal_data/              # 信号数据
  stock_data/               # 股票行情缓存
  trade_data/               # 交易记录
  return_date/              # 交易日收益
  return_date_with_returns/ # 带收益的交易日数据
  net_value_unique_date/    # 净值曲线
  run_meta/                 # 运行元数据 JSON
  logs/                     # 回测日志
  multi_strategy/           # 多策略批量回测结果（每个策略独立子目录）
```

测试临时文件统一放在 `_pytest_tmp/`（已 gitignored），conftest.py 自动清理旧运行。
