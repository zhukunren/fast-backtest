# Pydantic 数据验证

Pydantic 行级校验用于数据审计和问题排查，不属于默认热路径。

## 开关

```powershell
$env:PYDANTIC_VALIDATE="1"
$env:PYDANTIC_VALIDATE_SAMPLE="200"
python tests/test_offline_smoke.py
```

或在 `config/config.ini`：

```ini
[run]
pydantic_validate = 1
pydantic_validate_sample = 200
```

说明：

- `pydantic_validate=0` 是默认值，避免批量回测为逐行校验支付成本。
- `pydantic_validate_sample <= 0` 表示全量校验。
- 推荐用于新数据源接入、脏数据复现、CI 审计和本地排查。

## 审计入口

```powershell
python tools/data_quality_audit.py --target offline-smoke
python tools/data_quality_audit.py --target local-source
python tools/run_curated_regression.py --group gate
```

## 当前接入点

- `core.dataframe_schema.normalize_signal_frame()` -> `SignalRecord`
- `core.dataframe_schema.normalize_price_frame()` -> `PriceRecord`
- 交易记录 -> `TradeRecord`
- 回测指标 -> `BacktestMetrics`

## 边界

- 配置级语义校验不依赖 Pydantic 开关。`exec_buy_timing=signal_close` 需要显式声明
  `signal_available_at=before_close`，否则会被 `core.config_validator.validate_config()` 拒绝。
- `core.schema` 保持轻量，只保留 attrs、sort helper 和 `SignalSchema`。
- pandas-heavy 规范化逻辑在 `core.dataframe_schema`。
- `core.validation` 只在校验开关开启且实际调用 `maybe_validate_*()` 时加载 Pydantic 模型。
- `projects/engine_v2/` 独立项目不参与主项目 Pydantic 行级校验链。
