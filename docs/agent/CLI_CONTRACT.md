# Agent Runtime CLI Contract

> **Deprecated compatibility contract (2026-07-14).** `agent_runtime` CLI 不再是主动
> agent 或推荐入口。Codex 是唯一主动 agent；新调用使用 `tools/codex_strategy.py`、
> `tools/codex_campaign.py`，规范见 `docs/agent/CODEX_ONLY_WORKFLOW.md`。本文仅用于旧脚本和
> 旧 JSON payload 兼容，不接受新的工作流或决策能力。

本文件描述当前过渡期 `agent_runtime` CLI 的机器友好命令面与 JSON 约定。

当前状态（2026-07-14）：

- 阶段：deprecated compatibility
- 范围：当前已落地的 CLI 子命令
- 目标：只维持旧调用和旧 payload 可读性；不承载主动 agent 决策

相关入口：

- `docs/agent/README.md`
- `docs/agent/RUNBOOK.md`
- `integrations/agent_runtime/README.md`

## 1. 兼容命令（不推荐用于新工作流）

```powershell
python -m integrations.agent_runtime.cli health
python -m integrations.agent_runtime.cli preflight
python -m integrations.agent_runtime.cli init-strategy --name demo_alpha
python -m integrations.agent_runtime.cli validate --module strategy_library.generated.agent_demo_alpha
python -m integrations.agent_runtime.cli backtest --module strategy_library.generated.agent_demo_alpha --start-time 20250102 --end-time 20250331 --pack --record-memory
python -m integrations.agent_runtime.cli offline-smoke --pack --record-memory
python -m integrations.agent_runtime.cli compare-runs --run-id run_a --run-id run_b
python -m integrations.agent_runtime.cli promote --module strategy_library.generated.agent_demo_alpha --run-ref run_a
```

说明：

- 所有命令默认输出 JSON 到 stdout；
- 成功返回码为 `0`；
- 当前已实现的失败路径会尽量返回结构化 `ok/status/reason`，但整体 CLI 仍处于过渡期，不承诺所有异常都已完全结构化。

## 2. 通用 JSON 字段

当前命令面推荐优先依赖以下公共字段：

- `ok`：是否成功
- `adapter`：当前固定为 `agent_runtime`
- `status`：结构化状态，例如 `transition`、`preflight_ok`、`completed`、`compared`
- `reason`：失败或补充说明；成功时通常为空字符串
- `error_stage`：失败发生在哪一层，例如 `precheck`、`runtime`
- `error_code`：机器友好的失败分类，例如 `module_not_found`、`protocol_not_found`、`invalid_date_window`
- `precheck`：validation/backtest 当前会附带结构化前置检查结果
- `hints`：失败后的下一步建议

若命令返回回测或对比结果，再按各自 payload 读取更细字段。

## 3. 命令语义

### 3.1 `health`

用途：

- 返回当前 runtime 迁移状态；
- 让旧调用识别该 surface 已弃用；canonical path 是 Codex-only 工具，而非另一套 integration runtime。

首批关键字段：

- `phase`
- `backing_runtime`
- `generated_dir`
- `default_protocol`
- `templates`

### 3.2 `preflight`

用途：

- 进入长链路 validation/backtest 之前先检查模板、默认协议、generated 目录与 offline fixture 是否齐备。

首批关键字段：

- `checks.default_protocol`
- `checks.generated_dir`
- `checks.offline_smoke_fixture_root`
- `templates.basic`
- `templates.factor`

### 3.3 `init-strategy`

用途：

- 从 canonical template 初始化 `strategy_library/generated/agent_<slug>.py`

首批关键字段：

- `action`
- `strategy_name`
- `module`
- `path`
- `template`

### 3.4 `validate`

用途：

- 对目标策略运行 repo-local validation

首批关键字段：

- `module`
- `decision`
- `summary`
- `json_report`
- `markdown_report`

当前 fast-fail 语义：

