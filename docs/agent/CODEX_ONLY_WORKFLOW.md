# Codex-Only Strategy Workflow

Status: canonical

Effective date: 2026-07-27

本文件记录 Codex 策略生产边界以及用户显式要求时使用的正式研究治理。普通策略生产的短操作合同
位于 `.agents/skills/strategy-research/SKILL.md`；campaign、promotion 和 sealed validation 不进入
默认迭代上下文。

## 1. 唯一主动 Agent

- Codex 是唯一读取目标、修改策略、解释结果并决定下一轮代码的主动 agent。
- `tools/codex_strategy.py backtest` 是默认策略生产命令；底层 worker 只执行确定性检查和回测。
- `tools/codex_campaign.py`、`validate`、promotion 和 sealed holdout 只在用户显式要求正式验证时使用。
- 旧 Agent/OpenClaw/MCP compatibility surface 已删除；不得恢复第二套决策入口。

## 2. 默认单策略生产

本流程只生产确定性规则策略，不训练或运行机器学习预测器、分类器、拟合评分器或标签训练的
fit/predict 流程。预训练、在线拟合、嵌入学习得到的树/权重都不能计为规则策略；只写
`strategy_type="rule"` 也不改变实现性质。允许描述性统计与人工回测反馈下的显式规则迭代。

每个任务维护一个 `strategy_library/generated/<name>.py`。首次创建后，日期、数据、股票池、engine、
费用、组合设置、指标定义、阈值和回测命令在整个循环中保持不变。

新策略默认以 `strategies/templates/iterative_template.py` 为接口参考；新旧模板实验使用用户指定的
比较模板。Codex 可以自由重写整个模块。先读 `strategies/templates/FRAMEWORK_CAPABILITIES.md`
的完整能力地图和模板数据合同；选定能力后按需查看 `strategies/templates/CAPABILITY_WIRING.md`、recipes 或源码。
scaffold、capability 查询和带公式可运行 examples 不是普通策略的前置步骤，无需预读完整 showcase。

本地与 Web 均按假设和实际输入选择指标、横截面处理、市场状态与择时；不预设指标族、排名方向、变换
或过滤组合。能力目录顺序与骨架默认值不表达偏好，市场状态不必转成统一买入开关。在现有说明中简述
选择及一个适用替代方案，无可用替代时说明限制；不增加必做实验、候选池或达标门槛。

自定义横截面在 `feature_scope="cross_section"` 的 feature hook 中生成自有对齐列，不限于六种内置
变换，也不要求额外 market specs/passthrough。完整入口、资格掩码、因果性和资源边界见
`strategies/templates/CAPABILITY_WIRING.md`“自定义横截面计算”，Web 使用同一口径；不默认启用或推荐指标。

### 生产参数圆整规则

策略生产中的可调参数必须使用与业务量纲匹配的圆整值，不得把训练搜索产生的高精度小数直接
作为生产阈值。收益率和比例按百分比百分点或业务定义的固定步长圆整（例如 `0.04` 表示 4%、
`0.085` 表示 8.5%、`0.10` 表示 10%）；归一化指标通常不超过两位业务小数；比率可使用一位
小数（例如 `1.4`）；交易日、持有天数、数量和金额等原生整数单位使用整数；权重和评分系数
通常不超过两位小数。这里的圆整必须在
信号比较实际执行前完成，不是只改变展示格式，也不是把百分比小数强制转换成 `0/1`。

所有可调阈值、窗口、持有期、权重和运行时参数都必须在 `STRATEGY_META` 的参数合同或策略
源码的参数清单中使用圆整值；若因数据单位或数值稳定性必须保留更高精度，必须记录例外原因。
晋级前应使用圆整后的源码重新运行固定的训练、样本外、成本和稳健性验证，并把圆整映射和
结果写入验证证据。仅在显示层四舍五入、而运行仍使用高精度值，不满足本规则。

每轮只运行一次相同的目标命令：

```powershell
python tools/codex_strategy.py backtest `
  --module strategy_library.generated.<name> `
  --start-time <yyyymmdd> `
  --end-time <yyyymmdd> `
  [固定参数]
```

backtest 已执行路径、安全、compile、draft AST 诊断、import、loader、配置和真实框架回测。独立
draft `check` 只用于定向排错，不是每轮前置条件。

Codex 先读取本轮明确输出目录中的 `summary.json`，其余静态详情、阶段、净值、TopN、交易、持仓和
日志按需读取：

1. compile、import、loader、runtime、因果性、schema、信号归属或行情不变量失败：本轮无效，修复
   同一个文件，绩效不能作为达标证据。
2. 回测有效但任一用户指标未达标：继续自由修改同一个文件并运行相同命令。
3. 回测有效且所有用户指标达标：立即停止，保留当前源码和最终结果。

