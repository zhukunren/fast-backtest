# 全市场回测系统（重构版）

高效的股票批量回测与组合引擎，覆盖 TopN 择股、T+1 执行、滚动组合、交易成本/约束、回测诊断，以及独立的因子研究子系统。

---

## 文档入口
- `docs/ACTIVE_ENTRYPOINTS.md`（日常最短入口）
- `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md`（仓库瘦身边界与防回潮规则）
- `docs/README.md`（索引）
- `docs/agent/README.md`（Agent 化实施索引）
- `docs/handbook.md`（综合使用手册）
- `docs/architecture/CURRENT_ARCHITECTURE.md`（当前架构总览）
- `docs/validation/pydantic.md`（数据校验）
- `projects/engine_v2/docs/ENGINE_V2_MAIN_PROJECT_CONSUMER_CUTOVER_PLAN_2026-05-18.md`（V2 主项目 consumer cutover：session selector、AI / validation / Web execution runtime smoke、rollback gate、默认 interleaved cutover 与 post-cutover 性能观测）
- `projects/engine_v2/docs/ENGINE_V2_LLM_RULE_GENERATION_IMPROVEMENT_2026-05-31.md`（V2 LLM 规则生成完善：JSON overrides 契约、`score_weighted_topn`、金字塔加仓、目标权重再平衡、回撤风控减仓、持仓天数退出、止盈止损退出）
- `projects/engine_v2/docs/ENGINE_V2_GRID_REBALANCE_RULE_IMPLEMENTATION_2026-05-21.md`（V2 网格再平衡规则：`cn_a_share_grid_v1` 模板、阈值加仓/减仓与 DSL 编译闭环）
- `projects/engine_v2/docs/README.md`（V2 当前文档索引）
- `docs/validation/strategy_validation.md`（策略验真）
- `docs/ai/README.md`（AI 工作流）
- `docs/agent/RUNBOOK.md`（Codex-native 当前运行手册）
- `projects/factor_research/README.md`（独立因子研究项目入口）
- `integrations/agent_runtime/README.md`（阶段 2 通用 agent runtime 骨架）
- `integrations/openclaw/README.md`（OpenClaw 独立集成入口：CLI 包装、策略工作流、本地 HTTP 适配层）
- `integrations/openclaw/OPENCLAW_OPERATOR_GUIDE.md`（OpenClaw 调用顺序、Prompt 协议与 JSON 契约）
- `tools/README.md`（常用工具脚本总览与命令速查）

说明：根 README 只保留当前入口和关键事实；V2、Web、AI、Agent、Research 的详细历史与计划只从各自索引进入，避免把实验线和审计链路混成日常主线。

---

