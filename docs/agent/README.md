# Agent 文档索引

Status: active

Last verified: 2026-07-14

本目录只保留一个当前主动 agent 合同：Codex 直接读取完整仓库并负责候选生成、结果解释和迭代决策。
确定性工具可以执行回测和记录研究状态，但不拥有决策权。

## 当前唯一入口

- `docs/agent/CODEX_ONLY_WORKFLOW.md` - canonical Codex-only 工作流；定义主命令、引擎可比性、campaign、冻结 shortlist、一次 sealed holdout 与 Bonferroni 门槛。
- `tools/codex_strategy.py` - Codex 发起单候选 `backtest` / `validate` 的隔离 worker 入口。
- `tools/codex_campaign.py` - Codex campaign `protocol-hash` / `init` / `status` / `freeze` 研究治理入口。
- `docs/agent/AI_STRATEGY_FACTORY.md` - 策略模板、生成与迭代背景说明；发生冲突时以 `CODEX_ONLY_WORKFLOW.md` 为准。
- `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md` - 底层单候选 runner 产物合同；不是主动 agent 入口。
- `docs/validation/strategy_validation.md` - diagnostic validation 与 sealed holdout 的统计语义。
- `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md` - `generated / validated / builtin` 写入与审批边界。

最短命令：

```powershell
$sealedProtocolSha = (python tools/codex_campaign.py protocol-hash --protocol path\to\sealed_protocol.json | ConvertFrom-Json).protocol_sha256
python tools/codex_campaign.py init --campaign-id demo_20260714 --max-candidates 10 --sealed-protocol-sha256 $sealedProtocolSha --familywise-alpha 0.05
python tools/codex_strategy.py backtest --module strategy_library.generated.codex_demo --start-time 20240102 --end-time 20251231 --campaign-id demo_20260714 --candidate-id c001 --override portfolio.engine=legacy
python tools/codex_campaign.py status --campaign-id demo_20260714
```

完整顺序、sealed protocol 示例和停止规则见 `CODEX_ONLY_WORKFLOW.md`。

## 不可变合同

- Codex 是唯一主动 agent；runner、CLI adapter、MCP server 和 campaign store 都是被动工具。
- `legacy` 与 `broker` 是独立、受支持的引擎，结果不要求相等。
- 候选比较必须绑定相同 engine、相同 protocol hash、相同 resolved config 和相同 data identity。
- `broker_replay_full` 只作可选跨引擎观察，不是 parity gate。
- 默认协议的 `diagnostic_first_half` / `diagnostic_second_half` 是可重复诊断窗口，不是 OOS。
- 真正 sealed holdout 只能在 shortlist 冻结、候选源码冻结后运行一次。
- sealed 统计门槛使用 `familywise_alpha / max_candidates`，不能按最终 shortlist 数量事后放宽。

## Deprecated Compatibility

以下文档和实现保留给旧脚本、旧产物读取和定向兼容测试，不再是推荐入口：

- `docs/agent/RUNBOOK.md`
- `docs/agent/CLI_CONTRACT.md`
- `docs/agent/MCP_CONTRACT.md`
- `integrations/agent_runtime/README.md`
- `integrations/openclaw/README.md`
- `python -m integrations.agent_runtime.cli ...`
- `python -m integrations.agent_runtime.mcp_server ...`

这些 surface 不得新增主动决策、候选记忆或晋级权威。历史设计和 dry-run 记录继续保留，
但其中的“未来 canonical path”“CLI first”或 OpenClaw 操作建议均已被
`CODEX_ONLY_WORKFLOW.md` 取代。

## 历史文档

- `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md` - 早期 agent 化变更规则。
- `docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md` - 早期阶段冻结记录。
- `docs/agent/archive/DRY_RUN_2026-04-22.md` - 首轮 dry run 历史记录。
- `docs/agent/CLI_CONTRACT.md` - deprecated `agent_runtime` CLI payload 合同。
- `docs/agent/MCP_CONTRACT.md` - deprecated MCP-style payload 合同。

## 推荐阅读顺序

1. `AGENTS.md`
2. `docs/handbook.md`
3. `docs/agent/CODEX_ONLY_WORKFLOW.md`
4. `strategies/templates/README.md`
5. `docs/validation/strategy_validation.md`
6. `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`

## 文档同步规则

当 Codex 主入口、campaign 状态机、验证统计语义、engine 比较规则或晋级边界变化时，必须在同一轮同步：

- `docs/agent/CODEX_ONLY_WORKFLOW.md`
- `docs/agent/README.md`
- `docs/validation/strategy_validation.md`
- `docs/validation/README.md`
- `docs/README.md`
- `docs/handbook.md` 或 `README.md`（如果用户入口变化）
