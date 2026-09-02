# JSHS 独立第三方复现协议

> 本协议绑定不可变的已评价 release（`softwarex-v1.0.0`）。其中的论文实验、D4 和 panel-native benchmark
> 命令属于历史 release；这些 runner 及其专用测试已于 2026-09-01 从当前 checkout 退役。以下命令不表示
> 当前源码仍能重新生成已归档报告。

## 目的与主张边界

本协议面向未参与本文所述 JSHS 工作流的第三方。它将需要不同证据支持的四个问题明确分开：

1. 已发布工件是否完整、不可变且内部一致？
2. 在不取得受许可行情 panel 文件的条件下，能否检查其本地行情软件与保留证据？
3. 能否使用合成输入复现建模契约基准？
4. 获得授权的第三方能否在已识别的市场 panel 上重放冻结策略？

通过这些阶段，只能复现发布的评价器和证据检查；不能再生原始 Codex 的自适应决策，不能使六个活动任务成为相互独立的实验，也不能把已知的 2024—2025 年结果重新包装为新的封存验证。

## 发布前提

不得从已退役或不完整的包开始。应取得下列信息共同识别的已评价 V1 研究快照：

- 稿件元数据 C2 记录的公开仓库；
- 论文引用的不可变 release 标签；
- 该标签对应的归档 DOI；
- release 根目录的 `snapshot_manifest.json`；以及
- 记载已确认作者、题名、release 版本和 DOI 的 `CITATION.cff`。

本研究使用 GitHub 标签 `softwarex-v1.0.0`、release 页面 `https://github.com/zhukunren/jshs-softwarex-snapshot/releases/tag/softwarex-v1.0.0`，以及 Zenodo DOI `https://doi.org/10.5281/zenodo.21979118`。复现报告应记录仓库 URL、标签、DOI、解析后的 commit、获取日期、操作系统、Python 版本和依赖版本。移动分支或未打标签的归档都不是独立复现的有效输入。

## 阶段 1：不执行项目代码的 release 身份核验

从全新 checkout 或 DOI 归档开始，确认 checkout 干净，且标签解析到预期 commit。安装依赖前，审阅 `LICENSE`、`THIRD_PARTY_NOTICES.md`、`snapshot_manifest.json` 和受许可数据声明。

manifest 必须将该工件声明为本文实际评价的 V1 运行时与论文证据，而非某个包的子集；它还必须声明不再分发行情供应商的市场 panel。在初始 manifest 审计通过前，不得向此 checkout 添加数据或在其中运行工具。

## 阶段 2：禁用缓存的本地行情验证

在隔离环境中安装 release 声明的依赖，并从研究快照根目录运行：

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
python -B tools/paper_experiments/audit_research_snapshot.py
python -B -m pytest tests/test_paper_experiments.py -q -p no:cacheprovider
python -B tests/test_offline_smoke.py
python -B tools/paper_experiments/audit_research_snapshot.py
```

第二次 manifest 审计不可省略：它用于确认测试没有留下字节码、pytest 缓存、被修改的证据或未列入 manifest 的文件。由 2026-08-24 运行时修订构建的快照已包含本地价格、股票列表和交易日历 fixture；其中的 `.github/workflows/research-snapshot-offline.yml` 在 GitHub Actions 上执行相同的无缓存测试和审计边界，不缓存依赖或测试结果，也不使用行情 secret。更早的不可变归档仍以归档内部的 `REPRODUCING.md` 为准。

此处的本地行情 smoke 不需要 token、行情账户或外部市场数据文件；依赖安装完成后不调用在线行情。预期结果为：

- 两次快照审计均报告 `ok` 且无失败；
- 全部聚焦论文实验测试通过；
- 在没有 token、行情账户和外部行情文件时，本地行情 smoke 完成；以及
- checkout 与 `snapshot_manifest.json` 逐字节一致。

## 阶段 3：重新审计保留的工作流证据

当输出写在快照之外时，纵向轨迹审计是只读的：

```powershell
python -B -m tools.paper_experiments.workflow_trace_audit `
  --protocol reproduction/protocol_workflow_trace_audit.json `
  --output ../jshs_workflow_trace_reproduction.json
```

预期的纵向结果为：22 个唯一候选源码、21 次源码迁移；状态计数为 21 个 `Unmet`、1 个 `Passed`、0 个 `Invalid`；首次通过发生在候选 22；保留重放证据中的规范化最终评价摘要为 `8d170abce8fae6cde833d2217e0bcf16b18d965d5c96dc79638c123e79716981`。

六任务命令会以新的审计时间戳重写 `report.json` 和 `audit.json`，因此只能对不可变快照之外的新副本运行：

```powershell
Copy-Item -Recurse `
  evidence/prospective_multitask_workflow `
  ../jshs_campaign_audit_copy
