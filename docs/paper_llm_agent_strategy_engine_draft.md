# JSHS：面向外部 LLM 编程智能体的契约验证与 Panel-Native 量化策略研究工具链

> English title: JSHS: An Agent-Ready, Contract-Validated, Panel-Native Backtesting Toolkit for Reproducible Quantitative Strategy Research
>
> 文稿状态：面向 SoftwareX 的工程论文修订稿。系统边界、软件架构、真实案例和实验协议已经按当前源码校准；正式性能、异常注入、Agent 对照、可复现性结果以及正式参考文献仍待补。
>
> 事实边界：本文中的 LLM 编程智能体位于 JSHS 仓库之外。JSHS 不内置模型调用、提示词编排或自主决策循环；它提供可由外部 Agent 或人工研究者调用的确定性 authoring、检查、回测、产物和研究治理工具。

## 摘要

LLM 编程智能体能够根据自然语言目标生成和修改量化策略代码，但语法正确并不等于研究有效。生成策略仍可能违反时间方向、信号归属、字段 schema、键与行序、OHLCV 不变量和交易执行约束。随着代码修改速度提高，回测延迟、错误诊断、候选治理和实验复现可能成为限制迭代效率的因素；这些因素是否构成实际瓶颈，需要通过端到端测量而不是预先假定。

本文介绍 JSHS，一个面向外部 LLM 编程智能体和人工研究者的量化策略研究工具链。系统通过六个稳定命令提供能力查询、字段查询、策略 scaffold、源码检查、回测和正式验证，并以机器可读产物向调用方返回执行状态、领域检查、绩效摘要和后续诊断。系统内部采用 panel-native 数组合同组织价格、特征、信号、选择和行情查询，减少逐股 DataFrame 热路径；同时将未来数据、prefix causality、信号列所有权、键与行序、OHLCV、停牌、无量、涨跌停和 next-bar 语义纳入分层验证。

对于正式研究，JSHS 进一步提供候选预算、源码 SHA-256、配置和数据身份、shortlist 冻结、一次性 sealed holdout 以及 Bonferroni 修正。该治理路径用于限制 LLM 高频尝试导致的数据窥探和多重检验风险，且与默认的快速单策略迭代明确分离。

当前源码审计和已有工程产物确认了上述软件能力。一个操作记录中由外部 Agent 完成的六轮迭代案例表明，系统能够维持固定配置、拒绝绩效达标但元数据合同无效的候选，并在修复后生成结构化摘要；后验完整门禁同时发现运行级检查尚未覆盖的跨模块私有调用，说明各检查入口仍需对齐。现有产物未自动保存模型身份，而且该案例未使用 sealed holdout、完整数据 manifest 或稳健性验证，因此不构成优质策略发现证据。一个 clean-worktree P1 单对性能探针保持金融 digest 完全一致，并观察到端到端时间和峰值内存下降，但因样本数、预热和 case 覆盖不足，不能替代正式性能结论。定稿将依据预注册的性能、异常注入、Agent 任务和可复现性实验填入定量结果。

**关键词：** LLM 编程智能体；量化回测；Panel-Native；领域契约；研究治理；可复现软件

## Code Metadata

表 1 给出投稿前必须冻结的软件元数据。当前内部工作区与已规划的公开轻量包边界不同，因此论文对应的软件发布必须单独完成，不能仅引用现有精简公开包。

| 项目 | 当前状态或投稿要求 |
| --- | --- |
| 软件名称 | JSHS |
| 论文对应版本 | 待冻结正式 release tag；当前公共包版本为 0.1.0a1 |
| 源码仓库 | 待公开论文对应的可运行软件边界 |
| 永久归档 | 待生成 Zenodo 或等价归档 DOI |
| 许可证 | MIT；投稿前重新核验论文软件及依赖许可 |
| 主要语言 | Python 3.11 及以上 |
| 主要依赖 | NumPy、pandas；完整模式按功能使用 PyArrow、Numba、数据库与 Web 依赖 |
| 操作系统 | 当前主要验证环境为 Windows；正式 artifact 至少增加一个 Linux 干净环境 |
| 外部 Agent | 评价阶段使用固定版本的 Codex；Agent 不属于 JSHS 软件包 |
| 可公开数据 | 合成 OHLCV、固定任务、错误注入样本和可再分发 benchmark |
| 不公开内容 | 凭据、供应商行情、私有策略和私有运行产物 |
| 安装与示例 | 投稿前提供干净环境的一键安装、offline smoke 和完整示例 |

## 1. Motivation and Significance

### 1.1 问题背景

量化策略研究包含想法表达、代码实现、数据处理、回测执行、异常排查和多轮修改。经济解释或常见因子直觉可以帮助形成假设，但不能替代在固定数据、交易成本、执行约束和样本外协议下的验证。因此，策略研究需要同时处理两个问题：

1. 如何降低从策略意图到可执行候选的实现成本。
2. 如何防止快速生成的大量候选放大未来数据、语义错误、数据窥探和不可复现风险。

外部 LLM 编程智能体可以读取仓库接口、生成 Python 模块、调用命令并根据结果继续修改。它可能提高候选表达和修复速度，但不会自动保证时间序列因果性、回测有效性或金融稳健性。候选数量增加也不必然提高真实样本外命中率，因为相邻候选通常高度相关，重复观察同一窗口还会增加选择偏差。

