# Engine V2 Main Project Consumer Cutover Implementation

**文档状态**: implementation in progress
**创建日期**: 2026-05-18
**最近更新**: 2026-05-21
**主线主题**: 推进主项目外层 consumer 集成与真实 cutover

---

## 1. 当前结论

V2 standalone production runtime 已 ready，仓库根主项目的 live V2 入口也已从历史兼容 mapper 解耦。

当前主项目 V1/V2 边界：

- `run.engine=v1`：通过 `backtest.portfolio_runner.run_portfolio_backtest_result()` 执行，返回 `PortfolioRunResult`。
- `run.engine=v2`：通过 `app.engine_v2_session_runner.run_engine_v2_session()` 执行，独立解析 universe、加载/规范化 price frames、构造原生 `EngineRequest`，返回 `EngineV2SessionResult` + 原生 Engine V2 `RunResult`。
- 主执行链不再经过 `app/v2_request_mapper.py`，也不再把 V2 结果兼容投影为 V1 `PortfolioRunResult`。
- `app/v2_request_mapper.py` 下方历史记录仍作为 cutover 审计链路保留，不代表当前 live execution boundary。

当前主项目真实入口链路为：

```text
main.py
  -> app.run_application()
  -> app.backtest_session_service.run_backtest_session()
  -> app.backtest_session_service._run_backtest_execution()
  -> app.session_engine_selector.resolve_session_engine()
      -> V1: backtest.portfolio_runner.run_portfolio_backtest_result()
      -> V2: app.engine_v2_session_runner.run_engine_v2_session()
```

因此，干净 cutover 入口不是直接改 `main.py`，也不是分别改 Web / AI / tools，而是先在 `app.backtest_session_service` 建立统一的 session engine selector，然后让默认 CLI、AI executor、策略校验和 Web read model 逐步继承同一个选择面。

---

## 2. 本轮执行状态

本轮已在 `projects/engine_v2/` 内落地 machine-readable cutover 支撑面：

- 新增 `engine_v2.adapters.production.consumer_cutover.describe_main_project_consumer_cutover()`
- 新增 `MainProjectConsumerCutoverPlan`
- 新增 `MainProjectConsumerInventoryItem`
- 新增 `MainProjectConsumerCutoverStep`
- `describe_production_rollout_implementation().to_manifest()` 已包含 `main_project_consumer_cutover`

当前状态：

```text
main_project_consumer_cutover_status = root_default_entrypoint_cutover_applied
first_patch_boundary = session_engine_selector
first_patch_policy = v1_default_v2_opt_in_mapper_landed
default_cutover_policy = default_engine_config_switched_to_v2_with_v1_rollback
```

含义：

- V2 已具备给主项目 consumer 使用的清晰契约面。
- 根项目默认入口已通过配置默认值切到 V2。
- 根项目 session selector 已落地。
- root V2 request mapper 已落地，并通过主项目 V2 opt-in 最小 smoke。
- 回滚方式是显式设置 `RUN_ENGINE=v1` 或把配置默认值恢复为 `v1`，不改 `main.py` 或新增 consumer 分叉。

### 2.0 Default Entrypoint Cutover Patch

本轮补丁正式执行默认入口 cutover，但只在 shared session selector 的配置边界内完成。

干净边界：

- `config/config.ini` 的 `[run] engine` 默认值切到 `v2`。
- `config/sections_runtime.py` 的 `run.engine` fallback 切到 `v2`，避免“缺配置时默认 V1、显式配置时默认 V2”的隐藏分叉。
- `app/session_engine_selector.py` 的空值 fallback 切到 `v2`，与配置默认保持一致。
- 默认语义测试改为断言 V2 default，另补 `RUN_ENGINE=v1` rollback smoke。
- 不修改 `main.py` / `app.__init__`。
- 不新增 AI / validation / Web 专属 V2 分叉。
- 不删除 V1；V1 继续作为显式 rollback engine。

### 2.1 Root Session Selector Patch

根项目第一步补丁已落地：建立 shared `session_engine_selector`。

本补丁边界：

- `run.engine` 已新增为根项目唯一 engine selector。
- 默认值已切到 `v2`。
- `RUN_ENGINE=v1` 是显式 rollback 边界。
- 第一阶段已演进为 root V2 request mapper；默认入口 cutover 已通过配置默认值应用。
- CLI / AI / validation 后续都应继承同一个 selector，不允许各自新增 V2 分叉。

已完成文件：

- `config/models.py`
- `config/sections_runtime.py`
- `config/config.ini`
- `app/session_engine_selector.py`
- `app/v2_request_mapper.py`
- `app/backtest_session_service.py`

已完成验证：

- `python -m pytest tests/test_config_sections.py tests/test_config_overrides.py tests/test_session_engine_selector.py tests/test_backtest_session_service.py -q`
- `python tests/test_offline_smoke.py`
- `python -m pytest tests/test_v2_request_mapper.py tests/test_session_engine_selector.py tests/test_backtest_session_service.py tests/test_config_sections.py tests/test_config_overrides.py -q`

### 2.2 Root V2 Request Mapper Patch

根项目第二步补丁已落地：`run.engine=v2` opt-in 现在会通过 root V2 request mapper 进入 Engine V2 production runtime。

本补丁边界：

- 新增 `app/v2_request_mapper.py`，把 root `RuntimeContext`、策略对象、策略规格、执行策略和 root 数据源映射为 V2 `ProductionRuntimeRequest`。
- selector 保持只分发，不承载 V1 或 V2 细节。
- mapper 使用 root 现有数据 facade：`resolve_backtest_stock_codes()`、`read_ohlcv_from_mysql()`、`get_trade_days_cached()`。
- mapper 在进入 V2 前显式补齐 `ask_price`、`bid_price`、`ask_volume`、`bid_volume`、`is_suspended`、`is_limit_up`、`is_limit_down`，避免执行层隐式猜字段。
- mapper 走 `ProductionRuntimeApproval`、`compile_rule_profile(build_cn_a_share_cash_v1_template())`、`load_production_io_bundle()`、`run_production_runtime()`。
- V2 RunResult 已投影为 root `PortfolioRunResult`，包含 root summary 需要的 `sum_net_value`。
- 默认入口已切到 V2；V1 通过 `RUN_ENGINE=v1` 或配置覆盖保留为 rollback。

### 2.3 Optional Consumer Selector Inheritance Patch

根项目可选 consumer 检查结果：

- `ai.backtest_executor.BacktestExecutor.run()` 已通过 `run_backtest_session_with_overrides()` 进入 shared selector。
- `app.strategy_validation_service.StrategyValidationService` 已通过 `run_backtest_session()` 进入 shared selector。
- `web.execution.execute_web_backtest()` 已通过 `run_backtest_session_with_overrides()` 进入 shared selector。
- `web.data_reader` 是 completed artifact read model，不应直接接 V2 runtime；它仍等待 V2 artifact contract 冻结。
- `app.diagnostics.multi_start` 原先直接调用 `run_portfolio_backtest_result()`，会在 `run.engine=v2` 时绕过 selector；现已改为经 session selector 复跑窗口，并在嵌套窗口回放中关闭 diagnostics，避免递归复跑。

本补丁边界：

- 不新增 AI / validation / Web 专属 V2 分叉。
- 不把 `run_production_runtime()` 伪装成 V1 runner 同签名替换品。
- 多起始点诊断只调用 session 层，不接触 portfolio runner 或 V2 runtime 细节。
- 默认 `run.engine=v2` 已应用；V1 rollback 仍可显式选择。

已完成文件：

- `app/diagnostics/multi_start.py`
- `app/diagnostics_service.py`
- `tests/test_application_diagnostics.py`
- `tests/test_backtest_session_service.py`

已完成验证：

- `AI_LOG_DIR=D:\tmp\ai_logs python -m pytest tests/test_application_diagnostics.py tests/test_backtest_session_service.py tests/test_backtest_executor_diagnostics.py tests/test_strategy_validation_service.py tests/test_web_execution.py -q`

### 2.4 Optional Consumer V2 Opt-in Smoke Patch

本轮补丁继续推进可选 execution consumer 的 V2 opt-in selector smoke，当前已完成。

边界：

- AI executor 只验证 `BacktestExecutor.run()` 使用的 base cfg 能保持 `run.engine=v2` 并进入 `run_backtest_session_with_overrides()`。
- strategy validation 只验证 validation case 应用覆盖项后仍保持 `run.engine=v2` 并进入注入的 session。
- Web execution 只验证 `execute_web_backtest()` 把 `run.engine=v2` base cfg 原样传给 `run_backtest_session_with_overrides()`。
- 不新增 AI / validation / Web 专属 V2 分叉。
- 不处理 `web.data_reader`，它仍等待 V2 artifact contract 冻结。
- 默认入口已在后续 cutover patch 切到 V2。

已完成文件：

- `tests/test_backtest_executor_diagnostics.py`
- `tests/test_strategy_validation_service.py`
- `tests/test_web_execution.py`

已完成验证：

- `AI_LOG_DIR=D:\tmp\ai_logs python -m pytest tests/test_backtest_executor_diagnostics.py tests/test_strategy_validation_service.py tests/test_web_execution.py -q`

### 2.5 Optional Consumer Runtime Smoke / Rollback Gate Patch

本轮补丁继续推进真实 runtime smoke 与 rollback gate，当前已完成。

边界：

- 使用 `tests_support.offline_smoke_support` 的本地 fixture，不访问真实 MySQL。
- AI executor / strategy validation / Web execution smoke 必须真实进入 `run.engine=v2 -> root V2 request mapper -> Engine V2 production runtime`，不能只 mock session。
- rollback gate 必须证明同一 shared session 入口可以从 `run.engine=v2` 切回 `run.engine=v1`，调用方不需要改代码。
- Web execution smoke 只验证 execution path；`web.data_reader` 仍等待 V2 artifact contract，不在本轮处理。
- 默认入口已在后续 cutover patch 切到 V2。

已完成文件：

- `tests_support/v2_runtime_smoke.py`
- `tests/test_backtest_executor_diagnostics.py`
- `tests/test_strategy_validation_service.py`
- `tests/test_web_execution.py`
- `tests/test_v2_request_mapper.py`

已完成验证：

- `AI_LOG_DIR=D:\tmp\ai_logs python -m pytest tests/test_v2_request_mapper.py tests/test_backtest_executor_diagnostics.py tests/test_strategy_validation_service.py tests/test_web_execution.py tests/test_application_diagnostics.py tests/test_backtest_session_service.py tests/test_documentation_contracts.py -q`
- `python tests/test_offline_smoke.py`

### 2.6 Web Artifact Contract / Read Model Patch

本轮补丁继续处理 Web artifact contract / read model gate，执行边界如下：

- `web.data_reader` 继续只读 completed run artifact，不直接导入或调用 V2 runtime。
- V2 root 投影必须生成 root Web exporter 已理解的 `PortfolioArtifacts`，包括 `net_value`、orders、fills、diagnostics 与可选 holdings 事实。
- 干净方案是在 `app/v2_request_mapper.py` 把 V2 orders/fills/ledger 规范化为 root artifact frame，而不是在 `web.data_reader` 增加 V2 专用兼容分支。
- Web smoke 必须真实执行 `run.engine=v2 -> web.execution.execute_web_backtest() -> export_run()`，再通过 `web.data_reader` 从临时 `output/run_meta` 与 `web/data/{run_id}` 读取。
- 若 V2 runtime 暂不产出逐日持仓快照，`daily_holdings.json` 可以为空缺，但 `net_value.json`、`trades.json` 与 `market_state.json` 必须符合现有 schema。
- 默认入口随后通过配置 cutover patch 切到 V2；Web read model 不需要新增 V2 分叉。

### 2.7 Default Entrypoint Cutover Approval Evidence Patch

本轮补丁补齐默认入口 cutover 的 approval evidence，为后续配置默认切换提供可审计前置证据。

干净边界：

- approval evidence 必须是 V2 production adapter 的机器可读对象，而不是散落在文档里的自然语言结论。
- consumer cutover manifest 必须引用同一个 evidence 对象，用于证明 Web artifact gate、optional consumer runtime smoke、rollback-to-V1 gate 与 rollout observability 已共同满足默认入口切换前置证据。
- 根项目在后续 cutover patch 中把默认切到 `run.engine=v2`。
- 真正 cutover patch 只允许修改默认配置、默认语义测试与用户说明，不允许回头改 `main.py` / `app.__init__` 或给 Web / AI 增加 V2 专属分叉。
- 回滚仍是把 `run.engine` 默认值恢复为 `v1`，保留 `run.engine=v2` opt-in 能力。

### 2.8 Real Data Acceptance Blocker / IO Scope Patch

2026-05-19 真实数据窗口验收暴露 root V2 mapper 的生产 IO 粒度问题：

- 验收窗口：`START_TIME=20250501`、`END_TIME=20250531`
- 策略：`strategies\generated\codex_chase_dd_control_breakout.py`
- V2 结果：进入 `run.engine=v2 -> root V2 request mapper` 后，在预加载股票池价格帧时因 `300001.SZ` MySQL 查询空结果失败。
- V1 对照：同窗口 `RUN_ENGINE=v1` 完成回测，输出 `rows=19`、`final_net_value=1.03203828`、`max_drawdown=0.04281732`、`signal_stock_count=7`。

判断：

- 这不是默认入口 selector 问题，也不是 MySQL 整体不可用；是 V2 mapper 把 root 股票池全量预加载为 V2 `price_frames`，任一空行情都会阻断整次回测。
- 干净修复不是在外层吞异常或换窗口绕过，而是把 V2 root mapper 的 production IO 范围收敛为明确的 `PriceFrameLoadResult`：已加载 frames、跳过的缺行情代码、错误样例和可运行 universe。
- `RunSpec.universe` 必须与实际加载到 V2 的 `price_frames` 保持一致；缺行情代码进入 V2 diagnostics / observability，而不是让 `LegacySignalAdapter` 再遇到缺 frame。
- mapper 读取窗口必须包含 root `offset_days` 预热窗口，legacy 策略输入保留预热数据；V2 intent 输出再限定在 `RunSpec.start_date/end_date`，避免因过早裁剪导致信号语义偏离 V1。

本轮修复结果：

- `app.v2_request_mapper.V2PriceFrameLoadResult` 已成为 root V2 mapper 的结构化 IO 结果。
- `load_v2_price_frame_result()` 会记录 `requested_count`、`loaded_count`、`skipped_count`、缺行情样例和读取窗口。
- `RunSpec.universe` 现在使用实际加载成功的 universe，避免缺 frame 再传入 V2 策略适配器。
- `core.price_data_errors.is_expected_missing_price_data_error()` 成为 V1 / V2 共用的缺行情分类 helper。
- `LegacySignalAdapter` 输入保留预热窗口，输出 intent 再按 run window 过滤。
- root 诊断层已能在没有 V1 `trade_segments_df` 时读取 V2 `portfolio_fills_df`，避免把 V2 真实成交误判为 0 笔交易。

复验结果：

- V2：`status=completed`、`rows=19`、`final_net_value=1.03334047`、`max_drawdown=0.00000000`、`order_count=2`、`fill_count=2`、`rejection_count=2`、`price_requested=1942`、`price_loaded=1940`、`price_skipped=2`、`diagnostic_trade_count=2.0`。
- V1 对照：`status=completed`、`rows=19`、`final_net_value=1.03203828`、`max_drawdown=0.04281732`、`signal_stock_count=7`。
- 当前差异分类：V2 真实数据链路已跑通；V1/V2 净值和交易统计仍存在语义差异，主要来自 V2 当前 root 投影使用 production runtime 的订单/成交语义，而 V1 使用 legacy slot/vectorized trade-segment 语义。该差异不再是 IO 阻断，但仍不应声明为全量 V1 parity。

### 2.9 Real Data Acceptance Matrix Expansion

2026-05-19 下一步验收目标：把单窗口手工对照扩展为可重复运行的 V1/V2 真实数据矩阵。

矩阵范围：

- 策略：`strategies\generated\codex_chase_dd_control_breakout.py`
- 窗口：`20250301-20250331`、`20250401-20250430`、`20250501-20250531`
- 引擎：同一 root session entrypoint 下分别运行 `run.engine=v2` 与 `run.engine=v1`
- 输出：独立 `DATA_ROOT`，每个 case / engine 单独目录，避免不同引擎产物互相覆盖

验收口径：

- 两个引擎都完成：分类为 `completed_within_tolerance` 或 `completed_with_semantic_gap`。
- V2 失败而 V1 完成：分类为 `v2_blocker`，不得继续扩大 cutover 结论。
- V2 完成但存在 `v2_price_frame_skipped_count > 0`：记录为 IO skip diagnostics，不再视为阻断，但必须进入 matrix payload。
- 净值、最大回撤、成交 / 交易统计差异必须以结构化 JSON 输出，不只写自然语言结论。

干净边界：

- 不继续增加手写 shell 命令作为验收资产；新增 `tools/v2_real_acceptance_matrix.py` 作为固定入口。
- 脚本只做矩阵编排、session 调用、指标采集和差异分类，不复制 V1/V2 引擎逻辑。
- 如发现差异，先归类 IO blocker、runtime semantic gap、diagnostic-only gap；不得为了压平数字在 mapper 或策略适配器里做兼容性特判。

执行结果：

- 命令：`python tools\v2_real_acceptance_matrix.py --output-dir output\tools\v2_real_acceptance --json-out output\tools\v2_real_acceptance\matrix.json`
- 报告：`output/tools/v2_real_acceptance/matrix.json`
- 汇总：`case_count=3`、`completed_pairs=3`、`v2_blockers=0`、`engine_failures=0`、`semantic_gaps=3`、`within_tolerance=0`

| window | V2 final / drawdown | V1 final / drawdown | classification | delta summary |
| --- | --- | --- | --- | --- |
| `20250301-20250331` | `1.019073810027` / `0.007041460218` | `1.068072300267` / `0.000376131025` | `completed_with_semantic_gap` | `final=-0.048998490240`、`dd=0.006665329193`、`trade_delta=1`、`fill_delta=6`、`v2_price_skipped=6` |
| `20250401-20250430` | `1.000000000000` / `0.000000000000` | `1.016839802015` / `0.014448511474` | `completed_with_semantic_gap` | `final=-0.016839802015`、`dd=-0.014448511474`、`trade_delta=-3`、`fill_delta=0`、`v2_price_skipped=2` |
| `20250501-20250531` | `1.033340473500` / `0.000000000000` | `1.032038278291` / `0.042817322714` | `completed_with_semantic_gap` | `final=0.001302195209`、`dd=-0.042817322714`、`trade_delta=-4`、`fill_delta=2`、`v2_price_skipped=2` |

矩阵结论：

- V2 root default path 已通过 3 个真实数据窗口的可运行性验收；当前没有新的 V2 blocker。
- 所有窗口均有 `v2_io_skip_diagnostics`，说明缺行情处理已进入 observability，而不是阻断运行。
- 所有窗口仍存在净值、最大回撤或交易统计差异；当前仍归类为 V2 production runtime 与 V1 legacy slot/vectorized trade-segment 的语义差异。
- 下一步不能宣布“V2 已完全替换 V1 parity”；应继续孵化 V2 runtime 语义、扩大矩阵到更多策略，并决定哪些差异是有意升级、哪些需要收敛。

### 2.10 Semantic Gap Triage

2026-05-19 下一步目标：把 `completed_with_semantic_gap` 从结论标签拆成可审计的归因报告。

优先窗口：

- `20250401-20250430`，因为 V2 `final_net_value=1.000000000000`、`trade_count=0`，而 V1 `final_net_value=1.016839802015`、`trade_count=3`；该窗口最适合判断差异是在信号层、订单层还是成交层出现。
- 同时保留 `20250301-20250331`、`20250501-20250531` 作为交叉验证，避免只解释单窗口偶然现象。

输出要求：

- 新增 `tools/v2_semantic_gap_report.py`，复用真实验收同一 session 运行边界。
- 输出 JSON 报告，至少包含每个窗口的 `intent_summary`、`topn_summary`、`orders_summary`、`fills_summary`、`trade_segments_summary`、`net_value_summary` 与 `gap_classification`。
- 明确 artifact 可用性：V1 legacy 路径通常有 TopN / trade_segments，V2 production runtime 路径通常有 intents / orders / fills / rejections；缺失不是自动失败，必须写成 `artifact_availability`。
- 差异分类必须至少区分：`signal_or_topn_gap`、`intent_generation_gap`、`entry_intent_generation_gap`、`order_generation_gap`、`execution_or_rejection_gap`、`ledger_or_net_value_gap`、`diagnostic_metric_gap`、`io_skip_context`。
- V2 `RunResult` 必须保留策略 intent，并通过 analytics / rollout observability / root stage diagnostics 暴露 `intent_count`、`intent_head` 与 `intent_side_counts`；报告不得用“无订单”反推“无信号”。

干净边界：

- 不为 gap triage 复制一套 V1/V2 运行逻辑；先把 `tools/v2_real_acceptance_matrix.py` 中的 session 编排抽成可复用支持模块。
- 不为了让数字接近而给 mapper / adapter 增加兼容特判；本轮只做归因报告。
- 若归因显示 V2 是更严格/更真实的生产语义，应记录为 intentional upgrade candidate；若归因显示适配器丢失 V1 语义，再另开修复目标。

执行结果：

- 命令：`python tools\v2_semantic_gap_report.py --output-dir output\tools\v2_semantic_gap --json-out output\tools\v2_semantic_gap\gap_report.json --max-records 8`
- 报告：`output/tools/v2_semantic_gap/gap_report.json`
- 汇总：`case_count=3`、`primary_counts={"entry_intent_generation_gap": 1, "execution_or_rejection_gap": 2}`、`category_counts` 包含 `io_skip_context=3`、`ledger_or_net_value_gap=3`、`diagnostic_metric_gap=3`。

