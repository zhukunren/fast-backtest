# Engine V3 Phase 1 Dataset Catalog Skeleton Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在 Phase 1 的第二轮实施文档。

上一轮已经完成最小 contract skeleton，本轮只推进 dataset catalog skeleton，且只修改
`projects/engine_v3/` 下的文件。

相关文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- benchmark 规范：`projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
- Phase 1 contracts 记录：`projects/engine_v3/docs/ENGINE_V3_PHASE1_CONTRACTS_SKELETON_PLAN_2026-04-11.md`

## 2. 本轮目标

把已经冻结的 `benchmarks/specs/datasets.json` 接成一个最小 typed catalog，供后续：
- benchmark runner
- dataset export step
- compiler / request validation

共同复用。

本轮限定交付物：
- `projects/engine_v3/src/engine_v3/data/catalog.py`
- `projects/engine_v3/src/engine_v3/data/__init__.py`
- `projects/engine_v3/tests/test_dataset_catalog.py`

## 3. 本轮边界

### 3.1 做什么

- 定义 `DatasetCatalogEntry`
- 定义 `DatasetCatalog`
- 支持从 `benchmarks/specs/datasets.json` 加载默认 catalog
- 提供最小查询能力：`get` / `require` / `ids` / `find_by_status`
- 增加最小单元测试

### 3.2 不做什么

- 不导出真实列式快照
- 不做 dataset hash 计算
- 不做 data loader / panel adapter
- 不做 benchmark runner
- 不修改 V3 目录外文档或代码

## 4. 设计原则

- `manifest-first`：catalog 必须直接消费已冻结的 `datasets.json`
- `typed but thin`：只做轻量结构化，不复制一份复杂 schema 系统
- `json-preserving`：未知字段保留在 `payload` 中，不在本轮过度建模
- `path-light`：本轮只保存 manifest 路径字符串，不绑定真实加载器

## 5. 计划中的最小接口

### 5.1 `DatasetCatalogEntry`

最小字段：
- `dataset_id`
- `name`
- `status`
- `source_type`
- `payload`

### 5.2 `DatasetCatalog`

最小字段：
- `version`
- `status`
- `manifest_path`
- `entries`

最小方法：
- `from_manifest_path(path)`
- `load_default(project_root=None)`
- `get(dataset_id)`
- `require(dataset_id)`
- `ids()`
- `find_by_status(status)`

## 6. 校验要求

- manifest 顶层 `version` / `status` 非空
- 每个 dataset 必须有 `id` / `name` / `status` / `source_type`
- dataset id 必须唯一
- payload 必须保持 JSON-friendly

## 7. 测试范围

本轮至少覆盖：
- 载入当前仓库默认 manifest
- 查询固定 dataset id
- duplicate id 报错
- `find_by_status` 可筛出 `logical_snapshot_pending_export`

## 8. 风险与控制

### 风险 A：过早把 dataset schema 细化得太深

控制：
- 本轮只抽公共头字段
- 其余字段保持在 `payload`

### 风险 B：catalog 和 manifest 再次双重 source of truth

控制：
- 只允许从 manifest 加载 catalog
- 不在代码里另写一份静态 dataset 注册表

## 9. 进度清单

- [x] 新增本轮 dataset catalog 文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/data/catalog.py`
- [x] 新增 `src/engine_v3/data/__init__.py`
- [x] 新增 `tests/test_dataset_catalog.py`
- [x] 运行 V3 tests
- [x] 回写本轮进度
- [ ] 仅提交 V3 目录改动

## 10. 退出条件

满足以下条件后，本轮结束：
- 默认 manifest 可被 typed catalog 读取
- 最小测试通过
- 本轮文档已回写
- 已单独提交 V3 目录改动

## 11. 下一轮输入

只有本轮关闭后，才允许进入：
- benchmark runner skeleton
- compiler placeholder

## 12. 本轮结果

本轮已完成：
- 在 `projects/engine_v3/src/engine_v3/data/catalog.py` 定义 `DatasetCatalogEntry`、`DatasetCatalog`
- 让 catalog 直接消费 `projects/engine_v3/benchmarks/specs/datasets.json`
- 增加 `get` / `require` / `ids` / `find_by_status` 最小查询面
- 在 `projects/engine_v3/tests/test_dataset_catalog.py` 冻结默认 manifest 读取、pending-export 过滤与 duplicate-id 校验

本轮刻意没有做：
- dataset export
- hash 计算
- data loader
- benchmark runner

本轮验证：
- `python -m pytest projects/engine_v3/tests -q`

结果：
- V3 tests: 8 passed
