# Strategy Templates

主项目只保留 V1 策略模板。

## 模板

- `template.py`：AI 策略作者使用的唯一权威入口和 TopN 日线策略模板，包含 `AI_STRATEGY_CONTRACT`、`AI_EXECUTION_MAP`、`AI_HOOK`、`AI_EDIT_TASK` 和 `<editable>` 块。
- `template_current_baseline.py`：当前完整模板快照，用于和三段式模板实测对比。
- `template_3stage.py`：三段式精简模板，核心 editable 只有 `factor_engine/ranking/signal`。
- `AI_STRATEGY_CONTRACT.md`：外置 AI 策略契约，供三段式模板生成时配套注入。
- `guardrails.py`：模板辅助约束。
- `examples/minimal_momentum.py`：最小动量 TopN 示例。
- `examples/mean_reversion_example.py`：最小均值回归示例。
- `examples/market_rank_example.py`：横截面多因子 rank 示例。
- `examples/moneyflow_example.py`：资金流字段示例。

示例策略只用于说明常见写法；真实策略仍从 `template.py` 复制。

## 使用

1. AI 生成候选策略时，只复制 `template.py` 到 `strategy_library/generated/`。`validated/` 和 `builtin/` 只接受人工确认后的晋级，不作为 AI 默认写入目录。
2. AI 策略作者先阅读文件顶部的 `AI_EXECUTION_MAP`，理解每个函数在回测链路中的调用顺序。
3. AI 策略作者只编辑 `<editable>` 块、`STRATEGY_META`、`STRATEGY_SEMANTICS`、`STRATEGY_DESCRIPTION` 和 `STRATEGY_LIMITS`，不要修改导入区、预处理区、`SIGNAL BLOCK` 和 `Strategy` 导出。
4. 运行静态检查：

```powershell
python tools/strategy_static_check.py strategy_library/generated/my_strategy.py
```

三段式模板结构检查：

```powershell
python tools/strategy_static_check.py strategies/templates/template_3stage.py --expected-editables factor_engine,ranking,signal
```

5. 运行离线策略 smoke：

```powershell
python tools/strategy_backtest_smoke.py strategy_library.generated.my_strategy --no-web
```

6. 对目标窗口回测时，AI 默认使用 agent-safe runner：

```powershell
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
```

`main.py` 是人工直接运行完整项目的入口；AI 高频生成、搜索和目标窗口回测应优先用 `tools/agent_strategy_backtest.py`，产物写入 `output/agent_strategy_runs/`。

## Agent 回测边界

- 策略文件不读取 MySQL 密码，也不应直接调用 `get_config()`。
- AI 不创建 `config.ini.ini`，不修改 `config/config.ini` 或 `config/config.local.ini` 来完成一次搜索回测。
- 需要临时覆盖运行参数时，使用 `tools/agent_strategy_backtest.py --override key=value`；包含 `password/token/secret/api_key` 等敏感字样的 override 会被拒绝。
- agent runner 默认 `--panel-source parquet`，让策略研究不依赖 MySQL 凭据；MySQL/TuShare 凭据只由外层人工环境或数据构建任务持有。
- `tools/multi_strategy_backtest.py` 适合人工批量回测或已收敛候选集合；AI 单候选迭代默认不要直接绕过 agent runner。
- 详细合约见 `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md` 和 `docs/agent/AI_STRATEGY_FACTORY.md`。

## 规则