python -B -m tools.paper_experiments.prospective_multitask_workflow `
  --evidence-root ../jshs_campaign_audit_copy `
  audit
```

预期的活动结果为：六个任务中有 28 个连续、经评价器确认有效的开发候选；首次通过候选依次为 9、3、4、4、3、5；六个终态源码哈希均与对应封存源码副本一致；六条封存记录均为 `Unmet`；且审计失败数为零。

这些检查只会重新分类保留的证据，不调用 Codex，也不重新生成候选决策。

## 阶段 4：复现合成契约基准

所有新结果都必须写到不可变快照之外：

```powershell
python -B tools/run_paper_experiments.py contracts `
  --protocol tools/paper_experiments/protocol_contract_benchmark_20260812.json `
  --output-dir ../jshs_contract_reproduction
```

冻结的 162 个样本应得到如下结果：

| 评价器 | 检出的故障 | 接受的干净控制 | 灵敏度（Wilson 95% 区间） | 特异度（Wilson 95% 区间） |
| --- | ---: | ---: | ---: | ---: |
| 通用 Python 编译加一次成功执行（适用时） | 0/108 | 54/54 | 0.000（0.000—0.034） | 1.000（0.934—1.000） |
| 已声明的 JSHS 领域契约 | 108/108 | 54/54 | 1.000（0.966—1.000） | 1.000（0.934—1.000） |

通用比较器被有意限定为很窄的基线；它不是完整回测器、智能体反馈分支或开发者生产率基线。样本数、完成状态、标签或任一预期单元格不一致时，在解释前均应判为复现失败。

## 阶段 5：有授权的真实数据重放

对没有合法数据访问权的审稿人，本阶段是可选的。应在完成阶段 1—4 后创建的可写副本中执行，因为加入 panel 会有意改变 release 边界。

1. 通过 `data/panel_cache/stock_daily.manifest.json` 记录的数据源和授权步骤取得日频 panel。
2. 将其置于可写副本的 `data/panel_cache/stock_daily.parquet`。
3. 计算 SHA-256，且必须精确等于 `204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e`。
4. 在评价前确认 manifest schema、日期范围、行数、证券数、必需列和重复键检查结果。
5. 将冻结重放写入快照副本之外的新目录：

```powershell
python -B -m tools.paper_experiments.final_strategy_replay `
  --protocol reproduction/protocol_codex_system_validation_v2.json `
  --output-dir ../jshs_final_strategy_reproduction
```

预期为 3 次完成的重放均获得相同的规范化摘要 `8d170abce8fae6cde833d2217e0bcf16b18d965d5c96dc79638c123e79716981`。主机相关的墙钟时间和峰值 RSS 只作描述性报告，不是金融身份一致性的通过条件。

六个公开的 2024—2025 年结果已知。重新运行它们只能检验实现可重复性，必须标为发表后的重放，而不是新的封存验证。

## 使用新目标、panel 或代码智能体时

新研究必须保持软件/证据边界明确：

1. 在编写前记录 release 标签、智能体/提供方身份、可披露的提示词或操作说明、panel 身份、schema 映射、股票池构建、成交规则、成本、严格目标算子和验证设计。
2. 仅在需要时使用 `capabilities` 和 `fields`，使用 `scaffold` 创建规则族模块，并用 `backtest` 修订同一个模块。
3. 保留每一份源码、源码哈希、结构化摘要、状态、命令和决策理由。`Invalid` 是实现证据，不是金融观测值。
4. 在已声明的首次有效联合通过时停止开发，或在另行声明的取消/基础设施条件下停止。
5. 只有在明确的、未用于候选反馈的 promotion 或验证协议下才调用 `validate`。
6. 报告偏离和全部阴性验证结果。除非智能体、任务、预算、反馈、数据和测量规则构成有效的比较设计，否则不得与本文比较完成时间、候选数或成功情况。

## 第三方复现报告清单

第三方报告应至少包含：

- release URL、标签、DOI、commit 和 manifest SHA-256；
- 环境与依赖清单；
- 复现方是否独立于原始工作流；
- 每个已完成阶段的命令和退出码；
- 测试数量及失败数（如有）；
- 轨迹、活动、契约和重放的摘要或汇总结果；
- 数据授权路径和 panel 哈希，且不得再分发受限数据；
- 全部偏离、替代依赖和未解决的不一致；以及
- 分别针对工件完整性、本地行情执行、保留证据审计、合成契约行为和有授权真实数据重放的范围化结论。

独立复现只有在独立第三方发布此类报告后才能成立。原项目在同一主机上的重放不满足该条件。