## 核心特性
- 单票批量回测 -> TopN 合并 -> 滚动组合（`legacy` / `slot` / `broker`）
- A 股执行语义：买入 T+1 open，卖出 `signal_close` 或 `next_open`；支持 T+1 顺延与同日进出开关
- 执行语义边界已收口到 `backtest/execution_semantics.py`：trade flag 解析、entry/exit window 推导与 `engine_metrics.py` 消费统一走同一 helper
- FAST_PIPELINE 内存模式 / 磁盘输出双模式
- `backtest/portfolio_runner.py` 已切到模式级延迟导入：broker / assess / single / plot / artifact writer 依赖只在实际运行分支中解析
- 主执行链显式结果对象：V1 `run_portfolio_backtest_result()` 返回 `PortfolioRunResult`；V2 返回 `EngineV2SessionResult` 并持有原生 Engine V2 `RunResult`，不再投影成 V1 结果对象；运行时缓存已收敛为轻量 `RuntimeCache`，只负责价格帧复用与输出清理
- 组合与信号阶段现已拆分为“纯计算 + 单点写盘”：signal / evaluation / allocator / broker / netvalue 只返回结构化结果，`backtest/artifact_outputs.py` 统一编排 run artifact 落盘，其中 `backtest/stage_outputs.py` 负责 stage 文件写盘
- 包级 API 已切到懒加载：`backtest.allocation` / `backtest.netvalue` / `backtest.evaluation` 保留公开导出名，但纯包导入不再提前装载重子模块
- `core` 公共边界也已瘦身：`import core` 与 `import core.schema` 都保持轻量；`core.schema` 只保留 attrs / sort contract / `SignalSchema`，DataFrame 规范化入口统一迁到 `core.dataframe_schema`
- 单票 / 批量 / 指标热路径已拆成 orchestration + helper：`engine_one_stock_*`、`engine_batch_*`、`engine_metrics_*` 负责承接数据读取、worker 生命周期、trade/equity/stats fastpath 等细节
- 交易成本、涨跌停/停牌/成交量约束（`legacy` / `slot` / `slot_broker` / `broker`）
- 策略元信息驱动：`sort_spec`、横截面市场排名、指数/板块择时、组合维度、净值/回撤风控
- Parquet panel 数据层实施中：本地 `data/panel_cache/stock_daily` 可作为批量行情 panel 主来源，MySQL `stock_daily_all` 保留为迁移/兼容入口；策略可选 `build_panel_features(panel)` / `build_panel_signals(panel)` 在全市场 panel 上计算横截面指标和信号；详见 `docs/architecture/PARQUET_PANEL_DATA_LAYER_PLAN_2026-05-29.md`
- 板块择时语义已收口：`require_board_member=False` 仅表示“显式 `board_index_codes` 集合的日级开关”；`use_board_timing=True` 且 `require_board_member=False` 时必须显式配置 `board_index_codes`，且全部板块构建失败会直接中断，不再静默放行
- 策略目录分层已固定：`strategies/builtin/` 为生产基线，`strategies/generated/` 为待验真策略，`strategies/validated/` 为已通过协议验真的策略
- TopN 前置信号预检（涨停/停牌，板块化涨跌停幅）与候补截取（`topn_candidate_factor`）
- 引擎语义：`legacy`=无现金账户（收益率法，成本按费率近似扣减），`slot`=槽位现金管理，`slot_broker`=槽位资金语义 + 券商账单式订单/成交流水，`broker`=组合现金池+订单撮合
- `legacy`/`slot`/`slot_broker` 路线同样执行停牌/涨跌停约束，并按候补顺序递补，无法成交则留空；`broker` 路线也会读取候补信号并按优先级下单
- 离线 smoke 测试（运行时自动生成本地样例数据）；AI（Qwen/OpenAI/Codex 兼容）生成策略可直接回测
- 独立因子研究子系统：模板因子、静态/安全校验、RankIC/ICIR/分组收益评估、注册表、桥接接口与离线 CLI
- 研究策略、参数搜索与批量扫描脚本已从 `data/` 拆出到 `research/`
- 独立 V2 子项目位于 `projects/engine_v2/`，采用自己的 `pyproject.toml`、`src/`、`tests/` 与 `docs/`；当前已具备最小可运行链（legacy signal adapter -> execution-aware portfolio -> execution -> accounting -> analytics），并已补结构化拒单、显式 `OrderEvent` 生命周期事件、reserved cash、账本可见的 `blocked_cash` / `available_cash` / `pending_proceeds` / `buying_power` / `intraday_credit_headroom` / `margin_loan` / `margin_headroom` / `maintenance_margin_requirement` / `maintenance_margin_excess`、公共 `RunSpec.sell_cash_settlement_lag` / `max_margin_loan` / `margin_interest_daily_rate` / `intraday_credit_limit` / `margin_buffer_ratio` / `long_maintenance_margin_ratio` / `short_maintenance_margin_ratio` / `house_maintenance_margin_buffer_ratio` / `short_borrow_daily_rate` / `short_borrow_rate_tiers`、同 execution bar 共享流动性队列、sell position-limit partial fill、基础 margin buying power、intraday credit、margin buffer、maintenance-margin gating、house maintenance buffer、later-date forced liquidation、forced closeout residual rejection、maintenance-burden 排序的强平候选与 house-buffer trigger 识别、minimal long-short borrow/collateral 语义、short borrow availability queue、cross-day locate headroom、locate recall closeout、borrow pricing tiers、side-specific bid/ask orderbook pools、多档 orderbook depth、`Order.limit_price` + `LIMIT/IOC/FOK/GTC`、pending GTC cancel/replace/modify、跨 bar priority 审计、replace lineage / cancel ack / modify ack、multi-revision modify + cancel 交互、same-day modify->replace crossover、replacement lineage active-leaf modify 语义、mixed long/short forced-closeout chain、执行顺序保真的同日 accounting apply、`ask_price` / `bid_price` 价位引用、多 bar GTC residual carry、short-side maintenance forced closeout 的显式 `forced_closeout_insufficient_cash` / `forced_closeout_unresolved` 覆盖，以及 fill / order-event / rejection / execution replay / `broker_report` 中的 `reference_price_source` / `execution_attempt_index` / `execution_attempt_count` / `attempted_execution_dates` / `queue_sequence` / `depth_levels_consumed` / `lineage_path` / `target_lineage_path` / `bar_liquidity_before` / `closeout_executable_quantity_before` / `closeout_candidate_rank` / `closeout_trigger_kind` / `modify_revision_index` 等诊断元数据；规则产品化已从 broker/execution/accounting 扩展到 portfolio section，long-only 模板可编译出 `topn_equal_weight`、`score_weighted_topn`、`sequential_entry`、`grid_rebalance`、`pyramid_add`、`rebalance_to_target`、`risk_overlay_reduce` 七类 `PortfolioPolicy`，其中 `cn_a_share_grid_v1` 支持基础建仓、阈值加仓、阈值减仓和 `max_add_count` 元数据透传，production request builder 的 long-only 入口已从 compiled bundle 获取 portfolio policy，AI draft / explain / diff 已覆盖 portfolio 规则；当前主项目默认入口已通过 shared session selector 切到 `run.engine=v2`，真实数据验收已扩展到 3 窗口矩阵并全部完成且记录 IO skip diagnostics，V1 通过 `RUN_ENGINE=v1` 或配置覆盖保留为 rollback；semantic gap report 已升级到 `schema_version=8`，当前剩余 primary 已归因到 V2 production portfolio sizing 与 V1 legacy slot/vectorized 资金口径差异；全量 parity 未冻结；V2 内部 runner 默认已切到 `interleaved`，按交易日组合构建/执行/记账循环，`batch` 通过 `RUN_V2_RUNNER_MODE=batch` 或 `[run] v2_runner_mode=batch` 保留为显式 rollback / diagnostic mode；默认 interleaved post-cutover 三窗口 V2-only matrix 已完成且无 V2 blockers，但 root pipeline 三窗口耗时约 `22.95min`，下一步是性能剖析与缓存/数据加载优化。
- 根项目 V2 入口已切到 `app/engine_v2_session_runner.py`：独立解析股票池、独立加载/规范化行情、构造原生 `EngineRequest`，并直接调用 `run_backtest_v2_interleaved()` / `run_backtest_v2()`；主执行链不再经过 `app/v2_request_mapper.py`、V1 `run_signal_pipeline()`、V1 TopN 股票池解析或 `PortfolioRunResult` 兼容投影。
- 运行时策略模块统一导出 `Strategy` 类；模板通过 `strategies.factory.create_strategy_class(...)` 暴露标准类契约

