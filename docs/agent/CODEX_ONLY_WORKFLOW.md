# Codex-Only Strategy Workflow

Status: canonical

Effective date: 2026-07-14

本文件是仓库内策略生成、回测、迭代和研究治理的唯一主动 agent 合同。

## 1. 唯一主动 Agent

- Codex 是唯一可以读取研究上下文、修改候选策略、解释结果并决定下一轮动作的主动 agent。
- `tools/codex_strategy.py` 是 Codex 发起单候选回测和验真的主入口。
- `tools/codex_campaign.py` 是 Codex 管理候选预算、冻结 shortlist 和查询研究状态的主入口。
- `tools/agent_strategy_backtest.py`、`tools/validate_strategy.py` 是上述入口调用的底层 worker，不是新的主动 agent。
- `integrations/agent_runtime/`、`integrations/openclaw/` 和 MCP surface 只保留 deprecated compatibility；不得作为新工作流、决策权或状态真相来源。

Codex 可以提出晋级建议，但写入 `strategy_library/validated/` 或
`strategy_library/builtin/` 仍须遵守仓库现有人工审批边界。

## 2. 主入口

查看 campaign 命令：

```powershell
python tools/codex_campaign.py --help
```

单候选 discovery 回测：

```powershell
python tools/codex_strategy.py backtest `
  --module strategy_library.generated.codex_demo_alpha `
  --start-time 20240102 `
  --end-time 20251231 `
  --n-jobs auto `
  --override portfolio.engine=legacy `
  --worker-timeout 3600
```

运行结构化验真：

```powershell
python tools/codex_strategy.py validate `
  --module strategy_library.generated.codex_demo_alpha `
  --protocol docs/validation/strategy_validation_protocol_template.json `
  --worker-timeout 3600
```

`codex_strategy.py` 面向可信本地 Codex：它在独立 `python -I` 进程中执行底层 runner，
保留超时、输出目录和 Git 身份绑定，但不删除本地凭据、不禁止网络/子进程，也不覆盖
Joblib 或数值库线程。`--n-jobs auto` 由底层 runner 解析为全部可用 CPU 核心，现有
loky/threading/panel 路径负责并行与回退。超时返回 `124`；其他返回码和结构化产物由
Codex 读取和解释。

该入口不是不可信代码沙箱，只适用于当前本地可信环境。未来对外服务化时必须另行设计
覆盖完整并行进程树的 OS/容器隔离，不得通过强制串行牺牲策略生产效率。

## 3. 引擎与可比性合同

`legacy` 和 `broker` 是两套独立且受支持的 V1 组合引擎：

- `legacy` 使用历史向量化/收益率口径。
- `broker` 使用现金、订单、成交和持仓账本口径。
- 两者的成交、资金利用率、交易数、收益和回撤不要求一致；差异本身不表示任一引擎错误。

任何候选排序、A/B 对比或晋级结论都必须绑定：

1. 相同 `portfolio.engine`。
2. 相同 validation protocol 内容及其 hash。
3. 相同策略以外的 resolved config、数据身份和时间窗口。

只要 engine 或 protocol 不同，结果就只能作为并列观察，不能计算可替代的优劣结论。
默认协议中的 `broker_replay_full` 是可选跨引擎观察项，不要求与 `base_full` 数值一致，
也不应被解释为 legacy/broker parity gate。

每个 campaign 在开始前选择并固定 canonical engine。需要观察另一个引擎时，单独记录为
cross-engine replay，不得把该结果混入同引擎 shortlist 排名。

## 4. Discovery Campaign

先预注册本轮最多会查看多少个候选，并绑定尚未向 Codex 开放的 sealed protocol SHA-256。
该 hash 应由 holdout 保管者在 discovery 前提供；候选预算之后用于多重检验修正：
在 shortlist 冻结前，sealed protocol 原文不得放在 Codex 可读工作区；下面的
`protocol-hash` 命令由 holdout 保管者在独立上下文执行，研究 campaign 只接收 64 位 hash。

```powershell
$sealedProtocolSha = (python tools/codex_campaign.py protocol-hash --protocol path\to\sealed_protocol.json | ConvertFrom-Json).protocol_sha256
python tools/codex_campaign.py init `
  --campaign-id momentum_20260714 `
  --max-candidates 20 `
  --sealed-protocol-sha256 $sealedProtocolSha `
  --familywise-alpha 0.05
```

对每个候选使用稳定、唯一的 `candidate_id`，并显式绑定 campaign：

```powershell
python tools/codex_strategy.py backtest `
  --module strategy_library.generated.codex_momentum_001 `
  --start-time 20240102 `
  --end-time 20251231 `
  --n-jobs auto `
  --campaign-id momentum_20260714 `
  --candidate-id c001 `
  --override portfolio.engine=legacy `
  --min-return 0.0 `
  --max-drawdown 0.25
```

约束：

