# Codex 运行手册

> **Deprecated compatibility runbook (2026-07-14).** 当前唯一主动 agent 合同已迁移到
> `docs/agent/CODEX_ONLY_WORKFLOW.md`。日常策略研究只使用
> `tools/codex_strategy.py` 与 `tools/codex_campaign.py`；下文保留用于解释旧命令、旧产物和
> 历史迁移背景，不再定义推荐路径。若下文与 Codex-only 合同冲突，以新合同为准。

本手册面向当前阶段的实际使用方式：Codex 直接读取完整仓库、模板、文档、回测产物与日志，在明确边界下完成策略迭代。

当前仍处于阶段 1 `Codex-native`，因此本手册优先描述：

- 当前推荐阅读顺序
- 当前推荐命令顺序
- 当前允许写入路径
- 当前必须读取的产物

后续如果 CLI/MCP/runtime 入口发生变化，本手册必须和：

- `docs/agent/README.md`
- 受影响的 CLI/MCP/strategy promotion contract

在同一轮内同步更新。

## 1. 适用范围

当前适用于：

- Codex 在本仓库中进行策略生成与迭代
- 人工按 Codex-native 方式执行同样的闭环
- deprecated `agent_runtime` / OpenClaw / MCP 兼容操作的历史查询

## 2. 推荐阅读顺序

进入仓库后，建议按以下顺序阅读：

1. `AGENTS.md`
2. `docs/handbook.md`
3. `docs/agent/README.md`
4. `docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md`
5. `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md`
6. `docs/agent/RUNBOOK.md`
7. `strategies/templates/template.py`
8. `docs/validation/strategy_validation.md`
9. `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`
10. `integrations/openclaw/README.md`

如果本轮任务涉及验真、晋级或验证协议，再继续阅读：

11. `tools/validate_strategy.py`
12. `app/strategy_validation_service.py`
13. `docs/validation/strategy_validation_protocol_template.json`

如果本轮任务涉及 machine-friendly CLI 集成或结果对比，再继续阅读：

14. `docs/agent/CLI_CONTRACT.md`

如果本轮任务涉及 MCP/sidecar 接入准备，再继续阅读：

15. `docs/agent/MCP_CONTRACT.md`

## 3. 默认写入边界

当前阶段默认允许 Codex 写入：

- `strategy_library/generated/`
- `docs/agent/`
- `integrations/agent_runtime/`
- `output/agent_runs/`
- `output/agent_memory/`

未经人工明确批准，不应直接写入：

- `strategy_library/builtin/`
- `strategy_library/validated/`
- `backtest/` 主链核心实现
- `app/strategy_validation_service.py` 这类当前稳定主入口，除非任务本身就是在实现 runtime/validation 能力

## 4. 当前标准操作闭环

当前推荐用以下闭环，而不是“改完代码就停”：

```text
1. 读文档与模板
2. 在 strategy_library/generated/ 下创建或修改策略
3. 跑离线 smoke / targeted backtest / validation / slice check
4. 读日志、validation 报告、run_meta 与关键产物
5. 判断是否继续迭代
6. 满足条件后再进入人工审核
```

## 5. 当前推荐命令顺序

### 5.1 先做结构与最小可运行检查

以下 `agent_runtime preflight` 只用于兼容性排查，不再是 Codex 主流程；新流程从
`tools/codex_campaign.py` 与 `tools/codex_strategy.py` 开始：

```powershell
python -m integrations.agent_runtime.cli preflight
```

用途：

- 快速确认模板、默认 validation protocol、generated 目录与 offline fixture 是否齐备；
- 在进入长链路 backtest 前先判断当前仓库是否具备最小 agent runtime 条件。

### 5.2 优先使用官方 offline fast path

若本轮目的是确认 runtime、pack、memory 或离线闭环是否仍可工作，优先跑：

```powershell
python -m integrations.agent_runtime.cli offline-smoke `
  --pack `
  --record-memory
```

用途：

- 在无 DB/Tushare 环境下跑固定夹具回测；
- 同时验证 `output/agent_runs/` 与 `output/agent_memory/` 成功链路；
- 作为当前阶段最稳定的 agent-first fast path。

