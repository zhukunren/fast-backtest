# Strategy Templates

主项目只保留 V1 策略模板。

## 模板

- `template.py`：AI 策略作者使用的唯一权威入口和 TopN 日线策略模板，包含 `AI_STRATEGY_CONTRACT`、`AI_EXECUTION_MAP`、`AI_HOOK`、`AI_EDIT_TASK` 和 `<editable>` 块。
- `guardrails.py`：模板辅助约束。
- `examples/`：外置示例策略，只用于说明常见写法；真实策略仍从 `template.py` 复制。

## 使用

1. 复制 `template.py` 到 `strategy_library/generated/`、`strategy_library/custom/` 或 `strategy_library/builtin/`。
2. AI 策略作者先阅读文件顶部的 `AI_EXECUTION_MAP`，理解每个函数在回测链路中的调用顺序。
3. AI 策略作者只编辑 `<editable>` 块、`STRATEGY_META`、`STRATEGY_SEMANTICS`、`STRATEGY_DESCRIPTION` 和 `STRATEGY_LIMITS`，不要修改导入区、预处理区、`SIGNAL BLOCK` 和 `Strategy` 导出。
4. 运行静态检查：

```powershell
python tools/strategy_static_check.py strategy_library/generated/my_strategy.py
```

5. 运行离线策略 smoke：

```powershell
python tools/strategy_backtest_smoke.py strategy_library.generated.my_strategy --no-web
```

6. 指向策略并回测：

```powershell
$env:STRATEGY_MODULE="strategy_library.generated.my_strategy"
python main.py
```

## 规则

- 模块必须导出 `class Strategy(BaseStrategy)`。
- `trade_function(df)` 必须保持单票 DataFrame 兼容。
- rolling / shift 前必须按 `trade_date` 排序。
- `sort_spec` 的列必须存在且为可排序数值。
- 策略只输出原始信号，交易状态机由引擎执行。
- 设置 `STRATEGY_META["use_market_features"]=True` 后启用市场特征预计算层，必须配置 `market_rank_specs`，并由 `build_market_features(df)` 生成每个 `feature_col` 和 passthrough 特征；框架会按日分别注入每组 `rank_col/pct_col/count_col` 及声明的透传列，最终 `score/buy_cond/sell_cond` 仍在 `trade_function(df)` 中统一生成。
- `market_rank_specs` 是唯一横截面 rank 契约；旧的单 rank 字段 `market_feature_source_col`、`market_rank_ascending`、`market_rank_output_col`、`market_rank_pct_col`、`market_rank_count_col` 已移除。
- 模板默认单 rank 示例输出 `market_rank/market_pct_rank/market_rank_count`；多 rank 策略应按因子语义命名，例如 `mom_rank/mom_pct_rank/mom_rank_count`。
- 可选 `build_panel_features(panel)` / `build_panel_signals(panel)` 支持 panel fast path，但仍属于 V1 主引擎能力。
- 字段单位见 `docs/strategy_field_dictionary.md`。

## AI 策略作者契约

- 模块职责是自由计算指标、因子、模型分数和中间列，并按契约输出 `sort_spec` 引用列、`buy_cond`、`sell_cond`。
- `STRATEGY_SEMANTICS` 只声明策略类型、持有周期、市场和时间级别等意图，服务 AI 理解和策略库展示，不驱动回测执行。
- `STRATEGY_DESCRIPTION` 是统一解释出口，声明入场、出场、排序、市场特征、风险和数据假设，服务解释、比较和策略进化，不驱动回测执行。
- `STRATEGY_LIMITS` 是复杂度预算，供静态检查器生成 warning；默认不作为 hard error，也不限制 AI 的指标和模型选择。
- 各函数只约束返回格式和生效语义，不限制 AI 选择的指标、因子、模型或组合方法。
- `signal_strength/entry_gate/score` 只是默认示例写法；AI 可以删除、替换或不用。模板只约束函数输出格式和回测语义，不约束指标和方法。
- `score` 可以直接由规则、因子、模型输出或横截面特征生成，不需要先生成 `signal_strength`。
- 回测框架负责实际成交、A 股 T+1、涨跌停/停牌/无量过滤、交易成本、TopN、风控和净值。
- 信号语义为 t 日收盘产生，订单由引擎在 t+1 开盘尝试成交。
- 输入必备字段为 `trade_date, stock_code, open, high, low, close, volume`。
- 常用可选字段为 `stock_name, amount, net_mf_amount, net_amount, net_amount_rate, pre_close, pct_chg`。
- 禁止直接调用 `get_config()`，禁止手写 `direction/buy_signal_raw/sell_signal_raw`，禁止自建交易状态机。
- 每个 `AI_HOOK` 说明该函数何时被框架调用、输入输出是什么、结果如何生效。
- 每个 `AI_EDIT_TASK` 说明当前 `<editable>` 块应完成的单一任务。
- 不再维护第二套薄模板，避免模板漂移；精简示例放在 `examples/`。
