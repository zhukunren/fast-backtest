# 重构路线图（2026-03-20）

本文档把当前架构判断展开为可执行的分阶段重构计划，并作为实施过程中的状态记录。

2026-04-03 更新：

- 当前日常执行以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 为准。
- 该精简计划保留低风险可维护性改造，并明确延期责任链、Repository、插件化、事件驱动等高抽象方案。

目标不是大重写，而是在保持主回测链、因子链、Web 面板持续可运行的前提下，逐步收口边界、降低耦合、提升目录可发现性。

## 1. 目标与非目标

目标：

- 收紧 `strategies/`、`backtest/`、`factorlab/`、`factors/` 之间的依赖边界
- 把真正通用的 DataFrame 规范化/校验/择时辅助下沉到 `core/`
- 降低 CLI 薄入口与 session 编排层之间的重复包装
- 清理目录职责，让“框架代码”和“研究脚本”更容易区分
- 在每一阶段保留可复现回归入口，避免交易语义漂移

非目标：

- 不做一次性目录大搬迁
- 不在本轮统一重写全部历史策略
- 不在边界梳理阶段同时改交易逻辑、成本模型或并发模型

## 2. 回归基线

每个阶段至少执行以下回归：

```powershell
python tests/test_offline_smoke.py
python -m pytest tests/test_reset_registry.py tests/test_factor_loader.py tests/test_factor_bridge.py tests/test_factor_runner_offline.py web/tests/test_strategy_library_catalog.py tests/test_web_security.py -q
```

若修改交易/合并逻辑，再追加：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

## 3. Phase 1：下沉通用表格/择时辅助

状态：`Batch 2 已完成`

目标：

- 消除 `backtest/`、`factorlab/`、`factors/` 对 `strategies.strategy_utils` 的直接依赖
- 直接删除 `strategies.strategy_utils`，不保留兼容层

实施批次：

### Batch 1（当前执行）

- 新增 `core/dataframe_utils.py`
  - `normalize_columns`
  - `parse_trade_date`
  - `validate_required_columns`
  - `validate_no_duplicate_dates`
- 新增 `core/market_timing.py`
  - `clear_timing_cache`
  - `align_timing_signal`
  - `apply_timing_filter`
  - `get_board_members`
  - `get_all_board_codes`
  - `read_board_index_cached`
  - `read_index_cached`
- 将以下模块切换到 `core`：
  - `backtest/signal/processor.py`
  - `factors/base.py`
  - `factors/templates/factor_template.py`
  - `factors/builtin/price_volume_trend.py`
  - `factorlab/bridge.py`
  - `factorlab/runner.py`
- 将活跃策略、数据脚本、Web 策略镜像、AI/工具运行器全部切到新模块
- 删除 `strategies/strategy_utils.py`
- 新增 `strategies/validation.py`，只保留策略契约校验

### Batch 2

- 逐步把残余的文档、提示词、历史说明同步到新模块布局
- 更新模板与说明文档，明确新代码优先使用 `core/*`

验收标准：

- `backtest/`、`factorlab/`、`factors/` 不再直接 import `strategies.strategy_utils`
- 活跃代码中不再出现 `strategies.strategy_utils`
- 回归测试全部通过

## 4. Phase 2：拆薄应用层

状态：`已完成`

目标：

- 让 `BacktestApplication` 只做编排，不继续承载诊断、导出、摘要打印的细节

建议拆分：

- `app/run_bootstrap.py`
  - 配置读取
  - 启动参数解析
  - 运行上下文创建
- `app/run_summary_service.py`
  - `curve/assess/single` 的摘要打印
- `app/artifact_export_service.py`
  - 元数据写入
  - Web 导出
  - 诊断产物挂接
- `app/backtest_execution_service.py`
  - 主回测执行
  - 回测异常转失败元数据

验收标准：

- CLI 入口只保留生命周期编排
- Web 导出不再由应用层静态方法直接触发
- 运行输出与当前一致

## 5. Phase 3：清理目录职责

状态：`Batch 5 已完成`

目标：

- 把 `data/` 从“数据访问 + 研究脚本混放”调整为真正的数据域

建议方向：

