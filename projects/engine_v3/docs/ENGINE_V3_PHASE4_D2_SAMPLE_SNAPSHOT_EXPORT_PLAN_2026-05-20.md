# Engine V3 Phase 4 D2 Sample Snapshot Export Plan (2026-05-20)

## 1. 文档定位

本文件是 V3 在完成 materialized snapshot manifest contract/preflight 之后的下一轮实施文档。

上一轮已经让 V3 具备：

- `MaterializedSnapshotManifest`
- `preflight_snapshot_manifest`
- CLI：`preflight-snapshot`
- CSV partition 的 header / row_count / window / SHA256 校验

本轮目标是让 d2 主战场逻辑数据集第一次按 V3 snapshot contract 落地一个小样本。

## 2. 本轮目标

本轮只做以下最小交付：

1. 新增 d2 sample snapshot export 编排代码
2. 从 d2 dataset manifest 读取逻辑边界、窗口、universe 规则与 target path
3. 支持通过可注入 reader 生成 CSV partition 与 `manifest.json`
4. CLI 新增 `export-d2-sample-snapshot`
5. 导出后自动跑 `preflight-snapshot` 语义校验
6. 用测试冻结导出产物、排序、hash、manifest 与 preflight 行为

## 3. 本轮边界

### 3.1 做什么

- 新增 `src/engine_v3/data/d2_export.py`
- 更新 data export surface
- 更新 CLI
- 新增测试
- 更新 README / docs index / benchmarks README
- 如当前环境可读取真实数据，则生成 d2 小样本 snapshot；如真实数据源不可用，至少保证导出器可复现、可测试、可在有数据环境执行

### 3.2 不做什么

- 不导出 d2 全量 2024-2025 数据
- 不引入 parquet / arrow runtime loader
- 不实现 array kernel
- 不接 V2 adapter
- 不改主项目 `main.py`
- 不修改 V1/V2 数据读取行为

## 4. 小样本定义

默认小样本：

- dataset_id：`d2_ashare_growth_pool_mysql_logical_20240101_20251231`
- start_date：`20240102`
- end_date：`20240131`
- max_symbols：`20`
- universe prefixes：沿用 d2 manifest 中的 `300` / `301` / `688`
- exclude_bj：沿用 d2 manifest
- exclude_st：沿用 d2 manifest

默认字段：

- `trade_date`
- `stock_code`
- `open`
- `high`
- `low`
- `close`
- `volume`
- `amount`
- `pre_close`
- `pct_chg`

排序要求：

- 所有输出行必须按 `trade_date`, `stock_code` 稳定排序
- 任何未来 rolling/shift 之前继续要求先按 `trade_date` 排序

## 5. 数据读取策略

代码层设计：

- `export_d2_sample_snapshot(...)` 接收可注入的 `stock_universe_reader` 与 `ohlcv_reader`
- 测试中使用 fake reader，避免依赖真实 DB
- CLI 默认尝试复用主项目 `data.get_all_stocks` 与 `data.read_ohlcv_from_mysql`

这样 V3 拥有自己的导出 contract 与编排，同时不把单元测试绑死到主项目 DB。

## 6. 目标产物

```text
benchmarks/data/d2_ashare_growth_pool_mysql_logical_20240101_20251231/
  manifest.json
  part-000.csv
```

`manifest.json` 必须满足上一轮固定的 snapshot contract，并能通过：

```powershell
python -m engine_v3.cli preflight-snapshot `
  --snapshot-manifest benchmarks/data/d2_ashare_growth_pool_mysql_logical_20240101_20251231/manifest.json `
  --expected-dataset-id d2_ashare_growth_pool_mysql_logical_20240101_20251231
```

## 7. 验收口径

完成后应满足：

- CLI 可执行 d2 小样本导出
- 导出器输出 `manifest.json` 与 `part-000.csv`
- CSV 行排序稳定
- manifest `row_count` / `symbol_count` / partition SHA256 与实际文件一致
- 导出结果通过 `preflight_snapshot_manifest`
- V3 tests 通过

## 8. 风险与控制

### 风险 A：当前环境没有真实 DB 或凭据

控制：
- 本轮实现可执行导出器与测试，不把测试依赖 DB
- CLI 在真实数据不可用时清晰失败，不生成半成品 ready manifest

### 风险 B：把小样本误解为性能证明

控制：
- dataset status 仍保持 d2 logical pending，不把小样本宣称为正式性能 benchmark
- README 中明确小样本只用于 data contract/runtime 接入

