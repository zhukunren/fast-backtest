# JSS 投稿文件与系统填写信息

*Backtesting Cost and Prescreening Value for LLM-Generated Daily Rule Strategies* 按 *Journal of Systems and Software* 常规研究论文准备。12 月 1 日版为 29 页 Elsevier 单栏具名稿，并附审稿人可独立运行的统计材料。[完整投稿包](../../../output/pdf/JSS_Submission_Ready_20261201.zip) · [JSS 投稿系统](https://www.editorialmanager.com/JSSOFTWARE/default.aspx)

## 分别上传的五个文件

- **Manuscript** 提供正文、附录、数据及代码可用性说明和写作中的 AI 披露。[主稿 PDF](../../../output/pdf/JSS_Ready_20261201/JSS_Manuscript.pdf)
- **LaTeX source files** 提供正文、统计表、三幅图、文献库与编译好的参考文献。[可编辑源码](../../../output/pdf/JSS_Ready_20261201/JSS_Manuscript_Source.zip)
- **Cover letter** 说明软件工程贡献、完整候选池和真实截止时间的比较，向编辑交代早期 SoftwareX 稿件。[英文投稿信](../../../output/pdf/JSS_Ready_20261201/JSS_Cover_Letter.docx)
- **Highlights** 共五条，含空格和标点各为 82、84、80、82、81 个字符。[英文亮点](../../../output/pdf/JSS_Ready_20261201/JSS_Highlights.docx)
- **Supplementary material** 供审稿人复算。解压后按 README 安装依赖，运行 `python reproduce.py`，得到两个队列的主要筛选效应、区间、预算比较和实际截止时间结果。[审稿附件](../../../output/pdf/JSS_Ready_20261201/JSS_Review_Materials.zip)

## 投稿系统的信息来源

- 作者顺序、共同一作、通讯作者、邮寄地址和五个关键词见主稿首页。摘要按空白分词为 175 词，可从排版 PDF 复制。
- 正文数据可用性一节给出随稿附件与 TuShare 的获取途径。附录 A 说明离线复算范围。作者留存行情快照、交易账本及原始模型交互记录。[可填写的英文数据声明](data_permissions_zh.md)
- 研究代码、统计和作图中 AI 的使用见方法部分，语言与写作披露见参考文献之前。图 3 展示串行成本回放，实际截止时间结果见结果部分的单独小节。
- 通讯作者可汇总经费、个人利益、各人贡献和定稿批准。[作者确认单](jss_author_review/author_confirmations_zh.md)

## 版本与核验

附件在仓库外的新目录通过 1,006 项数值核对，图 2 和图 3 按 120 dpi 重画后逐像素一致。从投稿包内源码重新编译的 29 页与交付 PDF 的逐页渲染及提取文本一致。[本版文件校验清单](../../../output/pdf/JSS_Submission_Ready_20261201.manifest.json) · [11 月 30 日四件包](../../../output/pdf/JSS_Submission_Ready_20261130.zip) · [研究归档](../../../output/pdf/current_q2_presubmission_package_20261130.zip)

常规论文方向参考期刊列出的软件工程实证研究、开发资源评估及复验研究范围。上传时文件类别与必填字段采用投稿系统显示的选项。[期刊范围](https://shop.elsevier.com/journals/journal-of-systems-and-software/0164-1212) · [作者指南](https://www.sciencedirect.com/journal/journal-of-systems-and-software/publish/guide-for-authors)
