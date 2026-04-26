# Engine V3 Phase 3 Local Run Record Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在补完 batch artifact/report 输出之后的下一轮实施文档。

上一轮已经让 V3 的 fixture batch research 具备：

- 稳定的 batch result contract
- `batch_report.json`
- `top_results.json`
- `summary.md`

但当前 artifact 输出仍然有一个明显缺口：

- 用户需要自己指定一个目录
- 没有稳定的 run id
- 没有统一的 run-level metadata / record
- 后续很难把多次本地批量实验做成可追踪的 run history

因此，本轮只补最小 local run record / output layout。

## 2. 本轮目标

本轮只做以下最小交付：

1. 为 batch run 增加稳定的 local run record writer
2. 支持 `output_root + run_id -> run_dir` 的固定目录布局
3. 写出 `run_record.json`，把 run metadata 与 artifact_paths 固定下来
4. CLI 增加 `--output-root` / `--run-id` 入口

## 3. 本轮边界

### 3.1 做什么

- 新增 local run record writer
- 固定 run dir 结构
- 支持显式 `run_id`
- 支持缺省自动生成 run id
- 在 stdout payload 中返回 run record 信息

### 3.2 不做什么

- 不做全局 experiment registry
- 不做 SQLite / DB 索引
- 不做多轮 compare dashboard
- 不做正式 benchmark runner
- 不做远端存储

## 4. 设计原则

- `run first, registry later`：先冻结单次 run 的记录方式，再考虑多 run 管理
- `stable layout`：同一类 run 目录结构必须固定
- `explicit metadata`：run record 至少包含 run_id、benchmark_id、dataset_id、artifact_paths
- `keep cli compatible`：保留已有 `--output-dir`，新增更稳定的 `--output-root`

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

## 6. 最小 run 目录设计

当使用：

```bash
run-fixture-batch --output-root <dir> [--run-id <id>]
```

输出目录布局至少为：

```text
<output-root>/
  <run-id>/
    run_record.json
    batch_report.json
    top_results.json
    summary.md
```

## 7. 风险与控制

### 风险 A：`output-dir` / `output-root` 语义冲突

控制：
- 两者同时传入时直接报错

### 风险 B：run id 不稳定或难以测试

控制：
- CLI 支持显式 `--run-id`
- 自动 run id 只作为本地便捷能力

### 风险 C：run record 重复一大堆 batch payload

控制：
- run record 只固定 run metadata、统计摘要、artifact_paths 与最小来源信息

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/research/run_record.py`
- [x] 更新 `src/engine_v3/research/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_batch_run_record.py`
- [x] 更新 `tests/test_cli.py`
- [x] 补正 `tests/test_batch_research_runner.py` 中模板校验失败类型断言
- [x] 更新 `projects/engine_v3/README.md`
- [x] 更新 `projects/engine_v3/benchmarks/reports/README.md`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 本轮改动仅限 V3 目录

## 9. 本轮结果

完成项：

- 新增 `LocalRunRecord` 与 `write_fixture_batch_run_record()`，固定 `output_root/run_id` run 目录。
- CLI `run-fixture-batch` 新增 `--output-root` 与 `--run-id`，并禁止与旧 `--output-dir` 同时使用。
- `run_record.json` 记录 run metadata、统计摘要与 `batch_report.json` / `top_results.json` / `summary.md` / `run_record.json` 路径。
- 新增 run record 单元测试，并补 CLI output-root 与冲突参数测试。
- 补正既有 batch failure 测试断言，使模板层 `InvalidTemplateSpecError` 失败项可被稳定验收。

验证：

```bash
python -m pytest
```

结果：

- `40 passed`
- 仅有既有 `pytest_freezegun` / `distutils` deprecation warnings

## 10. 退出条件

满足以下条件后，本轮结束：

- batch run 支持 stable run dir 布局
- `run_record.json` 可稳定写出
- CLI 支持 `--output-root` / `--run-id`
- V3 tests 通过
- 本轮文件改动仅限 `projects/engine_v3/`
