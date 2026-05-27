# 当前项目架构（2026-04-04）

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
  -> research/               # 研究策略、参数搜索、实验辅助模块
  -> web/                    # 策略库浏览器与回测 Web 服务
  -> ai/                     # AI 策略生成框架
  -> tools/                  # 辅助脚本（性能、批测、核验）
```

## 2. 显式运行时契约

- `main.py:main()` 通过私有 lazy loader 在调用时解析 `app.run_application()`；纯 `import main` 不会提前装载 app/config/backtest 链，脚本执行时通过 `raise SystemExit(main())` 把 CLI 返回码交回进程。
- `app/__init__.py:run_application()` 只负责 CLI 入口，并通过私有 lazy loader 在调用时解析 `get_config()`、`app/backtest_session_service.py:run_backtest_session()` 与 session metadata read helper；纯 `import app` 不会提前拉起 config/session 链，且当前会把 outcome 映射成稳定退出码：`0=completed`、`2=config_validation...`、`3=load_strategy...`、`4=other soft failure`。
- `app/backtest_session_service.py` 负责单次回测会话编排：
  - `app/runtime_bootstrap_service.py`：运行上下文、配置校验、策略加载
  - `backtest/portfolio_runner.py:run_portfolio_backtest_result()`：主回测执行
  - `app/diagnostics_service.py` + `app/diagnostics/`：回测诊断 orchestration、单次诊断、多起始点复跑与 snapshot/写盘 helper
  - `app/run_summary_service.py` + `app/run_summary_support.py`：`curve/assess/single` 摘要输出与纯计算 helper
  - `app/session_metadata.py` + `core/run_metadata.py`：运行元数据构建与状态写入
- `app/backtest_session_service.py` 现同时提供 `run_backtest_session()` 与 `run_backtest_session_with_overrides()`；AI/Web 已直接依赖真实 session service，不再经过额外 facade
- `app/backtest_session_service.py` 继续作为唯一 session orchestrator；本轮继续把 strategy contract 绑定、running metadata callback 与 completed outcome 的局部重复逻辑收口到私有 helper，避免为了“更碎”而引入新的 service/facade 层
- `app/session_metadata.py` 现集中维护 session run metadata 的 `running/failed/completed` 三种状态；`RuntimeBootstrapService` 与 `backtest_session_service.py` 不再各自拼装失败态/完成态 metadata，Web/AI/strategy validation 也统一通过 `read_session_meta_status()` / `read_session_meta_reason()` 读取失败态元数据
- `app/runtime_bootstrap_service.py` 继续保持前置 bootstrap 入口；config failure / strategy load failure 的 metadata 回填与 warn summary 已收口到私有 helper，run-start banner / universe prefixes 摘要也已下沉到纯 helper，非 quiet 输出统一走 `ctx.raw_print`，但没有新增新的 app 分层
- `app/diagnostics_service.py` 已瘦身为薄 orchestration service；单次诊断、多起始点复跑、snapshot 与写盘职责已拆到 `app/diagnostics/` 子包，并统一通过 `PortfolioRunResult.net_value_df_or_none()` / `artifacts_or_none()` 读取显式结果；其中 `app/diagnostics/multi_start.py` 继续集中维护多起始点 rerun cfg 与 diagnostics kwargs
- `app/run_summary_service.py` 现只负责编排输出；assess 聚合与 curve 模式结果 payload/摘要行拼装已集中到 `app/run_summary_support.py`，curve 摘要读侧统一通过 `PortfolioRunResult.has_curve_summary_metrics()` 判定是否具备可输出的净值摘要
- `app/strategy_validation_service.py` 现保持薄 orchestration 入口；协议 dataclass/loader、case 执行、gate verdict 与报告写盘已拆到 `app/strategy_validation/` 子包
- `config/sections.py` 保留稳定 re-export 边界，内部已拆成 `config/sections_runtime.py`、`config/sections_integrations.py`、`config/sections_trading.py`，共享 section loader helper 集中在 `config/loader_utils.py`；`OFFSET_DAYS/LOOKBACK_DAYS`、`TUSHARE_TOKEN/TS_TOKEN` 与 CSV 拆分这类轻量解析也统一由 helper 处理
- `config/sections_runtime.py` 现也继续向 shared text/path helper 收口；`build_paths()` / `build_backtest()` / `build_run()` / `build_performance()` / `build_strategy()` 常用 env/default 读取不再散落在 section loader 内部
- `config/sections_integrations.py` 也已在 `build_mysql()` / `build_tushare()` / `build_ai()` / `build_diagnostics()` / `build_factors()` 内统一 section 级 helper；provider 默认值、custom env alias 与数值 clamp 语义保持原状
- `config/sections_trading.py` 也已在文件内收口 section 级 pick helper；`transaction_cost` / `portfolio` / `trade_constraints` loader 的重复 `pick_*` 样板进一步减少
- `config/apply_config_overrides()` 提供显式 dataclass 覆盖入口；path/tuple/grouping 覆盖解析已下沉到私有 helper，同一 section 内的覆盖会按 dataclass 字段顺序应用，避免 `paths.data_root` 与 `paths.signal_data` 这类相关路径覆盖继续解析到旧 base path；Web 批跑与策略库仍不通过环境变量拼装运行配置。
- `config/app_config.py` 现也通过私有 root/path/spec helper 组织 `load_config()`；`config.ini` / `config.local.ini` 候选路径顺序、`tushare <- backtest` 依赖传递与 `load_config.<section>` 错误包装由 `tests/test_app_config.py` 冻结。
- `config/models.py` 现补了显式 `__all__`；`config/__init__.py` 直接复用 model export 集合维持包级 dataclass re-export 边界，相关稳定性由 `tests/test_config_package_exports.py` 冻结。
- `config/parsing.py` 现也把 int/float 共用解析与 blank path 处理下沉到私有 helper；parse/pick/path 基础行为由 `tests/test_config_helper_utils.py` 冻结。
- `config/loader_utils.py` 现也把数值 bounds clamp 收口到私有 helper；测试与业务调用方优先依赖公开 `config` 包导出，而不是继续把 dataclass 名字从 `config.app_config` 当成稳定边界。
- 测试分层继续采用 marker 渐进收口：`pytest.ini` 提供 `unit/integration/e2e/slow` 入口，关键样例模块的 primary marker 由 `tests/test_pytest_marker_contracts.py` 文本守卫冻结。
- 当前 marker 样例已覆盖 tool entrypoint、import/runtime boundary、app diagnostics、AI executor、web execution/export，以及 core state machine、engine fastpath、engine copy-on-write signal path、signal precheck/payload extra columns/no-signals、segment contracts/order、trade return consistency、trading allocator、net value merge/positions next-open/close-jit、broker allocator/cost/plan/weighting/same-day rebuy/edge regressions、signal TopN pipeline、TopN signal segments、TopN trade segment summary 等核心回归边界，目录结构本身保持不动。
- `strategies/strategy_loader.py` 只接受 `class Strategy(BaseStrategy)`；模板风格文件通过 `strategies.factory.create_strategy_class(...)` 暴露统一类契约。
- 策略契约解析由 `app/runtime_bootstrap_service.py` 显式调用：
  - `get_strategy_spec(module=strategy)`
  - `get_strategy_risk_config(module=strategy)`
- `backtest/context.py` 的 `BacktestContext` 显式携带：
  - `cfg`
  - `spec`
  - `execution_policy`
  - `risk_cfg`
  - `runtime_cache`
  - `strategy`（`core/strategy_protocol.py:StrategyLike`）
- `backtest/context.py:create_backtest_context()` 在未提供 `runtime_cache` 时会自动创建一个最小 `RuntimeCache` 作为可选缓存容器；公开 runner 不再暴露旧缓存形参。
- `backtest/results.py` 统一定义：
  - `PortfolioRunResult`：最终返回对象，携带 `data`、摘要指标、`PortfolioArtifacts` 与 `stage_timings_sec`，并通过 `merged_df_or_none()` / `net_value_df_or_none()` / `require_net_value_df()` / `has_curve_summary_metrics()` / `artifacts_or_none()` / `summary_df_or_none()` / `topn_df_or_none()` / `portfolio_orders_df_or_none()` / `require_artifacts()` 等入口暴露稳定只读访问面
  - `SignalArtifacts`：信号阶段稳定产物（`backtest_summary_df` / `input_report_df` / `topn_df` / `candidate_df` / `daily_summary_df`）
  - `PortfolioStageResult`：组合阶段统一结果
  - `PortfolioArtifacts`：只组合 `merged_df`、`signals`、`topn_segments`、`stage` 四类稳定产物；派生访问统一通过 `*_or_none()` / `*_or_empty()` 方法完成，不再平铺宽字段，常见读侧字段（如 `signal_input_report_df` / `topn_df` / `candidate_df` / `portfolio_orders_df` / `portfolio_fills_df`）以及净值曲线读取都统一走访问器
  - `SignalPipelineResult`：信号阶段统一结果
  - `BatchBacktestResult` / `SignalSelectionResult` / `AllocationBuildResult` / `TradeSegmentsBuildResult`：批量回测、TopN 合并、滚动分配、交易段提取的显式阶段结果
  - 主链统一通过显式工厂构造结果对象：`SignalPipelineResult.with_topn()/without_topn()`、`PortfolioStageResult.from_*()`、`PortfolioArtifacts.from_*()`、`PortfolioRunResult.from_data()`
  - 这些 result object 只通过命名字段暴露数据，不再提供 list/dict 兼容容器行为
- `core/strategy_runtime.py` 负责 worker 侧策略解析与缓存，只保留"按模块名加载"的运行时缓存；实际策略加载通过动态调用 `strategies.strategy_loader.load_strategy()` 完成，避免 `core` 对 `strategies` 的静态依赖。
- `research/common/strategy_proxy.py` 仅在研究路径/pyc 装配场景下提供内部桥接，不再影响主运行时 loader。
- `core/runtime_cache.py` 现提供轻量运行时缓存契约：
  - `RuntimeCache.prices.stock_data_dict`
  - `RuntimeCache.prices.trade_data_dict`
  - `OutputSink.clear()`
- `core/shared_price_cache.py` 提供跨进程/共享内存价格帧缓存；该能力现归属主代码域，`tools/`、`tests/` 与 `research/` 统一从 `core` 引用
- `RuntimeCache` 现在只承担运行时价格缓存与输出清理职责，而不是主执行链结果交换内核；主链结果优先由上述 result dataclass 逐层显式传递。
- `core/runtime_reset.py` 是应用层与 worker 切换路径的显式运行时重置入口；通过 `core/reset_registry.py` 分发已注册 reset 回调，统一清理行情/板块/状态机/策略加载缓存，并可调用策略本地 `reset_runtime_state()`。
- `core/reset_registry.py` 退回兼容/测试用途；底层模块仍可注册回调，但主执行链不再依赖 `reset_all()` 发现式清理，且按名字执行未知 callback 时会直接报出当前可用 callback 名单；单个 callback 名也可直接按字符串安全传入，降低 fallback 面排障成本。
- `ai/auth_system.py` 的旧明文密码迁移兼容现只处理合法用户 dict 记录；损坏条目会被跳过而不是在启动时打断迁移，格式损坏的 `pbkdf2_sha256$...` 也不会回退成明文比较，坏 `created_at` 与损坏用户记录上的 VIP 升降级也不会再打断认证流程。
- `core/runtime_flags.py` 用 contextvars 承载 `quiet/tag_log_path`，替代运行期对 `RUN_QUIET/TAG_LOG_PATH` 的显式写入。
- `core/runtime_layout.py` 统一承接运行期目录布局；`get_research_runs_root()` 是 research 子系统产物根目录的唯一约定入口。
- `core/trade_state_machine.py` 是唯一的交易状态机实现。
- `core/schema.py` 现只保留轻量 schema attrs、sort helper 与 `SignalSchema` 契约，不再承担 pandas-heavy 规范化逻辑。
- `core/dataframe_schema.py` 集中承接 `normalize_signal_frame()` / `normalize_price_frame()` / `normalize_trade_output()` 等 DataFrame 规范化入口。
- `core.validation.py` 默认保持轻量：仅在 `pydantic_validate=1` 时按需导入 `pydantic` 与 `core.models`，避免普通运行为校验链支付启动成本。
- `backtest/execution_semantics.py` 是执行语义 helper 单点：统一解析 `direction` / `buy_trade` / `sell_trade`，并向 `engine_metrics.py`、summary fastpath 等消费侧输出一致的 entry/exit flags。
- `backtest/market_rank.py` 是全市场横截面排名预计算层：批量信号链先按股票池生成日级特征面板，再在单票 `trade_function` 前把排名、分位数和参与数量注入价格帧，TopN 阶段只消费已存在的排序列。
- `backtest/artifact_outputs.py` 是 run artifact 写盘总入口：signal / evaluation / allocator / broker / netvalue 低层函数只做阶段计算并返回结构化结果；其中 `backtest/stage_outputs.py` 专门负责组合 stage 文件落盘。
- `backtest/allocation`、`backtest/netvalue`、`backtest/evaluation` 包级 `__init__` 已切为懒导出，避免纯包导入时提前装载重子模块。
- `backtest/allocation/allocator.py` 在不改热路径语义的前提下，已进一步把交易段结束位置判定、已分配 segment 写回、group-cap 递延候选选择、group-cap 配置解析、初始槽位行构造、日级 slot 准备、日级 signal queue、slot schedule priming、slot 开仓判定、slot/day 收尾、price meta 构造与约束/分散摘要日志收口到私有 helper；主日循环继续保持 `check_meta()` / `check_group()` fast path 与局部变量绑定，不引入新的约束层级。
- `backtest/signal/processor.py` 现把策略解析与 `core.market_timing` 装载延后到 index/board filter 真正需要时；普通 TopN 路径，以及已提供 `time_ok` / `board_time_ok` 的历史信号结果，不再无条件触发策略解析；预计算 timing 标记也会做显式真假值归一化，并区分“所有板块数据都失败”与“板块过滤成功但结果全 False”。
- `core/market_timing.py` 与 `backtest/signal/board_cache.py` 也已对策略返回的 timing 标记做显式真假值归一化；`"0"` / `"false"` 这类历史字符串值不会再在底层缓存/对齐阶段被误判成真值。
- `core/timing_flags.py` 现作为共享 timing 标记归一化 helper，统一 `signal/processor.py`、`core/market_timing.py` 与 `backtest/signal/board_cache.py` 的真假值解析逻辑，同时保留原有 `ValueError` / `DataValidationError` 边界。
- `core/market_timing.py` 现还会在 timing frame 入缓存前一次性完成列校验、日期归一化、稳定排序、真假值归一化与重复日期去重；底层 cache 不再保留未规范化的原始 timing 载荷。
- `backtest/portfolio_runner.py` 已进一步切到模式级延迟导入：纯模块导入不再提前拉起 broker / assess / single / plot / artifact writer 重依赖。
- `backtest/portfolio_runner.py` 继续保持单文件 orchestration；内部通过私有 `_StageInputs`、`_build_assess_stock_scope()`、signal empty/topn empty 返回 helper、pipeline-only mode result helper、assess TopN 评估兜底 helper、curve plot helper、`_run_mode_result()`、`_build_mode_result()`、`_log_curve_result_summary()` 与 `_finalize_result()` 收口 mode 分支中的局部重复，但没有新增新的 public facade，也没有触碰热路径计算逻辑。
- `web/execution.py` 现作为 Web 层共享执行 helper，统一串联 `run_backtest_session_with_overrides()`、artifacts 边界校验、导出触发与 `completed/no_signal/config_failed/failed` 状态判定，且读侧统一通过 `PortfolioRunResult.net_value_df_or_none()` / `require_artifacts()` 与 `app/session_metadata.py` 的 metadata read helper 解析结果，避免 `web/backtest_runner.py` 与 `web/library.py` 再维护双份 orchestration。
- `web/run_result_payloads.py` 现统一承接 Web 批跑/策略库后台结果 payload 骨架与 duration 回填；`web/backtest_runner.py` 与 `web/library.py` 不再分别维护相同的 failed/no-signal 结果字典形状。
- `web/progress_state.py` 现统一承接 Web 批跑/策略库后台 progress-state 骨架、运行中快照与完成态 elapsed 计算；`web/backtest_runner.py` 与 `web/library.py` 不再分别维护相同的 progress 逻辑。
- `ai/web_jobs.py` 继续保持后台任务执行单点；回测任务与 VIP 任务的 `running/error/done` 状态切换、progress payload 与错误收尾已收口到私有 helper，没有新增额外 service/facade。
- `ai/web_server.py` 已删除旧生成桥接 `_run_generation*`、`_build_qwen_client()` 与模块级 `current_job/job_results/job_error` 平行状态；legacy `/api/status` payload 构造现已本地收口到 `ai/web_routes_jobs.py`，并与 `/api/jobs/<id>/results` 复用共享 job lookup / result payload cache helper；作业态与登录限流态也已收口到模块私有 state object，相关文件列表输出统一按大小写无关顺序返回，server 入口继续只保留路由装配与 runtime wiring，不再维护第二套生成任务全局状态。
- `web/__main__.py` 也改为通过私有 lazy loader 在执行 `python -m web` 时再解析 `web.server.main()`，避免纯导入模块时提前装载 Flask 服务链。
- `tests/test_runtime_cache_boundaries.py` 现对 consumer 层增加文本守卫：`app/`、`ai/`、`web/`、`tools/`、`tests_support/`、`research/` 不得再直接读取裸 `result.data` / `result.artifacts`，以防回退到显式结果访问器之前的读侧模式。
- `tests/test_documentation_contracts.py` 现冻结 `docs/README.md`、`docs/architecture/README.md` 与当前生效计划中的固定快速回归入口说明；`tools/run_curated_regression.py` 已作为固定快速回归入口的单点 source of truth，避免文档索引与推荐回归入口继续漂移。
- `tools/perf_smoke.py` 在存在结构化 profile payload 时，现优先使用 `profile.elapsed_sec` 作为 baseline 比较口径；默认会先跑 1 次 warmup 再记录测量值，外层 subprocess 总耗时继续记录但不再直接决定是否判定性能回退，从而进一步降低 Windows 冷启动/文件缓存抖动影响，并支持 `PERF_SMOKE_TMP_ROOT` / `PERF_SMOKE_OUTPUT_ROOT` 覆盖 perf 临时目录与结果输出目录。
- `tools/profile_backtest.py` 现会在 offline smoke 结构化计时前预热 runner/import 栈，尽量让 `profile.elapsed_sec` 聚焦真实回测路径，而不是一次性模块导入成本。

## 3. 主入口链路

```
main.py
-> app.run_application()
-> app.backtest_session_service.run_backtest_session()
-> RuntimeBootstrapService.build_runtime() / load_strategy_or_fail()
-> get_strategy_spec(module=strategy) / get_strategy_risk_config(module=strategy)
-> backtest.portfolio_runner.run_portfolio_backtest_result()
-> PortfolioBacktestRunner.run()
-> run_mode 分支（curve | assess | single）
```

说明：`PortfolioBacktestRunner` 负责业务阶段调度、artifact 写盘与运行期观测，并把最终产物封装进 `PortfolioRunResult.artifacts`；控制台摘要、诊断、元数据更新与 web 导出由 `app/` 服务层统一负责，CLI 仅通过 `app.run_application()` 进入会话层，且纯 `import app` 不会再提前拉起 config/session 重依赖。当前 V1 CLI 会基于 session metadata 返回稳定退出码；V2 CLI 仍保持在 `projects/engine_v2/` 单独孵化。`FAST_PIPELINE=1` 下，runner 不再写 `strategy_spec.json`，也不会触发 artifact writer。

## 4. 三种运行模式

### 4.1 `curve`（组合净值模式）

```
PortfolioBacktestRunner._run_curve_mode()
-> SignalPipelineRunner.run()
   -> backtest_all_stocks()
   -> run_signal_pipeline()
   -> build_all_trade_segments()   # 可选，由 run.build_topn_trade_segments_report 控制
   -> normalize_trade_days_index() # runner 内统一规范化 trade_days