本文因此不把策略研究简化为“一次代码生成”，也不把更多回测次数直接等同于更多有效发现。JSHS 的目标是为外部 Agent 提供一个可执行、可检查、可审计的研究边界，使生成、验证、回测和正式治理能够被分别测量。

### 1.2 软件问题

传统回测框架主要关注行情加载、信号计算、组合执行和绩效统计。Agent 辅助场景还需要处理：

- 源码频繁变化以及接口不稳定；
- 编译成功但时序或交易语义无效；
- 日志难以被程序化消费；
- 同一任务在迭代中悄然改变区间、股票池或指标；
- 大量相关候选引入的数据窥探与多重尝试；
- 模型、提示词、源码、数据和环境身份缺失导致的不可复核。

当候选生成速度提高时，回测和验证可能成为瓶颈，也可能仍由模型推理和修改时间主导。本文将瓶颈位置视为实验问题，并要求把模型调用、人工介入、检查、数据加载、决策构建、组合执行和报告时间分别记录。

### 1.3 研究边界

本文评价研究软件，而不是证明某个策略能够在真实市场持续盈利。文中的术语定义如下：

- **可运行候选**：能够通过安全入口完成编译、导入和框架执行。
- **有效候选**：可运行且通过本轮启用的数据、时序、交易和产物合同。
- **目标达标候选**：有效候选在当前诊断窗口达到预先给定的数值目标。
- **正式确认候选**：冻结源码后，在事先未查看的 sealed holdout 和预注册门槛下通过验证。

“目标达标”不等于“正式确认”，历史回测也不构成投资建议。只有使用完整 point-in-time 数据、固定交易假设、候选预算和未泄漏的样本外协议，才允许讨论策略质量。

### 1.4 主要贡献

本文的贡献限定为以下软件工程能力：

1. 提供面向外部 LLM 编程智能体的稳定工具协议，将能力发现、字段查询、scaffold、检查、回测和正式验证统一为机器可调用入口。
2. 建立量化领域合同，将时间排序、未来数据、prefix causality、信号归属、键与行序、OHLCV 和不可交易状态纳入分层检查。
3. 实现 panel-native 决策路径，以数组合同承载价格、特征、信号、选择和行情查询，并通过金融 digest 约束性能优化不得改变结果。
4. 提供结构化运行产物和源码、配置、数据、协议身份，使外部 Agent 的每轮决策具有可消费的反馈基础。
5. 提供候选预算、shortlist 冻结、sealed holdout 和多重检验修正，降低高速候选搜索中的研究治理风险。

本文不声称提出新的基础模型、Agent 推理算法、交易因子或盈利保证。

### 1.5 研究问题

正式评价聚焦三个问题：

| 编号 | 研究问题 | 主要指标 |
| --- | --- | --- |
| RQ1 | Panel-native 实现能否在保持金融结果精确一致的前提下降低回测时间和峰值内存？ | canonical digest、阶段 wall time、端到端时间、峰值 RSS、置信区间 |
| RQ2 | 领域合同能否识别 LLM 生成策略中的已建模错误，同时保持可接受的误报率？ | 每类召回率、精确率、漏检率、误报率、诊断时间 |
| RQ3 | 结构化反馈能否提高外部 LLM Agent 完成固定 authoring 任务的效率和有效结果率？ | 首次有效时间、有效率、调用次数、token、费用、人工介入、重复运行差异 |

策略收益发现仅作为可选的正式治理案例，不作为 SoftwareX 软件有效性的必要结论。

## 2. Related Software and Research Context

### 2.1 回测与量化研究平台

Backtrader、Zipline、vectorbt、Qlib 等框架分别覆盖事件驱动、向量化执行、研究数据和机器学习工作流。JSHS 不以支持更多资产类别或替代这些通用框架为主要贡献，而关注外部代码 Agent 高频修改策略时的稳定 authoring 合同、领域语义门禁、机器可读反馈和候选治理。

### 2.2 LLM 代码生成与软件 Agent

现有 LLM 代码研究主要评价代码生成、仓库级问题修复和工具调用能力。量化策略模块具有额外的时序和交易语义：程序可以通过编译和普通单元测试，却仍因 look-ahead、同日成交、股票池时点或不可交易状态而产生无效结果。本文关注领域工具如何约束和评价外部 Agent，而不评价新的通用 Agent 算法。

### 2.3 回测过拟合与可复现研究

高频候选搜索使 data snooping、multiple testing 和 backtest overfitting 更突出。源码哈希和可重复执行只能证明“同一输入得到同一输出”，不能证明结果具有样本外有效性。因此，本文把确定性复现与研究有效性分开，并使用候选预算、sealed holdout 和校正后的统计门槛连接两者。

> 定稿要求：补充 LLM coding agents、主流回测框架、look-ahead 与幸存者偏差、backtest overfitting、多重检验、可复现计算和研究软件发布方面的正式参考文献。

## 3. Software Description

### 3.1 系统边界

JSHS 内部不运行 LLM，也不决定下一轮策略如何修改。外部 Agent 或人工研究者负责理解目标、编辑策略和决定是否继续；JSHS 负责确定性检查、回测、结果落盘和正式治理。