- `data/` 只保留：
  - `data_loader.py`
  - `market_data.py`
  - `mysql_support.py`
  - `trade_calendar.py`
  - `universe_utils.py`
  - 本地数据源适配器
- 将研究脚本迁到新目录：
  - `research/`
  - `experiments/`
  - 或 `runscripts/`

实施批次：

### Batch 1（已完成）

- `data/` 仅保留运行时数据访问模块与 provider
- 研究策略模块、参数搜索脚本、扫描脚本、`common/style_common.py`、`common/strategy_proxy.py`、`common/shared_price_cache.py` 迁入 `research/`
- `tools/` / `tests/` 中的研究辅助 import 切到 `research.*`
- 新研究脚本默认输出切到 `research/_runs/`

### Batch 2（部分完成）

- 继续收敛研究脚本之间的共享抽象，避免 `research/` 根目录继续膨胀
- 已完成：将共享 helper 下沉到 `research/common/`
- 已完成：清理 `data/_runs/` 历史产物目录，研究输出统一切到 `research/_runs/`
- 已完成：新增 `research/_runs/README.md`，明确研究产物输出边界
- 视使用频率决定是否把研究策略再分层到 `research/strategies/`、`research/search/`

验收标准：

- 新同事能只看目录就区分框架层和研究层
- `data/` 不再承担实验脚本归档职责

## 6. Phase 4：统一新策略契约

状态：`已完成`

目标：

- 收口运行时策略模块契约，彻底删除公共 loader 的函数式 fallback

实施结果：

- `strategies/strategy_loader.py` 只接受 `class Strategy(BaseStrategy)`
- 活跃运行时策略模块全部显式导出 `Strategy`
- 模板通过 `strategies.factory.create_strategy_class(...)` 暴露标准类契约，保留现有 `<editable>` 结构
- 删除 `strategies/adapters.py`
- `research/common/strategy_proxy.py` 成为研究域内部唯一保留的路径/pyc 装配桥接点，不再影响主运行时

验收标准：

- 新增运行时策略只有一种加载契约
- 公共 loader 不再包含函数式兼容分支
- 研究路径/pyc 代理仍可在 `research/` 内部使用

## 7. Phase 5：更深层抽象优化

状态：`Batch 6 已完成`

目标：

- 在不改变交易结果的前提下，进一步统一组合阶段接口与产物交换方式

实施批次：

### Batch 1（已完成）

- 新增 `backtest/broker/result.py`，Broker 组合执行改为返回结构化结果
- `PortfolioStageResult` 扩展为显式携带 `portfolio_orders_df` / `portfolio_fills_df`
- `PortfolioBacktestRunner` 优先消费 broker 结构化结果，不再回头从旧缓存镜像反查 fills 才组装阶段结果
- `assess` 汇总与 curve 最终摘要优先使用阶段返回对象，减少对旧缓存镜像的隐式回读

### Batch 2（已完成）

- 新增 `backtest/netvalue/result.py`，legacy/slot 净值合并新增结构化结果对象
- `merge_net_value_from_trading_dfs()` 保留旧 DataFrame 包装；主链改为优先使用 `merge_net_value_result_from_trading_dfs()`
- `PortfolioStageResult` 继续扩展，显式携带 `return_date_with_returns_dict` / `risk_control_summary_df` / `risk_control_events_df` / `cost_summary_df`
- 组合 runner 对 legacy/slot 链路也优先消费阶段显式返回值，进一步减少对旧缓存镜像的隐式依赖

### Batch 3（已完成）

- 新增 `backtest/artifacts.py`，统一定义 `PortfolioArtifacts`
- `PortfolioRunResult` 显式携带 `artifacts`，作为应用层、诊断层、AI/Web 导出层的主交换对象
- `backtest/diagnostics.py` 改为直接消费 `PortfolioArtifacts`，不再以旧缓存容器作为诊断主输入
- `app/diagnostics_service.py` / `app/artifact_export_service.py` / `ai/backtest_executor.py` 沿 `PortfolioRunResult.artifacts` 传递最终产物
- `web/exporter.py` 改为优先消费显式 artifacts；运行时缓存不再承担导出结果组装职责

### Batch 4（已完成）

