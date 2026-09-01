# JSHS：Codex 驱动的可审计规则策略搜索与回测系统

> English title: **JSHS: A Codex-Driven System for Auditable Rule-Strategy Search and Backtesting**

> 文稿状态：中文技术初稿已按 2026-08-12 冻结证据补完。作者、单位、资金、利益冲突、公开仓库 URL、release tag 和 DOI 仍需作者在投稿前确认。英文投稿源见 `docs/paper_submission/softwarex_manuscript.md`。

## 摘要

一个策略具有合理的经济叙事、完整的代码实现，或在局部历史样本中表现良好，并不能可靠判断它是否会在广泛多标的股票池中同时满足收益、回撤、胜率、因果性、可交易性和交易成本约束。在给定候选生成过程和联合历史测量合同下，合格候选可能较少，策略开发因而更接近低命中率的连续搜索，而不是一次性实现一条已知有效的规则。JSHS 是一个以 Codex 为策略作者和控制核心、以专用确定性日频回测内核为评价平面的规则策略开发系统。用户用自然语言给出历史区间、股票池和目标；Codex 修改同一个 Python 规则策略模块，调用稳定命令，读取结构化证据，并持续迭代至首次合同有效且所有目标联合达标。引擎负责时间方向、panel 对齐、信号所有权、可交易性、下一交易时点、交易成本与组合核算。系统不训练预测模型，也不声明未来盈利能力。

本文用项目的真实推荐用法进行首次达标纵向研究。预搜索协议冻结用户请求“2021-2025，科创板、创业板，累计收益>500%，最大回撤<30%，胜率>55%”，且不设置最大迭代数或搜索时间上限。完整轨迹包含 22 个合同有效的纯规则候选：前 21 个均为 `Unmet`，第 22 个首次 `Passed`，累计收益 506.0041%，最大回撤 7.4478%，已完成交易段胜率 65.1934%，共 181 个已完成交易段。最终策略在三个独立进程中得到相同规范化金融摘要。合同基准检出 108/108 个建模错误并接受 54/54 个干净控制。七类内部 reference/panel-native 工作负载的 140/140 对输出完全一致，墙钟比率为 0.411-1.471，说明性能方向依赖具体工作负载。真实命令在 46 万至 199 万目标行情行上的中位墙钟时间为 16.25-23.87 秒，中位进程树峰值内存为 3.48-6.58 GiB。以上结果证明一条可审计的历史规则搜索与回测工作流，不构成未来预测证据。

**关键词：** Codex；规则策略；策略搜索；量化回测；Design by Contract；Panel-Native；可复现研究软件

## Code Metadata

| 项目 | 值 |
| --- | --- |
| 当前版本 | 0.1.0a1 |
| 许可证 | MIT |
| Python | >=3.11；实验为 3.12.5 |
| 操作系统 | Windows 11 10.0.26200 |
| 预搜索协议 SHA-256 | `b0d9adf9e43bd610afcb85c4fed7c58c0c26b59683ef50d103e116d5c0f3d2fe` |
| 最终规则策略 SHA-256 | `c8458d33913e553cc54a1930a6606172cd443c5f294ae496d14342bb7ace62f3` |
| 行情 panel SHA-256 | `204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e` |
| 公开仓库与 DOI | `[作者发布后填写]` |

## 1. 研究动机与定位

### 1.1 从“合理策略”到低命中率搜索

双均线、动量突破、反转、波动率过滤等传统策略在叙事上容易解释，但当它们被同时应用于科创板、创业板等包含大量标的的股票池，并加入真实的成交时点、T+1、停牌、涨跌停、佣金、印花税和滑点后，许多候选并不能盈利，更难同时满足较高收益、较低回撤和最低胜率。这里的“稀少”必须条件化于候选生成方式、市场、区间、组合语义、成本和阈值，不能被外推为所有策略空间的概率定律。

策略开发的实际问题因此发生两次转化。第一步，策略的合理性无法替代历史联合检验，问题从“实现一个看似有用的策略”转为“搜索能通过固定合同的候选”。第二步，Codex 可以快速读取仓库、修改代码和运行本地工具 [2]，并能用金融领域知识提出指标、市场状态、信号组合和风险条件；候选生产速度提高后，可靠回测吞吐量成为重要工程约束。

### 1.2 Codex 的角色

