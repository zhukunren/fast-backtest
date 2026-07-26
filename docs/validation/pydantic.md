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
python tools/data_quality_audit.py --target panel-manifest --input data/panel_cache/stock_daily.parquet
python tools/data_quality_audit.py --target point-in-time --input output/features.csv --available-at-col available_at
python tools/run_curated_regression.py --group gate
```

## 当前接入点

- `core.dataframe_schema.normalize_signal_frame()` -> `SignalRecord`
- `core.dataframe_schema.normalize_price_frame()` -> `PriceRecord`
- 交易记录 -> `TradeRecord`
- 回测指标 -> `BacktestMetrics`
- 未来外部验证报告 -> `core.external_validation.ExternalValidationReport`；该模型始终严格校验，
  不受 `PYDANTIC_VALIDATE` 抽样开关影响。

## 边界

- `config/coverage-groups-v1.json` 的六组 statement/branch/combined 棘轮和
  `mypy-v1-progressive.ini` 的渐进类型检查属于工程门禁，不受 `PYDANTIC_VALIDATE` 开关影响。
  coverage inventory 必须对 tracked 产品 Python 文件唯一归组或具名排除；全局 combined 下一目标
  保持 80%，不能用降低现有 75% 门槛替代分组改善。manifest floor 必须与
  `tools/coverage_grouping.py` 的独立 V1 精确合同一致，单独回退任一侧都会失败。
- `docs/agent/CODEX_ONLY_WORKFLOW.md` 中的 campaign、shortlist freeze、sealed holdout、
  Bonferroni 和 engine/protocol 可比性同样属于研究治理，不属于 Pydantic 行级校验。Codex 是
  唯一主动 agent；`tools/codex_strategy.py` / `tools/codex_campaign.py` 是治理入口。
  sealed protocol 语义 hash 必须在候选 discovery 前预注册，这一门禁也不受
  `PYDANTIC_VALIDATE` 开关影响。
- 配置级语义校验不依赖 Pydantic 开关。`exec_buy_timing=signal_close` 需要显式声明
  `signal_available_at=before_close`，否则会被 `core.config_validator.validate_config()` 拒绝。
  application 和批量工具会把 `backtest.engines.ENGINE_REGISTRY` 的只读 catalog view 显式传入
  config validator；`core/` 不反向 import `backtest/`，也不保存第二份 engine ID 白名单。
- Artifact schema/generation 校验同样不依赖 Pydantic 开关。frozen `ArtifactSpec` 在 staging/reader
  边界校验显式 catalog key、正向 path rule、cardinality、owner/schema、size 和 SHA-256；这不新增
  行级 Pydantic 模型，也不改变 `v1-schema-v2` manifest 协议。
- 外部验证就绪协议同样不依赖行级开关。`docs/validation/external_validation.md` 固定行情快照身份、
  五引擎配对、券商对账、资源测量和三态分类；缺可信输入时只能报告
  `deferred_external_data` 或 `not_production_capital_certification`。
- 策略元信息校验也不依赖 Pydantic 开关。`core.strategy_spec.get_strategy_spec()` 接受
  `use_market_features`、`market_rank_specs`、`market_aggregate_specs`、`market_feature_passthrough_cols`，
  并拒绝已移除的 `use_market_rank`、`market_feature_source_col`、`market_rank_ascending`
  等旧单 rank 字段。
  `use_market_features=True` 时必须至少声明非空 `market_rank_specs` 或 `market_aggregate_specs`；
  `market_aggregate_specs[].agg` 仅支持 `mean/sum/median/count/min/max/std`，输出列不能和源列、
  rank 输出列或 passthrough 列重名。
  策略可选研究契约字段包括 `name`、`hypothesis`、`required_fields`、`universe_assumption`、
  `validation` 和 `expected_market_regime(s)`；缺失这些字段默认只生成 warning，使用
  `python tools/validate_strategy_spec.py --module <module> --strict` 可将缺失项作为失败处理。
  `required_fields` 只记录研究审计依赖；基础 OHLCV 之外的运行时加载列由 `price_columns`
  声明。TemplateRuntime、V1 单票入口和 panel 入口会校验完整行情结果保持
  `trade_date/stock_code` 行、顺序和原始 OHLCV；键保持的特征/信号投影可省略价格列，
  但不能删改键行或改写返回的价格列。字符串信号与错位条件索引也会被拒绝；这些 fail-fast 契约不受
  `PYDANTIC_VALIDATE` 开关影响。
  `tools/agent_strategy_backtest.py` 写出的 `summary.suggested_decision`、`decision_authority=advisory`
  和 `evidence_policy` 是 agent 导航索引语义，不属于 Pydantic 校验模型；Codex 仍可读取源码、
  日志、CSV、run metadata 和完整协议产物，并在记录原因后覆盖 runner 建议。
  `universe_assumption` 只声明策略适用股票池假设，不负责读取或过滤股票池；运行层会解析实际
  Universe 并写入 run metadata / compiled plan，research audit 会对可验证的 symbols、prefixes、
  `exclude_bj`、`exclude_st` 不一致生成 warning，声明 `universe_locked` 时不一致会升级为 error。
  `STRATEGY_SEMANTICS`、`STRATEGY_DESCRIPTION`、`STRATEGY_LIMITS` 只允许作为 dict 静态声明，不驱动回测执行。
- `tools/strategy_static_check.py` 会读取 `STRATEGY_LIMITS` 并对超预算的 rolling 窗口、rolling 次数、
  df 列赋值数量和 buy/sell 条件复杂度生成 warning；这些 warning 不会把策略判为失败。
- `core.schema` 保持轻量，只保留 attrs、sort helper 和 `SignalSchema`。
- pandas-heavy 规范化逻辑在 `core.dataframe_schema`。
- `core.validation` 只在校验开关开启且实际调用 `maybe_validate_*()` 时加载 Pydantic 模型。
- `projects/engine_v2/` 独立项目不参与主项目 Pydantic 行级校验链。
- 策略验真协议窗口必须落在当前数据 manifest 覆盖范围内；默认 full-window 起点使用
  `20240102`，避免早于 Parquet panel 最早交易日。
- `panel-manifest` 审计检查 Parquet panel manifest 的行数、股票数、日期范围、重复键、必要列、
  source 配置 hash 和逐股票覆盖摘要；CLI 还会重算当前 Parquet 实际 SHA-256。
  panel/manifest 缺失、`file_sha256` 缺失或实际内容不匹配都是 hard failure，不是 warning。
- `point-in-time` 审计要求 `available_at <= trade_date`，用于因子、财报、行业或股票池快照等
  非价格数据的可见时间检查；缺少 `available_at` 或出现未来可见时间会失败。
