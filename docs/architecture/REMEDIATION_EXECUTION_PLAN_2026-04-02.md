# 修复执行计划（2026-04-02）

本文档用于跟踪本轮结构性修复的执行顺序、验收标准与阶段进度。

目标：

1. 移除 `strategies/` 中的兼容壳、动态加载与目录黑魔法
2. 将执行语义收口为单一真相源，减少 `engine_metrics / engine_one_stock / allocation.segment` 重复逻辑
3. 将残留研究脚本迁出 `tools/`，统一研究输出边界
4. 将 `MemoryStore` 从中层执行链降级为可选缓存，改为显式结果对象传递
5. 继续收窄运行时缓存边界，移除 `MemoryStore/store` 命名并清理测试中最后一批仅为缓存注入存在的样板

约束：

- 本轮允许删除旧接口与旧兼容代码，不保留向后兼容层
- 每个阶段完成后，必须先通过该阶段定义的测试，再进入下一阶段
- 每个阶段完成后，必须同步更新本文档中的状态、改动摘要与验证记录
- 性能优先；如遇架构与性能冲突，优先选择显式数据流与低复制方案

---

## 阶段总览

| 阶段 | 状态 | 目标 | 主要落点 | 进入下一阶段前的验证 |
| --- | --- | --- | --- | --- |
| Phase 0 | completed | 计划落盘、建立执行与记录机制 | `docs/architecture/REMEDIATION_EXECUTION_PLAN_2026-04-02.md` | 文档创建完成 |
| Phase 1 | completed | 清理 `strategies/catalog` 与动态加载 | `strategies/` | 策略加载/导出相关测试 |
| Phase 2 | completed | 抽离统一执行语义模块 | `backtest/engine_metrics.py` `backtest/engine_one_stock.py` `backtest/allocation/segment.py` | 执行语义与交易段测试 |
| Phase 3 | completed | 迁移研究搜索脚本并统一输出目录 | `tools/` `research/` | 研究脚本导入/基础测试 |
| Phase 4 | completed | 显式化批量回测与信号流水线数据传递，弱化 `MemoryStore` | `backtest/engine_batch.py` `backtest/signal/processor.py` `backtest/portfolio_runner.py` 及相关阶段模块 | 主链回归/离线 smoke/关键信号测试 |
| Phase 5 | completed | 文档收尾与残余风险确认 | `docs/` | 文档与最终验证通过 |
| Phase 6 | completed | 去除 allocator / broker / netvalue / signal 等领域层的 store 副作用 | `backtest/allocation/` `backtest/broker/` `backtest/netvalue/` `backtest/signal/` | 领域层回归与离线 smoke |
| Phase 7 | completed | 清理最后一批 store 边界形参与死接口 | `backtest/portfolio_runner.py` `backtest/signal/precheck.py` `app/` `ai/` `web/` `research/` `tests_support/` | API 边界回归 / offline smoke |
| Phase 8 | completed | 将 `BacktestContext.store` 收窄为轻量运行时缓存契约，并清理测试中的 store 注入样板 | `core/runtime_cache.py` `backtest/context.py` `app/runtime.py` `tests/` | 运行时缓存回归 / 全链最终回归 |

---

## Phase 0 - 计划与记录基线

状态：completed

输出：

- 建立本执行计划文档
- 约定每个 Phase 的测试门槛与更新格式

验证：

- 无代码测试；以文档落盘为准

---

## Phase 1 - 清理 strategies 包结构

状态：completed

问题：

- `strategies/builtin/common.py` 通过 `spec_from_file_location` 动态加载真实实现
- `strategies/builtin/generated/qualified` 通过 `__path__` 拼接目录制造兼容壳
- `strategies/catalog/` 与真实包路径并存，增加定位与维护成本

执行项：

1. 将 `strategies/catalog/builtin/*.py` 迁回 `strategies/builtin/`
2. 将 `strategies/catalog/generated/*.py` 迁回 `strategies/generated/`
3. 将 `strategies/catalog/qualified/*.py` 迁回 `strategies/qualified/`
4. 删除 `strategies/catalog/` 相关兼容路径逻辑
5. 将 `strategies/builtin/__init__.py`、`strategies/generated/__init__.py`、`strategies/qualified/__init__.py` 简化为无副作用包入口
6. 更新 `strategies/layout.py` 与依赖文档

验收标准：

- 不再存在 `strategies` 下基于 `spec_from_file_location` 的模块级动态加载
- 不再存在通过 `__path__` 指向 `strategies/catalog/*` 的兼容壳
- `strategies.catalog.*` 从运行时路径中移除

阶段测试：

```powershell
python -m pytest tests/test_strategy_loader_contract.py -q
python -m pytest tests/test_run_metadata_git.py -q
python -m pytest tests/test_basic.py -q
```

完成记录：

- 已将 `strategies/catalog/builtin/*.py`、`strategies/catalog/generated/*.py`、`strategies/catalog/qualified/*.py` 迁回真实包目录
- 已删除 `strategies/catalog/` 兼容目录
- 已移除 `strategies/builtin/__init__.py`、`strategies/generated/__init__.py`、`strategies/qualified/__init__.py` 中的兼容路径黑魔法与 eager import
- 已将 `strategies/layout.py` 改为直接目录布局
- 本阶段不保留旧兼容壳

---

## Phase 2 - 统一执行语义

状态：completed

问题：

- `buy_timing / sell_timing / shift_t1_sell / allow_terminal_buy` 的解释逻辑分散在多个模块
- 状态机之后的 entry/exit 解析、交易汇总、净值汇总存在重复实现

执行项：

1. 新增统一执行语义模块，集中解析执行策略
2. 统一 `direction -> buy_trade/sell_trade` 转换入口
3. 统一 entry/exit 解析逻辑，供 `engine_metrics` 与 `allocation.segment` 共用
4. 清理重复的 `shift_t1_sell`/`allow_terminal_buy` 推导逻辑

