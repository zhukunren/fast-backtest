# 论文材料索引

Status: active
Last verified: 2026-11-30

当前论文工作线为 [current_q2/README.md](current_q2/README.md)。旧投稿路线的计划、执行清单和
重复草稿已清理；历史版本可按 [Git 取回方法](../../../docs/archive/README.md)查询。
本目录保留当前稿件、复算所需的冻结设计、可执行实验合同和已发布历史快照的材料。

## 当前版本二区论文

本工作线基于当前软件重新采集性能、盲评分和预算效用证据。旧 SoftwareX 结果不迁入本轮，
CPPR 反例缩减设计已被本轮路线替代。

- [工作线与复算入口](current_q2/README.md)：完成状态、输入与源码身份、统计材料和证据边界。
- [冻结实验设计与修订记录](current_q2/experiment_plan.md)：已执行研究的方法及正式协议位置；保留原路径供复算包构建使用。
- [JSS 英文主稿源码](current_q2/jss_submission/manuscript.tex)与[逐项修订回复](current_q2/revision_response.md)说明主研究、后续实测与复验的范围。
- [11 月 30 日研究稿 PDF](../../output/pdf/current_q2_manuscript.pdf)与[对应研究材料归档](../../output/pdf/current_q2_presubmission_package_20261130.zip)。
- [JSS 投稿核查](current_q2/jss_submission_review_zh.md)、[英文投稿信](current_q2/JSS_Cover_Letter.docx)、[研究亮点](current_q2/JSS_Highlights.docx)与[投稿系统用数据声明](current_q2/data_permissions_zh.md)。
- [12 月 1 日 JSS 主稿](../../output/pdf/JSS_Ready_20261201/JSS_Manuscript.pdf)、[五件投稿包](../../output/pdf/JSS_Submission_Ready_20261201.zip)、[审稿复算附件](../../output/pdf/JSS_Ready_20261201/JSS_Review_Materials.zip)和[内部作者确认单](current_q2/jss_author_review/author_confirmations_zh.md)。原[11 月 30 日四件包](../../output/pdf/JSS_Submission_Ready_20261130.zip)供逐版核对。

2026-11-30 的投稿准备版补明了合格标准、批次计费与成本变化对筛选结果的影响，提供 PDF、可编译源码和精简统计复算材料。
精简层不包含原始行情面板及真实成交价格账本，不重复底层账本重建；完整审计账本保留在本地。
TuShare 已同意使用数据写作并投稿，当前主稿列出数据出处与访问方式。

## 保留的可执行实验合同

[ESWA V4 实验协议](ESWA_EXECUTABLE_PROTOCOL.md)拥有独立的协议审计、预算、轨迹、候选冻结与 OOS 合同，
设计来源为 [V4 实验蓝图](JSHS_ESWA_实验蓝图_V4.docx)。对应入口为
`tools/eswa_protocol_audit.py`、`tools/eswa_experiment_runner.py` 和 `tools/eswa_freeze.py`。

[示例 pilot 协议](eswa_experiment_protocol_pilot.json)只用于工程链路验证。正式运行要求 `role=formal`、
真实 PIT 与输入身份、固定研究元数据并通过协议审计；pilot ready 不构成正式论文证据。
该实验层与当前二区稿件的冻结观测分别维护。

## 历史 SoftwareX 快照材料

以下材料绑定不可变 `softwarex-v1.0.0` 评价对象，不描述当前 checkout 的实验结果或发布身份：

- [历史英文稿](softwarex_manuscript.md)与 Word 版 `jshs_softwarex_manuscript.docx`。
- [补充材料](supplementary_material.md)：历史证据、轨迹与哈希。
- [研究快照发布说明](research_snapshot_release.md)与[独立复现协议](independent_reproduction_protocol.md)。
- [作者与声明](author_metadata_and_declarations.md)、[投稿信](cover_letter.md)与 `highlights.txt`。
- [中文期刊投稿包](../chinese_journal_submission/README.md)：历史评价对象的中文稿及配套材料。

历史实验、D4 和 panel-native benchmark runner 不随当前 checkout 提供；重放应使用对应不可变 release。
当前结果、原始冻结记录和历史发布身份各自保留，不以清理计划文档改变证据口径。