-> PortfolioStageRunner.run()
   -> build_trade_segments() + merge_net_value_result_from_trading_dfs()   # legacy/slot/slot_broker
   -> 或 run_broker_portfolio()                                            # broker
-> plot_net_value()（可选）
```

返回：净值 DataFrame（包含 `trade_date`, `sum_net_value`）。

### 4.2 `assess`（平均每笔收益评估）

```
PortfolioBacktestRunner._run_assess_mode_result()
-> SignalPipelineRunner.run(compute_metrics_override=False)
-> PortfolioStageRunner.run()
-> build_assess_summary() / attach_topn_trade_segments_summary()
```

返回：评估汇总 DataFrame（含加权/未加权平均每笔收益率）。

### 4.3 `single`（单票模式，`signal` 别名）

```
PortfolioBacktestRunner.run()
-> backtest.single_runner.run_single_stock()
-> backtest.engine_one_stock.backtest_one_stock(return_payload=True)
-> 组装净值输出 + 画图（可选）
```

返回：单票净值 DataFrame（`trade_date`, `sum_net_value`）。
图形：净值曲线 + 买卖点信号图（可用时）。

## 5. 性能优先的热路径

```
engine_batch.backtest_all_stocks()
-> engine_one_stock.backtest_one_stock()
   -> strategy.trade_function(df)
   -> core.trade_state_machine.apply_trade_state_machine()
