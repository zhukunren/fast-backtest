# 分层重构分析（2026-03-04）

说明：本文是历史分析文档，不再描述当前真实模块边界；当前架构请以 `docs/architecture/CURRENT_ARCHITECTURE.md` 为准。

为避免误读，先列出最容易混淆的命名变化：
- `backtest.signal_processor.save_signal_data()` 的当前入口为 `backtest.signal.processor.run_signal_pipeline()`
- TopN 交易段提取当前位于 `backtest/allocation/trade_extraction.py:build_all_trade_segments()`
- 组合执行当前位于 `backtest/allocation/allocator.py`、`backtest/broker/runner.py`、`backtest/netvalue/merge.py`
- 文中出现的 `backtest.trading_processor`、`backtest.net_value_processor`、`backtest.broker_engine` 都属于已删除历史路径

## 1. 项目核心功能（当前理解）

本项目是一个以 A 股日线数据为输入的策略回测系统，主目标是：

1. 批量读取股票行情
2. 对每只股票执行策略 `trade_function(df)`
3. 生成买卖信号并经过状态机约束
4. 进行 TopN 选股与组合滚动持仓
5. 输出组合净值、回撤与运行元数据

核心链路（当前）：

`main.py`  
-> `app.application.BacktestApplication.run()`  
-> `backtest.run_portfolio_backtest()`  
-> `backtest.portfolio_runner.PortfolioBacktestRunner.run()`  
-> `backtest.engine.backtest_all_stocks()`  
-> `backtest.engine.backtest_one_stock()`  
-> `strategies.*.trade_function()`  
-> `backtest.signal.processor.run_signal_pipeline()`  
-> `backtest.allocation.allocator.build_trade_segments()` / `backtest.broker.runner.run_broker_portfolio()`  
-> `backtest.netvalue.merge.merge_net_value_from_trading_dfs()`

---

## 2. 现状分层（重构后）

### 2.1 Application 层（启动与生命周期）

- `main.py`: 仅负责入口。
- `app/application.py`: 负责运行生命周期（初始化、配置校验、策略加载、回测调用、元数据收尾）。
- `app/console.py`: 打印拦截与 TAG 聚合。
- `app/runtime.py`: 运行时上下文对象。

价值：入口层不再和回测细节耦合，可读性明显提升。

### 2.2 Config 层（配置解析）

已从单文件大函数拆分为：

- `config/models.py`: 所有配置 dataclass
- `config/parsing.py`: 通用解析器（bool/int/float/env/path）
- `config/sections.py`: 按 section 组装（paths/run/mysql/ai/...）
- `config/app_config.py`: Facade，负责装配与缓存

价值：`load_config()` 从 700+ 行聚合逻辑变为清晰装配流程，新增参数时仅需改对应 section。

### 2.3 Portfolio 编排层（回测主流程）

- `backtest/portfolio.py`: 对外薄 API
- `backtest/portfolio_runner.py`: 编排器类，阶段化执行：
  - batch backtest
  - signal save / TopN
  - portfolio stage (legacy/broker)
  - summary / timing report

价值：原 `run_portfolio_backtest()` 中嵌套函数被拆平，阶段职责显式化。

### 2.4 Engine/Domain 层（重构进展）

- `backtest/engine.py` 已收敛为 facade（对外 API 导出）。
- 单票/批量/指标/辅助逻辑已拆分为：
  - `backtest/engine_one_stock.py`
  - `backtest/engine_batch.py`
  - `backtest/engine_metrics.py`
- 净值逻辑当前位于：
  - `backtest/netvalue/positions.py`
  - `backtest/netvalue/merge.py`
  - `backtest/netvalue/plot.py`
- 信号处理当前位于：
  - `backtest/signal/inputs.py`（信号输入与交易日历）
  - `backtest/signal/precheck.py`（可成交预检）
  - `backtest/signal/processor.py`（TopN pipeline 编排）
  - `backtest/signal/board_cache.py`（板块择时缓存）
- TopN 交易段提取与 legacy 分配当前位于：
  - `backtest/allocation/trade_extraction.py`（TopN 交易段提取与落地）
  - `backtest/allocation/segment.py`（单笔交易段提取）
  - `backtest/allocation/allocator.py`（滚动分配状态机与输出）
- Broker 组合执行当前位于：
  - `backtest/broker/plan.py`（交易计划与数据加载）
  - `backtest/broker/market.py`（行情取价工具）
  - `backtest/broker/runner.py`（主执行循环）
- `ai/web_server.py` 已开始“服务化拆分”，公共能力下沉到：
  - `ai/web_models.py`（Web Job 数据模型）
  - `ai/web_utils.py`（路径/日期/约束/环境上下文工具）
  - `ai/web_templates.py`（Web 页面模板常量）
  - `ai/web_results.py`（作业结果组装与文件落地）
  - `ai/web_jobs.py`（后台任务执行：回测/VIP）
  - `ai/web_generation.py`（legacy 生成/优化后台流程）
  - `ai/web_routes_jobs.py`（作业路由处理：启动/状态/结果/下载）
  - `ai/web_routes_strategy.py`（策略路由处理：生成/优化/K线）
  - `ai/web_routes_pages.py`（页面/登录/静态资源路由处理）
- `data/data_loader.py` 已收敛为 facade，数据层拆分为：
  - `data/trade_calendar.py`
  - `data/local_source.py`
  - `data/mysql_support.py`
  - `data/market_data.py`
  - `data/universe_utils.py`
- 当前剩余主要堆叠区域：`ai/web_server.py` 中认证中间件与历史兼容接口（页面模板与主路由已分离）。

---

## 3. “更像人工一次性编写”的目标结构（建议）

建议逐步收敛到如下结构：

1. `app/`  
   运行编排与依赖装配（不放业务算法）
2. `services/`  
   回测用例层（组合回测服务、策略运行服务、报告服务）
3. `domain/`  
   纯业务规则（信号、撮合、成本、风控、净值）
4. `infra/`  
   MySQL/文件系统/缓存/日志等实现
5. `interfaces/`  
   CLI/Web/API 等输入输出适配

这份分析对应的是当时的第 1 阶段思路；当前代码已经继续向“显式上下文 + 子包归组 + 旧 facade 删除”推进。

---

## 4. 下一步高收益重构顺序

1. 明确策略协议
   - 统一 `StrategyProtocol`
   - 明确输入/输出列契约
2. 异常分级标准化
   - `ExpectedDataIssue` / `ConfigIssue` / `SystemIssue`
   - 明确“跳过 vs 终止”规则
3. IO 边界统一
   - 文件输出与内存输出走统一接口，减少 `fast_pipeline` 分支散落
4. AI 层边界收敛
   - `ai/web_server.py` 继续拆分为 API 层 / 服务层 / 存储层

---

## 5. 本轮重构原则

1. 可读性优先，行为尽量保持
2. 对外 API 保持稳定（`config.get_config`、`run_portfolio_backtest`）
3. 采用“绞杀者模式”增量替换，不一次性推翻核心算法