JSHS 的产品定位不是“给所有外部作者提供一个通用回测合同边界”，而是“Codex 驱动的策略开发系统”。兼容人工或其他调用方是软件复用能力，但不是论文主线。用户直接描述历史目标；Codex 负责阅读模板和框架、生成规则、解释结果并决定下一次源码修改；引擎只负责确定性评价和证据输出。

Codex 的金融知识是候选生成的先验和启发式，可以帮助提出动量、突破、反转、市场宽度、波动率和退出管理等规则。然而本文没有设置等预算的金融知识消融实验，因而不能把第 22 轮达标归因于金融知识本身，也不能主张某一 Codex 模型优于其他模型或人工研究者。

### 1.3 非预测性边界

JSHS 是规则策略回测系统，不是预测系统。最终策略没有树模型、Boosting、神经网络、拟合评分器、标签训练或 `fit/predict` 阶段。历史达标只表示在固定输入和交易合同下，确定性程序产生了相应结果。Codex 在同一历史窗口上反复适配会形成显著的数据窥探和回测过拟合风险，因此论文明确排除未来收益、样本外盈利和投资建议。

## 2. 软件架构

### 2.1 控制平面与执行平面

系统把概率性的源码生成和确定性的金融评价分开：

1. 用户固定日期、股票池、执行、成本、组合和联合历史目标。
2. Codex 从中性模板创建一个 generated 策略文件。
3. Codex 调用 `tools/codex_strategy.py backtest`。
4. 受保护 worker 执行静态、运行时、数据、交易和组合合同。
5. 系统返回 `summary.json`、阶段状态、审计和身份产物。
6. Codex 将结果分类为 `Invalid`、`Unmet` 或 `Passed`。
7. `Invalid` 修复同一文件；`Unmet` 继续搜索；首次 `Passed` 立即停止修改。

系统有六个 canonical 命令：`capabilities`、`fields`、`scaffold`、`check`、`backtest` 和 `validate`。普通生产循环以 `backtest` 为核心，其他命令按需使用；promotion 或 sealed validation 只有在用户明确要求时才进入流程。

### 2.2 纯规则策略接口

策略继承 `BaseStrategy`，通过只读 `PanelView` 计算特征，并返回与行情行严格对齐的 `FeatureBatch` 和 `SignalBatch`。候选排序、买卖信号和退出逻辑均由显式布尔或数值表达式组成。最终策略使用多周期动量、波动率、滚动高低点、突破、成交量、收盘位置、横截面排名和市场宽度；所有 rolling/shift 在按证券和交易日排序后计算。

冻结策略源码共 444 行，未引用 scikit-learn、XGBoost、LightGBM、CatBoost、决策树、随机森林、神经网络、pickle、joblib 或 UBJ 模型。协议明确记录 `rule_only=true`、`fitted_model=false` 和 `future_prediction_claim=false`。

### 2.3 Panel-native 数据与所有权合同

`PricePanel` 在读取边界一次规范化行情，固定股票 offset、日期顺序和同股时间关系；`PanelView` 提供对齐只读数组；`ColumnStore` 只登记等长派生列；`SelectionBatch` 表示横截面选择；`QuoteStore` 在组合执行中复用同一索引。该结构减少逐股 DataFrame 重建，并使键、行序、长度、dtype 和所有权可以显式检查。

合同覆盖：

- 未来 `shift(-n)`、centered rolling 等明显未来访问；
- 增加未来后历史前缀是否变化的 prefix causality；
- 输入乱序、同股隔离、股票/日期键和行序；
- OHLCV 不变量、数组长度和布尔信号 dtype；
- 策略列与框架保留列的所有权；
- after-close 信号、next-open 买入、T+1、停牌/无量、涨跌停和 next bar；
- 佣金、印花税、滑点、持仓、现金、费用、净值和指标。

这些合同失败时，即使产生了较高的中间收益，本轮也必须标记为 `Invalid`，不得保存为合格策略。

### 2.4 结构化证据与确定性摘要

每轮写出 `summary.json`、`static_check.json`、`execution_stages.json`、运行审计、源码身份、股票池身份和金融产物。规范化摘要绑定状态、目标、金融指标、源码与策略规格、股票池 hash、合同和阶段结果；排除时间、内存、路径、时间戳、运行 ID 以及包含输出目录的派生 hash。这样独立进程可以用 SHA-256 判断金融证据是否精确重现。