-> signal.processor.run_signal_pipeline()
-> allocation/allocator.py 或 broker/runner.py
-> netvalue/merge.py
```

设计要点：

- 行情读取、交易日历、股票池辅助函数均改为显式接收 `cfg`，避免热路径隐式全局查找。
- 状态机、DataFrame 规范化与择时辅助已下沉到 `core.trade_state_machine` / `core.dataframe_schema` / `core.market_timing`，减少跨层隐式依赖。
- `FAST_PIPELINE=1` 下主链结果已不再镜像写回运行时缓存；批量回测、信号流水线、TopN 交易段、broker/netvalue 结果统一通过 `BatchBacktestResult` / `SignalSelectionResult` / `TradeSegmentsBuildResult` / `NetValueMergeResult` / `PortfolioArtifacts` 显式传递；运行时缓存仅保留价格帧与输出清理职责。
- `SignalPipelineResult`、`SignalArtifacts`、`PortfolioStageResult`、`PortfolioArtifacts`、`PortfolioRunResult` 已集中到 `backtest/results.py`；`build_portfolio_artifacts()` / `build_portfolio_run_result()` 等宽松 builder 已删除。
- diagnostics / summary / exporter / Web cache 现统一通过 `PortfolioRunResult.summary_df_or_none()`、`PortfolioRunResult.net_value_df_or_none()` / `require_net_value_df()` / `has_curve_summary_metrics()`、`PortfolioRunResult.require_artifacts()` 与 `PortfolioArtifacts.*_or_none()` 访问派生结果，消费侧不再重复维护字段回退逻辑。
- 主回测公开 runner 已收口为 `run_portfolio_backtest_result()`；净值合并公开入口已收口为 `merge_net_value_result_from_trading_dfs()`；旧裸 DataFrame facade 已删除。
- signal / evaluation / 组合阶段低层 API 已进一步收口为纯计算：`run_backtest_all_stocks()`、`run_signal_pipeline()`、`build_all_trade_segments()`、`evaluate_topn_signal_trade_segments()`、`build_trade_segments()`、`run_broker_portfolio()`、`merge_net_value_result_from_trading_dfs()` 不再直接写 CSV；统一由 `backtest/artifact_outputs.py` 编排落盘，其中 stage 文件由 `backtest/stage_outputs.py` 写出。
- `profile_timing=1` 的阶段耗时除了日志外，也会挂到 `PortfolioRunResult.stage_timings_sec` 并写入 run metadata；`tools/profile_backtest.py` 与 `tools/perf_smoke.py` 现提供结构化 profiling / baseline 入口，且 profile 入口会显式打开阶段计时。
- `core/returns_calculator.py`、`core/trade_state_machine.py` 与 `backtest/netvalue/positions.py` 的 numba 路径已改为按需懒加载；当 `NET_VALUE_JIT=0` / `STATE_MACHINE_JIT=0` 时，普通回测不会再为未启用的 JIT 支付 numba 启动成本。
- `core.validation.py` 现只在真正执行 `maybe_validate_*()` 且校验开关开启时才会解析 `pydantic` / `core.models`；默认关闭校验时，`import core.schema` 保持轻量，`import core.dataframe_schema` 也不会拉起 Pydantic 模型链。
- `backtest/engine_one_stock.py`、`backtest/engine_batch.py`、`backtest/engine_metrics.py` 已进一步收口为 orchestration；单票 data/signal helper、batch worker/support helper、metrics trade/stats/fastpath helper 已拆到独立模块。
- `portfolio_runner.py` 的模块级 import 现已收缩到 `context/results/trade_calendar` 轻依赖；性能敏感的 mode-specific 依赖通过私有 lazy resolver 延迟解析，不再暴露 public thin wrapper patch 点。
- `backtest/__init__.py` 已不再 re-export `backtest_all_stocks()` / `backtest_one_stock()` / `backtest_results()` 等名字；调用方统一直连真实子模块。

## 6. backtest 目录职责

- `portfolio_runner.py`: 组合模式编排入口（curve/assess/single 分发）。
- `artifact_outputs.py`: run artifact 写盘总入口。
- `stage_outputs.py`: 组合 stage 文件写盘单点；ledger engine 的 `portfolio_orders.csv` / `portfolio_fills.csv` 也在这里统一合并 attrs 中的 risk orders/fills 后落盘。
- `context.py`: 回测显式上下文（cfg/spec/execution_policy/risk_cfg/runtime_cache/strategy/logger/run_id）。
- `results.py`: 结构化回测结果、组合阶段结果与运行产物对象（`BatchBacktestResult` / `SignalSelectionResult` / `SignalArtifacts` / `SignalPipelineResult` / `TradeSegmentsBuildResult` / `PortfolioRunResult` / `PortfolioStageResult` / `PortfolioArtifacts`）。
- `single_runner.py`: single 模式执行与绘图。
- `topn_trade_segments.py`: TopN 交易段报告编排。
- `trade_calendar.py`: 交易日归一化（`normalize_trade_days_index()`）。
- `constraints.py`: 回测约束条件；`HardRuleConstraint.check()` 现作为非热路径兼容包装，安全委托给 `check_meta()` / `is_tradable()`，且 `meta` / `idx` 必须成对提供；allocator 热路径仍直接使用 `check_meta()`。
- `costs.py`: 交易成本模型。
- `metrics.py`: 基础回测指标。
- `risk_control.py`: 净值/回撤控仓风控。

### engine 子模块

- `engine_one_stock.py`: 单票回测 orchestration 入口。
- `engine_one_stock_data.py`: 单票回测窗口、价格读取、交易日历/预热检查与 signal/price 输出写盘。
- `engine_one_stock_signals.py`: trade_function 输出规整、signal payload 构建与状态机执行。
- `engine_batch.py`: 批量回测 orchestration 入口。
- `engine_batch_worker.py`: batch worker shared cache、worker runtime preload、worker 执行包装。
- `engine_batch_support.py`: universe 构建、industry map 与 backend resolve helper。
- `market_rank.py`: 全市场横截面特征预计算与日级排名注入。
- `engine_metrics.py`: 指标 orchestration 入口；执行语义解析统一委托给 `execution_semantics.py`。
- `engine_metrics_trade_ops.py`: trade 明细、daily equity 与 exec-flag summary helper。
- `engine_metrics_stats.py`: benchmark/statistics/helper summary builder。
- `engine_metrics_fastpath.py`: summary-only fastpath。
- `execution_semantics.py`: `trade_state_machine.py` 与指标/交易明细消费侧之间的统一 helper 层，负责 trade-flag 解析与 entry/exit window 推导。

### signal 子包

- `signal/processor.py`: 信号汇总、TopN 排序、板块过滤、可成交预检；主入口为 `run_signal_pipeline()`，策略解析与 `core.market_timing` 装载会延后到 index/board filter 真正需要时。
- `signal/inputs.py`: 信号输入读取与交易日辅助。
- `signal/precheck.py`: TopN 买入可成交预检。
- `signal/board_cache.py`: 板块择时缓存。
- `allocation/__init__.py` / `netvalue/__init__.py` / `evaluation/__init__.py`: 包级惰性导出，仅在访问公开符号时解析真实子模块。

### allocation 子包

- `allocation/allocator.py`: TopN 滚动持仓分配（legacy/slot/slot_broker）；group-cap strict/relax 候选选择继续保留在单文件热路径内，但已通过私有 helper 收口递延回补分支。
- `slot_broker.py`: `slot_broker` 账单聚合 helper；把槽位级 cash execution fills 聚合为组合级 `orders/fills`，并补 synthetic risk fills / risk orders。
- `allocation/segment.py`: 单交易段提取细节。
- `allocation/candidates.py`: TopN 候补信号加载。
- `allocation/trade_extraction.py`: 从信号提取交易段（供 signal 侧产物）。
- `allocation/reentry_policy.py`: 再入策略规则。
- `portfolio_signals.py`: allocator/broker 共用的组合信号预处理（排序、候补合并、末日过滤）。

### broker 子包

- `broker/engine.py`: Broker 核心引擎。
- `broker/plan.py`: 交易计划与数据加载。
- `broker/result.py`: Broker 组合执行结构化结果。
- `broker/runner.py`: 主执行循环。
- `broker/order.py`: 订单模型。
- `broker/portfolio_allocator.py`: Broker 组合分配。

### netvalue 子包

- `netvalue/positions.py`: 持仓收益计算。
- `netvalue/merge.py`: 净值合并；公开入口已收口为 `merge_net_value_result_from_trading_dfs()`。
- `netvalue/result.py`: 净值合并结构化结果。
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
- `runtime_cache.py`: 运行时价格缓存与输出清理契约。
- `execution_policy.py`: 买卖执行时机策略解析。
- `runtime_reset.py`: 主运行时显式 reset 入口，负责组合已知 cache reset 与策略本地 reset hook。
- `reset_registry.py`: 全局 reset 回调注册与执行（兼容/测试 fallback）。
- `run_metadata.py`: 运行元数据构建与写入。
- `config_validator.py`: 配置校验规则。
- `schema.py`: 轻量 schema attrs、sort helper 与 `SignalSchema` 契约。
- `dataframe_schema.py`: DataFrame 规范化重逻辑（`normalize_signal_frame()` / `normalize_price_frame()` / `normalize_trade_output()`）。
- `models.py`: Pydantic 数据模型定义。
- `normalizers.py`: 数据归一化工具。
- `price_cache.py`: 行情缓存。
- `market_rules.py`: 市场规则（涨停幅度等）。
- `constants.py`: 全局常量。
- `exceptions.py`: 异常类定义。
- `invariants.py`: 不变式检查。
- `validation.py`: Pydantic 校验开关与抽样。
- `returns_calculator.py`: 收益率计算。
- `output_utils.py`: 输出文件清理。
- `logging.py`: 日志工具与运行期日志入口。
- `dataframe_utils.py`: DataFrame 结构辅助工具。
- `market_timing.py`: 指数/市场择时辅助。

## 8. 其他模块

### research/（研究与实验脚本）

- 研究策略模块、参数搜索、批量扫描脚本与研究专用 helper；以子系统方式独立于 `app/ai/web/tools/tests`。
- `python -m research list|run <entry>`：research 顶层统一 CLI 入口；CLI 只暴露真正定义 `main()` 的顶层入口模块。
- `research/requirements.txt`：research 子系统单独依赖入口。
- `research/` 不再承载生产侧共享运行时 helper；研究批量回测所需共享行情缓存统一复用 `core/shared_price_cache.py`。
- `research/strategies/`：研究策略定义的唯一真实目录；顶层策略 wrapper 已删除。
- `research/searches/slot_search_*`：slot-search 真实实现目录；顶层 `research/slot_search_*` 包壳已删除。
- `research/common/strategy_proxy.py`：按模块或路径动态装配研究策略代理，并在研究域内部把路径/pyc 来源统一暴露为 `Strategy` 类。
- `research/common/style_common.py`：研究策略共用的 DataFrame 预处理与指数择时辅助。
- `research/common/board_leader_common.py`：板块龙头策略共用的指标、择时与 guardrails 编排。
- `research/_runs/`：研究产物默认输出根；所有研究输出根路径统一通过 `core.runtime_layout.get_research_runs_root()` 解析。
- 目录边界守卫：`research/` 代码禁止静态 import `app`、`ai`、`web`、`tools`、`tests`、`tests_support`；研究域只允许依赖底层稳定契约。

### web/（策略库浏览器）

- `server.py`: Flask 服务入口。
- `library.py`: 策略库管理（扫描、注册、展示）。
- `data_reader.py`: 策略数据读取（信号、净值、元数据）；`run_meta` 的 stem fallback 现按稳定排序扫描并选择最新 `run_id`，历史模块名兼容读取不再依赖文件枚举顺序。
- `execution.py`: Web 共享执行 helper；统一批跑/策略库单次执行的会话调用、artifacts 校验、导出触发与状态判定。
- `backtest_runner.py`: Web 端批跑执行；聚焦批跑状态机与结果字段映射，单次执行改为委托 `web/execution.py`，结果 payload 骨架复用 `web/run_result_payloads.py`。
- `progress_state.py`: Web 后台批跑/策略库共享 progress-state helper；统一空对象、运行中快照与完成态 elapsed 计算。
- `exporter.py`: 数据导出与共享 payload builder；只接受显式 `PortfolioArtifacts`，或携带 `artifacts` 的 `PortfolioRunResult`；`require_explicit_artifacts()` 是 Web 侧统一 artifacts 边界校验 helper。`trades.json` 现同时承载 `execution_records/execution_meta` 与 `order_records/order_meta`，订单流水导出会把 `portfolio_orders_df.attrs["risk_orders_df"]` 一并合并，并在 `order_meta.risk_count` 中暴露风控订单数，便于详情页在成交记录与订单流水之间切换。
- `library.py`: 策略库管理（扫描、注册、展示、library cache 写盘）；单次执行同样复用 `web/execution.py`，不再重复维护会话执行/状态判定逻辑，后台结果 payload 也复用 `web/run_result_payloads.py`。
- `run_config.py`: Web 端显式配置覆盖构造，不再通过环境变量旁路驱动主运行时。
- `output/library/`: 已注册策略的运行态输出数据（配置、源码快照、缓存）。
- `output/ui/ai_frontend_dist/`: AI Web 前端构建产物。
- `templates/`: HTML 模板。

### ai/（AI 回测执行）

- `ai/backtest_executor.py`: AI 生成策略的回测入口；现通过 `app.backtest_session_service.py` 进入应用层会话服务，并优先通过 `PortfolioRunResult.summary_df_or_none()` 与 `PortfolioArtifacts` 访问器读取摘要和诊断输入；多起始点 diagnostics 参数与失败原因读取也已复用 `app/diagnostics/multi_start.py` / `app/session_metadata.py` 的共享 helper。
- `ai/web_server.py`: AI Web 路由装配入口；作业态与登录限流态现已收口到模块私有 state object，并把 legacy `/api/status` payload 组装收口到 `ai/web_routes_jobs.py`，不再保留历史生成任务桥接模块和第二套全局状态变量。
- `ai/log_viewer.py`: AI 日志查看工具；日志文件列表现统一按大小写无关顺序返回，避免 CLI 与测试侧依赖底层文件系统枚举顺序。

### tools/（辅助脚本）

- `multi_strategy_backtest.py`: 多策略批量回测。
- `run_curated_regression.py`: 固定快速回归入口；显式维护 `unit/integration/e2e` 三组推荐样例，并支持 `--group` / `--dry-run`。
- `check_topn_slice.py`: TopN 切片核验。
- `profile_backtest.py`: 结构化 profiling 入口（当前提供 offline smoke case）。
- `perf_smoke.py`: 性能 smoke 测试。
- `ci_smoke.py`: CI smoke 测试。
- `benchmark_ai_models.py`: AI 模型基准测试。
- `add_trade_date_indexes.py`: 数据库索引工具。
- `tools/validate_strategy.py` 与 `projects/factor_research/factorlab/tools/evaluate_factor.py` 现保持薄 CLI 入口；`projects/factor_research/tools/evaluate_factor.py` 仅保留因子项目内兼容转发。运行时才解析 config/app/factorlab 依赖，纯导入模块不会提前拉起主执行链或因子研究链。
- `tools/check_topn_slice.py` 继续作为校验脚本，但已把 config fallback 与 pandas 装载延后到真正执行路径，纯导入模块保持轻量；默认 `paths.signal_data` 缺失时会继续尝试 `output/_compare_results/current|clean` 中的 `merged_signals.csv`，避免固定切片核验被单一路径漂移阻塞。

### strategies/validated/（验证通过的 AI 策略）

存放经过验证的 AI 生成策略文件，可被 `tools/multi_strategy_backtest.py` 批量执行；旧 `qualified` 命名已删除，不再保留兼容层。

## 9. 关键轻量契约

- 模块加载契约：运行时策略模块必须导出 `class Strategy(BaseStrategy)`。
- 策略对象契约：`StrategyLike` 只要求暴露 `trade_function(df) -> DataFrame`。
- 执行语义契约：`core/trade_state_machine.py` 只负责状态推进；`backtest/execution_semantics.py` 统一负责 trade flag 解析与 entry/exit flags/window 推导，`engine_metrics.py` 与 summary fastpath 禁止再各自维护 fallback。
- 组合阶段契约：`PortfolioStageResult` 让 curve/assess 共用一套返回结构。
- 运行产物契约：`PortfolioRunResult.artifacts` 是诊断/导出的主输入，`RuntimeCache` 只保留执行期价格缓存与清理职责；主链公共 runner 已不再暴露旧缓存形参。
- profiling 契约：`PortfolioRunResult.stage_timings_sec` 是结构化阶段耗时入口；run metadata 与 perf baseline 工具禁止再只依赖日志文本抽取阶段耗时。
- artifacts 边界契约：`PortfolioArtifacts` 顶层只保留 `merged_df + signals + topn_segments + stage`；消费侧禁止回流旧平铺字段，统一通过 `PortfolioArtifacts.trade_segments_summary_df_or_none()` 等访问器读取派生产物。
- app/web 边界契约：`RunSummaryService.print_final_summary()` 只接受显式 `PortfolioRunResult`；`web.exporter.export_run()` / `web.library` / `web.backtest_runner` 在缺失 `PortfolioArtifacts` 时会快速失败，而不是隐式兜底。
- schema 边界契约：`core.schema` 只允许承载轻量 attrs / sort / contract；任何 pandas-heavy `normalize_*` 逻辑必须放在 `core.dataframe_schema`。
- 交易日契约：`trade_days` 在 runner 层统一归一化为 `pd.DatetimeIndex`。
- research 子系统契约：研究入口通过 `python -m research` 统一暴露，研究依赖通过 `research/requirements.txt` 管理，研究输出根通过 `get_research_runs_root()` 统一解析。
- result object 契约：`BatchBacktestResult` / `SignalSelectionResult` / `AllocationBuildResult` 只允许显式字段访问；不再支持把结果对象当作 list/dict 容器消费，且构造入口已集中到 `backtest/results.py`。

## 10. 对外稳定接口

- 应用入口：`main.py`
- 回测入口：`app/backtest_session_service.py:run_backtest_session()`（应用层）或 `backtest/portfolio_runner.py:run_portfolio_backtest_result()`（底层 runner）
- 配置入口：`config.get_config()`

以上接口保持稳定，内部模块可以继续增量重排。`research/` 下的脚本与实验策略不承诺稳定导入路径，但统一通过 `python -m research` 暴露可运行入口。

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
`pytest.ini` 现声明 `unit` / `integration` / `e2e` / `slow` marker；当前仓库仍保留原测试目录结构，只通过 marker 做最小分层与筛选。