~~~text
外部边界
  用户目标
      |
      v
  LLM 编程智能体或人工研究者
      |  编辑同一策略模块
      |  调用稳定命令
      |  读取结构化反馈
      v
JSHS 确定性软件边界
  codex_strategy 命令层
      |
      +--> authoring / capability / scaffold
      +--> 静态与行为检查
      +--> panel-native 回测
      +--> summary / audit / identity / artifacts
      |
      +--> 可选 campaign / promotion / sealed holdout
~~~

该边界避免把外部 Codex 的推理能力误写为仓库内部实现，也使人类研究者能够复用同一套工具。

### 3.2 Agent-facing 命令合同

<code>tools/codex_strategy.py</code> 暴露六个 canonical 命令：

| 命令 | 功能 | 默认流程中的角色 |
| --- | --- | --- |
| <code>capabilities</code> | 查询 authoring 能力和运行时可用性 | 按需 |
| <code>fields</code> | 查询可用数据字段及语义 | 按需 |
| <code>scaffold</code> | 创建 rule、factor 或 panel 中性脚手架 | 新模块或接口探索时使用 |
| <code>check</code> | 执行 draft 或 promotion 源码检查 | 定向排错或正式晋级 |
| <code>backtest</code> | 执行受保护的单候选检查和真实框架回测 | 默认每轮入口 |
| <code>validate</code> | 按固定 protocol 执行正式验证 | 显式正式验证 |

默认单策略循环不要求每轮先调用 capabilities、fields、scaffold 或独立 check。外部 Agent 可以直接参考稳定模板、修改同一模块并运行 backtest。模板和 capability 是可选的受约束 authoring 能力，而不是仓库内部自动选择的 Agent 决策器。

### 3.3 Authoring 合同

JSHS 支持 rule、factor 和 panel 三种 authoring 形态：

- rule 适合表达单证券时间序列规则；
- factor 适合表达横截面特征、排序和 TopN 选择；
- panel 允许直接基于全市场面板和分组索引构建对齐数组。

策略只负责生成作者拥有的派生特征和原始买卖意图。框架负责标准信号、T+1 语义、可交易性、TopN、持仓、现金、费用、组合执行和净值。键、OHLCV、标准信号列以及框架内部列属于保留字段，策略不得覆盖。

### 3.4 Panel-native 数据路径

核心路径使用以下只读或不可变合同：

- <code>PricePanel</code>：规范化且封存的全市场价格面板；
- <code>PanelView</code>：面向策略的受限读取视图；
- <code>FeatureBatch</code>：与输入行严格对齐的派生特征数组；
- <code>SignalBatch</code>：与输入行严格对齐的原始信号数组；
- <code>SelectionBatch</code>：经过市场过滤和 TopN 后的选择结果；
- <code>QuoteStore</code>：复用相同索引提供交易日、证券和 next-row 行情查询。

生产路径在初始规范化后避免逐股 DataFrame split、concat 和 merge 往返。DataFrame 主要保留在输入规范化、外部数据对齐和最终结果投影边界。性能优化必须通过 canonical financial digest 验证交易、账本、持仓和净值结果精确一致。

截至 2026-08-07 的工程清单记录 49 个活动运行模块，其中 47 个使用 panel 路径，另有 1 个 single 和 1 个 fixed-rebalance 模块。该数字用于说明当前迁移规模，不代表 49 个独立盈利策略。

### 3.5 分层验证

| 层级 | 主要检查 | 失败后的语义 |
| --- | --- | --- |
| 入口与安全 | 路径范围、命令参数、超时、输出目录 | 不启动或终止本轮 |
| 编译与导入 | Python 编译、模块导入、loader 和公共接口 | 本轮不可运行 |
| 静态 authoring | 保留列、禁用结构、元数据与研究合同 | error 时本轮无效 |
| 行为检查 | 输入顺序、股票隔离、prefix causality | 失败时本轮无效 |
| 运行时数据 | schema、键唯一性、行序、OHLCV 与数组对齐 | 失败时本轮无效 |
| 交易语义 | T+1、next bar、停牌、无量、涨跌停和费用 | 过滤、告警或失败，取决于固定配置 |
| 研究审计 | 数据 manifest、源码身份、稳健性和 promotion 条件 | 限制证据等级或阻断晋级 |

验证器只能发现已经建模且被当前 profile 启用的错误。它不能证明不存在所有形式的未来数据、策略逻辑错误或金融偏差。论文的异常注入实验将分别报告静态、行为和运行时检查的覆盖范围。

<code>require_next_bar=0</code> 只允许缺行情或缺 next bar 的情况带告警继续；停牌、无量和涨跌停过滤仍然生效。该配置行为将在边界条件实验中单独验证。

### 3.6 结构化产物与状态语义

默认 backtest 至少生成或索引：

- <code>summary.json</code>；
- <code>static_check.json</code>；
- <code>execution_stages.json</code>；
- run metadata、compiled plan、research audit 和 robustness 产物；
- 按 artifact policy 生成的交易、持仓、净值、TopN 和报告文件。

结果状态被拆分为：

