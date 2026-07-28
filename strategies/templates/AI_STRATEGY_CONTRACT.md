# AI Strategy Contract

Status: optional deep reference

本文件保留 V1 日线 TopN 策略的详细框架契约，供 Codex 在需要具体能力时按需读取，不是普通策略
迭代的默认上下文。默认操作流程见 `.agents/skills/strategy-research/SKILL.md`。当前
`iterative_template.py` 与 `template_legacy_1268.py` 只能用于端到端模板包比较；两者的初始策略体
和 metadata 不同，结果不能解释为上下文长度的因果效应。

## Scope

- 只生成 V1 日线 TopN 股票策略。
- 策略文件只输出特征列、买入候选、卖出意图和排序列。
- 实际成交、A 股 T+1、涨跌停/停牌/无量过滤、交易成本、TopN 分配、风控和净值由回测引擎处理。
- Codex 可以阅读完整源码、策略模板、运行日志、CSV 明细、run metadata 和回测结果；JSON 契约和中间产物只是稳定索引，不是能力边界。

## Capability Discovery

- `python tools/codex_strategy.py capabilities [--json]` 是开关、依赖、hook、factory wiring、
  运行前提和按需 recipe 的机器可读入口。
- capability registry 不是白名单。它描述框架组合方式；Codex 仍可实现任意因果、可复现且符合
  输入/输出协议的特征、规则、统计方法或模型。
- `market_passthrough` 只能修饰 `market_rank` / `market_breadth`；panel signal 与 panel feature
  可以独立选择，但必须满足 registry 报告的 panel 数据源和 fast-path 前提。
- `nav_risk` / `drawdown_risk` 暴露完整阈值和仓位比例字段，策略只声明配置，不复制风控状态机。
- `research_contract` 是按需能力，不属于默认 scaffold。选择它会生成完整研究合同占位符；不选择时
  保持中性空字段，Codex 可以先获取框架反馈。

## Execution Map

1. 框架导入策略模块，读取 `Strategy`、`STRATEGY_META`、`STRATEGY_SEMANTICS`、`STRATEGY_DESCRIPTION` 和 `STRATEGY_LIMITS`。
2. 固定 runtime 复制、标准化、校验并按 `trade_date` 升序准备单票 OHLCV 数据。
3. 若 `STRATEGY_META["use_market_features"] = True`，框架对每只股票调用 `build_market_features(df)`，拼接全市场后按 `market_rank_specs` 生成 `rank_col/pct_col/count_col`，按 `market_aggregate_specs` 生成日级市场宽度/聚合列，并注入 `trade_function(df)`。
4. `trade_function(df)` 调用规则优先 hook：`feature_engine -> entry_exit_rules -> priority_score`。
5. `apply_guardrails()` 严格校验条件类型与索引，写入标准 raw intent 列，并要求买入候选行上的
   `sort_spec` 值全部是有限实数；布尔值、数字字符串、`NaN` 和正负无穷都会失败。
6. 若启用指数或板块择时，框架在信号处理阶段过滤买入。

## Editable Model

`rule` scaffold 与 rule-first 参考策略使用这些区域：

- `feature_engine`：生成单票时序指标和中间列，例如均线、动量、波动率、量能、资金流。
- `market_feature_sources`：可选市场特征源，只生成 `mf_*` rank/aggregate source 或 passthrough 列。
- `entry_exit_rules`：直接生成一等规则输出 `buy_cond` 和 `sell_cond`，不要把规则生硬压成因子阈值。
- `priority_score`：生成 `STRATEGY_META["sort_spec"]` 引用的排序列。默认 `score` 只用于同日 TopN 候选排序。
- `index_timing`：可选指数择时 hook。
- `board_timing`：可选板块择时 hook。

## Expert Extensions

- scaffold profile 是高频策略研发起点，不是 Codex 的能力上限。
- `strategies.api.create_strategy_class()` 和 `strategies.api.create_template_runtime()` 支持可选 `build_panel_features/build_panel_signals`，用于全市场向量化、跨股票特征和 panel 信号路径。
- `build_panel_signals()` 调用公共 `strategies.api.finalize_signals(panel, buy_cond, sell_cond)` 输出 raw intent；不要在策略中复制 direction、涨跌停或 next-open 逻辑。
- 专家 hooks 必须保持 `stock_code/trade_date` 稳定排序、时间因果性和标准信号合同；成交、现金、持仓、成本与 NAV 仍归引擎所有。
- Codex 可以读取活动源码、测试和全部工具。策略源码只从 `strategies.api` 导入公共合同、工具和 factory；不要依赖实现子模块或复制框架实现。

## Research Contract

draft 候选可以暂时保留空研究字段；准备 promotion / sealed 证据时，`STRATEGY_META` 必须声明：

