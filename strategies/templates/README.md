# Strategy Templates

主项目只保留 V1 策略模板。

## 模板

- `template.py`：TopN 日线策略模板，包含 `<editable>` 块。
- `guardrails.py`：模板辅助约束。

## 使用

1. 复制 `template.py` 到 `strategy_library/generated/`、`strategy_library/custom/` 或 `strategy_library/builtin/`。
2. 只编辑 `<editable>` 块和 `STRATEGY_META`。
3. 运行静态检查：

```powershell
python tools/strategy_static_check.py strategy_library/generated/my_strategy.py
```

4. 指向策略并回测：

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
- 可选 `build_market_features(df)` 支持全市场横截面排名。
- 可选 `build_panel_features(panel)` / `build_panel_signals(panel)` 支持 panel fast path，但仍属于 V1 主引擎能力。