1. 命令是否成功完成；
2. 编译、导入和框架执行是否通过；
3. 数据与交易语义是否有效；
4. 用户目标是否达标；
5. 是否具备 promotion 或正式确认资格。

因此，绩效达到阈值但静态检查失败的候选仍然无效；目标通过但缺少数据身份或稳健性证据的候选只能进入 watch，而不能晋级。

当前默认运行记录能够保存源码哈希、配置哈希和结果身份，但尚未自动保存外部模型、提示词、token、工具调用轨迹和每轮完整源码快照。正式 Agent 实验必须通过独立实验记录器补齐这些字段，不能从现有产物中事后推断。

### 3.7 正式研究治理

默认快速循环与正式研究 campaign 是两条不同路径。

默认循环强调低开销：持续修改同一 <code>strategy_library/generated/&lt;name&gt;.py</code>，保持日期、数据、股票池、引擎、费用、组合参数、指标和目标不变。每轮无效时修复同一文件，有效但未达标时继续修改，全部目标达标时停止。

正式 campaign 在 discovery 前固定：

- canonical portfolio engine；
- 最大候选预算；
- sealed protocol 的规范化 SHA-256；
- family-wise alpha；
- 配置、数据和任务身份。

每个候选绑定唯一 candidate id 和源码 SHA-256。完成 discovery 后先冻结 shortlist，随后才能打开与预注册哈希一致的 sealed protocol。每个冻结候选只允许一次 holdout claim；源码变化、协议变化或重复执行都会失败。统计门槛使用预注册最大候选数进行 Bonferroni 修正：

~~~text
corrected_alpha = familywise_alpha / max_candidates
~~~

该统计门槛只是最低确认条件，不替代经济显著性、回撤、交易数、成本敏感性、容量和机制审查。

### 3.8 执行安全

JSHS 面向可信本地 Agent 和受信任策略源码。底层 worker 使用独立 Python 进程、隔离模式、超时和受限输出路径，但不是针对恶意 Python 的安全沙箱。部署到多用户或不可信代码环境时，需要额外使用容器、低权限账号、文件系统隔离和网络限制。本文所称“安全边界”主要指研究结果不会绕过验证门禁，而不是任意代码执行安全。

## 4. Software Functionalities and Workflows

### 4.1 默认单策略迭代

典型调用如下：

~~~powershell
python tools/codex_strategy.py backtest --module strategy_library.generated.example_strategy --start-time 20210101 --end-time 20260807 --min-return <fixed-threshold> --max-drawdown <fixed-threshold>
~~~

外部 Agent 每轮读取明确输出目录中的 <code>summary.json</code>，再按需查看静态检查、日志、TopN、交易、持仓和净值产物。停止规则为：

1. 编译、因果性、schema、信号归属、键、行序或 OHLCV error：本轮无效，修复同一文件。
2. 本轮有效但固定目标未全部达到：继续修改同一文件并运行相同命令。
3. 本轮有效且目标全部达到：停止默认迭代并保留当前源码和结果。

该流程只产生诊断证据，不自动产生样本外确认。

### 4.2 正式验证工作流

需要正式比较或晋级时，研究者显式创建 campaign，登记候选并冻结 shortlist：

~~~powershell
python tools/codex_campaign.py init <fixed-arguments>
python tools/codex_strategy.py backtest <fixed-arguments> --campaign-id <id> --candidate-id <id>
python tools/codex_campaign.py freeze --campaign-id <id> --candidate-id <id>
python tools/codex_strategy.py validate <fixed-arguments> --promotion
~~~

正式验证要求 clean Git 身份、实际数据内容或快照 hash、固定 protocol 和相同 portfolio engine。不同 engine 或 protocol 的结果只能作为并列观察，不能直接排名。

### 4.3 人工研究者复用

Agent-facing 命令同样可以被人工研究者或其他自动化调用。系统价值不依赖某一个模型供应商：确定性检查和回测可在没有 LLM、网络或数据库凭据的 offline smoke 环境运行。不同 Agent 的泛化能力属于后续外部有效性研究，不是当前软件实现的隐含保证。

## 5. Illustrative Case Study

### 5.1 案例设置

根据本次研究的操作记录，外部 Codex 曾对同一 panel 策略进行六轮修改；仓库保留了六轮回测及身份产物，但未保存可独立验证 Agent 身份的模型调用轨迹。六轮均使用：

- 模块 <code>strategy_library.generated.codex_2021_now_growth_acceptance_3x2</code>；
- 日期 2021-01-01 至 2026-08-07；
- 相同配置哈希 <code>2820202d40d006850bea949bcc804cd46426a41f919f1ff921e344dacb059451</code>；
- 诊断目标：累计收益不低于 3.0、最大回撤不高于 0.30、交易段胜率不低于 0.55。

表 2 汇总实际 registry 记录。净值和回撤仅用于展示反馈轨迹，不作为策略有效性结论。

| 轮次 | 源码哈希前缀 | 最终净值 | 最大回撤 | 审计决定 | 主要说明 |
| ---: | --- | ---: | ---: | --- | --- |
| 1 | 24d5fe66 | 0.5429 | 0.5177 | watch | 未满足目标，研究元数据不完整 |
| 2 | d84563d4 | 2.1689 | 0.1008 | watch | 继续迭代 |
| 3 | 26dc422a | 2.6713 | 0.1823 | watch | 继续迭代 |
| 4 | 17f43bf3 | 1.3961 | 0.3115 | watch | 继续迭代 |
| 5 | 9b4406e5 | 9.8106 | 0.1025 | reject | STRATEGY_META 不是单个字面量字典 |
| 6 | 361c267f | 9.8106 | 0.1025 | watch | 当轮 static audit 通过；完整门禁差异见 5.3 |

