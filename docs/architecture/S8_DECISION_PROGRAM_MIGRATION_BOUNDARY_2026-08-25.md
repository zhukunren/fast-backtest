# S8 DecisionProgram 迁移边界

Status: WEB_TYPED_RUNTIME_MIGRATION_COMPLETE_S9_ENGINE_AUDIT_PENDING
Date: 2026-08-26
Depends-On: `docs/architecture/UNIFIED_FACTOR_RESEARCH_RUNTIME_BREAKING_REFACTOR_PLAN_2026-08-25.md`

本文记录 S8 的分层结论：27 个 Web owner 已进入 typed `FeaturePlan -> DecisionProgram` 路径并完成 exact
runtime pair，candidate matrix 已升级为 `equivalent`；S9 的独立 engine audit 仍需保持单独边界。

## 当前生产边界

Web 策略生产链现在是：

```text
PricePanel -> descriptor.FeaturePlan -> framework market features
  -> descriptor.DecisionProgram -> SelectionBatch -> engine DecisionBatch
  -> existing engine preset -> RunResult
```

root `strategy_library` owner 仍保留原 V1 `Strategy.compute_features/compute_signals` 路径，
不属于本轮迁移。当前事实源是 `docs/architecture/CURRENT_ARCHITECTURE.md`。因子 `FactorRunResult`、未来
`LabelStore` 和理论分层收益不能进入这条交易链。

## 候选迁移边界

S8 只允许定义和专项测试以下两个候选 owner：

- `FeaturePlan`：承接现有策略 feature 公式及其声明式 market source，输出与同一 RowSpace 对齐的
  因果 FeatureStore。
- `DecisionProgram`：只读取 FeatureStore、UniverseMask 和当前时点行情，输出 raw signal/priority/
  target intent；不拥有成交、T+1、涨跌停、费用、现金、持仓或 NAV。

`backtest` engine 仍接收现有 `Decision`；未来等价 `DecisionBatch` 的 engine-level 接线由 S9 单独验证。S8 不创建
生产 feature flag、shadow path、兼容 adapter 或因子到交易的隐式桥。

## 允许的离线证据工具

S8 现在提供 `tools/strategy_migration_digest.py` 和 `tools/strategy_migration_matrix.py`，只处理显式 JSON
证据，不加载策略、不读取生产
配置、不启动回测，也不被 `app/`、`backtest/`、Web 或 CLI 执行路径导入。快照必须提供同一行空间顺序的
四段数据：`features`、`market`、`raw_signal`、`topn`；每行必须带 `trade_date`/`stock_code` 或
`row_position`。identity 必须绑定 `strategy_name`、源码和 config SHA-256、data identity、窗口、engine、
`sort_spec` 与信号时点。

owner matrix 的 `run_identity` 按策略逐条绑定；全局 `run_identity` 只能声明 `per_owner` scope，不能用一份
共享窗口、引擎或阈值合同替代不同策略的 resolved identity。

```powershell
python tools/strategy_migration_digest.py freeze `
  --snapshot <stage-snapshot.json> `
  --output-dir <evidence-dir>

python tools/strategy_migration_digest.py compare `
  --baseline <baseline-evidence>/manifest.json `
  --candidate <candidate-evidence>/manifest.json

python tools/strategy_migration_matrix.py inventory `
  --repo-root . `
  --scope web_strategy_library `
  --expected-owner-count 27 `
  --output <inventory.json>

python tools/strategy_migration_matrix.py bind `
  --inventory <inventory.json> `
  --identity-map <per-owner-run-identities.json> `
  --output <bound-matrix.json>

python tools/strategy_migration_identity_map.py `
  --inventory <inventory.json> `
  --output <per-owner-run-identities.json>

