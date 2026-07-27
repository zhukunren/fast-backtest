# Deprecated Agent Runbook

本路径仅为旧 `agent_runtime` health payload 和外部书签保留，不再定义主动工作流。

当前唯一主动 agent 是 Codex。普通策略生产以 `.agents/skills/strategy-research/SKILL.md` 为准，
运行入口是 `tools/codex_strategy.py backtest`。campaign、shortlist 冻结与 sealed holdout 只在用户
明确要求正式验证时使用，合同见 `docs/agent/CODEX_ONLY_WORKFLOW.md`。

底层单候选产物合同见 `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md`，人工晋级边界见
`docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`。

`docs/agent/CLI_CONTRACT.md`、`docs/agent/MCP_CONTRACT.md` 与
`integrations/agent_runtime/` 只用于读取旧 payload 和兼容旧调用，不得获得主动决策、
候选记忆或自动晋级权威。