表中的源码哈希取自每轮 compiled plan 的 <code>strategy_source_hash</code>；它与描述策略规范的 <code>strategy_spec_hash</code> 以及完整执行计划的 <code>compiled_plan_hash</code> 不同。

最终一轮记录累计收益 8.8106、最大回撤 0.1025、交易段胜率 0.6692、交易段数量 260，三个诊断目标均通过。系统仍输出 <code>promotable=false</code> 和 <code>promotion_ready=false</code>，原因包括数据 manifest 缺失和 multi-start robustness 未运行。

### 5.2 门禁拒绝高绩效无效候选

第 5 轮已经产生与第 6 轮相同的绩效数字，但静态审计发现 <code>nonliteral_strategy_meta</code>，因此将结果标记为 reject。外部 Agent 随后修复元数据表达，第 6 轮在当轮启用的 static audit 中通过。该案例说明系统能够把“回测有结果”“目标达标”和“研究证据可接受”分开。

该案例不能用于计算异常检测率，因为错误不是由预注册注入集产生，也缺少独立真值标注。它只作为软件行为示例。

### 5.3 后验门禁一致性检查

在本次论文核验中，对第 6 轮相同源码哈希 <code>361c267f...</code> 重新执行 <code>codex_strategy check</code>，draft 和 promotion profile 均未报告问题；但完整 <code>llm_authoring_gate.py</code> 的 164 项测试为 161 passed、2 skipped、1 failed。失败来自仓库级 retirement gate：案例模块跨模块调用了私有 helper <code>_opening_gap._compute_panel_signals</code>。

因此，“第 6 轮静态检查通过”只描述当轮运行级 profile，不能写成全部 authoring 合同均通过。该调用本身尚无证据表明改变了本轮金融结果，但暴露出单候选检查与仓库级门禁的覆盖范围尚未完全对齐。论文软件发布前必须消除私有调用，并让 canonical <code>check</code>、默认 <code>backtest</code> 与完整 authoring gate 对同类违规给出一致结论；修复后还需以新源码哈希重新回测，不能沿用表 2 的绩效身份。

### 5.4 端到端时间观察

六条 registry 时间戳从 22:35:37 延续至 22:48:44，可观察跨度约 787 秒；六轮回测记录的 duration 合计约 111.6 秒，占该跨度约 14.2%。这一描述性结果没有覆盖第一轮之前的任务理解，也不能精确测量模型服务时间，但它表明当前案例不能支持“回测已经成为主要瓶颈”的先验结论。正式 RQ3 将单独记录模型、编辑、工具、回测和人工时间。

### 5.5 金融有效性限制

该案例存在以下限制：

- 六轮反复查看同一窗口，没有独立 sealed holdout；
- 未启用 multi-start robustness；
- run metadata 缺少完整数据 manifest；
- 当前股票主数据缺少完整历史上市、退市、名称、ST 和板块归属时点信息；
- 未保存外部模型版本、提示词和每轮完整源码内容；
- 最终目标是用户给定的诊断阈值，不是预注册的经济显著性标准。

因此，本文只把它称为“六轮固定配置的工程迭代案例”，不称为优质策略发现。

## 6. Preliminary Performance Evidence

现有 clean-worktree P1 探针比较了基线提交 <code>f56c0062c532</code> 与 panel-native 候选提交 <code>7091083dfee9</code>。二者 canonical financial digest 完全相同。记录环境为 Windows 11、Python 3.12.5、16 个物理/24 个逻辑 CPU 核心和 16.87 GB 内存，数值计算线程变量均固定为 1。表 3 为已有单对测量。

| 指标 | 基线 | Panel-native 候选 | candidate / baseline |
| --- | ---: | ---: | ---: |
| decision build | 7.4855 s | 2.2976 s | 0.3069 |
| engine run | 0.0445 s | 1.4435 s | 32.4209 |
| backtest kernel | 7.5301 s | 3.7411 s | 0.4968 |
| end-to-end | 8.0824 s | 4.7247 s | 0.5846 |
| peak RSS | 1423.5 MiB | 790.8 MiB | 0.5556 |

该结果只说明候选架构在一个 P1 样本上具有积极迹象，并揭示了阶段职责重新分配：decision build 显著缩短，但 engine run 增长。它不构成正式性能结论，因为：

- 仅有 1 对样本；
- 每侧预热次数为 0；
- 只覆盖 P1；
- P2 至 P4 仅留下未汇总的单对产物；
- P5 运行未完成；
- 汇总报告 <code>passed=false</code>。

正式结论只能来自下一节的完整配对协议。单元测试、offline smoke、perf smoke 和 hotpath smoke 是回归门禁，不能替代该实验。

## 7. Evaluation Protocol and Pending Results

### 7.1 共同实验原则

所有正式实验在执行前冻结：