--- 

## 快速开始
### 安装依赖
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### 数据库模式（默认）
1. 配置 `config/config.ini` 或 `config/config.local.ini` 的 MySQL / Tushare
2. 选择策略：`$env:STRATEGY_MODULE="strategies.builtin.breakout_20"`
3. 运行：`python main.py`

`python main.py` 现返回稳定退出码：`0=成功`、`2=配置校验失败`、`3=策略加载失败`、`4=其他软失败`；未捕获异常仍保留默认 traceback + 非零退出。默认引擎为 V2；如需回滚到 V1，可设置 `RUN_ENGINE=v1` 或 `[run] engine=v1`。

V1 批量回测可显式启用 Parquet panel 快路径。推荐先构建本地列式数据集：

```powershell
python tools/build_panel_parquet.py --source-table stock_daily_all --output data/panel_cache/stock_daily --partition-by-year --replace --verify
python tools/build_panel_parquet.py --source-table stock_daily_all --output data/panel_cache/stock_daily --partition-by-year --incremental-days 10 --verify
python tools/update_panel_cache.py
```

然后写入 `config.ini`：

```ini
[panel]
source = auto
table = stock_daily_all
path = data/panel_cache/stock_daily
batch_codes = 0
inject_market_rank = 0
```

也可以用环境变量临时覆盖：

```powershell
$env:PRICE_PANEL_SOURCE="parquet"
$env:PRICE_PANEL_PATH="data/panel_cache/stock_daily"
python main.py
```

策略可选实现 `build_panel_features(panel)`，在引擎拆分单股并调用旧 `trade_function(df)` 前计算横截面与共享单股指标。若策略实现 `build_panel_signals(panel)`，可直接生成全市场信号并跳过逐股 `trade_function()`。默认 `source=auto` 会优先使用本地 Parquet panel，缺失或校验失败时回退旧路径；`source=summary_table` 仍可用于读取 MySQL 总表，但不再作为主要性能优化方向。

当前真实策略验证中，`strategies/generated/codex_2024_2026_qualified_reclaim_chase.py` 的 Parquet panel signals 路径相对旧路径 median 提升约 `2.26x`；`strategies/generated/codex_cross_sectional_momentum_rank.py` 已迁移到 `build_panel_features(panel)` + `build_panel_signals(panel)`，横截面策略路径相对旧路径 median 提升约 `14.92x`，且 `final_net_value` 与 `signal_stock_count` 保持一致。

真实策略性能对比可运行：

```powershell
python tools/benchmark_panel_fastpath.py --repeats 3 --stock-limit 500 --start-date 20260401 --end-date 20260429 --n-jobs 1 --strategy-offsets codex_cross_sectional_momentum_rank=80
```

V2 信号策略与交易规则可由 LLM 在模板约束下分离生成。信号策略输出 `build_v2_signals(panel)` 事件行，交易规则输出 `RuleProfileSpec`：

