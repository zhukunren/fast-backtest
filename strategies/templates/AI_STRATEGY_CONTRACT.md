# AI Strategy Contract

本文件是 AI 策略作者生成 V1 日线 TopN 策略时的外置契约。精简三段式模板在 `template_3stage.py`，当前完整基线模板保存在 `template_current_baseline.py`。

## Scope

- 只生成 V1 日线 TopN 股票策略。
- 不在策略文件里实现新的成交模型、资金曲线、组合状态机、手续费模型、撮合逻辑或数据库管线。
- 策略只输出排序列、买入候选和卖出意图；实际成交、A 股 T+1、涨跌停/停牌/无量过滤、交易成本、TopN 分配、风控和净值由回测引擎处理。

## Execution Map

1. 框架导入策略模块，读取 `Strategy`、`STRATEGY_META`、`STRATEGY_SEMANTICS`、`STRATEGY_DESCRIPTION` 和 `STRATEGY_LIMITS`。
2. 若 `STRATEGY_META["use_market_features"] = True`，框架对每只股票调用 `build_market_features(df)`，拼接全市场后按 `market_rank_specs` 生成 `rank_col/pct_col/count_col`，按 `market_aggregate_specs` 生成日级市场宽度/聚合列，并注入 `trade_function(df)`。
3. 框架对每只股票调用 `trade_function(df)`；模板通过 `factor_engine -> ranking -> signal` 三段生成指标、排序和信号。
4. `apply_guardrails()` 写入标准信号列。
5. 若启用指数或板块择时，框架在信号处理阶段过滤买入。

## Editable Model

核心策略只改三个区域：

- `factor_engine`：生成所有策略因子、中间列和可选 `mf_*` 市场特征源。
- `ranking`：生成 `STRATEGY_META["sort_spec"]` 引用的最终排序列，默认 `score`。
- `signal`：生成与 `df.index` 对齐的 `buy_cond` 和 `sell_cond`，末尾必须 `fillna(False)`。

高级可选 hook：

- `build_index_timing_signal(index_df)`：指数择时。
- `build_board_timing_signal(board_df)`：板块择时。

## Column Roles

- `score`：最终 TopN 排序列，只要求数值可排序，尺度自由。
- `signal_strength`：默认 0~1 阈值信号，适合绑定 `buy_threshold/sell_threshold`。
- `mf_*`：市场特征预计算层输出或透传列，建议作为 `market_rank_specs[].feature_col` 或 `market_aggregate_specs[].source_col`。
- `*_rank/*_pct_rank/*_rank_count`：只有 `use_market_features=True` 且 `market_rank_specs` 声明后才由框架注入，除非在 `trade_function()` 内自行生成。
- `market_*`：建议作为 `market_aggregate_specs[].output_col` 的前缀，例如 `market_pos_ratio`、`market_strong_ratio`。

## Market Feature Rules

- `build_market_features(df)` 输入通常是单只股票日线，不是完整市场截面。
- 不要在单票 df 内 `groupby("trade_date").rank()` 做横截面排名；横截面 rank 由框架拼接全市场后统一生成。
- `market_rank_specs[].feature_col` 建议使用 `mf_*`，不要使用最终排序列 `score`。
- `market_aggregate_specs[].source_col` 建议使用 `mf_*`，`output_col` 建议使用 `market_*`；支持 `mean/sum/median/count/min/max/std`。
- 市场宽度示例：`build_market_features()` 生成 `mf_is_up=(ret_1>0)`，`market_aggregate_specs=[{"source_col":"mf_is_up","output_col":"market_pos_ratio","agg":"mean"}]`，框架按日得到上涨占比。
- `source=off` 逐股路径同样支持市场宽度：框架先收集每只股票的 `build_market_features(df)` 结果，再拼接全市场按 `trade_date` 聚合。
- `build_market_features()` 只返回 `trade_date`、`stock_code`、声明的 `feature_col`、`source_col` 和 passthrough 列，不生成最终 `score/buy_cond/sell_cond`。
- `use_market_features=False` 时，禁止引用未自行生成的 `market_rank/mf_rank/*_pct_rank/*_rank_count/market_pos_ratio` 注入列。

## Signal Semantics

- 信号在 t 日收盘后形成，回测引擎在 t+1 开盘尝试成交。
- `buy_cond=True` 只表示进入买入候选，不保证成交。
- `sell_cond=True` 只表示生成卖出意图，真实卖出仍受引擎规则处理。
- `sort_spec` 只影响同一天多个候选之间的优先级，不代表仓位权重。

## Agent Runner Boundary

- AI 生成的候选策略默认只写入 `strategy_library/generated/`。
- `strategy_library/validated/` 和 `strategy_library/builtin/` 需要人工确认或晋级流程，不作为默认写入目录。
- 策略文件不读取 MySQL 密码、环境变量密码或项目配置；它只输出信号、排序列和策略元信息。
- AI 不创建 `config.ini.ini`，不修改 `config/config.ini` 或 `config/config.local.ini` 来完成一次搜索回测。
- 目标窗口回测默认使用 `tools/agent_strategy_backtest.py`；它会先跑静态检查，再进入主项目 V1 session，并把结果写到 `output/agent_strategy_runs/`。
- runner 默认 `panel.source=parquet`，避免策略搜索依赖 MySQL 密码；不要通过 override 传 `password/token/secret/api_key`。
- `main.py` 是人工直接运行完整项目的入口；`tools/multi_strategy_backtest.py` 是批量工具，不是 AI 单候选迭代的默认入口。

## Hard Rules

- rolling / shift / pct_change 前必须按 `trade_date` 升序。
- 禁止未来数据：`shift(-1)`、负周期 `pct_change`、`rolling(center=True)`、未来窗口、t+1 价格参与 t 日信号。
- 禁止直接调用 `get_config()`。
- 禁止手写 `direction/buy_signal_raw/sell_signal_raw/sell_signal`。
- 禁止自建交易状态机、持仓循环、资金曲线、手续费和涨跌停成交过滤。

## Self Check

- `sort_spec` 引用列是否在 `trade_function()` 返回 df 中存在？
- `score` 是否只作为排序列使用，阈值是否绑定到明确尺度的信号列？
- `buy_cond/sell_cond` 是否与 `df.index` 对齐并 `fillna(False)`？
- `use_market_features=True` 时，`build_market_features()` 是否返回所有 `feature_col` 和 `source_col`？
- `use_market_features=False` 时，是否避免引用未注入的 rank/pct/count 列？
- `STRATEGY_DESCRIPTION` 是否和实际因子、排序和信号一致？

## Validation

```powershell
python tools/strategy_static_check.py strategies/templates/template_3stage.py
python tools/strategy_static_check.py strategy_library/generated/my_strategy.py
python tools/strategy_backtest_smoke.py strategy_library.generated.my_strategy --no-web
python tools/agent_strategy_backtest.py `
  --module strategy_library.generated.my_strategy `
  --start-time 20240101 `
  --end-time 20260626 `
  --panel-source parquet `
  --n-jobs auto `
  --min-return 4.0 `
  --max-drawdown 0.35 `
  --min-win-rate 0.55 `
  --min-slots 2x2
python tools/perf_smoke.py
```