- `name`：稳定策略名，建议和文件名或候选编号一致。
- `hypothesis`：本策略试图验证的可审计假设。
- `required_fields`：研究审计字段，记录策略实际依赖的输入列，不控制行情读取。
- `price_columns`：可选运行字段；策略需要资金流等基础 OHLCV 之外的行情列时必须在这里声明，runner 据此加载列。基础 OHLCV 不需要重复声明。
- `universe_assumption`：股票池假设；默认使用 runtime 股票池，不要无依据写死 `symbols` 或 `locked=True`。
- `validation`：训练/样本内窗口和测试/样本外窗口。
- `expected_market_regimes`：策略预期适用的市场状态。

默认 scaffold 只提供中性运行结构，第一次 draft 回测不要求填完上述字段。缺失或不一致会写入
诊断产物，Codex 可先处理 compile、import、loader、signal 或回测反馈；promotion 时再由严格
authoring 与运行期合同硬阻断。sealed holdout 始终强制同一 promotion profile。

## Column Roles

- `buy_cond`：买入候选规则输出，`True` 只表示进入候选池，不保证成交。
- `sell_cond`：卖出意图规则输出，真实卖出仍受引擎规则处理。
- `score`：最终 TopN 排序列，尺度自由，但买入候选行必须是有限实数且不能是布尔值；不代表
  仓位权重。
- `mf_*`：市场特征预计算层输出或透传列，建议作为 `market_rank_specs[].feature_col` 或 `market_aggregate_specs[].source_col`。
- `*_rank/*_pct_rank/*_rank_count`：只有 `use_market_features=True` 且 `market_rank_specs` 声明后才由框架注入，除非在策略内自行生成非注入列。
- `market_*`：建议作为 `market_aggregate_specs[].output_col` 的前缀，例如 `market_pos_ratio`、`market_strong_ratio`。

## Market Feature Rules

- `build_market_features(df)` 输入通常是单只股票日线，不是完整市场截面。
- 不要在单票 df 内 `groupby("trade_date").rank()` 做横截面排名；横截面 rank 由框架拼接全市场后统一生成。
- `market_rank_specs[].feature_col` 建议使用 `mf_*`，不要使用最终排序列 `score`。
- `market_aggregate_specs[].source_col` 建议使用 `mf_*`，`output_col` 建议使用 `market_*`；支持 `mean/sum/median/count/min/max/std`。
- 每个 rank/aggregate source、output 和 passthrough 都必须使用策略派生列名。键、OHLCV、标准信号、
  `next_up_limit_ok` 与框架内部 `__...__` 列是硬保留列；需要使用原始字段时先复制到 `mf_*` 列。
- 聚合源会先转为数值，聚合时忽略 `NaN`，`count` 统计非空行。若宽度比例的分母应包含当日每个可用股票行，源列必须显式返回 `0/1`，不能用 `NaN` 代替 False。
- 市场宽度示例：`market_feature_sources()` 生成 `mf_is_up=(ret_1>0)`，`market_aggregate_specs=[{"source_col":"mf_is_up","output_col":"market_pos_ratio","agg":"mean"}]`，框架按日得到上涨占比。
- `source=off` 逐股路径同样支持市场宽度：框架先收集每只股票的 `build_market_features(df)` 结果，再拼接全市场按 `trade_date` 聚合。
- `market_feature_sources()` 只生成声明的 source/passthrough 列，不生成最终 `score/buy_cond/sell_cond`。
- `use_market_features=False` 时，禁止引用未自行生成的 `market_rank/mf_rank/*_pct_rank/*_rank_count/market_pos_ratio` 注入列。

## Signal Semantics

- 信号在 t 日收盘后形成，回测引擎在 t+1 开盘尝试成交。
- `buy_cond/sell_cond` 必须是布尔兼容 Series，索引与工作 DataFrame 完全一致；字符串真假值和静默重排会直接报错。
- 单票信号/交易 hook 必须保持输入 `trade_date/stock_code` 行、顺序和原始 OHLCV 不变，只新增特征与排序列。
- 框架内部 `build_market_features_hook()` 是键保持的特征投影，可只返回键和已声明特征；`build_panel_features()` 返回替换原行情的完整增量面板，必须保留全部键行和 OHLCV。
- `build_panel_signals()` 可只投影键、raw 信号和排序列，但必须保留完整键行与顺序；若返回 OHLCV 列，其值必须与输入一致。
- `buy_cond=True` 只表示进入买入候选，不保证成交。
- `sell_cond=True` 只表示生成卖出意图，真实卖出仍受引擎规则处理。
- `sort_spec` 只影响同一天多个候选之间的优先级，不代表仓位权重；框架自动以 `stock_code` 处理
  数值并列，策略不得把文本列当作优先级字段。
- `priority_score()` 可以参考 `buy_cond` 把非候选排到末尾，但不应替代 `entry_exit_rules()`。