- 若模块文件不存在，不再先跑完整 protocol cases，而是直接返回：
  - `ok=false`
  - `status=validation_precheck_failed`
  - `error_stage=precheck`
  - `error_code=module_not_found`
  - `precheck.module_path`
- 若 protocol 文件不存在，直接返回：
  - `status=validation_precheck_failed`
  - `error_code=protocol_not_found`

当前 runtime-level 语义：

- 若模块文件存在，但导入/语法/`Strategy` 导出本身失败，当前会返回：
  - `status=validation_runtime_failed`
  - `error_stage=runtime`
  - `error_code=module_load_failed`
- 若 validation case 本身执行失败，当前会返回：
  - `status=validation_runtime_failed`
  - `error_code=validation_case_failed`
- 若 case 能执行，但 gate 结论为拒绝，当前会返回：
  - `status=validation_rejected`
  - `error_stage=validation`
  - `error_code=validation_rejected`

### 3.5 `backtest`

用途：

- 对目标策略运行 repo-local backtest；
- 可选写入 `output/agent_runs/` 与 `output/agent_memory/`

首批关键字段：

- `module`
- `run_id`
- `status`
- `final_net_value`
- `max_drawdown`
- `signal_stock_count`
- `pack_result`
- `memory_result`

当前 fast-fail 语义：

- 若模块文件不存在，直接返回：
  - `ok=false`
  - `status=backtest_precheck_failed`
  - `error_stage=precheck`
  - `error_code=module_not_found`
- 若日期格式错误或 `start_time > end_time`，直接返回：
  - `status=backtest_precheck_failed`
  - `error_code=invalid_date_window`
  - `precheck.start_time_valid`
  - `precheck.end_time_valid`
  - `precheck.date_range_valid`

当前 runtime-level 语义：

- 若模块文件存在，但导入/语法/`Strategy` 导出本身失败，当前会返回：
  - `status=failed`
  - `error_stage=runtime`
  - `error_code=module_load_failed`
- 若执行阶段抛出组合回测异常，当前会返回：
  - `status=failed`
  - `error_code=backtest_execution_failed`
- 若识别到配置层问题，当前会返回：
  - `error_code=config_invalid`

### 3.6 `offline-smoke`

用途：

- 在固定离线夹具环境中快速验证 runtime / pack / memory 成功链路；
- 当前推荐作为 dry run 的标准 fast path。

首批关键字段：

- `module`
- `run_id`
- `mode`
- `final_net_value`
- `max_drawdown`
- `duration_sec`
- `trade_date_start`
- `trade_date_end`
- `pack_result`
- `memory_result`

### 3.7 `compare-runs`

用途：

- 对比两个已存在的 run pack；
- 第一项 `--run-id` 视为 baseline，第二项视为 candidate；
- 读取 `summary.json`、`metrics.json`、`validation_summary.json` 与 `artifacts_index.json` 做结构化对比。

输入约束：

- 必须提供恰好两个 `--run-id`
- 默认从 `output/agent_runs/` 读取，也可用 `--runs-root` 覆盖
- `--run-id` 当前既可传 run id，也可传 run pack 目录

首批关键字段：

- `baseline`
- `candidate`
- `comparability`
- `deltas`
- `scorecard`
- `preferred_run_id`
- `preferred_label`
- `reasons`

当前失败语义：

- 若 run pack 缺少 `summary.json` 或 `metrics.json`，当前会返回：
  - `ok=false`
  - `status=compare_failed`
  - `reason=<missing artifact path>`

### 3.8 `promote`

用途：

- 基于 run pack 中的结构化 validation evidence 评估一次 guarded promotion；
- 当前仅支持 `generated -> validated` 的 agent-assisted copy；
- `builtin` 仍保持 assessment-only，不允许自动写入。

推荐调用：

```powershell
python -m integrations.agent_runtime.cli promote `
  --module strategy_library.generated.agent_demo_alpha `
  --run-ref run_a
```

若确认满足门槛且已得到人工批准，再显式执行：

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

