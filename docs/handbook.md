# 项目手册 (Handbook)

## 1. 项目定位

急速回测系统用于 A 股策略回测，并扩展出独立的因子研究子系统。当前支持两条主线：

1. `curve` / `assess` / `single` 回测执行链
2. `projects/factor_research/` 因子研究链

## 2. 目录分层

```text
main.py                  # 程序入口（薄封装）
app/                     # 应用生命周期编排（校验、策略加载、执行、汇总、元数据）
  __init__.py            #   CLI 薄入口（run_application）
  backtest_session_service.py # CLI / Web 共用会话编排
  runtime_bootstrap_service.py # 运行前 bootstrap orchestration
  diagnostics_service.py #   回测诊断薄 orchestration 入口
  diagnostics/           #   单次诊断 / 多起始点复跑 / snapshot / 写盘 helper
  run_summary_service.py #   curve/assess/single 最终摘要输出
  run_summary_support.py #   assess 聚合与 curve 摘要纯计算 helper
  session_metadata.py    #   run metadata 状态写入 helper
  strategy_validation_service.py # 策略验真薄 orchestration 入口
  strategy_validation/   #   协议 / case runner / gates / reporting 子模块
  console.py             #   打印拦截与 TAG 聚合
  runtime.py             #   运行时上下文对象
config/                  # 配置模型与解析（INI + 环境变量）
  app_config.py          #   Facade + 缓存
  models.py              #   配置 dataclass
  parsing.py             #   基础解析器
  sections.py            #   按 section 组装
core/                    # 通用能力（异常、日志、执行策略、运行时缓存、运行上下文）
  strategy_spec.py       #   解析 STRATEGY_META 与风控配置
  strategy_runtime.py    #   运行时策略解析与缓存
  strategy_protocol.py   #   StrategyLike 协议
  trade_state_machine.py #   交易状态机（唯一实现）
  runtime_cache.py       #   RuntimeCache 运行时价格缓存与输出清理契约
  execution_policy.py    #   买卖执行时机策略
  runtime_reset.py       #   主执行链显式 reset 入口
  reset_registry.py      #   全局 reset 回调注册（兼容/测试 fallback）
  run_metadata.py        #   运行元数据构建与写入
  price_l2_cache.py      #   Parquet L2 行情缓存
  data_quality.py        #   轻量数据质量报告
  run_events.py          #   JSONL 结构化运行事件
  schema.py              #   轻量 schema attrs / sort contract
  dataframe_schema.py    #   DataFrame 规范化重逻辑（normalize_*）
  models.py              #   Pydantic 数据模型
strategies/              # 策略函数、策略元信息与模块内指标实现
  base.py                #   BaseStrategy 抽象类
  strategy_loader.py     #   动态加载与校验
  builtin/               #   生产策略
  custom/                #   用户自定义策略 (gitignored)
  templates/             #   策略模板
  generated/             #   AI 生成策略 (gitignored)
  validated/            #   经协议验真的 AI 策略
projects/
  factor_research/       # 独立因子研究项目
    factors/             #   因子定义域
      base.py            #     因子元信息、输出契约、build_factor 适配
      loader.py          #     因子模块加载与源码定位
      builtin/           #     内置基线因子
      templates/         #     因子模板
      generated/         #     生成因子（预留）
    factorlab/           #   因子研究域
      schema.py          #     评估请求/结果/注册表 dataclass
      validator.py       #     因子结构校验
      security.py        #     因子源码安全校验
      labels.py          #     forward return 标签
      neutralizer.py     #     市值/行业中性化
      evaluator.py       #     RankIC / ICIR / 分组收益 / 单调性
      selector.py        #     质量门槛与因子池相关性
      registry.py        #     因子注册表（JSONL）
      bridge.py          #     因子接入策略层的桥接接口
      runner.py          #     因子研究运行器
    tools/               #   因子项目工具入口
    tests/               #   因子项目测试
data/                    # 行情与交易日历读取
  data_loader.py         #   数据 Facade
  local_source.py        #   本地 CSV 数据源
  mysql_support.py       #   MySQL 数据源
  market_data.py         #   行情读取
  trade_calendar.py      #   交易日历
  universe_utils.py      #   股票池辅助
backtest/                # 回测域逻辑
  portfolio_runner.py    #   组合模式主编排（curve/assess/single 分发）
  context.py             #   回测显式上下文
  results.py             #   结构化回测结果/阶段结果/运行产物
  artifact_outputs.py    #   run artifact 写盘总入口
  single_runner.py       #   single 模式
  engine_one_stock.py    #   单票回测 orchestration
  engine_one_stock_data.py # 单票数据/窗口/输出 helper
  engine_one_stock_signals.py # 单票信号/状态机 helper
  engine_batch.py        #   批量调度 orchestration
  engine_batch_worker.py #   批量 worker 生命周期 helper
  engine_batch_support.py #  universe / industry / backend helper
  market_rank.py         #   全市场横截面特征预计算与日级排名注入
  engine_metrics.py      #   指标 orchestration
  engine_metrics_trade_ops.py # trade/equity helper
  engine_metrics_stats.py #  benchmark/statistics helper
  engine_metrics_fastpath.py # summary-only fastpath
  execution_semantics.py #   执行语义 helper（trade flag / entry-exit 收口）
  stage_outputs.py       #   组合阶段文件写盘单点
  signal/                #   信号: TopN、预检、板块择时
  allocation/            #   分配: 滚动持仓、交易段提取
  broker/                #   Broker: 计划、行情取价、执行循环
  netvalue/              #   净值: 持仓收益、合并、绘图
  evaluation/            #   评估: assess 模式、交易段汇总
  risk_control.py        #   风控
ai/                      # AI 策略生成框架（历史路径，当前不作为因子域入口）
integrations/            # 外部编排适配层（当前含 OpenClaw 独立集成目录）
web/                     # 策略库浏览器与回测 Web 服务
  server.py              #   Flask 服务入口
  library.py             #   策略库管理
  data_reader.py         #   数据读取
  execution.py           #   Web 共享执行链
  backtest_runner.py     #   Web 回测执行
tools/                   # 辅助脚本（切片核验、性能、多策略批测等；因子工具在 projects/factor_research/tools/）
tests/                   # 单测与 smoke
docs/                    # 项目文档
```

