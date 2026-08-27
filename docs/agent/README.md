# Agent 文档索引

Status: active

Last verified: 2026-08-08

Codex 是仓库内唯一主动策略生产 agent。确定性工具只负责检查、回测和落盘。默认策略生产与正式
验证是两条独立路径；旧 Agent/OpenClaw/MCP 兼容入口已删除。

## 默认策略生产

- `docs/agent/CODEX_PLUGIN.md`：可公开分发的 `jshs-strategy-research` companion plugin 及其完整 checkout 依赖。
- `.agents/skills/strategy-research/SKILL.md`：默认操作合同和停止条件。
- `tools/codex_strategy.py backtest`：可信本地回测入口。
- `strategies/templates/README.md`：策略接口、模板角色、按需能力和 A/B 口径。
- `docs/agent/CODEX_ONLY_WORKFLOW.md`：策略生产固定参数合同，以及进入生产前的参数圆整规则。
- `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md`：底层 runner 的参数、阶段和产物合同。

普通循环不预加载正式研究治理。源码安全、敏感配置和输出隔离始终硬阻断；其它失败语义以 runner
产物合同为准。

## 显式正式验证

用户明确要求验证、晋级或 sealed holdout 时再读取：

- `docs/agent/CODEX_ONLY_WORKFLOW.md`：正式研究治理、引擎可比性、campaign 和 sealed holdout。
- `tools/codex_campaign.py`：protocol hash、候选预算、状态和 shortlist freeze。
- `docs/validation/strategy_validation.md`：diagnostic 与 sealed holdout 的统计语义。
- `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`：`generated / validated / builtin`
  写入与审批边界。

## Single Integration Surface

旧 Agent/OpenClaw/MCP 兼容入口、协议文档和 wrapper 已物理删除。新自动化只能调用当前 V1
工具链，不得恢复旧命令、旧协议或第二套研究工作流。

## 推荐阅读顺序

1. `AGENTS.md`
2. `.agents/skills/strategy-research/SKILL.md`
3. 目标策略模块
4. 按需读取 `strategies/templates/README.md`、框架源码或运行产物

正式验证再读取 `docs/agent/CODEX_ONLY_WORKFLOW.md` 和 `docs/validation/strategy_validation.md`。

## 文档同步规则

默认策略循环变化时同步 `AGENTS.md`、skill、handbook、主 README 和模板索引。正式验证、campaign、
engine 比较或晋级边界变化时，再同步 validation 与 promotion 文档；一次性计划不进入活动文档树。