### 5.3 若只想做最小离线 smoke

```powershell
python tests/test_offline_smoke.py
```

用途：

- 验证仓库最小回测链是否仍可运行
- 在无 DB/Tushare 环境下做最小 smoke

### 5.4 对目标策略跑 validation

当前推荐入口：

```powershell
python tools/validate_strategy.py --module strategy_library.generated.demo_alpha
```

用途：

- 看策略是否满足当前 validation protocol
- 读取 `validation_report.json` / `validation_report.md`
- 若模块或 protocol 缺失，当前会先返回结构化 `validation_precheck_failed`，不再先跑完整 protocol cases
- 若模块可找到但导入/运行失败，当前会进一步返回 `validation_runtime_failed` 或 `validation_rejected`

### 5.5 对目标策略跑 agent-safe backtest

当前 agent 生成候选策略后的默认单候选回测入口是：

```powershell
python tools/agent_strategy_backtest.py `
  --module strategy_library.generated.demo_alpha `
  --start-time 20240101 `
  --end-time 20260626 `
  --panel-source parquet `
  --n-jobs auto `
  --min-return 4.0 `
  --max-drawdown 0.35 `
  --min-win-rate 0.55 `
  --min-slots 2x2
```

用途：

- 默认只允许 `strategy_library/generated/` 下的候选策略；
- 先运行 `tools.strategy_static_check`，静态检查有 error 时不进入真实回测；
- 通过 `apply_config_overrides()` / `run_backtest_session_with_overrides()` 进入主链，不创建 `config.ini.ini`，不修改 `config/config.ini` 或 `config/config.local.ini`；
- 默认 `panel.source=parquet`，让 agent 高频研究不依赖 MySQL 密码；
- 拒绝 `password/token/secret/api_key` 等敏感 override；
- 写出 `request.json`、`precheck.json`、`static_check.json`、`overrides.json`、`metrics.json`、`strategy_spec.json`、`contract_check.json`、`protocol.json`、`objective.json` 和 `summary.json`；
- `summary.json` 会汇总建议性的 `suggested_decision/suggested_decision_reason/suggested_next_action`，以及 contract、universe、audit、robustness、artifact 和 experiment registry 摘要，AI 应先读它作为导航索引，再结合源码、日志、CSV、run metadata 判断是否继续改策略。
- `decision_authority=advisory` 且 `codex_override_allowed=true` 表示 runner 不限制 Codex 继续阅读完整项目；覆盖建议时需记录原因和证据来源。

### 5.6 对关键日期做 slice 校验

修改排序、TopN、交易逻辑后，优先跑固定切片：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

用途：

- 对比关键交易日候选是否漂移
- 判断本轮修改是否影响 TopN 逻辑

### 5.7 需要完整工作流时

如果要从模板初始化再跑完整 repo-local workflow，可使用当前临时入口：

```powershell
python integrations/openclaw/strategy_workflow.py full `
  --strategy-name demo_alpha `
  --template basic `
  --start-time 20250102 `
  --end-time 20250331
```

说明：

- 这是过渡期工具；
- 该过渡工具已冻结，不再由 `integrations/agent_runtime/` 接管主动工作流。

### 5.8 真实策略回测的性能入口

Codex 生成候选策略后，真实目标窗口和多轮搜索使用
`tools/codex_strategy.py backtest`。它在隔离 worker 中调用底层
`tools/agent_strategy_backtest.py`，并由 `tools/codex_campaign.py` 记录候选预算和 shortlist 状态。

人工调试或一次性完整项目运行时，可以直接运行 `main.py`：

```powershell
$env:STRATEGY_MODULE="strategy_library.generated.agent_demo_alpha"
$env:START_TIME="20250102"
$env:END_TIME="20250331"
$env:PRICE_PANEL_SOURCE="parquet"
$env:N_JOBS="auto"
python main.py
```

deprecated `agent_runtime` 入口仅可用于旧结构化包、旧记忆和 CLI/MCP contract 兼容验证：

```powershell
python -m integrations.agent_runtime.cli backtest `
  --module strategy_library.generated.agent_demo_alpha `
  --start-time 20250102 `
  --end-time 20250331 `
  --pack `
  --record-memory
```