## 3. 主调用链路

`main.py`
-> `app.run_application()`
-> `run_backtest_session()`
-> `run_portfolio_backtest_result()`
-> `PortfolioBacktestRunner.run()`
-> `run_mode` 分支执行

### 3.1 `curve`

`_run_signal_pipeline()`
-> `backtest_all_stocks()`
-> `run_signal_pipeline()`
-> `build_all_trade_segments()`（可选；由 `run.build_topn_trade_segments_report` 控制）
-> `_run_portfolio_stage()`
-> `build_trade_segments()` + `merge_net_value_result_from_trading_dfs()`（legacy/slot/slot_broker）
或 `broker/runner.py:run_broker_portfolio()`（broker）

说明：`_run_signal_pipeline()` 会在 runner 层统一把 `trade_days` 规范化为 `pd.DatetimeIndex`，后续组合分配、broker 和评估阶段直接复用该契约。

### 3.2 `assess`

`_run_signal_pipeline(compute_metrics_override=False)`
-> `_run_portfolio_stage()`
-> `_build_assess_summary_from_segments()`（legacy/slot/slot_broker）
或 `_build_assess_summary_from_broker()`（broker）

### 3.3 `single`

`backtest.single_runner.run_single_stock()`
-> `backtest_one_stock(return_payload=True)`
-> 输出净值 DataFrame
-> 可选绘图：净值曲线 + 买卖点信号图

说明：
- `single` 模式对 `000300.SH` / `399001.SZ` 等指数代码会在读取不到 `stock_data` 时自动回退到 `index_data`
- 启用 `run.plot_net_value=1` 时，会在 `output/single_plots/` 额外写出带实际买卖点标注的 K 线 HTML