```powershell
python -m ai.cli --v2-signal --name ma_volume_signal --request "MA5大于MA10，且成交量全市场排名前20%时买入；MA5跌破MA10时卖出。" --v2-signal-validation-json-out output/tools/ma_volume_signal_smoke.json
python -m ai.cli --v2-rule --name score_weighted_exit --request "按分数加权买入Top4，持仓10天或止盈15%或止损8%卖出。" --v2-rule-validation-json-out output/tools/score_weighted_exit_rule_smoke.json
python tools/v2_signal_acceptance_matrix.py --strategy strategies.templates.v2_panel_strategy_template --json-out output/tools/v2_signal_acceptance_matrix.json
python tools/v2_rule_acceptance_matrix.py --rule-module strategies.templates.v2_rule_template --json-out output/tools/v2_rule_acceptance_matrix_with_template.json
python tools/v2_real_acceptance_matrix.py --engines v2 --window 20250401:20250430 --v2-rule-module strategies.templates.v2_rule_template --json-out output/tools/v2_real_acceptance_rule_template.json
python tools/v2_rule_validation_pipeline.py --rule-module strategies.templates.v2_rule_template --window 20250401:20250430 --json-out output/tools/v2_rule_validation/template_pipeline.json
python tools/v2_native_rule_combo_matrix.py --json-out output/tools/v2_native_rule_combo_matrix/matrix.json --output-dir output/tools/v2_native_rule_combo_matrix/runs
python tools/v2_strategy_rule_validation_pipeline.py --signal-strategy strategies.templates.v2_panel_strategy_template --rule-module strategies.templates.v2_rule_topn_equal_weight_template --skip-real
python tools/v2_llm_generation_acceptance.py --cases docs/validation/v2_llm_generation_cases.json --case-id ma_volume_topn_equal_weight
```

### 离线样例（无需 DB/Tushare）
```powershell
python tests/test_offline_smoke.py
```

### 因子评估入口
```powershell
python projects/factor_research/main.py
python projects/factor_research/main.py projects.factor_research.factors.builtin.price_volume_trend --summary-only
python projects/factor_research/main.py projects.factor_research.factors.builtin.price_volume_trend --n-jobs 8 --preload-prices --progress --summary-only
python -m projects.factor_research.factorlab.tools.evaluate_factor projects.factor_research.factors.builtin.price_volume_trend
```

### 策略验真入口
```powershell
python tools/validate_strategy.py
```

默认协议的 `promotion_target` 为 `strategies.validated`。

### OpenClaw 独立集成入口
```powershell
python integrations/openclaw/cli_adapter.py health
```

OpenClaw 相关封装统一放在 `integrations/openclaw/`，与默认 V1 CLI 和独立孵化中的 V2 CLI 保持隔离。

### Agent Runtime 过渡入口
```powershell
python -m integrations.agent_runtime.cli health
python -m integrations.agent_runtime.cli preflight
```

`integrations/agent_runtime/` 当前是阶段 2 的最小过渡骨架，底层仍通过 `integrations/openclaw/` 复用现有 repo-local glue；更完整的 tool surface 会在后续批次补齐。

当前推荐先跑：

```powershell
python -m integrations.agent_runtime.cli offline-smoke `
  --pack `
  --record-memory
```

用途：

- `preflight`：快速确认模板、默认协议、generated 目录与 offline fixture 是否齐备
- `offline-smoke`：在固定离线夹具上验证 runtime / `output/agent_runs/` / `output/agent_memory/` 成功链路

若已经有两个 run pack，需要做结构化筛选，可继续跑：

```powershell
python -m integrations.agent_runtime.cli compare-runs `
  --run-id run_a `
  --run-id run_b
```

用于直接比较两轮 `summary.json` / `metrics.json` / `validation_summary.json` / `artifacts_index.json`，返回 `preferred_run_id` 与关键 delta。

若候选已经满足门槛，需要把策略从 `generated` 沉淀到 `validated`，当前推荐先做 guarded dry run：

```powershell
python -m integrations.agent_runtime.cli promote `
  --module strategies.generated.agent_demo_alpha `
  --run-ref run_a
```

若要覆盖默认发现结果，仍可继续显式指定 `--evidence-ref`。确认返回 `status=promotion_dry_run_ready` 且人工批准后，再显式执行：

```powershell
python -m integrations.agent_runtime.cli promote `
  --module strategies.generated.agent_demo_alpha `
  --run-ref run_a `
  --evidence-ref smoke=run:offline_smoke_20260422_124547 `
  --evidence-ref topn_slice=file:output/agent_evidence/topn_slice_2025-05-16.json `
  --require-evidence regression `
  --evidence regression=pass `
  --approved `
  --execute
```

当前约束：