用途：

- `tools/codex_strategy.py`：Codex 高频真实回测和验真的 canonical 入口
- `tools/agent_strategy_backtest.py`：由 Codex wrapper 调用的底层兼容 runner
- `main.py`：人工直接运行完整项目的主入口
- 在 `output/agent_runs/` 下写结构化摘要包
- 在 `output/agent_memory/` 下追加实验记录
- 若只是验证 CLI/runtime 是否活着，优先用 `preflight` 与 `offline-smoke`，再决定是否进入真实策略 backtest

### 5.9 对比两轮已落盘 run pack

当已经有两个 run pack 时，优先用结构化对比，而不是人工逐个翻 JSON：

```powershell
python -m integrations.agent_runtime.cli compare-runs `
  --run-id run_a `
  --run-id run_b
```

用途：

- 把第一项视为 baseline、第二项视为 candidate；
- 直接读取 `summary.json` / `metrics.json` / `validation_summary.json` / `artifacts_index.json`；
- 返回 `comparability`、`deltas`、`scorecard` 与 `preferred_run_id`，便于快速判断本轮是否值得保留。

### 5.10 满足门槛后做 guarded promotion

当候选已经有结构化 validation evidence，且需要把策略从 `generated` 沉淀到 `validated` 时，先做 dry run：

```powershell
python -m integrations.agent_runtime.cli promote `
  --module strategy_library.generated.agent_demo_alpha `
  --run-ref run_a
```

若 dry run 已显示 `status=promotion_dry_run_ready`，并且人工确认允许写入，再显式执行：

```powershell
python -m integrations.agent_runtime.cli promote `
  --module strategy_library.generated.agent_demo_alpha `
  --run-ref run_a `
  --evidence-ref smoke=run:offline_smoke_20260422_124547 `
  --evidence-ref topn_slice=file:output/agent_evidence/topn_slice_2025-05-16.json `
  --require-evidence regression `
  --evidence regression=pass `
  --approved `
  --execute
```

用途：

- 先验证 source scope、run pack 可读性与 validation decision；
- 额外校验 `run_ref` 对应的 validation module 是否与当前 source module 一致；
- 把 `smoke / topn_slice / regression` checklist 一并收口到 plan payload，并优先复用真实 run pack / JSON artifact；
- 把 `generated -> validated` 的复制动作收口到同一个 guarded helper；
- 明确 `builtin` 仍是 assessment-only，不允许自动写入。

### 5.11 需要 MCP-style tool surface 时

MCP-style skeleton 已弃用为 compatibility surface；只有维护旧接入时才运行以下 smoke：

```powershell
python -m integrations.agent_runtime.mcp_server list-tools
python -m integrations.agent_runtime.mcp_server call-tool --tool health --arguments "{}"
```

若要跑 line-delimited stdio 子集：

```powershell
python -m integrations.agent_runtime.mcp_server stdio
```

用途：

- 冻结最小 tool names 与 input schema；
- 证明 MCP tool surface 与 CLI/runtime 走同一套底层逻辑；
- 不再为 sidecar 或外部主动 agent 扩展新能力。

## 6. 产物阅读顺序

当一轮回测或 validation 完成后，建议按以下顺序阅读：

1. `output/agent_strategy_runs/<run>/summary.json`
2. `output/agent_strategy_runs/<run>/metrics.json`
3. `output/agent_strategy_runs/<run>/objective.json`
4. `output/agent_strategy_runs/<run>/contract_check.json`
5. `output/agent_strategy_runs/<run>/protocol.json`
6. `validation_report.json` / `validation_report.md`
7. `output/agent_strategy_runs/<run>/runtime/logs/backtest_<run_id>.log`
8. `output/agent_strategy_runs/<run>/runtime/run_meta/<run_id>.json`
9. backtest JSON 摘要里的：
   - `status`
   - `reason`
   - `final_net_value`
   - `max_drawdown`
   - `stage_timings_sec`
10. `tools/check_topn_slice.py` 输出
11. 必要时再深挖 `output/` 下原始 CSV / 明细

原则：

