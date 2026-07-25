# Agent Runtime MCP Contract

> **Deprecated compatibility contract (2026-07-14).** MCP surface 只用于旧接入和定向
> contract smoke，不是主动 agent、推荐入口或晋级权威。Codex 是唯一主动 agent；新流程只使用
> `tools/codex_strategy.py`、`tools/codex_campaign.py` 和
> `docs/agent/CODEX_ONLY_WORKFLOW.md`。不得扩展新的 MCP 决策工具。

本文件描述已冻结的 `integrations/agent_runtime/mcp_server.py` MCP-style compatibility contract。

当前状态（2026-07-14）：

- 阶段：deprecated compatibility
- 形态：dependency-light stdio skeleton
- 范围：当前仅冻结最小工具面与 line-delimited JSON-RPC 子集
- 非目标：不接入外部 MCP SDK，也不重复实现 runtime 业务逻辑

相关入口：

- `docs/agent/README.md`
- `docs/agent/CLI_CONTRACT.md`
- `docs/agent/RUNBOOK.md`
- `integrations/agent_runtime/README.md`

## 1. 兼容实现定位

当前 `mcp_server.py` 只保留以下兼容目标：

- 冻结 tool names
- 冻结输入输出 schema
- 维持旧 MCP tool surface 与旧 CLI/runtime 的 payload 对齐

当前不做的事：

- 不额外引入 MCP SDK 依赖
- 不在 MCP 层复制 validation/backtest/compare 逻辑
- 不把 MCP 当作比 CLI 更高优先级的主入口
- 不增加主动决策、候选选择或晋级权威

## 2. 兼容 smoke 入口

```powershell
python -m integrations.agent_runtime.mcp_server list-tools
python -m integrations.agent_runtime.mcp_server call-tool --tool health --arguments "{}"
python -m integrations.agent_runtime.mcp_server stdio
```

说明：

- `list-tools`：打印当前工具目录与 input schema
- `call-tool`：直接调用一个工具，便于本地 smoke 或脚本调试
- `stdio`：运行 line-delimited JSON-RPC 子集，供旧客户端定向兼容

## 3. 当前协议子集

当前 `stdio` 模式实现以下方法：

- `initialize`
- `tools/list`
- `tools/call`

当前使用：

- line-delimited JSON
- 每行一个 JSON-RPC request
- 每行一个 JSON-RPC response

当前协议版本字段：

- `protocolVersion=agent-runtime-draft-2026-04-22`

说明：

- 这是当前仓库内部冻结的兼容版本标识；
- 协议范围以本文列出的固定 tool surface 为限。

## 4. 方法说明

### 4.1 `initialize`

请求示例：

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}
```

返回要点：

- `protocolVersion`
- `serverInfo`
- `capabilities.tools`

### 4.2 `tools/list`

请求示例：

```json
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
```

返回要点：

- `result.tools`
- 每个 tool 的：
  - `name`
  - `description`
  - `inputSchema`

### 4.3 `tools/call`

请求示例：

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "health",
    "arguments": {}
  }
}
```

返回要点：

- `result.content`
- `result.structuredContent`
- `result.isError`

当前规则：

- 工具真实 payload 放在 `structuredContent`
- `content[0].text` 是同一 payload 的文本化 JSON
- 若底层 payload `ok=false`，当前会返回 `isError=true`

## 5. 当前工具目录

### 5.1 `health`

用途：

- 返回 runtime 健康状态与迁移元信息

### 5.2 `preflight`

用途：

- 检查模板、默认协议、generated 目录与 offline fixture 是否齐备

### 5.3 `init_strategy`

用途：

- 从 canonical template 初始化 generated strategy

关键输入：

- `strategy_name`
- `template`
- `overwrite`

### 5.4 `run_validation`

用途：

- 运行 repo-local validation

关键输入：

- `module`
- `protocol_path`
- `output_root`

当前 fast-fail 语义：

- 若模块文件不存在，工具 payload 会直接返回：
  - `status=validation_precheck_failed`
  - `error_stage=precheck`
  - `error_code=module_not_found`
