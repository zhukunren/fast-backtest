# Agent Runtime Compatibility

> Deprecated and frozen since 2026-07-14.

Owner: `V1 architecture maintainers`. Review and expiry: `2027-01-14`.

Codex 是唯一主动 agent。新策略研究使用 `tools/codex_strategy.py`、
`tools/codex_campaign.py` 和 `docs/agent/CODEX_ONLY_WORKFLOW.md`。

本目录只保留旧 CLI、MCP 和 result-pack payload 的兼容实现。支持的旧命令面包括：

- `health` / `preflight` / `init-strategy`
- `validate` / `backtest` / `offline-smoke`
- `compare-runs` / `promote`

兼容调用示例：

```powershell
python -m integrations.agent_runtime.cli health
python -m integrations.agent_runtime.cli offline-smoke --pack --record-memory
python -m integrations.agent_runtime.mcp_server list-tools
```

稳定字段和失败分类见 `docs/agent/CLI_CONTRACT.md`，MCP tool names 与 input schema 见
`docs/agent/MCP_CONTRACT.md`。旧 runbook 路径保留在 `docs/agent/RUNBOOK.md`。

维护边界：

- 只修复阻断旧调用的兼容性缺陷。
- 不新增主动决策、候选记忆、自动晋级或并行回测主链。
- `promote` 继续默认 dry run，真实写入需要显式批准。
- 新研究治理和 worker 隔离能力只进入 Codex-only 工具。
- 所有 CLI/MCP 顶层 JSON 及 MCP tool structured payload 都附加统一 `deprecation`
  对象，既有 `status` / `phase` 不变。
- 到期日期触发消费者复核，不会在未知外部消费者仍存在时自动删除兼容模块。
