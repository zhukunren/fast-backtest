# 论文投稿项目文档索引

## 当前版本二区论文重写

2026-10-28 作者确认以当前版本重写大纲、实验计划和论文，并重新运行实验。
当前入口为 [current_q2/README.md](current_q2/README.md)，包括
[新大纲](current_q2/manuscript_outline.md) 和 [实验计划](current_q2/experiment_plan.md)。
2026-10-30 大修的事后补充分析与原正式结果分开，见 [修订计划](current_q2/revision_plan.md)
和 [逐项回复](current_q2/revision_response.md)。2026-11-07 收尾的投稿准备版为 28 页，加入选择约束和成本分解；
当前交付包括 PDF、源码和不含原始行情面板及真实成交价账本的统计复算材料。共享授权文件待补，完整账本保留在本地。
研究主线为高性能回测支撑 LLM 日频策略搜索，以及预算约束下预评分与直接执行的效用。
旧 SoftwareX 结果不迁移到新论文，CPPR 计划不作为本轮执行主线。
以下 SoftwareX V2 和 CAS Q2 V3 保留作历史设计参考，不表示本轮已有实验结果。

## SoftwareX V2（历史设计参考）

当前版本的 SoftwareX 重规划见：

- [SoftwareX Current-Version V2 Plan](softwarex_current_v2_plan.md)：当前版本边界、研究问题、证据门禁、发布流程和写作结构。
- [SoftwareX Current-Version V2 Manuscript](softwarex_current_v2_manuscript.md)：英文稿件初稿；所有尚未由最终 release 证明的数字均标记为 `EVIDENCE REQUIRED`。

这两份文件以当前 V1 工作区完成 E07-E08、冻结输入、形成干净 release candidate 为前提。旧的
`softwarex_manuscript.md`、`research_snapshot_release.md`、`supplementary_material.md` 和旧 DOI
只描述历史 `softwarex-v1.0.0` 评价对象，不得直接作为当前版本结果。

## 中科院二区研究设计 V3

当前入口为 [研究计划 V3](CAS_Q2_RESEARCH_PLAN_V3.md) 和
[执行交接 V3](CAS_Q2_EXECUTION_BRIEF_V3.md)：以自然反例缩减质量为主终点，隐藏规格修复率为关键
次终点；补充现代依赖强基线、三种成本预算、自然错误 pilot、盲态扩样与第 4 周决策。
2026-09-15 的 [研究计划 V2](CAS_Q2_RESEARCH_PLAN_V2.md) 和
[执行交接 V2](CAS_Q2_EXECUTION_BRIEF_V2.md) 保留作设计历史，后续实施以 V3 为准。
当前仅完成方案设计；不表示新方法已经实现、创新已经查证或期刊分区已经核验。
下述 ESWA 搜索实验入口继续描述已有实现，旧投稿成功率和预期性能数字不作为新方案依据。

## ESWA V4 实验层

ESWA V4 的当前可执行入口见 `ESWA_EXECUTABLE_PROTOCOL.md`。它与本目录中绑定 `softwarex-v1.0.0` 的历史实验重放命令分开维护：

```powershell
python tools/eswa_protocol_audit.py `
  --protocol docs/paper_submission/eswa_experiment_protocol_pilot.json
python tools/eswa_experiment_runner.py `
  --protocol docs/paper_submission/eswa_experiment_protocol_pilot.json `
  --output-dir output/tools/eswa_pilot_plan `
  --plan-only
```

`eswa_experiment_protocol_pilot.json` 仅用于工程链路验证。正式论文证据必须使用 `role=formal`，提供真实 PIT snapshot、完整 objectives、固定 model/operator metadata，并通过 protocol audit 后再运行。

本目录包含 ESWA (Expert Systems with Applications) 投稿项目的完整文档体系。

---

## 📁 文档结构

```
docs/paper_submission/
├── README.md                          # 本文件 (索引)
├── QUICKSTART.md                      # ⭐ 快速启动指南 (5分钟上手)
├── EXECUTION_CHECKLIST.md             # ⭐ 执行清单 (任务追踪)
├── ESWA_SUBMISSION_PLAN.md            # ⭐ 完整计划 (12章节详细指南)
│
├── sections/                          # 论文章节草稿 (撰写时创建)
│   ├── 01_introduction.md
│   ├── 02_related_work.md
│   ├── 03_system_design.md
│   ├── 04_experimental_design.md
│   ├── 05a_results_rq1.md
│   ├── 05b_results_rq2_rq3.md
│   ├── 06_discussion.md
│   └── 07_conclusion.md
│
├── figures/                           # 论文图表 (生成时创建)
│   ├── fig1_architecture.pdf
│   ├── fig2_convergence_curves.pdf
│   └── ...
│
├── abstract_highlights.md             # Abstract + Highlights
├── cover_letter.md                    # 投稿信
├── author_declaration.md              # 作者声明
└── supplementary_material.md          # 补充材料 (可选)
```

