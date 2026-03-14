# 当前项目架构（2026-03-09）

本文档描述当前主干代码的实际分层与调用链，作为 `docs/handbook.md` 的架构补充。

## 1. 分层总览

```
main.py
  -> app/                     # 应用生命周期编排
    -> config/               # 配置加载与环境变量覆盖
    -> core/                 # 通用上下文/异常/日志/运行元数据
    -> strategies/           # 策略函数与策略元信息
    -> backtest/             # 回测域逻辑（单票/组合/净值/评估）
      -> data/               # 行情与交易日历读取
```

## 2. 主入口链路

```
main.py
-> app.run_application()
-> BacktestApplication.run()
-> backtest.run_portfolio_backtest()
-> PortfolioBacktestRunner.run()
-> run_mode 分支（curve | assess | single）
```

## 3. 三种运行模式

### 3.1 `curve`（组合净值模式）

```
PortfolioBacktestRunner._run_curve_mode()
-> _run_signal_pipeline()
   -> backtest_all_stocks()
   -> save_signal_data()
-> _run_portfolio_stage()
   -> build_trade_segments() + merge_net_value_from_trading_dfs()   # legacy/slot
   -> 或 run_broker_portfolio()                                     # broker
-> plot_net_value()（可选）
```

返回：净值 DataFrame（包含 `trade_date`, `sum_net_value`）。

### 3.2 `assess`（平均每笔收益评估）

```
PortfolioBacktestRunner._run_assess_mode()
-> _run_signal_pipeline(compute_metrics_override=False, build_trade_segments=False)
-> _run_portfolio_stage(return_trading_dfs=True)
-> _build_assess_summary_from_segments()   # legacy/slot
   或 _build_assess_summary_from_broker()  # broker
```

返回：评估汇总 DataFrame（含加权/未加权平均每笔收益率）。

### 3.3 `single`（单票模式，`signal` 别名）

```
PortfolioBacktestRunner.run()
-> backtest.single_runner.run_single_stock()
-> backtest_one_stock(return_payload=True)
-> 组装净值输出 + 画图（可选）
```

返回：单票净值 DataFrame（`trade_date`, `sum_net_value`）。  
图形：净值曲线 + 买卖点信号图（可用时）。

## 4. backtest 目录职责

- `portfolio_runner.py`: 组合模式编排入口（curve/assess/single 分发）。
- `context.py`: 回测显式上下文（cfg/spec/execution_policy/store/logger/run_id）。
- `evaluation/assess.py`: assess 模式计算（segments / broker fills）。
- `single_runner.py`: single 模式执行与绘图。
- `engine.py`: 引擎门面（导出 `backtest_one_stock`、`backtest_all_stocks` 等）。
- `engine_one_stock.py`: 单票回测主流程。
- `engine_batch.py`: 批量回测调度。
- `engine_metrics.py`: 交易/净值指标构建。
- `signal/processor.py`: 信号汇总、TopN 排序、板块过滤、可成交预检。
- `signal/inputs.py`: 信号输入读取与交易日辅助。
- `signal/precheck.py`: TopN 买入可成交预检。
- `signal/board_cache.py`: 板块择时缓存。
- `allocation/trade_extraction.py`: 从信号提取交易段（供 signal 侧产物）。
- `allocation/allocator.py`: TopN 滚动持仓分配（legacy/slot）。
- `allocation/segment.py`: 单交易段提取细节。
- `allocation/candidates.py`: TopN 候补信号加载。
- `broker/plan.py` / `broker/market.py` / `broker/runner.py`: broker 计划、行情取价、执行循环。
- `netvalue/positions.py` / `netvalue/merge.py` / `netvalue/plot.py`: 持仓收益、净值合并、绘图。
- `risk_control.py`: 净值/回撤控仓风控。

## 5. 对外稳定接口

- 应用入口：`main.py`
- 回测入口：`backtest.run_portfolio_backtest(...)`
- 配置入口：`config.get_config()`

以上接口保持稳定，内部模块可以继续增量重排。
