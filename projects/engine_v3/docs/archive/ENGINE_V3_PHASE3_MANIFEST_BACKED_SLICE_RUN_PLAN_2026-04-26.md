# Engine V3 Phase 3 Manifest Backed Slice Run Plan (2026-04-26)

## 1. 文档定位

本文件是 V3 在补完 local run record 之后的下一轮实施文档。

上一轮已经让 fixture batch run 具备：

- 稳定 `output_root/run_id` 目录
- `run_record.json`
- run-level artifact paths
- CLI `--output-root` / `--run-id`

本轮采纳“继续孵化，但下一轮必须从外围工具链转向真实数据小样本验证”的建议。

检查现状后，主战场数据 `d2_ashare_growth_pool_mysql_logical_20240101_20251231` 仍是
`logical_snapshot_pending_export`，本地 columnar snapshot 尚未就绪。

因此本轮不伪造“已完成真实 benchmark”，而是先补一层可复现的 manifest-backed slice run 与 preflight gate：

- 有真实/小样本数据时，可以用一个 run manifest 固定 dataset/template/window/output
- 数据未就绪时，preflight 必须明确给出 blocker
- 后续真实小样本接入时，不再靠一长串临时 CLI 参数

## 2. 本轮目标

本轮只做以下最小交付：

1. 定义 fixture batch slice run manifest contract
2. 支持从 run manifest 执行 `run-fixture-batch`
3. 支持 run manifest preflight，显式检查 dataset readiness、template dir、output root
4. 将 workload_id / run_manifest_path 写入 run record metadata
5. 保持真实主数据未 materialize 时不可误判为可运行

## 3. 本轮边界

### 3.1 做什么

- 新增 run manifest loader
- 新增 run manifest preflight
- 新增 CLI：
  - `preflight-fixture-batch-manifest`
  - `run-fixture-batch-manifest`
- 继续复用上一轮 `write_fixture_batch_run_record()`
- 测试使用临时 fixture manifest，不把 fixture 当作真实 benchmark 成果

### 3.2 不做什么

- 不连接 MySQL
- 不导出 parquet / arrow
- 不新增数据库或 registry
- 不把 d1 单票 smoke 当作主战场性能证据
- 不替换现有 `run-fixture-batch` 参数式入口
- 不接 V2 adapter

## 4. 设计原则

- `manifest before real run`：真实小样本验证前必须先有可复现 run spec
- `preflight before execute`：数据或模板未就绪时先报 blocker，不伪造运行成功
- `metadata linkage`：run record 必须记录 workload_id 与 run_manifest_path
- `no fake benchmark`：d2 未 materialize 前，只能说“入口已准备”，不能说“真实 benchmark 已完成”

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/research/run_manifest.py`
- 更新 `projects/engine_v3/src/engine_v3/research/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_run_manifest.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 回写本轮结果到本文档

## 6. 最小 run manifest 草案

```json
{
  "version": "2026-04-26.v1",
  "run_kind": "fixture_batch",
  "workload_id": "w1_ashare_daily_topn_medium_research",
  "benchmark_id": "fixture_batch_benchmark",
  "dataset_manifest": "datasets.json",
  "dataset_id": "fixture_panel",
  "template_dir": "templates",
  "request_id_prefix": "fixture_batch",
  "start_date": "20260102",
  "end_date": "20260106",
  "forward_return_field": "next_ret_1",
  "top_n": 3,
  "output_root": "runs",
  "run_id": "optional_explicit_run_id"
}
```

路径规则：

- 相对路径默认按 run manifest 文件所在目录解析
- CLI 可覆盖 `--output-root` / `--run-id`
- dataset manifest 仍复用现有 `DatasetCatalog`

## 7. 风险与控制

### 风险 A：又变成 fixture-only 外围工具

控制：
- preflight 输出 dataset source/status/readiness
- 文档明确本轮不是宣布真实 benchmark 完成
- run record 记录 workload_id，为后续真实 workload 接入留钩子

### 风险 B：manifest 和参数式 CLI 分叉

控制：
- manifest 执行内部复用 `run_fixture_batch()` 与 `write_fixture_batch_run_record()`
- 参数式 CLI 保留，manifest CLI 只是更可复现的入口

### 风险 C：真实数据未就绪却被误跑

控制：
- preflight 对非 `csv/csv_fixture` 或未 ready dataset 给出 blocker
- execute 阶段仍让 loader 拒绝不支持 source_type

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/research/run_manifest.py`
- [x] 更新 `src/engine_v3/research/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 更新 `src/engine_v3/research/batch.py`
- [x] 新增 `tests/test_run_manifest.py`
- [x] 更新 `tests/test_cli.py`
- [x] 更新 `projects/engine_v3/README.md`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 本轮改动仅限 V3 目录

## 9. 本轮结果

完成项：

- 新增 `FixtureBatchRunManifest`，支持用 JSON 固定 dataset manifest、dataset id、template dir、时间窗、output root 与 run id。
- 新增 `preflight_fixture_batch_run_manifest()`，输出 readiness、blockers、dataset inspection、template refs 与 output root warning。
- 新增 `execute_fixture_batch_run_manifest()`，从 manifest 复用既有 `run_fixture_batch()` 与 `write_fixture_batch_run_record()`。
- CLI 新增：
  - `preflight-fixture-batch-manifest`
  - `run-fixture-batch-manifest`
- `run_record.json` 的 metadata 现在可记录 `workload_id`、`run_manifest_path`、`dataset_manifest_path`、`dataset_project_root`、`template_dir` 与时间窗。
- `run_fixture_batch()` 增加 `project_root` 透传，支持 dataset manifest 中相对路径按指定 dataset root 解析。

验证：

```bash
python -m pytest
```

结果：

- `45 passed`
- 仅有既有 `pytest_freezegun` / `distutils` deprecation warnings

本轮结论：

- V3 已经具备“manifest-backed 小样本 run”的可复现入口。
- 对 `mysql_logical_snapshot` 这类未 materialize 的真实主数据，preflight 会给出 blocker，不会伪装成可运行 benchmark。
- 下一轮若继续推进，应接入一个真实可读取的 A 股小样本 CSV/columnar snapshot，或先补从 d2 logical snapshot 导出小样本的离线流程。

## 10. 退出条件

满足以下条件后，本轮结束：

- 可以从 run manifest preflight 得到结构化 readiness/blockers
- 可以从 run manifest 执行 fixture batch 并写出 stable run dir
- run record metadata 包含 workload_id 与 run_manifest_path
- V3 tests 通过
- 本轮文件改动仅限 `projects/engine_v3/`