| window | primary gap | V2 intent side counts | V2 orders / fills / rejections | V1 TopN rows | 结论 |
| --- | --- | --- | --- | --- | --- |
| `20250301-20250331` | `execution_or_rejection_gap` | `exit_long=19542`、`long=3` | `6 / 6 / 6` | `5` | V2 有 entry intent 与成交，但执行/拒单链路和 V1 trade-segment 口径不同。 |
| `20250401-20250430` | `entry_intent_generation_gap` | `exit_long=25209`、`long=0` | `0 / 0 / 0` | `3` | V2 不是无信号；是 legacy adapter 输出全为退出意图，缺少 V1 TopN 对应的 entry intent。 |
| `20250501-20250531` | `execution_or_rejection_gap` | `exit_long=14329`、`long=1` | `2 / 2 / 2` | `6` | V2 有 entry intent 与成交，但执行/拒单链路和 V1 trade-segment 口径不同。 |

当前决策：

- V2 真实数据回测能力成立，默认入口可继续运行观察。
- V2 仍不能替换 V1 的 full-parity 语义；差异已从“未知 semantic gap”拆成两条后续目标。
- 下一步应先处理 `entry_intent_generation_gap`：核对 `LegacySignalAdapter` 对 legacy `direction` / TopN 产物的解释是否丢失 V1 入场语义；再处理 `execution_or_rejection_gap`：确认 V2 拒单是否 intentional production upgrade，还是 execution / order projection 需要收敛。

### 2.11 Entry Intent Gap Convergence

2026-05-19 下一步目标：收敛 `20250401-20250430` 的 `entry_intent_generation_gap`。

已知事实：

- V1 TopN 在该窗口有 3 条买入：`2025-04-23 688056.SH`、`2025-04-25 688179.SH`、`2025-04-29 300765.SZ`。
- V2 生成 `25209` 条 intent，但 `intent_side_counts={"exit_long": 25209}`，`long=0`，因此没有 entry order。
- V1 TopN 不是直接使用每只股票原始 `direction` 全量下单；它先经过 signal pipeline 的 buy-only pool、tradability precheck、timing filter、board filter 与 TopN sort/select。
- V2 当前 `LegacySignalAdapter` 直接把 per-symbol `trade_function(df)` 的所有 `direction` 转为 intent，没有 V1 TopN selection 边界。

干净修复边界：

- 不在 `LegacySignalAdapter` 中复制 root `backtest.signal.processor` 全流程。
- 不用 hardcode 具体股票或日期压平真实报告。
- 如果需要复用 V1 TopN 语义，应引入明确的 root-side V2 signal selection adapter / frame provider，把 V1 TopN 选择结果作为 V2 entry intent 来源；V2 core 仍保持策略 intent 协议清晰。
- 若只需诊断，应先证明 V1 TopN 股票在 V2 price universe / strategy output 中的状态，不直接修改交易语义。

验收目标：

- `tools/v2_semantic_gap_report.py` 或配套诊断能解释 V1 TopN rows 与 V2 entry intent rows 的对应关系。
- 如果修复 entry selection，`20250401-20250430` 不应再是 `entry_intent_generation_gap`；后续可能转为 `execution_or_rejection_gap` 或 `ledger_or_net_value_gap`。
- 所有修复必须保留 V2 production runtime 的 intent / order / fill / rejection 观测面。

执行结果：

- 修复边界：`LegacySignalAdapter` 现在优先使用 legacy `buy_signal_raw` / `sell_signal_raw` 生成持仓状态下的 V2 entry/exit intent；没有 raw signal 列时仍保留原 `direction` 转换路径。
- 独立性约束：没有让 `engine_v2` 直接依赖根项目 `core.trade_state_machine`，而是在 V2 adapter 内实现最小 raw-signal state machine。
- 执行语义：root V2 mapper 已把 `exec_shift_t1` 传入 `LegacySignalAdapter.shift_t1_sell`；terminal entry 过滤改为基于 V2 trading calendar 的窗口内最后交易日，而不是自然 `end_date`。
- 单窗口复验 `20250401-20250430`：V2 从 `entry_intent_generation_gap` 转为 `execution_or_rejection_gap`；V2 `intent_count=12`、`long=7`、`exit_long=5`，且 intent 样本包含 V1 TopN 的 `688056.SH`、`688179.SH`、`300765.SZ`。
- 单窗口复验 `20250501-20250531`：修复自然月末导致的 next-open calendar blocker，V2 重新 `completed`；V2 `intent_count=12`、`long=6`、`exit_long=6`，primary 为 `execution_or_rejection_gap`。
- 完整三窗口复验命令：`python tools\v2_semantic_gap_report.py --output-dir output\tools\v2_semantic_gap --json-out output\tools\v2_semantic_gap\gap_report.json --max-records 8`
- 完整三窗口复验汇总：`case_count=3`、`primary_counts={"execution_or_rejection_gap": 3}`；`entry_intent_generation_gap` 不再出现。

| window | primary gap | V2 final / V1 final | V2 intents / entry intents | V2 orders / fills / rejections | V1 TopN rows |
| --- | --- | --- | --- | --- | --- |
| `20250301-20250331` | `execution_or_rejection_gap` | `1.017416613197 / 1.068072300267` | `10 / 5` | `8 / 8 / 9` | `5` |
| `20250401-20250430` | `execution_or_rejection_gap` | `0.912262813638 / 1.016839802015` | `12 / 7` | `11 / 11 / 10` | `3` |
| `20250501-20250531` | `execution_or_rejection_gap` | `1.027971879252 / 1.032038278291` | `12 / 6` | `4 / 4 / 8` | `6` |

当前判断：

- `entry_intent_generation_gap` 已收敛，不再是当前主阻塞。
- 余下差异已经进入两个更靠后的层次：V2 缺少 V1 TopN / precheck selection 对齐，以及 V2 execution/rejection 语义与 V1 trade-segment 口径不同。
- 下一步优先处理 TopN selection 对齐，而不是继续改 `LegacySignalAdapter`；adapter 已完成 raw strategy signal 到 V2 intent 的干净迁移职责。

### 2.12 Root TopN / Precheck Selection Alignment

2026-05-19 下一步目标：收敛 V2 root consumer path 与 V1 TopN / precheck selection 的边界差异。

已知事实：

- V1 的可下单买入池不是 raw strategy entry stream；它由 root signal pipeline 负责执行 buy-only pool、tradability precheck、index / board timing filter、`sort_spec` 稳定排序、`topn_candidate_factor` 与 TopN 截取。
- V2 core 的 `LegacySignalAdapter` 现在只负责把 legacy raw signal contract 转成持仓状态下的 intent stream；`TopNEqualWeightPortfolioPolicy` 只在 intent 流上做最小 top_n/rank 与 sizing，不应认识 root 配置、root precheck 或 V1 signal pipeline 细节。
- 最新三窗口复验中，`20250401-20250430` V2 entry intents=`7`，V1 TopN rows=`3`，说明 entry 生成已恢复，但 root selection 口径仍未对齐。

干净修复边界：

- 不把 `backtest.signal.processor` 或 `precheck_tradable` 复制进 `engine_v2` core。
- 不在 V2 portfolio policy 里硬编码 V1 TopN / precheck / board timing 逻辑；V2 core 继续保持策略意图、组合构建、执行、账本职责分离。
- 若需要复用 V1 selection 语义，应在 root-side V2 request mapper 增加明确的 legacy selection adapter / frame provider：它可以调用 root 已有 pipeline 生成 selected signal frame，再把 selected entry intent 交给 V2 runtime。
- 若先做诊断，报告必须给出 V1 TopN rows 与 V2 entry intents / selected orders 的 date+symbol 差异，而不是只报告数量。

验收目标：

- semantic gap report 能展示 V1 TopN 与 V2 entry/selection 的 date+symbol overlap、extra、missing。
- 如果实施 selection adapter，`20250401-20250430` 的 V2 entry selection 不应继续多于 V1 TopN；后续 primary gap 应更集中到 execution / rejection 与 ledger / net-value。
- 所有改动仍遵守文档先行与最干净方案原则；不得通过特定窗口、特定股票或特定日期硬编码压平报告。

执行结果：

- root `PortfolioStageResult` 已新增 `portfolio_intents_df` 一等 artifact；V2 root projection 不再只把 intents 暴露为 diagnostics head。
- `tools/v2_semantic_gap_report.py` 已新增 `selection_overlap`：对比 V1 TopN、V2 long intents 与 V2 buy orders 的 date+symbol overlap / extra / missing。
- 单窗口复验 `20250401-20250430`：primary 已进一步细分为 `topn_selection_alignment_gap`。
- 该窗口 V1 TopN=`3`，V2 long intents=`7`，intent overlap=`3`；V2 多出 `2025-04-10 301156.SZ`、`2025-04-11 301078.SZ`、`2025-04-14 300700.SZ`、`2025-04-16 301518.SZ`。
- V2 buy orders=`6`，order overlap=`2`；V2 多下单同上 4 条早期 entry，同时缺少 `2025-04-29 300765.SZ` 的 buy order。

当前判断：

- selection gap 已可审计，下一步可以进入 root-side legacy selection adapter，而不是继续修改 V2 core adapter。
- adapter 必须同时处理 entry selection 与持仓后的 exit intent 保留；不能只按 V1 TopN 过滤 long intents，否则可能丢失 V1 已选持仓的退出路径。

本轮实施边界：

- root V2 request mapper 先复用 root 单票 `trade_function + state_machine` helper 生成 V1-compatible processed signal frames。
- selection 继续调用 root `run_signal_pipeline(return_data=True)`，由既有 V1 buy-only pool、precheck、timing、`sort_spec`、candidate factor 与 TopN 逻辑产生 selected entry keys。
- V2 strategy 输入改为 root-side identity frame provider + selection wrapper：processed frames 只作为 V2 intent source，wrapper 只保留 selected entry keys，并保留已选持仓后的 exit intent。
- V2 core `LegacySignalAdapter`、`TopNEqualWeightPortfolioPolicy`、execution、accounting 不认识 root selection 规则；TopN/precheck 仍归 root consumer compatibility adapter。
- V2 root projection 应把 root-side TopN / candidate / daily summary 作为 result artifacts 暴露，便于 semantic gap report 直接比较 V1 TopN 与 V2 selected intents。

实施后观察：

- 单窗口 `20250401-20250430` 已验证 V2 entry intents 与 V1 TopN date+symbol 完全对齐：intent extra/missing 均为空，V2 `v2_topn_rows=3`、`v2_entry_intent_count=3`。
- 最新 primary 从 `topn_selection_alignment_gap` 转为 `order_generation_gap`；剩余差异是 V2 对 `2025-04-29 300765.SZ` 有入选 entry intent，但没有生成 buy order。
- 根因边界不是 selection，而是组合层 order proposal 仍按预执行计划数量预占现金：前序部分成交/拒单释放的实际现金不能反馈到后续日期订单生成。

下一修复边界：

- `TopNEqualWeightPortfolioPolicy` 不应在 portfolio construction 阶段模拟跨日真实现金账本；真实现金、partial fill、拒单与释放职责属于 execution/accounting。
- 对 root legacy selection path，portfolio policy 应生成选中 entry 的 order proposal，并把 affordability 交给 execution 的 buying power / liquidity / tradability gate 处理；否则会在执行前过早丢弃后续入选信号。
- 修改必须是通用 policy 语义改进：移除跨日预扣现金导致的 order generation 丢失，但保留单日内多候选的预算分配与最小 lot 防护；不得为 `300765.SZ` 或 202504 窗口写特例。

本轮收敛结果：

- root-side `RootLegacySelectionIntentAdapter` 已落地：V2 root path 复用 V1-compatible processed signal frames 与 root `run_signal_pipeline` 生成 selected entry keys，V2 core 不接收 V1 TopN/precheck 细节。
- V2 `TopNEqualWeightPortfolioPolicy` 已移除跨日预扣现金导致的后续入选 entry 丢单；portfolio 阶段只做 order proposal 和单日预算分配，真实 buying power / partial fill / rejection 交给 execution/accounting。
- 单窗口 `20250401-20250430` 复验：V1 TopN=`3`，V2 entry intents=`3`，V2 buy orders=`3`；intent extra/missing 与 order extra/missing 均为空。
- 该窗口 primary 已从 `topn_selection_alignment_gap` 经 `order_generation_gap` 收敛回 `execution_or_rejection_gap`；当前剩余 V2 orders/fills/rejections=`4 / 4 / 4`，`final_net_value` delta=`0.009987594510855624`，`max_drawdown` delta=`-0.012016747349852322`。

完整三窗口复验：

- 报告：`output/tools/v2_semantic_gap/gap_report.json`。
- 汇总：`case_count=3`、`primary_counts={"execution_or_rejection_gap": 3}`；`topn_selection_alignment_gap` 与 `order_generation_gap` 不再出现。
- `20250301-20250331`：V1 TopN=`5`、V2 TopN=`5`、V2 entry=`5`、V2 buy orders=`5`；selection intent/order extra/missing 均为空；V2 orders/fills/rejections=`10 / 10 / 10`。
- `20250401-20250430`：V1 TopN=`3`、V2 TopN=`3`、V2 entry=`3`、V2 buy orders=`3`；selection intent/order extra/missing 均为空；V2 orders/fills/rejections=`4 / 4 / 4`。
- `20250501-20250531`：V1 TopN=`6`、V2 TopN=`6`、V2 entry=`6`、V2 buy orders=`6`；selection intent/order extra/missing 均为空；V2 orders/fills/rejections=`12 / 12 / 12`。
- 当前主阻塞已明确切到 execution / rejection 语义与 ledger / net-value 差异，而不是 entry、selection 或 order proposal 丢失。

### 2.13 Execution / Rejection Attribution

2026-05-19 下一步目标：把当前统一的 `execution_or_rejection_gap` 拆成可审计拒单原因、执行保护语义与 ledger / net-value 影响路径。

已知事实：

- 三窗口 V1 TopN、V2 entry intents、V2 buy orders 的 date+symbol 已全部对齐，当前差异不再属于 entry、selection 或 order proposal 丢失。
- V2 当前 root 投影只暴露 orders/fills/intents；`run_result.rejections` 存在于 V2 runtime，但没有作为 root `PortfolioArtifacts` 的一等 frame 暴露。
- 因此 gap report 只能看到拒单数量，不能回答拒单来自 liquidity、cash、terminal expiry、tradability guard，还是 portfolio construction 前置约束。

干净修复边界：

- 不在 report 中反射 V2 内部对象；先把拒单明细提升为 root `PortfolioStageResult` artifact，与 orders/fills/intents 同级。
- 不为了让 V2 数字接近 V1 而关闭 production execution guard；本轮只做 attribution，不修改成交语义。
- 拒单 frame 必须保留结构化字段：`rejection_id`、`order_id`、`trade_date`、`stock_code`、`side`、`stage`、`reason_code`、`requested_quantity` 与关键 metadata。
- gap report 必须输出 reason/stage/side 分布和样本行，让后续能判断差异是 intentional production upgrade、需要收敛的 parity gap，还是 ledger 口径差异。

验收目标：

- `PortfolioRunResult` 能通过稳定 accessor 读取 `portfolio_rejections_df`。
- `tools/v2_semantic_gap_report.py` 的 `artifact_availability.rejections_detail` 不再固定为 unavailable。
- 单窗口复验至少能给出 `20250401-20250430` 的 V2 rejection reason 分布，并保持 primary 分类为 `execution_or_rejection_gap` 或更具体后续分类。

执行结果：

- root `PortfolioStageResult` 已新增 `portfolio_rejections_df` 一等 artifact；`PortfolioRunResult.portfolio_rejections_df_or_none()` 成为稳定访问器。
- V2 root projection 现在导出稳定拒单 frame schema，并在 stage diagnostics 中补充 `rejection_reason_counts`。
- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=3`，新增 `rejections_summary.by_reason`、`by_stage_reason`、`by_date_side_reason` 与拒单样本行。
- 报告现在能区分“没有拒单”和“未暴露拒单 artifact”：空拒单 frame 仍视为 artifact available。

验证结果：

- `python -m pytest tests\test_result_accessors.py tests\test_v2_semantic_gap_report_tool.py tests\test_v2_request_mapper.py -q -p no:cacheprovider` -> `28 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_pycache_compile'; python -m py_compile app\v2_request_mapper.py tools\v2_semantic_gap_report.py backtest\results.py` -> passed。
- 单窗口复验：`python tools\v2_semantic_gap_report.py --window 20250401:20250430 --output-dir output\tools\v2_semantic_gap_rejection_probe --json-out output\tools\v2_semantic_gap_rejection_probe\gap_report_202504.json --max-records 20`。
- 完整三窗口复验：`python tools\v2_semantic_gap_report.py --output-dir output\tools\v2_semantic_gap --json-out output\tools\v2_semantic_gap\gap_report.json --max-records 20`。

完整三窗口拒单归因：

- 报告：`output/tools/v2_semantic_gap/gap_report.json`，`schema_version=3`。
- 汇总：`case_count=3`、`primary_counts={"execution_or_rejection_gap": 3}`、`category_counts` 仍包含 `execution_or_rejection_gap=3`、`ledger_or_net_value_gap=3`、`diagnostic_metric_gap=3`、`io_skip_context=3`。
- `20250301-20250331`：selection intent/order extra/missing 均为空；V2 orders/fills/rejections=`10 / 10 / 10`；rejection reasons=`partial_fill_position_limit=5`、`partial_fill_volume_cap=5`，均为 `execution` stage。
- `20250401-20250430`：selection intent/order extra/missing 均为空；V2 orders/fills/rejections=`4 / 4 / 4`；rejection reasons=`partial_fill_position_limit=1`、`partial_fill_volume_cap=3`，均为 `execution` stage。
- `20250501-20250531`：selection intent/order extra/missing 均为空；V2 orders/fills/rejections=`12 / 12 / 12`；rejection reasons=`partial_fill_position_limit=6`、`partial_fill_volume_cap=6`，均为 `execution` stage。

当前判断：

- 当前差异已被压缩到 V2 production execution guard 的部分成交 / 剩余拒单语义，以及由此引出的 ledger / net-value 差异。
- V2 当前拒单不是 portfolio construction 阶段丢单，也不是 root TopN / precheck selection 口径不一致；拒单全部来自 execution stage。
- 下一步应继续做 execution fill semantics vs V1 trade-segment/vectorized 口径归因，判断 `partial_fill_volume_cap` 与 `partial_fill_position_limit` 是 intentional production upgrade、需要 V1-compatible profile 开关，还是 ledger/reporting 口径需要拆分。

### 2.14 Execution Fill Semantics Attribution

2026-05-19 下一步目标：把 execution-stage 拒单原因继续拆到“逐单请求量、实际成交量、剩余拒单量、成交日期、V1 trade-segment 日期口径”的生命周期视图。

已知事实：

- 当前三窗口 V2 拒单全部为 execution-stage `partial_fill_volume_cap` / `partial_fill_position_limit`。
- V2 orders/fills/rejections 数量相等或接近，是因为每个订单可同时产生部分成交 fill 与剩余数量 rejection；不能把 `status=rejected` 简化理解为“完全未成交”。
- V1 的 `trade_segments_df` 是 legacy/vectorized 交易段口径，当前报告只展示 `stock_code`，不足以判断 V1 买入日 / 卖出日 与 V2 order signal date / fill date 的差异。

干净修复边界：

- 不修改 V2 execution guard，不关闭 liquidity cap 或 position limit。
- 不把 V1 trade-segment 当成 V2 order/fill 的同构对象；报告中必须明确它们是不同口径。
- 在 gap report 中新增逐单 attribution summary，把 orders、fills、rejections 通过 `order_id` 聚合，不把字段计算散落到文档或一次性脚本里。
- V1 trade-segment summary 应保留中文字段 `买入日`、`卖出日`、`盈亏`，并增加规范化 entry/exit 日期聚合，方便后续判断是否只是日期/口径差异。

验收目标：

- `tools/v2_semantic_gap_report.py` 输出 `order_execution_attribution`，每行至少包含 order date、fill dates、requested quantity、filled quantity、rejected quantity、fill ratio、rejection reason codes。
- `trade_segments_summary` 能展示 V1 trade segment 的 `买入日`、`卖出日` 和按买入日/卖出日聚合。
- 复验 `20250401-20250430` 后，报告能直接说明 V2 的 4 条 order 是“部分成交 + 剩余拒单”，而不是完全未成交。

执行结果：

- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=4`，新增 `order_execution_attribution`。
- V1 `trade_segments_summary` 已补 `by_entry_date`、`by_exit_date`、`by_entry_exit_date`，并在 `head` 中保留中文字段 `买入日`、`卖出日`、`盈亏`。
- root V2 `portfolio_orders_df.status` 已把“有成交且有剩余拒单”的订单从笼统 `rejected` 改为 `partial_filled_rejected`，避免 Web / CSV / gap report 把部分成交误读成完全拒单。
- Web exporter 已同步展示 `partial_filled_rejected` 为 `部分成交/剩余拒绝`，并新增 `partial_filled_rejected_count`。

验证结果：

- `python -m pytest tests\test_v2_request_mapper.py tests\test_v2_semantic_gap_report_tool.py -q -p no:cacheprovider` -> `25 passed`。
- `python -m pytest web\tests\test_library_regressions.py::test_build_trades_payload_exports_order_records_for_ledger_engines -q -p no:cacheprovider` -> `1 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_pycache_compile'; python -m py_compile app\v2_request_mapper.py tools\v2_semantic_gap_report.py web\exporter.py` -> passed。
- 完整三窗口复验：`python tools\v2_semantic_gap_report.py --output-dir output\tools\v2_semantic_gap --json-out output\tools\v2_semantic_gap\gap_report.json --max-records 20`。

完整三窗口逐单归因：