- 模块必须导出 `class Strategy(BaseStrategy)`。
- `trade_function(df)` 必须保持单票 DataFrame 兼容。
- rolling / shift 前必须按 `trade_date` 排序。
- `sort_spec` 的列必须存在且为可排序数值。
- 策略只输出原始信号，交易状态机由引擎执行。
- 设置 `STRATEGY_META["use_market_features"]=True` 后启用市场特征预计算层，必须配置非空 `market_rank_specs` 或 `market_aggregate_specs`，并由 `build_market_features(df)` 生成每个 `feature_col`、`source_col` 和 passthrough 特征；框架会按日分别注入每组 `rank_col/pct_col/count_col`、市场宽度聚合列及声明的透传列，最终 `score/buy_cond/sell_cond` 仍在 `trade_function(df)` 中统一生成。
- `market_rank_specs` 是唯一横截面 rank 契约；旧的单 rank 字段 `market_feature_source_col`、`market_rank_ascending`、`market_rank_output_col`、`market_rank_pct_col`、`market_rank_count_col` 已移除。
- `market_rank_specs[].feature_col` 建议使用 `mf_*` 前缀，例如 `mf_rank_score`，避免和 `trade_function()` 最终排序列 `score` 混名。
- `market_aggregate_specs` 是日级市场宽度/聚合契约；`source_col` 由 `build_market_features(df)` 在单票上生成，框架拼接全市场后按 `trade_date` 计算 `output_col`，支持 `mean/sum/median/count/min/max/std`。
- 模板横截面示例输出 `mf_rank/mf_pct_rank/mf_rank_count`；多 rank 策略应按因子语义命名，例如 `mom_rank/mom_pct_rank/mom_rank_count`。
- 可选 `build_panel_features(panel)` / `build_panel_signals(panel)` 支持 panel fast path，但仍属于 V1 主引擎能力。
- 字段单位见 `docs/strategy_field_dictionary.md`。

## 对比模板

- 完整模板：`template_current_baseline.py`，保留长契约和细粒度 editable，适合审计和复杂策略生成。
- 三段式模板：`template_3stage.py`，把核心策略写作收敛为 `factor_engine -> ranking -> signal`，适合低上下文成本和批量生成实测。
- 两个模板都通过同一 `apply_guardrails()`/runtime 进入框架，方便用相同数据、相同 `STRATEGY_META` 口径对比。

## 适用范围

- `template.py` 只用于生成 V1 日线 TopN 股票策略。
- 策略模板不负责新的成交模型、资金曲线、组合状态机、手续费模型、撮合逻辑或数据库管线。
- 涉及这些能力时，应修改回测框架，而不是让策略文件绕过框架。

## 功能选择

- 普通技术指标策略：保持 `use_market_features=False`。
- 需要横截面排名、行业内排名、全市场分位数：设置 `use_market_features=True`，配置 `market_rank_specs`。
- 需要市场宽度、上涨家数占比、强势股占比、全市场收益中位数：设置 `use_market_features=True`，配置 `market_aggregate_specs`。
- 只需要单票均线、动量、波动：不要启用 `market_rank_specs` 或 `market_aggregate_specs`。
- `use_market_features=False` 时，`trade_function()` 输入 df 不包含 `market_rank_specs` 或 `market_aggregate_specs` 注入列；不要引用 `market_rank/mf_rank/*_pct_rank/*_rank_count/market_pos_ratio`，除非在 `trade_function()` 内自行生成。
- 只想大盘环境不好时不买入：设置 `use_index_timing=True` 并修改 `build_time_ok()`。
- 只想限制在指定板块成分股：设置 `require_board_member=True` 且显式填写 `board_index_codes`。
- `use_board_timing=True` 且 `require_board_member=False` 时，`board_index_codes` 不能留空。

## 路径选择

- 默认研究和生产回测优先使用 `panel.source=parquet` 且开启配置键 `use_panel_signal_hook=1`（内部字段为 `panel.use_signal_hook`），让策略的 `build_panel_features(panel)` / `build_panel_signals(panel)` 走 panel fast path。
- `source=off` 逐股路径继续保留，定位为旧 MySQL 单股表兼容、Parquet 缺失时的 fallback，以及验证 panel fast path 没有口径漂移的回归基准。
- 不要为两条路径维护两套策略逻辑；公共条件应放在同一个 helper 中，由 `trade_function(df)` 和 `build_panel_signals(panel)` 共同调用。
- 触及 `market_rank_specs`、`market_aggregate_specs`、`build_panel_features()` 或 `build_panel_signals()` 后，应使用专门的路径对比工具确认 TopN 和净值 digest 一致。

## 运行时边界