## 4. 返回契约（run_portfolio_backtest_result）

- `curve`：返回 `PortfolioRunResult`；`result.data` 为组合净值 DataFrame（含 `trade_date`, `sum_net_value`）
- `assess`：返回 `PortfolioRunResult`；`result.data` 为评估汇总 DataFrame（含交易笔数、胜负笔数、加权/未加权平均每笔收益率）
- `single`：返回 `PortfolioRunResult`；`result.data` 为单票净值 DataFrame（`trade_date`, `sum_net_value`）
- 运行产物：统一通过 `result.artifacts` 暴露嵌套产物，其中 `PortfolioArtifacts` 顶层只保留 `merged_df`、`signals`、`topn_segments`、`stage`
- Profiling：`result.stage_timings_sec` 暴露结构化阶段耗时；`profile_timing=1` 时会同步写入 run metadata
- 派生访问：摘要/诊断/导出统一通过 `PortfolioRunResult.summary_df_or_none()`、`PortfolioRunResult.require_artifacts()` 与 `PortfolioArtifacts.*_or_none()` / `*_or_empty()` 访问，不再直连旧平铺字段
- 结果对象构造：主链统一通过 `backtest/results.py` 中的显式工厂构造 `SignalPipelineResult` / `PortfolioStageResult` / `PortfolioArtifacts` / `PortfolioRunResult`
- app/web 边界：`RunSummaryService.print_final_summary()` 只接受显式 `PortfolioRunResult`；`web.exporter.export_run()` 只接受显式 `PortfolioArtifacts`，或携带 `artifacts` 的 `PortfolioRunResult`

说明：`app.run_application()` 通过 session 层依据 `run_mode` 走对应摘要打印分支，并把 session outcome 映射成 CLI 退出码：`0=success`、`2=config_validation...`、`3=load_strategy...`、`4=other soft failure`；未捕获异常仍保持 Python 默认 traceback + 非零退出。V2 CLI 仍在 `projects/engine_v2/` 独立孵化，不混入 `main.py`。
`PortfolioBacktestRunner` 内部返回结构化结果；最终控制台摘要和元数据由 session 层统一负责，Web JSON 导出由 Web 调用层显式触发。

## 5. backtest 关键模块

- `portfolio_runner.py`：组合模式主编排
- `context.py`：回测上下文对象（显式依赖；`strategy` 字段使用 `StrategyLike` 协议）
- `results.py`：结构化回测结果与运行产物（`BatchBacktestResult` / `SignalSelectionResult` / `SignalArtifacts` / `SignalPipelineResult` / `TradeSegmentsBuildResult` / `PortfolioRunResult` / `PortfolioStageResult` / `PortfolioArtifacts`）
- `artifact_outputs.py`：run artifact 写盘总入口；`stage_outputs.py` 负责 stage 文件写盘，signal / evaluation / allocator / broker / netvalue 低层函数只返回结构化结果
- `portfolio_runner.py`：模式级延迟导入主编排；broker / assess / single / plot / artifact writer 依赖只在实际运行分支中解析
- `allocation/__init__.py`、`netvalue/__init__.py`、`evaluation/__init__.py`：包级公开 API 懒导出，纯包导入不再提前装载重子模块
- `evaluation/assess.py`：assess 模式收益评估计算
- `evaluation/topn_signal_segments.py`：TopN 信号交易段分析
- `evaluation/trade_segment_summary.py`：交易段汇总报表
- `single_runner.py`：single 模式执行与绘图
- `engine_one_stock.py` + `engine_one_stock_data.py` + `engine_one_stock_signals.py`
- `engine_batch.py` + `engine_batch_worker.py` + `engine_batch_support.py`
- `market_rank.py`：全市场横截面特征预计算；在单票 `trade_function` 前按 `trade_date` 注入市场排名列
- `engine_metrics.py` + `engine_metrics_trade_ops.py` + `engine_metrics_stats.py` + `engine_metrics_fastpath.py` + `execution_semantics.py`
- `signal/processor.py` + `signal/inputs.py` + `signal/precheck.py` + `signal/board_cache.py`
- `allocation/allocator.py` + `allocation/segment.py` + `allocation/candidates.py` + `allocation/trade_extraction.py` + `allocation/reentry_policy.py`
- `broker/plan.py` + `broker/runner.py` + `broker/engine.py` + `broker/order.py` + `broker/portfolio_allocator.py`
- `netvalue/positions.py` + `netvalue/merge.py` + `netvalue/plot.py`
- `risk_control.py`
- `topn_trade_segments.py`：TopN 交易段报告编排
- `trade_calendar.py`：交易日归一化

