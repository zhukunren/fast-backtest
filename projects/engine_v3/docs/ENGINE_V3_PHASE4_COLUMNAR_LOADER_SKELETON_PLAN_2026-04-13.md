# Engine V3 Phase 4 Columnar Loader Skeleton Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在已经具备 materialized snapshot summary 与 materialized slice plan 之后的下一轮最小实施文档。

用户已明确选择下一步：

- 补一个极薄的 columnar loader skeleton
- 只读取 `manifest.json` 指向的单个逻辑数据文件入口
- 不做真正扫描优化

因此，本轮只补“文件入口解析与句柄”这一层，不引入任何真实列式读取依赖。

## 2. 本轮目标

本轮只做以下最小交付：

1. 在 ready snapshot manifest 中定义单文件 artifact 入口
2. 新增极薄的 columnar loader skeleton，返回结构化 loader target
3. 通过现有 `inspect-dataset` CLI 暴露该 loader target
4. 保持零新增重依赖

## 3. 本轮边界

### 3.1 做什么

- 支持在 materialized snapshot manifest 中读取 `artifacts`
- 每个 artifact 至少包含：
  - `format`
  - `path`
- 基于已有 slice plan 选择格式与目标 artifact
- 解析并校验目标文件路径
- 返回结构化 loader target，包括：
  - `chosen_format`
  - `artifact_relative_path`
  - `artifact_resolved_path`
  - `artifact_exists`
  - `projected_fields`
  - `missing_fields`
  - `window_requested`

### 3.2 不做什么

- 不读取 parquet / arrow 文件内容
- 不引入 pandas / duckdb / polars / pyarrow
- 不做分区扫描、过滤下推、列裁剪执行
- 不把 loader skeleton 接进 benchmark execution

## 4. 设计原则

- `handle only`：返回 loader handle，不返回真实数据
- `manifest driven`：loader target 只来源于 manifest，不做目录猜测
- `single artifact`：每次只解析一个与 chosen format 对应的文件入口
- `strict visibility`：artifact 缺失或文件不存在时显式报错

## 5. 计划交付物

代码：

- 更新 `projects/engine_v3/src/engine_v3/data/loader.py`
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

### 风险 A：loader skeleton 假装成真实 loader

控制：

- 命名中显式保留 `skeleton`
- 只返回 target handle，不读取内容

### 风险 B：artifact 路径约定模糊

控制：

- 路径必须来自 manifest 的 `artifacts[].path`
- 相对路径统一相对 `manifest.json` 所在目录解析

### 风险 C：把多文件布局问题提前做复杂

控制：

- 本轮只支持按 chosen format 选中一个文件入口
- 不做多文件拼接与真实扫描

## 7. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 更新 `src/engine_v3/data/loader.py`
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

- ready snapshot 可解析出单文件 loader target
- `inspect-dataset` 可直接透出该 loader target
- artifact 缺失或文件不存在时显式失败
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动

## 9. 实施结果

### 9.1 已交付能力

- 新增 `MaterializedColumnarLoaderTarget`
- 新增 `resolve_materialized_columnar_loader_target(...)`
- 当前 loader skeleton 会：
  - 从 ready 的 snapshot `manifest.json` 读取 `artifacts`
  - 基于已有 slice plan 的 `chosen_format` 选中单个 artifact
  - 解析相对路径到绝对路径
  - 校验目标文件存在
  - 返回结构化 loader target，而不读取文件内容
- `inspect-dataset` 新增 `--resolve-loader-target`
- 当该参数启用时，CLI 会返回 `materialized_loader_target`

### 9.2 测试与验证

- 定向验证：
  - `python -m pytest projects/engine_v3/tests/test_dataset_materialization.py projects/engine_v3/tests/test_cli.py -q` -> `33 passed`
- 语法编译检查：
  - `python -m compileall projects/engine_v3/src/engine_v3`
- 全量验证：
  - `python -m pytest projects/engine_v3/tests -q` -> `85 passed`

### 9.3 复杂度控制结果

- 本轮仍未引入 parquet / arrow / duckdb / polars / pyarrow
- loader skeleton 只返回 target handle，不做真实列式扫描
- V3 现在已经从“文件入口感知”迈到可显式解析单文件 loader target，但还未进入真实 loader 执行
