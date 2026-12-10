# 当前版本二区论文工作线

状态：完整标签口径审计与语义一致的新候选复验均已完成，352 次新评价全部有效，预定主复验判据达成。
当前 JSS 主稿为 2026-12-01 修订版。它增加了原股票池上的 120 秒实际调度比较、复验目标组成项、成本交叉点区间和随稿统计附件。TuShare 已同意作者使用数据撰写论文并投稿。

本工作线执行作者确认的新要求：基于当前软件重新制定大纲、冻结实验、重做实验和撰写英文稿。既有 SoftwareX 稿件及归档实验仅作历史参考，不向本文移植结果、性能倍数、成功率或发布身份。

中心问题：在日频规则策略开发中，当回测评价成本下降时，如何在 LLM 候选生成、回测前预筛选和直接评价之间分配有限资源？金融合理性评分的价值是待检验问题，不预设无相关或有优势。

- [冻结实验设计与修订记录](experiment_plan.md)：保存已执行研究的方法和协议位置，供复算与核验使用。
- [JSS 英文主稿源码](jss_submission/manuscript.tex)，[方法](jss_submission/methods.tex)、[结果](jss_submission/results.tex)、[讨论](jss_submission/discussion.tex)、[局限](jss_submission/threats_artifacts.tex)、[复算说明](jss_submission/reproducibility.tex)。
- [参考文献](references.bib)。原稿、大修、复验与本轮补充表图分别由 `build_manuscript_assets.py`、`build_revision_assets.py`、`build_replication_assets.py`、`build_presubmission_assets.py` 生成，PDF 由 `render_manuscript.py` 编译和逐页渲染。
- [11 月 30 日研究稿 PDF](../../../output/pdf/current_q2_manuscript.pdf)和[对应研究材料归档](../../../output/pdf/current_q2_presubmission_package_20261130.zip)提供该版正文、可编译源码、精简统计材料及验证记录。[11 月 7 日版本](../../../output/pdf/current_q2_presubmission_package_20261107.zip)保留供逐版核对。
- [逐项修订回复](revision_response.md)：已完成的补充分析、独立复验和投稿前修改。事后或探索性分析不覆盖原主终点。
- [JSS 常规论文投稿核查](jss_submission_review_zh.md)列出稿件检查结果和送审前的作者确认项，并附[英文投稿信](JSS_Cover_Letter.docx)、[英文研究亮点](JSS_Highlights.docx)和[投稿系统用数据声明](data_permissions_zh.md)。
- [JSS 可投稿主稿](../../../output/pdf/JSS_Ready_20261201/JSS_Manuscript.pdf)和[12 月 1 日投稿包](../../../output/pdf/JSS_Submission_Ready_20261201.zip)使用具名 Elsevier 单栏版式。包内有主稿 PDF、可编译 LaTeX 源码、投稿信、Highlights 和[审稿复算附件](../../../output/pdf/JSS_Ready_20261201/JSS_Review_Materials.zip)五项。原[11 月 30 日投稿包](../../../output/pdf/JSS_Submission_Ready_20261130.zip)保留供核对。
- [作者投稿信息与个人声明](jss_author_review/author_confirmations_zh.md)单独供通讯作者填写投稿系统。

大修补充了 10,000 次完整批次配对随机化、成本倍率网格、两场景摊销、分组影响与生成模型内部筛选、
逐候选交易活动、六个冻结核心账户样例，以及 40 个随机顺序基准进程的 160 次 exact 评价。
同批次顺序直接评价也能在 120 秒达到 100% 首次成功率；重排后流式策略更低，因此稿件已撤回原先的
早期优势归因。原规则路径的残留段默认按成本补出；第二轮提示误写为市值标记，现仅称替代提示敏感性。

