# 项目手册（Handbook）

## 1. 项目定位

急速回测系统用于 A 股策略回测，支持三类运行模式：

1. `curve`：组合净值曲线
2. `assess`：平均每笔收益率评估
3. `single`：单票回测（`signal` / `single_stock` 别名）

## 2. 目录分层

- `main.py`：程序入口（薄封装）
- `app/`：应用生命周期编排（校验、策略加载、执行、汇总、元数据）
- `config/`：配置模型与解析（INI + 环境变量）
- `core/`：通用能力（异常、日志、执行策略、存储、运行上下文）
- `strategies/`：策略函数与策略元信息
- `data/`：行情与交易日历读取
- `backtest/`：回测域逻辑（单票、TopN、组合分配、broker、净值、风控）
- `tests/`：单测与 smoke
- `tools/`：核验/性能/辅助脚本

## 3. 主调用链路

`main.py`  
-> `app.run_application()`  
-> `BacktestApplication.run()`  
-> `backtest.run_portfolio_backtest()`  
-> `PortfolioBacktestRunner.run()`  
-> `run_mode` 分支执行

### 3.1 `curve`

`_run_signal_pipeline()`  
-> `backtest_all_stocks()`  
-> `run_signal_pipeline()`  
-> `build_all_trade_segments()`（可选；由 `run.build_topn_trade_segments_report` 控制，用于生成 TopN 交易段报告）  
-> `_run_portfolio_stage()`  
-> `build_trade_segments()` + `merge_net_value_from_trading_dfs()`（legacy/slot）  
或 `broker/runner.py:run_broker_portfolio()`（broker）

说明：`_run_signal_pipeline()` 会在 runner 层统一把 `trade_days` 规范化为 `pd.DatetimeIndex`，后续组合分配、broker 和评估阶段直接复用该契约，不再各自重复归一化。

### 3.2 `assess`

`_run_signal_pipeline(compute_metrics_override=False)`  
-> `_run_portfolio_stage()`  
-> `_build_assess_summary_from_segments()`（legacy/slot）  
或 `_build_assess_summary_from_broker()`（broker）

### 3.3 `single`

`backtest.single_runner.run_single_stock()`  
-> `backtest_one_stock(return_payload=True)`  
-> 输出净值 DataFrame  
-> 可选绘图：净值曲线 + 买卖点信号图

## 4. 返回契约（run_portfolio_backtest）

- `curve`：返回组合净值 DataFrame（含 `trade_date`, `sum_net_value`）
- `assess`：返回评估汇总 DataFrame（含交易笔数、胜负笔数、加权/未加权平均每笔收益率）
- `single`：返回单票净值 DataFrame（`trade_date`, `sum_net_value`）

说明：`app/application.py` 依据 `run_mode` 走对应摘要打印分支。
`PortfolioBacktestRunner` 内部返回结构化结果；最终控制台摘要、元数据写入与 web 导出由 `app/application.py` 统一负责。

## 5. backtest 关键模块

- `portfolio_runner.py`：组合模式主编排
- `context.py`：回测上下文对象（显式依赖；`strategy` 字段使用 `StrategyLike` 协议）
- `portfolio_stage.py`：组合阶段统一返回对象（`PortfolioStageResult`）
- `run_result.py`：结构化回测结果与汇总字段提取
- `evaluation/assess.py`：assess 模式收益评估计算
- `single_runner.py`：single 模式执行与绘图
- `engine.py` + `engine_one_stock.py` + `engine_batch.py` + `engine_metrics.py`
- `signal/processor.py` + `signal/inputs.py` + `signal/precheck.py`
- `allocation/allocator.py` + `allocation/segment.py` + `allocation/candidates.py` + `allocation/trade_extraction.py`
- `broker/plan.py` + `broker/market.py` + `broker/runner.py`
- `netvalue/positions.py` + `netvalue/merge.py` + `netvalue/plot.py`
- `risk_control.py`

更完整架构图见 `docs/architecture/CURRENT_ARCHITECTURE.md`。

补充：`PortfolioStageResult` 统一承载 `merged_df`、`trading_dfs`、`trade_segments_df` 和 `trade_segments_summary_df`。调用方不再依赖 legacy/broker 的分支返回形态。

## 6. 配置系统

配置主入口：`config/config.ini`（可被环境变量覆盖）

1. `config/models.py`：配置 dataclass
2. `config/parsing.py`：基础解析
3. `config/sections.py`：按 section 组装
4. `config/app_config.py`：Facade + 缓存

统一获取方式：

```python
from config import get_config
cfg = get_config()
```

## 7. 常用命令

离线 smoke：

```bash
python tests/test_offline_smoke.py
```

切片核验：

```bash
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

主程序回测：

```bash
python main.py
```

## 8. 维护约定

1. 文件列表必须使用 `sorted(..., key=str.casefold)`。
2. 任何 `shift()` / rolling 前必须先按 `trade_date` 排序。
3. 修改交易与合并逻辑后，必须提供可复现验证。
4. `FAST_PIPELINE=1` 为默认内存模式；`CLEAR_ALL_TABLES=1` 仅清理配置输出目录。