python tools/strategy_migration_evidence.py record `
  --matrix <bound-matrix.json> `
  --owner <owner-path> `
  --stage-manifest <strategy-migration-manifest.json> `
  --financial-manifest <canonical-financial-manifest.json> `
  --output <captured-matrix.json>

python tools/strategy_migration_index_fixture.py `
  --output-dir <index-fixture-dir> `
  --codes 399006.SZ,000001.SH,000905.SH

python tools/strategy_migration_local_capture_batch.py `
  --matrix <inventory.json> `
  --output-dir <local-batch-dir> `
  --panel-path data/panel_cache/stock_daily.parquet `
  --stock-basic data/panel_cache/stock_basic.csv `
  --trade-calendar data/panel_cache/trade_calendar.csv `
  --auxiliary-data-dir <index-fixture-dir> `
  --allow-index `
  --stock-codes <explicit-codes>

python tools/strategy_migration_web_runtime_pair.py `
  --baseline <pre-typed-matrix.json> `
  --candidate <typed-matrix.json> `
  --output <runtime-pair-report.json>

python tools/strategy_migration_equivalence.py `
  --baseline <pre-typed-matrix.json> `
  --candidate <typed-matrix.json> `
  --pair-report <runtime-pair-report.json> `
  --output <equivalent-matrix.json>

python tools/strategy_migration_matrix.py audit `
  --matrix <inventory.json>

python tools/strategy_migration_matrix.py audit `
  --matrix <frozen-matrix.json> `
  --require-complete

python tools/strategy_migration_matrix.py freeze `
  --input <inventory-with-run-identity.json> `
  --output <frozen-matrix.json>

python tools/strategy_migration_matrix.py compare `
  --baseline <baseline-matrix.json> `
  --candidate <candidate-matrix.json>
```

`freeze` 为四个阶段分别写入 canonical artifact 和 SHA-256；`compare` 要求除源码 hash 外的身份完全
一致，并按固定阶段顺序报告首个 stage/row/key/value 差异；`audit --require-complete` 在证据不完整时非零
退出。工具只证明传入快照的字节级关系，不生成缺失
阶段、不推断旧/新实现等价，也不构成任何一个策略的迁移证据。当前 S8 范围固定为
`web/strategy_library/**/strategy.py` 的 27 个 Web owner，根 `strategy_library/**` 的 47 个 owner
明确不纳入本轮迁移、审计或阻断条件。Web owner-set digest 为
`d758c17ebefbdac260eb73d06293ad2425090090d5d253be2632d5dda6482f98`。
矩阵 scope 固定为 `web_strategy_library`；任何根策略混入该 scope 都会被矩阵工具拒绝。

基于真实 Parquet、sidecar 和 frozen index fixture 的 Web-only local profile，基础 capture 结果为
`27 captured / 0 blocked / 0 pending`。27 个 owner 均已绑定 source/config/run identity、features、market、
raw signal、topn 和 canonical financial digest；重复 capture 的 stage/financial digest 已通过 exact replay 检查。

`tools/strategy_migration_web_pair.py` 进一步用同一 Web `config.ini` 对 retired root implementation 和 Web
canonical owner 做真实 paired comparison；当前 27 个 owner 的 features、market、raw signal、TopN、成交和
financial digest 全部一致，报告字段为 `source_equivalence=true`。该结果完成的是源码所有权迁移证据，不能
替代独立 FeaturePlan/DecisionProgram candidate evidence。

`tools/strategy_migration_web_runtime_pair.py` 比较接线前 Web V1 runtime 与当前 typed Web runtime，27 个 owner
全部 stage/financial exact；`tools/strategy_migration_equivalence.py` 已将 candidate matrix 升级为
`equivalent`。Web 生产批量路径现在由 descriptor-owned `FeaturePlan` 和 `DecisionProgram` 产出 raw arrays，
selection、TopN、交易状态机、费用和 engine 仍沿用既有明确边界。

## 剩余边界

本轮 Web S8 迁移已完成；以下是完整统一重构计划仍未完成的 S9/正式验收边界：

- S9 engine-level `DecisionBatch` 接线及独立审计仍未完成；当前 exact pair 已覆盖 Web typed runtime
  产出的阶段和 financial digest，不把该结果扩展为新的 engine contract。
- clean worktree 下的 paired correctness/performance evidence。

现有 panel-native 迁移测试证明当前 V1 合同的输入顺序、prefix causality 和列所有权；typed Web runtime pair
已完成 27 个 owner 的逐阶段和 financial exact comparison。生产 Web batch 已切换到 typed path，root 策略仍
保持原路径且不属于本轮范围；不得增加 Web fallback/shadow，也不得把本证据扩展为未审计的其他 mode。