- `promote` 只允许自动写入 `strategies/validated/`
- `promote --target builtin` 当前只做 assessment，不自动写入
- `run-ref` 对应的 validation module 必须与 `--module` 一致
- `promote` 当前默认要求 `smoke=pass`，会优先自动发现默认 smoke run pack 与 `output/agent_evidence/` 下的 `topn_slice/regression` JSON 产物，也允许通过 `--evidence-ref` 显式覆盖
- 若默认扫描命中多个同类候选，`promote` 当前不会隐式盲选，需要显式传 `--evidence-ref`
- 若不希望使用默认目录自动发现，可为 `promote` 加 `--no-auto-evidence`
- promotion 仍要求 validation evidence + 人工确认；不应把它视为自动生产发布

若要验证当前 MCP-style skeleton，可继续跑：

```powershell
python -m integrations.agent_runtime.mcp_server list-tools
python -m integrations.agent_runtime.mcp_server call-tool --tool health --arguments "{}"
```

当前 `mcp_server.py` 仍是过渡骨架，先冻结 tool names 与 input schema，底层仍复用同一套 `agent_runtime` runtime。

当前 `backtest` 入口已支持：

```powershell
python -m integrations.agent_runtime.cli backtest `
  --module strategies.generated.agent_demo_alpha `
  --start-time 20250102 `
  --end-time 20250331 `
  --pack `
  --record-memory
```

其中：

- `--pack` 会把摘要写入 `output/agent_runs/`
- `--record-memory` 会把实验记录写入 `output/agent_memory/`
- `validate/backtest` 当前会先做模块/协议/日期窗口 precheck，缺失时直接返回结构化 `*_precheck_failed`
- `validate/backtest` 当前也会对常见 runtime 失败补稳定 `error_code`，例如 `module_load_failed`、`validation_rejected`、`backtest_execution_failed`

### 一键冒烟 / CI
```powershell
python tools/quality_gate.py --dry-run
python tools/quality_gate.py --profile quick --skip-perf
python tools/ci_smoke.py
```

### 固定快速回归
```powershell
python tools/run_curated_regression.py --group all
```

仅运行某一组时可使用 `--group unit|integration|e2e`，如需查看底层 pytest 命令可加 `--dry-run`。

### 真实回测验收 / 策略静态检查
```powershell
python tools/real_backtest_acceptance_matrix.py --engines v2 --window 20250401:20250430 --panel-sources off --json-out output/tools/real_backtest_acceptance/matrix.json
python tools/strategy_static_check.py strategies/templates/v2_panel_strategy_template.py strategies/templates/factor_driven_template.py
```

`quality_gate.py --profile full` 会把真实回测矩阵纳入门禁；日常本地快速检查建议先用 `--profile quick --skip-perf`。

### AI 模型基准评测
```powershell
python tools/benchmark_ai_models.py `
  --model-spec qwen,qwen3-max,https://dashscope.aliyuncs.com/compatible-mode/v1,AI_API_KEY `
  --model-spec openai,gpt-4o-mini,https://api.openai.com/v1,OPENAI_API_KEY `
  --cases-file tools/benchmark_cases.sample.jsonl `
  --max-iters 2 --candidate-count 3
```