- `web/backtest_runner.py` 改为直接调用 `run_portfolio_backtest_result()`，不再依赖 `run_portfolio_backtest()` 的裸 DataFrame 返回
- Web 批跑元数据直接复用 `PortfolioRunResult` 的汇总字段与 `artifacts`
- `web/library.py` 的策略库回测与缓存导出改为优先消费 `PortfolioRunResult.artifacts`
- `daily_holdings` / `trades` / `net_value` 缓存导出链不再从旧缓存镜像反查主结果

### Batch 5（已完成）

- `web/exporter.py` 下沉公共 payload builder，统一产出 `net_value` / `trades` / `positions` / `daily_holdings`
- `web/library.py` 的策略库缓存导出复用 `web.exporter` 的公共构建逻辑，去掉重复 JSON 组装实现
- `ai/backtest_executor.py` 的 `get_summary_df()` 对 `assess` 模式优先读取显式 `PortfolioRunResult.data`
- Web/AI 两侧对旧缓存镜像中结果表的依赖进一步降为兜底路径

### Batch 6（已完成）

- 新增 `app/backtest_session_service.py`，CLI / Web 共用单次回测会话入口，继续收敛应用层编排
- 新增 `config/overrides.py` + `web/run_config.py`，Web 运行配置改为显式 dataclass 覆盖，不再通过环境变量旁路主执行链
- 新增 `core/runtime_flags.py`，用 contextvars 承载 `quiet/tag_log_path` 等运行期标志，减少全局环境状态写入
- 新增 `core/runtime_reset.py`，主执行链与 worker 切换改为显式 reset 已知 cache 与策略本地 runtime state
- `strategies.factory.create_strategy_class(...)` 自动暴露 `reset_runtime_state()`，并清理策略模块内的 `lru_cache`
- `core/reset_registry.py` 退回兼容/测试 fallback；主程序、诊断复跑、batch worker 切换已不再依赖 `reset_all()` 发现式清理

候选事项（后续批次）：

- 为 `legacy/slot/broker` 补一层更稳定的组合执行协议
- 将 Web / AI 的运行入口进一步服务化，减少横向直连
- 若无新增需求，Phase 5 可在当前节点收口，避免进入收益递减的抽象整理

## 8. 执行顺序

推荐 PR 顺序：

1. Phase 1 / Batch 1：通用工具下沉到 `core`
2. Phase 1 / Batch 2：外围模块切换到 `core`
3. Phase 2：拆薄 `BacktestApplication`
4. Phase 3：清理 `data/` 目录职责
5. Phase 4：统一新策略契约
6. Phase 5：更深层抽象优化

## 9. 当前进度

`2026-03-21`