- 论文软件 release tag、commit 和 clean status；
- Python、依赖锁、操作系统、CPU、内存和线程环境变量；
- 数据 manifest、内容哈希、股票池和日期区间；
- 任务集合、错误注入集、模型、Agent host、提示词和插件版本；
- 预算类型、预算值、停止条件和人工介入规则；
- 统计方法、排除规则和结果表。

所有成功、失败和超时任务都进入结果。不得根据观察到的收益或性能替换任务、删除慢样本或调整阈值。

### 7.2 E1：正确性保持与性能

E1 回答 RQ1。正式 case 使用仓库既定的 P1 至 P5：

| Case | 主要覆盖 |
| --- | --- |
| P1 | 低公式成本，暴露框架固定开销 |
| P2 | rank、aggregate 和 TopN |
| P3 | 长时间窗口 |
| P4 | broker、账本和组合路径 |
| P5 | 完整 artifact、绘图和报告路径 |

实验要求：

1. baseline 和 candidate 位于两个独立 clean worktree。
2. 每个 case 每侧预热 3 次。
3. 每个 case 采集 15 个交替顺序的配对样本。
4. 保存 panel load、decision build、engine run、projection、artifact write、kernel、end-to-end、process CPU 和完整子进程树 peak RSS。
5. 所有金融 digest 必须精确一致；不一致时整组性能比较无效。
6. 对 log ratio 进行 10,000 次 paired bootstrap，报告几何均值、中位数和单侧 95% 上界。
7. 同时运行固定 perf smoke、hotpath smoke 和 TopN slice。

正式结果表：

| Case | Digest 一致 | Decision ratio 95% 上界 | Kernel ratio 95% 上界 | RSS ratio 95% 上界 | E2E ratio 95% 上界 | 结论 |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| P1 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| P2 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| P3 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| P4 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| P5 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |

### 7.3 E2：领域错误注入

E2 回答 RQ2。错误集至少覆盖：

1. shift、rolling 或 pct_change 前未按证券和交易日稳定排序；
2. negative shift、centered rolling 或其他未来数据泄漏；
3. 将收盘后信号作为当日可成交信号；
4. 合并后键重复、行序变化或数组错位；
5. OHLCV 类型、缺失值或基本关系异常；
6. 覆盖保留信号列、框架列或未声明字段；
7. 停牌、无量、涨跌停和缺少 next bar 的错误处理；
8. 结构化产物缺失或 schema 不可消费。

每类建议至少构造 10 个无效样本，并加入数量足够的有效控制样本。真值由预定义 mutation operator 与独立复核共同确定。需要分别报告 static、behavioral 和 runtime gate 的检测结果，不能把人工发现计入自动召回率。

| 错误类型 | 无效样本数 | 自动发现 | 漏检 | 有效控制误报 | 中位诊断时间 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 时间排序 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| 未来数据 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| 成交时点 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| 键与行序 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| OHLCV | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| 列所有权与 schema | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| 可交易性与 next bar | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| 结构化产物 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |

### 7.4 E3：外部 Agent 任务效率

E3 回答 RQ3。任务集合在实验前固定为 12 至 20 个任务，并平衡 rule、factor、panel、边界条件和修复任务。每个任务必须给出相同的数据、目标、预算、公共接口和可用文档。

建议比较三个条件：

| 组别 | 条件 | 目的 |
| --- | --- | --- |
| G0 | 一次性 LLM 生成，最多执行一次检查和回测，不反馈修复 | 一次性生成基线 |
| G1 | 外部 Agent 可迭代，但只接收标准输出和非结构化日志 | 迭代基线 |
| G2 | 外部 Agent 使用完整结构化 summary、audit 和阶段反馈 | 完整 JSHS 工作流 |

三组使用同一回测引擎，以避免把 Agent 反馈贡献与 panel-native 性能混合。引擎性能由 E1 单独评价。每个 task-group cell 至少运行 3 个独立 session，并记录：

- 编译成功率和有效候选率；
- 首次可运行和首次有效候选时间；
- Agent 调用次数、工具调用次数、token 和费用；
- 代码迭代数、唯一源码哈希数和回测次数；
- 人工介入次数和原因；
- 无效回测类型和修复轮次；
- 模型、提示词、skill/plugin 和上下文身份。

| 组别 | Session 数 | 编译成功率 | 有效候选率 | 首次有效中位时间 | 模型调用 | 工具调用 | 人工介入 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| G0 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| G1 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |
| G2 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 | 未执行 |

### 7.5 E4：可复现性

可复现性分为两类：

1. **确定性 replay**：冻结策略源码、配置和数据，在同一环境重复至少 3 次，并在第二个干净环境重复，比较交易、持仓、净值、摘要和 manifest。
2. **Agent regeneration**：使用相同任务和预算重新启动独立 Agent session，评价成功率和成本分布，而不要求生成相同源码。

确定性 replay 应区分字节级一致、规范化 JSON 一致和数值容差一致。允许变化的时间戳、run id 和本地路径必须预先列入白名单。