## 3. 推荐用法

用户可以直接向 Codex 提出：

```text
2021-2025，科创板、创业板，累计收益>500%，最大回撤<30%，胜率>55%
```

Codex 将自然语言补全为精确合同，包括数据身份、成分股构造、成交时点、费用、TopN、持仓和指标定义。合同冻结后，搜索不得悄悄修改区间、股票池、成本或阈值。每轮只修改同一策略文件，并直接运行相同命令。系统不设置人为回测次数和搜索时间上限，因为合格候选可能需要较多迭代；每个 worker 的超时仅用于基础设施隔离，不是研究预算。

首次所有目标联合通过后，普通搜索立即停止。此时交付策略源码、冻结命令、最终指标、完整轨迹和回放身份。若用户需要 promotion、holdout 或 sealed validation，再显式进入相应研究合同；系统不把它们偷偷包装成默认流程。

## 4. 实验设计

### 4.1 首次达标纵向主实验

预搜索协议在第一次策略修改前冻结，SHA-256 为 `b0d9adf9e43bd610afcb85c4fed7c58c0c26b59683ef50d103e116d5c0f3d2fe`。初始模板 SHA-256 为 `f46d0e3bfd5fe7c46dacc79b072140e256797e980ed90e069300e260d429e648`，只允许修改 `strategy_library/generated/codex_paper_2021_2025_target_search.py`，且不允许读取已有成功策略源码。

行情 panel 有 16,723,839 行、5,530 支股票、1990-12-19 至 2026-07-22，八个 OHLCV/amount 字段，无重复 `(trade_date, stock_code)` 键。股票池按冻结时点证券主表过滤 300、301、688 前缀并排除北交所和 ST，共 1,956 支；它不是 point-in-time 成分股。

组合初始资金 100 万元，六个等权槽位（3 x 2），round-robin 分配、fill-all re-entry、期末 mark-to-market。信号收盘后可见，次日开盘买入，启用 T+1、可交易 TopN 预检、停牌/无量与涨跌停过滤。费用为双边万三佣金、最低 5 元、卖出万五印花税和 5 bps 滑点。

### 4.2 后发现验证

第 22 轮通过后，另行冻结验证协议 v2，SHA-256 为 `27e8ca50c20903cdb8ac1b9876d223dfe5617bfb3e1afe861ecb0c3cfe0b2dff`。它用于：三次最终策略重放；七类 reference/panel-native 内部等价与性能比较；九类合同故障基准；四个窗口的真实命令扩展测量。这些是后发现验证，不是主搜索的预注册。

### 4.3 专用系统的性能评价

JSHS 不与交易语义不同的 Backtrader、Zipline、vectorbt 或其他框架直接竞速。外部框架在成交时点、资金利用、复权、成本、停牌和组合状态上可能不同，耗时排名缺少统一金融含义。本文使用透明的内部参考实现作为等价 oracle，并在 exact canonical output 相同后才解释性能。

七类工作负载覆盖 index、selection kernel、quote access 和包含 eligibility preparation 的 end-to-end selection。每 case 20 对，预热和校准后记录每调用墙钟、CPU 和进程树 RSS，报告 panel-native/reference 几何均值比和配对 bootstrap 95% 区间。

真实命令扩展实验固定最终策略和股票池，对 2025、2024-2025、2023-2025、2021-2025 各跑三次新进程。计时包含进程启动、数据加载、合同、特征信号、选择、组合、指标和产物写出；不刷新 OS 文件缓存，轮次顺序交错。不同窗口的收益不作比较。

## 5. 结果

### 5.1 完整搜索轨迹

22 轮全部合同有效，因此 `Invalid=0`；第 1-21 轮 `Unmet`，第 22 轮首次 `Passed`。轨迹明显非单调：第 5 轮胜率已达 62.31%，但收益只有 14.41%；第 11 轮胜率 68.81%，但最大回撤 35.27% 超标；第 16 轮收益达到 450.70%，回撤 7.82%，胜率 61.88%，仍未超过严格的 500% 收益阈值；第 17-21 轮多次回退，最终对退出规则作因果调整后才联合通过。

