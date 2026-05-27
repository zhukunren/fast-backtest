# Engine V3 Phase 4 Columnar Snapshot Contract Plan (2026-05-20)

## 1. 文档定位

本文件是 V3 在完成真实 A 股 CSV 小样本 snapshot 接入之后的下一轮实施文档。

上一轮已经让 V3 具备：

- repo 内真实 A 股 CSV 小样本 snapshot
- manifest-backed run spec
- dataset inspection / preflight 对 `csv_panel_snapshot` 的支持
- 本地 run record 输出

本轮进入 Phase 4 的第一步，但只固定真实主战场数据导出的 contract，不直接实现全量导出、列式高性能 loader 或 array kernel。

## 2. 本轮目标

本轮只做以下最小交付：

1. 定义 materialized snapshot manifest 的最小 contract
2. 让 `mysql_logical_snapshot` 的 materialization plan 能预期该 manifest
3. 增加标准库实现的 snapshot preflight，校验 manifest、分片文件、字段、窗口、行数与 hash 元数据
4. 增加 CLI 入口，方便后续导出 d2 小样本后先做 contract 检查
5. 用测试冻结 contract 行为

## 3. 本轮边界

### 3.1 做什么

- 新增 `src/engine_v3/data/snapshot.py`
- 更新 data export surface
- 更新 CLI，新增 `preflight-snapshot`
- 补 snapshot manifest contract 测试
- 更新文档索引与 README

### 3.2 不做什么

- 不从 MySQL 导出真实数据
- 不引入 pandas / pyarrow / duckdb / polars
- 不实现 parquet / arrow 读取
- 不实现 ndarray / typed-buffer ranking kernel
- 不接 V2 adapter
- 不接主项目 `main.py`

## 4. Snapshot Manifest 最小 Contract

目标位置沿用 `DatasetMaterializationPlan.target_manifest_path`：

```text
benchmarks/data/<dataset_id>/manifest.json
```

最小结构：

```json
{
  "version": "2026-05-20.v1",
  "dataset_id": "d2_ashare_growth_pool_mysql_logical_20240101_20251231",
  "status": "ready",
  "source_dataset_id": "d2_ashare_growth_pool_mysql_logical_20240101_20251231",
  "snapshot_format": "csv",
  "window": {
    "start_time": "20240101",
    "end_time": "20251231"
  },
  "primary_keys": ["trade_date", "stock_code"],
  "columns": [
    {"name": "trade_date", "dtype": "date"},
    {"name": "stock_code", "dtype": "string"},
    {"name": "close", "dtype": "float64"}
  ],
  "row_count": 1000,
  "symbol_count": 50,
  "partitions": [
    {
      "path": "part-000.csv",
      "format": "csv",
      "row_count": 1000,
      "sha256": "<optional hex digest>"
    }
  ],
  "created_at": "2026-05-20T00:00:00Z",
  "notes": []
}
```

本轮允许 `snapshot_format` 为 `csv` / `parquet` / `arrow`，但只对 CSV 分片做 header 与可选 row_count/hash 校验。Parquet/Arrow 仅做 manifest/file existence contract 校验，真实读取留到下一轮。

## 5. 验收口径

完成后应满足：

- 对 pending d2，`inspect-dataset` 仍能给出 target manifest path
- 对已写入的 snapshot manifest，`preflight-snapshot --snapshot-manifest <path>` 能输出 ready JSON
- 对缺字段、缺分片、row_count 不一致或 hash 不一致，preflight 输出 blockers
- V3 tests 通过

## 6. 风险与控制

### 风险 A：把 contract 误解成已完成列式数据面

控制：
- 文档和 README 明确本轮只做 snapshot contract/preflight
- 不新增列式 runtime loader

### 风险 B：过早绑定 parquet/arrow 依赖

控制：
- 本轮只使用标准库
- 对 parquet/arrow 只检查 manifest 和文件存在，不读取内容

### 风险 C：导出流程和 V3 contract 脱节

控制：
- 先固定 manifest schema 与 preflight 输出
- 后续导出工具必须以该 preflight 为验收入口

## 7. 进度清单

- [x] 新增本轮实施文档
- [x] 新增 snapshot contract/preflight 模块
- [x] 更新 data export surface
- [x] 新增 CLI `preflight-snapshot`
- [x] 更新测试
- [x] 更新文档索引与 README
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 本轮改动仅限 V3 目录

## 8. 本轮结果

完成项：

- 新增 snapshot contract/preflight 模块：
  - `src/engine_v3/data/snapshot.py`
- 更新 data export surface：
  - `src/engine_v3/data/__init__.py`
- 新增 CLI：
  - `preflight-snapshot --snapshot-manifest <path> [--expected-dataset-id <id>]`
- 新增测试：
  - `tests/test_snapshot_manifest.py`
- 更新 CLI 测试：
  - `tests/test_cli.py`
- 更新文档：
  - `README.md`
  - `benchmarks/README.md`
  - `docs/README.md`

当前 snapshot preflight 能校验：

- manifest 可解析
- `status == ready`
- dataset id 与可选 expected id 一致
- primary key 存在于 columns
- partition row_count 汇总与 manifest row_count 一致
- partition 文件存在
- CSV header 包含 manifest columns
- CSV partition row_count 与 manifest 一致
- CSV trade_date 不越出 manifest window
- 可选 SHA256 与文件内容一致

本轮仍未实现：

- MySQL 导出流程
- parquet / arrow runtime loader
- ndarray / typed-buffer kernel
- V2 adapter

验证：

```bash
$env:TEMP='D:\tmp\engine_v3_pytest_tmp'; $env:TMP='D:\tmp\engine_v3_pytest_tmp'; python -m pytest -q -p no:cacheprovider
```

结果：

- `53 passed`
- 仅有既有 `pytest_freezegun` / `distutils` deprecation warnings
- 默认 pytest temp/cache 路径在当前机器存在权限问题，所以验证时显式使用 `D:\tmp` 并关闭 cache provider

本轮结论：

- V3 现在已经有 materialized snapshot manifest 的最小 contract 与可复现 preflight 入口。
- 后续 d2 小样本或全量导出完成后，应先生成 `benchmarks/data/<dataset_id>/manifest.json` 并通过 `preflight-snapshot`，再接入 runtime loader / panel kernel。

## 9. 退出条件

满足以下条件后，本轮结束：

- snapshot manifest contract 有 dataclass 与 preflight 实现
- CLI 可对 repo/临时目录中的 snapshot manifest 输出结构化 preflight 结果
- 测试覆盖 ready 与 blocker 场景
- README / docs index 已同步
- V3 tests 通过
