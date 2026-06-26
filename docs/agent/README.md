# Agent 文档索引

本目录用于沉淀项目 agent 化实施文档，并作为 Codex-native / agent runtime / sidecar service 三阶段工作的统一入口。

仓库瘦身边界见 `docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md`。当前 Agent 轨道默认处于维护期，新增能力必须先更新本索引和对应 contract，不再把过渡状态写入根 README。

## 当前入口

- `docs/agent/AI_STRATEGY_FACTORY.md` - AI 友好策略工厂文档：自然语言目标、模板生成、回测验证、迭代停止条件与交付格式。
- `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md` - agent 单候选策略回测 runner 合约：目录边界、override 规则、输出产物和状态语义。
- `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md` - 当前 agent 化实施硬规则：文档先行、实现对齐文档、每轮结束必须更新索引与进度。
- `docs/agent/RUNBOOK.md` - 当前阶段 Codex 运行手册：推荐阅读顺序、推荐命令顺序、写入边界与产物阅读顺序。
- `docs/agent/CLI_CONTRACT.md` - 当前 `agent_runtime` CLI 合约：已落地命令、通用 JSON 字段、`compare-runs` payload 与 guarded promotion 说明。
- `docs/agent/MCP_CONTRACT.md` - 当前 `agent_runtime` MCP-style contract：最小工具目录、`initialize/tools/list/tools/call` 子集、stdio 过渡约定与 `promote_candidate` 说明。
- `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md` - 当前阶段 `generated / validated / builtin` 的目录职责、默认动作矩阵与晋级门槛。
- `docs/agent/archive/DRY_RUN_2026-04-22.md` - 首轮 dry run 与 follow-up 历史记录。
- `docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md` - 当前阶段冻结说明：冻结范围、允许维护范围、恢复开发触发条件与推荐恢复顺序。
- `integrations/agent_runtime/README.md` - 阶段 2 通用 runtime 命名空间 skeleton 与迁移原则。

## 当前状态（2026-04-23）

- 当前阶段：阶段 1 `Codex-native`
- 当前批次：R2
- 当前状态：已达到冻结条件，默认进入维护期

### R1 已完成项

- [x] 落盘三阶段总规划并收口到本索引
- [x] 把总规划加入 `docs/README.md`
- [x] 建立本索引，作为 agent 化实施总入口
- [x] 建立变更工作流规则文档

### R2 当前完成项

- [x] 建立 `docs/agent/RUNBOOK.md`
- [x] 建立 `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`
- [x] 建立 `integrations/agent_runtime/README.md`
- [x] 预留 `integrations/agent_runtime/__init__.py` 命名空间
- [x] 建立 `integrations/agent_runtime/runtime.py` 最小过渡骨架
- [x] 建立 `integrations/agent_runtime/cli.py` 最小过渡命令面
- [x] 建立 `integrations/agent_runtime/result_pack.py` 最小结果打包骨架
- [x] 建立 `integrations/agent_runtime/memory_store.py` 最小实验记忆骨架
- [x] 完成阶段 1 首轮 dry run，并回写缺口到 `docs/agent/archive/DRY_RUN_2026-04-22.md`
- [x] 把 RUNBOOK 与 agent_runtime skeleton 接入索引
- [x] 为 `agent_runtime` 增加 `preflight` 与 `offline-smoke` 过渡命令
- [x] 为 `agent_runtime` 增加 offline-friendly fast path，并验证 `pack` / `record-memory` 成功链路
- [x] 为 `agent_runtime` 增加 `compare-runs` 过渡命令
- [x] 建立 `docs/agent/CLI_CONTRACT.md`
- [x] 预留 `integrations/agent_runtime/mcp_server.py` 过渡骨架
- [x] 建立 `docs/agent/MCP_CONTRACT.md`
- [x] 为 `validate/backtest` 增加结构化 precheck fast-fail 语义
- [x] 为 `validate/backtest` 增加首批 runtime-level `error_code` 分类
- [x] 建立 `integrations/agent_runtime/promote.py` guarded promotion helper
- [x] 为 CLI / MCP 增加 `promote` / `promote_candidate` 过渡入口
- [x] 为 `promote` 增加结构化 `smoke / topn_slice / regression` evidence checklist
- [x] 为 `promote` 增加 `evidence_ref` 自动回连能力，并给 `check_topn_slice` / `run_curated_regression` 补 `--json-out`
- [x] 为 `promote` 增加默认 smoke / topn_slice / regression 产物自动发现，并补证据来源回写字段
- [x] 为 `promote` / `promote_candidate` 增加关闭默认自动发现的 CLI/MCP 开关
- [x] 为 `promote` 默认自动发现增加“多候选不盲选”的歧义防呆
- [x] 新增 `tools/agent_strategy_backtest.py`，作为 agent 生成单个候选策略后的默认主链回测 runner：限制 `generated` 目录、运行静态检查、使用 config overrides、拒绝敏感 override、写结构化 `summary/metrics/objective` 产物

### R2 最新验证结果（2026-04-23）