- 已完成：路线图文档落盘
- 已完成：Phase 1 / Batch 1（活跃代码切到 `core`，旧 `strategies.strategy_utils.py` 已删除）
- 已完成：Phase 2（`BacktestApplication` 已拆为 bootstrap / execution / diagnostics / summary / artifact services）
- 已完成：Phase 3 / Batch 1（`data/` 收敛为运行时数据域，研究代码迁入 `research/`）
- 已完成：Phase 3 / Batch 2（部分）：`research/common/` 已建立，共享 helper 已下沉，`data/_runs/` 已删除，研究输出统一到 `research/_runs/`
- 已验证：`python -m pytest tests/test_batch_session_cache.py -q`
- 已验证：`python -m pytest tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_topn_trade_segments_summary.py tests/test_reset_registry.py -q`
- 已验证：`python tests/test_offline_smoke.py`
- 已验证：`python -m pytest tests/test_reset_registry.py tests/test_factor_loader.py tests/test_factor_bridge.py tests/test_factor_runner_offline.py web/tests/test_strategy_library_catalog.py tests/test_web_security.py -q`
- 已完成：Phase 4（运行时策略模块统一为 `Strategy(BaseStrategy)`，公共 loader 兼容层已删除）
- 已完成：Phase 5 / Batch 1（broker 组合执行返回结构化结果，阶段结果对象显式携带 orders/fills）
- 已完成：Phase 5 / Batch 2（legacy/slot 净值合并返回结构化结果，阶段结果对象显式携带 processed/risk/cost 产物）
- 已完成：Phase 5 / Batch 3（运行结果显式携带 `PortfolioArtifacts`，诊断与 Web 导出主链不再依赖旧缓存回读）
- 已完成：Phase 5 / Batch 4（Web 批跑与策略库缓存链切到 `run_portfolio_backtest_result()` 与 `PortfolioRunResult.artifacts`）
- 已完成：Phase 5 / Batch 5（Web 导出与策略库缓存共享 payload builder，AI assess 摘要优先读取显式结果）
- 已完成：Phase 5 / Batch 6（CLI / Web 会话入口收口，Web 环境变量旁路移除，主执行链改为显式 `runtime_reset`）
- 已验证：`python -m pytest tests/test_backtest_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_application_diagnostics.py tests/test_web_exporter.py -q`
- 已验证：`python -m pytest tests/test_net_value_merge.py tests/test_slot_cash_regressions.py tests/test_end_to_end_consistency.py tests/test_assess_broker_mode.py tests/test_broker_edge_regressions.py tests/test_window_end_next_open.py tests/test_topn_trade_segments_summary.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_batch_session_cache.py tests/test_reset_registry.py tests/test_backtest_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py -q`
- 已验证：`python -m pytest web/tests/test_library_regressions.py web/tests/test_strategy_library_catalog.py tests/test_web_exporter.py -q`
- 已验证：`python -m pytest tests/test_net_value_merge.py tests/test_slot_cash_regressions.py tests/test_end_to_end_consistency.py tests/test_assess_broker_mode.py tests/test_broker_edge_regressions.py tests/test_window_end_next_open.py tests/test_topn_trade_segments_summary.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_batch_session_cache.py tests/test_reset_registry.py tests/test_backtest_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py web/tests/test_library_regressions.py web/tests/test_strategy_library_catalog.py -q`
- 已验证：`python -m pytest tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py web/tests/test_library_regressions.py web/tests/test_strategy_library_catalog.py -q`
- 已验证：`python -m pytest tests/test_net_value_merge.py tests/test_slot_cash_regressions.py tests/test_end_to_end_consistency.py tests/test_assess_broker_mode.py tests/test_broker_edge_regressions.py tests/test_window_end_next_open.py tests/test_topn_trade_segments_summary.py tests/test_application_assess_summary.py tests/test_application_diagnostics.py tests/test_batch_session_cache.py tests/test_reset_registry.py tests/test_backtest_diagnostics.py tests/test_backtest_executor_diagnostics.py tests/test_web_exporter.py web/tests/test_library_regressions.py web/tests/test_strategy_library_catalog.py -q`
- 已验证：`python tests/test_offline_smoke.py`
- 已验证：`python -m pytest tests/test_offline_smoke_baseline.py tests/test_check_topn_slice.py tests/test_end_to_end_consistency.py tests/test_net_value_merge.py tests/test_topn_trade_segments_summary.py -q`
- 已验证：`python tools/check_topn_slice.py --date 2025-05-16 --top 10`
- 已验证：`python -m py_compile core/runtime_reset.py strategies/factory.py strategies/base.py app/backtest_session_service.py app/diagnostics_service.py backtest/engine_batch.py strategies/custom/limitup_gene_pullback_board_top2.py tests/test_runtime_reset.py web/tests/test_strategy_library_catalog.py`
- 已验证：`python -m pytest tests/test_runtime_reset.py tests/test_reset_registry.py -q`
- 已验证：`python -m pytest web/tests/test_library_regressions.py tests/test_logging_quiet.py -q`
- 已验证：`$env:PLOT_NET_VALUE='0'; python main.py`
- 已验证：`web.backtest_runner._run_single_strategy('strategies.generated.focus_medium_frontier_i6', Path('output'))`
- 已验证：`web.library._run_single('breakout_20')`
- 已补充：离线样本口径基线已冻结到 `tests/baselines/offline_smoke_curve_baseline.json`；`check_topn_slice.py` 现可在目标日期无信号时给出最近可用切片日期
- 下一步：Phase 5 可以收口；后续若继续，优先做面向业务的新功能或策略质量改进，而不是继续抽象整理