| 迭代 | 分类 | 累计收益(%) | 最大回撤(%) | 胜率(%) |
| ---: | --- | ---: | ---: | ---: |
| 1 | Unmet | 20.25 | 58.67 | 32.81 |
| 2 | Unmet | 75.59 | 16.61 | 46.15 |
| 3 | Unmet | 17.53 | 22.65 | 27.92 |
| 4 | Unmet | -7.96 | 12.00 | 33.33 |
| 5 | Unmet | 14.41 | 19.96 | 62.31 |
| 6 | Unmet | 124.26 | 23.81 | 39.34 |
| 7 | Unmet | 92.75 | 22.73 | 44.00 |
| 8 | Unmet | 78.22 | 18.64 | 57.78 |
| 9 | Unmet | 85.42 | 13.00 | 54.90 |
| 10 | Unmet | 221.81 | 13.53 | 62.41 |
| 11 | Unmet | 198.50 | 35.27 | 68.81 |
| 12 | Unmet | 220.88 | 12.61 | 70.09 |
| 13 | Unmet | 203.37 | 42.52 | 41.86 |
| 14 | Unmet | 195.85 | 11.36 | 68.70 |
| 15 | Unmet | 221.11 | 12.52 | 68.57 |
| 16 | Unmet | 450.70 | 7.82 | 61.88 |
| 17 | Unmet | 329.19 | 14.22 | 59.80 |
| 18 | Unmet | 341.38 | 17.30 | 68.18 |
| 19 | Unmet | 226.93 | 17.27 | 56.98 |
| 20 | Unmet | 435.48 | 9.63 | 65.19 |
| 21 | Unmet | 391.41 | 12.44 | 65.12 |
| 22 | Passed | 506.00 | 7.45 | 65.19 |

最终精确值为累计收益 506.0041%、最大回撤 7.4478%、已完成交易段胜率 65.1934%，181 个已完成交易段，平均交易段收益 5.9195%，1,869 支股票产生过信号。总经过时间 20,093.782 秒，其中记录的回测墙钟 604.916 秒；差额包含 Codex 检查、推理、编辑、产物分析和交互等待，不能作为标准化模型速度指标。

### 5.2 确定性重放

三次新进程、独立输出目录的重放均得到摘要 hash：

```text
8d170abce8fae6cde833d2217e0bcf16b18d965d5c96dc79638c123e79716981
```

三次均精确复现最终金融指标、策略/规格 hash、1,956 支股票池 hash、目标状态和阶段状态。墙钟为 21.33-26.88 秒，峰值 RSS 为 5.72-6.62 GiB；这些资源指标因此不属于确定性金融摘要。

### 5.3 合同故障基准

162/162 个样本完成。完整合同层检出 108/108 个建模错误，接受 54/54 个干净控制，TP/FN/TN/FP 为 108/0/54/0；灵敏度 1.000（Wilson 95% CI 0.966-1.000），特异度 1.000（0.934-1.000）。省略相应故障检测的 compile/execute 基线 TP/FN/TN/FP 为 0/108/54/0。该结果只说明九类冻结变异的覆盖，不代表现实错误总体。

### 5.4 内部等价与性能

140/140 个配对的 canonical output 完全一致。墙钟比率如下：

| Case | Panel-native / reference 墙钟比 | 解释 |
| --- | ---: | --- |
| K1 index medium | 1.383 | panel-native 较慢 |
| K2 index large | 1.471 | panel-native 较慢 |
| K3 selection kernel medium | 0.432 | panel-native 较快 |
| K4 selection kernel large | 0.411 | panel-native 较快 |
| K5 quote large | 1.014 | 接近相当 |
| K6 selection end-to-end medium | 1.125 | 完整路径较慢 |
| K7 selection end-to-end large | 1.225 | 完整路径较慢 |

这表明优化后的选择内核确实更快，但 eligibility preparation 和 index 构造抵消了端到端收益。正确结论是“工作负载相关”，而不是“panel-native 普遍加速”。

### 5.5 真实命令扩展

12/12 次运行有效，每个窗口的三次摘要完全一致，五年摘要与首次通过摘要相同。

| 窗口 | 目标交易日 | 目标行情行 | 中位墙钟(s) | 中位峰值 RSS(GiB) | 目标行/秒 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2025 | 243 | 461,540 | 16.25 | 3.48 | 28,410 |
| 2024-2025 | 485 | 908,569 | 17.52 | 4.59 | 51,861 |
| 2023-2025 | 727 | 1,329,479 | 17.66 | 5.62 | 75,269 |
| 2021-2025 | 1,212 | 1,985,663 | 23.87 | 6.58 | 83,189 |