- 报告：`output/tools/v2_semantic_gap/gap_report.json`，`schema_version=4`。
- 汇总仍为：`case_count=3`、`primary_counts={"execution_or_rejection_gap": 3}`。
- `20250301-20250331`：V2 orders=`10`，`partial_fill_with_rejected_remainder_orders=10`，`fully_filled_orders=0`，`zero_fill_rejected_orders=0`，`open_unfilled_or_skipped_orders=0`。
- `20250401-20250430`：V2 orders=`4`，`partial_fill_with_rejected_remainder_orders=4`，`fully_filled_orders=0`，`zero_fill_rejected_orders=0`，`open_unfilled_or_skipped_orders=0`。
- `20250501-20250531`：V2 orders=`12`，`partial_fill_with_rejected_remainder_orders=12`，`fully_filled_orders=0`，`zero_fill_rejected_orders=0`，`open_unfilled_or_skipped_orders=0`。

当前判断：

- 当前 V2 execution gap 不是“完全拒单导致无成交”，而是 production-style liquidity / position guard 触发的部分成交与剩余数量拒单。
- 三窗口 V2 订单数量、成交数量、拒单数量相等，原因是每张订单同时有一笔 fill 和一笔 remainder rejection；这属于 V2 order/fill/rejection 粒度与 V1 trade-segment 粒度差异。
- 下一步应沿两条线判断：一是 V2 `max_volume_fraction` / liquidity cap 默认值是否符合主项目回测口径，二是 V1-compatible rule profile 是否需要把该 guard 设为兼容模式，而不是继续改 selection 或 order proposal。

### 2.15 Liquidity Cap / V1-Compatible Rule Profile Attribution

2026-05-20 下一步目标：把 execution fill gap 从“部分成交 + 剩余拒单”继续拆到 rule profile 与 liquidity cap 配置层，判断当前差异是生产级流动性约束的 intentional upgrade，还是 root 默认替换 V1 时需要显式 V1-compatible profile。

已知事实：

- root V2 mapper 会把根配置中的参与率 / 成交量约束映射到 V2 rule profile 的 `execution.max_volume_fraction`。
- V2 production execution 会按 `max_volume_fraction` 对 bar liquidity 做容量约束，并把超过容量的剩余数量记录为 `partial_fill_volume_cap`。
- 当前三窗口中所有 V2 order 都已确认不是零成交拒单，而是部分成交；因此不能通过继续修改 entry、selection 或 order proposal 解决该差异。
- V1 当前对照使用 legacy trade-segment/vectorized 口径，可能不与 V2 production order/fill/rejection 粒度同构。

干净修复边界：

- 不在 execution simulator 内硬编码 V1 行为。
- 不为了接近 V1 结果而全局关闭 production liquidity guard。
- 不把 V1-compatible profile 伪装成默认 production profile；如需兼容，应通过显式 rule profile / profile policy 表达。
- gap report 必须输出当前 rule profile 的关键约束值，至少包括 `max_volume_fraction`，让报告本身能解释 `partial_fill_volume_cap` 的配置来源。
- 若验证需要兼容模式，应先形成可审计证据，再决定是否新增 V1-compatible rule profile，而不是在 root mapper 中散落特殊 case。

验收目标：

- `tools/v2_semantic_gap_report.py` 输出 rule profile / liquidity cap 摘要。
- 单窗口复验能说明 `partial_fill_volume_cap` 与当前 `max_volume_fraction` 的关系。
- 如引入 V1-compatible profile，必须有显式配置/模板边界和测试，不允许隐式改变 production profile。

执行结果：

- V2 rule profile 已新增显式 `execution.volume_limit_enabled` 字段，并编译到 `BrokerRuleProfile` 与 execution policy。
- root V2 mapper 现在按根配置 `[trade_constraints] enable_volume_limit` 映射 `volume_limit_enabled`；`max_participation_rate` 继续保留为启用成交量限制时的 `max_volume_fraction` 参数。
- root V2 projection 已把 `rule_profile_template_id`、`rule_volume_limit_enabled`、`rule_max_volume_fraction` 等关键规则约束写入 stage diagnostics。
- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=5`，新增 `rule_profile_summary`，并在 execution gap observation 中输出 `volume_limit_enabled` 与 `max_volume_fraction`。
- 执行层在 `volume_limit_enabled=False` 时把 bar liquidity capacity 明确视为 unbounded，同时保留 `TradabilityGuard` 的无量 / 停牌 / 涨跌停检查，不再用极大 `max_volume_fraction` 绕过 cap。

验证结果：

- `python -m pytest tests\test_rule_profile_templates.py tests\test_rule_profile_compiler.py tests\test_execution_policy.py::test_long_only_next_open_execution_policy_partial_fills_when_volume_is_capped tests\test_execution_policy.py::test_long_only_next_open_execution_policy_shares_bar_liquidity_across_same_bar_queue tests\test_execution_policy.py::test_long_only_next_open_execution_policy_can_disable_volume_capacity_limit -q -p no:cacheprovider` -> `11 passed`。
- `python -m pytest tests\test_v2_request_mapper.py tests\test_v2_semantic_gap_report_tool.py -q -p no:cacheprovider` -> `26 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_pycache_compile'; python -m py_compile projects\engine_v2\src\engine_v2\rules\models.py projects\engine_v2\src\engine_v2\rules\schema.py projects\engine_v2\src\engine_v2\rules\templates.py projects\engine_v2\src\engine_v2\rules\compiler.py projects\engine_v2\src\engine_v2\execution\simulator.py projects\engine_v2\src\engine_v2\execution\orderbook_liquidity.py app\v2_request_mapper.py tools\v2_semantic_gap_report.py` -> passed。
- 单窗口复验：`20250401-20250430` 中 `rule_profile_summary.volume_limit_enabled=False`、`max_volume_fraction=0.05`，`partial_fill_volume_cap` 不再出现；拒单改为 `insufficient_cash=1`、`partial_fill_cash_limit=1`。
- 完整三窗口复验：`python tools\v2_semantic_gap_report.py --output-dir output\tools\v2_semantic_gap --json-out output\tools\v2_semantic_gap\gap_report.json --max-records 20`。

完整三窗口 rule profile / execution 归因：

- 报告：`output/tools/v2_semantic_gap/gap_report.json`，`schema_version=5`。
- 汇总：`case_count=3`、`primary_counts={"execution_or_rejection_gap": 3}`、`category_counts={"diagnostic_metric_gap": 1, "execution_or_rejection_gap": 3, "io_skip_context": 3, "ledger_or_net_value_gap": 3}`。
- 三窗口 V2 均为 `rule_volume_limit_enabled=False`、`rule_max_volume_fraction=0.05`；`max_volume_fraction` 只是保留配置值，不再参与容量截断。
- `20250301-20250331`：V2 orders=`10`，`partial_fill_with_rejected_remainder_orders=2`，`fully_filled_orders=8`，`zero_fill_rejected_orders=0`；拒单不再含 `partial_fill_volume_cap`，剩余为 cash / position 约束。
- `20250401-20250430`：V2 orders=`4`，`partial_fill_with_rejected_remainder_orders=1`，`fully_filled_orders=2`，`zero_fill_rejected_orders=1`；拒单为 `insufficient_cash=1`、`partial_fill_cash_limit=1`。
- `20250501-20250531`：V2 orders=`12`，`partial_fill_with_rejected_remainder_orders=2`，`fully_filled_orders=4`，`zero_fill_rejected_orders=6`；拒单为 `insufficient_cash`、`no_position` 与 cash/position 剩余约束。

当前判断：

- 原先的 `partial_fill_volume_cap` 不是 production profile 必然差异，而是 root mapper 未尊重根配置 `enable_volume_limit=0` 导致的配置语义漂移；该问题已修复。
- V2 与 V1 仍存在 execution / ledger gap，但当前主因已从流动性容量 cap 转为现金账户、持仓约束、sell settlement / ledger 净值传播口径。
- 下一步不应继续改 liquidity cap；应进入 cash / position guard 与 V1 legacy slot/vectorized trade-segment 口径的归因与 profile 决策。

### 2.16 Cash / Position Guard and Ledger Attribution

2026-05-20 下一步目标：把剩余 `execution_or_rejection_gap` 从笼统的 execution guard 拆到现金约束、持仓约束、sell settlement 与 ledger / net-value 传播路径。

已知事实：

- `partial_fill_volume_cap` 已从三窗口真实数据拒单原因中消失，当前不应继续围绕 liquidity cap 做修改。
- 最新三窗口剩余拒单原因集中到 `insufficient_cash`、`partial_fill_cash_limit`、`no_position` 与 position-limit 类剩余约束。
- V1 对照仍是 legacy slot/vectorized trade-segment 口径，可能不具备 V2 production cash ledger、pending proceeds、position guard 的同构表达。

干净修复边界：

- 不关闭 V2 cash / position guard 来追求表面净值接近。
- 不把 V1 trade-segment 行数当成 V2 fill 行数的同构目标。
- gap report 必须先输出逐单现金 / 持仓 attribution，例如 order requested、filled、remaining、cash before、buying power before、position before、rejection reason、ledger tail。
- 如需要 V1-compatible profile，应显式声明哪些 production guard 在兼容模式下放宽，不能在 execution helper 内散落特殊 case。

验收目标：

- `tools/v2_semantic_gap_report.py` 能按 rejection reason 家族输出 cash / position guard summary。
- 单窗口 `20250401-20250430` 能解释为什么 volume cap 修复后仍存在 `partial_fill_cash_limit` / `insufficient_cash`。
- 三窗口报告能把下一步主因从 liquidity cap 明确推进到 cash / position / ledger 口径。

执行结果：

- V2 execution rejection metadata 已补齐统一 guard 数值：`max_cash_qty`、`max_position_qty`、`max_maintenance_qty`、`available_cash_before`、`settled_cash_before`、`pending_proceeds_before`、`buying_power_before` 等。
- root `portfolio_rejections_df` 投影已同步这些 guard 字段，避免只在 V2 内部对象里可见。
- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=6`，新增 `cash_position_guard_summary.by_guard_family` 与逐笔 guard head。
- classification observation 现在会输出 `guard_families=...`，用于直接区分 cash、position、maintenance、borrow、locate、liquidity 等家族。

验证结果：

- `python -m pytest tests\test_v2_request_mapper.py::test_rejections_frame_projects_cash_position_guard_metadata tests\test_v2_request_mapper.py::test_run_v2_session_offline_smoke_returns_root_portfolio_result tests\test_v2_semantic_gap_report_tool.py::test_cash_position_guard_summary_reports_guard_families_and_head_fields tests\test_v2_semantic_gap_report_tool.py::test_classify_semantic_gap_observation_includes_rejection_reason_counts -q -p no:cacheprovider` -> `4 passed`。
- `python -m pytest tests\test_execution_policy.py::test_long_only_next_open_execution_policy_partial_fills_when_volume_is_capped tests\test_execution_policy.py::test_long_only_next_open_execution_policy_can_disable_volume_capacity_limit -q -p no:cacheprovider` -> `2 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_pycache_compile'; python -m py_compile projects\engine_v2\src\engine_v2\execution\fill_rejections.py projects\engine_v2\src\engine_v2\execution\terminal_rejections.py app\v2_request_mapper.py tools\v2_semantic_gap_report.py` -> passed。
- 单窗口复验：`20250401-20250430` 报告为 `schema_version=6`，`guard_families=cash:insufficient_cash=1,cash:partial_fill_cash_limit=1`。
- 完整三窗口复验：`python tools\v2_semantic_gap_report.py --output-dir output\tools\v2_semantic_gap --json-out output\tools\v2_semantic_gap\gap_report.json --max-records 20`。

完整三窗口 cash / position guard 归因：

- 报告：`output/tools/v2_semantic_gap/gap_report.json`，`schema_version=6`。
- 汇总：`case_count=3`、`primary_counts={"execution_or_rejection_gap": 3}`、`category_counts={"diagnostic_metric_gap": 1, "execution_or_rejection_gap": 3, "io_skip_context": 3, "ledger_or_net_value_gap": 3}`。
- `20250301-20250331`：`cash:partial_fill_cash_limit=1`、`position:partial_fill_position_limit=1`；买入 `688386.SH` 时 `max_cash_qty=2000` 小于 requested `28900`，后续卖出同一标的时实际持仓只有 `2000`，触发 position-limit 剩余拒单。
- `20250401-20250430`：`cash:partial_fill_cash_limit=1`、`cash:insufficient_cash=1`；`688179.SH` 买入时 `max_cash_qty=72300` 小于 requested `74200`，`300765.SZ` 买入时 `max_cash_qty=0` 且 `buying_power_before=556.53`，无法满足最小手。
- `20250501-20250531`：`cash:insufficient_cash=3`、`cash:partial_fill_cash_limit=1`、`position:no_position=3`、`position:partial_fill_position_limit=1`；多笔买入完全因现金不足未建仓，后续对应卖出触发 `no_position`。

当前判断：

- 剩余 execution gap 已从 liquidity cap 进一步收敛为 V2 production cash ledger / position guard 与 V1 legacy trade-segment/vectorized 口径差异。
- 其中 `partial_fill_cash_limit -> partial_fill_position_limit` 是同一标的的因果链：先因现金只买到部分数量，后续卖出仍按策略请求量卖出，超过实际持仓的剩余数量被拒。
- 下一步应继续归因 V2 buying power / pending proceeds / settlement lag 与 V1 legacy 槽位资金口径差异，判断是否需要显式 V1-compatible cash profile，而不是关闭 position guard。

### 2.17 Buying Power / Settlement / Ledger Attribution

2026-05-20 下一步目标：把 cash / position guard 继续拆到 V2 buying power、pending proceeds、sell settlement lag 与 ledger / net-value 传播路径，解释为什么 cash guard 发生以及它如何传导到净值差异。

已知事实：

- V2 execution guard 已能解释每笔拒单的 cash / position family，但还缺少逐笔 fill 后的 cash / pending proceeds / buying power / position after 链条视图。
- `partial_fill_cash_limit` 与 `insufficient_cash` 需要结合 `settled_cash_before`、`pending_proceeds_before`、`buying_power_before`、fill cash delta 与后续 ledger snapshot 才能判断是 intentional production cash semantics，还是需要 V1-compatible cash profile。
- V1 legacy trade-segment/vectorized 口径不一定有同构 cash ledger；因此本阶段仍是归因，不直接追求数值强行相等。

干净修复边界：

- 不关闭 cash guard、position guard 或 settlement lag。
- 不把 pending proceeds 当作 settled cash 静默处理。
- 不在 Web/exporter 或 report 中反推内部状态；应优先把 V2 fill / rejection / ledger artifact 的已有 metadata 投影为稳定字段。
- 如果最终需要 V1-compatible cash profile，必须通过显式 rule profile / cash policy 表达，而不是在 accounting 或 execution helper 中散落分支。

验收目标：

- `portfolio_fills_df` 能暴露 cash / pending proceeds / buying power / position before/after 关键字段。
- `tools/v2_semantic_gap_report.py` 能输出逐单 cashflow / ledger transition summary。
- 单窗口 `20250401-20250430` 能解释 `688179.SH` 的部分成交和 `300765.SZ` 的完全现金拒单在 cash ledger 上的前后状态。

执行结果：

- root `portfolio_fills_df` 已投影 `requested_quantity`、`unfilled_quantity`、`partial_fill`、`available_cash_before`、`settled_cash_before/after`、`pending_proceeds_before/after`、`buying_power_before/after`、`position_quantity_before/after` 与 bar liquidity before/after。
- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=7`，新增 `cashflow_transition_summary`；现可在同一报告中同时查看 V2 fill cashflow、cash / position rejection guard 与 V1/V2 净值差异。
- 单窗口 `20250401-20250430` 已确认：`688056.SH` 先买入消耗初始现金，卖出后现金进入 `pending_proceeds` 并贡献 `buying_power`，随后 `688179.SH` 买入使用该 buying power 仅成交 `72300 / 74200`，剩余 `1900` 因 cash limit 拒绝；后续 `300765.SZ` 买入时 `buying_power_before=556.53`，不足一手，触发 `insufficient_cash`。

验证结果：

- `python -m pytest tests\test_v2_request_mapper.py::test_fills_frame_projects_cashflow_transition_metadata tests\test_v2_request_mapper.py::test_run_v2_session_offline_smoke_returns_root_portfolio_result tests\test_v2_semantic_gap_report_tool.py::test_cashflow_transition_summary_reports_fill_cash_chain -q -p no:cacheprovider` -> `3 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_pycache_compile'; python -m py_compile app\v2_request_mapper.py tools\v2_semantic_gap_report.py tests\test_v2_request_mapper.py tests\test_v2_semantic_gap_report_tool.py` -> passed。
- 单窗口复验：`20250401-20250430` 报告为 `schema_version=7`，cashflow head 可解释 `688056.SH -> 688179.SH -> 300765.SZ` 的 buying-power 因果链。
- 完整三窗口复验：`python tools\v2_semantic_gap_report.py --output-dir output\tools\v2_semantic_gap --json-out output\tools\v2_semantic_gap\gap_report.json --max-records 20`。

完整三窗口 buying power / ledger 归因：

- 报告：`output/tools/v2_semantic_gap/gap_report.json`，`schema_version=7`。
- 汇总：`case_count=3`、`primary_counts={"execution_or_rejection_gap": 3}`、`category_counts={"diagnostic_metric_gap": 1, "execution_or_rejection_gap": 3, "io_skip_context": 3, "ledger_or_net_value_gap": 3}`。
- `20250301-20250331`：cashflow rows=`10`，guard families=`cash:partial_fill_cash_limit=1,position:partial_fill_position_limit=1`。
- `20250401-20250430`：cashflow rows=`3`，guard families=`cash:insufficient_cash=1,cash:partial_fill_cash_limit=1`；`688056.SH` 卖出后 `settled_cash` 保持 `1089.36`，`pending_proceeds` 增至 `972680.26`，`buying_power` 增至 `973769.62`；`688179.SH` 买入后 `buying_power` 仅剩 `556.53`。
- `20250501-20250531`：cashflow rows=`6`，guard families=`cash:insufficient_cash=3,cash:partial_fill_cash_limit=1,position:no_position=3,position:partial_fill_position_limit=1`。

当前判断：

- V2 当前执行的是显式 production cash ledger：卖出回款先进入 pending proceeds，按当前 cash policy 贡献 buying power，但不静默等同于 settled cash。
- 剩余 V1/V2 差异不是 entry、TopN、order proposal 或 liquidity cap 问题，而是 V2 production cash ledger / settlement / position guard 与 V1 legacy slot/vectorized trade-segment 口径之间的语义差异。
- 下一步应决策显式 V1-compatible cash profile 或调整 root portfolio sizing，使订单尺寸以真实 buying power / lot / pending proceeds 语义生成；不应通过关闭 cash guard、position guard 或 settlement lag 来追求表面净值接近。

### 2.18 Production Buying-Power-Aware Portfolio Sizing

2026-05-20 下一步目标：取消隐式兼容倾向，采用最干净方案，把 V2 root portfolio sizing 调整到 production cash ledger / buying power / lot 语义下，减少明显无法成交的超额订单进入 execution。

本阶段决策：

- 不新增“静默 V1-compatible cash profile”。
- 不关闭 cash guard、position guard、settlement lag 或 pending proceeds 语义。
- 不在 report、Web exporter 或 root mapper 中反向修改订单尺寸。
- portfolio policy 可以生成订单 proposal，但 proposal 的数量必须基于当时可解释的 production buying power、已持仓、lot size 与同日候选分配规则。

干净修复边界：

- 在 V2 portfolio 层显式建模 sizing 预算，而不是让 execution 每次通过 cash rejection 修正 portfolio 的过量请求。
- execution 仍保留最终 guard，处理价格滑点、流动性、并发订单、成交价与会计状态变化造成的 residual partial fill / rejection。
- root-side V1 TopN / precheck adapter 只负责选择 date+symbol，不负责资金账户语义。
- 所有 sizing 决策必须在订单 metadata / diagnostics 中可审计，避免未来无法解释订单为何缩量或跳过。

验收目标：

- `TopNEqualWeightPortfolioPolicy` 或其同层 sizing 组件能按 production buying power 和 lot size 生成 buy order quantity。
- 对同一交易日多个 entry，资金分配顺序和预算消耗明确，不依赖 execution rejection 作为常规 sizing 机制。
- 单窗口 `20250401-20250430` 中 `688179.SH` 请求数量应从 `74200` 收敛到可用 buying power 可承受的 lot 数，后续 `300765.SZ` 若资金不足，应在 portfolio sizing 阶段形成可解释 skip / zero proposal，而不是 execution `insufficient_cash` 才暴露。
- 三窗口报告应显示 cash rejection 明显减少；如仍存在 rejection，应由执行价、流动性、实际 ledger 变动或 position guard 的真实 residual 引起。

执行结果：

- `TopNEqualWeightPortfolioPolicy` 已改为维护 production-style sizing cash state：按估算 execution date 滚动 `settled_cash` / `pending_proceeds`，卖出 proposal 形成 pending proceeds，买入 proposal 消耗 buying power。
- root `portfolio_orders_df` 已投影 `sizing_cash_date`、`sizing_settled_cash_before/after`、`sizing_pending_proceeds_before/after`、`sizing_buying_power_before/after`。
- `tools/v2_semantic_gap_report.py` 已升级到 `schema_version=8`，orders summary 暴露 sizing cash state，并新增 `portfolio_sizing_gap` 分类：当 V1 TopN 与 V2 entry intents 已对齐，但 V2 因 portfolio sizing 资金不足跳过 selected entry 时，不再误报普通 `order_generation_gap`。
- 本轮未新增 V1-compatible cash profile，也未关闭 cash / position / settlement guard。

验证结果：

- `python -m pytest tests\test_portfolio_policy.py tests\test_runner_pipeline.py -q -p no:cacheprovider` -> `16 passed`。
- `python -m pytest tests\test_v2_request_mapper.py tests\test_v2_semantic_gap_report_tool.py -q -p no:cacheprovider` -> `31 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_pycache_compile'; python -m py_compile projects\engine_v2\src\engine_v2\portfolio\order_builder.py projects\engine_v2\tests\test_portfolio_policy.py app\v2_request_mapper.py tools\v2_semantic_gap_report.py tests\test_v2_request_mapper.py` -> passed。
- 单窗口复验：`20250401-20250430` 报告为 `schema_version=8`，primary=`portfolio_sizing_gap`。
- 完整三窗口复验：`python tools\v2_semantic_gap_report.py --output-dir output\tools\v2_semantic_gap --json-out output\tools\v2_semantic_gap\gap_report.json --max-records 20`。

