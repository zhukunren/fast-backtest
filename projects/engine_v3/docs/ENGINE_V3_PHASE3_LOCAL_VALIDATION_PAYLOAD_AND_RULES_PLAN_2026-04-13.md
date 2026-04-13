# Engine V3 Phase 3 Local Validation Payload And Rules Plan (2026-04-13)

## 1. 文档定位

本文件是 V3 在补完 local promotion candidates 之后的下一轮实施文档。

当前 V3 已经具备：

- local benchmark batch / compare / leaderboard / gate
- promotion candidates 导出
- placeholder bridge payload

但 promotion 之后仍有两个明显缺口：

- 没有一个面向“下一步验证”的稳定 handoff artifact，无法把候选清单继续整理成可交接的 payload
- `gate-benchmark-leaderboard` 参数已开始变长，`export-promotion-candidates` 也缺少最小规则文件入口，不利于固定规则复用

因此，本轮只补两个最小能力：

1. 从 `promotion_candidates.json` 导出一个只读、placeholder 的 validation payload
2. 给 gate / promotion CLI 增加 JSON 规则文件支持，且保持 CLI 显式参数优先

## 2. 本轮目标

本轮只做以下最小交付：

1. 新增 validation payload 导出模块
2. 从 promotion artifact 回溯 gate / leaderboard，补齐最小 provenance
3. 输出 machine-readable `validation_payload.json`
4. 输出 human-readable `summary.md`
5. 为 gate / promotion CLI 增加 JSON 规则文件入口
6. 保持低复杂度：不接 V2，不做通用配置系统，不引入新的调度流程

## 3. 本轮边界

### 3.1 做什么

- 读取 `promotion_candidates.json` 或其目录
- 借助 promotion 内的 `gate_path` 回读 `benchmark_gate.json`
- 借助 gate 内的 `leaderboard_path` 回读 `benchmark_leaderboard.json`
- 为每个 promotion candidate 关联最小运行上下文：
  - `dataset_id`
  - `run_id`
  - `run_dir`
  - `batch_dir`
  - `top_results.json` / `batch_report.json` / `run_record.json` 路径
  - `top_result_summary` 的最小摘要
- 生成稳定 `validation_payload.json` 与 `summary.md`
- 给 `gate-benchmark-leaderboard` 增加 `--rules-file`
- 给 `export-promotion-candidates` 增加 `--rules-file`
- 约定规则文件只支持 JSON，且 CLI 显式参数覆盖文件值

### 3.2 不做什么

- 不直接调用真实 V2
- 不把 validation payload 接到自动执行链
- 不做通用配置中心 / ini / yaml / 多层继承
- 不在本轮修改 V1 / V2 / 根目录入口
- 不重做 benchmark artifact schema

## 4. 设计原则

- `artifact first`：validation payload 只消费现有 artifact，不倒灌执行链
- `promotion driven`：validation payload 从 promotion candidates 起步，而不是跳过候选层直接重新筛选
- `cli wins`：规则文件只提供默认值，CLI 显式参数优先
- `json only`：配置文件先限制为 JSON，避免配置系统膨胀
- `stable provenance`：payload 必须显式记录 promotion / gate / leaderboard 来源路径

## 5. 规则文件最小形态

### 5.1 Gate 规则文件

示例：

```json
{
  "baseline_report": "reports/v1_baseline.json",
  "min_final_net_value": 0.5,
  "max_warning_count": 0,
  "max_failed_template_count": 0,
  "min_delta_vs_baseline": 0.0,
  "batch_ids": ["benchmark_batch_alpha"]
}
```

### 5.2 Promotion 规则文件

示例：

```json
{
  "top_n": 5
}
```

约束：

- 仅支持 JSON object
- 不支持未知嵌套结构
- gate 中 `batch_ids` 与 `latest_batches` 仍互斥
- CLI 显式传入值优先于规则文件

## 6. Validation Payload 最小输出形态

CLI 目标形态：

```bash
python -m engine_v3.cli export-validation-payload \
  --candidates output/engine_v3/candidates \
  --output-dir output/engine_v3/validation_payload
```

输出产物至少包含：

- `validation_payload.json`
- `summary.md`

其中 JSON 至少包含：