---

## 🚀 三步快速上手

### Step 1: 阅读快速启动指南 (5 分钟)
```bash
📄 QUICKSTART.md
```
**内容**: 项目概览、时间线、核心指标、常见问题

**适合**: 第一次接触本项目的团队成员

---

### Step 2: 查看执行清单 (10 分钟)
```bash
📋 EXECUTION_CHECKLIST.md
```
**内容**: 3个月任务分解、可勾选的检查清单、应急预案

**适合**: 
- 项目经理追踪进度
- 执行人员明确当前任务

---

### Step 3: 深入完整计划 (按需查阅)
```bash
📘 ESWA_SUBMISSION_PLAN.md
```
**内容**: 
- 期刊分析与选择理由
- 论文框架设计 (8000-10000词结构)
- 实验设计详细方案 (含代码框架)
- 论文撰写模板 (逐段示例)
- 图表生成规范
- 风险应对策略
- 审稿意见预案

**适合**: 
- 需要实现具体实验脚本时
- 撰写论文某个章节时
- 准备应对审稿意见时

---

## 📊 核心目标

**期刊**: Expert Systems with Applications
- **分区**: SCI 1区 (JCR Q1)
- **影响因子**: 7.5 (2023)
- **预期成功率**: 75-80%

**论文标题** (候选):
> "LLM-Driven Quantitative Strategy Discovery: A High-Performance Framework for Efficient In-Sample Optimization"

**核心贡献**:
1. LLM + 高性能回测的工业规模闭环系统
2. 实证验证: X% 成功率, Y 次迭代, Z× 性能提升
3. 开源可复现的研究范式

---

## 📅 时间线概览

```
Month 1 (Week 1-4): 补充实验
  ├─ 搜索效率实验 (20-25 案例)
  ├─ 性能基准对比 (vs Backtrader/VectorBT)
  ├─ 迭代模式分析
  └─ 策略多样性分析

Month 2 (Week 5-8): 撰写论文
  ├─ Introduction + Related Work
  ├─ System Design
  ├─ Experimental Design + Results (前半)
  └─ Results (后半) + Discussion

Month 3 (Week 9-12): 完善投稿
  ├─ 完成 Discussion + Conclusion
  ├─ 图表优化 + 格式调整
  ├─ Abstract + Highlights + References
  └─ 最终检查 + 正式提交

投稿后 (4-8个月): 审稿周期
  ├─ 初审 (2-4周)
  ├─ 外审 (6-12周)
  ├─ 修改 (4-8周, 如果 Major Revision)
  └─ 最终决定
```

---

## 🎯 必达指标

### 实验规模
- ✅ 搜索效率案例: ≥20 个
- ✅ 性能基准数据: ≥30 个
- ✅ 迭代分析案例: ≥20 个
- ✅ 生成策略数: ≥20 个

### 核心数字
- ✅ 成功率: ≥70% (目标 80%)
- ✅ 平均迭代: ≤10 (目标 7-8)
- ✅ 平均时间: ≤8h (目标 4-5h)
- ✅ vs Backtrader: ≥50× (目标 80+×)
- ✅ vs VectorBT: ≥5× (目标 7×)

### 论文质量
- ✅ 字数: 8000-10000
- ✅ 图表: 8-10 个
- ✅ 表格: 6-8 个
- ✅ 参考文献: 60-70 篇
- ✅ Abstract: 200-250 词
- ✅ Highlights: 5 条 (每条 ≤85 字符)

---

## 🛠️ 核心工具脚本

所有脚本位于项目根目录的 `tools/` 下:

```bash
# 实验脚本
tools/run_search_efficiency_experiment.py    # 搜索效率实验
tools/benchmark_comparison.py                # 性能基准对比
tools/analyze_iteration_patterns.py          # 迭代模式分析
tools/analyze_strategy_diversity.py          # 策略多样性分析

# 论文生成脚本
tools/generate_paper_figures.py              # 生成所有图表
tools/paper_quality_check.py                 # 质量检查
tools/count_paper_words.py                   # 字数统计
```

**注意**: 这些脚本框架在 `ESWA_SUBMISSION_PLAN.md` 中提供, 需要根据项目实际情况实现。

---

## ⚠️ 关键风险与应对

### 风险 1: "样本外 0/6, 过拟合有什么用?"
**预期概率**: 80%

**应对策略**:
- ✅ 前置声明: Abstract 就说 "搜索工具", 不是 "赚钱机器"
- ✅ 类比 AutoML: 不保证测试性能, 但仍有价值
- ✅ 详细讨论: Section 6.2 用 800 词诚实处理