| 模式 | 环境 | 重复次数 | 金融 digest | 规范化产物一致率 | 非预期差异 |
| --- | --- | ---: | --- | ---: | --- |
| 固定源码 replay | 环境 A | 未执行 | 未执行 | 未执行 | 未执行 |
| 固定源码 replay | 环境 B | 未执行 | 未执行 | 未执行 | 未执行 |
| Agent regeneration | 固定条件 | 未执行 | 不适用 | 不适用 | 未执行 |

### 7.6 E5：可选的策略发现治理实验

只有论文继续讨论“发现经过正式确认的候选”时才执行 E5。该实验不是 SoftwareX 软件评价的必要条件。

E5 必须：

- 使用完整 point-in-time 股票主数据或把结论限制在无该偏差的数据集；
- 在 discovery 前预注册候选预算和 sealed protocol hash；
- 用唯一 candidate id 和源码 hash 去重；
- 冻结 shortlist 后只执行一次 sealed holdout；
- 使用候选预算而非 shortlist 数量计算多重检验门槛；
- 报告所有候选、失败、超时和未命中。

指标区分：

- N_attempt：工具发起的回测尝试数；
- N_unique：不同源码哈希的候选数；
- N_valid：通过当前有效性合同的候选数；
- N_holdout_pass：通过 sealed holdout 的候选数；
- R_valid：单位时间有效候选数；
- hit@budget：给定预算内是否至少有一个正式确认候选。

只有存在足够多相互独立的 campaign 重复时，才估计 P_hit 并报告二项比例置信区间。单次 campaign 不得写成概率结论。

## 8. Software Impact and Reuse

### 8.1 工程规模与质量证据

当前架构记录以下工程事实：

- 49 个活动运行模块中有 47 个已使用 panel 路径；
- 21 个 Web 策略真实 smoke 记录为 21 completed、0 failed；
- 记录的 statement、branch 和 combined coverage 分别为 85.48%、70.52% 和 81.68%；
- authoring gate 持续覆盖三类 scaffold、六个 canonical 命令、结构化 backtest 产物和 offline engine chain；
- perf smoke、hotpath smoke、固定 TopN slice 和金融 digest 为框架修改提供回归门禁。

这些数字说明软件具备较完整的测试与迁移基础，但不代表 21 或 49 个策略具有投资有效性，也不能替代 E1 至 E4。

### 8.2 复用场景

JSHS 可以支持：

- 外部代码 Agent 在稳定接口内生成和修复量化策略；
- 人工研究者快速验证 rule、factor 和 panel 假设；
- 平台维护者在性能重构时验证金融行为不变；
- 研究团队执行带候选预算和 sealed holdout 的受控 discovery；
- 教学或 CI 环境使用合成数据运行 offline smoke 和错误注入。

### 8.3 投稿软件发布边界

当前精简公共包不包含本文讨论的大部分引擎和 Agent 工具，不能直接作为本论文 artifact。投稿前应创建经过清理的独立论文仓库或 release 分支，至少包含：

- 与论文一致的 panel-native 引擎和公共合同；
- authoring、codex_strategy 和 campaign 工具；
- 中性模板与无投资声明的示例策略；
- 合成或可再分发数据；
- E1 至 E4 的实验脚本、固定任务和结果；
- 安装文档、依赖锁、CI、许可证和版本标签。

真实供应商数据、凭据、私有策略和私有回测产物可以继续排除。若无法公开上述核心软件，论文范围必须收缩为现有公共 <code>jshs</code> API，届时本文的 Agent、panel-native 和研究治理主张也必须删除。

## 9. Limitations and Threats to Validity

### 9.1 模型和提示词依赖

Agent 结果依赖模型版本、服务端更新、系统提示词、上下文、工具策略和随机性。固定提示词不能完全冻结远程模型行为。论文应记录可获得的完整身份，并通过多个独立 session 报告分布。若只评价 Codex，结论必须限定为该版本和该工具合同。

### 9.2 数据与市场有效性

当前数据缺少完整历史上市、退市、名称、ST 和板块归属时点信息，幸存者偏差尚未解决。复权方式、交易成本、滑点、价格限制、成交容量和股票池形成规则仍需独立审查。工程门禁不能证明市场真实性。

### 9.3 候选相关性和多重尝试

同一 Agent 连续修改的候选不独立。增加 N_unique 可能提高搜索覆盖，也可能只产生局部相似变体并放大选择偏差。候选预算、sealed holdout 和 Bonferroni 修正降低风险，但不能消除全部 backtest overfitting。

### 9.4 门禁范围一致性

运行级 static checker 与仓库级 retirement gate 当前并非同一规则集合，案例中的跨模块私有调用证明这种差异可以产生“单候选检查通过、完整 authoring gate 失败”的状态。在修复并增加回归测试前，不能声称 canonical <code>check</code> 已执行全部仓库级 authoring 不变量。E2 也必须按实际入口分别报告检测结果，不能合并不同门禁的覆盖率。

### 9.5 错误注入外部有效性

异常注入只能评价预先建模的错误类别。人工构造样本可能比真实 LLM 错误简单。正式任务集应同时包含自然发生的失败样本，并由独立复核者确认标签。

### 9.6 性能外部有效性

性能取决于策略复杂度、证券数、日期跨度、字段、artifact policy、portfolio engine、硬件和操作系统。单一 P1 或单台机器的结果不能推广到所有工作负载，因此 E1 固定多种 case 并报告环境身份。

