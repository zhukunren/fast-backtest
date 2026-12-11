# ESWA 可执行实验层

Status: active implementation for the V4 experimental blueprint.

本层把 V4 的研究承诺落到可审计的协议和产物中，同时复用当前 V1 回测主链。它不生成论文结果，也不把 deterministic DSL operator 当作真实 LLM 证据。

## 入口

协议、DSL、目标函数、搜索 operator 和轨迹 writer 位于：

- `research/eswa_experiments/`
- `tools/eswa_experiment_runner.py`
- `tools/eswa_protocol_audit.py`
- `tools/eswa_freeze.py`

先检查 pilot 协议和规模：

```powershell
python tools/eswa_protocol_audit.py `
  --protocol research/papers/paper_submission/eswa_experiment_protocol_pilot.json

python tools/eswa_experiment_runner.py `
  --protocol research/papers/paper_submission/eswa_experiment_protocol_pilot.json `
  --output-dir output/tools/eswa_pilot_plan `
  --plan-only
```

pilot 的真实执行可以限制 objective 数量：

```powershell
python tools/eswa_experiment_runner.py `
  --protocol research/papers/paper_submission/eswa_experiment_protocol_pilot.json `
  --output-dir output/tools/eswa_pilot_run `
  --objective-limit 1
```

该 pilot 使用固定的 `growth_1952` 股票代码文件，`pit_required=false`，只能验证候选生成、回测调用、预算记账和日志恢复，不能作为正式 OOS 或 survivorship-unbiased 结果。

## 正式协议要求

`role=formal` 时，loader 和 audit 会 fail closed：

- budgets 必须严格为 `1/3/5/10/20`；
- 至少 30 个显式 objectives；
- 每个 objective/condition 至少 3 个 replicates；
- conditions 必须包含 `one_shot`、`iterative` 和 `random`；
- IS、Validation、OOS 必须是互不重叠的明确日期窗口；
- panel、manifest、universe code list 和所有 hash 必须存在且匹配；
- 必须提供 `data.pit_snapshot.root`、`snapshot_id`、`version` 和 canonical manifest hash；
- engine、成本模型、primary endpoints、multiple-comparison method 和 prompt hash 必须显式填写；
- API date、max output tokens 和 retry policy 必须显式填写；formal 的 one-shot/iterative condition 必须使用 `external_llm` command；
- formal protocol 不允许 `TODO`、`TBD` 或 `__REQUIRED__` 等占位符。

PIT snapshot 的目录结构和 bitemporal schema 仍由 `core.frames.pit_identity`、`data.pit_snapshot` 和 `tools/data_quality_audit.py --target pit-dataset` 负责。没有真实 PIT snapshot 时，正式协议不会被标记为 ready。

对应的 protocol 结构为：

```json
{
  "data": {
    "pit_required": true,
    "pit_snapshot": {
      "root": "../../data/pit_snapshots",
      "snapshot_id": "a_share_pit_2026_08",
      "version": "v1",
      "manifest_sha256": "<canonical-manifest-sha256>"
    }
  }
}
```

## 预算和产物

第一层预算单位固定为 `candidate_evaluations`。每个 search run 会按最大 budget 逐个生成并评估候选，并在 B1/B2/B3/B4/B5 写入同一条 search curve。Invalid candidate 和 duplicate candidate 是否消耗预算由协议中的 accounting 字段决定。

每个实验输出目录包含：

```text
resolved_protocol.json
execution_plan.json
execution_status.json
candidates/*.py
runs/<run_id>/candidate_*/summary.json
trajectory.jsonl
budget_results.jsonl
run_summaries.jsonl
```

`trajectory.jsonl` 是 append-only 记录，包含 objective、condition、replicate、iteration、strategy version、parent strategy、dataset/universe version、model/prompt metadata、metrics、modification type、execution time、token cost、status 和 seed。

实验结束后只从这些证据生成分析结果：

```powershell
python tools/eswa_result_extract.py `
  --output-dir output\tools\eswa_formal_run `
  --json-out output\tools\eswa_formal_run\publication_summary.json
```

提取器固定读取 budget curve，计算配对 McNemar、paired gap bootstrap，并按 protocol 选择 Holm、Bonferroni 或 Benjamini-Hochberg 校正。它不会读取手工填写的结果数字。

## 外部 LLM operator

仓库不保存供应商 API key，也不强制绑定某一家 SDK。将 condition 的 operator 设为 `external_llm` 并提供一个受控外部命令。命令从 stdin 接收 JSON：

```json
{
  "iteration": 1,
  "condition": "iterative",
  "feedback": {},
  "parent_strategy": null,
  "grammar": {}
}
```

命令必须输出：

```json
{
  "strategy": {
    "signal": "momentum",
    "lookback": 20,
    "entry_threshold": 0.03,
    "exit_threshold": 0.01,
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "volume_filter": false
  },
  "modification_type": "PARAMETER",
  "token_cost": 0.0,
  "api_request_id": "provider-request-id"
}
```

返回的 strategy 必须通过同一个 DSL grammar。供应商 model/version、sampling 参数和 prompt hash 由 formal protocol 绑定；失败、超时和非法 JSON 都进入 Invalid/failed 轨迹，不会静默转为金融观测。

## Freeze 和 OOS

IS/Validation 选择完成后，对候选源码执行一次 freeze：

```powershell
python tools/eswa_freeze.py freeze `
  --protocol path\to\formal_protocol.json `
  --candidate output\tools\eswa_formal\candidates\candidate.py `
  --candidate-id c001 `
  --selection-rule pre_registered_primary_gap `
  --selection-evidence output\tools\eswa_formal\budget_results.jsonl `
  --output output\tools\eswa_formal\freeze\c001.json
```

只允许使用同一份 protocol、同一份源码和同一组 data/universe identity 进行 OOS claim：

```powershell
python tools/eswa_freeze.py oos `
  --protocol path\to\formal_protocol.json `
  --freeze output\tools\eswa_formal\freeze\c001.json `
  --output-dir output\tools\eswa_formal\oos\c001
```

`oos_claim.json` 一旦存在，第二次 claim 会失败；OOS 结果不得回流到策略修改或 selection rule。

## 当前边界

当前提供的是执行合同和审计边界，不包含：

- 可公开分发的历史 PIT 股票池、ST、退市和公司行为数据；
- 真实 GPT/Claude provider adapter；
- 外部 Backtrader/VectorBT 同口径 benchmark；
- 已测量的 ESWA 论文结果。

这些内容必须在 formal protocol 运行前由研究者补齐并写入 hash。pilot 的 `ready` 只表示工程链可运行，不表示金融研究假设已经成立。