### 风险 C：V3 过度耦合主项目数据层

控制：
- 依赖主项目 reader 仅放在 CLI adapter 默认路径
- 核心导出器使用注入函数，测试不依赖主项目

## 9. 进度清单

- [x] 新增本轮实施文档
- [x] 新增 d2 sample export 模块
- [x] 更新 data export surface
- [x] 新增 CLI `export-d2-sample-snapshot`
- [x] 尝试生成 d2 sample snapshot
- [x] 跑 `preflight-snapshot`
- [x] 更新测试
- [x] 更新 README / docs index / benchmarks README
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 本轮改动仅限 V3 目录

## 10. 本轮结果

完成项：

- 新增 d2 sample export 模块：
  - `src/engine_v3/data/d2_export.py`
- 更新 data export surface：
  - `src/engine_v3/data/__init__.py`
- 新增 CLI：
  - `export-d2-sample-snapshot`
- 新增 d2 CSV sample snapshot：
  - `benchmarks/data/d2_ashare_growth_pool_mysql_logical_20240101_20251231/manifest.json`
  - `benchmarks/data/d2_ashare_growth_pool_mysql_logical_20240101_20251231/part-000.csv`
- 更新 dataset manifest：
  - `benchmarks/specs/datasets.json`
- 新增/更新测试：
  - `tests/test_d2_sample_export.py`
  - `tests/test_snapshot_manifest.py`
  - `tests/test_dataset_catalog.py`
  - `tests/test_cli.py`
- 更新文档：
  - `README.md`
  - `benchmarks/README.md`
  - `docs/README.md`

导出摘要：

- 时间窗：`20240102` 至 `20240131`
- 股票数：20
- 行数：440
- 字段：
  - `trade_date`
  - `stock_code`
  - `open`
  - `high`
  - `low`
  - `close`
  - `volume`
  - `amount`
  - `pre_close`
  - `pct_chg`
- CSV partition SHA256：
  - `5031595e68af8bb0e8252c65f22b2e4dcb48c6755bb3f255d496d6350a7031bb`

导出命令：

```powershell
$env:PYTHONPATH='D:\项目\急速回测_重构版\projects\engine_v3\src'
python -m engine_v3.cli export-d2-sample-snapshot `
  --project-root . `
  --start-date 20240102 `
  --end-date 20240131 `
  --max-symbols 20 `
  --scan-limit 500 `
  --created-at 2026-05-20T00:00:00Z
```

Preflight 命令：

```powershell
$env:PYTHONPATH='D:\项目\急速回测_重构版\projects\engine_v3\src'
python -m engine_v3.cli preflight-snapshot `
  --snapshot-manifest benchmarks\data\d2_ashare_growth_pool_mysql_logical_20240101_20251231\manifest.json `
  --expected-dataset-id d2_ashare_growth_pool_mysql_logical_20240101_20251231
```

Preflight 结果：

- `ready: true`
- `blockers: []`
- warning 仅为 CSV 日期范围摘要：`20240102..20240131`

测试验证：

```powershell
$env:TEMP='D:\tmp\engine_v3_pytest_tmp'
$env:TMP='D:\tmp\engine_v3_pytest_tmp'
python -m pytest -q -p no:cacheprovider
```

结果：

- `57 passed`
- 仅有既有 `pytest_freezegun` / `distutils` deprecation warnings

实现说明：

- `export_d2_sample_snapshot` 使用可注入 `stock_universe_reader` / `ohlcv_reader`，单元测试不依赖真实 DB。
- CLI 默认 adapter 尝试复用主项目 `data.get_all_stocks` 与 `data.read_ohlcv_from_mysql`。
- 导出器会扫描候选池，跳过指定窗口无行情的标的，直到收集到 `max_symbols` 个有数据标的或达到 `scan_limit`。
- 本轮没有实现 parquet / arrow runtime loader，也没有实现 array kernel。

本轮结论：

- d2 主战场逻辑数据集现在已有一个 V3-owned CSV 小样本 snapshot，可作为后续 loader / panel projection 的 contract 验收输入。
- d2 全量列式导出仍未完成，`columnar_export.status` 继续保持 `pending`。

## 11. 退出条件

满足以下条件后，本轮结束：

- d2 sample export 入口存在且可测试
- 导出产物 contract 可被 preflight 校验
- 若当前环境可读真实数据，则 repo 内有 d2 sample snapshot
- 若当前环境不可读真实数据，文档记录 blocker 与可复现命令
- V3 tests 通过