完整三窗口 production sizing 归因：

- 报告：`output/tools/v2_semantic_gap/gap_report.json`，`schema_version=8`。
- 汇总：`case_count=3`、`primary_counts={"portfolio_sizing_gap": 3}`、`category_counts={"diagnostic_metric_gap": 2, "execution_or_rejection_gap": 3, "io_skip_context": 3, "ledger_or_net_value_gap": 3, "portfolio_sizing_gap": 3}`。
- `20250301-20250331`：V2 对 `688386.SH` 在 portfolio 阶段因 `insufficient_cash` 跳过；代表订单 `688655.SH` 买入已按 sizing buying power `1069841.30` 生成 `66800` 股并完整成交。
- `20250401-20250430`：`688179.SH` 请求已从旧的 `74200` 收敛为 `72300`，完整成交；`300765.SZ` 在 portfolio 阶段因 `insufficient_cash` 跳过，原因可由 `sizing_buying_power_after=556.53` 解释。
- `20250501-20250531`：`300923.SZ`、`301008.SZ`、`301066.SZ`、`301070.SZ` 均在 portfolio 阶段因 `insufficient_cash` 跳过；不再依赖 execution zero-fill cash rejection 作为常规 sizing 机制。

当前判断：

- 本轮已把“明显资金不足仍下单”的问题从 execution guard 前移到 portfolio sizing，并保留完整 sizing cash evidence。
- 剩余 primary 变为 `portfolio_sizing_gap`，表示 V2 production sizing 与 V1 legacy TopN/trade-segment 槽位资金口径仍不同；这是更清晰的语义差异，不是 entry / selection / liquidity / execution cash guard 问题。
- 下一步如果目标是继续靠近 V1 数值，应设计显式 legacy slot-sizing policy；如果目标是 V2 production engine cutover，应接受该 sizing 差异并把 V1 parity 冻结范围限定为 selection/order evidence，而不是 legacy 槽位资金净值。

### 2.19 Portfolio Sizing Correctness Bugfix and Interleaved Runner Target

2026-05-20 代码审查确认：当前 V2 主路径仍是一次性生成全期 orders，再统一 execution/accounting；这会让 portfolio sizing 基于估算 cash / position state，而不是实际成交后的 ledger state。

本阶段先修可独立落地的 correctness bug：

- `context.cash=0` 不能被误当成“未提供现金”并回退到 `initial_cash`。
- margin buying power 不能在 sizing metadata 中伪装成 settled cash。
- gap report 的 `portfolio_sizing_gap` 分类不能依赖 `rejections_summary.head` 样本，否则 `max_records` 会影响分类。

执行结果：

- `PortfolioContext.cash` 已改为 `float | None`；`None` 表示未提供现金并使用 `RunSpec.initial_cash`，显式 `0.0` 表示真实零现金，不再触发回退。
- `TopNEqualWeightPortfolioPolicy` 的 sizing state 已拆分 `settled_cash` / `pending_proceeds` / `margin_headroom` / `margin_debt`；margin headroom 不再写入 settled cash，卖出回款结算时会先偿还 sizing margin debt 并恢复 headroom。
- root `portfolio_orders_df` 与 gap report orders summary 已新增 `sizing_margin_headroom_before/after`、`sizing_margin_debt_before/after`。
- `rejections_summary` 已新增完整 `portfolio_sizing_skip_keys`，`portfolio_sizing_gap` 分类改为读取完整 key 集合；`head` 只保留为展示样本，不再影响分类。
- 已补测试覆盖显式零现金、margin buffer / debt metadata、卖出回款恢复 sizing margin headroom、root sizing 字段投影与 `max_records` 无关的 portfolio sizing gap 分类。

结构目标：

- 最干净的长期修复是按交易日 interleaved pipeline：当日 intents -> portfolio sizing -> execution -> accounting ledger -> 下一交易日继续 sizing。
- 不在 root mapper/report 中补临时兼容。
- 不通过关闭 execution/accounting guard 掩盖 portfolio sizing 与真实 ledger 的偏差。
- interleaved runner 必须作为清晰运行边界落地，不把循环状态散落进现有 runner。

### 2.20 Interleaved Runner First Stage

2026-05-20 下一步执行目标：新增独立 interleaved runner 首阶段，让组合层按交易日读取上一阶段真实 execution / accounting 结果后再生成下一批订单。

本阶段要解决的问题：

- 当前 `run_backtest_v2()` 是批处理 runner：全期 intents -> 全期 orders -> execution -> accounting。
- 该结构下 portfolio sizing 只能估算跨日 cash / position，无法在下一交易日拿到真实 fill、partial fill、cash settlement、position guard 之后的 ledger state。
- V2 的长期目标是“交易规则可自定义、可模板化、可由 AI 生成”，因此规则执行面必须允许按真实状态逐日决策，而不是只支持一次性离线 sizing。

干净实现边界：

- 新增独立 API：`run_backtest_v2_interleaved()`。
- 不改变现有 `run_backtest_v2()` 默认语义，避免把新循环状态混入旧批处理 runner。
- 第一阶段只承诺 long-only / daily / `NEXT_OPEN` / 当前 portfolio policy 可运行。
- 策略 intents 第一阶段仍通过现有批量 `Strategy.generate_intents()` 生成后按 `trade_date` 分组；后续如需状态感知策略，再新增清晰的 daily strategy 协议。
- 每个交易日开始前，runner 使用截至该日的已确认 orders / fills / rejections 重放 execution + accounting 前缀，提取 `PortfolioContext.cash`、`existing_positions`、`pending_proceeds` 与 ledger metadata，再调用 portfolio policy。
- 执行和账本仍由现有 `ExecutionPolicy` / `AccountingPolicy` 负责；runner 不复制成交、结算或估值逻辑。
- 因现有 execution/accounting 还是批处理协议，首阶段允许通过截断 market data + 前缀重放形成权威上下文；后续性能优化应升级为增量 execution/accounting state 协议，而不是在 runner 中写第二套成交账本。

验收目标：

- 单元测试证明第二个交易日的 portfolio context 能看到第一天订单真实成交后的 cash 与 positions。
- `PortfolioContext` 能显式携带 pending proceeds，不再只能用 `cash` 表达资金状态。
- `run_backtest_v2_interleaved()` 返回标准 `RunResult`，orders / fills / rejections / ledger / diagnostics 与现有 runner 结果对象同构。
- API 暴露清晰，不作为 root 默认入口切换的隐式行为。

执行结果：

- 新增 `engine_v2.api.interleaved_runner.run_backtest_v2_interleaved()`，并从 `engine_v2` / `engine_v2.api` public surface 导出。
- 新增 `engine_v2.api.pipeline` 共享 execution/accounting/result 构建 helper，旧 `run_backtest_v2()` 与 interleaved runner 共用同一套 execution/accounting/analytics 收尾逻辑，避免两条 runner 分叉漂移。
- `PortfolioContext` 已新增 `pending_proceeds`、`margin_headroom`、`margin_debt`，portfolio sizing 可从真实 ledger context 初始化资金状态。
- `run_backtest_v2_interleaved()` 首阶段采用“按交易日 portfolio construction + 截断 market data 的 execution/accounting 前缀重放”取得权威上下文；后续性能优化目标仍是增量 execution/accounting state 协议。
- 新增 `tests/test_interleaved_runner.py`，证明第二个交易日 portfolio context 能看到第一天订单 next-open 成交后的 `cash=900` 与 `AAA.SZ quantity=10`。

验证结果：

- `python -m pytest tests\test_interleaved_runner.py tests\test_portfolio_policy.py tests\test_runner_pipeline.py -q -p no:cacheprovider` -> `23 passed`。
- `python -m pytest tests\test_production_runtime.py tests\test_production_request_builder.py tests\test_rule_profile_compiler.py tests\test_rule_profile_templates.py -q -p no:cacheprovider` -> `28 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_pycache_compile'; python -m py_compile src\engine_v2\api\pipeline.py src\engine_v2\api\runner.py src\engine_v2\api\interleaved_runner.py src\engine_v2\portfolio\context.py src\engine_v2\portfolio\order_builder.py tests\test_interleaved_runner.py tests\test_portfolio_policy.py` -> passed。
- `git diff --check` -> passed，只有既有 CRLF 提示。

### 2.21 Production Runner Mode Explicit Wiring

2026-05-20 下一步目标：把 interleaved runner 接入 production runtime 的显式选择面，但不切换默认路径。

干净实现边界：

- `ProductionRuntimeRequest` 新增 `runner_mode`，允许值只为 `batch` / `interleaved`。
- 默认值必须保持 `batch`，确保当前 root 默认入口行为不因新增 runner 改变。
- `run_production_runtime()` 根据 `runner_mode` 分发到 `run_backtest_v2()` 或 `run_backtest_v2_interleaved()`。
- `build_production_engine_request()` 只构建统一 `EngineRequest`，不直接执行 runner。
- `runner_mode` 必须写入 `EngineRequest.metadata` 与 rollout observability audit，方便后续真实数据报告区分运行边界。
- request builder 可以显式传入 runner mode，但不能把 interleaved 设成隐式默认。

验收目标：

- 默认 production runtime 仍产出 `engine_v2:` run id。
- 显式 `runner_mode=interleaved` 产出 `engine_v2_interleaved:` run id。
- 非法 runner mode 在 production runtime 边界被拒绝。
- request builder evidence 暴露 runner mode，且默认仍为 `batch`。

执行结果：

- `ProductionRuntimeRequest.runner_mode` 已落地，默认值为 `batch`。
- production runtime 显式支持 `batch` / `interleaved` 两种 runner mode，并通过 `PRODUCTION_RUNNER_MODES` 暴露允许值。
- `run_production_runtime()` 根据 runner mode 分发到 `run_backtest_v2()` 或 `run_backtest_v2_interleaved()`。
- `EngineRequest.metadata["production_runner_mode"]` 与 observability `audit_artifacts["runner_mode"]` 已记录实际 runner mode。
- `ProductionRequestDraftInput.runner_mode` 已接入 request builder，draft evidence 会输出 runner mode。
- `engine_v2.adapters` 与 `engine_v2.adapters.production` 已导出 `PRODUCTION_RUNNER_MODE_BATCH`、`PRODUCTION_RUNNER_MODE_INTERLEAVED`、`PRODUCTION_RUNNER_MODES`。

验证结果：

- `python -m pytest tests\test_production_runtime.py tests\test_production_request_builder.py tests\test_interleaved_runner.py -q -p no:cacheprovider` -> `22 passed`。
- `python -m pytest tests\test_rule_profile_approval_flow.py tests\test_rule_profile_compiler.py tests\test_rule_profile_templates.py -q -p no:cacheprovider` -> `15 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_pycache_compile'; python -m py_compile src\engine_v2\adapters\production\runtime.py src\engine_v2\adapters\production\request_builder.py src\engine_v2\adapters\production\__init__.py src\engine_v2\adapters\__init__.py tests\test_production_runtime.py tests\test_production_request_builder.py` -> passed。
- `git diff --check` -> passed，只有既有 CRLF 提示。

### 2.22 Root Runner Mode Opt-in Wiring

2026-05-20 下一步目标：把 production `runner_mode=batch|interleaved` 接到根项目显式配置/覆盖入口，但根项目默认仍保持 `batch`。

干净实现边界：

- 根项目新增唯一配置入口：`[run] v2_runner_mode=batch|interleaved`，环境变量覆盖为 `RUN_V2_RUNNER_MODE`。
- 默认值必须保持 `batch`；`interleaved` 只允许显式 opt-in，不允许隐式切换 root 默认路径。
- root V2 mapper 必须在构造 `ProductionRuntimeRequest` 时传入解析后的 runner mode，并把该值写入 root metadata / analytics metadata，方便 run artifact 与 semantic gap 报告归因。
- 非法 runner mode 必须在 root 配置/mapper 边界失败，不能延迟到下游 runner 才暴露。
- 本变更只接通选择面，不改变当前 V2 默认回测语义，也不宣称 full parity 已冻结。

验收目标：

- 未配置时 root V2 request 的 `runner_mode` 为 `batch`。
- `[run] v2_runner_mode=interleaved` 或 `RUN_V2_RUNNER_MODE=interleaved` 时，root V2 request 显式进入 interleaved production runner。
- 非法值返回 `ConfigurationError`。
- 根配置缓存跟踪 `RUN_V2_RUNNER_MODE`，环境变量变化可以触发配置刷新。

执行结果：

- `RunConfig` / `build_run()` / `config.ini` 已新增 `v2_runner_mode`，默认 `batch`。
- `RUN_V2_RUNNER_MODE` 已纳入配置缓存 env fingerprint 追踪。
- root V2 mapper 已在构造 `ProductionRuntimeRequest` 时传入解析后的 runner mode，并在 request metadata、analytics metadata、stage diagnostics 中暴露 `root_v2_runner_mode` / `production_runner_mode`。
- root mapper 边界新增 `resolve_v2_runner_mode()`，非法值提前以 `ConfigurationError` 失败。
- root `config.ini` 默认引擎保持 `engine=v2`，V1 rollback 仍通过 `RUN_ENGINE=v1` 或 `[run] engine=v1` 显式触发。

验证结果：

- `$env:PYTHONPYCACHEPREFIX='D:\tmp\root_v2_runner_pycache'; python -m pytest tests\test_v2_request_mapper.py tests\test_config_sections.py tests\test_config_overrides.py -q -p no:cacheprovider` -> `50 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\root_v2_runner_pycache_compile'; python -m py_compile config\models.py config\sections_runtime.py config\config_cache.py config\overrides.py app\v2_request_mapper.py tests\test_config_sections.py tests\test_config_overrides.py tests\test_v2_request_mapper.py` -> passed。

### 2.23 Root Batch vs Interleaved Real-data Probe

2026-05-20 下一步目标：用同一 root V2 入口分别运行 `batch` 与 `interleaved`，形成真实数据验收探针，判断 interleaved 是否可以进入 production-sizing acceptance。

干净实现边界：

- 不新增临时对比脚本；优先复用 `tools/v2_real_acceptance_matrix.py` 与 `tools/v2_semantic_gap_report.py` 的固定口径。
- 两组运行只允许改变 `RUN_V2_RUNNER_MODE` / `[run] v2_runner_mode`，其他窗口、策略、成本、规则与数据入口保持一致。
- 验收报告至少记录：最终净值、最大回撤、订单/成交/拒单数量、持仓数量分布、cash / pending proceeds / buying power 关键差异、耗时。
- 若真实数据源不可用，必须记录阻塞原因，不用离线 smoke 冒充真实验收。
- 本探针只判断是否进入下一阶段 acceptance，不把 interleaved 切为默认。

验收目标：

- `batch` 与 `interleaved` 都能通过 root V2 真实数据入口完成同一窗口回测。
- 输出能明确显示两者差异主要来自组合 sizing 时读取 execution/accounting 状态的时点不同。
- 若 interleaved 结果稳定且诊断完整，下一步进入 production-sizing acceptance；否则先修 interleaved correctness 或 observability。

执行结果：

- 单窗口 semantic gap 探针已完成：`20250401:20250430` 下 `batch` 与 `interleaved` 均完成 root V2 + V1 对照，primary 仍为 `portfolio_sizing_gap`。
- 三窗口纯 V2 矩阵已完成：`20250301-20250331`、`20250401-20250430`、`20250501-20250531` 下 `batch` 与 `interleaved` 的 V2 run 均为 `completed`；矩阵命令退出码为 1 是因为本次显式使用 `--engines v2` 省略 V1，对工具而言属于 `incomplete_matrix`，不是 V2 运行失败。
- root metadata / stage diagnostics 已确认分别记录 `root_v2_runner_mode=batch|interleaved` 与 `production_runner_mode=batch|interleaved`。

真实数据对比：

| window | batch final / dd | interleaved final / dd | delta | batch counts | interleaved counts | elapsed delta |
| --- | --- | --- | --- | --- | --- | --- |
| `20250301-20250331` | `1.243548403037` / `0.012289344288` | `1.243548403037` / `0.012289344288` | final `0.000000000000` / dd `0.000000000000` | orders=8, fills=8, rej=1, skip=6 | orders=8, fills=8, rej=1, skip=6 | `+52.265s` |
| `20250401-20250430` | `1.000465526596` / `0.054807439579` | `1.000465526596` / `0.054807439579` | final `0.000000000000` / dd `0.000000000000` | orders=3, fills=3, rej=1, skip=2 | orders=3, fills=3, rej=1, skip=2 | `+147.691s` |
| `20250501-20250531` | `1.068904518397` / `0.068798154277` | `1.068904518397` / `0.068798154277` | final `0.000000000000` / dd `0.000000000000` | orders=4, fills=4, rej=4, skip=2 | orders=4, fills=4, rej=4, skip=2 | `+125.238s` |

持仓 / cash 观察：

- `20250301-20250331`：两者 `max_active_positions=2`、`final_active_positions=1`，持仓路径均为 `2025-03-04:1, 2025-03-04:2, 2025-03-06:1, 2025-03-06:0, 2025-03-13:1`，最终 `settled_cash=186.101960`、`pending_proceeds=0`、`buying_power=186.101960`。
- `20250401-20250430`：两者 `max_active_positions=1`、`final_active_positions=1`，持仓路径均为 `2025-04-24:1, 2025-04-28:0, 2025-04-28:1`，最终 `settled_cash=0`、`pending_proceeds=556.526596`、`buying_power=556.526596`。
- `20250501-20250531`：两者 `max_active_positions=1`、`final_active_positions=0`，持仓路径均为 `2025-05-12:1, 2025-05-19:0, 2025-05-22:1, 2025-05-27:0`，最终 `settled_cash=3985.288375`、`pending_proceeds=1064919.230022`、`buying_power=1068904.518397`。

结论：

- 当前真实数据三窗口没有触发 `batch` 与 `interleaved` 的行为差异；现有 production portfolio sizing 已通过 pending proceeds / buying power 语义在这些窗口中得到同样资金状态。
- `interleaved` 当前主要成本是性能，三窗口分别增加约 `52s`、`148s`、`125s`，不适合作为默认 root runner。
- 暂不进入 production-sizing acceptance，也不切默认；下一步应先补 first-class daily holdings / cash-state observability，并补一个能强制触发“前一日 execution/accounting 状态影响下一日 sizing”的 acceptance case，再决定 interleaved 是否进入 acceptance。

验证命令与报告：

- `$env:RUN_V2_RUNNER_MODE='batch'; python tools\v2_semantic_gap_report.py --window 20250401:20250430 --output-dir output\tools\v2_runner_mode_probe_batch --json-out output\tools\v2_runner_mode_probe_batch\gap_report.json --max-records 20` -> completed，primary=`portfolio_sizing_gap`。
- `$env:RUN_V2_RUNNER_MODE='interleaved'; python tools\v2_semantic_gap_report.py --window 20250401:20250430 --output-dir output\tools\v2_runner_mode_probe_interleaved --json-out output\tools\v2_runner_mode_probe_interleaved\gap_report.json --max-records 20` -> completed，primary=`portfolio_sizing_gap`。
- `$env:RUN_V2_RUNNER_MODE='batch'; python tools\v2_real_acceptance_matrix.py --engines v2 --output-dir output\tools\v2_runner_mode_matrix_batch --json-out output\tools\v2_runner_mode_matrix_batch\matrix.json` -> V2 runs completed；process exit `1` due to intentional no-V1 incomplete matrix.
- `$env:RUN_V2_RUNNER_MODE='interleaved'; python tools\v2_real_acceptance_matrix.py --engines v2 --output-dir output\tools\v2_runner_mode_matrix_interleaved --json-out output\tools\v2_runner_mode_matrix_interleaved\matrix.json` -> V2 runs completed；process exit `1` due to intentional no-V1 incomplete matrix.

### 2.24 First-class Holdings / Cash-state Observability

2026-05-20 下一步目标：补齐 root V2 投影的一等 daily holdings / cash-state observability，让 batch/interleaved acceptance 不再依赖从 fill samples 人工推断持仓与资金状态。

干净实现边界：

- 不新增临时探针脚本；在 root V2 result projection 与现有 diagnostics / semantic gap report 中补正式字段。
- daily holdings / cash-state 必须来自 V2 `RunResult` 的 ledger / fills / request，不从日志文本或矩阵 JSON 反推。
- 输出至少包含：每日 active position count、持仓 symbol 列表、settled cash、pending proceeds、buying power、position value、equity / net value。
- 字段必须进入 `PortfolioStageResult.diagnostics` 或现有 diagnostic report / semantic gap evidence 的稳定位置，方便 Web / acceptance / 文档复用。
- 需要覆盖空持仓日、同日卖出再买入、run-end pending proceeds 三类状态。
- 本轮只补 observability，不改变交易语义。

验收目标：

- root V2 offline smoke 能直接读到 holdings/cash-state diagnostics。
- semantic gap report 能输出 holdings/cash-state summary，而不是只输出 fills head。
- batch/interleaved acceptance 可用同一字段对比持仓数量与现金状态。

执行结果：

