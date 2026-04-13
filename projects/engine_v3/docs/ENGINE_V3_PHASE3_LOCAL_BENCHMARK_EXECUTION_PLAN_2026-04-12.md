# Engine V3 Phase 3 Local Benchmark Execution Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在补完 local run record 之后的下一轮实施文档。

上一轮已经让 V3 具备：

- fixture-backed batch research runner
- batch artifact writer
- stable local run dir / `run_record.json`
- 本地 CLI `run-fixture-batch`

但当前 V3 还缺少一个“通过 benchmark manifest 触发最小本地执行”的入口。

这意味着：

- benchmark 层目前只能 dry-run，不能真正驱动一次本地研究批次
- batch runner / run record 与 benchmark manifest 之间还没有接起来
- 后续很难把“冻结的 workload 定义”与“本地批次执行结果”绑定起来

因此，本轮只补一个最小的 manifest-backed local benchmark execution entry，把现有 fixture batch prototype 接到 benchmark 层，但不提前扩展成真实数据面或正式 benchmark runner。

## 2. 本轮目标

本轮只做以下最小交付：

1. 新增 benchmark execution 模块，把 workload manifest 与 fixture batch runner 接起来
2. 允许通过 workload window 驱动一次本地 batch research 执行
3. 继续复用 stable run dir / `run_record.json` 作为本地输出落点
4. 为 CLI 新增一个 manifest-backed 的本地 benchmark 执行入口
5. 保持当前实现边界清晰：只支持 lightweight CSV / fixture dataset，不误报成真实 W1/W2/W3/W4 已可执行

## 3. 本轮边界

### 3.1 做什么

- 新增 local benchmark execution orchestration
- 读取 workload manifest 中的时间窗
- 从 benchmark plan 中解析 research dataset
- 执行 fixture batch research 并写出 run record
- CLI 增加 `run-benchmark-workload`
- 为多 dataset workload 的 dataset 选择逻辑增加显式校验

### 3.2 不做什么

- 不执行真实 mysql logical snapshot workload
- 不把官方 W1/W2/W3/W4 误包装成已可直接跑通
- 不做正式 benchmark report aggregation / diff
- 不做列式数据 loader
- 不做 array kernel / portfolio kernel
- 不做真实 V2 validation adapter

## 4. 设计原则

- `manifest first, runtime thin`：benchmark manifest 提供 workload 边界，执行层只负责最小编排
- `reuse before rebuild`：复用已有 `run_fixture_batch()` 与 `write_batch_run_record()`，不再造第二套 batch/report contract
- `explicit unsupported`：对非 `csv_fixture` / `csv` dataset 要明确报错，不做静默降级
- `low-complexity bridge`：只补 workload -> local batch execution 这一段，不引入 registry / scheduler / queue

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/benchmarks/execution.py`
- 更新 `projects/engine_v3/src/engine_v3/benchmarks/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/research/batch.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_benchmark_execution.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/benchmarks/reports/README.md`
- 更新 `projects/engine_v3/tests/README.md`
- 回写本轮结果到本文档

## 6. 最小执行形态

目标 CLI 形态：

```bash
python -m engine_v3.cli run-benchmark-workload   --workload-id <id>   --template-dir <dir>   --output-root <dir>
```

可选项：

- `--workload-manifest`：允许在测试或本地原型中使用自定义 workload manifest
- `--dataset-manifest`：允许使用自定义 dataset manifest
- `--dataset-id`：当 workload 含多个 `dataset_refs` 时显式选择 research dataset
- `--run-id` / `--top-n` / `--forward-return-field`

输出：

- 复用 `<output-root>/<run-id>/...` 的稳定 run dir 布局
- stdout 返回 workload / dataset / warnings / `run_record` / `artifact_paths`

## 7. 风险与控制

### 风险 A：把 dry-run skeleton 误推进成“真实 benchmark runner”

控制：
- 文档和实现都明确标注 `local` / `fixture` / `lightweight` 边界
- 对不支持的 dataset source type 直接报错

### 风险 B：workload 的 `dataset_refs` 语义过宽，导致执行层猜错数据集

控制：
- 单 dataset 时允许自动推断
- 多 dataset 时要求显式 `--dataset-id`

### 风险 C：CLI 再次膨胀

控制：
- 执行逻辑放到 `benchmarks/execution.py`
- CLI 只做 manifest 装配与参数转发

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/benchmarks/execution.py`
- [x] 更新 `src/engine_v3/benchmarks/__init__.py`
- [x] 更新 `src/engine_v3/research/batch.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_benchmark_execution.py`
- [x] 更新 `tests/test_cli.py`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动

## 9. 实际结果

本轮完成后，V3 已经从“benchmark manifest 只能 dry-run”推进到“benchmark workload 可以驱动一次最小本地 fixture batch execution”。

实际交付如下：

- 新增 `execute_local_benchmark_workload()` 与 `LocalBenchmarkExecution`
- 新增 `projects/engine_v3/src/engine_v3/benchmarks/execution.py`，把 workload manifest、fixture batch runner、run record 串起来
- `run_fixture_batch()` 现在支持 `project_root`，可在 benchmark execution 中稳定解析数据路径
- CLI 新增 `run-benchmark-workload`
- 支持从 workload manifest 读取窗口，并复用 stable run dir / `run_record.json`
- 对多 dataset workload 增加显式选择规则：
  - 单 dataset 自动推断
  - 多 dataset 必须传 `dataset_id`
- 对非 `csv_fixture` / `csv` 数据源会显式报错，避免把当前原型误判为已支持真实主战场数据面

测试补充如下：

- 新增 `projects/engine_v3/tests/test_benchmark_execution.py`
- 新增 CLI benchmark execution 回归测试
- 覆盖成功路径、多 dataset 歧义、非支持数据源失败路径

测试记录：

```bash
python -m pytest projects/engine_v3/tests -q
```

结果：

- `44 passed`

## 10. 本轮结论

- V3 现在已经不只是 benchmark planning / dry-run skeleton，而是有了最小 manifest-backed 本地执行入口
- 这让后续 benchmark-first 推进可以从“冻结 workload 定义”进一步走到“让 workload 真实触发一轮 prototype batch execution”
- 当前仍然保持低复杂度边界：只支持 lightweight CSV / fixture dataset，没有越界到真实列式数据面、正式 benchmark aggregation 或 V2 真实验证

## 11. 预期验收条件

满足以下条件后，本轮结束：

- benchmark workload 能驱动一次本地 fixture batch execution
- 执行结果写入稳定 run dir
- CLI 可通过 `run-benchmark-workload` 触发
- 多 dataset workload 的选择逻辑可见且可测
- 非支持数据源会显式报错
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动