验收标准：

- 执行策略归一化逻辑只保留一处实现
- `engine_metrics` 与 `allocation.segment` 不再各自维护一套独立的 entry/exit 规则

阶段测试：

```powershell
python -m pytest tests/test_execution_semantics.py -q
python -m pytest tests/test_segment_contracts.py -q
python -m pytest tests/test_topn_signal_segments.py -q
python -m pytest tests/test_engine_metrics_summary_only.py -q
```

完成记录：

- 已新增 `backtest/execution_semantics.py`，统一收口 `buy_timing / sell_timing / shift_t1_sell / allow_terminal_buy / allow_intraday`
- 已新增统一的 `build_position_transition_flags()`，消除 `engine_metrics` 内部对 entry/exit 位移规则的重复实现
- 已新增统一的 `iterate_trade_windows_from_flags()`，由 `engine_metrics` 与 `allocation.segment` 共享 entry/exit 解析逻辑
- `build_daily_equity_curve()` 已改为走统一 transition helper，修复 `buy_timing=signal_close` 时仓位从下一根 K 线才生效的问题
- `build_trades_from_signals()` 在非止损路径下不再重复维护独立的 entry/exit 解析分支
- 已补充 `tests/test_execution_semantics.py`，覆盖 `signal_close` 入场时净值曲线仓位与收益落点

---

## Phase 3 - 迁移研究脚本

状态：completed

问题：

- `tools/search_*.py` 仍承载研究搜索实现
- 研究脚本输出目录仍有历史写法，未完全统一到 `research/_runs/`

执行项：

1. 将 `tools/search_*.py` 的真实实现迁入 `research/`
2. 统一改为包内导入，不再依赖项目根目录裸模块搜索
3. 统一研究输出目录到 `research/_runs/`
4. 删除旧 `tools/search_*.py` 入口与相关文档中的旧路径表述

验收标准：

- `tools/` 不再承载研究搜索实现
- 研究脚本统一位于 `research/` 命名空间
- 新运行产物不再写入历史 `output/broad_template_search` 这类目录

阶段测试：

```powershell
python -m pytest tests/test_basic.py -q
python -m pytest tests/test_check_topn_slice.py -q
```

完成记录：

- `tools/search_*.py` 的 5 个真实实现已迁入 `research/` 顶层命名空间
- `tools/` 不再保留研究搜索脚本；旧入口已直接删除，不保留兼容壳
- `research/run_*`、`distinct_style_*`、`score_close_*` 等脚本已改为显式 `from research import ...` 包内导入，不再依赖 `tools/` 或项目根目录裸模块搜索
- 迁移后的研究搜索脚本输出目录已统一到 `research/_runs/`，历史 `output/*search*` 写入路径已移除
- 已新增 `tests/test_research_search_modules.py`，冻结研究搜索模块的位置与输出边界

---

## Phase 4 - 弱化 MemoryStore，改用显式结果传递

状态：completed

问题：

- 批量回测、信号汇总、交易段提取、组合阶段仍在中层大量依赖 `MemoryStore`
- `FAST_PIPELINE` 与“必须依赖 store 回读中间产物”被耦合在一起

执行项：

1. 为批量回测结果引入显式结果对象（summary / signal_frames / price_frames / t1 stats）
2. 为信号流水线引入显式输入对象，优先消费 `signal_frames`
3. 为价格读取链引入可选显式 `price_frames` / `PriceDataCache`
4. 让 `MemoryStore` 退回到可选缓存与兼容测试辅助角色
5. 更新 `portfolio_runner` 将各阶段产物通过结果对象传递，而非回读 store

验收标准：

- 主执行链可在不依赖 `store.signals.signal_data_dict` 的前提下完成回测
- 关键中层函数支持显式输入，不再强制要求 `MemoryStore`
- `MemoryStore` 只在缓存/输出收集层保留

阶段测试：

```powershell
python -m pytest tests/test_signal_processor_topn.py -q
python -m pytest tests/test_topn_signal_segments.py -q
python -m pytest tests/test_net_value_merge.py -q
python tests/test_offline_smoke.py
python -m pytest tests/test_end_to_end_consistency.py -q
```

完成记录：

- 已新增 `BatchBacktestResult.summary_df`，批量回测结果不再只暴露 list 摘要，主链可显式消费 `backtest_summary_df`
- 已将 `SignalPipelineRunner` 改为显式透传 `daily_summary_df` 与 `TradeSegmentsBuildResult`，不再依赖 `store.signals.*` 回读信号日报、TopN 交易段与 `all_trade_dates`
- 已将 `PortfolioArtifacts` 扩展为显式承载 `backtest_summary_df`、`signal_daily_summary_df`、`all_trade_dates_df`、`all_trade_dates_report_df`、`topn_trade_segments_*`
- 已将 `merge_net_value_result_from_trading_dfs()` 改为仅通过显式返回对象暴露风险汇总、cost、processed curves 与净值结果
- 已将 `create_backtest_context()` 改为在未提供 `store` 时内部创建最小 `MemoryStore`；`run_portfolio_backtest()` / `run_portfolio_backtest_result()` 则已删除 `store` 入口，主链逻辑结果不再依赖调用方先构造完整 store
- `MemoryStore` 现在退回可选缓存/落地容器；主链显式结果对象优先级高于 `store.signals` / `store.prices` / `store.portfolio`

阶段测试：

```powershell
python -m pytest tests/test_explicit_pipeline_data_flow.py tests/test_run_modes.py tests/test_net_value_merge.py tests/test_signal_processor_topn.py tests/test_batch_session_cache.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_assess_broker_mode.py tests/test_end_to_end_consistency.py -q
python tests/test_offline_smoke.py
```

---

## Phase 5 - 文档收尾