draft AST error 可能不阻断 CLI。未来数据、保留信号列、schema 或键、行序、OHLCV 不变量 error
仍会使本轮无效，即使绩效数字已经达标。

普通循环不创建 candidate id、候选池、campaign、shortlist、源码 hash 记录、强制迭代笔记或自动
回滚，也不要求策略机制解释、一次只改一个因素或样本外声明。框架继续负责标准信号、T+1、可交易性、
TopN、现金、持仓、费用、组合风控和 NAV。

## 3. 显式正式验证

只有用户明确要求正式验证、晋级或 sealed holdout 时，才继续阅读本文件后续治理章节，并使用
`codex_strategy.py validate`、promotion profile 或 `codex_campaign.py`。写入
`strategy_library/validated/` 或 `strategy_library/builtin/` 仍遵守现有人工审批边界。

`codex_strategy.py` 面向可信本地 Codex：它在独立 `python -I` 进程中运行底层 worker，保留超时和
输出隔离。它不是不可信代码沙箱。

## 4. 引擎与可比性合同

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

每个 campaign 在开始前由研究协议选择 canonical engine。需要观察另一个引擎时，单独记录为
cross-engine replay，不得把该结果混入同引擎 shortlist 排名。当前 campaign 数据库不会强制
比较 discovery 轮次的 engine/config/data/time/task；在联合候选身份门禁落地前，这仍是调用方和
实验 harness 必须执行并复核的流程约束。

## 5. Discovery Campaign

> 当前实现边界：campaign 数据库强制保存 `max_candidates`、`familywise_alpha`、sealed protocol
> 语义 hash、candidate id 与入口策略文件 SHA-256，并提供 shortlist 和一次性 holdout claim。
> 它尚未绑定入口文件的传递依赖、Git tree、resolved config、评价窗口、数据 manifest、股票池、engine、任务
> 和目标。因而当前 campaign 只能作为受限审计状态机；在联合候选身份和经校准的时间序列检验
> 落地前，不得把其结果称为正式确认或完整 family-wise error control。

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
  --campaign-id momentum_20260714 `
  --candidate-id c001 `
  --override portfolio.engine=legacy `
  --min-return 0.0 `
  --max-drawdown 0.25
```

约束：

- candidate 首次登记时绑定入口策略文件 SHA-256；同一 `candidate_id` 不得指向另一份入口文件内容。
  该哈希当前不覆盖 import 依赖，不能称为完整可执行策略身份。
- campaign SQLite 无论由 CLI 还是 protocol 指定，都必须位于仓库
  `output/codex_campaigns/`；protocol 不能扩大 worker 的写目录。
- sealed protocol hash 在首个候选之前已固定；freeze 后打开的协议必须与该 hash 完全一致。
- `protocol-hash` 输出的是解析、规范化后的协议语义 hash，不是文件原始字节的 `Get-FileHash`。
- campaign 达到入口源码候选的 `max_candidates` 后不得继续引入新候选；配置或依赖变化尚不能被该
  计数识别，因此当前预算不等于完整研究假设预算。
- discovery 可以反复使用公开窗口、默认 diagnostic halves、压力测试和多起点诊断。
- 被反复查看、用于调参或用于选择候选的窗口都是 reusable diagnostics，不是 sealed OOS 证据。
- 每轮 runtime 结果必须保留 campaign、candidate、入口源码 hash、engine、protocol/config/data
  identity 和 run reference。当前 campaign attempt 行只保存精简 payload，不会跨轮校验全部这些字段；
  正式实验记录器必须另行归档和比较。

查询状态：

```powershell
python tools/codex_campaign.py status --campaign-id momentum_20260714
```

## 6. Promotion 准备

只有准备把候选推进正式验证时，才启用严格 authoring、研究合同和治理检查：

```powershell
python tools/codex_strategy.py check `
  --module strategy_library.generated.codex_momentum_001 `
  --profile promotion

python tools/codex_strategy.py backtest `
  --module strategy_library.generated.codex_momentum_001 `
  --start-time 20240102 `
  --end-time 20251231 `
  --promotion

python tools/codex_strategy.py validate `
  --module strategy_library.generated.codex_momentum_001 `
  --protocol <formal-diagnostic-protocol.json> `
  --promotion
```

promotion 前必须使研究合同与候选源码、数据依赖、股票池假设和验证计划一致。promotion 静态检查、
运行期合同或 required validation case 失败都会阻断晋级，但已经落盘的诊断产物仍可用于修复。
`summary.promotion_ready=true` 只是进入人工晋级复核的必要结果之一，不会自动写入 `validated` 或
`builtin`。

## 7. 冻结 Shortlist

完成 discovery 后，先选定 shortlist，再冻结：

```powershell
python tools/codex_campaign.py freeze `
  --campaign-id momentum_20260714 `
  --candidate-id c001 `
  --candidate-id c007