## Agent Runner Boundary

- AI 生成的候选策略默认只写入 `strategy_library/generated/`。
- 候选可由 `codex_strategy.py scaffold` 创建；不要复制带默认公式的参考策略。实现到足以获取有用
  反馈后直接运行目标 `backtest`；独立 draft `check` 只用于定位问题，不是回测前置步骤。
- `strategy_library/validated/` 和 `strategy_library/builtin/` 需要人工确认或晋级流程，不作为默认写入目录。
- 策略文件不读取 MySQL 密码、环境变量密码或项目配置；它只输出信号、排序列和策略元信息。
- AI 不创建 `config.ini.ini`，不修改 `config/config.ini` 或 `config/config.local.ini` 来完成一次搜索回测。
- 目标窗口回测使用 `tools/codex_strategy.py backtest`；可信本地入口保留独立进程和超时，透传 `--n-jobs auto` 到现有 Joblib 全核并行，并调用底层 runner 进入主项目 V1 session。
- runner 默认 `panel.source=parquet`，避免策略搜索依赖 MySQL 密码；不要通过 override 传 `password/token/secret/api_key`。
- 源码安全、敏感 override 拒绝和输出目录隔离在所有 profile 下硬阻断；`--skip-static-check` 只跳过
  AST 诊断，不能跳过 security 或 compile。
- draft、legacy、skipped 产物不能作为晋级证据；promotion 前运行 `check --profile promotion`、
  `backtest --promotion` 和 `validate --promotion`。
- `main.py` 是人工直接运行完整项目的入口；`tools/multi_strategy_backtest.py` 是批量工具，不是 AI 单候选迭代的默认入口。
- `tools/codex_campaign.py` 管理可选 campaign 状态；`tools/benchmark_panel_fastpath.py`、`tools/inspect_run_artifacts.py`、`tools/perf_smoke.py` 和 `tools/hotpath_smoke.py` 分别提供高级性能与产物诊断。

## Framework And Promotion Contracts

这些是框架最终要求，不是“第一次 draft 必须静态证明全部正确”的清单。draft 运行会在最接近问题的
compile、import、loader、signal、schema 或 backtest 阶段报告；promotion 才把相应 authoring 诊断升级为门禁。

- 时序计算按 `trade_date` 升序并保持因果性；不得让未来价格参与当前信号。
- 策略输出对齐的布尔 raw intent 与排序列，保留输入键、行序和 OHLCV；标准信号由公共 guardrail 写入。
- 策略不直接读取项目配置或凭据，也不通过 override 传敏感值。
- 成交、持仓、现金、费用、可交易性、风控状态和 NAV 归框架所有，策略不复制这些状态机。

## Self Check

- 准备 promotion 时，`STRATEGY_META` 的研究契约字段是否和当前候选逻辑、数据依赖、股票池假设、训练/测试窗口一致？
- `sort_spec` 引用列是否在策略返回 df 中存在，且所有买入候选值都是非布尔的有限实数？
- `buy_cond/sell_cond` 是否直接表达规则，并与 `df.index` 对齐、`fillna(False)`？
- 单票信号与 panel 特征 hook 是否完整保留输入行情行和原始 OHLCV？特征/信号投影是否保留全部键行和顺序？
- 使用可选行情字段时，是否同时在 `required_fields` 记录审计依赖并在 `price_columns` 声明加载列？
- `score` 是否只作为候选优先级使用，是否避免把任意尺度 score 当作入场阈值？
- `use_market_features=True` 时，`market_feature_sources()` 是否生成所有 `feature_col` 和 `source_col`？
- `use_market_features=False` 时，是否避免引用未注入的 rank/pct/count 列？
- `STRATEGY_DESCRIPTION` 是否和实际规则、排序和市场特征一致？

## Validation

```powershell
python tools/codex_strategy.py capabilities --id <capability> --json
python tools/codex_strategy.py scaffold --name my_strategy --profile rule --capability market_rank
python tools/codex_strategy.py backtest `
  --module strategy_library.generated.my_strategy `
  --start-time 20240101 `
  --end-time 20260626 `
  --panel-source parquet `
  --n-jobs auto `
  --min-return 4.0 `
  --max-drawdown 0.35 `
  --min-win-rate 0.55 `
  --min-slots 2x2
# 仅在需要定位 draft 问题时：
python tools/codex_strategy.py check --module strategy_library.generated.my_strategy
# 以下命令只用于用户明确要求的 promotion：
python tools/codex_strategy.py check --module strategy_library.generated.my_strategy --profile promotion
python tools/codex_strategy.py backtest --module strategy_library.generated.my_strategy --start-time 20240101 --end-time 20260626 --promotion
python tools/codex_strategy.py validate --module strategy_library.generated.my_strategy --protocol <protocol.json> --promotion
python tools/perf_smoke.py
```