- `python -m integrations.agent_runtime.cli preflight` 成功，已确认模板、默认协议、generated 目录与 offline fixture 齐备
- `python -m integrations.agent_runtime.cli offline-smoke --pack --record-memory` 成功
- `python -m integrations.agent_runtime.cli compare-runs --run-id offline_smoke_20260422_124547 --run-id offline_smoke_20260422_124547` 成功，当前自对比返回 `preferred_label=tie`
- `python -m integrations.agent_runtime.mcp_server list-tools` 成功
- `python -m integrations.agent_runtime.mcp_server list-tools` 当前已确认 tool catalog 包含 `promote_candidate`
- `python -m integrations.agent_runtime.mcp_server call-tool --tool health --arguments "{}"` 成功
- `python -m integrations.agent_runtime.cli promote --module strategy_library.generated.ai_iterative_momentum --run-ref missing-run --evidence smoke=pass` 成功返回结构化 dry-run block，当前确认 evidence checklist 与 `run_pack_unavailable` 语义可用
- `python tools/check_topn_slice.py --date 2025-05-16 --path output/_compare_results/current/merged_signals.csv --json-out output/agent_evidence/topn_slice_2025-05-16.json` 成功，当前已确认 file-based evidence artifact 可生成
- `python tools/run_curated_regression.py --group integration --dry-run --json-out output/agent_evidence/curated_regression_integration_dry_run.json` 成功，当前已确认 regression artifact 可结构化落盘
- `python -m integrations.agent_runtime.cli promote --module strategy_library.generated.ai_iterative_momentum --run-ref missing-run --evidence-ref smoke=run:offline_smoke_20260422_124547 --evidence-ref topn_slice=file:output/agent_evidence/topn_slice_2025-05-16.json` 成功返回结构化 dry-run block，当前已确认 smoke run pack + topn_slice JSON artifact 自动回连可用
- `python -m integrations.agent_runtime.cli promote --module strategy_library.generated.ai_iterative_momentum --run-ref missing-run` 成功返回结构化 dry-run block，当前已确认默认 smoke/topn_slice/regression 产物自动发现可用
- `python -m integrations.agent_runtime.cli promote --module strategy_library.generated.ai_iterative_momentum --run-ref missing-run --no-auto-evidence --evidence smoke=pass` 已补 contract + runtime/CLI/MCP 实现，并由单测覆盖显式禁用默认自动发现语义
- `python -m integrations.agent_runtime.cli promote` 当前已补“多候选不盲选”歧义防呆；若默认扫描命中多个 smoke/slice/regression 候选，会回写 `auto_discovery_issues` 并要求显式 `--evidence-ref`
- `python -m integrations.agent_runtime.cli validate --module strategy_library.generated.agent_missing_demo` 成功 fast-fail，返回 `status=validation_precheck_failed`
- `python -m integrations.agent_runtime.cli backtest --module strategy_library.generated.agent_missing_demo --start-time 20250102 --end-time 20250331` 成功 fast-fail，返回 `status=backtest_precheck_failed`
- `python -m integrations.agent_runtime.cli backtest --module strategy_library.builtin.offline_smoke --start-time 20250331 --end-time 20250102` 成功 fast-fail，返回 `error_code=invalid_date_window`
- `python -m pytest tests/test_agent_runtime.py tests/test_documentation_contracts.py -q` 成功，当前 `agent_runtime` transition layer + 文档契约回归 `45 passed`
- `python -m pytest tests/test_agent_runtime.py tests/test_documentation_contracts.py tests/test_check_topn_slice.py tests/test_tool_entrypoints.py -q` 成功，当前 promote evidence + tool artifact 回归 `58 passed`
- 成功产物已写入：
  - `output/agent_runs/offline_smoke_20260422_124547/`
  - `output/agent_memory/experiments.jsonl`
  - `output/agent_memory/best_candidates.json`

### R2 维护验证结果（2026-06-26）

- `python -m pytest tests/test_agent_strategy_backtest_tool.py -q` 成功，当前 agent 单候选回测 runner 合约 `4 passed`
- `python tools/agent_strategy_backtest.py --help` 成功，当前 CLI help 可正常渲染
- `python tools/perf_smoke.py` 成功，当前离线性能 smoke 通过

## 推荐阅读顺序

1. `AGENTS.md`
2. `docs/handbook.md`
3. `docs/agent/README.md`
4. `docs/agent/AI_STRATEGY_FACTORY.md`
5. `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md`
6. `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md`
7. `docs/agent/RUNBOOK.md`
8. `docs/agent/CLI_CONTRACT.md`
9. `docs/agent/MCP_CONTRACT.md`
10. `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`
11. `docs/agent/archive/DRY_RUN_2026-04-22.md`
12. `docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md`
13. `docs/validation/strategy_validation.md`

## 实施规则摘要

- 每个实施批次都必须先对齐本索引、`docs/agent/RUNBOOK.md` 与对应 contract 中的工作包与范围。
- 每完成一轮实现，必须同步更新：
  - `docs/agent/README.md`
  - 受影响的索引/契约文档
- 如果某轮变更新增了 agent 工具、JSON contract、目录结构或操作顺序，必须在同一轮补文档，不能把“文档稍后补”留到下一轮。

## 当前阶段建议

- 当前默认不再继续扩展 agent 化能力，先按 `docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md` 进入维护期
- 后续仅在真实触发条件出现时，才恢复下一轮功能开发
- 若恢复开发，优先顺序以 `docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md` 为准
