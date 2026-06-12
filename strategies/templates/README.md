# Strategy Templates

本目录保留 V1 策略模板。当前主模板采用“薄模板 + 固定运行层”：

- `template.py`：AI 主要编辑的策略模板，只包含元信息与 Python hook。
- `runtime.py`：固定预处理、信号保护、兼容导出，不写策略逻辑。
- `timing_runtime.py`：固定读取指数/板块行情，并把行情交给择时 hook。
- `guardrails.py`：固定信号保护与 `sort_spec` 校验。

## 使用

1. 复制 `template.py` 到 `strategy_library/generated/`、`strategy_library/custom/` 或 `strategy_library/builtin/`。
2. 修改 `STRATEGY_META` 和 `<editable>` hook 内的 pandas/numpy 逻辑。
3. 保持 hook 签名稳定：
   - `build_index_timing_signal(index_df) -> Series`
   - `build_board_timing_signal(board_df) -> Series`
   - `build_market_features_hook(df) -> DataFrame`
   - `build_strategy_signals(df) -> (buy_cond, sell_cond, df)`
4. 运行静态检查：

```powershell
python tools/strategy_static_check.py strategy_library/generated/my_strategy.py
```

5. 指向策略并回测：

```powershell
$env:STRATEGY_MODULE="strategy_library.generated.my_strategy"
python main.py
```

## 规则

- 模块必须导出 `class Strategy(BaseStrategy)`，模板末尾的 `_RUNTIME.create_strategy_class(...)` 已处理。
- 策略仍是自由 Python，不是声明式 DSL；AI 可以在 hook 内自由组合指标、打分和条件。
- rolling / shift 由 runtime 先按 `trade_date` 排序后再进入 hook，hook 内不要反向排序或使用未来数据。
- `sort_spec` 的列必须在返回的 `df` 中存在，且适合排序。
- 不要在 hook 中直接写 `direction`、`buy_signal_raw`、`sell_signal_raw`；这些由 `guardrails.py` 固定生成。
- `use_market_rank=True` 时，`build_market_features_hook(df)` 必须返回 `trade_date`、`stock_code` 和 `market_rank_feature_col`。