- 若 protocol 文件不存在，会直接返回：
  - `status=validation_precheck_failed`
  - `error_code=protocol_not_found`

当前 runtime-level 语义：

- 若模块文件存在，但导入/语法/`Strategy` 导出失败，会返回：
  - `status=validation_runtime_failed`
  - `error_code=module_load_failed`
- 若 validation case 执行失败，会返回：
  - `status=validation_runtime_failed`
  - `error_code=validation_case_failed`
- 若 gate 判定拒绝，会返回：
  - `status=validation_rejected`
  - `error_code=validation_rejected`

### 5.5 `run_backtest`

用途：

- 运行 repo-local backtest
- 可选 `pack` / `record_memory`

关键输入：

- `module`
- `start_time`
- `end_time`
- `overrides`
- `pack`
- `record_memory`

当前 fast-fail 语义：

- 若模块文件不存在，会直接返回：
  - `status=backtest_precheck_failed`
  - `error_code=module_not_found`
- 若日期窗口无效，会直接返回：
  - `status=backtest_precheck_failed`
  - `error_code=invalid_date_window`

当前 runtime-level 语义：

- 若模块文件存在，但导入/语法/`Strategy` 导出失败，会返回：
  - `status=failed`
  - `error_code=module_load_failed`
- 若执行阶段抛出组合回测异常，会返回：
  - `status=failed`
  - `error_code=backtest_execution_failed`

### 5.6 `run_offline_smoke`

用途：

- 运行固定离线夹具 fast path
- 可选 `pack` / `record_memory`

关键输入：

- `profile_timing`
- `pack`
- `record_memory`

### 5.7 `compare_runs`

用途：

- 读取两个 run pack 并返回结构化对比

关键输入：

- `baseline_run_ref`
- `candidate_run_ref`
- `runs_root`

关键输出：

- `comparability`
- `deltas`
- `scorecard`
- `preferred_run_id`

### 5.8 `promote_candidate`

用途：

- 基于 run pack 中的 validation evidence 评估或执行一次 guarded promotion；
- 当前只允许 `generated -> validated` 的 agent-assisted copy；
- `builtin` 仍是 assessment-only。

关键输入：

- `module`
- `run_ref`
- `runs_root`
- `target`
- `evidence`
- `evidence_refs`
- `required_evidence`
- `auto_discover_evidence`
- `approved`
- `execute`
- `overwrite`

关键输出：

- `eligible`
- `source`
- `destination`
- `validation`
- `evidence`
- `evidence_refs`
- `provided_evidence_refs`
- `auto_discovered_evidence_refs`
- `auto_discovery_issues`
- `auto_discover_evidence`
- `unmet_requirements`
- `hints`

当前语义：

- 默认只返回 dry-run plan：
  - `status=promotion_dry_run_ready`
- 当前 evidence checklist 已结构化为 `smoke / topn_slice / regression`
- 当前 `promote_candidate` 会按 `evidence -> evidence_refs -> 默认目录自动发现` 的顺序合并证据
- 当前默认 `auto_discover_evidence=true`；若 client 显式传 `false`，则只使用手动 evidence 与显式 refs
- 当前 `evidence_refs` 已支持把真实产物自动映射进 checklist：
  - `smoke=run:<run_id|run_dir>`
  - `topn_slice=file:<path>`
  - `regression=file:<path>`
- 当前也会默认扫描：
  - `output/agent_runs/` 中最近可识别的 offline smoke run pack
  - `output/agent_evidence/` 中最近匹配的 `topn_slice*.json`
  - `output/agent_evidence/` 中最近匹配的 `*regression*.json`
- 当前默认自动发现只有在单类 evidence 仅命中单一候选时才会直接采用；若命中多个候选，会停止自动选择并回写歧义信息
- 当前返回：
  - `provided_evidence_refs`：显式传入的 refs
  - `auto_discovered_evidence_refs`：自动补齐的 refs
  - `auto_discovery_issues`：自动扫描时发现的歧义项
  - `evidence_refs`：最终生效 refs