12 月 1 日审稿附件可在解压目录用 CPython 3.12 安装 `requirements.txt` 后运行 `python reproduce.py`。输出 `recomputed.json` 含各达标条件、筛选区间、预算曲线和逐次实测结果。项目内使用 `python -m tools.paper_q2_study.build_jss_materials` 重建附件，使用同一命令加 `--tables-from <recomputed.json>` 更新 JSS 主稿的补充统计表。实测协议、逐事件日志和完整本地核验记录在 `output/paper_q2_20261028/jss_followup_20261201`。

两期各三个顺序种子合计六次配对比较。按每次 120 秒计，直接回测平均发现 4.50 个达标程序，原队列主题排序为 2.83 个，并发评分为 2.33 个。直接回测在五次配对中多于并发评分，并发评分在一次中较多。18 个组次共完成 276 次回测，各次金融摘要均与冻结观测一致。各组开始时可用内存约为 0.3–6.1 GiB，表中给出每个组次的内存等待。安装 Matplotlib 3.11.2 后，运行 `python reproduce.py --figures-only` 可用统计结果重画图 2 和图 3。

11 月 30 日研究材料的生成入口：

```powershell
python research/paper_q2_study/build_presubmission_assets.py
python research/paper_q2_study/render_manuscript.py
python research/paper_q2_study/build_statistical_bundle.py
```

派生数据、调用级成本、分组映射和新增计时放在 `output/paper_q2_20261028/revision01`。
原稿及原交付包保存在其中的 `previous_draft`，不混入当前审稿包。
完整本地审计包包含冻结 Python 源码、完整提示/响应、逐候选数据、环境列表和复算命令，不含原始行情/复权因子面板，
其中的派生成交账本含真实价格。作者留存完整账本和旧精简包。12 月 1 日投稿用附件使用单独投影的研究观测，包括阈值是否达标、模型评分及计时。
当前没有新公开托管 URL、DOI 或期刊提交记录。

## 投稿前有限修改与当前复算材料

本轮仅使用已有记录完成选择约束、计时分解和交叉点诊断，未新增模型调用、候选或金融评价，也未改变预定主终点。
全局前 44 个、每块最高评分共 48 个、每块随机选择共 48 个分别报告精度、召回率和保留比例。
Astra 的两期精度依次为 35.45%/37.73%、18.75%/25.00% 和 9.90%/16.15%；区块内择优相对随机的
平均提升为 8.85 个百分点，探索性成对块区间为 2.60–15.63。随机选择仅是匹配约束的质量对照，不收取评分成本。
保持保留数量同为 48 后，全局精度仍较高；半池预算且评分免费时，流式仍只发现 9/12 个，低于直接评价的 9.49/15.00。
这说明评分耗时与配额约束都影响工作流，不能将差距唯一归因为主题间排序。

64 个预定比较单元共享评分和候选。其中 32 个全局单元因 `B < T_D < S` 被前置评分成本阻塞，
另 32 个流式单元可以开始评价但发现数仍较低，不称作 64 次独立实验。新复验使用未舍入数据的 Astra
交叉点为 13.97/26.30 秒，是条件点估计。新增同表呈现进程计费与阶段经过时间，并分解服务器初始化、
会话建立、轮次耗时及残余部分；只计轮次耗时后流式结论不变。主题聚类重采样会改变抽样主题组成，
不称条件于固定组成的推断。成本图使用实际数值坐标，零差异曲线只作离散网格插值提示。

`output/pdf/current_q2_statistical_materials_20261101.zip` 为 267 文件的精简统计材料；解压至新目录后执行：

```powershell
python -m pip install -r analysis_requirements.txt
python reproduce_statistical.py
```

依赖安装与复算分开。复算无需模型或数据库凭据，原始统计、新复验统计和补充诊断均与冻结内容完全一致；
128 个原始结果的三种标签口径共 384 个投影也一致。Python 文件访问边界记录未发现对作者历史数据目录的访问，
没有网络或模型调用。此层从提供的无量纲周期收益复算标签，不重做底层成交和期末价格到周期的重建。
完整重建已在本地审计层完成；精简材料不等于数据共享许可，同机新目录复算也不等于第三方复现。