- `trade_function(df)` 只处理单只股票的日线序列，不知道当前组合持仓。
- `buy_cond=True` 只表示进入买入候选，不保证成交。
- `sell_cond=True` 只表示生成卖出意图，真实卖出仍受引擎规则处理。
- `sort_spec` 只影响同一天多个候选之间的优先级，不代表仓位权重。
- `use_index_timing/use_board_timing` 默认在框架信号处理阶段过滤买入，不应在 `trade_function()` 重复过滤。
- `build_market_features(df)` 输入通常仍是单只股票，不是完整市场截面。
- 横截面 rank 只能通过 `market_rank_specs` 让框架生成，不要在单票 df 内 `groupby("trade_date").rank()`。
- 市场宽度只能通过 `market_aggregate_specs` 让框架生成；即使 `source=off` 走逐股读取，框架也会先拼接所有股票的 `build_market_features()` 结果，再按日聚合。
- `build_market_features()` 只生成可注入的 `mf_*` 特征、rank 源和 aggregate 源，不生成最终 `score`。
- `score` 是最终 TopN 排序列，只要求数值可排序，尺度自由。
- `signal_strength` 是默认 0~1 阈值信号；`buy_threshold/sell_threshold` 默认只作用于它。

## 自检清单

- `STRATEGY_META["sort_spec"]` 引用的列是否在 `trade_function()` 返回 df 中存在？
- `sort_spec` 引用列是否为数值型，NaN 是否处理？
- `buy_cond/sell_cond` 是否与 `df.index` 对齐，并 `fillna(False)`？
- 是否出现 `shift(-1)`、负周期 `pct_change`、`rolling(center=True)` 或其它未来数据？
- rolling / shift / pct_change 前是否按 `trade_date` 升序？
- 是否手写 `direction/buy_signal_raw/sell_signal_raw/sell_signal`？
- `use_market_features=True` 时，`build_market_features()` 是否返回所有 `feature_col` 和 `source_col`？
- `build_market_features()` 是否避免生成最终 `score`，并改用 `mf_*` 作为 rank 源或透传特征？
- 使用 `market_aggregate_specs` 时，`source_col` 是否是单票可计算列，`output_col` 是否没有和源列、rank 输出列或 passthrough 列重名？
- `buy_threshold/sell_threshold` 是否只作用于 0~1 归一化信号列，而不是任意尺度 `score`？
- `use_market_features=False` 时是否避免引用未注入的 rank/pct/count 列？
- `use_board_timing` 或 `require_board_member=True` 时，`board_index_codes` 是否符合预期？
- `STRATEGY_DESCRIPTION` 是否和实际条件、排序字段一致？

## AI 策略作者契约

- 模块职责是自由计算指标、因子、模型分数和中间列，并按契约输出 `sort_spec` 引用列、`buy_cond`、`sell_cond`。
- `STRATEGY_SEMANTICS` 只声明策略类型、持有周期、市场和时间级别等意图，服务 AI 理解和策略库展示，不驱动回测执行。
- `STRATEGY_DESCRIPTION` 是统一解释出口，声明入场、出场、排序、市场特征、风险和数据假设，服务解释、比较和策略进化，不驱动回测执行。
- `STRATEGY_LIMITS` 是复杂度预算，供静态检查器生成 warning；默认不作为 hard error，也不限制 AI 的指标和模型选择。
- 各函数只约束返回格式和生效语义，不限制 AI 选择的指标、因子、模型或组合方法。
- `signal_strength/entry_gate/score` 只是默认示例写法；AI 可以删除、替换或不用。模板只约束函数输出格式和回测语义，不约束指标和方法。
- `score` 可以直接由规则、因子、模型输出或横截面特征生成，不需要先生成 `signal_strength`；但阈值条件应绑定到明确尺度的信号列。
- 回测框架负责实际成交、A 股 T+1、涨跌停/停牌/无量过滤、交易成本、TopN、风控和净值。
- 信号语义为 t 日收盘产生，订单由引擎在 t+1 开盘尝试成交。
- 输入必备字段为 `trade_date, stock_code, open, high, low, close, volume`。
- 常用可选字段为 `stock_name, amount, net_mf_amount, net_amount, net_amount_rate, pre_close, pct_chg`。
- 禁止直接调用 `get_config()`，禁止手写 `direction/buy_signal_raw/sell_signal_raw`，禁止自建交易状态机。
- 每个 `AI_HOOK` 说明该函数何时被框架调用、输入输出是什么、结果如何生效。
- 每个 `AI_EDIT_TASK` 说明当前 `<editable>` 块应完成的单一任务。
- 不再维护第二套薄模板，避免模板漂移；精简示例放在 `examples/`。
