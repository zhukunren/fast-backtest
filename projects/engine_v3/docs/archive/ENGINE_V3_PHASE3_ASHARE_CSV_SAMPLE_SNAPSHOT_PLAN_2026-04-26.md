# Engine V3 Phase 3 A-share CSV Sample Snapshot Plan (2026-04-26)

## 1. 文档定位

本文件是 V3 在补完 manifest-backed slice run 之后的下一轮实施文档。

上一轮已经让 V3 具备：

- run manifest 固定 dataset/template/window/output
- preflight readiness / blockers
- manifest-backed fixture batch run
- run record metadata 关联 workload_id / run_manifest_path

本轮采纳继续推进方向中的选项 1：接入一个真实可读的 A 股小样本 CSV snapshot，让 manifest run 不只跑 fixture。

本地盘点后，可复用的真实历史样本来源为：

- `output/_compare_results/current/merged_signals.csv`

该文件是现有链路产生的多股票 A 股 signal panel artifact，包含：

- `trade_date`
- `stock_code`
- `score`
- `ret_1`
- `ret_5`
- `vol_ratio`
- OHLCV 与信号字段

本轮从该 artifact 中抽取一段极小、可提交、可复现的 V3-owned CSV snapshot。

## 2. 本轮目标

本轮只做以下最小交付：

1. 在 V3 内新增一个真实 A 股 signal panel 小样本 CSV snapshot
2. 在 dataset manifest 中登记该 snapshot，区别于 `csv_fixture`
3. 让 loader / inspection / preflight 支持 `csv_panel_snapshot`
4. 增加一个 repo 内 manifest-backed run spec，默认指向该样本
5. 用测试证明 manifest run 可以跑真实 snapshot，而不是只跑 fixture

## 3. 本轮边界

### 3.1 做什么

- 新增 V3-owned CSV sample under `benchmarks/data/`
- 新增 sample template / run manifest under `benchmarks/specs/`
- 更新 dataset manifest
- 支持 `csv_panel_snapshot` source_type
- 补测试：默认 catalog 可检查该 dataset，默认 run manifest 可执行到临时 output root

### 3.2 不做什么

- 不把该小样本宣称为正式性能 benchmark
- 不从 MySQL 导出全量数据
- 不引入 parquet / arrow 依赖
- 不新增真实 columnar kernel
- 不改 V1/V2 主链

## 4. 设计原则

- `real sample, not performance proof`：样本来自真实历史 artifact，但只用于 runtime 接入验证
- `V3-owned snapshot`：提交到 V3 目录，避免依赖外部 output 目录随时变化
- `manifest-backed`：样本必须通过 run manifest 跑起来，而不是手写长命令
- `source traceability`：dataset manifest 必须记录来源 artifact 与字段语义

## 5. 计划交付物

代码 / 数据：

- `projects/engine_v3/benchmarks/data/ashare_signal_panel_sample_2024/signal_panel_sample.csv`
- `projects/engine_v3/benchmarks/specs/templates/ashare_signal_panel_sample/score_top3.json`
- `projects/engine_v3/benchmarks/specs/run_manifests/ashare_signal_panel_sample_run.json`
- 更新 `projects/engine_v3/benchmarks/specs/datasets.json`
- 更新 `projects/engine_v3/src/engine_v3/data/loader.py`
- 更新 `projects/engine_v3/src/engine_v3/data/materialization.py`
- 更新 `projects/engine_v3/src/engine_v3/research/run_manifest.py`

测试：

- 更新 `projects/engine_v3/tests/test_dataset_catalog.py`
- 更新 `projects/engine_v3/tests/test_dataset_materialization.py`
- 更新 `projects/engine_v3/tests/test_run_manifest.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/benchmarks/README.md`
- 回写本轮结果到本文档

## 6. 最小样本定义

样本来源：

```text
output/_compare_results/current/merged_signals.csv
```

抽样规则：

- 取最早 3 个交易日
- 保留这些交易日的全部样本行
- 按 `trade_date` / `stock_code` 排序
- 保留 V3 ranking 所需字段与基础 OHLCV 字段

运行语义：

- `score_expression`: `score`
- `filter_expressions`: `ret_5 > 0`
- `top_k`: 3
- `forward_return_field`: `ret_1`

说明：

- 这里的 `ret_1` 按来源 artifact 字段原样使用，只作为本轮 runtime 接入验证的 forward return column。
- 该样本不能用于宣称策略收益或性能优势。

## 7. 风险与控制

### 风险 A：把样本误解成正式 benchmark

控制：
- dataset status 标记为 `available_sample_snapshot`
- notes 明确“not performance proof”
- docs 中继续保留 d2 真实主数据 pending export 状态

### 风险 B：source_type 分叉导致 loader/inspection 漏支持

控制：
- `csv_panel_snapshot` 复用 CSV loader
- inspection / preflight 同步支持
- 补默认 catalog 与 manifest run 测试

### 风险 C：样本来源 output 目录不稳定

控制：
- 本轮提交 V3-owned snapshot 文件
- dataset manifest 只把 output 文件作为 source evidence，不作为 runtime 依赖

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 新增 A 股 CSV sample snapshot
- [x] 新增 sample template
- [x] 新增 sample run manifest
- [x] 更新 `benchmarks/specs/datasets.json`
- [x] 更新 loader / inspection / preflight source_type 支持
- [x] 更新测试
- [x] 更新文档索引与 README
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 本轮改动仅限 V3 目录

## 9. 本轮结果

完成项：

- 新增 V3-owned 真实 A 股 CSV 小样本：
  - `benchmarks/data/ashare_signal_panel_sample_2024/signal_panel_sample.csv`
- 新增 sample template：
  - `benchmarks/specs/templates/ashare_signal_panel_sample/score_top3.json`
- 新增 manifest-backed run spec：
  - `benchmarks/specs/run_manifests/ashare_signal_panel_sample_run.json`
- `benchmarks/specs/datasets.json` 新增 dataset：
  - `d8_ashare_signal_panel_sample_20240219_20240221`
- loader / inspection / preflight 已支持 `csv_panel_snapshot`
- 新增/更新测试，覆盖：
  - 默认 catalog 包含 d8
  - d8 inspection ready
  - repo 内 sample run manifest 可执行到临时 output root

样本摘要：

- 来源：`output/_compare_results/current/merged_signals.csv`
- 日期：`2024-02-19` 至 `2024-02-21`
- 行数：17
- 股票数：17
- 运行语义：`score` 排序、`ret_5 > 0` 过滤、`top_k=3`、`ret_1` 作为本轮 runtime smoke 的 forward return column

验证：

```bash
python -m pytest -q
```

结果：

- `47 passed`
- 仅有既有 `pytest_freezegun` / `distutils` deprecation warnings

本轮结论：

- V3 的 manifest-backed run 已经可以跑 repo 内真实 A 股 CSV snapshot，不再只依赖 fixture。
- 该 snapshot 只是 runtime 接入验证样本，不能作为性能优势或策略质量证据。
- d2 主战场全量/列式数据仍保持 `logical_snapshot_pending_export`，下一轮若继续推进，应做 d2 小样本导出或 columnar snapshot contract。

## 10. 退出条件

满足以下条件后，本轮结束：

- 默认 dataset catalog 包含真实 A 股小样本 snapshot
- `inspect-dataset` / preflight 能识别该 snapshot 为 ready
- repo 内 run manifest 可在临时 output root 下完成 research run
- V3 tests 通过
- 本轮文件改动仅限 `projects/engine_v3/`