### 9.7 执行安全

外部 Agent 生成的是可执行 Python。当前隔离入口不是恶意代码沙箱。论文软件只能声称适用于可信本地研究环境；其他部署方式需要额外安全控制。

## 10. Conclusions

本文介绍了 JSHS，一个供外部 LLM 编程智能体和人工研究者调用的契约验证、panel-native 量化策略研究工具链。软件通过稳定命令、领域语义门禁、结构化产物、金融 digest 和正式研究治理，把策略代码生成与结果接受明确分开。

已有源码和工程产物支持系统架构、六个工具入口、panel-native 数据合同、分层检查以及 campaign 治理等实现性主张。六轮案例展示了固定条件迭代和“高绩效但合同失败”的拒绝行为，同时暴露了运行级检查与仓库级 authoring gate 尚未完全对齐；P1 单对探针提供了性能改善迹象。二者均不构成正式性能或策略质量结论。

定稿将以预注册 E1 至 E4 的实际结果回答正确性保持、错误检测、Agent 任务效率和可复现性问题。无论实验结果是否达到预期，论文都将报告完整任务和失败；只有完成 point-in-time 数据与 sealed campaign 后，才讨论正式策略发现。

## Appendix A. Experiment Record Schema

~~~yaml
experiment_id: "<required>"
paper_release:
  repository: "<required>"
  commit: "<required>"
  tree: "<required>"
  dirty: false
  release_tag: "<required>"
agent:
  provider: "<required-or-not-applicable>"
  model: "<required-or-not-applicable>"
  model_version: "<required-or-unavailable>"
  host_version: "<required>"
  system_prompt_sha256: "<required>"
  task_prompt_sha256: "<required>"
  skill_or_plugin_sha256: "<required>"
  sampling_parameters: "<value-or-unavailable>"
task:
  id: "<required>"
  group: "G0|G1|G2|replay"
  type: "rule|factor|panel|boundary|repair"
  fixed_conditions_sha256: "<required>"
  budget_type: "time|model_calls|tokens|compute"
  budget_value: "<required>"
source:
  module: "<required>"
  before_snapshot: "<required>"
  after_snapshot: "<required>"
  before_sha256: "<required>"
  after_sha256: "<required>"
data:
  manifest: "<required>"
  manifest_sha256: "<required>"
  date_range: "<required>"
  universe_sha256: "<required>"
execution:
  command: "<required>"
  python: "<required>"
  dependency_lock_sha256: "<required>"
  os: "<required>"
  cpu: "<required>"
  memory_bytes: "<required>"
  environment_whitelist: {}
timing:
  total_sec: "<required>"
  model_sec: "<required-or-unavailable>"
  tool_sec: "<required>"
  backtest_sec: "<required>"
  human_sec: "<required>"
results:
  compile_status: "<required>"
  validity_status: "<required>"
  objective_status: "<required>"
  iterations: "<required>"
  unique_source_count: "<required>"
  model_calls: "<required>"
  tool_calls: "<required>"
  tokens: "<required-or-unavailable>"
  cost: "<required-or-unavailable>"
  human_interventions: "<required>"
artifacts:
  summary: "<required>"
  audit: "<required>"
  source_archive: "<required>"
  result_manifest: "<required>"
governance:
  role: "diagnostic|discovery|sealed_holdout"
  campaign_id: "<required-when-applicable>"
  candidate_id: "<required-when-applicable>"
  protocol_sha256: "<required-when-applicable>"
~~~

## Appendix B. Submission Checklist

- [ ] 冻结与论文一致的完整软件发布边界，而不是仅发布精简 <code>src/jshs</code> 包。
- [ ] 消除案例策略的跨模块私有 helper 调用，使 canonical 检查与完整 authoring gate 一致通过，并以新源码哈希重跑案例。
- [ ] 从干净 checkout 验证安装、offline smoke、示例和实验命令。
- [ ] 创建正式 release tag、永久归档和 DOI。
- [ ] 固定 E1 至 E4 的任务、数据、模型、提示词、预算、硬件和统计协议。
- [ ] 完成 P1 至 P5 的 3 次预热和 15 对正式性能样本。
- [ ] 完成异常注入集、有效控制和独立标签复核。
- [ ] 完成 G0、G1、G2 外部 Agent 对照实验及至少 3 次独立重复。
- [ ] 完成固定源码跨环境 replay，并公布 digest 和差异白名单。
- [ ] 只有保留策略发现主张时，才完成 point-in-time 数据和 sealed campaign。
- [ ] 补充正式参考文献、架构图、实验流程图和最终结果图表。
- [ ] 将稿件翻译和润色为目标期刊要求的英文版本。
- [ ] 根据实际结果重写摘要和结论，不保留未被数据支持的性能或有效策略主张。

## References

正式参考文献将在定稿前补齐，至少覆盖：

1. LLM 代码生成、仓库级软件 Agent 和工具调用评价；
2. Backtrader、Zipline、vectorbt、Qlib 等回测或量化研究软件；
3. 时间序列 look-ahead、point-in-time 数据和幸存者偏差；
4. data snooping、backtest overfitting 和多重检验；
5. 可复现计算、研究软件工程和软件引用规范；
6. SoftwareX 软件描述与 artifact 发布要求。