## 配置速查（常用开关）
- 配置覆盖优先级：环境变量 `>` `config.local.ini` `>` `config.ini`；建议把团队默认值留在 `config.ini`，本机临时覆盖放进 `config.local.ini`，只把当前命令必须生效的开关放到环境变量；当前进程内受跟踪的配置环境变量变更会触发 `get_config()` 自动刷新，配置文件变更仍建议配合 `get_config(reload=True)` 或 `clear_config_cache()`
- 回测窗口：`[backtest] start_time/end_time/offset_days`
- 运行模式：`[run] run_mode=curve|assess|single`（`signal` 作为 `single` 别名）
- 引擎选择：`[run] engine=v1|v2` 或 `RUN_ENGINE=v1|v2`；默认 `v2`。`v1` 保留为显式 rollback 路径。
- V2 runner：`[run] v2_runner_mode=interleaved|batch` 或 `RUN_V2_RUNNER_MODE=interleaved|batch`；默认 `interleaved`。`batch` 保留为显式 rollback / diagnostic mode；full V1 parity 仍未冻结。
- V2 兼容层状态：默认入口不再使用 root V2 mapper；旧 `app/v2_request_mapper.py`、`tests/test_v2_request_mapper.py` 与 `tools/v2_mapper_stage_benchmark.py` 已物理删除，`V2_REUSE_V1_SIGNAL_FRAMES` 兼容复用分支也已移除。
- `single` 模式可直接对指数代码（如 `000300.SH`）回测；若 `stock_data` 无对应表，会自动回退读取 `index_data`
- 股票池过滤：`universe_prefixes`，`exclude_bj`，`exclude_st`
- 执行语义：`[run] exec_buy_timing=next_open`；`exec_sell_timing=signal_close|next_open`；`exec_shift_t1`；`exec_allow_intraday`。其中 `signal_close` 正常情况下按卖出信号日收盘价成交；若当日因停牌/无量/跌停封死等约束无法卖出，`legacy`/`slot`/`slot_broker` 与 `broker` 当前统一顺延为后续可成交交易日按开盘价补卖。`next_open` 买入若某只候选在执行日因停牌/无量、涨停封死或成交量约束无法成交，`broker` 会继续按当日候补顺序补下一只，和 `legacy`/`slot`/`slot_broker` 的同日补位口径保持一致；失败买单不会顺延到后续交易日重试
- 管道：`FAST_PIPELINE`，`allow_missing_stock_data`（缺行情是否允许跳过），`clear_outputs` / `clear_all_tables`（现仅清理输出目录，更安全），`build_topn_trade_segments_report`（额外生成 TopN 交易段报告），`compute_metrics`，`profile_timing`，`quiet`（仅 WARN/ERROR/最终摘要）；`profile_timing=1` 时 V1 阶段耗时挂到 `PortfolioRunResult.stage_timings_sec`，V2 阶段耗时挂到 `EngineV2SessionResult.stage_timings_sec`
- 价格 L2 缓存：`PRICE_L2_CACHE=1` 会在内存缓存之后、本地 CSV 之前启用 Parquet L2 行情缓存；本地 `LOCAL_DATA_DIR/SAMPLE_DATA_DIR` 行情读取也会优先使用新鲜 Parquet L2；MySQL OHLCV 默认不读 L2，需显式设置 `PRICE_L2_MYSQL_MODE=write_through|read_stale`，其中 `read_stale` 只在缓存覆盖请求窗口时跳过 MySQL；`PRICE_L2_MYSQL_CACHE_DIR` 可单独覆盖 MySQL L2 目录；`PRICE_L2_CACHE_WRITE=0|1` 控制是否从数据源读取后回写 Parquet；`PRICE_L2_CACHE_DIR` 可覆盖默认本地 L2 目录；run metadata 可通过 `RUN_META_PRICE_L2_CACHE=1` 记录 L2 缓存目录与覆盖概况
- Pydantic 校验：默认关闭；当前默认这样设计是为了不给常规回测与批量运行增加启动/校验成本。建议只在数据接入排查、离线审计、CI 守卫或问题复现时显式打开；`core.schema` 为轻量契约层，`core.dataframe_schema` 承接 `normalize_*`；只有 `pydantic_validate=1` 且实际进入 `maybe_validate_*()` 时才会按需加载 `core.models` / `pydantic`
- 信号预检：`precheck_tradable_topn`（默认 0），`topn_candidate_factor`（候补倍数，默认 1.0），`require_next_bar`（默认 1，缺 next_bar/行情视为不可成交并过滤）
- 横截面排名：策略 `STRATEGY_META.use_market_rank=True` 后，需提供 `build_market_features(df)`；框架会在单票 `trade_function` 前预计算全市场每日排名，并注入 `market_rank`、`market_pct_rank`、`market_rank_count`（可用 `market_rank_*_col` 覆盖列名）；`market_rank_passthrough_cols` 可把预计算阶段已算好的指标列一并注入，避免 `trade_function()` 重复 rolling；TopN 可直接通过 `sort_spec=["+market_rank"]` 使用
- 组合：`[portfolio] engine=legacy|slot|slot_broker|broker`，`empty_reentry_mode=fill_all|staggered`，`initial_capital`，`position_size_method`，`max_positions`，`lot_size`，`allow_partial_fill`，`cash_buffer_pct`
- 槽位分配 / 同日候选分散：`[portfolio_signal_allocation] slot_assignment_mode=fixed|round_robin`（仅 `legacy`/`slot`/`slot_broker`，控制同日多个空槽位先拿 TopN 的顺序，`round_robin` 通常是降低固定槽位收益集中度的首选），`enable_group_diversify=0|1`（同日候选分散总开关），`diversify_group_by=<signal列名>` + `max_per_group_per_day` + `group_cap_fallback=relax|strict`（仅在总开关开启时生效，例如 `industry`、`cluster_id`；`relax`=优先分散但尽量满仓，`strict`=宁可少买也不放宽）；旧配置继续写在 `[portfolio]` 中也兼容
- allocator 与 broker 现共享同一套组合信号预处理口径，候补合并、同日 `next_open` 补位顺序与窗口末日过滤保持一致。
- `position_size_method=score_weighted` 当前只在 `broker` 组合账户中生效；`legacy`/`slot`/`slot_broker` 仍按等槽位资金拆分口径运行，不会按 score 动态分配组合资金。
- `slot_broker` 复用 `slot` 的槽位分配与现金口径，但会额外输出券商账单式 `portfolio_orders.csv` / `portfolio_fills.csv`；其中 `portfolio_orders.csv` 会在写盘时合并策略订单与 attrs 中的 synthetic `risk_orders_df`，现可显式区分 `filled/skipped/rejected`，并额外暴露 `source=risk` 的风控订单；`portfolio_fills.csv` 会合并策略成交与 synthetic risk fills。
- 资金语义区别：`legacy`/`slot`/`slot_broker` 把 `max_positions` 当作槽位数，每个槽位是独立的等资金桶/子曲线；`broker` 只有一个全局现金池，`max_positions` 表示组合最多同时持有多少只股票，所谓“空位”就是当日卖出执行后剩余的可持仓名额，而不是预先锁死给某个槽位的一笔资金。
- `max_single_position_pct` 现已同时约束 `slot` / `slot_broker` 的实际买入预算：口径会先按隐含槽位数折算成“单槽位权益可滚动的仓位上限比例”，因此槽位盈利后可继续滚动复利，但单票仍不会超过当前槽位权益允许的比例上限。
- 例子：初始资金 `1000000`、`max_positions=2` 时，`legacy`/`slot`/`slot_broker` 默认仍是两槽位各 `500000`；`broker` 在 `position_size_method=equal` 下通常也是近似各半，但在 `position_size_method=score_weighted` 且两只候选 score 为 `9:1` 时，会按同一个全局账户把资金分成约 `900000:100000`，因此净值结果可能明显不同于 `legacy`/`slot`/`slot_broker`。
- 成本/约束：`[transaction_cost] enable`，`[trade_constraints] enable_no_trade_day/enable_limit/enable_volume_limit`；涨跌停幅可不填，默认主板 ±10%，科/创 ±19.8%，北交所 ±29.8%，ST ±4.9%，可用环境变量 `TC_LIMIT_UP_PCT/TC_LIMIT_DOWN_PCT` 覆写
- 性能：`STATE_MACHINE_JIT`，`NET_VALUE_JIT`，`n_jobs` / `batch_size`；`JOBLIB_BACKEND=auto|serial|loky|threading` 可覆盖批量回测调度形态，其中 `auto` 会按 `n_jobs`、price cache 能力和 threading guard 选择实际 backend；`BATCH_SCHEDULE_MODE=size_desc|none|code` 控制批量股票任务顺序，默认在可估算缓存行数时优先调度长任务以减少尾部等待
- AI：`[ai] provider=qwen|openai|codex`，`model`，`api_key/base_url/output_dir`，`candidates_per_iter`，`candidate_gen_workers`
- 诊断：`[diagnostics] enabled`，`multi_start_*`，`robust_lambda/robust_gamma`，`max_top1_profit_share`，`max_trade_return_hhi`，`min_multi_start_robust_score`
- 因子：`[factors] output_dir/registry_path/horizons/quantiles/min_cross_section_size/max_stocks_per_run`，`neutralize_size/neutralize_industry`，`min_validation_rankic/min_validation_icir/min_coverage_ratio/max_corr_with_pool`

