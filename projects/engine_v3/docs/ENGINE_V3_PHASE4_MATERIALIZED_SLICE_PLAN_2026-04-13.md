# Engine V3 Phase 4 Materialized Slice Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在已经具备 materialized snapshot manifest summary 之后的下一轮最小实施文档。

上一轮已经让 V3 能读取 ready snapshot 的最小 manifest summary，但还停留在“知道快照长什么样”。

在真正进入 columnar loader 之前，还需要补一层更薄但实用的中间产物：

- 给定请求字段与时间窗
- 基于 ready snapshot manifest
- 生成一个稳定、可检查的 slice plan

这让 V3 能先表达“将来要怎样切片”，而不是立刻跳进 parquet / arrow 读取实现。

## 2. 本轮目标

本轮只做以下最小交付：

1. 定义 materialized slice plan 结构
2. 基于 snapshot manifest summary 生成 slice plan
3. 通过现有 `inspect-dataset` CLI 暴露该 plan
4. 保持零新增重依赖

## 3. 本轮边界

### 3.1 做什么

- 新增 `MaterializedSlicePlan`
- 输入：
  - requested fields
  - requested start/end date
  - preferred formats
- 输出最小计划：
  - chosen format
  - requested fields
  - projected fields
  - missing fields
  - window requested / available
  - window within snapshot
  - notes
- 当 `inspect-dataset` 提供可选参数时，返回 `materialized_slice_plan`

### 3.2 不做什么

- 不读取 parquet / arrow 文件
- 不引入 pandas / duckdb / polars / pyarrow
- 不把 slice plan 接入 benchmark execution
- 不做多分区裁剪器或成本估算器

## 4. 设计原则

- `plan before load`：先把切片计划对象稳定下来，再实现真实 loader
- `inspection reuse`：复用现有 `inspect-dataset`，不新增 CLI 命令
- `strict but thin`：缺字段不静默，缺请求字段则显式列在 `missing_fields`
- `partition aware`：若请求字段未包含分区键，plan 自动补齐到 `projected_fields`

## 5. 计划交付物

代码：

- 更新 `projects/engine_v3/src/engine_v3/data/materialization.py`
- 更新 `projects/engine_v3/src/engine_v3/data/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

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

### 风险 A：slice plan 变成半个 loader

控制：

- 只返回计划，不访问列式数据文件
- 不做扫描统计、分区裁剪执行或 IO 估算

### 风险 B：请求字段校验过度宽松

控制：

- `missing_fields` 显式输出
- `projected_fields` 只包含 manifest 中存在字段与必要分区键

### 风险 C：CLI 参数膨胀

控制：

- 只给 `inspect-dataset` 增加极少量可选参数：
  - `--field`
  - `--start-date`
  - `--end-date`
  - `--preferred-format`

## 7. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 更新 `src/engine_v3/data/materialization.py`
- [x] 更新 `src/engine_v3/data/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 更新测试
- [x] 更新 `projects/engine_v3/README.md`
- [x] 更新 `projects/engine_v3/benchmarks/README.md`
- [x] 更新 `projects/engine_v3/tests/README.md`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [ ] 仅提交 V3 目录改动

## 8. 预期验收条件

满足以下条件后，本轮结束：

- ready snapshot 可生成稳定的 materialized slice plan
- `inspect-dataset` 可直接透出该 plan
- 请求字段缺失时不会静默忽略
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动

## 9. 实施结果

### 9.1 已交付能力

- 新增 `MaterializedSlicePlan`
- `build_materialized_slice_plan(...)` 现可基于 ready 的 materialized snapshot manifest 生成最小 slice plan
- plan 当前会显式输出：
  - `chosen_format`
  - `available_formats`
  - `requested_fields`
  - `projected_fields`
  - `missing_fields`
  - `partition_fields`
  - `window_requested`
  - `window_available`
  - `window_within_snapshot`
  - `notes`
- `inspect-dataset` 新增可选参数：
  - `--field`
  - `--start-date`
  - `--end-date`
  - `--preferred-format`
- 对于 ready snapshot，CLI 会在给定上述参数时自动透出 `materialized_slice_plan`

### 9.2 测试与验证

- 定向验证：
  - `python -m pytest projects/engine_v3/tests/test_dataset_materialization.py projects/engine_v3/tests/test_cli.py -q` -> `30 passed`
- 语法编译检查：
  - `python -m compileall projects/engine_v3/src/engine_v3`
- 全量验证：
  - `python -m pytest projects/engine_v3/tests -q` -> `82 passed`

### 9.3 复杂度控制结果

- 本轮仍未读取 parquet / arrow 文件，也未引入任何新依赖
- slice plan 只是一层 planning artifact，不参与 benchmark execution
- 当前 V3 只是从“快照结构感知”推进到“切片计划感知”，尚未进入真实列式 loader