吞吐量随窗口增大而提高，主要说明固定启动、上下文和框架成本被摊薄，不能外推为任意规模下的线性扩展。

## 6. 讨论

### 6.1 系统真正解决的问题

JSHS 不保证生成“真正有效的未来策略”。它解决的是更窄但可工程化的问题：让 Codex 能够快速提交纯规则候选，同时确保每个历史结果都来自相同的因果、数据、交易和成本合同，并保留可审计的完整搜索证据。引擎是会计和有效性权威，Codex 是源码作者和搜索决策者。

### 6.2 开发历程对论文的价值

“合理策略经常不能通过广泛多标的联合标准，因此开发转为低命中率搜索；Codex 提高候选生成速度和方向性，使评价吞吐量变得重要”是本文最有价值的设计动机。它解释了为什么系统不是普通回测库，也解释了为何论文必须报告真实首次达标轨迹和真实命令性能，而不能只做组件修复或通用作者接口实验。

不过这段历程必须保持可证伪边界。22 轮中只有一轮通过，展示了本次任务的搜索困难和非单调性，但不估计所有策略的合格概率。总经过时间中回测只占约 3%，说明在这次交互式研究中，人工/Agent 分析与等待仍占主要时间；因此不能笼统写成“回测已经是完整循环唯一瓶颈”。更准确的说法是：回测速度决定每次证据反馈的下限，并在更高自动化、更并发或更快候选生成条件下成为可扩展性约束。

### 6.3 实验是否需要很多种

论文不需要堆叠大量与系统主张无关的实验。真实用法跑通是主证据，但单一成功案例不足以支撑软件正确性和性能主张，因此仍需要三类小而必要的支撑证据：最终结果精确重放、合同故障检出、内部等价前提下的性能/扩展测量。树模型、模型横评、Qwen 修复臂、外部框架竞速和未来收益预测均不属于主张，不应进入投稿主线。

## 7. 局限与有效性威胁

1. **历史达标不是未来预测。** Codex 对同一窗口重复适配，存在强烈数据窥探和回测过拟合风险 [9,10,12]；没有 holdout、walk-forward、live trading 或多重检验校正。
2. **一条轨迹不能估计成功概率。** 22 个候选相互依赖，不是独立试验；`21/22 Unmet` 不是一般候选分布估计。
3. **股票池不是 point-in-time。** 冻结时点证券主表可能引入幸存者、上市状态和退市偏差 [11]。
4. **数据和执行近似。** 未独立重建公司行为，也未建模市场冲击、排队、容量、日内路径和账户特定税费。
5. **Codex 归因不足。** 精确 serving model、revision、seed、reasoning setting 和 token 使用未暴露，且没有金融知识消融。
6. **合同覆盖有限。** 九类开发者构造变异不穷尽动态语义错误；生成 Python 是可信本地代码，当前 worker 不是恶意代码沙箱。
7. **性能外部有效性有限。** 内部 reference、合成 microbenchmark 和一个 Windows 主机不能支持跨框架、跨平台或普遍加速结论。
8. **工作区为 dirty。** 实验用文件级 SHA-256 绑定，但投稿前仍需制作经过审阅的不可变 public release 和 DOI。

## 8. 结论

JSHS 的最终定位是 Codex 驱动的纯规则策略开发系统。用户给出历史约束，Codex 持续修改同一规则模块，专用回测内核执行因果、对齐、所有权、可交易性、成本和组合合同，并把每轮结果分类为 `Invalid`、`Unmet` 或 `Passed`。本次冻结任务在第 22 个合同有效候选首次联合通过；最终策略三次精确重放；合同基准 108/108 检出、54/54 接受；140 对内部性能输出完全一致；五年真实命令中位用时 23.87 秒。

这些结果支持“系统能够把自然语言历史目标、Codex 规则候选生产和确定性回测证据连接成可审计工作流”的软件主张。它们不支持未来盈利、一般搜索成功率、模型优越性或普遍性能优势。保持这一边界，是论文可投稿和系统负责任使用的前提。

## Declarations

### Code and data availability

