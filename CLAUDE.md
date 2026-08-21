# Claude Code Repository Guide

Claude Code 和其他编码代理必须先遵循根目录 `AGENTS.md`。

当前系统、配置与验证入口：

- `docs/handbook.md`
- `docs/architecture/CURRENT_ARCHITECTURE.md`
- `docs/README.md`
- `docs/CHANGE_RECIPES.md`

主项目只运行 V1；V2/V3 是独立项目，不得作为主项目实现或验证依据。策略研究的唯一
主动 agent 合同见 `docs/agent/CODEX_ONLY_WORKFLOW.md`。

本地验证默认运行 `python tools/verify_changed.py`，它按 `config/change-impact.json` 选择改动面相关的
最小充分验证。需要执行可自动化 gate 时使用 `python tools/verify_changed.py --execute`；策略目标回测等
手工项会由规划器列出。完整 `full_quality_gate`、覆盖率、类型、前端全量测试和 release/D4 证据默认由
`.github/workflows/full-ci.yml` 或发布流程运行，不作为每次本地修改的默认步骤。

触及 authoring、模板、scaffold、策略公共 API 或 Codex 工具时，规划器仍要求本地
`python tools/llm_authoring_gate.py`；触及性能敏感路径时本地运行 `perf_smoke.py --quick` /
`hotpath_smoke.py --quick`，canonical 性能回退检查由 CI/release 默认协议完成。