---

### 风险 2: "只是工程实现, 没有算法创新"
**预期概率**: 60%

**应对策略**:
- ✅ 引用 ESWA 近期系统论文 (建立先例)
- ✅ 强调 84× 性能提升是数量级改变
- ✅ 开源价值: 完整可复现系统

---

### 风险 3: "实验规模不够大"
**预期概率**: 50%

**应对策略**:
- ✅ 对比文献: 20+ 案例已经超过多数研究
- ✅ 成本说明: 每个案例 X 小时 + $Y API
- ✅ 承诺未来: Section 6.8 承诺 100+ 案例研究

---

## 📚 推荐学习路径

### 如果你是项目新成员 (0-1 天)
1. 读 `QUICKSTART.md` (15 分钟)
2. 读 `EXECUTION_CHECKLIST.md` Week 1 部分 (30 分钟)
3. 浏览 `ESWA_SUBMISSION_PLAN.md` 目录结构 (15 分钟)
4. 开始执行当前周的任务

---

### 如果你负责实验 (Week 1-4)
1. 精读 `ESWA_SUBMISSION_PLAN.md` Section 5 (实验设计)
2. 参考代码框架实现脚本
3. 在 `EXECUTION_CHECKLIST.md` 中追踪进度
4. 遇到问题查 `QUICKSTART.md` FAQ

---

### 如果你负责写作 (Week 5-12)
1. 精读 `ESWA_SUBMISSION_PLAN.md` Section 6 (论文撰写模板)
2. 先写不依赖实验的部分 (Introduction, Related Work, System Design)
3. 等实验完成后写 Results
4. 参考模板逐段撰写

---

### 如果你负责审稿响应 (投稿后)
1. 精读 `ESWA_SUBMISSION_PLAN.md` Section 9-10 (风险应对 + 审稿预案)
2. 分析每条审稿意见
3. 准备 point-by-point 响应
4. 必要时补充实验

---

## 🔄 文档更新机制

### 实验数据更新
每次实验完成后, 更新 `EXECUTION_CHECKLIST.md`:
- [ ] 标记任务完成 ✓
- [ ] 填写实际数字 (成功率、迭代次数等)
- [ ] 记录遇到的问题和解决方案

### 论文草稿更新
每完成一个 section, 保存到 `sections/`:
```bash
docs/paper_submission/sections/01_introduction.md
docs/paper_submission/sections/02_related_work.md
# ...
```

### 图表更新
所有图表保存到 `figures/`:
```bash
docs/paper_submission/figures/fig1_architecture.pdf
docs/paper_submission/figures/fig2_convergence_curves.pdf
# ...
```

---

## 📞 需要帮助?

### 查找顺序
1. **快速问题**: 先查 `QUICKSTART.md` FAQ
2. **任务细节**: 查 `EXECUTION_CHECKLIST.md` 对应周
3. **深入指导**: 查 `ESWA_SUBMISSION_PLAN.md` 对应章节
4. **官方指南**: 查 ESWA Guide for Authors
5. **团队讨论**: 如果以上都没解决

### 关键联系方式
- **ESWA 投稿系统**: https://www.editorialmanager.com/eswa/
- **ESWA 主页**: https://www.journals.elsevier.com/expert-systems-with-applications
- **Guide for Authors**: https://www.elsevier.com/journals/expert-systems-with-applications/0957-4174/guide-for-authors

---

## ✅ 当前状态

**项目阶段**: 准备启动 (Week 0)

**下一步行动**:
1. [ ] 团队成员阅读 `QUICKSTART.md`
2. [ ] 确认分工 (实验/写作/审校)
3. [ ] 创建工作目录
4. [ ] 开始 Week 1 任务 (搜索效率实验设计)

**预计投稿日期**: _____________ (填写预期日期)

---

## 📝 版本历史

- **v1.0** (2025-09-01): 初始版本
  - 创建完整文档体系
  - 包含 3 个月详细计划
  - 提供代码框架和模板

---

## 🎉 最后的话

这套文档体系旨在帮助团队**高效、系统地完成 ESWA 投稿**。

**核心原则**:
- ✅ **实验优先**: 数据充分才能写好论文
- ✅ **边做边写**: 不要等所有实验做完才动笔
- ✅ **诚实透明**: 样本外问题要主动讨论, 不回避
- ✅ **可复现性**: 所有实验都要可追溯、可重现

**预期结果**:
- 📄 一篇高质量的 SCI 1区论文
- 📊 完整的实验数据和分析
- 💻 开源的系统实现
- 🏆 为量化金融 AI 领域做出贡献

**Let's make it happen!** 🚀

---

**祝投稿顺利!**

有任何问题, 随时查阅文档或团队讨论。