更完整架构图见 `docs/architecture/CURRENT_ARCHITECTURE.md`。

## 6. 配置系统

配置主入口：`config/config.ini`（可被环境变量覆盖）

1. `config/models.py`：配置 dataclass
2. `config/parsing.py`：基础解析
3. `config/sections.py`：按 section 组装
4. `config/app_config.py`：Facade + 缓存

其中：
- AI 生成参数位于 `[ai]`
- 回测诊断与多起始点稳健性参数位于独立的 `[diagnostics]`
- 因子研究参数位于独立的 `[factors]`
- `[portfolio_signal_allocation]` 是 `legacy`/`slot`/`slot_broker` 的“同日槽位分配 / 候选分散”独立配置组；兼容旧配置继续写在 `[portfolio]` 中，但若两处同时存在，以 `[portfolio_signal_allocation]` 为准。
- `[portfolio_signal_allocation].slot_assignment_mode` 控制 `legacy`/`slot`/`slot_broker` 在同日多个可开仓槽位时的 TopN 分配顺序：`fixed` 保持固定槽位顺序，`round_robin` 按有信号的交易日轮转首槽位。
- `[portfolio_signal_allocation].enable_group_diversify` 是 `legacy`/`slot`/`slot_broker` 的同日候选分散总开关：`0` 关闭，`1` 开启。
- `[portfolio_signal_allocation].diversify_group_by` + `max_per_group_per_day` + `group_cap_fallback` 控制 `legacy`/`slot`/`slot_broker` 的同日候选轻量分散，且仅在 `enable_group_diversify=1` 时生效：`diversify_group_by` 必须是 `signal_df` / `merged_signals_candidates` 中的自定义列名，例如 `cluster_id`。当配置为 `industry` 时，系统会从 `stock_basic` / `pro.stock_basic` 自动映射补列。`strict` 表示达到组内上限后宁可留空也不放宽，`relax` 表示先按分组限额分散，不够槽位时再回补同组候选。
- 面向新用户可把它理解成两层“降集中度”旋钮：
  - 第一层：`slot_assignment_mode=round_robin`，用于打散“总是同一个槽位先拿到高排名信号”的集中现象；这是最温和、最推荐先试的一步。
  - 第二层：`enable_group_diversify=1`，用于限制“同一天过多候选来自同一行业/主题/簇”的集中现象；常见分组列是 `industry` 或 `cluster_id`。
- 常见起步方案：
  - 温和分散：`slot_assignment_mode=round_robin`，其余保持默认；适合先减少固定槽位收益集中，不明显改变持仓覆盖率。
  - 行业分散：`slot_assignment_mode=round_robin`、`enable_group_diversify=1`、`diversify_group_by=industry`、`max_per_group_per_day=2`、`group_cap_fallback=relax`；适合希望先分散、但仍尽量保持满仓。
  - 严格分散：`slot_assignment_mode=round_robin`、`enable_group_diversify=1`、`diversify_group_by=industry`、`max_per_group_per_day=1`、`group_cap_fallback=strict`；适合把行业集中度控制放在优先级更高的位置，但可能增加空仓。