- 当前 `evidence.<name>` 还会补 `ref_kind / ref_target / ref_origin`
- 当前 `smoke` 默认 required；`required_evidence` 可把 `topn_slice` / `regression` 升级为 blocking gate
- 若 source scope、run pack 或 validation evidence 不满足要求，会返回：
  - `status=promotion_blocked`
- 若 `run_ref` 对应的 validation module 与 `module` 不一致，会返回：
  - `unmet_requirements` 包含 `validation_module_mismatch`
- 若 required evidence 缺失或 evidence 明确失败，会返回：
  - `unmet_requirements` 包含 `evidence_missing:<name>` 或 `evidence_failed:<name>`
- 若 evidence ref 本身不可读或类型不匹配，会返回：
  - `unmet_requirements` 包含 `evidence_ref_invalid:<name>`
- 若默认自动发现命中多个同类候选，且该 evidence 为 required，会返回：
  - `unmet_requirements` 包含 `auto_discovery_ambiguous:<name>`
- 若 `execute=true` 但没有 `approved=true`，会返回：
  - `status=promotion_blocked`
  - `unmet_requirements` 包含 `human_approval_required`
- 若门槛满足且显式批准，会返回：
  - `status=promotion_executed`
  - `action=copied|overwritten`
- 若 `target=builtin`，当前仍只允许 assessment：
  - `unmet_requirements` 包含 `builtin_promotion_manual_only`

## 6. 与 CLI/runtime 的关系

当前必须保持：

- MCP tool names 与 `docs/agent/MCP_CONTRACT.md` 一致
- MCP tool dispatch 与 `integrations/agent_runtime/runtime.py` 共用同一套业务逻辑
- CLI 与 MCP 不允许出现两套 backtest/validation/compare 实现

当前对应关系：

- `health` -> `build_health_report()`
- `preflight` -> `build_preflight_report()`
- `init_strategy` -> `scaffold_strategy_module()`
- `run_validation` -> `run_validation()`
- `run_backtest` -> `run_backtest()`
- `run_offline_smoke` -> `run_offline_smoke()`
- `compare_runs` -> `compare_runs()`
- `promote_candidate` -> `promote_candidate()`

## 7. 错误语义

当前分两层：

### 7.1 JSON-RPC 层错误

当前用于：

- `params` 不是对象
- tool name 缺失
- tool 不存在
- `arguments` 不是对象

当前会返回：

- `error.code`
- `error.message`

### 7.2 工具 payload 层错误

当前用于：

- 底层 runtime 已进入工具逻辑，但业务检查失败

例如：

- `compare_runs` 缺少 `summary.json`
- `run_validation` 在 precheck 阶段发现模块或 protocol 缺失
- `run_backtest` 在 precheck 阶段发现模块或日期窗口无效

当前会体现在：

- `result.structuredContent.ok=false`
- `result.structuredContent.status=<tool-specific status>`
- `result.isError=true`

## 8. 已知边界

- 当前只是 repo-local MCP-style skeleton，不是完整 SDK server
- 当前最小 tool surface 已冻结，不再扩展新的 tool name 或决策能力
- 当前 `stdio` 使用 line-delimited JSON，适合本地桥接，不代表已经覆盖所有外部 client 期望
- 新流程只使用 `tools/codex_strategy.py`、`tools/codex_campaign.py` 与
  `docs/agent/CODEX_ONLY_WORKFLOW.md`

## 9. 退役元数据与冻结集合

每个 CLI 输出、JSON-RPC 顶层响应及 `tools/call` 的 `structuredContent` 都附加统一
`deprecation` 对象；旧 `status` / `phase` 值保持不变。owner 是
`V1 architecture maintainers`，since 是 `2026-07-14`，复核与到期日期均为
`2027-01-14`。

MCP tool name 精确冻结为：`health`、`preflight`、`init_strategy`、`run_validation`、
`run_backtest`、`run_offline_smoke`、`compare_runs`、`promote_candidate`。集合由自动化
合同测试校验，不再安排 MCP SDK、sidecar 或新增 tool surface 路线图。