若需要禁用默认目录自动发现，只保留显式传入的 `--evidence` / `--evidence-ref`：

```powershell
python -m integrations.agent_runtime.cli promote `
  --module strategy_library.generated.agent_demo_alpha `
  --run-ref run_a `
  --no-auto-evidence `
  --evidence smoke=pass
```

首批关键字段：

- `eligible`
- `requires_human_approval`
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

- 默认不写文件，只返回 promotion dry-run plan：
  - `status=promotion_dry_run_ready`
  - `eligible=true`
- 当前 evidence checklist 已结构化为：
  - `smoke`
  - `topn_slice`
  - `regression`
- 当前 `promote` 会按以下优先级组装证据：
  1. `--evidence`
  2. `--evidence-ref`
  3. 默认目录自动发现
- 当前默认 `auto_discover_evidence=true`；若传 `--no-auto-evidence`，则不会扫描默认目录
- 当前 `--evidence-ref` 已支持把真实产物自动映射进 checklist：
  - `smoke=run:<run_id|run_dir>`
  - `topn_slice=file:<path>`
  - `regression=file:<path>`
- 当前也会自动扫描默认目录补齐缺失 evidence ref：
  - `smoke`：优先扫描 `output/agent_runs/` 中最近可识别的 offline smoke run pack
  - `topn_slice`：扫描 `output/agent_evidence/` 中最近匹配的 `topn_slice*.json`
  - `regression`：扫描 `output/agent_evidence/` 中最近匹配的 `*regression*.json`
- 当前默认自动发现只有在“某类 evidence 仅匹配到单一候选”时才会直接采用；若同类候选超过 1 个，会停止自动选择并回写歧义信息
- 当前返回字段含义：
  - `provided_evidence_refs`：本次调用显式传入的 evidence refs
  - `auto_discovered_evidence_refs`：本次 dry run 自动补齐的 evidence refs
  - `auto_discovery_issues`：默认扫描时发现的歧义项，例如多个 smoke run pack 同时匹配
  - `evidence_refs`：最终生效的 evidence refs（显式输入优先，自动发现补缺）
- 当前每个 `evidence.<name>` 还会补：
  - `ref_kind`
  - `ref_target`
  - `ref_origin`
- 当前 `smoke` 默认 required；`topn_slice` / `regression` 默认 conditional，可通过 `--require-evidence` 升级为 blocking checklist
- 若 source 不在 `strategy_library/generated/`、缺少 `run_ref`、run pack 不可读或 validation 未通过，当前会返回：
  - `status=promotion_blocked`
  - `ok=false`
- 若 `run_ref` 对应的 validation module 与 `--module` 不一致，当前会返回：
  - `unmet_requirements` 包含 `validation_module_mismatch`
- 若 required evidence 缺失，当前会返回：
  - `status=promotion_blocked`
  - `unmet_requirements` 包含 `evidence_missing:<name>`
- 若 evidence 明确失败，当前会返回：
  - `unmet_requirements` 包含 `evidence_failed:<name>`
- 若 evidence ref 本身不可读或类型不匹配，当前会返回：
  - `unmet_requirements` 包含 `evidence_ref_invalid:<name>`
- 若默认自动发现命中多个同类候选，且该 evidence 当前为 required，当前会返回：
  - `unmet_requirements` 包含 `auto_discovery_ambiguous:<name>`
  - `auto_discovery_issues.<name>.candidate_refs` 列出待人工确认的候选 refs
- 若加 `--execute` 但没有 `--approved`，当前会返回：
  - `status=promotion_blocked`
  - `unmet_requirements` 包含 `human_approval_required`
- 若满足门槛且显式 `--approved --execute`，当前会返回：
  - `status=promotion_executed`
  - `action=copied|overwritten`
- 若目标是 `builtin`，当前只允许 assessment，不允许自动写入：
  - `status=promotion_blocked`
  - `unmet_requirements` 包含 `builtin_promotion_manual_only`

## 4. `compare-runs` payload 说明