- 参数直觉：
  - `diversify_group_by`：你想按什么维度限制集中度；可选的是候选信号表里已有的任意列，常见是 `industry`、`cluster_id`。
  - `max_per_group_per_day`：同一组当天最多拿几只；`1` 最严格，`2` 通常比较实用，`3+` 更接近轻约束。
  - `group_cap_fallback`：`relax` 表示“先分散，再尽量补满”，`strict` 表示“宁可少买，也不突破分散上限”。
- allocator 与 broker 现共享 `backtest/portfolio_signals.py` 的组合信号预处理，统一候补合并、排序、同日 `next_open` 补位顺序与窗口末日过滤口径。
- `exec_sell_timing=signal_close` 的卖出语义现统一为：正常情况下按卖出信号日收盘价成交；若当天因停牌/无量/跌停封死或成交量约束无法卖出，`legacy`/`slot`/`slot_broker` 与 `broker` 都会保留 `signal_close` 的触发来源，但顺延为后续首个可成交交易日按开盘价补卖。
- `exec_buy_timing=next_open` 的买入语义现补齐为：若某只候选在执行日因停牌/无量、涨停封死或成交量约束无法成交，`broker` 会继续按当日候补顺序补下一只，和 `legacy`/`slot`/`slot_broker` 的同日补位口径保持一致；失败买单不会顺延到后续交易日重试。
- `[portfolio].position_size_method=score_weighted` 当前仅影响 `broker` 组合账户；`legacy`/`slot`/`slot_broker` 仍保持等槽位资金拆分，并在净值合并阶段按槽位等权平均，因此高分候选不会像 broker 那样自动获得更高资金占比。
- `[portfolio].engine=slot_broker` 时，净值与仓位口径继续复用 `slot`，但会额外输出组合级 `portfolio_orders_df` / `portfolio_fills_df`；其中 `portfolio_orders_df` 现可显式区分 `filled/skipped/rejected` 与对应 `reason`，并会通过 `risk_orders_df` attrs 合并 synthetic 风控订单；fills 也会把策略成交与 synthetic risk fills 通过 `risk_fills_df` attrs 统一暴露给 stage output。
- `core.schema` 现只保留轻量契约；`core.dataframe_schema` 承接 `normalize_*` DataFrame 规范化逻辑。
- `pydantic_validate=1` 时才会真正按需导入 `core.models` / `pydantic` 并执行记录级抽样校验；默认关闭时不会为启动链引入这部分成本。
- `PRICE_L2_CACHE=1` 可启用 Parquet L2 行情缓存；默认目录为 `data_root/_price_l2_cache/stock_data`，可用 `PRICE_L2_CACHE_DIR` 覆盖。除 `PriceDataCache` 外，本地 `LOCAL_DATA_DIR/SAMPLE_DATA_DIR` 的 OHLCV 读取也会优先读取新鲜 L2，再回落 CSV。MySQL OHLCV 默认只走 MySQL，不读 L2；如需接入缓存，必须显式设置 `PRICE_L2_MYSQL_MODE=write_through|read_stale`。`write_through` 仅在 MySQL 读成功后回写缓存；`read_stale` 允许在缓存覆盖请求窗口时跳过 MySQL，适合只读快照或已预热场景。`PRICE_L2_MYSQL_CACHE_DIR` 可单独覆盖 MySQL L2 目录。`PRICE_L2_CACHE_WRITE` 控制从数据源读取后是否回写 Parquet，run metadata 可通过 `RUN_META_PRICE_L2_CACHE=1` 记录 L2 缓存目录与可用代码数。
- `core.data_quality.check_price_frame_quality()` 提供轻量行情完整性/异常值报告，覆盖缺列、日期乱序、重复交易日、OHLC 关系、成交量异常与极端收益，可作为数据接入和缓存生成后的审计入口。
- `core.run_events.JsonlRunEventLogger` 提供 JSONL 事件与 stage span 基础能力，字段包括 `run_id`、`event`、`stage`、`duration_ms` 等；主会话可用 `RUN_EVENTS_JSONL=1` 落盘到 `run_meta/run_events_<run_id>.jsonl`，Web API `/api/run_events` 和 `/api/run_events/<run_id>?lines=200` 可读取事件列表、尾部与阶段摘要。