## 标签口径审计与独立候选复验

`semantic_audit_20261030` 对全部 128 个主价格结果（包含原负例）重建交易周期，分别计算原成本投影、
期末市值标记及仅已关闭周期的胜率。三个口径下联合标签均未转换，加入至少 12 个报告周期后的标签也一致；
这只说明当前观测队列的标签不受这两种替代统计影响，不证明原提示描述正确。
原 Astra 主效应区间仍为 7.0–33.1 个百分点；至少 12 周期敏感性的区间为约 −1.0–21.7 个百分点。
成本审计核对了 1,056 组相同比值单元和 2,016 个原网格单元；相对成本乘数相同的调度结果一致。
交叉点重采样单独报告无正例和无有限正交叉点的比例，不只报告可计算的有限子集。

新系列 `replication_20261030` 冻结了 192 个请求候选、48 个四程序块和 16 个固定主题。
每块由两个模型各生成两个候选；两个评分器分别在新的禁工具会话中盲评。生成器和评分器接收相同的完整执行语义，
包括剩余成本投影、资金分配、科创板数量规则和价格取整。样本量由预定精度近似规划，不能保证实际区间宽度。
先冻结方案与提示，再锁定分析实现和评分，最后评价所有成功组装的程序；不因结果方向扩样或替换失败提案。

主终点仍为两历史场景等权平均的前四分之一有效程序筛选精度提升。主区间按 48 个块成对重采样 10,000 次，
另按 16 个预设主题做主题聚类重采样敏感性；每次抽样的主题组成可变化。模型差异、生成模型内部筛选和至少 12 周期标签均保留配对。
预算回放固定相同的批次顺序与平局随机键，失败成本随原批次移动；无效程序保留已发生成本和零达标产出，经济收益保持缺失。
发生过一次生成启动中断且缺少完整计时：审计记录消耗原定第一次尝试，恢复只使用已允许的第二次尝试，
总生成时间报告为不可完整估计及已观察下界。已有进程启动失败不补生成，评分和回测成本仍要求完整记录。

### 本轮复验结果

96 次生成任务中 88 次成功、8 次在进程启动阶段失败，得到 176 个程序，另有 16 个请求保留为生成失败。
成功组装数为 Astra 90、Sol 86；176 个程序在两个主价格历史场景的 352 次评价全部有效。
两期联合达标数为 19/176 和 30/176，加入至少 12 个报告周期后为 8/176 和 18/176。
两个评分器均覆盖全部 176 个程序；184 个成功生成/评分调用使用不同会话，192 个提示包的任务语义一致，未记录工具调用。
精确函数 AST 比对未发现新队列内部或与旧队列的重复，但这不证明经济机制独立。

Astra 主精度提升为 **22.67 个百分点**，10,000 次成对块重采样的 95% 区间为 **12.66–31.36**；
主题聚类重采样敏感性区间为 **8.60–32.11**，预定的正向复验判据达成。
Sol 的提升为 18.98 个百分点，块区间为 9.95–26.95；两模型差为 3.69 个百分点，配对区间为 −3.54–12.53，
不能据此宣称 Astra 显著优于 Sol。Astra 在两个生成模型子集内部的提升分别为 26.76 和 14.01 个百分点，
相应块区间均为正。主区间实际半宽为 9.35 个百分点，宽于规划目标 8 个百分点；没有事后扩样。

至少 12 周期敏感性中，Astra 提升 9.89 个百分点，块区间 3.33–17.64、主题区间 1.65–17.37；
Sol 提升 6.92 个百分点，块区间 −1.15–17.05。该结果支持特定模拟约束下的筛选信息，不能转换为未来盈利证明。
两模型的主概率 Brier 分数均未优于样本内常数基准；正收益筛选和合理性—收益相关也不呈现同样一致的改善。
常数 Brier 基准只作样本内描述，不当作独立训练的预测器。