### 4.1 基础结构

返回示意：

```json
{
  "ok": true,
  "adapter": "agent_runtime",
  "status": "compared",
  "baseline_run_id": "run_a",
  "candidate_run_id": "run_b",
  "baseline": {
    "run_id": "run_a",
    "module": "strategy_library.generated.agent_demo_alpha",
    "status": "completed",
    "validation_decision": "hold",
    "final_net_value": 1.1,
    "max_drawdown": 0.12,
    "duration_sec": 5.0
  },
  "candidate": {
    "run_id": "run_b",
    "module": "strategy_library.generated.agent_demo_alpha",
    "status": "completed",
    "validation_decision": "promote",
    "final_net_value": 1.25,
    "max_drawdown": 0.08,
    "duration_sec": 4.0
  }
}
```

### 4.2 `comparability`

当前用于帮助 agent 判断“这两个 run 是否适合直接排名”：

- `same_module`
- `same_trade_window`
- `same_command`
- `comparable_for_ranking`
- `warnings`

当前规则：

- 至少要求 `same_trade_window=true` 且 `same_command=true`，才会给出正式 `preferred_run_id`
- 即使不可直接排名，仍会返回各指标的结构化 delta

### 4.3 `deltas`

当前首批比较指标：

- `status_rank`
- `validation_rank`
- `final_net_value`
- `max_drawdown`
- `duration_sec`

每个指标包含：

- `baseline`
- `candidate`
- `delta`：当前统一为 `candidate - baseline`
- `preference`：`higher` 或 `lower`
- `better_run_id`

注意：

- 对于 `max_drawdown`、`duration_sec` 这类越小越好的指标，`delta < 0` 通常表示 candidate 改善；
- `better_run_id=null` 表示平局或当前值不可比较。

### 4.4 `scorecard` 与 `reasons`

- `scorecard.baseline_wins`
- `scorecard.candidate_wins`
- `scorecard.ties`
- `reasons`

当前 `reasons` 只记录 candidate 相对 baseline 的胜出理由，便于 agent 直接生成“是否采用本轮结果”的简短判断。

## 5. 当前推荐调用顺序

当前推荐优先顺序：

```text
health -> preflight -> offline-smoke -> validate/backtest -> compare-runs -> promote
```

说明：

- 若只是确认 runtime 是否可工作，优先 `preflight + offline-smoke`
- 若已经得到多个 run pack，再用 `compare-runs` 做结构化筛选
- 若候选满足条件，再用 `promote` 先做 dry run，确认通过后才显式执行复制
- 若 promotion 需要额外证明，优先把 `smoke/topn_slice/regression` 用 `--evidence-ref` / `--evidence` / `--require-evidence` 显式写进 plan payload
- 若默认自动发现已选中合适产物，可直接复用；若要固定证据来源，再显式补 `--evidence-ref`
- 若默认自动发现提示同类候选过多，优先显式补 `--evidence-ref`，不要依赖隐式选择

## 6. 已知边界

- 当前 `compare-runs` 依赖 run pack 已存在且最少包含 `summary.json` 与 `metrics.json`
- 当前 `preferred_run_id` 只基于首批有限指标，不等于生产晋级许可
- 当前 `promote` 只允许自动写入 `strategy_library/validated/`，且要求显式 approval flag
- 当前 `promote` 的默认自动发现只在单一匹配时自动采用，不保证已经理解业务上最优证据组合；出现多候选时仍需显式 disambiguate
- 从 `generated` 晋级到 `validated`，仍必须遵守：
  - `docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`

## 7. 下一步

本契约后续优先补：

1. `compare-runs` 的更细指标与更强 comparability 规则
2. `promote` 的自动发现优先级、筛选策略与证据消费约定
3. CLI/runtime 更细的 runtime-level 错误语义
4. `docs/agent/MCP_CONTRACT.md` 与 CLI 契约的映射约束
5. `integrations/agent_runtime/mcp_server.py` 的更完整 tool surface