### 策略横截面排名契约

需要“全市场排名 / 市场分位数”这类横截面因子的策略，应把排名放在批量信号链的市场预计算层，而不是在 TopN 合并阶段重复读取单票数据。策略启用方式：

```python
STRATEGY_META = {
    "use_market_rank": True,
    "market_rank_feature_col": "score",
    "market_rank_passthrough_cols": ["mom_20", "ma_20"],
    "market_rank_ascending": False,
    "sort_spec": ["+market_rank"],
}

def build_market_features(df):
    out = df.loc[:, ["trade_date", "stock_code", "close"]].copy()
    out["score"] = out["close"]
    return out.loc[:, ["trade_date", "stock_code", "score"]]
```

框架会先遍历股票池读取行情，调用 `build_market_features(df)` 生成窄表，再按 `trade_date` 做全市场排序，并在每只股票进入 `trade_function(df)` 前注入：

- `market_rank`：日内全市场名次，默认分数越大名次越靠前
- `market_pct_rank`：`market_rank / 当日有效股票数`
- `market_rank_count`：当日参与排名的股票数
- `market_rank_feature_col` 指定的原始特征列，默认 `score`
- `market_rank_passthrough_cols` 指定的额外特征列（可选）：随排名窄表一起按 `trade_date` 注入单票 `trade_function(df)`，用于复用 `build_market_features()` 已计算的 rolling/动量/均线等指标，避免在 `trade_function()` 内重复计算

这些列会随单票信号输出进入后续 TopN，因此 TopN 阶段只负责排序和截取，可直接用 `sort_spec=["+market_rank"]` 或组合其他排序列。若要改列名，可在 `STRATEGY_META` 中设置 `market_rank_output_col`、`market_rank_pct_col`、`market_rank_count_col`；若低值更优，设置 `market_rank_ascending=True`。

性能注意：横截面预计算默认保持串行，以避免无缓存场景并发打数据库或在 pandas rolling 上发生线程竞争。若已确认 `price_cache` 完整且本机数据/策略函数适合并行，可临时设置 `MARKET_RANK_N_JOBS=<N>` 做 A/B；若实测变慢，保留默认即可。

### 组合资金语义补充

- `legacy/slot/slot_broker`：`max_positions` 的核心语义是“槽位数”。每个槽位都像一个独立的等资金桶/子曲线，同日出现多个买点时，本质上是在给空槽位分配候选；因此即使某只股票分数更高，当前也不会因为 `score_weighted` 自动占用更多组合资金。
- `broker`：`max_positions` 的核心语义是“全局账户最多可同时持有多少只股票”。账户里只有一套现金和权益，所谓“空位”指的是当日卖出执行完成后，距离 `max_positions` 还剩多少个可持仓名额，并不是给每个 symbol 预留一份固定现金。
- `slot_broker`：在资金语义上仍属于 slot-like engine；与 `slot` 的区别只在于它会额外沉淀槽位级 `orders/fills`，并把风控减仓/加仓同时写成 synthetic risk fills / risk orders。当前 `orders` 已能表达 `filled/skipped/rejected`，Web 订单流水里也能看到 `source=risk` 的风控订单，更适合需要“像券商账单”的场景。
- `max_single_position_pct`：`slot` / `slot_broker` 现也会在实际下单预算阶段生效，但不再冻结成“按组合总初始资金换算的固定绝对值”；系统会先按隐含槽位数折算成单槽位权益的滚动上限比例，因此盈利槽位后续仍可继续放大仓位，同时保持组合级单票约束不失效。
- 候补顺序：四条路线现在共用同一套组合候选预处理口径；在 `exec_buy_timing=next_open` 下，如果当日某只候选因为停牌、无量、涨停封死或成交量约束买失败，`broker` 会像 `legacy`/`slot`/`slot_broker` 一样继续尝试当日后续候补，但不会把这张失败买单顺延到后续交易日。
- 资金分配影响：这也是为什么 slot-like 路线与 `broker` 的 TopN 名单即使已经对齐，最终净值仍可能明显不同。前者看起来更像“等权槽位组合”，后者看起来更像“一个真实组合账户按预算下单”。
- 例子：初始资金 `1000000`、`max_positions=2`、同日仅有两只候选时，`legacy`/`slot`/`slot_broker` 默认仍会理解成两个槽位各 `500000`。`broker` 在 `position_size_method=equal` 时通常也是近似各半；但如果 `position_size_method=score_weighted` 且两只股票 score 为 `9:1`，则 `broker` 会把同一账户中的预算分成约 `900000:100000`，而 slot-like 路线仍是 `500000:500000`。