实测评分进程成本为 Astra 1,403.83 秒、Sol 1,217.17 秒，两期完整直接评价成本分别为 653.06 和 642.10 秒。
本轮没有失败评分调用，全调用与仅成功调用口径一致。在预定的池穷尽前网格中，两个评分器的流式和全局预筛选共
64 个主标签比较单元均未比配对直接评价多发现达标结果；其中 32 个全局单元被前置成本阻塞，另 32 个是流式比较，均共享候选和评分。以完整直接评价成本的 50% 为预算，Astra 流式筛选的
平均发现数为 1.76/2.32，配对直接评价为 9.49/15.00；这是条件于当前候选池的 10,000 次顺序/平局重放。
生成缺失使 8 个块只含 2 个程序，固定向上取整规则令流式保留 48/176（27.27%），全局保留 44/176（25%），
不能把两者都描述成实际恰好保留四分之一。

真实阶段时间与重放计费时间分开：评分阶段历时 9,211.80 秒，两模型进程合计 2,621.00 秒；
回测阶段历时 21,500.34 秒，评价进程合计 1,295.16 秒。差额包含内存门槛等待和管理开销，不能等同于纯模型推理。
总生成成本含一次缺测，已观察的进程耗时下界为 4,860.84 秒。重放中的预算不是完整在线流程的实际截止时间。

结果文件为 `replication_20261030/formal/analysis/results.json`，精简投影为 `replication_20261030/summary.json`。
[效应与区间图](../../../output/paper_q2_20261028/replication_20261030/figures/screening_replication.png)和
[相对成本—预算图](../../../output/paper_q2_20261028/replication_20261030/figures/replication_achieved_wall_sec.png)
单独提供 PNG/SVG；主 PDF 已将核心证据整合进摘要、方法、结果、讨论和结论。[英文增补稿](replication_addendum.tex)保留为较完整的工作文本。

```powershell
python research/paper_q2_study/semantic_audit.py
python research/paper_q2_study/semantic_statistics.py
python research/paper_q2_study/replication_run.py generate
python research/paper_q2_study/replication_run.py judge
python research/paper_q2_study/analyze_replication.py audit
python research/paper_q2_study/replication_run.py outcomes
python research/paper_q2_study/analyze_replication.py analyze
```

`analyze_replication.py lock` 只允许在新回测开始前首次登记分析代码；已有锁只核对身份，不覆盖。
统计复算使用 `recompute --input <input_data.json> --output <results.json>`，仅需派生观测和分析源码，
不读取原始行情、不调用模型。新程序与新调用仍共享固定证券和历史场景，不称作未来投资或未见市场验证。
本轮任务说明、批次结构与调用方式同时改变，跨队列差异不能归因为提示修正的因果作用。
全系列分析完成后，`build_replication_bundle.py` 打包新队列、原始提示/响应、缺测审计和旧队列标签复算输入。
这是包含真实成交价格的完整本地审计包；其 `python reproduce.py` 核对逐文件身份，重算主要统计并从账本重建 128 个旧标签。
当前交付使用上面的精简统计层，两个复算层的输入和验证能力不同，不能相互替代或混称。

## 本轮实验与复算

研究根目录为 `output/paper_q2_20261028`。已完成 64 个全新候选在两历史场景、两价格口径下的
256 次正式评价；另保留一次内存不足的延期记录。原始与替代提示评分均先于正式回测锁定。
替代提示的期末段描述有误，不视作正确澄清的实验。
一个无信号候选的收益、回撤保持缺失，联合目标按零交易段胜率判为未达标，不补零收益。

主分析产物为 `formal/analysis/results.json`。原始 Astra 概率排序的前四分之一筛选收益约为
19.4 个百分点（家族聚类 95% 区间 7.0–33.1），但评分成本、首个达标与达标总数的结论不同；
不能把本结果改写为金融合理性普遍无用、LLM 普遍无筛选价值或未来收益保证。

