# 阶段冻结说明（2026-04-23）

## 1. 决策结论

自 2026-04-23 起，当前 agent 化实施进入：

```text
freeze-by-default
```

含义：

- 当前阶段不再主动扩展新的 agent 功能面；
- 默认停止继续开发新的 `agent_runtime` 能力；
- 后续仅保留小范围维护、缺陷修复与文档同步；
- 只有在明确触发条件出现时，才恢复下一轮功能开发。

本次冻结针对的是以下当前成果组合：

- `Codex-native` 主工作流
- `integrations/agent_runtime/` 过渡 runtime / CLI / MCP skeleton
- `promote` guarded promotion
- `result_pack` / `memory_store` 最小结构化产物层

---

## 2. 为什么现在冻结

当前项目最有价值的能力已经形成闭环：

1. Codex 可以直接读取完整仓库、模板、文档与回测产物；
2. Codex 可以直接修改策略文件并触发本地验证/回测；
3. 项目已经有最小可用的结构化运行层，而不再依赖“稀疏 API 上下文”；
4. promotion 已经具备：
   - validation gate
   - smoke/slice/regression checklist
   - evidence ref 显式覆盖
   - 默认自动发现
   - `--no-auto-evidence`
   - 多候选不盲选的歧义防呆

因此，继续大幅扩展功能的收益已经明显下降，而复杂度和维护成本会继续上升。

当前最合理的策略不是“继续铺大摊子”，而是：

```text
收口 -> 冻结 -> 观察真实使用痛点 -> 再按触发条件恢复开发
```

---

## 3. 冻结范围

当前冻结范围包括：

- `integrations/agent_runtime/runtime.py`
- `integrations/agent_runtime/cli.py`
- `integrations/agent_runtime/mcp_server.py`
- `integrations/agent_runtime/promote.py`
- `integrations/agent_runtime/result_pack.py`
- `integrations/agent_runtime/memory_store.py`
- `docs/agent/` 当前契约与运行手册
- `docs/ai/CODEX_NATIVE_ROADMAP_2026-04-22.md` 中 R2 对应工作包

当前冻结的“已够用能力”包括：

- `health`
- `preflight`
- `init-strategy`
- `validate`
- `backtest`
- `offline-smoke`
- `compare-runs`
- `promote`
- `promote_candidate`

---

## 4. 当前冻结基线

截至 2026-04-23，冻结基线为：

### 4.1 运行能力基线

- 当前主路径仍是：

```text
Codex + repo-local files + local commands + structured artifacts
```

- `agent_runtime` 当前仍是 transition layer，而不是完全独立的新执行链；
- `integrations/openclaw/` 仍是现阶段底层 glue；
- `agent_runtime` 负责把高频动作收口成 agent-first 命令面。

### 4.2 promotion 基线

当前 `promote` / `promote_candidate` 已固定具备：

- guarded dry run
- `generated -> validated` 显式 approval 执行
- `builtin` assessment-only
- `smoke / topn_slice / regression` checklist
- `evidence_ref` 自动回连
- 默认 artifact 自动发现
- `--no-auto-evidence` / `auto_discover_evidence=false`
- 多候选不盲选：
  - 返回 `auto_discovery_issues`
  - required evidence 下返回 `auto_discovery_ambiguous:<name>`

### 4.3 当前验证基线

截至 2026-04-23，冻结前的目标回归为：

- `python -m pytest tests/test_agent_runtime.py tests/test_documentation_contracts.py -q`
  - `45 passed`
- `python -m pytest tests/test_agent_runtime.py tests/test_documentation_contracts.py tests/test_check_topn_slice.py tests/test_tool_entrypoints.py -q`
  - `58 passed`

这两组结果构成当前阶段冻结前的最小回归基线。

---

## 5. 冻结后允许做的事

冻结不是完全禁止修改，而是只允许低风险维护动作。

允许继续做：

1. 缺陷修复
   - 当前已存在能力的 bug fix
   - 文档与实现不一致的修正
   - 明确的回归修复

2. 小范围稳定性补丁
   - 错误消息更清晰
   - 明确的误用防呆
   - 不改变主流程的 contract 补强

3. 文档同步
   - 索引修正
   - 契约文档补漏
   - runbook 与实际命令保持一致

4. 测试维护
   - 为既有语义补测试
   - 修复文档契约测试漂移

原则：

- 不新增新的大能力；
- 不引入新的长期维护面；
- 不把“维护”伪装成“继续扩展”。

---

## 6. 冻结后明确不做的事

默认不再继续推进：

1. 扩大 MCP tool surface
2. 把 `agent_runtime` 做成更重的编排层
3. 新建 sidecar service / daemon / HTTP agent service
4. 在项目里尝试“嵌入 Codex”或复刻 Codex
5. 为了抽象而继续抽象 runtime 分层
6. 在没有真实痛点前继续把 `integrations/openclaw/` 强行全面收口

一句话：

```text
没有真实使用痛点，就不继续加层、加面、加服务。
```

---

## 7. 恢复开发的触发条件

只有出现以下任一情况，才建议结束冻结并恢复下一轮开发：

### 7.1 工具面触发

- Codex 会反复执行一串高度重复、稳定的人工命令；
- 这些动作已经足够固定，值得收口成新的 CLI/MCP tool。

### 7.2 证据选择触发

- 默认 evidence 自动发现仍在真实使用中频繁不够用；
- 即使已有 `--evidence-ref` / `--no-auto-evidence`，仍然经常出现人工负担或误用。

### 7.3 多用户/多客户端触发

- 不再只是 Codex 单人使用；
- 需要让其他 agent、脚本或客户端稳定调用同一套工具面。

### 7.4 服务化触发

- 出现跨机器执行、任务队列、审批审计、并发工作区管理需求；
- 明确进入产品化阶段。

### 7.5 维护成本触发

- `integrations/openclaw/` 与 `integrations/agent_runtime/` 的双路径开始带来明显重复维护成本；
- 这时才值得继续做 canonical path 收口。

---

## 8. 若恢复开发，优先级顺序

恢复开发时，优先顺序固定为：

1. 先补最真实的使用痛点
2. 再补 evidence 选择/消费约定
3. 再补 MCP tool surface
4. 最后才考虑 runtime 大收口
5. sidecar/service 仍必须最后，并且只在产品化触发后启动

不建议恢复开发时直接跳到：

- sidecar
- HTTP service
- 多进程编排
- 嵌入式 Codex 替代方案

---

## 9. 冻结期间推荐使用方式

冻结期间，建议保持以下工作模式：

1. 继续以 Codex-native 为主
2. 高频入口仍使用：
   - `preflight`
   - `offline-smoke`
   - `validate`
   - `backtest`
   - `compare-runs`
   - `promote`
3. 若 evidence 来源需要确定性，优先：
   - `--evidence-ref`
   - `--no-auto-evidence`
4. 若默认扫描出现歧义，显式 disambiguate，不依赖隐式选择

---

## 10. 文档联动要求

只要以下任一状态变化，本文件必须更新：

- 冻结状态解除
- 触发条件新增或删除
- 当前冻结范围变化
- 当前允许维护范围变化
- 当前回归基线变化

同步更新目标：

- `docs/agent/README.md`
- `docs/README.md`
- `docs/ai/CODEX_NATIVE_ROADMAP_2026-04-22.md`

---

## 11. 当前结论

当前建议结论：

```text
R2 已达到“先冻结、再观察”的条件
```

因此，从 2026-04-23 起：

- 默认暂停继续扩展 agent 化能力；
- 后续只做维护型修复；
- 等真实触发条件出现后，再开启下一轮开发。