统一获取方式：

```python
from config import get_config
cfg = get_config()
```

### 6.1 因子子系统运行契约

因子域通过独立入口运行，不嵌入主回测链：

- 推荐入口：`python projects/factor_research/main.py`
- 底层工具入口：`python -m projects.factor_research.factorlab.tools.evaluate_factor`
- 运行器：`projects.factor_research.factorlab.runner.FactorResearchRunner`
- 输入：因子模块（路径或 import path）+ 时间窗口 + `[factors]` 配置
- 过程：股票池加载 -> 因子面板计算 -> forward return 标签 -> train/validation/test 切分 -> RankIC/ICIR/分组收益 -> 注册表/产物写入
- 策略接入接口：`projects.factor_research.factorlab.bridge.attach_factor_module()` / `attach_factor_modules()` / `attach_registered_factors()`
- 批准因子列表：`projects.factor_research.factorlab.registry.FactorRegistry.load_approved_factor_refs()`

推荐的策略侧接入方式是在模板 `indicators` 区显式调用桥接函数，而不是把因子逻辑塞回主回测链。可直接参考 `strategies/templates/factor_driven_template.py`。

## 7. 输出目录结构

```text
output/
  signal_data/              # 信号数据（merged_signals.csv 等）
  stock_data/               # 股票行情缓存
  trade_data/               # 交易记录
  return_date/              # 交易日收益
  return_date_with_returns/ # 带收益的交易日数据
  net_value_unique_date/    # 净值曲线
  run_meta/                 # 运行元数据 JSON
                           # 以及主程序回测诊断 <run_id>_diagnostics.json
                           # 以及可选结构化事件 run_events_<run_id>.jsonl
  logs/                     # 回测日志
  multi_strategy/           # 多策略批量回测结果
  library/                  # Web 策略库运行态目录（config.ini / strategy.py / cache）
  ui/
    ai_frontend_dist/       # AI Web 前端构建产物
  ai_runs/                  # AI 迭代输出目录
  strategy_validation/      # 策略验真协议与正式报告输出
projects/factor_research/output/
  registry.jsonl            # 因子注册表
  <factor>_<run_id>/         # 因子研究产物（summary/panel/registry snapshot 等）
```

所有输出目录在 `.gitignore` 中已排除。清理方式：
- `CLEAR_OUTPUTS=1`：清理已知输出文件夹
- `CLEAR_ALL_TABLES=1`：递归删除所有 `.csv/.xlsx`

本地 scratch / 测试产物约定：
- `_codex_run/`：本地审查、候选策略和临时运行 scratch，已 gitignored，不作为可追溯产物。
- `_pytest_tmp*/`：测试临时目录，已 gitignored，`conftest.py` 会清理旧运行。

## 8. 常用命令

离线 smoke：

```bash
python tests/test_offline_smoke.py
```

离线口径基线回归：

```bash
pytest tests/test_offline_smoke_baseline.py -q
```

性能 smoke：

```bash
python tools/perf_smoke.py
python tools/profile_backtest.py --case offline_smoke
```