- root `PortfolioStageResult` 新增 `portfolio_daily_state_df` 一等 stage artifact，`PortfolioArtifacts` / `PortfolioRunResult` 新增 `portfolio_daily_state_df_or_none()` 访问器。
- root V2 result projection 现在从 V2 `RunResult.ledger` + `fills` + `request.run_spec.initial_cash` 派生 daily state，不从日志或报告反推。
- daily state 输出字段覆盖 `trade_date`、`active_position_count`、`active_symbols`、`settled_cash`、`available_cash`、`blocked_cash`、`pending_proceeds`、`buying_power`、`position_value`、`equity`、`sum_net_value` 等关键状态。
- 持仓状态按 fills 驱动，并跨无成交交易日延续；已覆盖买入后无成交日仍保持 active position、卖出后归零的回归用例。
- `backtest/stage_outputs.py` 只要收到 `portfolio_daily_state_df` 就写出 `net_value_unique_date/portfolio_daily_state.csv`，不再把该观测产物绑死在 root `[portfolio] engine=broker|slot_broker` 分支上。
- `backtest/diagnostics.py` 已在诊断报告中暴露 `portfolio_daily_state_head`；root V2 stage diagnostics 暴露 `daily_state_summary` / `daily_state_head`；`tools/v2_semantic_gap_report.py` 暴露 `daily_state_summary`，并包含 `unique_active_symbols`、期末持仓、settled / pending / buying power / equity 与 run-end pending proceeds 判断。

真实数据验证：

- 命令：`$env:RUN_V2_RUNNER_MODE='batch'; python tools\v2_semantic_gap_report.py --window 20250401:20250430 --output-dir output\tools\v2_daily_state_probe_batch --json-out output\tools\v2_daily_state_probe_batch\gap_report.json --max-records 5`
- 结果：V2 与 V1 均 `completed`，primary 仍为 `portfolio_sizing_gap`。
- V2 `daily_state_summary`：`available=true`、`rows=21`、`max_active_position_count=1`、`final_active_position_count=1`、`final_active_symbols=688179.SH`、`final_settled_cash=556.5265963500133`、`final_pending_proceeds=0`、`final_buying_power=556.5265963500133`、`final_equity=1000465.52659635`、`run_end_pending_proceeds=false`。

验证命令：

- `$env:PYTHONPYCACHEPREFIX='D:\tmp\root_v2_daily_state_pycache'; python -m pytest tests\test_v2_request_mapper.py tests\test_result_accessors.py tests\test_stage_output_writer.py tests\test_backtest_diagnostics.py tests\test_v2_semantic_gap_report_tool.py tests\test_runtime_cache_boundaries.py -q -p no:cacheprovider` -> `70 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\root_v2_daily_state_pycache_compile'; python -m py_compile backtest\results.py backtest\stage_outputs.py backtest\diagnostics.py app\v2_request_mapper.py tools\v2_semantic_gap_report.py tests\test_v2_request_mapper.py tests\test_result_accessors.py tests\test_stage_output_writer.py tests\test_backtest_diagnostics.py tests\test_v2_semantic_gap_report_tool.py tests\test_runtime_cache_boundaries.py` -> passed。

当前判断：

- holdings / cash-state observability 已成为 root V2 的正式产物，可用于 Web、acceptance 与后续 batch/interleaved 对比。
- 本轮未改变交易语义；V1/V2 差异主因仍是 production portfolio sizing 与 V1 legacy trade-segment/vectorized 槽位资金口径差异。
- 下一步应补一个明确触发“前一日 execution/accounting 状态影响下一日 sizing”的 acceptance case，再决定是否继续推进 interleaved acceptance；不应因观测字段已补齐而直接切换默认 runner。

### 2.25 Ledger-state-driven Sizing Acceptance Case

2026-05-20 下一步目标：新增一个最小但确定的 production runtime acceptance case，显式触发“前一日 execution/accounting 结果改变下一交易日 sizing”的场景，用来判断 `interleaved` 是否真的承接了 daily ledger state，而不是只与 `batch` 在普通真实窗口上偶然一致。

干净实现边界：

- 不在 root 真实数据工具里硬编码股票或日期制造特例；优先在 `projects/engine_v2/tests/` 中用内存 market data 构造可复现 case。
- 不通过修改 execution guard 或关闭资金约束让结果接近；case 必须读取真实 execution/accounting 后形成的 cash / pending proceeds / buying power。
- `batch` 与 `interleaved` 使用同一个 `ProductionRuntimeRequest`，只改变 `runner_mode`。
- 验证重点不是最终收益接近，而是下一日 entry sizing metadata 是否读取到前一日真实 ledger state。
- 若现有 `interleaved` runner 不能表达该语义，优先修 runner / context 边界，而不是在测试中跳过。

验收目标：

- case 中第 1 日卖出或买入后的 ledger state 会改变第 2 日 sizing 可用资金。
- `interleaved` 的第 2 日订单 metadata 必须体现前一日 ledger state，例如 `sizing_settled_cash_before` / `sizing_pending_proceeds_before` / `sizing_buying_power_before`。
- `batch` 可作为对照：若它仍使用 upfront sizing projection，可明确记录差异；若两者一致，也必须证明一致是因为都读取了同一状态，而不是 case 没有触发状态依赖。
- 该 acceptance 必须进入自动化测试，并在文档中记录验证命令与结论。

执行结果：

- 新增 production-level 自动化验收：`tests/test_production_runtime.py::test_interleaved_production_runtime_feeds_prior_ledger_state_into_next_day_sizing`。
- case 使用同一个 `ProductionRuntimeRequest`，只切换 `runner_mode=batch|interleaved`；输入为 D1 `AAA.SZ` entry、D2 `BBB.SZ` entry，D1 执行日 ask volume 只允许 `AAA.SZ` 部分成交 `10` 股。
- `batch` 结果：只生成 `AAA.SZ` 订单；`BBB.SZ` 在 portfolio sizing 阶段被 `insufficient_cash` 拒绝，`sizing_buying_power_before=0.0`，证明 upfront sizing 已在 D1 预先消耗完整预算。
- `interleaved` 结果：生成 `AAA.SZ` 与 `BBB.SZ` 两笔订单；D1 实际成交 `AAA.SZ=10` 后，D2 sizing 读取前缀 ledger 的真实现金状态，`BBB.SZ` 订单 metadata 为 `sizing_settled_cash_before=900.0`、`sizing_pending_proceeds_before=0.0`、`sizing_buying_power_before=900.0`、`active_position_count_before=1`，最终 `BBB.SZ` 成交 `90` 股。
- 当前结论：现有 `run_backtest_v2_interleaved()` 已具备“前一日 execution/accounting state -> 下一日 sizing”的能力；本轮无需修改 runtime 语义，只补齐 production acceptance 覆盖。

验证命令：

- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_state_sizing_pycache'; python -m pytest tests\test_production_runtime.py::test_interleaved_production_runtime_feeds_prior_ledger_state_into_next_day_sizing -q -p no:cacheprovider` -> `1 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_state_sizing_pycache'; python -m pytest tests\test_production_runtime.py tests\test_interleaved_runner.py tests\test_portfolio_policy.py -q -p no:cacheprovider` -> `35 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_state_sizing_compile'; python -m py_compile src\engine_v2\api\interleaved_runner.py src\engine_v2\api\runner.py src\engine_v2\portfolio\order_builder.py src\engine_v2\portfolio\position_limits.py src\engine_v2\adapters\production\runtime.py tests\test_production_runtime.py tests\test_interleaved_runner.py tests\test_portfolio_policy.py` -> passed。

当前判断：

- `interleaved` 的功能价值已被最小 production acceptance 明确证明：它能消除 batch upfront sizing 对后续交易日真实 cash state 的盲点。
- 这不改变默认策略：真实三窗口探针显示 interleaved 明显更慢，因此默认仍应保持 `batch`。
- 下一步若继续推进 interleaved，应先做性能剖析与增量 prefix evaluation 优化；若目标是根项目稳定生产，则继续保持 batch 默认，并把 interleaved 作为显式 opt-in acceptance / debug mode。

### 2.26 Interleaved Prefix Evaluation Performance Optimization

2026-05-20 下一步目标：对 `run_backtest_v2_interleaved()` 做性能剖析与首轮增量 prefix evaluation 优化，降低真实窗口中 interleaved 因每日重复全量 prefix execution/accounting 带来的开销。

已知慢点：

- 当前 interleaved 每个交易日都会调用 `_build_context_for_date()`。
- `_build_context_for_date()` 每次都会 `_truncate_market_data()`，并对截至当日的全部 `orders` / `portfolio_rejections` 重新执行 `evaluate_orders()`。
- 在长窗口、宽 universe、订单逐步增长时，这会形成近似 `O(days * symbols * rows)` 的行情裁剪成本和 `O(days * orders)` 的重复 execution/accounting 成本。

干净实现边界：

- 不改变 execution/accounting 语义，不引入和 batch 不一致的账本简化模型。
- 不用测试专用快捷路径，不通过关闭 liquidity / tradability / cash guard 提速。
- 首轮优先做低风险增量：当某个交易日没有新增 orders / portfolio rejections 时，复用上一次 prefix evaluation；当有新增订单时仍调用权威 `evaluate_orders()`。
- 后续如继续优化，再考虑真正的 incremental execution/accounting state machine；不在本轮把 execution policy 拆成半成品状态机。
- 优化必须保留 `context_source=execution_accounting_prefix` 与 daily ledger metadata 的可审计性。

验收目标：

- 自动化测试覆盖：无新增订单日不重复调用 prefix evaluation；有新增订单日仍刷新 evaluation。
- interleaved production acceptance 语义保持不变，尤其 2.25 的 ledger-state-driven sizing case 必须继续通过。
- 文档记录优化前后的机制结论与验证命令。

执行结果：

- `run_backtest_v2_interleaved()` 新增 `_PrefixEvaluationCache`，按交易日循环构造 context 时记录 prefix evaluation 的 `order_count`、`portfolio_rejection_count`、refresh / reuse 计数与最近 evaluation。
- `_build_context_for_date()` 改为通过 `_evaluate_prefix_for_context()` 获取 prefix evaluation；当订单数与 portfolio rejection 数未变化，并且前缀状态可安全复用时，跳过 `_truncate_market_data()` 与 `evaluate_orders()` 重跑。
- context metadata 新增 `context_prefix_evaluation_reused`、`context_prefix_evaluation_refresh_count`、`context_prefix_evaluation_reuse_count`，用于观测优化是否命中。
- 为避免隐性账本漂移，复用条件保守限制为：无 GTC orders、latest snapshot 无 `blocked_cash`、无 `pending_proceeds`、无 `margin_loan`、positions_end 不含非 long 持仓。否则即使无新增订单也强制刷新。
- 本轮没有改 execution/accounting 语义，也没有引入测试专用快捷路径；有新增订单/拒单的交易日仍调用权威 `evaluate_orders()`。

验证结果：

- `tests/test_interleaved_runner.py` 已覆盖无新增订单日复用：D1 生成订单、D2 刷新 prefix、D3 无新增订单且无 time-dependent state 时复用，metadata 为 `refresh_count=2`、`reuse_count=1`。
- `tests/test_interleaved_runner.py` 已覆盖复用防护：`blocked_cash`、`pending_proceeds`、`margin_loan`、GTC order 均禁止复用。
- 2.25 的 production-level ledger-state sizing acceptance 继续通过，证明优化没有破坏“前一日真实 ledger state -> 下一日 sizing”语义。

验证命令：

- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_interleaved_perf_pycache'; python -m pytest tests\test_interleaved_runner.py tests\test_production_runtime.py::test_interleaved_production_runtime_feeds_prior_ledger_state_into_next_day_sizing tests\test_portfolio_policy.py -q -p no:cacheprovider` -> `22 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_interleaved_perf_compile'; python -m py_compile src\engine_v2\api\interleaved_runner.py tests\test_interleaved_runner.py tests\test_production_runtime.py tests\test_portfolio_policy.py` -> passed。

当前判断：

- 这是一轮低风险性能优化，只消除“无新增订单且状态不会随日期滚动”时的重复 prefix execution/accounting。
- 对真实三窗口是否有显著收益取决于空交易日占比和是否存在 pending / blocked / GTC / margin 状态；不能据此直接切默认。
- 下一步若继续优化，需要进入更重的增量 execution/accounting state machine 或 prefix market-data slice cache；那会改变内部结构，必须另开目标并配更强 parity / acceptance 覆盖。

### 2.27 Interleaved Prefix Market-data Slice Cache

2026-05-20 下一步目标：实现更显著的 interleaved 性能优化，减少每次 prefix evaluation 对宽 universe 全量行情的重复裁剪和复制。

已知瓶颈：

- 2.26 只减少无新增订单日的重复 prefix evaluation，无法改善“有新增订单日仍要按全 universe 裁剪行情”的主要成本。
- root 真实数据窗口里 universe 很宽，而 prefix execution/accounting 实际只需要截至当前 prefix orders 涉及的 symbols；对未涉及 symbols 裁剪价格帧没有语义价值。

干净实现边界：

- 不修改 execution/accounting policy 的业务语义。
- 不用真实数据硬编码，不按股票或日期特判。
- prefix evaluation 的 `MarketDataBundle` 应只包含 prefix orders / portfolio rejections / existing evaluated positions 涉及的 symbols；日历仍按 prefix 日期截断。
- Corporate actions / universe info / benchmark 也要按同一 prefix 边界处理，不能留下“全量对象但部分 price frames”的结构不一致。
- 保留 2.26 的安全复用条件；本轮优化的是“必须刷新时的 prefix market-data 构造成本”。

验收目标：

- 自动化测试证明：宽 universe 下，prefix context evaluation 只向 execution/accounting 暴露已涉及 symbols，而不是全量 universe。
- 2.25 ledger-state-driven sizing acceptance 和 2.26 prefix cache 回归继续通过。
- 文档记录优化机制与验证命令。

执行结果：

- `_evaluate_prefix_for_context()` 现在为 prefix evaluation 解析 `prefix_symbols`，来源包括 prefix orders、portfolio rejections、上一次 evaluation 的 fills 与 positions_end。
- `_truncate_market_data()` 新增 `symbols` 参数；prefix evaluation 只裁剪相关 symbols 的 price frames，并同步窄化 `UniverseInfo` 与 corporate action DataFrame。
- final evaluation 仍使用完整 `request.market_data`，因此本轮只优化每日 context prefix evaluation，不改变最终 RunResult 的完整账本评估入口。
- 宽 universe 回归已补：`tests/test_interleaved_runner.py::test_interleaved_prefix_evaluation_uses_only_relevant_price_frames` 证明 prefix accounting 首次看到空 frames，D1 下单后只看到 `AAA.SZ`，最终 evaluation 仍看到 `AAA.SZ` + `BBB.SZ` 全量 frames。

验证命令：

- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_interleaved_slice_pycache'; python -m pytest tests\test_interleaved_runner.py -q -p no:cacheprovider` -> `3 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_interleaved_slice_pycache'; python -m pytest tests\test_interleaved_runner.py tests\test_production_runtime.py::test_interleaved_production_runtime_feeds_prior_ledger_state_into_next_day_sizing tests\test_portfolio_policy.py tests\test_runner_pipeline.py -q -p no:cacheprovider` -> `26 passed`。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_interleaved_slice_compile'; python -m py_compile src\engine_v2\api\interleaved_runner.py tests\test_interleaved_runner.py tests\test_production_runtime.py tests\test_portfolio_policy.py tests\test_runner_pipeline.py` -> passed。

当前判断：

- 这是比 2.26 更显著的 interleaved 优化：有新增订单的 prefix refresh 日也不再按全 universe 复制/裁剪行情。
- 优化收益应与 universe 宽度和 prefix orders 涉及 symbol 数量差距正相关；真实数据三窗口需要重新探针才能量化。
- 后续若还不够，下一层是 prefix market-data slice 复用到“按 symbol 预排序/预切索引”的缓存，或真正的 incremental execution/accounting state machine；前者偏性能工程，后者是结构改造。

### 2.28 Post-optimization Real-data Interleaved Probe

2026-05-20 下一步目标：在 2.26 / 2.27 优化后，重新运行真实数据三窗口 `batch` / `interleaved` V2 探针，量化性能改善并确认行为未漂移。

干净实现边界：

- 使用现有 `tools/v2_real_acceptance_matrix.py`，不新增一次性性能脚本。
- 两组运行只允许改变 `RUN_V2_RUNNER_MODE=batch|interleaved`，窗口、策略、规则、数据入口保持一致。
- 本轮只量化优化收益，不把 interleaved 切默认。
- 若命令因为 `--engines v2` 缺少 V1 而返回 `incomplete_matrix`，按 V2 run status / elapsed / metrics 判断，不把工具退出码误判为 V2 失败。

验收目标：

- 三窗口 V2 batch 与 interleaved run 均完成。
- 记录每个窗口 final net value、drawdown、orders/fills/rejections/skips 与 elapsed 差异。
- 若 interleaved 仍显著慢，记录下一层优化方向；若性能接近 batch，再讨论是否进入默认候选。

执行结果：

- `batch` 首次三窗口探针中 `20250301-20250331` 在 root 股票池构建处遇到瞬态数据源异常：`get_all_stocks()` 返回结构缺少 `stock_code`，导致 `KeyError: 'stock_code'`；直接复查当前环境可返回 `5519` 行且含 `stock_code`，重跑该窗口完成，因此不作为 V2 runtime / interleaved 优化失败处理。
- `interleaved` 三窗口 V2-only 探针全部 completed；命令退出码仍为 `1` 是因为显式 `--engines v2` 缺少 V1，对矩阵工具属于预期 `incomplete_matrix`。
- 2.27 的 prefix market-data 裁剪已补边界：corporate action DataFrame 现在同时支持 `trade_date` 与 `effective_date` 日期列裁剪，避免只按 symbol 过滤却保留未来 corporate action。
- `run_backtest_v2_interleaved()` 的最终 `RunResult.request.metadata` 新增 `interleaved_prefix_evaluation_refresh_count` / `interleaved_prefix_evaluation_reuse_count`；root stage diagnostics 与 rollout observability audit artifacts 均会投影这两个计数，后续性能验收不再只能靠人工计时。

复测数据：

| window | batch elapsed | interleaved elapsed | elapsed delta | final / dd parity | counts parity |
| --- | ---: | ---: | ---: | --- | --- |
| `20250301-20250331` | `104.156s` | `101.541s` | `-2.615s` | `1.243548403037` / `0.012289344288`，相同 | orders=8, fills=8, rej=1, skip=6 |
| `20250401-20250430` | `115.028s` | `99.451s` | `-15.577s` | `1.000465526596` / `0.054807439579`，相同 | orders=3, fills=3, rej=1, skip=2 |
| `20250501-20250531` | `101.777s` | `94.431s` | `-7.346s` | `1.068904518397` / `0.068798154277`，相同 | orders=4, fills=4, rej=4, skip=2 |

补充观测：

- 追加 `20250501:20250531` 单窗口 interleaved 复测用于验证观测字段：elapsed=`94.313s`，`interleaved_prefix_evaluation_refresh_count=9`，`interleaved_prefix_evaluation_reuse_count=10`；同一计数已同时出现在 `stage_diagnostics` 与 `observability.audit_artifacts`。
- 与 2.23 优化前 `interleaved` 相对 batch 额外 `+52s` / `+148s` / `+125s` 相比，本轮性能债已基本消除；由于本轮 batch 与 interleaved 运行顺序不同，不能据此断言 interleaved 绝对快于 batch，只能判断它在当前三窗口已接近 batch 量级且无行为漂移。

验证命令：

- `$env:RUN_V2_RUNNER_MODE='batch'; $env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_post_opt_probe_batch'; python tools\v2_real_acceptance_matrix.py --engines v2 --output-dir output\tools\v2_post_opt_matrix_batch --json-out output\tools\v2_post_opt_matrix_batch\matrix.json` -> 202504 / 202505 completed；202503 首次遇到瞬态 `stock_code` 数据源异常。
- `$env:RUN_V2_RUNNER_MODE='batch'; $env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_post_opt_probe_batch_retry_202503'; python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250301:20250331 --output-dir output\tools\v2_post_opt_matrix_batch_retry_202503 --json-out output\tools\v2_post_opt_matrix_batch_retry_202503\matrix.json` -> V2 completed。
- `$env:RUN_V2_RUNNER_MODE='interleaved'; $env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_post_opt_probe_interleaved'; python tools\v2_real_acceptance_matrix.py --engines v2 --output-dir output\tools\v2_post_opt_matrix_interleaved --json-out output\tools\v2_post_opt_matrix_interleaved\matrix.json` -> 三窗口 V2 completed；process exit `1` due to intentional no-V1 incomplete matrix。
- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_interleaved_obs_pycache'; python -m pytest tests\test_interleaved_runner.py tests\test_production_runtime.py::test_run_production_runtime_supports_explicit_interleaved_runner_mode tests\test_production_runtime.py::test_interleaved_production_runtime_feeds_prior_ledger_state_into_next_day_sizing -q -p no:cacheprovider` -> `6 passed`。
- `$env:RUN_V2_RUNNER_MODE='interleaved'; $env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_interleaved_obs_real_202505'; python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250501:20250531 --output-dir output\tools\v2_post_opt_matrix_interleaved_obs_202505 --json-out output\tools\v2_post_opt_matrix_interleaved_obs_202505\matrix.json` -> V2 completed，prefix refresh/reuse 计数已投影。

当前判断：

- `interleaved` 已具备 production-level ledger-state sizing 语义，且当前真实三窗口性能已接近 `batch`，可以从“性能债阻塞”推进到“默认切换策略决策”。
- 默认仍不应在本轮自动切到 `interleaved`：batch 与 interleaved 在当前三窗口行为相同，但 interleaved 的价值只在“真实前缀 ledger state 会改变下一日 sizing”的场景体现；默认切换还需要更多真实窗口/压力窗口与明确产品策略。
- 若继续优化，下一层不应回到小补丁，而应做 first-class incremental execution/accounting state protocol；但当前数据不足以证明必须马上进入该结构改造。

### 2.29 Interleaved Default-candidate Extended Acceptance

2026-05-20 下一步目标：采纳 2.28 的建议，不立即切默认，先扩展真实数据窗口验收，判断 `interleaved` 是否具备进入默认候选讨论的稳定证据。

干净实现边界：

