# Engine V3 Phase 3 Local Run Record Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在补完 fixture-backed batch artifact writer 之后的下一轮实施文档。

上一轮已经让 V3 具备：

- 多模板 fixture batch research runner
- 稳定的 batch report artifact writer
- CLI `run-fixture-batch --output-dir ...`
- JSON / top-results / markdown summary 三类固定产物

但当前产物仍然缺一个稳定的“批次运行目录”概念。

这会带来三个直接问题：

- 没有 `run_id`，难以把一轮 batch 结果稳定留痕
- 没有固定 `run_record.json`，后续批次对比缺最小元数据入口
- 当前 `--output-dir` 更像一次性导出目录，而不是稳定 run layout

因此，本轮只补最小 local run record 与稳定 run dir layout，不引入更重的 registry 或 experiment database。

## 2. 本轮目标

本轮只做以下最小交付：

1. 为 fixture batch research 增加本地 `run_id` 概念
2. 固定 `<output-root>/<run-id>/...` 的本地 run layout
3. 新增 `run_record.json` 作为最小 run metadata 入口
4. 让 CLI `run-fixture-batch` 支持 `--output-root` / `--run-id`
5. 保持现有 `--output-dir` 兼容，但禁止与 `--output-root` 混用

## 3. 本轮边界

### 3.1 做什么

- 新增独立 `run_record` writer
- 固定 local run dir layout
- 输出 `run_record.json`
- 在 CLI stdout payload 中带回 `run_record`
- 回归测试稳定目录与参数互斥逻辑

### 3.2 不做什么

- 不做 experiment registry
- 不做 SQLite / DB run index
- 不做复杂 lineage / provenance 图谱
- 不做正式 benchmark run registry
- 不做自动清理策略

## 4. 设计原则

- `layout first, registry later`：先冻结稳定目录布局，再讨论更重的注册中心
- `single source of truth`：继续复用 `BatchResearchReport`，不再造第二套批量结果结构
- `local only`：当前只服务 V3 本地孵化与 fixture batch 试跑
- `simple over smart`：目录规则固定，避免提早抽象复杂 run manager

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/research/run_record.py`
- 更新 `projects/engine_v3/src/engine_v3/research/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_batch_run_record.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/benchmarks/reports/README.md`
- 回写本轮结果到本文档

## 6. 最小 run layout 设计

当使用：

```bash
python -m engine_v3.cli run-fixture-batch --output-root <dir> [--run-id <id>]
```

输出目录固定为：

```text
<output-root>/<run-id>/
  run_record.json
  batch_report.json
  top_results.json
  summary.md
```

其中：

- `run_record.json`：最小运行元数据
- `batch_report.json`：完整 batch 结果
- `top_results.json`：裁剪后的 top_n 结果
- `summary.md`：人工阅读摘要

默认 `run_id` 规则：

- `benchmark_id` slug + UTC 时间戳
- 示例：`fixture_batch_benchmark_20260412T153000Z`

## 7. 风险与控制

### 风险 A：CLI 参数分支继续膨胀

控制：
- 把 run-record 写盘逻辑抽到独立模块，CLI 仅负责参数转发

### 风险 B：`--output-dir` 与 `--output-root` 语义冲突

控制：
- 明确互斥，双传时报错

### 风险 C：过早引入 registry 复杂度

控制：
- 本轮只做单次 run 的稳定目录，不做跨 run 查询层

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/research/run_record.py`
- [x] 更新 `src/engine_v3/research/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_batch_run_record.py`
- [x] 更新 `tests/test_cli.py`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动

## 9. 实际结果

本轮完成后，V3 的 fixture batch research 已具备最小“稳定批次目录”能力，不再只有一次性 artifact 导出。

实际交付如下：

- 新增 `BatchRunRecord`、`build_default_run_id()`、`write_batch_run_record()`
- 固定 local run layout：
  - `run_record.json`
  - `batch_report.json`
  - `top_results.json`
  - `summary.md`
- CLI `run-fixture-batch` 新增：
  - `--output-root`
  - `--run-id`
- 当指定 `--output-root` 时，stdout payload 会带回：
  - `artifact_paths`
  - `run_record`
- `--output-dir` 与 `--output-root` 现在显式互斥，避免两套输出语义混用
- 新增 `projects/engine_v3/tests/test_batch_run_record.py`，并补了 CLI run-record 与参数互斥回归

测试记录：

```bash
python -m pytest projects/engine_v3/tests -q
```

结果：

- `40 passed`

## 10. 本轮结论

- V3 现在已经从“可打印 batch 结果”推进到“可稳定留痕的本地 batch run”阶段
- 这为后续 benchmark-first 孵化提供了最小 run provenance 入口，但仍然没有引入更重的 registry 系统
- 当前设计仍保持低复杂度：一个 `run_record.json` 加固定目录布局，足够支撑下一轮本地 benchmark/批量研究推进

## 11. 退出条件

满足以下条件后，本轮结束：

- `run-fixture-batch --output-root ...` 可写出稳定 run dir
- `run_record.json` 落盘
- `batch_report.json` / `top_results.json` / `summary.md` 全部随 run 输出
- `--output-dir` 与 `--output-root` 互斥
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动
