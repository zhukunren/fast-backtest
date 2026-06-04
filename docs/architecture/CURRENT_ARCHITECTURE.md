# 当前架构

**更新日期**: 2026-06-02

本文是主项目当前结构的事实源。历史计划不覆盖本文。

## 1. 边界

- 主项目只运行 V1 回测引擎。
- `projects/engine_v2/` 是独立项目，不由主项目 CLI、Web、配置或策略 loader 调用。
- 研究实验目录不属于当前主系统。
- Web 只保留策略库能力。

## 2. 分层

```text
main.py
-> app/
   -> config/
   -> strategies/
   -> strategy_library/
   -> backtest/
      -> data/
      -> trading/
      -> core/
```

目录职责：

- `app/`：单次会话编排、配置校验、策略加载、诊断、摘要、元数据。
- `config/`：配置 dataclass、INI/env 解析、显式覆盖。
- `strategies/`：策略运行时契约、模板、loader、策略元信息校验。
- `strategy_library/`：具体策略实现，按 `builtin/generated/custom/validated` 分层。
- `backtest/`：V1 回测域逻辑。
- `backtest/metrics/`：交易、权益曲线和指标计算。
- `backtest/reporting/`：诊断、benchmark、market state、artifact 写盘和成交账本投影。
- `data/`：行情、交易日历、股票池、panel 数据读取。
- `core/`：通用基础设施，不反向依赖 app/backtest/web/data。
- `trading/`：市场规则和信号 guardrails。
- `runtime_lifecycle/`：进程级 reset 边界。
- `web/`：策略库 UI/API。
- `tools/`：验证、性能、数据维护脚本，以及 `tools/strategy_authoring/` 本地策略 authoring 校验 helper。

## 3. 主调用链

```text
main.py
-> app.run_application()
-> app.backtest_session_service.run_backtest_session()
-> RuntimeBootstrapService.build_runtime()
-> RuntimeBootstrapService.load_strategy_or_fail()
-> strategy_library.<family>.<module>.Strategy
-> backtest.portfolio_runner.run_portfolio_backtest_result()
-> PortfolioBacktestRunner.run()
```

`run_backtest_session_with_overrides()` 是 Web 和测试复用的同一 V1 session facade。它不选择引擎，只调用 V1 runner。

## 4. 回测结果契约

`run_portfolio_backtest_result()` 返回 `PortfolioRunResult`：

- `data`：当前模式的主结果 DataFrame。
- `final_net_value` / `max_drawdown` 等摘要字段。
- `artifacts`：`PortfolioArtifacts`，包含 `merged_df`、`signals`、`topn_segments`、`stage`。
- `stage_timings_sec`：可选结构化耗时。

读侧必须通过 `summary_df_or_none()`、`net_value_df_or_none()`、`require_artifacts()`、`PortfolioArtifacts.*_or_none()` 等显式访问器。

## 5. 热路径

```text
engine_batch.backtest_all_stocks()
-> engine_one_stock.backtest_one_stock()
   -> strategy.trade_function(df)
   -> backtest.trade_state_machine.apply_trade_state_machine()
-> signal.processor.run_signal_pipeline()
-> allocation/allocator.py 或 broker/runner.py
-> netvalue/merge.py
-> reporting/artifact_outputs.py
```

性能原则：

- 数据源、交易日历、股票池函数显式接收 `cfg`。
- run 级状态放入 `BacktestContext` 和 `RuntimeCache`。
- `FAST_PIPELINE=1` 下结果通过 dataclass 传递，不把结果镜像进缓存。
- mode-specific 重依赖延迟导入，降低 CLI 和测试启动成本。
- Pydantic 行级校验按需开启，不进入默认热路径。

## 6. 缓存

- `core.caching.runtime_cache.RuntimeCache`：单 run、单进程缓存和输出清理容器。
- `core.caching.price_data_cache.PriceDataCache`：单对象价格读取 facade。
- `core.caching.shared_price_cache.SharedPriceFrameCache`：跨进程共享内存缓存，owner 清理生命周期。
- `core.caching.price_l2.PriceParquetL2Cache`：本地 Parquet L2。

缓存生命周期不依赖全局 reset。全局 reset 只服务遗留状态清理和测试隔离。

## 7. Web

`web/execution.py` 调用 `run_backtest_session_with_overrides()`，只接受 V1 `PortfolioRunResult`。`web/exporter.py` 将 `PortfolioArtifacts` 导出为策略库 JSON。

Web API 不包含替代引擎路由或生成终端路由。

## 8. 验证边界

结构边界由以下测试守住：

- `tests/test_import_boundaries.py`
- `tests/test_runtime_cache_boundaries.py`
- `tests/test_runtime_artifact_boundaries.py`
- `tests/test_documentation_contracts.py`

性能边界由以下脚本守住：

- `tools/perf_smoke.py`
- `tools/hotpath_smoke.py`
- `tools/profile_backtest.py`
