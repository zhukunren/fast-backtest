# Engine V3 Phase 3 Dataset Inspection And Panel Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 初始孵化关闭后的第一轮正式续建文档。

上一轮已经把 V3 做成了最小可运行原型，但数据层仍停留在：

- dataset catalog 只知道 manifest 条目
- loader 只会直接读取 fixture CSV
- fixture research engine 自己按 `trade_date` 手写分组

这会导致两个问题：

- 无法清楚表达“真实 benchmark 数据当前是否已可用、下一步该落到哪里”
- research engine 直接绑死在行级 CSV 读法上，缺少后续 columnar / panel 演进的中间层

因此，本轮目标不是直接上真实 parquet/duckdb，而是先把数据平面中的两个最小缺口补上：

- 数据集检查 / materialization plan
- 面向 research 的最小 panel projection

相关文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 当前状态：`projects/engine_v3/docs/ENGINE_V3_INCUBATION_STATUS_2026-04-12.md`
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`

## 2. 本轮目标

本轮只交付以下最小能力：

1. 能对 dataset manifest 条目生成结构化 inspection / materialization plan
2. 能把 tabular dataset 投影成按 `trade_date x stock_code` 排序的最小 panel 视图
3. fixture research engine 改为消费 panel，而不是自己手写分组
4. CLI 增加 dataset inspection 入口，方便独立孵化期查看数据准备状态

## 3. 本轮边界

### 3.1 做什么

- 为 `csv_fixture` 与 `mysql_logical_snapshot` 提供统一 inspection 结果
- 为 `mysql_logical_snapshot` 解析 `columnar_export.target_location` 并生成 target snapshot plan
- 引入最小 `TabularPanel` / projection 层
- 让 fixture engine 建立在 panel 之上
- 增加 CLI 子命令：
  - `inspect-dataset`

### 3.2 不做什么

- 不实际连 MySQL 导出数据
- 不引入 parquet / arrow / duckdb / polars 依赖
- 不实现真正的大规模数组 kernel
- 不改主项目数据接口
- 不接主项目 `main.py`

## 4. 设计原则

- `plan before export`：先把真实 benchmark 数据的落盘目标和 readiness 显式化，再谈真实导出
- `panel before kernel`：先抽出稳定的 panel 中间层，再考虑后续 array kernel
- `reuse over rewrite`：fixture engine 尽量复用 panel，而不是继续堆局部分组逻辑
- `v3 local only`：所有新增能力都只放在 `projects/engine_v3/`

## 5. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/data/materialization.py`
- `projects/engine_v3/src/engine_v3/data/panel.py`
- 更新 `projects/engine_v3/src/engine_v3/data/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/research/engine.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_dataset_materialization.py`
- `projects/engine_v3/tests/test_panel.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 回写本轮结果到本文档

## 6. 最小接口草案

### 6.1 dataset inspection

目标接口：

```python
inspect_dataset_entry(entry, project_root=None) -> dict
build_materialization_plan(entry, project_root=None) -> dict
```

最小返回信息：

- `dataset_id`
- `source_type`
- `status`
- `resolved_path` / `target_root`
- `ready`
- `notes`

### 6.2 panel projection

目标接口：

```python
build_tabular_panel(dataset, date_field="trade_date", asset_field="stock_code") -> TabularPanel
```

最小能力：

- 确保结果按 `trade_date` / `stock_code` 排序
- 暴露 `trade_dates`
- 支持按日迭代已排序记录
- 保留字段集合，供 research engine 诊断输出

## 7. 风险与控制

### 风险 A：又做成纯 planning helper，无法被 runtime 使用

控制：
- 本轮必须让 fixture research engine 实际消费 panel

### 风险 B：materialization plan 过度设计

控制：
- 只覆盖 manifest 中已存在的 `csv_fixture` 与 `mysql_logical_snapshot`
- 不提前设计复杂 schema registry

### 风险 C：CLI 继续膨胀

控制：
- 只新增一个直接服务数据检查的子命令

## 8. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/data/materialization.py`
- [x] 新增 `src/engine_v3/data/panel.py`
- [x] 更新 `src/engine_v3/data/__init__.py`
- [x] 更新 `src/engine_v3/research/engine.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_dataset_materialization.py`
- [x] 新增 `tests/test_panel.py`
- [x] 更新 `tests/test_cli.py`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动

## 9. 实际结果

本轮完成后，V3 数据平面的最小可用形态从“只会读 fixture CSV”提升为“两层结构”：

- dataset inspection / materialization plan
- tabular dataset / panel projection

实际交付如下：

- 新增 `inspect_dataset_entry()` 与 `build_materialization_plan()`，可统一检查：
  - `csv_fixture`
  - `csv`
  - `json_protocol`
  - `python_module_directory`
  - `validation_report_directory`
  - `mysql_logical_snapshot`
- 对 `mysql_logical_snapshot` 明确生成 target snapshot root 与 `manifest.json` 位置，显式输出 ready/not ready
- 新增 `TabularPanel` 与 `build_tabular_panel()`，把 research 读取层从“行级 CSV”提升为“已排序 panel 视图”
- `FixtureResearchEngine` 已切换为消费 panel，而不是自己手写 `trade_date` 分组
- CLI 新增 `inspect-dataset`

测试记录：

```bash
python -m pytest projects/engine_v3/tests -q
```

结果：

- `28 passed`

## 10. 本轮结论

- V3 现在已经能表达“数据集是否只是逻辑边界、是否已有本地 materialized snapshot、目标该落在哪”
- research runtime 已开始摆脱直接绑死 CSV 行级处理，为后续 columnar loader / panel kernel 留出稳定中间层
- 当前仍未进入真实 parquet/duckdb 实施，也未连 MySQL 导出，复杂度保持在可控范围内

## 11. 退出条件

满足以下条件后，本轮结束：

- dataset inspection 可对 fixture 与 logical snapshot 输出稳定 JSON
- fixture research engine 已通过 panel abstraction 运行
- CLI 可执行 `inspect-dataset`
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动