`perf_smoke.py` 默认走 `tools/profile_backtest.py --case offline_smoke`，会先做 1 次 warmup 再记录测量值，并同时记录总耗时与结构化阶段耗时；smoke 仍会注入 `RUN_QUIET=1`，但 profile 入口会显式打开阶段计时，因此 baseline JSON 中会稳定包含 `stage_timings_sec`。在存在 structured profile payload 时，smoke 会优先使用 `profile.elapsed_sec` 做基线比较，外层 subprocess 总耗时继续作为观测值记录；默认 warmup 用来吸收 Windows 文件系统/模块冷路径波动，避免一次正常运行被误判成性能回退，必要时可用 `--warmup-runs 0` 关闭。

批量回测 backend 覆盖：`JOBLIB_BACKEND=auto|serial|loky|threading`。默认 `auto` 会结合 `n_jobs`、price cache 能力和 threading guard 选择实际 backend；`serial` 用于确定性排障，`loky` 保留进程并行，`threading` 仍会在无法证明 price cache 覆盖全部股票时显式降级串行，避免多线程回落 MySQL 单连接池。`BATCH_SCHEDULE_MODE=size_desc|none|code` 控制批量股票任务顺序，默认在 cache 可估算行数时优先调度长任务，降低并行尾部等待；如需完全复现输入顺序可设为 `none`。

局部热路径 smoke：

```bash
python tools/hotpath_smoke.py --case price_slice,shared_slice,parquet_l2_roundtrip
```

其中 `parquet_l2_roundtrip` 覆盖 Parquet L2 写入后的读取开销，适合在启用 `PRICE_L2_CACHE=1` 前后做快速对比。

切片核验：

```bash
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

若目标日期无信号，`check_topn_slice.py` 会打印最近有信号的日期，方便继续做人工切片比对。

多策略批量回测：

```bash
python tools/multi_strategy_backtest.py
```

主程序回测：

```bash
python main.py
```

`python main.py` 现返回稳定退出码：`0=成功`、`2=配置校验失败`、`3=策略加载失败`、`4=其他软失败`；未捕获异常仍保留 traceback 与默认非零退出。

策略验真：

```bash
python tools/validate_strategy.py
```

协议模板默认使用 `docs/validation/strategy_validation_protocol_template.json`，输出落到 `output/strategy_validation/<run_id>_<strategy_slug>/`。

因子评估：

```bash
python projects/factor_research/main.py projects.factor_research.factors.builtin.price_volume_trend --summary-only
python projects/factor_research/main.py projects.factor_research.factors.builtin.price_volume_trend --n-jobs 8 --preload-prices --progress --summary-only
```

Web 策略库浏览器：

```bash
python -m web
```

OpenClaw 集成健康检查：

```bash
python integrations/openclaw/cli_adapter.py health
```

## 9. 维护约定

1. 文件列表必须使用 `sorted(..., key=str.casefold)`。
2. 任何 `shift()` / rolling 前必须先按 `trade_date` 排序。
3. 修改交易与合并逻辑后，必须提供可复现验证。
4. `FAST_PIPELINE=1` 为默认内存模式；`CLEAR_ALL_TABLES=1` 仅清理配置输出目录。
5. `FAST_PIPELINE=1` 下不会再写 `strategy_spec.json`，也不会触发 artifact writer；结果统一通过显式 result object 在内存中传递。
6. 修改环境变量且依赖 `get_config()` 观测结果的测试，优先使用 `tests_support.temporary_env()`；普通 `monkeypatch.setenv()` 可保留。
7. 需要完整本地行情样本的测试优先用 `tests_support.build_price_frame()` / `write_local_market_dataset()`；列别名、缺列、异常路径测试可以继续手写最小 CSV。
8. 测试临时目录统一放在 `_pytest_tmp/`（已 gitignored），conftest.py 自动清理旧运行。
9. 避免在 print 日志中使用 emoji（Windows GBK 编码兼容）。
10. 因子域保持与主回测链解耦；若要接入策略层，优先走 `projects.factor_research.factorlab.bridge`，不要把研究逻辑塞进 `backtest/`。
11. 指标实现保持在策略模块文件内，按策略自带所需 EMA/SMA/RSI 等计算，不再维护独立指标库。