详解见 `docs/handbook.md`。

---

## 输出与日志
- FAST_PIPELINE=1：运行时价格缓存与输出清理由 `core/runtime_cache.py` 承载；V1 结果通过 `PortfolioRunResult.summary_df_or_none()` / `require_artifacts()` 与 `PortfolioArtifacts.*_or_none()` 暴露，V2 结果通过 `EngineV2SessionResult.run_result` 暴露原生 intents/orders/fills/rejections/ledger；runner 不再写 `strategy_spec.json`，也不会触发 artifact writer
- FAST_PIPELINE=0：CSV 写入 `output/`（signal_data / stock_data / trade_data / return_date / return_date_with_returns / net_value_unique_date）
- run artifact 写盘由 `backtest/artifact_outputs.py` 统一负责；其中 stage 文件仍由 `backtest/stage_outputs.py` 落盘，signal / evaluation / allocator / broker / netvalue 低层 API 不再直接写 CSV
- V2 / ledger-style stage result 如包含 `portfolio_daily_state_df`，会额外输出 `net_value_unique_date/portfolio_daily_state.csv`，用于审计每日 active holdings、settled cash、pending proceeds、buying power、position value 与 equity；同一信息也会进入 V2 diagnostics / semantic gap `daily_state_summary`
- Web 策略库运行目录：`output/library/`
- Web 策略库详情页现支持“每日持仓回看”：可跟随净值图十字光标或直接指定交易日，查看类似券商持仓页的净值/资产/盈亏/持仓摘要，区分浮动盈亏与已实现盈亏，展示指定日期的成交/调仓摘要，并在“原始明细 / 按股票汇总 / 按槽位汇总”之间切换当前持仓视图；持仓股数现拆分为“有效股数 / 原始股数”，风控缩放后的有效股数会带标签提示；同时支持浏览按日持仓历史表，并导出当前焦点日持仓 CSV / Excel；若净值曲线最后一个交易日已空仓，详情页会优先回落到最近一个仍有持仓的交易日，避免“当日持仓”初始即为空；若每日持仓缓存缺失或无效，页面会明确提示重新回测生成新版缓存
- AI Web 前端静态资源目录：`output/ui/ai_frontend_dist/`
- AI 迭代输出默认目录：`output/ai_runs/`
- AI 日志默认目录：`output/logs/ai/`
- 因子研究默认输出：`projects/factor_research/output/`
- 运行元信息：`output/run_meta/<run_id>.json`
- 主程序回测诊断：`output/run_meta/<run_id>_diagnostics.json`
- 策略验真报告：`output/strategy_validation/<run_id>_<strategy_slug>/validation_report.json`
- 运行元信息包含 Git 信息与数据清单；若设置 `LOCAL_DATA_DIR`，默认会写入 `<LOCAL_DATA_DIR>/manifest.json`（可用 `DATA_MANIFEST_WRITE=0` 关闭）
- 结构化运行事件：`core.run_events.JsonlRunEventLogger` 提供 JSONL stage/event 记录基础能力；`RUN_EVENTS_JSONL=1` 会在 `run_meta` 目录写出 `run_events_<run_id>.jsonl`；Web 可通过 `/api/run_events` 与 `/api/run_events/<run_id>?lines=200` 读取事件尾部与阶段摘要
- 日志：`output/logs/backtest_<run_id>.log`
- 控制台：以 `[TAG]` 开头的行不再逐条打印，统一汇总；详细内容写入日志（`[ERROR]`/`[FAIL]` 仍直接输出）
- 可选净值图：`run.plot_net_value=1`
- `single` 模式在 `run.plot_net_value=1` 时会额外输出带实际买卖点标注的 K 线 HTML：`output/single_plots/<symbol>_candlestick_signals.html`