```

冻结后：

- 不再接受新候选。
- shortlist 中每个候选的入口策略文件 hash 固定；修改该文件会使 sealed holdout claim 失败。修改其
  import 依赖当前不会被 claim 检出，这是正式研究前必须关闭的缺口。
- sealed protocol 必须在冻结前保持未使用，且不得依据其结果继续修改候选。

## 8. 一次 Sealed Holdout

默认 `strategy_validation_protocol_template.json` 的角色是 `diagnostic`。它的
`diagnostic_first_half` 和 `diagnostic_second_half` 是可重复诊断窗口，不能改名或口头称为 OOS。

一次性 sealed holdout claim 使用单独、事先未查看的协议文件，并声明：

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
  --promotion `
  --worker-timeout 3600
```

`research_governance.role=sealed_holdout` 会强制 promotion profile，即使调用方漏写 `--promotion`
也不能降级为 draft。`--promotion` 反过来不会把默认 diagnostic protocol 变成 sealed。系统会记录
protocol SHA-256，并对每个冻结候选只允许一次 sealed holdout claim；调用方还必须核对报告中的
`holdout_claimed=true`。无论结果通过、
失败或运行错误，都不得通过重复打开同一 holdout 来继续调参；需要新研究时应开启新 campaign，
重新预注册候选预算和新的 sealed 数据。

## 9. Bonferroni 门槛

sealed holdout 的 family-wise error rate 使用预注册候选预算做 Bonferroni 修正：

```text
corrected_alpha = familywise_alpha / max_candidates
```

例如 `familywise_alpha=0.05`、`max_candidates=20` 时，门槛为 `0.0025`，不是按最终
shortlist 数量重新放宽。验真服务当前对 required case 的单侧正均值 `p_value` 取最差值，并要求其
不高于该门槛；该 p-value 使用日收益样本标准差和正态近似，未处理序列相关和波动聚集。Bonferroni
只有在单项 p-value 有效且分母覆盖全部研究假设时才控制 family-wise error，所以当前 gate 只可作
实现原型，不能作为正式确认。论文级使用必须先绑定联合候选身份，并改用预注册且经校准的
HAC/Newey-West 或 block bootstrap 方法。

## 10. 结果阅读与停止规则

Codex 至少读取：

1. `summary.json`、`metrics.json`、`objective.json`。
2. validation 的 `validation_report.json` 和 `validation_report.md`。
3. run metadata 中的源码、protocol、config、data identity 和 engine。
4. 日志、TopN slice、成交与持仓产物。
5. campaign status 中的候选、shortlist、attempt 和 holdout 状态。

晋级证据必须来自干净 Git 工作树；接受层必须把 `dirty=true` 作为阻断项，不能只依赖
`validate --promotion` 的返回码，因为单次 validation 报告可能把 Git dirty 记录为 warning。
数据也必须有已验证的实际内容/快照 hash；只有数据源名或路径、未验证的 MySQL 当前视图和缺失
manifest 的数据只能用于 diagnostic，不能作为 promotion-grade 证据。

出现以下任一情况应停止自动迭代并报告：

- 候选预算耗尽。
- shortlist 已冻结但候选源码需要改变。
- sealed holdout 已 claim 或已完成。
- 比较对象的 engine、protocol 或 data identity 不一致。
- worker 安全检查、数据身份检查或 required validation case 失败。
- 晋级需要人工审批。

## 11. Single Research Surface

旧 Agent/OpenClaw/MCP compatibility surface 已物理删除。新文档、新自动化和日常操作只引用
`.agents/skills/strategy-research/SKILL.md`、`tools/codex_strategy.py`、`tools/codex_campaign.py`
与本文件；不得恢复旧命令、旧协议或兼容 wrapper。

## 12. 已知数据限制

当前缺少完整的历史上市/退市、历史名称/ST 和板块归属时点数据，因此幸存者偏差仍是未解决的数据债务。
campaign、sealed holdout、Bonferroni 和源码/数据 hash 不会消除该偏差。在点时证券主数据补齐前，
验真结论必须保留这一限定，不得宣称已解决历史股票池偏差。


横截面框架计算统一使用 `cross_section_specs`：`rank` 按需输出名次、百分位及有效样本数，
聚合、标准化和 OLS/WLS 中性化使用同一份样本合同，并编译为现有 FeatureGraph 日期节点。
`CrossSectionSampleSpec` 与 `cross_section_sample_mask` 公开给自定义公式复用；所有参数与默认口径
见 `strategies/templates/CAPABILITY_WIRING.md`。旧声明入口已删除，存量策略显式迁移原数学参数。
可选 `--panel-debug-stock <代码>` 在完整 panel 计算后导出指定股票特征与信号，Web 提供相同查看入口；
计算股票池和绩效目标保持固定。不会增加必做实验、候选池或改变首次有效达标即停。