- 不切换 root 默认 `v2_runner_mode=batch`。
- 不新增一次性性能脚本，继续使用 `tools/v2_real_acceptance_matrix.py`。
- 使用同一策略、同一规则、同一 root 数据入口，只改变 `RUN_V2_RUNNER_MODE=batch|interleaved`。
- 先补连续月份窗口 `20250601:20250630`、`20250701:20250731`、`20250801:20250831`，与 2.28 的 `202503-202505` 形成连续半年样本。
- 若仍出现数据源瞬态失败，先复查/重跑确认；不通过静默 fallback 掩盖数据质量问题。

验收目标：

- 新增三窗口 batch 与 interleaved V2 run 均 completed。
- 每个窗口记录 final net value、max drawdown、orders/fills/rejections/skips、elapsed 与 interleaved prefix refresh/reuse 计数。
- 若行为出现漂移，优先定位到 order/fill/rejection/ledger 差异，不进入默认候选。
- 若行为继续对齐且性能仍接近 batch，再进入“默认候选策略决策”：继续 opt-in、扩大验收、或准备默认切换 gate。

执行中发现：

- 首轮 batch 扩展探针中 `202506` / `202507` completed，但 `202508` 在 V2 execution 阶段失败：`Execution date was not present in the trading calendar.`。
- 该问题不是 interleaved 专属，而是 root V2 request mapper 只把 `cfg.backtest.start_time:end_time` 内交易日放入 `MarketDataBundle.calendar`；`NEXT_OPEN` 订单可能在窗口后一交易日执行，卖出回款也可能需要窗口后结算日，执行层滚动现金状态时找不到 execution date。
- 干净修复边界：扩展 V2 market-data calendar / price read end 到 execution + settlement 需要的后置交易日，但 `RunSpec.end_date` 与 root selection / strategy evaluation 窗口保持原值，不能通过放宽策略窗口改变信号集合。

执行结果：

- `app/v2_request_mapper.py` 已将 V2 root price read end 与 `MarketDataBundle.calendar` end 扩展到 `max(1, sell_cash_settlement_lag)` 个后置交易日，用于覆盖 `NEXT_OPEN` 执行和卖出回款结算；`RunSpec.end_date` 仍保持 root `cfg.backtest.end_time`。
- 新增 mapper 回归：证明 `20250831` 窗口会把 V2 price read window / runtime calendar 扩展到后一交易日，同时不改变 root selection 的评估窗口。
- 修复后 `20250801:20250831` batch V2-only 重跑 completed。
- `202506-202508` interleaved V2-only 三窗口全部 completed；命令退出码仍为 `1` 是因为显式 `--engines v2` 缺少 V1，属于预期 `incomplete_matrix`。

扩展复测数据：

| window | batch elapsed | interleaved elapsed | elapsed delta | final / dd parity | counts parity | prefix refresh/reuse |
| --- | ---: | ---: | ---: | --- | --- | --- |
| `20250601-20250630` | `119.120s` | `100.950s` | `-18.160s` | `1.059621882381` / `0.000000000000`，相同 | orders=1, fills=1, rej=0, skip=2 | `2 / 18` |
| `20250701-20250731` | `102.270s` | `112.330s` | `+10.060s` | `0.954448286040` / `0.118122751732`，相同 | orders=7, fills=7, rej=3, skip=2 | `11 / 12` |
| `20250801-20250831` | `99.593s` | `100.260s` | `+0.670s` | `1.119050854125` / `0.099113572123`，相同 | orders=18, fills=18, rej=7, skip=2 | `17 / 4` |

验证命令：

- `$env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_mapper_calendar_fix'; python -m pytest tests\test_v2_request_mapper.py::test_v2_root_calendar_and_price_read_window_extend_for_next_open_execution tests\test_v2_request_mapper.py::test_build_v2_runtime_request_uses_loaded_price_universe -q -p no:cacheprovider` -> `2 passed`。
- `$env:RUN_V2_RUNNER_MODE='batch'; $env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_default_candidate_batch_202506_202508'; python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250601:20250630 --window 20250701:20250731 --window 20250801:20250831 --output-dir output\tools\v2_default_candidate_matrix_batch_202506_202508 --json-out output\tools\v2_default_candidate_matrix_batch_202506_202508\matrix.json` -> 202506 / 202507 completed；202508 暴露 calendar 后置执行边界。
- `$env:RUN_V2_RUNNER_MODE='batch'; $env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_default_candidate_batch_202508_retry_calendar'; python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250801:20250831 --output-dir output\tools\v2_default_candidate_matrix_batch_202508_retry_calendar --json-out output\tools\v2_default_candidate_matrix_batch_202508_retry_calendar\matrix.json` -> V2 completed。
- `$env:RUN_V2_RUNNER_MODE='interleaved'; $env:PYTHONPYCACHEPREFIX='D:\tmp\engine_v2_default_candidate_interleaved_202506_202508'; python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250601:20250630 --window 20250701:20250731 --window 20250801:20250831 --output-dir output\tools\v2_default_candidate_matrix_interleaved_202506_202508 --json-out output\tools\v2_default_candidate_matrix_interleaved_202506_202508\matrix.json` -> 三窗口 V2 completed。

当前判断：

- `202503-202508` 连续六个月样本中，修复 root calendar 后置执行边界后，batch 与 interleaved 均能完成且行为指标一致。
- `interleaved` 性能已稳定在 batch 同量级；扩展窗口没有复现 2.23 的大幅性能劣化。
- 仍不自动切默认：当前证据足以进入“默认候选”讨论，但默认切换前还应补一个明确 gate：至少跑一组含跨月末 / 窗口末 NEXT_OPEN / 卖出回款结算的专门压力窗口，确认 calendar 后置边界和 daily ledger state 在 root 层持续稳定。

### 2.30 Interleaved Default-candidate Gate

2026-05-20 下一步目标：在不切换默认 `v2_runner_mode=batch` 的前提下，补一组确定性门禁，验证 `interleaved` 是否具备进入默认候选的基础工程条件。

干净实现边界：

- 不通过扩大 `RunSpec.end_date` 来规避问题；策略、选股、意图生成窗口仍以 root backtest end 截断。
- 执行与会计账本必须覆盖已生成订单带来的窗口后 `NEXT_OPEN` 成交日，以及卖出资金结算所需后置交易日。
- root mapper 的 calendar / price read window 扩展属于 IO 边界；V2 execution / accounting 的实际记账边界属于 engine 边界，二者都要有回归。
- 不把 batch 与 interleaved 的语义差异静默包装成一致；若 interleaved 因上一日真实账本状态生成更多/不同订单，应在测试中显式说明。
- 本门禁通过前，`interleaved` 只作为 opt-in/default-candidate，不切默认。

验收目标：

- root mapper 已证明窗口末 `NEXT_OPEN` 与卖出回款结算需要的后置 calendar / price read end 会被扩展，但 `RunSpec.end_date` 不变。
- production runtime interleaved 通过一个跨月末确定性用例：窗口末订单在后一交易日成交，卖出 proceeds 在后置结算日进入 ledger。
- 同一用例证明第二日 sizing 使用上一日真实 ledger state，而不是 batch 一次性全窗口初始现金假设。
- observability 继续投影 interleaved prefix refresh/reuse 计数。
- 回归命令与结果必须回写本节和文档索引。

执行中发现：

- 门禁测试暴露了一个真实 engine 边界问题：execution 已能生成窗口后一交易日的 fills，但 accounting ledger 仍按 `RunSpec.end_date` 截断，导致窗口后成交和后续卖出资金结算没有进入账本。
- 该问题不能通过扩大策略窗口解决；干净修复是保留 `RunSpec.end_date` 作为策略/意图窗口，同时让 accounting 的 ledger end 由 `RunSpec.end_date`、实际 fills、execution rejections 与卖出 settlement release date 共同决定。

执行结果：

- `LongOnlyAccountingPolicy` 与 `LongShortAccountingPolicy` 已同步改为基于实际成交/拒单/卖出结算需求扩展 ledger 日期范围；没有扩张策略生成窗口。
- 新增 accounting 单元回归，固定“`RunSpec.end_date` 已结束但窗口后成交和结算必须进入 ledger”的底层契约。
- 新增 production interleaved default-candidate gate：跨月末窗口 `2024-01-30:2024-01-31`，`2024-01-31` 生成的 exit/entry 在 `2024-02-01` 成交，卖出剩余 pending proceeds 在 `2024-02-02` 清算，且 interleaved 第二日 sizing 使用前一日真实 ledger state。
- root mapper calendar / price read window 扩展回归继续通过；默认 `batch` 未切换。

验证命令：

- `python -m pytest tests\test_v2_request_mapper.py::test_v2_root_calendar_and_price_read_window_extend_for_next_open_execution projects\engine_v2\tests\test_production_runtime.py::test_interleaved_default_candidate_gate_covers_month_end_execution_settlement_and_state_sizing -q -p no:cacheprovider` -> `2 passed`。
- `python -m pytest projects\engine_v2\tests\test_accounting_policy.py::test_long_only_accounting_policy_tracks_pending_proceeds_and_next_day_settlement projects\engine_v2\tests\test_accounting_policy.py::test_long_only_accounting_policy_extends_ledger_for_post_window_fill_and_settlement projects\engine_v2\tests\test_accounting_policy.py::test_long_only_accounting_policy_uses_run_spec_settlement_lag_configuration tests\test_v2_request_mapper.py::test_v2_root_calendar_and_price_read_window_extend_for_next_open_execution projects\engine_v2\tests\test_interleaved_runner.py projects\engine_v2\tests\test_production_runtime.py::test_run_production_runtime_supports_explicit_interleaved_runner_mode projects\engine_v2\tests\test_production_runtime.py::test_interleaved_production_runtime_feeds_prior_ledger_state_into_next_day_sizing projects\engine_v2\tests\test_production_runtime.py::test_interleaved_default_candidate_gate_covers_month_end_execution_settlement_and_state_sizing -q -p no:cacheprovider` -> `11 passed`。
- `python -m pytest projects\engine_v2\tests\test_accounting_policy.py projects\engine_v2\tests\test_production_runtime.py -q -p no:cacheprovider` -> `31 passed`。
- `python -m py_compile projects\engine_v2\src\engine_v2\accounting\book.py projects\engine_v2\src\engine_v2\accounting\long_short_book.py projects\engine_v2\tests\test_accounting_policy.py projects\engine_v2\tests\test_production_runtime.py app\v2_request_mapper.py tests\test_v2_request_mapper.py` -> passed。
- `git diff --check -- projects/engine_v2/src/engine_v2/accounting/book.py projects/engine_v2/src/engine_v2/accounting/long_short_book.py projects/engine_v2/tests/test_accounting_policy.py projects/engine_v2/tests/test_production_runtime.py app/v2_request_mapper.py tests/test_v2_request_mapper.py projects/engine_v2/docs/ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md` -> passed，仅 CRLF warning。

当前判断：

- `interleaved` 已通过默认候选的确定性工程门禁：root IO 后置 calendar、engine execution、accounting ledger、settlement 与上一日真实账本 sizing 在同一链路闭合。
- 仍不自动切默认：默认切换属于产品策略决策，应另开 gate 明确是否接受 interleaved 与 batch 在真实 ledger-state sizing 场景下的语义差异。

### 2.31 Interleaved Product Decision Gate

2026-05-20 下一步目标：把 `batch` / `interleaved` 的产品语义差异固化为可审计 contract，而不是依赖口头约定或测试名称。

决策前提：

- `batch`：一次性全窗口 portfolio build，默认稳定、历史结果可比性更强，但不能把前一日真实 execution/accounting ledger state 注入下一日 sizing。
- `interleaved`：逐日 portfolio build，能把真实成交、现金、pending proceeds、持仓与 margin state 注入下一日 sizing；这会在部分场景产生与 `batch` 不同的订单/成交，属于预期语义差异，不应被误判为 drift。
- 当前 root 默认仍保持 `v2_runner_mode=batch`；`interleaved` 只作为显式 opt-in 和 default-candidate。

干净实现边界：

- 新增机器可读 runner-mode decision contract，写入 engine request metadata、request-builder evidence 与 rollout observability audit artifacts。
- 不新增兼容层，不让 `interleaved` 伪装成 `batch`。
- 不在本轮修改 root 默认配置；默认切换必须另开明确 approval / rollback gate。
- 测试必须同时证明默认 `batch` 决策、显式 `interleaved` 决策，以及 interleaved 语义差异可被 audit artifacts 识别。

验收目标：

- `ProductionRuntimeRequest()` 默认 contract 显示 `runner_mode=batch`、`runner_mode_default=batch`、`runner_mode_rollout_stage=default`。
- 显式 `runner_mode=interleaved` 时 contract 显示 `runner_mode_rollout_stage=default_candidate_opt_in`，并说明使用 ledger-state sizing。
- request builder draft evidence 与 production runtime observability 同步暴露同一 contract。
- 相关回归、编译检查和索引更新完成。

执行结果：

- 新增 `describe_runner_mode_decision()` 作为唯一 runner-mode decision contract 来源。
- `build_production_engine_request()` 已把 `production_runner_mode_decision`、默认 runner、rollout stage、sizing semantics 与 switch policy 写入 `EngineRequest.metadata`。
- `build_rollout_observability()` 已把同一 contract 写入 `audit_artifacts`，避免默认候选语义只存在于测试或文档中。
- `build_production_request_draft()` 已把同一 contract 写入 draft evidence，approval 前即可审计默认 batch / 显式 interleaved 的语义边界。
- `PRODUCTION_RUNNER_MODE_DEFAULT=batch` 已公开导出；`interleaved` 仍为 explicit opt-in / default-candidate，未切默认。

验证命令：

- `python -m pytest projects\engine_v2\tests\test_production_runtime.py::test_run_production_runtime_returns_result_and_observability projects\engine_v2\tests\test_production_runtime.py::test_runner_mode_decision_contract_marks_interleaved_as_opt_in_default_candidate projects\engine_v2\tests\test_production_runtime.py::test_run_production_runtime_supports_explicit_interleaved_runner_mode projects\engine_v2\tests\test_production_runtime.py::test_interleaved_default_candidate_gate_covers_month_end_execution_settlement_and_state_sizing projects\engine_v2\tests\test_production_request_builder.py::test_production_request_draft_blocks_runtime_invocation_even_when_inputs_complete projects\engine_v2\tests\test_production_request_builder.py::test_production_request_builder_passes_explicit_runner_mode_to_engine_request -q -p no:cacheprovider` -> `6 passed`。
- `python -m pytest projects\engine_v2\tests\test_production_runtime.py projects\engine_v2\tests\test_production_request_builder.py -q -p no:cacheprovider` -> `24 passed`。
- `python -m py_compile projects\engine_v2\src\engine_v2\adapters\production\runtime.py projects\engine_v2\src\engine_v2\adapters\production\request_builder.py projects\engine_v2\src\engine_v2\adapters\production\__init__.py projects\engine_v2\src\engine_v2\adapters\__init__.py projects\engine_v2\tests\test_production_runtime.py projects\engine_v2\tests\test_production_request_builder.py` -> passed。

当前判断：

- 产品策略决策 gate 已完成机器可审计化：`batch` 是默认稳定路径，`interleaved` 是具备工程门禁证据的显式 opt-in/default-candidate。
- 下一步如果要切默认，不能再只是改配置；必须新开 default switch approval gate，显式接受 ledger-state sizing 带来的预期订单差异，并保留 rollback 证据。

### 2.32 Interleaved Default Switch Approval Gate

2026-05-20 下一步目标：为 `v2_runner_mode=batch -> interleaved` 建立独立 default switch approval gate。该 gate 只准备 approval evidence，不在本轮直接切默认。

决策前提：

- root default engine cutover 已完成，当前问题不是 V1/V2 默认引擎切换，而是 V2 内部 runner 默认从 `batch` 切到 `interleaved`。
- `interleaved` 已通过工程门禁和产品语义审计 gate，但默认切换会改变部分策略的订单生成语义。
- 默认切换必须明确接受 `daily_ledger_state_sizing` 作为 V2 canonical runner semantics，并保留 `RUN_V2_RUNNER_MODE=batch` rollback。

干净实现边界：

- 新增独立 approval evidence surface，不复用 `DefaultEntrypointCutoverApprovalEvidence`，避免把 root engine cutover 与 V2 runner switch 混在一起。
- evidence 只表达当前状态、已通过 gate、剩余 approval 条件、rollback policy 和 blocked actions。
- 本轮不改 `config/config.ini`，`v2_runner_mode` 仍为 `batch`。
- 不新增 consumer 分叉；root CLI / AI / validation / Web 仍通过同一 session selector 与 V2 request mapper 继承 runner mode。

验收目标：

- evidence manifest 显示 `current_default_runner_mode=batch`、`target_default_runner_mode=interleaved`、`default_switch_applied=false`。
- manifest 明确 `approval_status=not_approved`，且 blocked action 包含 `do_not_change_config_v2_runner_mode_default_to_interleaved`。
- prerequisite gates 包含 2.30 default-candidate gate 与 2.31 product decision contract。
- production public exports 暴露该 evidence entrypoint。
- 测试覆盖 manifest 字段、public exports 和 rollout implementation 中的 pending switch 状态。

执行结果：

- 新增 `interleaved_default_switch_approval.py`，提供独立 `InterleavedDefaultSwitchApprovalEvidence`，不复用 root default engine cutover evidence。
- `ProductionRolloutImplementation.to_manifest()` 已接入 `interleaved_default_switch_approval_evidence`，manifest 中明确 `interleaved_default_switch_status=pending_approval`。
- production public exports 与 adapters 顶层 exports 已暴露 `describe_interleaved_default_switch_approval_evidence()` 及相关常量。
- manifest 当前固定为：`current_default_runner_mode=batch`、`target_default_runner_mode=interleaved`、`approval_status=not_approved`、`default_switch_applied=false`。
- blocked actions 明确禁止本轮改 `config/config.ini` 的 `v2_runner_mode` 默认值；rollback policy 固定为 `RUN_V2_RUNNER_MODE=batch` 或恢复 `run.v2_runner_mode=batch`。

验证命令：

- `python -m pytest projects\engine_v2\tests\test_production_runtime.py::test_describe_production_rollout_implementation_reports_ready_state projects\engine_v2\tests\test_production_runtime.py::test_interleaved_default_switch_approval_evidence_keeps_batch_default_until_approved projects\engine_v2\tests\test_production_request_builder.py::test_interleaved_default_switch_approval_public_export_resolves -q -p no:cacheprovider` -> `3 passed`。
- `python -m pytest projects\engine_v2\tests\test_production_runtime.py projects\engine_v2\tests\test_production_request_builder.py -q -p no:cacheprovider` -> `26 passed`。
- `python -m pytest tests\test_v2_request_mapper.py::test_build_v2_runtime_request_uses_root_v2_runner_mode_override tests\test_config_sections.py::test_build_run_supports_v2_runner_mode_env_override tests\test_config_sections.py::test_build_run_defaults_to_v2_engine -q -p no:cacheprovider` -> `3 passed`。
- `python -m py_compile projects\engine_v2\src\engine_v2\adapters\production\interleaved_default_switch_approval.py projects\engine_v2\src\engine_v2\adapters\production\runtime.py projects\engine_v2\src\engine_v2\adapters\production\__init__.py projects\engine_v2\src\engine_v2\adapters\__init__.py projects\engine_v2\tests\test_production_runtime.py projects\engine_v2\tests\test_production_request_builder.py` -> passed。

当前判断：

- default switch approval evidence 已准备好，但 approval 仍是 `not_approved`，因此不能切 `v2_runner_mode=interleaved` 默认。
- 下一步应按 evidence 的 `next_required_actions` 跑 root CLI / AI / validation / Web 的 interleaved smoke 与真实窗口 default-switch probe；通过后再提交显式 default switch approval。

### 2.33 Interleaved Default-switch Smoke and Probe

2026-05-20 下一步目标：执行 2.32 evidence 的 `next_required_actions`，为后续是否提交 `interleaved` 默认切换 approval 准备运行证据。本轮仍不切默认。

执行边界：

- root 默认 `run.v2_runner_mode=batch` 不改；所有 interleaved 验证只通过 `RUN_V2_RUNNER_MODE=interleaved` 或配置 override 显式进入。
- smoke 覆盖 root session selector、AI executor、strategy validation service、Web execution 的共享入口继承能力。
- 真实窗口 probe 只看 V2 interleaved 是否 completed、artifact/diagnostics 是否含 runner-mode evidence、性能是否仍在可接受量级；不要求与 batch 订单完全一致。
- 若真实窗口失败，先记录失败原因，不通过 fallback 或静默降级掩盖。

验收目标：

- root offline session smoke 在 `interleaved` 模式 completed，stage diagnostics 显示 `root_v2_runner_mode=interleaved` 与 `production_runner_mode=interleaved`。
- AI / validation / Web 的 interleaved smoke 通过同一 session selector，不新增 consumer-specific V2 runtime fork。
- 单个真实窗口 V2 interleaved probe completed，并记录 final net value、max drawdown、orders/fills/rejections/skips、elapsed、prefix refresh/reuse。
- 文档和索引回写命令与结果。

执行结果：

- `tests_support.v2_runtime_smoke` 已支持显式 `v2_runner_mode`，offline runtime env / cfg 统一写入 `RUN_V2_RUNNER_MODE` 与 `run.v2_runner_mode`，默认值仍为 `batch`。
- root session selector / AI executor / strategy validation service / Web execution 均已补 `interleaved` offline smoke，全部通过共享 selector 与 V2 request mapper 进入 runtime，没有新增 consumer-specific fork。
- `python -m pytest tests\test_v2_request_mapper.py::test_run_backtest_session_v2_interleaved_offline_smoke tests\test_backtest_executor_diagnostics.py::test_backtest_executor_v2_interleaved_runtime_smoke_uses_offline_fixture tests\test_strategy_validation_service.py::test_strategy_validation_service_v2_interleaved_runtime_smoke_uses_offline_fixture tests\test_web_execution.py::test_execute_web_backtest_v2_interleaved_runtime_smoke_uses_offline_fixture -q -p no:cacheprovider` -> `4 passed`。
- `python -m py_compile tests_support\v2_runtime_smoke.py tests\test_v2_request_mapper.py tests\test_backtest_executor_diagnostics.py tests\test_strategy_validation_service.py tests\test_web_execution.py` -> passed。

