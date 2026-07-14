# Agent Runtime Skeleton

> **Deprecated compatibility surface (2026-07-14).** 本目录不再承接未来 canonical
> runtime。Codex 是唯一主动 agent；新工作流使用 `tools/codex_strategy.py`、
> `tools/codex_campaign.py` 和 `docs/agent/CODEX_ONLY_WORKFLOW.md`。本目录只保留旧脚本、旧
> payload 和定向回归兼容，不再新增主动决策、记忆或晋级能力。

本目录是旧阶段 2 预留命名空间，现已冻结为兼容层。

当前状态（2026-07-14）：

- 状态：deprecated compatibility
- 阶段：frozen
- 角色：旧 CLI/MCP/result-pack payload 兼容
- 当前 canonical workflow：`docs/agent/CODEX_ONLY_WORKFLOW.md`

## 历史目标（不再推进）

本目录未来将统一承接：

- repo-local runtime
- machine-friendly CLI
- MCP server
- result pack / experiment memory
- promotion / guardrail helpers

从而把当前仍分散在：

- `integrations/openclaw/`
- `tools/`
- `tools/strategy_authoring/` 的本地校验 helper

逐步收口到统一 tool surface。

## 当前不做的事

本轮已落最小过渡骨架，但仍不在这里复制完整逻辑，也不创建一套新的并行执行链。

在正式迁移前：

- `integrations/openclaw/runtime.py` 仍是当前 repo-local glue
- `integrations/openclaw/cli_adapter.py` 仍是当前 machine-friendly CLI
- `integrations/agent_runtime/runtime.py` 目前只做薄封装与命名收口
- `integrations/agent_runtime/cli.py` 目前暴露过渡命令面，已支持 `health / preflight / init-strategy / validate / backtest / offline-smoke / compare-runs / promote`
- `integrations/agent_runtime/cli.py` 的 `backtest` 与 `offline-smoke` 已支持 `--pack` / `--record-memory`
- `docs/agent/CLI_CONTRACT.md` 已开始冻结当前 CLI JSON contract、`compare-runs` payload 与 guarded promotion 语义
- `integrations/agent_runtime/mcp_server.py` 已提供 dependency-light MCP-style skeleton
- `docs/agent/MCP_CONTRACT.md` 已开始冻结当前 MCP-style tool surface，并补 `promote_candidate` 映射
- `integrations/agent_runtime/runtime.py` 已对 `validate/backtest` 增加结构化 precheck fast-fail
- `integrations/agent_runtime/runtime.py` 已对 `validate/backtest` 增加首批 runtime-level `error_code` 分类
- `integrations/agent_runtime/promote.py` 已提供 guarded promotion helper：`generated -> validated` 允许 dry run / 显式 approval 执行，`builtin` 仍保持 assessment-only

## 兼容命令（不推荐用于新工作流）

仅在维护旧调用时使用以下入口：

```powershell
python -m integrations.agent_runtime.cli health
python -m integrations.agent_runtime.cli preflight
python -m integrations.agent_runtime.cli init-strategy --name demo_alpha
python -m integrations.agent_runtime.cli offline-smoke --pack --record-memory
python -m integrations.agent_runtime.cli validate --module strategy_library.generated.agent_demo_alpha
python -m integrations.agent_runtime.cli backtest `
  --module strategy_library.generated.agent_demo_alpha `
  --start-time 20250102 `
  --end-time 20250331 `
  --pack `
  --record-memory
python -m integrations.agent_runtime.cli compare-runs `
  --run-id run_a `
  --run-id run_b
python -m integrations.agent_runtime.cli promote `
  --module strategy_library.generated.agent_demo_alpha `
  --run-ref run_a
python -m integrations.agent_runtime.mcp_server list-tools
python -m integrations.agent_runtime.mcp_server call-tool --tool health --arguments "{}"
```

说明：

- `preflight` 用于快速确认模板、默认协议、generated 目录与离线夹具是否齐备；
- `offline-smoke` 用于在无 DB/Tushare 的固定夹具环境中验证 runtime / pack / memory 成功链路；
- `compare-runs` 用于对比两个已落盘 run pack 的 `summary / metrics / validation / artifacts_index`；
- `promote` 用于读取 run pack 中的 validation evidence，并把 `smoke / topn_slice / regression` checklist 一并放进 guarded plan；
- `mcp_server.py` 当前提供 `initialize / tools/list / tools/call` 子集，用于冻结首批 tool names 与 input schema；
- `validate/backtest` 当前会先做模块/协议/日期窗口 precheck，缺失时直接返回结构化失败 payload；
- `validate/backtest` 当前也会对常见 runtime 失败补稳定分类，例如 `module_load_failed`、`validation_rejected`、`backtest_execution_failed`；
- `promote` 当前默认是 dry run；只有加 `--approved --execute` 才会真正写 `strategy_library/validated/`，而 `builtin` 仍不允许自动写入；
- `promote` 当前会校验 `run_ref` 对应的 validation module 是否与 source module 一致；
- `promote` 当前默认要求 `smoke=pass`，会优先自动发现默认 smoke run pack 与 `output/agent_evidence/` 下的 `topn_slice/regression` JSON，也允许用 `--evidence-ref` 显式覆盖，再用 `--require-evidence` 把 `topn_slice` / `regression` 升级为 blocking gate；
- `promote` 当前只会在单一候选时采用默认自动发现；若某类 evidence 命中多个候选，会回写歧义信息并要求显式 `--evidence-ref`；
- `promote` 也允许用 `--no-auto-evidence` 关闭默认目录扫描，只保留显式 evidence / evidence-ref；
- `tools/check_topn_slice.py` 与 `tools/run_curated_regression.py` 当前已支持 `--json-out`，便于把 slice/regression 结果喂给 `promote`；
- 默认长链路 backtest 仍通过 `integrations.openclaw` 的底层 glue 执行，`agent_runtime` 现阶段先提供更稳定的 agent-first 命令面。

## 预期目录结构

```text
integrations/agent_runtime/
  __init__.py
  README.md
  runtime.py
  cli.py
  models.py
  result_pack.py
  memory_store.py
  promote.py
  guardrails.py
  mcp_server.py
```

## 冻结原则

- 不再迁移主动工作流或补充 MCP 能力
- 只做薄封装，优先复用现有稳定入口
- 保持旧 `integrations/openclaw/` 调用在必要范围内可兼容使用
- 不允许在 runtime 层重写 `backtest/` 主链

## 文档入口

先读：

1. `docs/agent/README.md`
2. `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md`
3. `docs/agent/CLI_CONTRACT.md`
4. `docs/agent/MCP_CONTRACT.md`
5. `tools/strategy_authoring/`
6. `integrations/openclaw/README.md`

## 后续维护

- 只修复阻断旧调用的兼容性缺陷。
- 新研究治理、worker 隔离和主入口能力只进入 Codex-only 工具。
- 新文档不得把本目录描述为 future canonical path。
