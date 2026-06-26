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

- `docs/agent/AI_STRATEGY_FACTORY.md` 中的可审计证据协议是研究记录和候选晋级约束，不属于
  Pydantic 行级校验模型，也不应接入默认回测热路径。
- 配置级语义校验不依赖 Pydantic 开关。`exec_buy_timing=signal_close` 需要显式声明
  `signal_available_at=before_close`，否则会被 `core.config_validator.validate_config()` 拒绝。
- 策略元信息校验也不依赖 Pydantic 开关。`core.strategy_spec.get_strategy_spec()` 接受
  `use_market_features`、`market_rank_specs`、`market_aggregate_specs`、`market_feature_passthrough_cols`，
  并拒绝已移除的 `use_market_rank`、`market_feature_source_col`、`market_rank_ascending`
  等旧单 rank 字段。
  `use_market_features=True` 时必须至少声明非空 `market_rank_specs` 或 `market_aggregate_specs`；
  `market_aggregate_specs[].agg` 仅支持 `mean/sum/median/count/min/max/std`，输出列不能和源列、
  rank 输出列或 passthrough 列重名。
  `STRATEGY_SEMANTICS`、`STRATEGY_DESCRIPTION`、`STRATEGY_LIMITS` 只允许作为 dict 静态声明，不驱动回测执行。
- `tools/strategy_static_check.py` 会读取 `STRATEGY_LIMITS` 并对超预算的 rolling 窗口、rolling 次数、
  df 列赋值数量和 buy/sell 条件复杂度生成 warning；这些 warning 不会把策略判为失败。
- `core.schema` 保持轻量，只保留 attrs、sort helper 和 `SignalSchema`。
- pandas-heavy 规范化逻辑在 `core.dataframe_schema`。
- `core.validation` 只在校验开关开启且实际调用 `maybe_validate_*()` 时加载 Pydantic 模型。
- `projects/engine_v2/` 独立项目不参与主项目 Pydantic 行级校验链。
- 策略验真协议窗口必须落在当前数据 manifest 覆盖范围内；默认 full-window 起点使用
  `20240102`，避免早于 Parquet panel 最早交易日。