真实窗口 probe：

| window | mode | status | elapsed | final net value | max drawdown | orders / fills / rejections / skips | prefix refresh / reuse | classification |
| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |
| `20250801-20250831` | `RUN_V2_RUNNER_MODE=interleaved` | `completed` | `122.871s` | `1.111805160367` | `0.099113572123` | `18 / 18 / 7 / 2` | `17 / 4` | `incomplete_matrix` |

probe 说明：

- 命令：`RUN_V2_RUNNER_MODE=interleaved python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250801:20250831 --output-dir output\tools\v2_interleaved_default_switch_probe_202508 --json-out output\tools\v2_interleaved_default_switch_probe_202508\matrix.json`。
- 命令退出码为 `1` 是预期的矩阵工具语义：本轮只跑 `--engines v2`，因此 comparison 为 `incomplete_matrix` / `missing_v1_or_v2_record`；V2 run 自身 `status=completed`，`engine_failures=0`。
- diagnostics 显示 `root_v2_runner_mode=interleaved`、`production_runner_mode=interleaved`，说明 root 配置覆盖已传递到 production runtime。
- `rejection_reason_counts={"insufficient_cash":7}`，`v2_price_frame_skipped_count=2`，缺行情仍进入显式 IO diagnostics，不静默降级。

当前判断：

- 2.32 evidence 的 smoke/probe 前置动作已完成，`interleaved` 作为显式 opt-in/default-candidate 的 root-to-runtime 链路成立。
- 本轮仍未获得 default switch approval，`run.v2_runner_mode` 默认必须保持 `batch`。
- 下一步如果要切默认，应提交独立 approval patch：把 approval evidence 从 `not_approved` 改为 approved，同时修改默认配置，并保留 `RUN_V2_RUNNER_MODE=batch` rollback；否则继续扩大真实窗口/压力窗口证据，不切默认。

### 2.34 Interleaved Default Switch Approval and Cutover

2026-05-20 执行目标：根据操作者明确批准，把 V2 内部 runner 默认从 `batch` 切到 `interleaved`。该切换只改变 V2 canonical runner 默认，不改变 root 默认引擎：root 仍默认 `run.engine=v2`，V1 仍是显式 rollback。

批准声明：

- 接受 `daily_ledger_state_sizing` 作为 V2 canonical runner semantics。
- 接受当上一日真实 execution/accounting ledger state 改变 sizing 时，`interleaved` 与 `batch` 可能出现预期订单差异。
- 保留 `RUN_V2_RUNNER_MODE=batch` 与 `run.v2_runner_mode=batch` 作为显式 rollback。
- 不再把 `batch` 作为默认稳定路径；`batch` 仅用于回滚、诊断和语义对照。

干净实现边界：

- 同步修改 root config 默认、root config parser fallback、production runtime default constant、runner-mode decision contract 和 approval evidence，避免“配置默认 interleaved、runtime metadata 仍声称 batch 默认”的半切换。
- `describe_runner_mode_decision()` 必须把 `interleaved` 标记为 default，把 `batch` 标记为 explicit rollback / diagnostic mode。
- `InterleavedDefaultSwitchApprovalEvidence` 必须从 `pending_approval/not_approved/default_switch_applied=false` 改为 approved/applied，且 blocked action 不再禁止切默认。
- 测试 helper 默认跟随产品默认；需要 batch 时必须显式传 `v2_runner_mode="batch"`，避免测试继续隐式固定旧默认。
- 不删除 batch runner；rollback 路径必须有自动化测试。

验收目标：

- `config/config.ini` 默认 `run.v2_runner_mode=interleaved`，`RUN_V2_RUNNER_MODE=batch` 可覆盖为 batch。
- root offline default smoke 不传 runner override 时进入 `interleaved`，stage diagnostics 同时显示 `root_v2_runner_mode=interleaved` 与 `production_runner_mode=interleaved`。
- batch rollback smoke 通过 `RUN_V2_RUNNER_MODE=batch` 进入 batch，stage diagnostics 显示 batch。
- production runtime / request-builder evidence / observability 中的 `runner_mode_default` 为 `interleaved`。
- 真实窗口 probe 至少覆盖一次默认 interleaved 路径 completed，并记录 final net value、max drawdown、orders/fills/rejections/skips、elapsed、prefix refresh/reuse。

执行结果：

- `config/config.ini` 默认已改为 `v2_runner_mode=interleaved`；`config.sections_runtime.build_run()` fallback 已同步为 `interleaved`。
- `PRODUCTION_RUNNER_MODE_DEFAULT` 已改为 `interleaved`；`describe_runner_mode_decision()` 现在把 `interleaved` 标记为 `rollout_stage=default`，把 `batch` 标记为 `explicit_rollback_diagnostic`。
- `InterleavedDefaultSwitchApprovalEvidence` 已改为 `status=approved_applied`、`approval_status=approved`、`current_default_runner_mode=interleaved`、`default_switch_applied=true`；blocked actions 只保留不得删除 batch runner 与不得把已分类的语义差异当作未分类漂移。
- `ProductionRuntimeRequest`、`ProductionRequestDraftInput` 与 rollout observability 的默认 runner 已统一跟随 `PRODUCTION_RUNNER_MODE_DEFAULT`，避免配置默认与 runtime metadata 不一致。
- root / AI / validation / Web 默认 V2 smoke 不再显式传 `v2_runner_mode` 时均进入 `interleaved`；batch rollback smoke 通过 `RUN_V2_RUNNER_MODE=batch` 仍进入 batch。
- default cutover 暴露出一个旧测试绕路：margin-short runtime 测试的临时 portfolio policy 在无 intent 时直接造 short order，interleaved 按日调用后会重复造单。本轮采用干净修复：`SignalPassthroughPortfolioPolicy` 支持 `short` / `exit_short` intent，`IntentNormalizer` 支持 policy-specific allowed sides，margin-short 测试改回 intent-driven，不保留无 intent 造单绕路。

默认 interleaved 真实窗口 probe：

| window | mode | status | elapsed | final net value | max drawdown | orders / fills / rejections / skips | prefix refresh / reuse | classification |
| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |
| `20250801-20250831` | config default `interleaved`，未设置 `RUN_V2_RUNNER_MODE` | `completed` | `99.583s` | `1.108261996947` | `0.018041865898` | `32 / 32 / 0 / 2` | `18 / 3` | `incomplete_matrix` |

probe 说明：

- 命令：`Remove-Item Env:\RUN_V2_RUNNER_MODE -ErrorAction SilentlyContinue; python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250801:20250831 --output-dir output\tools\v2_default_interleaved_probe_202508 --json-out output\tools\v2_default_interleaved_probe_202508\matrix.json`。
- 命令退出码为 `1` 是 V2-only matrix 的预期语义：comparison 为 `incomplete_matrix` / `missing_v1_or_v2_record`；V2 run 自身 `status=completed`，`engine_failures=0`。
- artifact 明确记录 `runner_mode_default=interleaved`、`root_v2_runner_mode=interleaved`、`production_runner_mode=interleaved`，证明未设置 env override 时默认 cutover 已生效。
- `v2_price_frame_skipped_count=2`，缺行情仍进入显式 IO diagnostics；`rejection_reason_counts={}`。

验证命令：

- `python -m pytest projects\engine_v2\tests\test_production_runtime.py projects\engine_v2\tests\test_production_request_builder.py projects\engine_v2\tests\test_portfolio_policy.py tests\test_config_sections.py tests\test_v2_request_mapper.py tests\test_backtest_executor_diagnostics.py::test_backtest_executor_v2_runtime_smoke_uses_offline_fixture tests\test_strategy_validation_service.py::test_strategy_validation_service_v2_runtime_smoke_uses_offline_fixture tests\test_web_execution.py::test_execute_web_backtest_v2_runtime_smoke_uses_offline_fixture -q -p no:cacheprovider` -> `103 passed`。
- `python -m py_compile projects\engine_v2\src\engine_v2\adapters\production\runtime.py projects\engine_v2\src\engine_v2\adapters\production\request_builder.py projects\engine_v2\src\engine_v2\adapters\production\interleaved_default_switch_approval.py projects\engine_v2\src\engine_v2\portfolio\normalizer.py projects\engine_v2\src\engine_v2\portfolio\order_builder.py config\sections_runtime.py tests_support\v2_runtime_smoke.py tests\test_config_sections.py tests\test_v2_request_mapper.py tests\test_backtest_executor_diagnostics.py tests\test_strategy_validation_service.py tests\test_web_execution.py projects\engine_v2\tests\test_production_runtime.py projects\engine_v2\tests\test_production_request_builder.py projects\engine_v2\tests\test_portfolio_policy.py` -> passed。

当前判断：

- V2 内部 runner 默认切换已完成：canonical 默认是 `interleaved`，`batch` 是显式 rollback / diagnostic mode。
- 不冻结 V1 full parity：后续 V2/V1 差异仍按 semantic gap 分类，不以 batch/interleaved 订单完全一致作为默认验收标准。
- 下一步应进入默认 interleaved 运行后的观测与清理：扩大真实窗口监控、更新 status snapshot，并只在出现实际漂移/性能问题时使用 `RUN_V2_RUNNER_MODE=batch` 回滚。

### 2.35 Default Interleaved Post-cutover Monitoring and Status Snapshot Convergence

2026-05-20 下一步目标：在 2.34 已批准并完成默认切换后，用 root 默认配置直接跑多窗口 V2-only 真实数据观测，并把当前状态快照从 2026-05-18 rollout snapshot 收敛到默认 `interleaved` 后的事实状态。

执行边界：

- 默认路径 probe 不设置 `RUN_V2_RUNNER_MODE`；runner mode 必须来自 root `[run] v2_runner_mode=interleaved` 与 runtime default。
- `batch` 只作为显式 rollback / diagnostic mode；本阶段不要求 batch 与 interleaved 订单完全一致。
- V2-only matrix 缺少 V1 对照时，工具退出码 `1` / comparison=`incomplete_matrix` 属于预期工具语义；验收重点是 V2 run 自身 `status=completed`、`engine_failures=0`、diagnostics 明确 default runner 为 `interleaved`。
- 不用性能观测结果反向修改交易语义；若出现性能或行为异常，先记录观测，再决定是否启用 `RUN_V2_RUNNER_MODE=batch` 回滚。

验收目标：

- 默认三窗口 V2-only matrix completed，窗口沿用 documented matrix：`20250301-20250331`、`20250401-20250430`、`20250501-20250531`。
- 每个窗口 artifact 均能证明 `runner_mode_default=interleaved`、`root_v2_runner_mode=interleaved`、`production_runner_mode=interleaved`。
- 记录每个窗口的 elapsed、final net value、max drawdown、orders/fills/rejections/skips、prefix refresh/reuse 与 issue types。
- 更新 `ENGINE_V2_CURRENT_STATUS_2026-04-25.md`、V2 README 与文档索引，避免状态文档继续停留在 default switch 前。

执行结果：

- 已执行默认三窗口 V2-only matrix：`Remove-Item Env:\RUN_V2_RUNNER_MODE -ErrorAction SilentlyContinue; python tools\v2_real_acceptance_matrix.py --engines v2 --output-dir output\tools\v2_default_interleaved_post_cutover_matrix --json-out output\tools\v2_default_interleaved_post_cutover_matrix\matrix.json`。
- shell wrapper 在 `604s` 超时返回，但底层 Python matrix 进程继续完成并写出 artifact；最终报告为 `output\tools\v2_default_interleaved_post_cutover_matrix\matrix.json`。
- 汇总：`case_count=3`、V2 completed runs=`3`、`engine_failures=0`、`v2_blockers=0`、`incomplete_matrix=3`。`incomplete_matrix=3` 是 V2-only matrix 缺 V1 对照的预期分类。
- 总 V2 elapsed=`1377.218s` / `22.95min`，说明 default interleaved post-cutover 路径可完成，但完整三窗口 root pipeline 耗时偏高，需要进入性能 profiling。

默认 interleaved 三窗口观测：

| window | status | elapsed | final net value | max drawdown | orders / fills / rejections / skips | runner evidence | prefix refresh / reuse | issue types |
| --- | --- | ---: | ---: | ---: | --- | --- | --- | --- |
| `20250301-20250331` | `completed` | `453.761s` | `1.075252253113` | `0.003240823640` | `10 / 10 / 0 / 6` | default/root/production=`interleaved` | `11 / 10` | `non_positive_avg_trade_return`, `stock_level_contribution_weak` |
| `20250401-20250430` | `completed` | `425.158s` | `1.011438247997` | `0.014067063851` | `4 / 4 / 0 / 2` | default/root/production=`interleaved` | `5 / 16` | `non_positive_avg_trade_return`, `stock_level_contribution_weak`, `too_few_trades` |
| `20250501-20250531` | `completed` | `498.298s` | `1.035625208371` | `0.031822941357` | `12 / 12 / 0 / 2` | default/root/production=`interleaved` | `11 / 8` | `non_positive_avg_trade_return`, `stock_level_contribution_weak` |

证据说明：

- 每个窗口的 stage diagnostics 均显示 `root_v2_runner_mode=interleaved`、`production_runner_mode=interleaved`。
- 每个窗口的 rollout observability `audit_artifacts.runner_mode_default=interleaved`，证明未设置 env override 时默认 runner 来自已切换后的产品默认值。
- 三窗口 `rejection_count=0`，当前 post-cutover 观测未暴露 execution rejection drift；缺行情仍以 `v2_price_frame_skipped_count` 进入 IO diagnostics。
- 当前新增风险不是功能正确性 blocker，而是 root default V2-only 三窗口运行耗时：单窗口约 `425-498s`，需要继续做 profiling 与跨窗口/cache 复用优化。

当前判断：

- 2.35 默认 interleaved 后观测已达成功能验收：默认路径不依赖 `RUN_V2_RUNNER_MODE`，三窗口 V2 run 均 completed，且 runner evidence 全部为 `interleaved`。
- 2.35 同时暴露出性能验收未充分达标：默认 root pipeline 多窗口 matrix 约 `22.95min`，下一步应转入性能剖析，而不是继续扩大窗口数量。
- `batch` 仍保留为显式 rollback / diagnostic mode；当前没有因功能失败触发回滚。

### 2.36 Default Interleaved Performance Profiling and Semantic-preserving Optimization

2026-05-21 下一步目标：对 2.35 暴露的默认 `interleaved` root pipeline 性能风险做分阶段剖析，并只实施不改变交易语义的最高 ROI 优化。

执行边界：

- 不改变 V2 default runner semantics：`interleaved` 仍按 daily ledger state sizing 运行。
- 不用 `batch` 语义替代 `interleaved` 来换性能；`batch` 只保留 rollback / diagnostic。
- 不关闭 selection、precheck、execution、accounting、settlement、IO diagnostics 或 artifact observability。
- 优先复用现有 `profile_timing`、run metadata、diagnostics 与 acceptance matrix artifact；新增 instrumentation 必须进入稳定诊断字段或工具输出，避免一次性脚本债。
- 优化只允许落在缓存、重复数据读取消除、prefix / window 复用、无语义副作用的数据准备路径。

初始观察：

- 2.35 三窗口总 elapsed=`1377.218s` / `22.95min`。
- 单窗口 `202503/202504/202505` elapsed 分别为 `453.761s`、`425.158s`、`498.298s`。
- 日志显示每个窗口从 `run_start/strategy_loaded` 到 `Tushare 返回交易日` 之间约 `390-420s`，而 `Tushare 返回交易日` 到 `run_complete` 约 `30s`；初步瓶颈更可能在 root V2 request mapper 的信号/行情准备阶段，而不是 V2 interleaved execution/accounting 主循环。

验收目标：

- 输出可复现 profiling artifact，至少区分 root bootstrap、strategy load、V2 request mapper、signal/selection、production runtime、diagnostics/export 的耗时。
- 找到最高耗时阶段，并在文档中记录证据，而不是凭经验猜测。
- 完成至少一项语义不变优化，并用同一窗口复跑证明：
  - `runner_mode_default/root/production` 仍为 `interleaved`
  - status 仍为 `completed`
  - final net value、orders/fills/rejections/skips 不发生非预期漂移
  - elapsed 明显下降，或清楚说明未达到目标的原因
- 更新 current status、V2 README 与索引，保持文档先行和进度同步。

执行结果：

第一轮 profiling 已完成，窗口 `20250401-20250430`，命令：

- `Remove-Item Env:\RUN_V2_RUNNER_MODE -ErrorAction SilentlyContinue; python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250401:20250430 --output-dir output\tools\v2_default_interleaved_profile_202504_rerun --json-out output\tools\v2_default_interleaved_profile_202504_rerun\matrix.json`

本轮先补稳定 instrumentation：

- `app.v2_request_mapper` 新增 `v2_root_stage_timings_sec`，写入 stage diagnostics。
- `PortfolioRunResult.stage_timings_sec` 现在携带 V2 root mapper 分阶段耗时，session metadata / profiling 工具可直接复用。
- `tests/test_v2_request_mapper.py` 已覆盖 offline V2 smoke timing contract。

第一轮 profiling 结果：

| stage | elapsed |
| --- | ---: |
| `v2_root_total_sec` | `138.149s` |
| `v2_build_root_selection_sec` | `76.658s` |
| `v2_build_root_signal_frames_sec` | `75.097s` |
| `v2_load_price_frames_sec` | `44.295s` |
| `v2_production_runtime_sec` | `13.740s` |
| `v2_load_io_bundle_sec` | `1.834s` |
| `v2_run_root_signal_pipeline_sec` | `1.557s` |
| `v2_resolve_universe_sec` | `1.109s` |

当前判断：

- 当前最高 ROI 不是改 V2 interleaved runner；production runtime 仅约 `13.7s`。
- 最大瓶颈是 root mapper 串行构建 root processed signal frames，约 `75.1s`；第二瓶颈是 root serial price-frame loading，约 `44.3s`。
- 下一步优先做 root signal frame 构建并行化 / 复用优化；不改变 selection、execution、accounting 或 daily ledger state sizing 语义。

第二轮优化目标：

- 第一轮 optimization 不改变语义，只把 root signal frame 构建改为受 `[joblib].n_jobs` 控制的并行构建，并在 V2 root diagnostics 中记录 backend / n_jobs / input / non-empty / rows。
- 202504 单窗口复跑显示 elapsed 从约 `138.5s` 降到约 `126.0s`，语义指标保持一致：`final_net_value=1.017521655384`、`max_drawdown=0.014381992925`、orders/fills/rejections/skips=`4/4/0/2`，runner 仍为 default/root/production `interleaved`。
- 仍未达到“显著优化”：`v2_build_root_signal_frames_sec=70.429s`，`v2_load_price_frames_sec=45.880s`，说明继续微调线程数不是最高 ROI。
- 新发现：V2 price read window 的未来端被错误扩到 `20260518`，而 202504 的 `next_open + settlement` 只需要窗口结束后少量交易日；该错误同时放大 price loading 和每股 strategy/state-machine 计算。
- 下一步优先修正 runtime calendar end：预热只向前扩展 start，未来端只扩展 next_open/settlement 所需交易日，不再借用 warmup offset 逻辑把 end 扩到全局交易日历末端。

第二轮优化已完成，窗口 `20250401-20250430`，命令：

- `Remove-Item Env:\RUN_V2_RUNNER_MODE -ErrorAction SilentlyContinue; python tools\v2_real_acceptance_matrix.py --engines v2 --window 20250401:20250430 --output-dir output\tools\v2_default_interleaved_profile_202504_read_window_fix --json-out output\tools\v2_default_interleaved_profile_202504_read_window_fix\matrix.json`

优化内容：

- `app.v2_request_mapper` 的 price read window 改为 start-only warmup：`offset_days` 只向前扩展 `read_start`，不再把 `read_end` 对称扩到远未来。
- runtime calendar end 改为专用有限未来交易日解析，只覆盖 `NEXT_OPEN` 后置成交与卖出回款结算需要的交易日。
- root processed signal frame 构建保持受 `[joblib].n_jobs` 控制的 threading 并行，并记录稳定 diagnostics。

复跑对比：

| run | elapsed | root total | read end | signal frame input / non-empty / rows | signal frames | price load | production runtime | final / dd | orders / fills / rejections / price skips |
| --- | ---: | ---: | --- | --- | ---: | ---: | ---: | --- | --- |
| baseline profiling | `138.486s` | `138.149s` | `20260518` | n/a | `75.097s` | `44.295s` | `13.740s` | `1.017521655384 / 0.014381992925` | `4 / 4 / 0 / 2` |
| signal-frame threading | `125.964s` | `125.604s` | `20260518` | `1940 / 1442 / 30192` | `70.429s` | `45.880s` | `4.740s` | `1.017521655384 / 0.014381992925` | `4 / 4 / 0 / 2` |
| read-window fix + threading | `93.633s` | `93.348s` | `20250506` | `1442 / 1442 / 30192` | `38.714s` | `47.686s` | `3.689s` | `1.017521655384 / 0.014381992925` | `4 / 4 / 0 / 500` |

当前判断：

- 单窗口 root total 从 `138.149s` 降到 `93.348s`，约 `32.4%` 降幅；相对第一轮 post-cutover 单窗 `425.158s` 的差异还包含冷启动 / 旧诊断链差异，但本轮同一 profiling harness 下已达显著优化。
- 交易语义指标保持一致：final net value、max drawdown、orders/fills/rejections 全部不变，runner 仍为 default/root/production `interleaved`。
- `v2_price_frame_skipped_count` 从 `2` 增到 `500` 是 IO 诊断口径变化：缩短 read window 后，窗口内无行情的股票被显式 skip；这些股票不会产生 202504 信号，不代表交易语义漂移。
- 剩余主要耗时是 `v2_load_price_frames_sec≈47.7s` 与 `v2_build_root_signal_frames_sec≈38.7s`；下一步如继续优化，应做 price frame 批量读取 / 跨窗口缓存，而不是改 interleaved execution/accounting 语义。

