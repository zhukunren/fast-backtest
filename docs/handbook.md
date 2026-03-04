# 项目手册（Handbook）

## 1. 项目定位

急速回测系统用于批量执行 A 股策略回测，覆盖：

1. 单票信号生成（策略函数）
2. 多股票并行回测
3. TopN 组合构建
4. 净值/回撤计算与输出

---

## 2. 目录分层

- `main.py`  
  启动入口（薄封装）
- `app/`  
  应用生命周期编排（配置校验、策略加载、回测调用、元数据）
- `config/`  
  配置模型与加载（INI + 环境变量）
- `strategies/`  
  策略接口与动态加载
- `backtest/`  
  回测主业务逻辑（单票、组合、净值）  
  `engine.py` 为 API 门面，核心拆分在 `engine_one_stock.py / engine_batch.py / engine_metrics.py / engine_single_stock.py`  
  `net_value_processor.py` 为 API 门面，核心拆分在 `net_value_positions.py / net_value_merge.py / net_value_plot.py`
- `data/`  
  数据读取（MySQL / 本地辅助数据）  
  交易日历与交易日偏移逻辑位于 `trade_calendar.py`
- `core/`  
  通用能力（常量、校验、执行策略、日志、运行元数据）
- `tools/`  
  工具脚本（性能测试、批量策略回测、切片核验）
- `tests/`  
  回归与 smoke 测试

---

## 3. 主调用链路

`main.py`  
-> `app.run_application()`  
-> `BacktestApplication.run()`  
-> `backtest.run_portfolio_backtest()`  
-> `PortfolioBacktestRunner.run()`  
-> `backtest_all_stocks()`（并行单票）  
-> `save_signal_data()`（TopN）  
-> `build_trade_segments()` / `run_broker_portfolio()`  
-> `merge_net_value_from_trading_dfs()`

---

## 4. 配置系统说明

配置以 `config/config.ini` 为主，支持环境变量覆盖。

内部结构：

1. `config/models.py`：配置 dataclass
2. `config/parsing.py`：基础解析函数
3. `config/sections.py`：按 section 组装
4. `config/app_config.py`：Facade + 缓存

获取配置统一使用：

```python
from config import get_config
cfg = get_config()
```

---

## 5. 常用开发命令

离线 smoke：

```bash
python tests/test_offline_smoke.py
```

切片对比：

```bash
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

主程序回测：

```bash
python main.py
```

---

## 6. 维护约定

1. 文件列表排序统一使用 `sorted(..., key=str.casefold)`。
2. 任何 `shift()` / rolling 前，必须先按 `trade_date` 升序。
3. 修改交易与合并逻辑后，必须提供可复现对比。
4. `FAST_PIPELINE=1` 为默认内存模式；输出清理仅限配置路径。
