# Engine V3 Phase 2 Bridge And CLI Plan (2026-04-12)

## 1. 文档定位

本文件是 V3 在 Phase 2 的第二轮实施文档。

上一轮已经完成 fixture research execution，本轮只推进 V2 bridge payload 与本地 CLI/runner，
且只修改 `projects/engine_v3/` 下的文件。

相关文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- Phase 2 fixture execution 记录：`projects/engine_v3/docs/ENGINE_V3_PHASE2_FIXTURE_RESEARCH_EXECUTION_PLAN_2026-04-12.md`

## 2. 本轮目标

让 V3 至少具备两个实际入口：
- 本地 CLI：dry-run workload / compile template / run fixture
- V2 bridge payload：把 `ResearchRequest` / `ResearchResult` 投影为结构化桥接载荷

本轮限定交付物：
- `projects/engine_v3/src/engine_v3/bridges/v2.py`
- `projects/engine_v3/src/engine_v3/bridges/__init__.py`
- `projects/engine_v3/src/engine_v3/cli.py`
- `projects/engine_v3/tests/test_v2_bridge_payload.py`
- `projects/engine_v3/tests/test_cli.py`

## 3. 本轮边界

### 3.1 做什么

- 定义最小 V2 bridge payload builder
- 提供 CLI 子命令：
  - `dry-run-workload`
  - `compile-template`
  - `run-fixture`
- 让 CLI 可以在 fixture 上跑通并输出 JSON

### 3.2 不做什么

- 不直接调用真实 V2 engine
- 不把 CLI 接到仓库根 `main.py`
- 不做生产级参数体系
- 不做复杂 artifact 管理

## 4. 设计原则

- `local first`：CLI 先服务 V3 子项目本地孵化，不碰主项目入口
- `bridge as payload`：先冻结桥接载荷，再谈真实 V2 调用
- `json in/json out`：CLI 与 bridge 都保持结构化 JSON 友好

## 5. 最小 CLI 能力

### 5.1 `dry-run-workload`

输入：
- `--workload-id`
- 可选 `--project-root`

输出：
- manifest-backed dry-run JSON

### 5.2 `compile-template`

输入：
- `--template-file`

输出：
- 编译后的 `StrategyIR` JSON

### 5.3 `run-fixture`

输入：
- `--dataset-manifest`
- `--dataset-id`
- `--template-file`
- `--request-id`
- `--start-date`
- `--end-date`
- `--benchmark-id`
- 可选 `--forward-return-field`

输出：
- `ResearchResult` JSON

## 6. 最小 bridge 能力

### 6.1 `V2BridgePayloadBuilder`

最小方法：
- `build_request_payload(request)`
- `build_validation_payload(request, research_result=None)`

输出字段至少包含：
- `bridge`
- `request`
- `strategy_ir`
- `research_result_summary`
- `notes`

## 7. 测试范围

本轮至少覆盖：
- bridge payload 结构
- CLI dry-run-workload
- CLI compile-template
- CLI run-fixture

## 8. 风险与控制

### 风险 A：bridge payload 被误认为真实 V2 调用

控制：
- payload 内显式标注 placeholder / not_executed

### 风险 B：CLI 反向污染主项目入口

控制：
- CLI 只放在 `projects/engine_v3/src/engine_v3/cli.py`
- 不改主仓库 `main.py`

## 9. 进度清单

- [x] 新增本轮 bridge/CLI 文档
- [x] 更新 `projects/engine_v3/docs/README.md`
- [x] 新增 `src/engine_v3/bridges/v2.py`
- [x] 新增 `src/engine_v3/bridges/__init__.py`
- [x] 新增 `src/engine_v3/cli.py`
- [x] 新增 `tests/test_v2_bridge_payload.py`
- [x] 新增 `tests/test_cli.py`
- [x] 运行 V3 tests
- [x] 回写本轮进度
- [x] 仅提交 V3 目录改动

## 10. 实际结果

本轮已完成以下最小交付：

- 新增 `V2BridgePayloadBuilder`，把 `ResearchRequest` 与 `ResearchResult` 投影为 placeholder validation payload
- 新增本地 CLI，已支持：
  - `dry-run-workload`
  - `compile-template`
  - `run-fixture`
- `run-fixture` 已能在 fixture CSV 上直接输出结构化 `ResearchResult` JSON
- 新增 bridge payload 与 CLI 对应测试，并补 `projects/engine_v3/tests/__init__.py` 让测试包内共享 helper 可稳定导入

测试记录：

```bash
python -m pytest projects/engine_v3/tests -q
```

结果：

- `23 passed`

## 11. 本轮结论

- V3 现在已经有了可直接本地调用的最小入口，不再只有库内 API
- V3 到 V2 的桥接形态已先冻结为 payload-first placeholder，后续可以在不改上层 request/result 契约的前提下继续替换为真实 adapter
- 当前仍然不接主项目 `main.py`，也不直接执行真实 V2 engine，保持孵化边界稳定

## 12. 退出条件

满足以下条件后，本轮结束：
- 本地 CLI 可 dry-run/compile/run fixture
- bridge payload 可生成
- 最小测试通过
- 已单独提交 V3 目录改动

## 13. 下一轮输入

只有本轮关闭后，才允许进入：
- incubation status wrap-up
- 后续 deferred work 清单
