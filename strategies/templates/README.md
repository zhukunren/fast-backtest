# Strategy Templates

主项目保留 V1 日线 TopN 策略模板。默认生成入口是 `template.py`，它采用 rule-first 结构，适合本项目“AI 读源码、生成规则策略、回测、读取产物、继续迭代”的用法。

## 模板

- `template.py`：默认规则优先模板。核心 editable 为 `feature_engine/market_feature_sources/entry_exit_rules/priority_score`，另有 `index_timing/board_timing` 可选 hook。
- `template_original_full.py`：历史模块名兼容入口，直接复用 `template.py`，不再保存历史实现副本。
- `factor_template.py`：可选因子 TopN 模板；复制到 `strategy_library/generated/` 后通过 `market_rank_specs` 声明横截面排名。
- `AI_STRATEGY_CONTRACT.md`：外置 AI 策略契约，说明运行时边界、市场特征、信号语义和验证命令。
- `guardrails.py` / `runtime.py`：固定预处理、guardrails 和 `Strategy` 导出封装。
- `examples/minimal_momentum.py`：最小动量 TopN 示例。
- `examples/mean_reversion_example.py`：最小均值回归示例。
- `examples/market_rank_example.py`：横截面多 rank 示例。
- `examples/moneyflow_example.py`：资金流字段示例。

示例策略只说明写法；真实候选策略仍从 `template.py` 复制到 `strategy_library/generated/`。

## 默认结构

`template.py` 的默认语义是规则优先：

- `feature_engine(df)`：生成单票时序特征，如均线、动量、波动、成交量、资金流。输入已经由 runtime 复制、标准化并按 `trade_date` 升序排序。
- `market_feature_sources(df)`：可选市场特征源。只生成 `mf_*` source/passthrough 列，供框架拼全市场后计算横截面排名或市场宽度。
- `entry_exit_rules(df)`：直接生成一等规则输出 `buy_cond/sell_cond`。不要为了适配模板先把所有规则揉成因子。
- `priority_score(df, buy_cond, sell_cond)`：生成 `sort_spec` 引用列，默认 `score`。`score` 只表示同一天候选之间的 TopN 优先级，不代表仓位权重，也不等于入场规则。
- `build_index_timing_signal(index_df)` / `build_board_timing_signal(board_df)`：可选择时 hook；只有开启 `use_index_timing/use_board_timing` 时由框架使用。

固定 runtime 会执行预处理、保护行情行与 OHLCV、调用 hook，再由 `apply_guardrails()` 严格校验并写入标准 raw intent 列，最后导出 `Strategy`。

## 使用

1. AI 生成候选策略时，复制 `template.py` 到 `strategy_library/generated/`。`validated/` 和 `builtin/` 只接受人工确认后的晋级，不作为 AI 默认写入目录。
2. 先阅读 `template.py` 顶部 `CAPABILITY_MAP` 和本 README，确认策略需要的是普通时序规则、横截面排名、市场宽度、指数择时、板块成分过滤，还是组合使用。
3. 标准策略只编辑 `<editable>` 块和策略元信息。需要全市场向量化时，可以实现 factory 已声明的 `build_panel_features/build_panel_signals` 专家 hooks；不要复制 runtime、guardrails、持仓或成交实现。
4. 运行静态检查：

```powershell
python tools/strategy_static_check.py strategy_library/generated/my_strategy.py
```

默认模板布局检查：

```powershell
python tools/strategy_static_check.py strategies/templates/template.py --expected-editables feature_engine,market_feature_sources,entry_exit_rules,priority_score,index_timing,board_timing
```

5. 运行离线策略 smoke：

```powershell
python tools/strategy_backtest_smoke.py strategy_library.generated.my_strategy --no-web
```

6. 目标窗口回测使用可信本地 Codex 入口；`--n-jobs auto` 使用全部可用 CPU 核心，底层仍是同一条 V1 session：

```powershell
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
```

`main.py` 是人工直接运行完整项目的入口；Codex 高频生成、搜索和目标窗口回测使用 `tools/codex_strategy.py`。它保留独立进程、超时和运行身份，但在可信本地模式下不限制网络、子进程、本地凭据或 Joblib 并行；底层产物仍写入 `output/agent_strategy_runs/`。

## 功能选择

- 普通时序规则：保持 `use_market_features=False`，只改 `feature_engine()`、`entry_exit_rules()` 和 `priority_score()`。
- 横截面排名：设置 `use_market_features=True`，配置 `market_rank_specs`，在 `market_feature_sources()` 生成每个 `feature_col`。框架会注入 `rank_col/pct_col/count_col`。
- 市场宽度：设置 `use_market_features=True`，配置 `market_aggregate_specs`，在 `market_feature_sources()` 生成每个 `source_col`。框架会注入 `market_*` 聚合列。
- 指数择时：设置 `use_index_timing=True`，修改 `index_code` 和 `build_index_timing_signal()`。
- 板块成分过滤：设置 `require_board_member=True` 且填写 `board_index_codes`。
- 板块择时：设置 `use_board_timing=True` 且填写 `board_index_codes`，必要时同时设置 `require_board_member=True`。
- 风控：在 `risk_control` 中开启净值或回撤风控；风控只限制新开仓规模，不在策略模板里主动改组合状态。

## 专家能力