### 2.37 Read-window Fix Three-window Verification and Price-frame Optimization

2026-05-21 下一步目标：验证 2.36 read-window fix 能推广到 documented 三窗口，并继续优化最高 ROI 的 root price-frame loading / reuse 路径。

执行边界：

- 不改变 default runner：`interleaved` 仍是 canonical default，`batch` 仅作显式 rollback / diagnostic。
- 不改变 selection、execution、accounting、settlement、daily ledger state sizing 语义。
- 不通过扩大/缩小策略窗口来追求性能；`RunSpec.end_date` 仍是策略窗口，price read end 只覆盖 `NEXT_OPEN` / settlement 需要的未来交易日。
- 三窗口复验如果出现 final / orders / fills / rejections 非预期漂移，先停下归因，不继续实现缓存。
- price-frame 优化优先考虑批量读取、跨窗口缓存、避免重复 SQL/CSV 读取；不得把缺行情或无窗口行情静默当作成功。

验收目标：

- 三窗口 V2-only matrix 均 completed，runner evidence 仍为 default/root/production `interleaved`。
- 每个窗口记录 elapsed、root total、price load、signal frames、production runtime、read_start/read_end、orders/fills/rejections/skips。
- 与 2.35 / 2.36 代表窗口相比，确认 read-window fix 对性能和语义的影响。
- 若继续实现 price-frame 优化，必须有单元测试覆盖缓存/批量读取边界，并复跑同一窗口证明交易语义不漂移。

三窗口 read-window fix 复验已完成，命令：

- `Remove-Item Env:\RUN_V2_RUNNER_MODE -ErrorAction SilentlyContinue; python tools\v2_real_acceptance_matrix.py --engines v2 --output-dir output\tools\v2_default_interleaved_three_window_read_window_fix --json-out output\tools\v2_default_interleaved_three_window_read_window_fix\matrix.json`

复验结果：

| window | elapsed | root total | read window | price load | signal frames | production runtime | final / dd | orders / fills / rejections / price skips |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- | --- |
| `20250301-20250331` | `111.480s` | `111.063s` | `20240219 -> 20250401` | `50.188s` | `50.693s` | `6.263s` | `1.066998136346 / 0.000385522171` | `10 / 10 / 0 / 504` |
| `20250401-20250430` | `96.898s` | `96.800s` | `20240319 -> 20250506` | `38.798s` | `51.439s` | `4.132s` | `1.017521655384 / 0.014381992925` | `4 / 4 / 0 / 500` |
| `20250501-20250531` | `96.626s` | `96.502s` | `20240419 -> 20250603` | `36.372s` | `52.850s` | `4.784s` | `1.032091668353 / 0.042720229107` | `12 / 12 / 0 / 497` |

当前判断：

- 三窗口 V2 runs 均 completed；工具 exit `1` 仅来自 `--engines v2` 的 intentional no-V1 `incomplete_matrix`，不是 V2 failure。
- 三窗口总 elapsed=`305.004s`，相对 2.35 post-cutover 三窗口 `1377.218s` 已明显收敛；由于 2.35 到 2.37 之间已有组合规则、execution timing 与 read-window 修正，不能把 2.35 final/dd 作为 read-window fix 的单一语义对照。
- `202504` 与 2.36 同一优化链对照保持交易语义稳定：final net value、max drawdown、orders/fills/rejections 与 2.36 read-window fix 单窗一致。
- 剩余稳定瓶颈是 root price-frame loading 与 root signal-frame construction；price-frame 优化只允许在 IO adapter 边界内评估，不改变规则、撮合、组合或会计语义。

price-frame 覆盖区间缓存评估：

- 已评估 root mapper 内覆盖区间缓存：完整窗口命中较少，滑动窗口仍需要按 symbol 补读尾部区间，不能显著降低 `read_ohlcv_from_mysql` 调用次数。
- 该缓存还会让缺行情 diagnostics 复用旧窗口错误文本，产生审计误导风险；按“最干净方案”原则，不保留该低 ROI 缓存。
- 后续若要真正降低源读取次数，应在 data adapter 层实现 universe availability / 批量 IO / L2 source coverage，而不是在 V2 mapper 内维护复杂跨窗口状态。

二阶段实现原则：

- 如果覆盖区间缓存不能显著降低源读取次数，不把它包装成完成态；继续优化 IO adapter 本身。
- price-frame 读取是纯 IO 阶段，下一步采用策略声明字段裁剪读取列；threading 并行只通过 `V2_PRICE_FRAME_N_JOBS` 显式 opt-in，不默认启用，避免当前单连接 MySQL pool 下放大连接排队。
- 字段读取应由策略声明驱动；当前策略只使用 OHLCV 时，不应被 root 全局 `mysql.daily_fields` 强制读取资金流等额外列。
- data adapter 级 price availability probe 已评估：逐 symbol `COUNT(*)` 虽能减少完整 OHLCV 读取次数，但额外探测 SQL 抵消收益，不能默认接入 V2 mapper；该能力只保留为后续批量 availability / L2 coverage 设计基础。

最终采用与拒绝项：

- 采用：新增 `StrategySpec.price_columns` 策略字段契约；当前 `codex_chase_dd_control_breakout` 显式声明 OHLCV，V2 root mapper 据此把 root `mysql.daily_fields` 裁剪为 `["volume"]`。
- 采用：`V2_PRICE_FRAME_N_JOBS` 作为 price-frame 读取显式 opt-in；默认仍为 serial，避免当前 MySQL single-connection pool 下默认并发排队。
- 采用：`data.market_data.probe_ohlcv_availability()` 作为 data adapter 能力保留，并有单元测试；不接入默认 V2 mapper。
- 拒绝：root mapper 覆盖区间缓存不保留，原因是滑动窗口仍需逐 symbol 补读尾部区间，且容易污染缺行情 diagnostics。
- 拒绝：逐 symbol `COUNT(*)` availability probe 不接入默认路径，原因是真实三窗口中额外 SQL 成本抵消完整 OHLCV 读取减少。

最终验证：

- `tests/test_v2_request_mapper.py tests/test_signal_payload_extra_columns.py tests/test_read_ohlcv_fallback.py` -> `50 passed`。
- `projects/engine_v2` 内 `tests/test_portfolio_policy.py tests/test_rule_profile_compiler.py tests/test_production_runtime.py` -> `52 passed`。
- `output/tools/v2_default_interleaved_three_window_price_columns_final/matrix.json` 三窗口 V2 runs 均 completed；exit `1` 仍仅来自 V2-only `incomplete_matrix`。

| window | elapsed | root total | price load | signal frames | final / dd | orders / fills / rejections / skips | source reads / fields |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| `20250301-20250331` | `104.889s` | `104.515s` | `40.342s` | `47.173s` | `1.066998136346 / 0.000385522171` | `10 / 10 / 0 / 504` | `1943 / ["volume"]` |
| `20250401-20250430` | `102.802s` | `102.703s` | `41.402s` | `53.302s` | `1.017521655384 / 0.014381992925` | `4 / 4 / 0 / 500` | `1943 / ["volume"]` |
| `20250501-20250531` | `106.854s` | `106.726s` | `41.401s` | `55.402s` | `1.032091668353 / 0.042720229107` | `12 / 12 / 0 / 497` | `1943 / ["volume"]` |

最终判断：

- 交易语义稳定：三窗口 final net value、max drawdown、orders/fills/rejections 均与 read-window fix 基线一致。
- 字段契约是干净结构改进，但不是稳定显著性能优化；真实耗时仍受 MySQL/CPU 状态波动影响。
- 当前最大热点已转为 root signal-frame construction，下一步应优化策略指标计算 / signal-frame 构建，而不是继续在 V2 execution/accounting 语义层或低 ROI IO 缓存上加复杂度。

### 2.38 Root signal-frame construction optimization

目标：降低 `v2_run_root_signal_pipeline_sec` 与 signal-frame downstream 合并/排序开销，同时不改变策略指标、state machine、TopN、precheck、execution 或 accounting 语义。

执行原则：

- 不把完整 runtime signal frame 直接缩短成买入行；production intents 仍需要完整买/卖事件流，不能破坏卖出意图。
- 在 root mapper 内显式拆分 `runtime_signal_frames` 与 `selection_signal_frames`：前者提供给 `LegacySignalAdapter`，后者只作为 TopN/precheck selection 输入。
- `selection_signal_frames` 仅保留 `direction == buy` 的事件行和 TopN/precheck 必需列；空方向行不进入 `run_signal_pipeline()` 的 concat/sort/groupby。
- `run_signal_pipeline()` 的 `price_frames` 必须继续传入 OHLCV price frames，不能继续用 signal frames 兼作行情源。
- 新增 diagnostics 记录 runtime rows、selection rows、selection row reduction、selection column count，验证优化是结构性瘦身而非语义漂移。

验收：

- 单元测试覆盖 runtime frame 保留卖出行、selection frame 只含买入行，以及 precheck 使用 price frames。
- 目标测试仍通过：`tests/test_v2_request_mapper.py tests/test_signal_payload_extra_columns.py tests/test_read_ohlcv_fallback.py`。
- 真实三窗口复验时，final net value、max drawdown、orders/fills/rejections 应与 2.37 final artifact 对照；若漂移，必须先停下归因。若漂移来自修复旧路径错误，必须明确登记为语义修正，不得伪装成性能优化。

当前实现：

- 已把 `V2RootSignalFrameBuildResult` 拆为 `runtime_frames` 与 `selection_frames`；`RootSelectionFrameProvider` 只消费 runtime frames，确保 production intents 仍保留买/卖事件流。
- 已把 `run_signal_pipeline()` 输入切到 selection frames；selection frames 仅保留买入事件行与 `trade_date/stock_code/direction/time_ok/board_time_ok/sort_spec` 必需列，降低 downstream concat/sort/precheck 数据量。
- 已把 `run_signal_pipeline(price_frames=...)` 改为传入 OHLCV price frames，不再用 signal frames 兼作行情源；`prepare_v2_price_frame()` 显式补空 `direction`，满足 root `PriceDataCache` 的价格帧规范化边界。
- 已补空 selection 边界：窗口内无买入事件时直接返回空 `SignalSelectionResult`，不进入 signal pipeline，也不把“无买入”升级为 failure。
- 已取消旧的 V1 batch signal-frame 复用兼容分支；V2 root selection 只走 V2 原生 signal-frame 构建，避免为短期性能优化引入 V1 engine 结构债。
- 已通过 `tests/test_v2_request_mapper.py` -> `32 passed`；`tests/test_v2_request_mapper.py tests/test_signal_payload_extra_columns.py tests/test_read_ohlcv_fallback.py` -> `56 passed`；相关 `py_compile` 通过。

真实三窗口复验：

- 命令：`python tools\v2_real_acceptance_matrix.py --engines v2 --output-dir output\tools\v2_default_interleaved_three_window_signal_split --json-out output\tools\v2_default_interleaved_three_window_signal_split\matrix.json`
- `output/tools/v2_default_interleaved_three_window_signal_split/matrix.json` 三窗口 V2 runs 均 completed；exit `1` 仍仅来自 V2-only `incomplete_matrix`。

| window | elapsed | root total | price load | signal build | signal pipeline | final / dd | orders / fills / rejections | selection rows / runtime rows |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| `20250301-20250331` | `152.936s` | `152.637s` | `92.374s` | `44.464s` | `0.626s` | `1.066998136346 / 0.000385522171` | `10 / 10 / 0` | `5 / 30018` |
| `20250401-20250430` | `124.947s` | `124.634s` | `46.747s` | `71.072s` | `0.535s` | `1.017521655384 / 0.014381992925` | `4 / 4 / 0` | `7 / 30212` |
| `20250501-20250531` | `77.581s` | `77.487s` | `38.582s` | `32.492s` | `0.564s` | `1.035305882575 / 0.042720229107` | `13 / 13 / 0` | `7 / 27386` |

归因：

- `202503` 与 `202504` 的 final/dd/orders/fills/rejections 与 2.37 final artifact 一致。
- `202505` 相比 2.37 多出 `2025-05-30 301093.SZ` long，orders/fills 从 `12/12` 变为 `13/13`，final net value 从 `1.032091668353` 变为 `1.035305882575`。
- 该差异来自 2.37 旧路径把完整 signal frame 作为 `run_signal_pipeline(price_frames=...)`，导致 precheck 在窗口末 `NEXT_OPEN` 场景下使用缺少窗口后 next bar 的伪 price frame，误过滤 1 条可成交买入；2.38 改为传入扩展后的 OHLCV price frames 后，该信号被正确放行。
- 因此 2.38 不再是严格语义不变优化，而是包含一个显式语义修正：root selection precheck 的价格源从 signal frame 修正为 OHLCV price frames。该修正符合 `NEXT_OPEN` / window-after fill / accounting ledger 扩展日期合同。

### 2.39 V2-native root signal build profiling

目标：继续优化 `v2_build_root_signal_frames_sec`，但先把 root signal-frame construction 拆成可审计的 V2 原生阶段耗时，再决定是否做策略指标计算、state machine 或 frame materialization 优化。

执行原则：

- 不恢复或新增 V1 batch engine signal-frame 复用分支；性能优化只能发生在 V2 root mapper、策略模板字段契约、V2 原生缓存或可验证的增量 evaluation 边界。
- 不改变 `trade_function` 输出合同、state machine 语义、TopN/precheck、production intent 生成、execution 或 accounting。
- 第一阶段只补 observability：记录 `trade_func`、state machine、postprocess/selection-frame materialization、skip count、processed row count 与 per-symbol 平均耗时。
- 后续若要做显著优化，必须基于这些 diagnostics 判断热点；不能再用低 ROI cache 或兼容分支换短期耗时。

验收：

- `V2RootSignalFrameBuildResult.diagnostics` 输出 root signal-frame build stage breakdown。
- 目标测试仍通过：`tests/test_v2_request_mapper.py tests/test_signal_payload_extra_columns.py tests/test_read_ohlcv_fallback.py`。
- production runtime 相关测试仍通过：`projects/engine_v2/tests/test_portfolio_policy.py tests/test_rule_profile_compiler.py tests/test_production_runtime.py`。

当前实现：

- `build_v2_root_signal_frame_result()` 已聚合 V2 原生 build stats：processed / skipped symbol count、input / processed / selection rows、`trade_func` 总耗时与均值、state machine 总耗时与均值、postprocess 总耗时与均值、selection materialization 总耗时与均值、observed stage 总耗时。
- 该变更只增加 diagnostics，不改变 runtime frames、selection frames、TopN/precheck、production intents、execution 或 accounting。
- 已通过 targeted mapper regression：`python -m pytest tests\test_v2_request_mapper.py -q -p no:cacheprovider` -> `32 passed`；取消旧 V1 batch signal-frame reuse 测试后，root mapper 目标集合为 `56 passed`。

---

## 3. Consumer 盘点

| consumer | 当前入口 | 当前引擎路径 | V2 目标路径 | 策略 |
| --- | --- | --- | --- | --- |
| main project default CLI | `main.py -> app.run_application` | `app.backtest_session_service -> session selector` | `engine_v2.adapters.production.runtime.run_production_runtime` | 默认配置已切到 V2，V1 作为显式 rollback |
| AI backtest executor | `ai.backtest_executor.BacktestExecutor.run` | `run_backtest_session_with_overrides` | 继承 session selector | V2 runtime smoke 已通过，不需要 AI 专属 runtime fork |
| strategy validation service | `app.strategy_validation_service.StrategyValidationService` | `run_backtest_session` | 继承 session selector | 与 CLI 同源，V2 runtime smoke 已通过 |
| Web execution | `web.execution.execute_web_backtest` | `run_backtest_session_with_overrides` | 继承 session selector | execution 层同源，V2 runtime smoke 已通过 |
| Web read model | `web.data_reader` | 读取 completed run artifacts | V2 artifact contract | 本轮验证 V2 root 投影能导出现有 Web artifact schema，不给 reader 增加 V2 分叉 |
| multi-start diagnostics | `app.diagnostics.multi_start` | `run_backtest_session_with_overrides` | 继承 session selector | 已清除 V1 绕路 |

---

## 4. Clean Cutover 顺序

1. `main_project_session_engine_selector`
   - 目标文件：`app/session_engine_selector.py`、`app/v2_request_mapper.py`、`app/backtest_session_service.py`、`config/models.py`、`config/sections_runtime.py`、`config/config.ini`
   - 模式：`v2_default_v1_explicit_rollback`
   - 状态：已落地，V2 mapper 最小 smoke 与默认入口 smoke 已通过。
   - 回滚：把 `run.engine` 改回 `v1`，不改调用方。

2. `ai_strategy_backtest_executor`
   - 目标文件：`ai/backtest_executor.py`
   - 模式：继承 session selector。
   - 当前状态：入口已继承；共享的多起始点窗口回放绕路已清理；V2 runtime smoke 已通过。
   - 禁止：新增 AI 专属 V2 运行链。

3. `strategy_validation_service`
   - 目标文件：`app/strategy_validation_service.py`
   - 模式：继承 session selector。
   - 当前状态：入口已继承，V2 runtime smoke 已通过。

4. `web_runtime_consumer`
   - 目标文件：`web/execution.py`、`web/data_reader.py`
   - 模式：execution 继承 selector 且 V2 runtime smoke 已通过；read model 不接 V2 runtime，只消费 root Web artifact contract。

5. `root_default_entrypoint_cutover`
   - 目标文件：`config/config.ini`、`config/sections_runtime.py`、`tests/test_config_sections.py`、`README.md`
   - 模式：approval evidence 已提交；默认切换已通过配置 cutover patch 应用。

---

## 5. 根项目下一步补丁边界

下一步根项目补丁应处理可选 consumer 继承 selector：

- AI executor 已继承 `run_backtest_session_with_overrides()` 的 `run.engine` selector，V2 runtime smoke 已通过。
- strategy validation service 已继承同一个 `run_backtest_session()` selector，V2 runtime smoke 已通过。
- Web execution 已继承 `run_backtest_session_with_overrides()` selector，V2 runtime smoke 已通过。
- `app.diagnostics.multi_start` 已从 V1 runner 直连接入 session selector。
- Web read model 本轮只验 artifact contract，不提前读 V2 内部对象。
- 不在 Web / AI / tools 中复制选择逻辑。

---

## 6. 验证矩阵

第一步根项目补丁完成后至少要验证：

- `python tests/test_offline_smoke.py`
- 主项目 CLI V1 默认路径 smoke
- 主项目 CLI V2 opt-in smoke
- V2 opt-in 缺 approval 负例
- V2 opt-in 后 rollback 到 V1 smoke
- AI executor V1 默认路径 smoke
- AI executor V2 opt-in smoke

---

## 7. 风险控制

- 不允许直接把 `main.py` 默认改成 V2。
- 不允许 Web / AI 各自绕过 session selector 接 V2。
- 不允许把 `run_production_runtime()` 当成 V1 `run_portfolio_backtest_result()` 的同签名替换品。
- 不允许用兼容层吞掉 V2 需要的 `ProductionRuntimeRequest`、`compiled_rules`、`ProductionRuntimeApproval`。
- 不允许为了最小 diff 在 V1 session 函数里堆临时 if/else；第一步应抽出清晰的 engine selection boundary。

---

## 8. 后续目标：规则生成产品化 / 模板化

V2 后续不仅要支持“AI 生成策略”，还要支持“AI 生成交易规则”，并把后者做成正式产品能力。

当前规则生成产品化已进入实现态，见：

- `docs/ENGINE_V2_RULE_PROFILE_PRODUCTIZATION_IMPLEMENTATION_2026-05-18.md`

已冻结的产品化原则：

1. AI 生成配置，不直接生成引擎代码。
2. 先模板、后编译、再运行。
3. 规则对象必须强类型、可校验、可版本化。
4. 模板字段有限定，AI 只能填槽，不能随意发明字段。
5. 所有规则产物必须可审计、可回放、可回归。

当前已落地的单一路径：

```text
RuleProfileSpec
  -> compile_rule_profile()
  -> CompiledRuleRuntimeBundle
  -> ProductionRuntimeRequest(compiled_rules=...)
  -> run_production_runtime()
```

---

## 9. 下一步

默认入口 cutover 已应用，后续进入运行观察与回滚窗口：

1. 默认路径保持 `run.engine=v2`，持续观察 root CLI / AI / validation / Web execution smoke。
2. 若需要回滚：设置 `RUN_ENGINE=v1` 或把 `[run] engine` 恢复为 `v1`，不改调用链。
3. 不再新增兼容层或 consumer 分叉来绕过 session selector。

### 9.1 Root V2 Request Mapper Patch

本补丁已完成，边界限定如下：

- 新增独立 `app/v2_request_mapper.py`，负责把 root `RuntimeContext`、策略对象、策略规格、执行策略与风控规格映射为 V2 `ProductionRuntimeRequest`。
- `app/session_engine_selector.py` 只负责分发，不承载 V1 管线细节或 V2 适配细节。
- `run.engine=v2` 已是默认路径，V1 只通过 `RUN_ENGINE=v1` / `[run] engine=v1` 显式 rollback 进入。
- V2 mapper 必须走 `ProductionRuntimeApproval`、`CompiledRuleRuntimeBundle` 与 production IO bundle，不允许伪装成 V1 `run_portfolio_backtest_result()` 同签名替换。
- 本轮只承诺主项目 V2 opt-in 最小 smoke：local/offline OHLCV、legacy `trade_function` signal adapter、CN A-share cash rule template、Top-N equal-weight portfolio、next-open execution。
- 本轮已完成 Web artifact cutover、AI executor smoke、默认 CLI cutover；仍不宣称 V2 已具备完整 V1 行为等价，V1 rollback 保留。
