# Claude Code Repository Guide

Claude Code 和其他编码代理必须先遵循根目录 `AGENTS.md`。

当前系统、配置与验证入口：

- `docs/handbook.md`
- `docs/architecture/CURRENT_ARCHITECTURE.md`
- `docs/README.md`

主项目只运行 V1；V2/V3 是独立项目，不得作为主项目实现或验证依据。策略研究的唯一
主动 agent 合同见 `docs/agent/CODEX_ONLY_WORKFLOW.md`。

任何代码或架构修改至少运行 `python tools/perf_smoke.py`；触及热路径、行情、缓存、
状态机、净值、批量调度或 panel 时还要运行 `python tools/hotpath_smoke.py`。