- `TemplateRuntime.create_strategy_class()` 与 `strategies.factory.create_strategy_class()` 均可接收 `build_panel_features` 和 `build_panel_signals`。
- panel hooks 面向全市场 DataFrame，可用于跨股票特征、向量化信号和跳过逐股 `trade_function` 的高性能路径；必须按 `stock_code/trade_date` 稳定排序并保持因果性。
- `build_panel_signals()` 使用公共 `trading.signal_guardrails.finalize_signals(panel, buy_cond, sell_cond)` 写入 raw intent；panel 引擎接受这对 raw 列，不要求策略复制 direction 或 next-open 可成交性实现。
- Codex 可以读取和使用仓库内全部活动工具；`tools/codex_strategy.py`、`tools/codex_campaign.py` 是正式入口，`tools/agent_strategy_backtest.py` 与 `tools/validate_strategy.py` 是其底层 worker。
- 可信本地调试可显式使用 `--allow-outside-generated` 和 `--skip-static-check`；常规候选与晋级证据仍应保留 generated 路径和静态检查结果。
- 性能诊断使用 `tools/benchmark_panel_fastpath.py`、`tools/perf_smoke.py` 和 `tools/hotpath_smoke.py`；产物检查使用 `tools/inspect_run_artifacts.py`。
- 静态检查和 `STRATEGY_LIMITS` 用于发现错误与记录复杂度，不是限制 Codex 阅读源码、组合高级 hooks 或使用工具的能力边界。

## 运行时边界

- `trade_function(df)` 只处理单只股票的日线序列，不知道当前组合持仓。
- 单票信号/交易 hook 只能新增特征和排序列，必须保持输入行、`trade_date/stock_code` 顺序及原始 OHLCV 不变。
- `build_market_features_hook()` 可投影为键和声明特征；`build_panel_features()` 必须返回保留全部键行与 OHLCV 的完整增量面板。
- `build_panel_signals()` 可投影为键、raw 信号和排序列，但必须保留完整键行与顺序，且不得改写任何返回的 OHLCV 列。
- `buy_cond/sell_cond` 必须是与工作 DataFrame 索引完全一致的布尔兼容 Series；字符串真假值和错位索引会报错。
- `buy_cond=True` 只表示进入买入候选，不保证成交。
- `sell_cond=True` 只表示生成卖出意图，真实卖出仍受引擎规则处理。
- `sort_spec` 只影响同一天多个候选之间的优先级，不代表仓位权重。
- `use_index_timing/use_board_timing` 默认在框架信号处理阶段过滤买入，不应在 `trade_function()` 重复过滤。
- `build_market_features(df)` 输入通常仍是单只股票，不是完整市场截面。
- 横截面 rank 只能通过 `market_rank_specs` 让框架生成，不要在单票 df 内 `groupby("trade_date").rank()`。
- 市场宽度只能通过 `market_aggregate_specs` 让框架生成；即使逐股读取，框架也会先拼接所有股票的 `build_market_features()` 结果，再按日聚合。
- `market_feature_sources()` 只生成可注入的 `mf_*` 特征、rank 源和 aggregate 源，不生成最终 `score`。
- `score` 是最终 TopN 排序列，只要求数值可排序，尺度自由。

## Agent 回测边界

- 策略文件不读取 MySQL 密码，也不应直接调用 `get_config()`。
- AI 不创建 `config.ini.ini`，不修改 `config/config.ini` 或 `config/config.local.ini` 来完成一次搜索回测。
- 需要临时覆盖运行参数时，使用 `tools/codex_strategy.py backtest --override key=value`；底层 runner 仍会拒绝把密码或 token 写入可复现 override 产物，本地凭据由可信运行环境提供。
- agent runner 默认 `--panel-source parquet`，让策略研究不依赖 MySQL 凭据。
- 研究契约 warning 在探索阶段是提示，不限制 Codex 继续阅读源码、日志、CSV 和 run metadata；严格契约只用于晋级、报告或发布前复核。
- 详细合约见 `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md` 和 `docs/agent/CODEX_ONLY_WORKFLOW.md`。

## 自检清单

- `STRATEGY_META["sort_spec"]` 引用列是否在策略返回 df 中存在？
- `STRATEGY_META` 的 `name/hypothesis/required_fields/universe_assumption/validation/expected_market_regimes` 是否和当前候选一致？
- `required_fields` 是否准确记录审计依赖；需要额外加载的行情列是否同时声明在 `price_columns`？
- `buy_cond/sell_cond` 是否与 `df.index` 对齐，并 `fillna(False)`？
- 是否出现 `shift(-1)`、负周期 `pct_change`、`rolling(center=True)` 或其它未来数据？
- rolling / shift / pct_change 前是否依赖 runtime 的 `trade_date` 升序输入，或在自定义 panel hook 中显式排序？
- 是否手写 `direction/buy_signal_raw/sell_signal_raw/buy_signal/sell_signal/next_up_limit_ok`，而不是调用公共 guardrail？
- 是否删除、重排行情行或改写原始 OHLCV？
- `use_market_features=True` 时，`market_feature_sources()` 是否生成所有 `feature_col/source_col/passthrough`？
- `use_market_features=False` 时，是否避免引用未注入的 rank/pct/count 或 `market_*` 列？
- 使用 `market_aggregate_specs` 时，`source_col` 是否是单票可计算列，`output_col` 是否没有和源列、rank 输出列或 passthrough 列重名？
- `STRATEGY_DESCRIPTION` 是否和实际规则、排序字段、市场特征一致？
- `contract_check.json` 是否为 `pass`，或 warning 是否已有明确解释？

字段单位见 `docs/strategy_field_dictionary.md`。