- placeholder bridge/status
- promotion / gate / leaderboard 来源路径
- selected_batch_ids
- candidate_count
- candidate item 列表
- 每个 item 的最小 provenance 与 run artifact 路径

## 7. 风险与控制

### 风险 A：把 placeholder payload 做成真实 adapter

控制：

- 顶层显式标注 `not_executed`
- 只导出 handoff artifact，不调用 V2

### 风险 B：规则文件膨胀成通用配置系统

控制：

- 只支持 JSON
- 只覆盖 gate / promotion 当前已有参数
- 不新增 schema engine

### 风险 C：promotion 与 leaderboard 对不上

控制：

- 以 `(batch_id, workload_id)` 做稳定匹配
- 缺失匹配时直接报错，不静默跳过

## 8. 计划交付物

代码：

- `projects/engine_v3/src/engine_v3/benchmarks/validation.py`
- 更新 `projects/engine_v3/src/engine_v3/benchmarks/promotion.py`
- 更新 `projects/engine_v3/src/engine_v3/benchmarks/__init__.py`
- 更新 `projects/engine_v3/src/engine_v3/cli.py`

测试：

- `projects/engine_v3/tests/test_benchmark_validation.py`
- 更新 `projects/engine_v3/tests/test_cli.py`

文档：

- 更新 `projects/engine_v3/docs/README.md`
- 更新 `projects/engine_v3/README.md`
- 更新 `projects/engine_v3/tests/README.md`
- 更新 `projects/engine_v3/benchmarks/reports/README.md`
- 回写本轮结果到本文档

## 9. 进度清单

- [x] 新增本轮实施文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/benchmarks/validation.py`
- [x] 评估 `src/engine_v3/benchmarks/promotion.py`（本轮无需修改实现，保持现有 promotion artifact 作为上游输入）
- [x] 更新 `src/engine_v3/benchmarks/__init__.py`
- [x] 更新 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_benchmark_validation.py`
- [x] 更新 `tests/test_cli.py`
- [x] 更新 `projects/engine_v3/README.md`
- [x] 更新 `projects/engine_v3/tests/README.md`
- [x] 更新 `projects/engine_v3/benchmarks/reports/README.md`
- [x] 运行 V3 tests
- [x] 回写本轮结果
- [x] 仅提交 V3 目录改动

## 10. 预期验收条件

满足以下条件后，本轮结束：

- 可从 promotion artifact 导出稳定的 validation payload
- validation payload 会显式记录 provenance 与 run artifact 路径
- gate / promotion 都支持 JSON 规则文件
- CLI 参数优先级高于规则文件
- V3 tests 通过
- 已单独提交 `projects/engine_v3/` 改动

## 11. 实施结果

### 11.1 已交付能力

- 新增 `export_validation_payload(...)`，可从 `promotion_candidates.json` 或其目录导出稳定的 validation handoff artifact
- validation payload 会沿 `promotion -> gate -> leaderboard -> run_dir` 回溯 provenance，并附带：
  - `dataset_id`
  - `run_id`
  - `run_dir`
  - `batch_dir`
  - `run_record.json` / `batch_report.json` / `top_results.json` / `summary.md` 路径
  - `top_result_summary` 的最小摘要
- CLI 新增 `export-validation-payload`
- `gate-benchmark-leaderboard` 新增 `--rules-file`
- `export-promotion-candidates` 新增 `--rules-file`
- 规则文件仅支持 JSON object，且 CLI 显式参数优先于规则文件默认值

### 11.2 测试与验证

- 定向验证：
  - `python -m pytest projects/engine_v3/tests/test_benchmark_validation.py projects/engine_v3/tests/test_benchmark_promotion.py projects/engine_v3/tests/test_cli.py -q` -> `27 passed`
- 语法编译检查：
  - `python -m compileall projects/engine_v3/src/engine_v3`
- 全量验证：
  - `python -m pytest projects/engine_v3/tests -q` -> `76 passed`

### 11.3 复杂度控制结果

- 本轮没有把 validation payload 接到真实 V2，也没有引入自动执行链
- 规则文件保持为命令级 JSON object，没有扩展成通用配置系统
- validation payload 只消费既有 artifact，不要求改写 benchmark / gate / promotion 既有产物链