- candidate 首次登记时绑定源码 SHA-256；同一 `candidate_id` 不得指向另一份源码。
- sealed protocol hash 在首个候选之前已固定；freeze 后打开的协议必须与该 hash 完全一致。
- `protocol-hash` 输出的是解析、规范化后的协议语义 hash，不是文件原始字节的 `Get-FileHash`。
- campaign 达到 `max_candidates` 后不得继续引入新候选。
- discovery 可以反复使用公开窗口、默认 diagnostic halves、压力测试和多起点诊断。
- 被反复查看、用于调参或用于选择候选的窗口都是 reusable diagnostics，不是 sealed OOS 证据。
- 每轮结果必须保留 campaign、candidate、源码 hash、engine、protocol/config/data identity 和 run reference。

查询状态：

```powershell
python tools/codex_campaign.py status --campaign-id momentum_20260714
```

## 5. 冻结 Shortlist

完成 discovery 后，先选定 shortlist，再冻结：

```powershell
python tools/codex_campaign.py freeze `
  --campaign-id momentum_20260714 `
  --candidate-id c001 `
  --candidate-id c007
```

冻结后：

- 不再接受新候选。
- shortlist 中每个候选的源码 hash 固定；修改源码会使 sealed holdout claim 失败。
- sealed protocol 必须在冻结前保持未使用，且不得依据其结果继续修改候选。

## 6. 一次 Sealed Holdout

默认 `strategy_validation_protocol_template.json` 的角色是 `diagnostic`。它的
`diagnostic_first_half` 和 `diagnostic_second_half` 是可重复诊断窗口，不能改名或口头称为 OOS。

真正的 sealed holdout 使用单独、事先未查看的协议文件，并声明：

```json
{
  "research_governance": {
    "role": "sealed_holdout"
  },
  "defaults": {
    "overrides": {
      "portfolio.engine": "legacy"
    }
  },
  "cases": [
    {
      "name": "sealed_holdout",
      "description": "One-time sealed confirmation window.",
      "start_time": "<sealed-start>",
      "end_time": "<sealed-end>",
      "gate_required": true,
      "overrides": {}
    }
  ]
}
```

执行时必须同时给出冻结 campaign 和 candidate：

```powershell
python tools/codex_strategy.py validate `
  --module strategy_library.generated.codex_momentum_001 `
  --protocol <sealed-protocol.json> `
  --campaign-id momentum_20260714 `
  --candidate-id c001 `
  --worker-timeout 3600
```

系统会记录 protocol SHA-256，并对每个冻结候选只允许一次 sealed holdout claim。无论结果通过、
失败或运行错误，都不得通过重复打开同一 holdout 来继续调参；需要新研究时应开启新 campaign，
重新预注册候选预算和新的 sealed 数据。

## 7. Bonferroni 门槛

sealed holdout 的 family-wise error rate 使用预注册候选预算做 Bonferroni 修正：

```text
corrected_alpha = familywise_alpha / max_candidates
```

例如 `familywise_alpha=0.05`、`max_candidates=20` 时，门槛为 `0.0025`，不是按最终
shortlist 数量重新放宽。验真服务对 required case 的单侧正均值 `p_value` 取最差值，并要求其
不高于该门槛。这个统计 gate 是最低确认要求，不替代经济显著性、回撤、成交数、容量和机制审查。

## 8. 结果阅读与停止规则

Codex 至少读取：

1. `summary.json`、`metrics.json`、`objective.json`。
2. validation 的 `validation_report.json` 和 `validation_report.md`。
3. run metadata 中的源码、protocol、config、data identity 和 engine。
4. 日志、TopN slice、成交与持仓产物。
5. campaign status 中的候选、shortlist、attempt 和 holdout 状态。

晋级证据必须来自干净 Git 工作树；报告只有 commit 但 `dirty=true` 时会阻断
promotion，避免未提交的引擎或协议变更没有进入身份链。
数据也必须有已验证的实际内容/快照 hash；只有数据源名或路径、未验证的 MySQL 当前视图和缺失
manifest 的数据只能用于 diagnostic，不能作为 promotion-grade 证据。

出现以下任一情况应停止自动迭代并报告：

- 候选预算耗尽。
- shortlist 已冻结但候选源码需要改变。
- sealed holdout 已 claim 或已完成。
- 比较对象的 engine、protocol 或 data identity 不一致。
- worker 安全检查、数据身份检查或 required validation case 失败。
- 晋级需要人工审批。

## 9. Deprecated Compatibility

下列入口只用于读取旧产物、迁移旧脚本或定向兼容测试：

- `integrations/agent_runtime/`
- `integrations/openclaw/`
- `python -m integrations.agent_runtime.cli ...`
- `python -m integrations.agent_runtime.mcp_server ...`
- `docs/agent/CLI_CONTRACT.md`
- `docs/agent/MCP_CONTRACT.md`

不得为这些 surface 新增主动决策、候选记忆、晋级权威或另一套研究工作流。新文档、新自动化和
日常操作只引用 `tools/codex_strategy.py`、`tools/codex_campaign.py` 与本文件。

## 10. 已知数据限制

当前缺少完整的历史上市/退市、历史名称/ST 和板块归属时点数据，因此幸存者偏差仍是未解决的数据债务。
campaign、sealed holdout、Bonferroni 和源码/数据 hash 不会消除该偏差。在点时证券主数据补齐前，
验真结论必须保留这一限定，不得宣称已解决历史股票池偏差。