```powershell
python research/paper_q2_study/run_formal_outcomes.py --audit-only
python research/paper_q2_study/analyze_formal.py --output output/paper_q2_20261028/formal/analysis/results.json
python research/paper_q2_study/run_benchmarks.py pilot --pilot-id v2
python research/paper_q2_study/run_benchmarks.py formal --pilot-id v2
python research/paper_q2_study/build_manuscript_assets.py
python research/paper_q2_study/build_replication_assets.py
python research/paper_q2_study/render_manuscript.py
```

性能正式系列为 `benchmarks/formal_v2`，绑定 `protocol_v2.json`。先前系列的编译缓存初始化顺序
不符合预定条件，已保留排除记录并重做，不能从旧系列挑选计时填入结果。
正式系列的 36 个进程、144 次账户评价均已通过独立参考的日期、现金、净值、持仓、成交精确比较。
表格披露初始化、重复评价、规则变更和采样进程树 RSS，不将默认 Backtrader 数据适配器的结果推广为
所有实现，也不声称快于所有数组基线。

原始评分有一次失败调用缺少完整 turn-event 区间，完整成本计入实际等待；对应 Astra 的纯轮次时间
敏感性不可计算。仅计成功调用的成本分析是事后基础设施诊断，单独标识，不能覆盖主结果。
模型生成与评分接口没有提供固定权重版本、随机种子或每次货币费用，按原始 token 和时间记录报告。

`run_formal_outcomes.py` 可续跑已冻结的本机系列，`resume_formal.py` 在内存不足时记录等待。
重新生成候选或重评评分需要新系列，不修改已有锁定记录。原始行情保留在本地研究目录，
合成 fixture 可以从源码重建。公开原始行情或实际向期刊提交须另行完成作者与数据权利审查。

## 大修验证

论文/文档/配置/模块登记定向检查共 160 项通过，35 个相关 Python 文件格式检查通过，离线 smoke、
性能 quick 测量链、1,728 个冻结核心文件及 64 个候选的评分绑定审计通过。六个合成账户样例通过。
完整作者门禁为 845 项通过、1 项失败：当前 Web 策略数量为 28 而测试期望 29；整仓格式检查另有
8 个本轮范围外 generated 策略需要格式化。没有改动这些策略，也没有把整仓或 required CI 标为通过。
明细见 [本轮验证记录](../../../output/paper_q2_20261028/revision01/validation/summary.json)。

## 原稿验收与仓库边界

研究与文档定向检查 212 项通过，模块清单检查 12 项通过，完整作者门禁 815 项通过，离线回测及
性能 quick 测量链通过。完整仓库 quick 在第 9 项被本轮范围外的
`web/strategy_library/fresh_20261027_volatility_release` 目录阻断：Web 源码目录计数为 30 而合同期望 29，
且该目录的指标说明缺少 `purpose`。本轮没有修改该策略，也没有跳过失败项或宣称整仓门禁通过。
日志为 `output/paper_q2_20261028/validation/quality_quick_final.log`。新增研究模块已登记到清单，
生产代码不得反向导入它们；原始失败及修复后的验证均保留在本轮目录。

目标沿用作者确认的中科院大类口径。Journal of Systems and Software 是当前范围参照；分区按作者单位认可年份最终核验，不承诺录用。

## 证据原则

1. 所有主要结果来自本工作线的新运行，绑定冻结的软件核心、实验代码、配置和输入身份。
2. 工作区已有未提交的 generated 策略属于其他开发工作，不编辑、不纳入本轮正式候选。
3. pilot 与正式样本分离；协议冻结后才能产生确认性结果。
4. 没有完整信息隔离证据的历史区间，不称作未见或 sealed holdout。
5. 缺测不补零，执行失败不删除，计划不写成结果。
6. 本轮准备稿件与工件；实际提交预印本或期刊是单独的发布动作。