- 先看结构化摘要；
- 不够再看原始产物；
- JSON 是稳定索引，不是唯一证据；源码、日志、CSV 和 run metadata 都是一等证据；
- 不要每轮一上来就人工翻所有 CSV。

## 7. 当前决策边界

### 可以自动继续迭代的情况

- validation 未通过，但原因明确且属于策略逻辑可修复范围
- backtest 完成，但收益/回撤/稳健性不达标
- slice check 发现排序或候选漂移，需要继续修复

### 应暂停并让人工确认的情况

- 想把策略从 `generated` 晋级到 `validated`
- 想把策略写入 `builtin`
- 发现需要修改回测主链、验证协议或执行语义基础规则
- 发现模板/协议/主链之间存在结构性冲突，而不是单个策略问题

更细边界见：

- `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`

补充：

- `promote` 命令可以先给出 dry-run assessment，但真正写 `strategy_library/validated/` 之前仍需要人工确认并显式加 `--approved --execute`
- `promote` 当前默认要求 `smoke=pass`；若默认目录下存在可用 offline smoke run pack / slice / regression JSON，会自动发现并回写到 plan payload
- 若要固定证据来源或覆盖默认选择，可显式补 `--evidence-ref smoke=run:<run_id>` 与 `--evidence-ref topn_slice=file:<path>`
- 若要完全关闭默认扫描，只保留本次显式证据，可加 `--no-auto-evidence`
- 若默认扫描命中多个同类候选，当前不会替你盲选，而会回写歧义信息；这时应显式补 `--evidence-ref`
- 若本轮改动涉及 TopN/排序/合并逻辑，建议先用 `python tools/check_topn_slice.py --date 2025-05-16 --top 10 --json-out ...` 产出 JSON，再通过默认发现或 `--evidence-ref topn_slice=file:<path>` 接入
- 若本轮还要求固定回归证明，可再加 `--require-evidence regression --evidence regression=pass`
- `promote --target builtin` 当前只作为 assessment helper，不会自动写盘

## 8. 当前阶段的工具定位说明

- `tools/codex_strategy.py` / `tools/codex_campaign.py`：当前 canonical Codex-only tool surface
- `integrations/openclaw/`：deprecated compatibility surface
- `integrations/agent_runtime/`：deprecated compatibility surface，不再是未来 canonical path
- `integrations/agent_runtime/README.md`：当前阶段 2 skeleton 说明文档与迁移入口
- `integrations/agent_runtime/runtime.py`：当前最小过渡 runtime 骨架
- `integrations/agent_runtime/cli.py`：当前过渡 CLI 命令面，已支持 `preflight` / `offline-smoke` / `compare-runs` / `promote`
- `integrations/agent_runtime/mcp_server.py`：当前 MCP-style 过渡骨架，已支持 `initialize / tools/list / tools/call` 子集
- `integrations/agent_runtime/result_pack.py`：当前最小结果打包骨架
- `integrations/agent_runtime/memory_store.py`：当前最小实验记忆骨架
- `integrations/agent_runtime/promote.py`：当前 guarded promotion helper，负责 `generated -> validated` dry run 与显式 approval 执行
- `tools/agent_strategy_backtest.py`：agent 单候选策略回测 runner，负责目录边界、静态检查、主链 override 回测、敏感 override 拒绝和结构化产物
- `docs/agent/AGENT_STRATEGY_BACKTEST_RUNNER.md`：上述 runner 的稳定合约文档
- `docs/agent/CLI_CONTRACT.md`：当前 CLI JSON contract、`compare-runs` payload 与 guarded promotion 说明
- `docs/agent/MCP_CONTRACT.md`：当前 MCP-style contract、stdio 子集与 `promote_candidate` 说明
- `tools/strategy_authoring/`：Codex/template 产出的 V2 signal strategy 与 RuleProfile 模块本地校验 helper

## 9. 下一轮更新触发条件

只要出现以下任一情况，本手册必须同步更新：

- 新增 `agent_runtime` CLI
- 新增或变更 `tools/agent_strategy_backtest.py` 的 JSON contract
- 新增 MCP tool surface
- backtest/validation 推荐命令改变
- `generated / validated / builtin` 晋级边界改变
- `output/agent_runs/` 或 `output/agent_memory/` 开始成为标准产物
