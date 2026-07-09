# AI Strategy Contract

本文件是 AI 策略作者生成 V1 日线 TopN 策略时的外置契约。默认模板是 `template.py`，采用 rule-first hook；`template_3stage.py` 只保留为旧三段式 A/B 对比，`template_current_baseline.py` 是长契约历史快照，`template_original_full.py` 是从该快照恢复出的原版完整模板副本，供人工审查对比。

## Scope

- 只生成 V1 日线 TopN 股票策略。
- 策略文件只输出特征列、买入候选、卖出意图和排序列。
- 实际成交、A 股 T+1、涨跌停/停牌/无量过滤、交易成本、TopN 分配、风控和净值由回测引擎处理。
- Codex 可以阅读完整源码、策略模板、运行日志、CSV 明细、run metadata 和回测结果；JSON 契约和中间产物只是稳定索引，不是能力边界。

## Execution Map

1. 框架导入策略模块，读取 `Strategy`、`STRATEGY_META`、`STRATEGY_SEMANTICS`、`STRATEGY_DESCRIPTION` 和 `STRATEGY_LIMITS`。
2. 固定 runtime 复制、标准化、校验并按 `trade_date` 升序准备单票 OHLCV 数据。
3. 若 `STRATEGY_META["use_market_features"] = True`，框架对每只股票调用 `build_market_features(df)`，拼接全市场后按 `market_rank_specs` 生成 `rank_col/pct_col/count_col`，按 `market_aggregate_specs` 生成日级市场宽度/聚合列，并注入 `trade_function(df)`。
4. `trade_function(df)` 调用规则优先 hook：`feature_engine -> entry_exit_rules -> priority_score`。
5. `apply_guardrails()` 写入标准信号列，并校验 `sort_spec` 所需列。
6. 若启用指数或板块择时，框架在信号处理阶段过滤买入。

## Editable Model

默认模板核心只改这些区域：

- `feature_engine`：生成单票时序指标和中间列，例如均线、动量、波动率、量能、资金流。
- `market_feature_sources`：可选市场特征源，只生成 `mf_*` rank/aggregate source 或 passthrough 列。
- `entry_exit_rules`：直接生成一等规则输出 `buy_cond` 和 `sell_cond`，不要把规则生硬压成因子阈值。
- `priority_score`：生成 `STRATEGY_META["sort_spec"]` 引用的排序列。默认 `score` 只用于同日 TopN 候选排序。
- `index_timing`：可选指数择时 hook。
- `board_timing`：可选板块择时 hook。

旧 `factor_engine -> ranking -> signal` 命名只属于 `template_3stage.py`，不再作为默认生成心智模型。

## Research Contract

每个候选策略的 `STRATEGY_META` 必须声明：

- `name`：稳定策略名，建议和文件名或候选编号一致。
- `hypothesis`：本策略试图验证的可审计假设。
- `required_fields`：策略实际依赖的输入字段。
- `universe_assumption`：股票池假设；默认使用 runtime 股票池，不要无依据写死 `symbols` 或 `locked=True`。
- `validation`：训练/样本内窗口和测试/样本外窗口。
- `expected_market_regimes`：策略预期适用的市场状态。

缺失这些字段时，`tools/agent_strategy_backtest.py` 会在 `contract_check.json` 和 `summary.json` 中给出 contract warning。探索阶段 warning 是审计提示，不限制 Codex 继续阅读源码、日志和明细产物；使用 `--strict-contract` 时才会把 warning 视为不可晋级，适合晋级、报告或发布前复核。

## Column Roles

- `buy_cond`：买入候选规则输出，`True` 只表示进入候选池，不保证成交。
- `sell_cond`：卖出意图规则输出，真实卖出仍受引擎规则处理。
- `score`：最终 TopN 排序列，只要求数值可排序，尺度自由；不代表仓位权重。
- `mf_*`：市场特征预计算层输出或透传列，建议作为 `market_rank_specs[].feature_col` 或 `market_aggregate_specs[].source_col`。
- `*_rank/*_pct_rank/*_rank_count`：只有 `use_market_features=True` 且 `market_rank_specs` 声明后才由框架注入，除非在策略内自行生成非注入列。
- `market_*`：建议作为 `market_aggregate_specs[].output_col` 的前缀，例如 `market_pos_ratio`、`market_strong_ratio`。

## Market Feature Rules

- `build_market_features(df)` 输入通常是单只股票日线，不是完整市场截面。
- 不要在单票 df 内 `groupby("trade_date").rank()` 做横截面排名；横截面 rank 由框架拼接全市场后统一生成。
- `market_rank_specs[].feature_col` 建议使用 `mf_*`，不要使用最终排序列 `score`。
- `market_aggregate_specs[].source_col` 建议使用 `mf_*`，`output_col` 建议使用 `market_*`；支持 `mean/sum/median/count/min/max/std`。
- 市场宽度示例：`market_feature_sources()` 生成 `mf_is_up=(ret_1>0)`，`market_aggregate_specs=[{"source_col":"mf_is_up","output_col":"market_pos_ratio","agg":"mean"}]`，框架按日得到上涨占比。
- `source=off` 逐股路径同样支持市场宽度：框架先收集每只股票的 `build_market_features(df)` 结果，再拼接全市场按 `trade_date` 聚合。
- `market_feature_sources()` 只生成声明的 source/passthrough 列，不生成最终 `score/buy_cond/sell_cond`。
- `use_market_features=False` 时，禁止引用未自行生成的 `market_rank/mf_rank/*_pct_rank/*_rank_count/market_pos_ratio` 注入列。

## Signal Semantics

- 信号在 t 日收盘后形成，回测引擎在 t+1 开盘尝试成交。
- `buy_cond=True` 只表示进入买入候选，不保证成交。
- `sell_cond=True` 只表示生成卖出意图，真实卖出仍受引擎规则处理。
- `sort_spec` 只影响同一天多个候选之间的优先级，不代表仓位权重。
- `priority_score()` 可以参考 `buy_cond` 把非候选排到末尾，但不应替代 `entry_exit_rules()`。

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

- `STRATEGY_META` 的研究契约字段是否和当前候选逻辑、数据依赖、股票池假设、训练/测试窗口一致？
- `sort_spec` 引用列是否在策略返回 df 中存在？
- `buy_cond/sell_cond` 是否直接表达规则，并与 `df.index` 对齐、`fillna(False)`？
- `score` 是否只作为候选优先级使用，是否避免把任意尺度 score 当作入场阈值？
- `use_market_features=True` 时，`market_feature_sources()` 是否生成所有 `feature_col` 和 `source_col`？
- `use_market_features=False` 时，是否避免引用未注入的 rank/pct/count 列？
- `STRATEGY_DESCRIPTION` 是否和实际规则、排序和市场特征一致？

## Validation

```powershell
python tools/strategy_static_check.py strategies/templates/template.py --expected-editables feature_engine,market_feature_sources,entry_exit_rules,priority_score,index_timing,board_timing
python tools/validate_strategy_spec.py --module strategies.templates.template --strict --skip-static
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