---

## 测试
- 基础：`python tests/test_basic.py`
- 校验：`python tests/test_schema.py`
- 执行语义：`python tests/test_execution_semantics.py`
- 风控/约束：`python tests/test_risk_control.py`，`python tests/test_risk_config.py`，`python tests/test_segment_order.py`
- 离线：`python tests/test_offline_smoke.py`
- 因子域：`python -m pytest projects/factor_research/tests -q`
- 端到端一致性：`python tests/test_end_to_end_consistency.py`
- 性能冒烟（含基线对比）：`python tools/perf_smoke.py`（首次可用 `--update-baseline` 生成基线；默认走 `tools/profile_backtest.py --case offline_smoke`，先做 1 次 warmup 再记录测量值，同时记录总耗时与结构化阶段耗时；profile 入口会显式打开阶段计时；存在 structured profile 时会优先用 `profile.elapsed_sec` 做基线比较；可用 `--warmup-runs 0` 关闭 warmup）
- 局部热路径：`python tools/hotpath_smoke.py --case price_slice,shared_slice,parquet_l2_roundtrip` 可验证日期切片、共享缓存切片与 Parquet L2 读取开销
- 性能预算：`python tools/performance_budget.py --report <perf-or-profile.json> --baseline tools/perf_baseline.json` 可把耗时预算作为结构化 gate。
- LLM/template 策略静态检查：`python tools/strategy_static_check.py <strategy.py>`，用于提前拦截缺失 `trade_function()`、策略内 `get_config()`、rolling/shift 前未排序和非法 `direction` 常量；legacy 策略迁移审计可显式加 `--allow-get-config`。

---

## Documentation Policy / Workflow
- 变更前先更新或确认目标文档；实现过程中同步更新进度，完成后同步索引。
- 涉及使用方式时同步更新根 `README.md`；涉及 V2 主线时同步更新 `projects/engine_v2/docs/README.md` 与对应 V2 目标文档。
- 修改代码不默认追求最小 diff；优先采用当前范围内最干净的边界和结构，避免技术债与结构债积累。
- V2 consumer cutover 必须先经过 shared session engine selector；不得在 CLI / AI / validation / Web 中各自复制 V2 分叉。

---

## 文档导航
`docs/README.md` -> 索引
`docs/handbook.md` -> 详细手册
`docs/ai/README.md` -> AI 工作流
`projects/factor_research/README.md` -> 因子域项目入口
`docs/validation/pydantic.md` -> Pydantic 校验
`docs/validation/strategy_validation.md` -> 策略验真
