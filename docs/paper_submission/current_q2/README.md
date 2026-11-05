# 当前版本二区论文工作线

状态：完整标签口径审计与语义一致的新候选复验均已完成，352 次新评价全部有效，预定主复验判据达成。
原正式记录保持冻结；经作者授权，新增证据已整合进主稿，最新 26 页 PDF 完成逐页核对。更新：2026-10-31。

本工作线执行作者确认的新要求：基于当前软件重新制定大纲、冻结实验、重做实验和撰写英文稿。既有 SoftwareX 稿件及归档实验仅作历史参考，不向本文移植结果、性能倍数、成功率或发布身份。

中心问题：在日频规则策略开发中，当回测评价成本下降时，如何在 LLM 候选生成、回测前预筛选和直接评价之间分配有限资源？金融合理性评分的价值是待检验问题，不预设无相关或有优势。

- [论文大纲](manuscript_outline.md)
- [实验计划](experiment_plan.md)
- [英文主稿源码](manuscript.tex)，[方法](methods.tex)、[结果](results.tex)、[讨论](discussion.tex)、[有效性与工件](threats_artifacts.tex)、[复现说明](reproducibility.tex)。
- [参考文献](references.bib)。数值表格和图由 `build_manuscript_assets.py` 生成，PDF 由 `render_manuscript.py` 编译和逐页渲染。
- [排版 PDF](../../../output/pdf/current_q2_manuscript.pdf)；整合审阅包为 `output/pdf/current_q2_review_package_20261031.zip`。原队列证据包保留为独立历史材料。
- [大修计划](revision_plan.md)与[逐项回复](revision_response.md)。新增分析均为事后或探索性分析，不覆盖原主终点。

大修补充了 10,000 次完整批次配对随机化、成本倍率网格、两场景摊销、分组影响与生成模型内部筛选、
逐候选交易活动、六个冻结核心账户样例，以及 40 个随机顺序基准进程的 160 次 exact 评价。
同批次顺序直接评价也能在 120 秒达到 100% 首次成功率；重排后流式策略更低，因此稿件已撤回原先的
早期优势归因。原规则路径的残留段默认按成本补出；第二轮提示误写为市值标记，现仅称替代提示敏感性。

当前复算入口：

```powershell
python tools/paper_q2_study/revise.py
python tools/paper_q2_study/revision_account_checks.py
python tools/paper_q2_study/build_revision_assets.py
python tools/paper_q2_study/build_replication_assets.py
python tools/paper_q2_study/render_manuscript.py
python tools/paper_q2_study/build_review_bundle.py
```

派生数据、调用级成本、分组映射和新增计时放在 `output/paper_q2_20261028/revision01`。
原稿及原交付包保存在其中的 `previous_draft`，不混入当前审稿包。
审稿包含冻结 Python 源码、完整提示/响应、逐候选数据、环境列表和复算命令，不含原始行情/复权因子面板。
它是本地可交付附件；当前没有新公开托管 URL、DOI 或期刊提交记录。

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
另按 16 个固定主题做依赖敏感性；模型差异、生成模型内部筛选和至少 12 周期标签均保留配对。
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
固定主题敏感性区间为 **8.60–32.11**，预定的正向复验判据达成。
Sol 的提升为 18.98 个百分点，块区间为 9.95–26.95；两模型差为 3.69 个百分点，配对区间为 −3.54–12.53，
不能据此宣称 Astra 显著优于 Sol。Astra 在两个生成模型子集内部的提升分别为 26.76 和 14.01 个百分点，
相应块区间均为正。主区间实际半宽为 9.35 个百分点，宽于规划目标 8 个百分点；没有事后扩样。

至少 12 周期敏感性中，Astra 提升 9.89 个百分点，块区间 3.33–17.64、主题区间 1.65–17.37；
Sol 提升 6.92 个百分点，块区间 −1.15–17.05。该结果支持特定模拟约束下的筛选信息，不能转换为未来盈利证明。
两模型的主概率 Brier 分数均未优于样本内常数基准；正收益筛选和合理性—收益相关也不呈现同样一致的改善。
常数 Brier 基准只作样本内描述，不当作独立训练的预测器。

实测评分进程成本为 Astra 1,403.83 秒、Sol 1,217.17 秒，两期完整直接评价成本分别为 653.06 和 642.10 秒。
本轮没有失败评分调用，全调用与仅成功调用口径一致。在预定的池穷尽前网格中，两个评分器的流式和全局预筛选共
64 个主标签比较单元均未比配对直接评价多发现达标结果。以完整直接评价成本的 50% 为预算，Astra 流式筛选的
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
python tools/paper_q2_study/semantic_audit.py
python tools/paper_q2_study/semantic_statistics.py
python tools/paper_q2_study/replication_run.py generate
python tools/paper_q2_study/replication_run.py judge
python tools/paper_q2_study/analyze_replication.py audit
python tools/paper_q2_study/replication_run.py outcomes
python tools/paper_q2_study/analyze_replication.py analyze
```

`analyze_replication.py lock` 只允许在新回测开始前首次登记分析代码；已有锁只核对身份，不覆盖。
统计复算使用 `recompute --input <input_data.json> --output <results.json>`，仅需派生观测和分析源码，
不读取原始行情、不调用模型。新程序与新调用仍共享固定证券和历史场景，不称作未来投资或未见市场验证。
本轮任务说明、批次结构与调用方式同时改变，跨队列差异不能归因为提示修正的因果作用。
全系列分析完成后，`build_replication_bundle.py` 打包新队列、原始提示/响应、缺测审计和旧队列标签复算输入。
解压运行 `python reproduce.py` 核对逐文件身份，重算全部主要统计与 128 个旧标签，并比对结果内容哈希。

## 本轮实验与复算

研究根目录为 `output/paper_q2_20261028`。已完成 64 个全新候选在两历史场景、两价格口径下的
256 次正式评价；另保留一次内存不足的延期记录。原始与替代提示评分均先于正式回测锁定。
替代提示的期末段描述有误，不视作正确澄清的实验。
一个无信号候选的收益、回撤保持缺失，联合目标按零交易段胜率判为未达标，不补零收益。

主分析产物为 `formal/analysis/results.json`。原始 Astra 概率排序的前四分之一筛选收益约为
19.4 个百分点（家族聚类 95% 区间 7.0–33.1），但评分成本、首个达标与达标总数的结论不同；
不能把本结果改写为金融合理性普遍无用、LLM 普遍无筛选价值或未来收益保证。

```powershell
python tools/paper_q2_study/run_formal_outcomes.py --audit-only
python tools/paper_q2_study/analyze_formal.py --output output/paper_q2_20261028/formal/analysis/results.json
python tools/paper_q2_study/run_benchmarks.py pilot --pilot-id v2
python tools/paper_q2_study/run_benchmarks.py formal --pilot-id v2
python tools/paper_q2_study/build_manuscript_assets.py
python tools/paper_q2_study/build_replication_assets.py
python tools/paper_q2_study/render_manuscript.py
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