软件采用 MIT 许可证。公开仓库 URL、reviewed release tag 和 DOI 由作者发布后填写。公开复现包应包括冻结协议、最终规则策略、22 轮轨迹、重放/合同/性能/扩展报告、图表脚本和 hash。行情 panel 仅在数据许可证允许时再分发；否则提供 manifest 与 SHA-256 供授权用户核验。

### Ethics and financial disclaimer

研究不涉及人体参与者或个人数据。所有历史策略结果只用于软件研究，不构成投资建议、收益承诺、未来预测或策略推荐。

### Generative AI declaration

论文准备期间使用 OpenAI Codex 检查仓库、修改策略与文稿、运行实验、提取结果、生成图表和辅助语言起草。作者需复核全部输出并对投稿内容承担完整责任。

### Author statements

- **Authors and affiliations:** `[作者填写]`
- **CRediT author statement:** `[作者填写]`
- **Funding:** `[作者确认]`
- **Declaration of competing interest:** `[作者确认]`
- **Acknowledgements:** `[作者填写或删除]`

## References

[1] Meyer B. Applying Design by Contract. *Computer*. 1992;25(10):40-51. https://doi.org/10.1109/2.161279.

[2] OpenAI. Codex CLI: Inspect, edit, and run code from your terminal. https://learn.chatgpt.com/docs/codex/cli (accessed 2026-08-12).

[3] Backtrader project. Backtrader documentation. https://www.backtrader.com/docu/ (accessed 2026-08-11).

[4] Zipline Reloaded contributors. Zipline Reloaded documentation. https://zipline.ml4trading.io/ (accessed 2026-08-11).

[5] Polakow O. vectorbt documentation. https://vectorbt.dev/ (accessed 2026-08-11).

[6] Yang X, Liu W, Zhou D, Bian J, Liu TY. Qlib: An AI-oriented Quantitative Investment Platform. arXiv:2009.11189. 2020.

[7] Freqtrade contributors. Lookahead analysis. https://www.freqtrade.io/en/stable/lookahead-analysis/ (accessed 2026-08-11).

[8] Microsoft Research. RD-Agent: Research and Development Agent. https://github.com/microsoft/RD-Agent (accessed 2026-08-11).

[9] White H. A Reality Check for Data Snooping. *Econometrica*. 2000;68(5):1097-1126. https://doi.org/10.1111/1468-0262.00152.

[10] Bailey DH, Borwein JM, Lopez de Prado M, Zhu QJ. The Probability of Backtest Overfitting. *Journal of Computational Finance*. 2017;20(4). https://doi.org/10.21314/JCF.2016.322.

[11] Brown SJ, Goetzmann W, Ibbotson RG, Ross SA. Survivorship Bias in Performance Studies. *Review of Financial Studies*. 1992;5(4):553-580. https://doi.org/10.1093/rfs/5.4.553.

[12] Harvey CR, Liu Y, Zhu H. ... and the Cross-Section of Expected Returns. *Review of Financial Studies*. 2016;29(1):5-68. https://doi.org/10.1093/rfs/hhv059.

[13] Wilson G, Aruliah DA, Brown CT, et al. Best Practices for Scientific Computing. *PLOS Biology*. 2014;12(1):e1001745. https://doi.org/10.1371/journal.pbio.1001745.

[14] Smith AM, Katz DS, Niemeyer KE, FORCE11 Software Citation Working Group. Software Citation Principles. *PeerJ Computer Science*. 2016;2:e86. https://doi.org/10.7717/peerj-cs.86.

[15] Lamprecht AL, Garcia L, Kuzak M, et al. Towards FAIR Principles for Research Software. *Data Science*. 2020;3(1):37-59. https://doi.org/10.3233/DS-190026.

[16] Jia Y, Harman M. An Analysis and Survey of the Development of Mutation Testing. *IEEE Transactions on Software Engineering*. 2011;37(5):649-678. https://doi.org/10.1109/TSE.2010.62.

[17] Georges A, Buytaert D, Eeckhout L. Statistically Rigorous Java Performance Evaluation. *Proceedings of OOPSLA*. 2007:57-76. https://doi.org/10.1145/1297027.1297033.

[18] Kalibera T, Jones R. Rigorous Benchmarking in Reasonable Time. *Proceedings of ISMM*. 2013:63-74. https://doi.org/10.1145/2464157.2464160.
