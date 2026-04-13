# Engine V3 Phase 4 Materialized Snapshot Manifest Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在完成 local validation handoff 相关收尾后，重新进入下一阶段时的第一轮实施文档。

这一轮不碰真实 parquet 读取，也不接真实 V2 adapter，只补真实 data plane 之前最小但必要的一层：

- 当 `mysql_logical_snapshot` 已完成 materialization 时，V3 不再只知道“manifest 文件存在”
- V3 还要能读取这个 materialized snapshot manifest 的最小摘要，理解：
  - 快照版本
  - 数据格式
  - 字段
  - 分区键
  - 行数 / 文件数
  - 时间窗

这是从“路径感知”迈向“结构感知”的第一小步。

## 2. 本轮目标

本轮只做以下最小交付：

1. 定义 materialized snapshot manifest 的最小 summary 结构
2. 当 target `manifest.json` 已存在时，`inspect_dataset_entry()` 返回该 summary
3. CLI `inspect-dataset` 自动透出这个 summary
4. 为该 summary 增加测试与文档

## 3. 本轮边界

### 3.1 做什么

- 读取 `DatasetMaterializationPlan.target_manifest_path`
- 解析最小 manifest 字段
- 在 `DatasetInspection` 中新增 `materialized_snapshot_summary`
- 支持字段：
  - `dataset_id`
  - `status`
  - `snapshot_version`
  - `target_format`
  - `partition_fields`
  - `field_names`
  - `row_count`
  - `file_count`
  - `window`
- 若 manifest 存在但结构缺失，显式报错

### 3.2 不做什么

- 不读取 parquet / arrow 实体文件
- 不引入 pandas / duckdb / polars / pyarrow
- 不让 benchmark execution 直接消费 materialized snapshot
- 不定义复杂 schema registry

## 4. 设计原则

- `manifest first`：先理解已导出的快照结构，再谈真实数据扫描
- `summary only`：只提取最小摘要，不构建新的重量级数据对象
- `strict enough`：关键字段缺失直接报错，避免假装快照可用
- `no heavy deps`：保持零新增三方依赖

## 5. 计划交付物

代码：

- 更新 `projects/engine_v3/src/engine_v3/data/materialization.py`
- 更新 `projects/engine_v3/src/engine_v3/data/__init__.py`

测试：

- 更新 `projects/engine_v3/tests/test_dataset_materialization.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/benchmarks/README.md`
- 更新 `projects/engine_v3/tests/README.md`
- 回写本轮结果到本文档

## 6. 风险与控制

### 风险 A：manifest 字段设计过大，变成半套数据层

控制：

- 只读取 summary，不扩展成真实 loader
- 只保留当前下一步真正需要的结构信息

### 风险 B：对 ready 快照的判断仍然模糊

控制：

- `manifest.json` 存在只是第一步
- 若关键字段缺失，inspection 直接报错，不给伪 ready

### 风险 C：过早引入真实列式读取依赖

控制：

- 本轮明确禁止 parquet/duckdb/polars/pyarrow 依赖

## 7. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 更新 `src/engine_v3/data/materialization.py`
- [x] 更新 `src/engine_v3/data/__init__.py`
- [x] 更新测试
- [x] 更新 `projects/engine_v3/README.md`
- [x] 更新 `projects/engine_v3/benchmarks/README.md`
- [x] 更新 `projects/engine_v3/tests/README.md`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [ ] 仅提交 V3 目录改动

## 8. 预期验收条件

满足以下条件后，本轮结束：

- ready 的 logical snapshot inspection 能返回 materialized snapshot summary
- CLI `inspect-dataset` 能直接看到该 summary
- manifest 缺失关键字段时会显式失败
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动

## 9. 实施结果

### 9.1 已交付能力

- `inspect_dataset_entry()` 在 `mysql_logical_snapshot` 的 target `manifest.json` ready 时，已能返回 `materialized_snapshot_summary`
- summary 当前包含最小结构：
  - `dataset_id`
  - `status`
  - `snapshot_version`
  - `target_format`
  - `partition_fields`
  - `field_names`
  - `row_count`
  - `file_count`
  - `window`
- CLI `inspect-dataset` 自动透出该 summary，无需新增命令
- 若 materialized snapshot manifest 缺失关键字段，如 `snapshot_version` / `target_format` / `partition_fields` / `fields`，inspection 会直接报错

### 9.2 测试与验证

- 定向验证：
  - `python -m pytest projects/engine_v3/tests/test_dataset_materialization.py projects/engine_v3/tests/test_cli.py -q` -> `27 passed`
- 语法编译检查：
  - `python -m compileall projects/engine_v3/src/engine_v3`
- 全量验证：
  - `python -m pytest projects/engine_v3/tests -q` -> `79 passed`

### 9.3 复杂度控制结果

- 本轮仍未引入 parquet / duckdb / polars / pyarrow
- 本轮只做 manifest summary 解析，没有扩成真实列式 loader
- 这是 V3 进入真实 data plane 前的一层薄契约，不会反向污染 benchmark execution / validation 链