状态：completed

执行项：

1. 更新 `docs/README.md`
2. 更新 `docs/architecture/README.md`
3. 更新 `docs/architecture/CURRENT_ARCHITECTURE.md`
4. 如涉及运行方式变化，更新 `README.md`
5. 如涉及验证边界变化，更新 `docs/validation/pydantic.md`

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py -q
python -m pytest tests/test_offline_smoke.py -q
```

完成记录：

- 已更新 `docs/README.md`，补充显式结果链与 `MemoryStore` 角色变化说明
- 已更新 `docs/architecture/README.md`，补充阶段结果对象与“runner 无需预建 store、context 按需自建最小 store”的运行方式说明
- 已更新 `docs/architecture/CURRENT_ARCHITECTURE.md`，将当前真实架构刷新到 2026-04-02，并记录 `PortfolioArtifacts` / `BatchBacktestResult` / `TradeSegmentsBuildResult` 的主链职责
- 已更新 `README.md`，将用户侧说明改为优先消费 `PortfolioRunResult.artifacts`
- 已更新 `docs/validation/pydantic.md`，同步显式运行时契约与自动创建 store 的边界说明
- 已完成 Phase 5 后续扫尾：`ai.BacktestExecutor` 现默认直接走 `run_portfolio_backtest_result()`，`web.exporter.export_run()` 支持直接消费 `PortfolioRunResult`，`core.output_utils.clear_output_files()` 支持 `store=None`

阶段测试：

```powershell
python -m pytest tests/test_import_boundaries.py -q
python tests/test_offline_smoke.py
```

---

## Phase 6 - 领域层去 store 副作用

状态：completed

问题：

- allocator / broker / signal / trade_extraction / topn evaluation / netvalue merge 仍存在“返回显式结果 + 顺手写 store”双轨
- 这种双真相源会让调用方继续依赖 `store.signals.*` / `store.portfolio.*`，增加陈旧状态风险与边界复杂度

执行项：

1. 为 allocator 引入结构化结果对象，并让组合阶段只消费显式结果
2. 移除 broker / signal / trade_extraction / topn evaluation / netvalue merge 的领域层 store 副作用
3. 让 `app/` / `ai/` / `web/` / tools 优先消费 `PortfolioRunResult` / `PortfolioArtifacts` / 阶段 result
4. 删除只为 store 留存的辅助接口与测试假设

验收标准：

- 领域函数不再依赖写 `store.*` 才能把结果传给下游
- `PortfolioRunner` 与上层服务只通过显式结果对象串联主链
- `MemoryStore` 退回可选缓存/调试镜像，不再承担领域结果交换职责

阶段测试：

```powershell
python -m pytest tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_group_cap.py tests/test_allocator_slot_assignment_mode.py tests/test_slot_cash_regressions.py tests/test_execution_policy_propagation.py tests/test_run_modes.py tests/test_end_to_end_consistency.py -q
python tests/test_offline_smoke.py
```

完成记录：

- 已新增 `AllocationBuildResult`，allocator 不再只返回裸 `dict[str, DataFrame]`
- `build_trade_segments()` 已停止写 `store.portfolio.return_date_dict` / `return_date_with_returns_dict`，改为只返回结构化结果并在需要时落盘
- `PortfolioStageRunner` 已改为消费 `AllocationBuildResult.trading_dfs`
- `run_signal_pipeline()` 已将 `signal_input_report_df` / `candidate_df` / `daily_summary_df` 收口到 `SignalSelectionResult`，不再把 TopN 候补、日报和输入报告写回 `store.signals.*`
- `build_all_trade_segments()`、`evaluate_topn_signal_trade_segments()` 已停止把 TopN 交易段明细/汇总写回 `store.signals.*`
- `run_broker_portfolio()` 已停止把净值、订单、成交写回 `store.portfolio.*`，仅返回 `BrokerPortfolioResult`
- `merge_net_value_result_from_trading_dfs()` 已停止把风险汇总、风险事件、实际交易段、成本汇总和净值写回 `store.portfolio.*`，仅返回 `NetValueMergeResult`
- `PortfolioBacktestRunner` 在 assess 路径遇到 TopN 交易段评估异常时，已直接构造空结果对象，避免回退读取 `store` 中的陈旧产物
- 已将 Phase 6 对应测试改为优先断言显式结果对象，不再依赖 `store.signals.*` / `store.portfolio.*` 副产物
- `run_backtest_all_stocks()` 已停止把 `signal_frames` / `price_frames` / `backtest_summary_df` 镜像写回 `store`，批量回测结果只通过 `BatchBacktestResult` 透传
- `build_portfolio_artifacts()` 与 `build_portfolio_run_result()` 已收紧为显式输入契约，不再从 `store` 回填 artifacts / 实际交易段汇总
- `BacktestExecutor.get_summary_df()` 已改为只消费 `PortfolioRunResult.data` / `PortfolioArtifacts.backtest_summary_df`
- `tools/research_limitup_gene_pullback_board_top2.py` 已切换到 `SignalPipelineResult` / `PortfolioStageResult` / `PortfolioArtifacts` 显式结果链，不再读取 `store.signals.signal_daily_summary_df`

当前验证：

```powershell
python -m pytest tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_group_cap.py tests/test_allocator_slot_assignment_mode.py tests/test_slot_cash_regressions.py tests/test_execution_policy_propagation.py tests/test_run_modes.py tests/test_end_to_end_consistency.py -q
python tests/test_offline_smoke.py
python -m pytest tests/test_signal_processor_topn.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_broker_edge_regressions.py tests/test_net_value_merge.py tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_explicit_pipeline_data_flow.py tests/test_end_to_end_consistency.py tests/test_offline_smoke_baseline.py -q
python tests/test_offline_smoke.py
python -m pytest tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_group_cap.py tests/test_allocator_slot_assignment_mode.py tests/test_slot_cash_regressions.py tests/test_execution_policy_propagation.py tests/test_signal_processor_topn.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_broker_edge_regressions.py tests/test_net_value_merge.py tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_explicit_pipeline_data_flow.py tests/test_end_to_end_consistency.py tests/test_offline_smoke_baseline.py tests/test_batch_session_cache.py tests/test_backtest_executor_diagnostics.py tests/test_application_diagnostics.py tests/test_web_exporter.py -q
python tests/test_no_signals.py
python tests/test_offline_smoke.py
```

---

## Phase 7 - API 边界死接口清理

状态：completed

问题：

- 主链虽已完成显式结果传递，但仍残留少量只为历史 store 用法保留的 API 形参
- 顶层 runner / 辅助脚本 / 预检 helper 仍允许把 `store` 作为输入边界的一部分，增加理解成本与测试样板

执行项：

1. 删除 `run_backtest_all_stocks()`、`run_signal_pipeline()`、`build_trade_segments()`、`build_all_trade_segments()`、`evaluate_topn_signal_trade_segments()`、`build_trade_plan()`、`run_broker_portfolio()`、`merge_net_value_result_from_trading_dfs()` 等边界上的死 `store` 形参
2. 删除 `run_portfolio_backtest()` / `run_portfolio_backtest_result()` 的 `store` 入口，统一通过内部 `create_backtest_context()` 自建最小 store
3. 将 precheck / broker / allocator / TopN 交易段相关测试全部切换为显式 `signal_frames` / `price_frames`
4. 清理 AI、应用层、多起始点诊断、研究脚本与离线 smoke 对旧 `store=` 入口的调用

验收标准：

- 主执行链公共 API 不再暴露只为历史 `MemoryStore` 兼容存在的 `store` 形参
- 预检、TopN 交易段、broker / allocator / netvalue 测试统一通过显式 `price_frames` / `signal_frames` 驱动
- `run_portfolio_backtest_result()`、`merge_net_value_result_from_trading_dfs()` 与 `export_run()` 的公开调用面收紧为显式结果链

阶段测试：

```powershell
python -m pytest tests/test_batch_session_cache.py tests/test_web_exporter.py tests/test_backtest_executor_diagnostics.py tests/test_run_modes.py -q
python -m pytest tests/test_signal_processor_topn.py tests/test_no_signals.py tests/test_explicit_pipeline_data_flow.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_broker_plan.py tests/test_broker_edge_regressions.py tests/test_broker_same_day_rebuy.py tests/test_broker_weighting_merge.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_group_cap.py tests/test_allocator_slot_assignment_mode.py tests/test_execution_policy_propagation.py tests/test_slot_cash_regressions.py tests/test_net_value_merge.py tests/test_end_to_end_consistency.py tests/test_run_modes.py -q
python -m pytest tests/test_signal_precheck.py tests/test_require_next_bar.py tests/test_p0_regressions.py tests/test_e2e_smoke_single_mode.py -q
python -m pytest tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_group_cap.py tests/test_allocator_slot_assignment_mode.py tests/test_slot_cash_regressions.py tests/test_execution_policy_propagation.py tests/test_signal_processor_topn.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_broker_edge_regressions.py tests/test_broker_plan.py tests/test_broker_same_day_rebuy.py tests/test_broker_weighting_merge.py tests/test_net_value_merge.py tests/test_run_modes.py tests/test_assess_broker_mode.py tests/test_explicit_pipeline_data_flow.py tests/test_end_to_end_consistency.py tests/test_offline_smoke_baseline.py tests/test_batch_session_cache.py tests/test_backtest_executor_diagnostics.py tests/test_application_diagnostics.py tests/test_web_exporter.py tests/test_signal_precheck.py tests/test_require_next_bar.py tests/test_p0_regressions.py tests/test_e2e_smoke_single_mode.py -q
python tests/test_no_signals.py
python tests/test_offline_smoke.py
```

完成记录：

- 已删除 `run_backtest_all_stocks()` 的死 `store` 入口；批量回测调用方只消费 `ctx` 与 `BatchBacktestResult`
- 已删除 `run_signal_pipeline()`、`build_trade_segments()`、`build_all_trade_segments()`、`evaluate_topn_signal_trade_segments()`、`build_trade_plan()`、`run_broker_portfolio()`、`merge_net_value_result_from_trading_dfs()`、`merge_net_value_from_trading_dfs()` 的 `store` 形参
- 已删除 `run_portfolio_backtest()` / `run_portfolio_backtest_result()` 的 `store` 入口；调用方不再需要显式传 `store=None`
- `precheck_tradable()` 与 `backtest.signal.processor._precheck_tradable()` 已切换为显式 `price_frames` 输入，不再接受 `store`
- 已更新 `app/backtest_session_service.py`、`app/diagnostics_service.py`、`ai/backtest_executor.py`、`tools/multi_strategy_backtest.py`、`tests_support/offline_smoke_support.py` 与相关 `research/` 脚本，删除旧 `store=` 调用
- 相关测试已全部改为优先通过 `signal_frames` / `price_frames` 或 `PortfolioRunResult` / `PortfolioArtifacts` 断言，不再借 `store` 注入或回读主链结果
- 已完成 Phase 7 收尾扫尾：`tests_support/offline_smoke_support.py` 不再构造/返回死 `store`，`research/tighter_loosemom_slot_search.py` 与 `tools/research_limitup_gene_pullback_board_top2.py` 删除最后一批无效 `store` 传参
- 已清理 `backtest/allocation/*`、`backtest/broker/plan.py`、`backtest/signal/precheck.py`、`backtest/evaluation/topn_signal_segments.py` 中 `PriceDataCache(..., store=None, use_store=False)` 样板参数，保留默认值即可表达“仅走显式 `price_frames`/内存缓存”

---

## Phase 8 - 运行时缓存边界瘦身

状态：completed

问题：

- `BacktestContext` / `RuntimeContext` 仍携带 `store` / `MemoryStore` 命名，容易让调用方误以为主链仍依赖历史三层结果容器
- 当前 `store` 在主链中实际只剩运行期价格缓存与输出清理职责，但测试里仍大量通过 `create_store()` 构造嵌套容器，只为拿到 `prices.stock_data_dict`

执行项：

1. 引入轻量 `RuntimeCache` / `OutputSink` 契约，只保留运行期缓存与清理所需最小能力
2. 将 `BacktestContext` / `RuntimeContext` / `PriceDataCache` / `clear_output_files()` 从 `store` 命名切换到新的缓存契约
3. 清理测试中仅为 `store.prices.stock_data_dict` / `store.signals.signal_data_dict` 注入存在的辅助构造，统一改为显式 `price_frames` / `signal_frames` / artifacts
4. 更新文档与索引，明确 `MemoryStore` 已被运行时缓存契约替代

验收标准：

- 主运行时上下文与公开辅助函数不再暴露 `MemoryStore` / `store` 命名
- 非测试主链代码不再 import `core.global_store`
- 测试中仅为拿嵌套 dict 而创建 `store` 的样板大幅收敛，优先使用显式 `price_frames` / `signal_frames` / result objects

阶段测试：

```powershell
python -m pytest tests/test_batch_session_cache.py tests/test_application_diagnostics.py tests/test_output_utils.py tests/test_backtest_diagnostics.py tests/test_assess_broker_mode.py tests/test_assess_weighting.py -q
python -m pytest tests/test_trading_allocator_basic.py tests/test_broker_plan.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_signal_processor_topn.py tests/test_no_signals.py -q
python tests/test_offline_smoke.py
```

当前完成记录（Step 1）：

- 已新增 `core/runtime_cache.py`，引入轻量 `RuntimeCache` / `PriceFrameCache` / `OutputSink` 契约
- 已将 `BacktestContext` 的 `store` 字段收窄并重命名为 `runtime_cache`；`create_backtest_context()` 在未显式传入时自动创建最小运行时缓存
- 已将 `RuntimeContext`、`RuntimeBootstrapService`、`clear_output_files()`、`PriceDataCache` 的主命名从 `store` 切换到 `runtime_cache` / `output_sink`
- 非测试主链脚本已不再 import `core.global_store`：`tools/multi_strategy_backtest.py` 与相关 `research/` 搜索脚本已切到 `create_runtime_cache()` / `clear_runtime_cache()`

Step 1 验证：

```powershell
python -m pytest tests/test_batch_session_cache.py tests/test_application_diagnostics.py tests/test_output_utils.py tests/test_backtest_diagnostics.py tests/test_assess_broker_mode.py tests/test_assess_weighting.py -q
```

结果：`45 passed`

当前完成记录（Step 2）：

- 已删除 `core/global_store.py`；代码库内不再保留 `MemoryStore` / `create_store()` / `clear_memory_outputs()` 入口
- 已将测试中最后一批只为拿 `store.prices.stock_data_dict` / `store.signals.signal_data_dict` 而存在的样板改为显式 `price_frames` / `signal_frames` / `PortfolioArtifacts`
- 已清理 `tests/test_run_modes.py`、`tests/test_backtest_diagnostics.py`、`tests/test_topn_trade_segments_summary.py` 等对陈旧 `ctx.store` / `store.portfolio.*` 的断言方式
- 已同步更新 `README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/validation/pydantic.md`、`docs/handbook.md`，将文档口径从 `MemoryStore` 切换到 `RuntimeCache`

Step 2 验证：

```powershell
python -m pytest tests/test_trading_allocator_basic.py tests/test_broker_plan.py tests/test_topn_signal_segments.py tests/test_topn_trade_segments_summary.py tests/test_signal_processor_topn.py tests/test_no_signals.py tests/test_broker_edge_regressions.py tests/test_run_modes.py tests/test_execution_policy_propagation.py tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py tests/test_allocator_slot_assignment_mode.py tests/test_broker_weighting_merge.py tests/test_end_to_end_consistency.py tests/test_broker_same_day_rebuy.py tests/test_window_end_next_open.py tests/test_slot_cash_regressions.py tests/test_net_value_merge.py tests/test_backtest_diagnostics.py tests/test_basic.py tests/test_e2e_smoke_single_mode.py -q
```

结果：`88 passed`

当前完成记录（Step 3 / Cleanup）：

- 已清理 `tests/test_assess_broker_mode.py` 中残留的死 `store = SimpleNamespace(...)` 样板；相关用例现仅保留显式 `fills_df` / `merged_df` / `ctx`
- 已清理 `tests/test_application_assess_summary.py` 中仅为历史上下文字段保留的 `store` 注入；汇总测试现在只构造 `RunSummaryService` 真正消费的字段
- 已将 `core/price_cache.py` 内部 helper 从 `_get_from_store()` / `_put_to_store()` 统一重命名为 `_get_from_runtime_cache()` / `_put_to_runtime_cache()`，并同步清理注释口径
- 已再次核对 `core/`、`backtest/`、`app/`、`ai/`、`web/`、`tools/`、`research/`、`tests/`、`tests_support/` 的 Python 代码，`store` 命名仅保留在历史文档上下文中，不再残留于当前代码边界

Step 3 验证：

```powershell
python -m pytest tests/test_assess_broker_mode.py tests/test_application_assess_summary.py tests/test_broker_plan.py tests/test_signal_precheck.py tests/test_topn_signal_segments.py tests/test_trading_allocator_basic.py -q
```

结果：`27 passed`

补充修复（Final verification blocker）：

- 最终回归暴露默认策略路径 `strategies.builtin.breakout_20` 已悬空；`config` 默认值、README 与 Web/回测相关测试因此可能在真实加载阶段直接失败
- 已新增真实内置策略文件 `strategies/builtin/breakout_20.py`，恢复默认策略模块为可导入、可运行的实体实现，不引入别名或兼容壳

补充修复验证：

```powershell
python -m pytest tests/test_run_modes.py tests/test_web_session_exports.py web/tests/test_library_regressions.py tests/test_run_metadata_git.py tests/test_basic.py -q
```

结果：`27 passed`

当前完成记录（Step 5 / Historical docs cleanup）：

- 已清理 `CLAUDE.md`、`README.md`、`docs/README.md`、`docs/architecture/README.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/validation/pydantic.md` 中残留的旧 `MemoryStore/store` 口径，统一收敛为 `RuntimeCache` / 显式结果对象表述
- 已同步清理 `docs/architecture/REFACTOR_SUMMARY_2026-03-09.md`、`docs/architecture/refactor_roadmap_p1_p3.md`、`docs/architecture/REFACTOR_ROADMAP_2026-03-20.md`、`docs/archive/reviews/code_review.md`、`docs/archive/reports/AI驱动量化策略迭代优化系统_金工研究报告.md` 中的历史缓存命名与旧 API 表述
- 文档侧当前仅保留 `docs/architecture/REMEDIATION_EXECUTION_PLAN_2026-04-02.md` 继续作为修复执行记录提及旧命名；其余现行/历史文档已切到新口径

Step 5 验证：

```powershell
python -m pytest tests/test_import_boundaries.py -q
```

结果：`6 passed`

当前完成记录（Step 6 / Boundary guard tests）：

- 已新增 `tests/test_runtime_cache_boundaries.py`，冻结 `BacktestContext` / `RuntimeContext` / `PriceDataCache` / `clear_output_files()` / `run_portfolio_backtest*()` 的新 API 边界，确保后续改动不能重新暴露 `store` 形参或字段
- 已新增源码树守卫测试，覆盖 `app/`、`ai/`、`backtest/`、`config/`、`core/`、`data/`、`factorlab/`、`indicators/`、`research/`、`strategies/`、`tests_support/`、`tools/`、`web/`，防止 `MemoryStore` / `global_store` / `create_store` / `clear_memory_outputs` / `store` 标识符回流
- 已将“`core/global_store.py` 必须不存在”固化为测试约束，避免旧模块被重新加回代码库

Step 6 验证：

```powershell
python -m pytest tests/test_import_boundaries.py tests/test_runtime_cache_boundaries.py -q
```

结果：`9 passed`

---

## 进度日志

| 时间 | 阶段 | 状态变更 | 摘要 | 验证 |
| --- | --- | --- | --- | --- |
| 2026-04-02 | Phase 0 | completed | 创建执行计划文档，定义阶段与测试门槛 | 文档落盘 |
| 2026-04-02 | Phase 1 | completed | `strategies/catalog/` 已移除，策略包恢复直接目录布局 | `tests/test_strategy_loader_contract.py` `tests/test_run_metadata_git.py` `tests/test_basic.py` |
| 2026-04-02 | Phase 2 | completed | 新增统一执行语义模块与共享 trade-window/transition helper，`engine_metrics` 与 `allocation.segment` 改为共用同一套 entry/exit 规则，并修复 `signal_close` 入场仓位延后一根 K 线的问题 | `tests/test_execution_semantics.py` `tests/test_segment_contracts.py` `tests/test_topn_signal_segments.py` `tests/test_engine_metrics_summary_only.py` |
| 2026-04-02 | Phase 3 | completed | 研究搜索实现已从 `tools/` 迁入 `research/`，研究脚本改为包内显式导入，旧 `output/*search*` 路径已移除 | `tests/test_basic.py` `tests/test_check_topn_slice.py` `tests/test_research_search_modules.py` |
| 2026-04-02 | Phase 4 | completed | 批量回测、信号流水线、交易段、净值合并与主 runner 已完成显式结果传递；`run_portfolio_backtest_result()` 与 `merge_net_value_result_from_trading_dfs()` 已可仅通过显式结果链消费，`MemoryStore` 退回可选缓存 | `tests/test_explicit_pipeline_data_flow.py` `tests/test_run_modes.py` `tests/test_net_value_merge.py` `tests/test_signal_processor_topn.py` `tests/test_batch_session_cache.py` `tests/test_topn_signal_segments.py` `tests/test_topn_trade_segments_summary.py` `tests/test_assess_broker_mode.py` `tests/test_end_to_end_consistency.py` `tests/test_offline_smoke.py` |
| 2026-04-02 | Phase 5 | completed | 架构文档、索引、README 与验证说明已同步更新，文档已对齐“显式结果优先、MemoryStore 可选”新口径 | `tests/test_import_boundaries.py` `tests/test_offline_smoke.py` |
| 2026-04-02 | Phase 5+ | completed | 继续清理非主链残余 store 依赖：AI 回测执行器、Web 导出器与输出清理工具已改为 `store` 可选或优先消费显式 artifacts/run_result | `tests/test_backtest_executor_diagnostics.py` `tests/test_web_exporter.py` `tests/test_output_utils.py` `tests/test_application_diagnostics.py` `tests/test_run_modes.py` `tests/test_net_value_merge.py` `tests/test_explicit_pipeline_data_flow.py` `tests/test_import_boundaries.py` `tests/test_offline_smoke.py` |
| 2026-04-02 | Phase 6 | completed | allocator / signal / trade_extraction / topn evaluation / broker / netvalue 的领域结果已改为显式返回；`BatchBacktestResult` / `SignalSelectionResult` / `TradeSegmentsBuildResult` / `BrokerPortfolioResult` / `NetValueMergeResult` / `PortfolioArtifacts` / `PortfolioRunResult` 已构成单一结果链，领域层与上层服务不再依赖 `store.signals.*` / `store.portfolio.*` 交换运行结果 | `tests/test_trading_allocator_basic.py` `tests/test_window_end_next_open.py` `tests/test_allocator_empty_reentry_mode.py` `tests/test_allocator_group_cap.py` `tests/test_allocator_slot_assignment_mode.py` `tests/test_slot_cash_regressions.py` `tests/test_execution_policy_propagation.py` `tests/test_signal_processor_topn.py` `tests/test_topn_signal_segments.py` `tests/test_topn_trade_segments_summary.py` `tests/test_broker_edge_regressions.py` `tests/test_net_value_merge.py` `tests/test_run_modes.py` `tests/test_assess_broker_mode.py` `tests/test_explicit_pipeline_data_flow.py` `tests/test_end_to_end_consistency.py` `tests/test_offline_smoke_baseline.py` `tests/test_batch_session_cache.py` `tests/test_backtest_executor_diagnostics.py` `tests/test_application_diagnostics.py` `tests/test_web_exporter.py` `tests/test_no_signals.py` `tests/test_offline_smoke.py` |
| 2026-04-02 | Phase 7 | completed | 清理最后一批 store API 边界：主链 runner / signal / allocator / broker / netvalue / precheck 已全部改为显式 `signal_frames` / `price_frames` / result object 输入输出，`run_portfolio_backtest_result()` 与 `merge_net_value_result_from_trading_dfs()` 不再暴露 `store` 形参 | `tests/test_trading_allocator_basic.py` `tests/test_window_end_next_open.py` `tests/test_allocator_empty_reentry_mode.py` `tests/test_allocator_group_cap.py` `tests/test_allocator_slot_assignment_mode.py` `tests/test_slot_cash_regressions.py` `tests/test_execution_policy_propagation.py` `tests/test_signal_processor_topn.py` `tests/test_topn_signal_segments.py` `tests/test_topn_trade_segments_summary.py` `tests/test_broker_edge_regressions.py` `tests/test_broker_plan.py` `tests/test_broker_same_day_rebuy.py` `tests/test_broker_weighting_merge.py` `tests/test_net_value_merge.py` `tests/test_run_modes.py` `tests/test_assess_broker_mode.py` `tests/test_explicit_pipeline_data_flow.py` `tests/test_end_to_end_consistency.py` `tests/test_offline_smoke_baseline.py` `tests/test_batch_session_cache.py` `tests/test_backtest_executor_diagnostics.py` `tests/test_application_diagnostics.py` `tests/test_web_exporter.py` `tests/test_signal_precheck.py` `tests/test_require_next_bar.py` `tests/test_p0_regressions.py` `tests/test_e2e_smoke_single_mode.py` `tests/test_no_signals.py` `tests/test_offline_smoke.py` |
| 2026-04-02 | Phase 7+ | completed | 完成残余死接口扫尾：研究/工具脚本删除最后一批无效 `store` 传参，offline smoke 支撑层不再构造或返回未使用的 `store`，并清理 `PriceDataCache` 调用点里冗余的 `store=None/use_store=False` 样板 | `tests/test_research_search_modules.py` `tests/test_offline_smoke_baseline.py` `tests/test_offline_smoke.py` `tests/test_broker_plan.py` `tests/test_broker_edge_regressions.py` `tests/test_broker_same_day_rebuy.py` `tests/test_trading_allocator_basic.py` `tests/test_allocator_empty_reentry_mode.py` `tests/test_allocator_group_cap.py` `tests/test_allocator_slot_assignment_mode.py` `tests/test_signal_precheck.py` `tests/test_require_next_bar.py` `tests/test_topn_signal_segments.py` `tests/test_topn_trade_segments_summary.py` |
| 2026-04-02 | Final verification | completed | Phase 7 收口后二次全链回归通过；补入研究脚本导入检查后共 `138 passed`，`no_signals` / `offline_smoke` smoke 均通过 | `tests/test_trading_allocator_basic.py` `tests/test_window_end_next_open.py` `tests/test_allocator_empty_reentry_mode.py` `tests/test_allocator_group_cap.py` `tests/test_allocator_slot_assignment_mode.py` `tests/test_slot_cash_regressions.py` `tests/test_execution_policy_propagation.py` `tests/test_signal_processor_topn.py` `tests/test_topn_signal_segments.py` `tests/test_topn_trade_segments_summary.py` `tests/test_broker_edge_regressions.py` `tests/test_broker_plan.py` `tests/test_broker_same_day_rebuy.py` `tests/test_broker_weighting_merge.py` `tests/test_net_value_merge.py` `tests/test_run_modes.py` `tests/test_assess_broker_mode.py` `tests/test_explicit_pipeline_data_flow.py` `tests/test_end_to_end_consistency.py` `tests/test_offline_smoke_baseline.py` `tests/test_batch_session_cache.py` `tests/test_backtest_executor_diagnostics.py` `tests/test_application_diagnostics.py` `tests/test_web_exporter.py` `tests/test_signal_precheck.py` `tests/test_require_next_bar.py` `tests/test_p0_regressions.py` `tests/test_e2e_smoke_single_mode.py` `tests/test_research_search_modules.py` `tests/test_no_signals.py` `tests/test_offline_smoke.py` |
| 2026-04-02 | Phase 8 | completed | 运行时缓存边界已收窄：`MemoryStore/store` 命名已从主代码与测试中移除，`RuntimeCache` / `OutputSink` 成为唯一运行时缓存契约 | `tests/test_batch_session_cache.py` `tests/test_application_diagnostics.py` `tests/test_output_utils.py` `tests/test_backtest_diagnostics.py` `tests/test_assess_broker_mode.py` `tests/test_assess_weighting.py` `tests/test_trading_allocator_basic.py` `tests/test_broker_plan.py` `tests/test_topn_signal_segments.py` `tests/test_topn_trade_segments_summary.py` `tests/test_signal_processor_topn.py` `tests/test_no_signals.py` `tests/test_broker_edge_regressions.py` `tests/test_run_modes.py` `tests/test_execution_policy_propagation.py` `tests/test_allocator_group_cap.py` `tests/test_allocator_empty_reentry_mode.py` `tests/test_allocator_slot_assignment_mode.py` `tests/test_broker_weighting_merge.py` `tests/test_end_to_end_consistency.py` `tests/test_broker_same_day_rebuy.py` `tests/test_window_end_next_open.py` `tests/test_slot_cash_regressions.py` `tests/test_net_value_merge.py` `tests/test_basic.py` `tests/test_e2e_smoke_single_mode.py` |
| 2026-04-02 | Phase 8 / Step 1 | completed | `BacktestContext` / `RuntimeContext` / `PriceDataCache` / 输出清理主命名已切到 `RuntimeCache` / `OutputSink`；多策略工具与研究脚本也已切走 `core.global_store` | `tests/test_batch_session_cache.py` `tests/test_application_diagnostics.py` `tests/test_output_utils.py` `tests/test_backtest_diagnostics.py` `tests/test_assess_broker_mode.py` `tests/test_assess_weighting.py` |
| 2026-04-02 | Phase 8 / Step 2 | completed | 删除 `core/global_store.py` 并清空测试中的最后一批 store 注入样板；README/架构/校验/手册口径已切到 `RuntimeCache` | `tests/test_trading_allocator_basic.py` `tests/test_broker_plan.py` `tests/test_topn_signal_segments.py` `tests/test_topn_trade_segments_summary.py` `tests/test_signal_processor_topn.py` `tests/test_no_signals.py` `tests/test_broker_edge_regressions.py` `tests/test_run_modes.py` `tests/test_execution_policy_propagation.py` `tests/test_allocator_group_cap.py` `tests/test_allocator_empty_reentry_mode.py` `tests/test_allocator_slot_assignment_mode.py` `tests/test_broker_weighting_merge.py` `tests/test_end_to_end_consistency.py` `tests/test_broker_same_day_rebuy.py` `tests/test_window_end_next_open.py` `tests/test_slot_cash_regressions.py` `tests/test_net_value_merge.py` `tests/test_backtest_diagnostics.py` `tests/test_basic.py` `tests/test_e2e_smoke_single_mode.py` |
| 2026-04-02 | Phase 8 / Step 3 | completed | 清理最后一批残留 `store` 局部变量与 helper 命名；代码侧 `store` 口径已全部收口到 `runtime_cache` / 显式结果对象 | `tests/test_assess_broker_mode.py` `tests/test_application_assess_summary.py` `tests/test_broker_plan.py` `tests/test_signal_precheck.py` `tests/test_topn_signal_segments.py` `tests/test_trading_allocator_basic.py` |
| 2026-04-02 | Phase 8 / Step 4 | completed | 最终回归补出默认内置策略 `strategies.builtin.breakout_20`，消除配置默认值与文档指向悬空模块的问题 | `tests/test_run_modes.py` `tests/test_web_session_exports.py` `web/tests/test_library_regressions.py` `tests/test_run_metadata_git.py` `tests/test_basic.py` |
| 2026-04-02 | Phase 8 / Step 5 | completed | 现行文档与历史架构文档中的旧 `MemoryStore/store` 口径已统一清理，除本执行记录外均切到 `RuntimeCache` / 显式结果对象表述 | `tests/test_import_boundaries.py` |
| 2026-04-02 | Phase 8 / Step 6 | completed | 新增 import/API 守卫测试，冻结 `RuntimeCache` 新边界并禁止 `MemoryStore/store` 命名回流代码树 | `tests/test_import_boundaries.py` `tests/test_runtime_cache_boundaries.py` |
| 2026-04-02 | Phase 8 / Final verification | completed | 文档清理与边界守卫补齐后的全链回归通过，共 `175 passed`，`no_signals` / `offline_smoke` smoke 通过 | `tests/test_basic.py` `tests/test_batch_session_cache.py` `tests/test_application_diagnostics.py` `tests/test_output_utils.py` `tests/test_backtest_diagnostics.py` `tests/test_assess_broker_mode.py` `tests/test_assess_weighting.py` `tests/test_trading_allocator_basic.py` `tests/test_window_end_next_open.py` `tests/test_allocator_empty_reentry_mode.py` `tests/test_allocator_group_cap.py` `tests/test_allocator_slot_assignment_mode.py` `tests/test_slot_cash_regressions.py` `tests/test_execution_policy_propagation.py` `tests/test_signal_processor_topn.py` `tests/test_topn_signal_segments.py` `tests/test_topn_trade_segments_summary.py` `tests/test_broker_edge_regressions.py` `tests/test_broker_plan.py` `tests/test_broker_same_day_rebuy.py` `tests/test_broker_weighting_merge.py` `tests/test_net_value_merge.py` `tests/test_run_modes.py` `tests/test_explicit_pipeline_data_flow.py` `tests/test_end_to_end_consistency.py` `tests/test_offline_smoke_baseline.py` `tests/test_backtest_executor_diagnostics.py` `tests/test_web_exporter.py` `tests/test_signal_precheck.py` `tests/test_require_next_bar.py` `tests/test_p0_regressions.py` `tests/test_e2e_smoke_single_mode.py` `tests/test_research_search_modules.py` `tests/test_application_assess_summary.py` `tests/test_web_session_exports.py` `tests/test_run_metadata_git.py` `tests/test_import_boundaries.py` `tests/test_runtime_cache_boundaries.py` `web/tests/test_library_regressions.py` `tests/test_no_signals.py` `tests/test_offline_smoke.py` |
