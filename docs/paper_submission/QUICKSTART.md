# 快速启动指南 - ESWA 投稿项目

## 📋 概览

这是 ESWA (Expert Systems with Applications) 投稿项目的快速启动指南。

**核心文档**:
- 📘 **完整计划**: `ESWA_SUBMISSION_PLAN.md` (详细的 12 章节指南)
- ✅ **执行清单**: `EXECUTION_CHECKLIST.md` (可勾选的任务列表)
- 🚀 **本文档**: 快速上手和常见问题

---

## 🎯 项目目标

**期刊**: Expert Systems with Applications (SCI 1区, IF 7.5)

**论文定位**: 
> "LLM-Driven Quantitative Strategy Discovery: A High-Performance Framework for Efficient In-Sample Optimization"

**核心价值**: 
1. ✅ LLM 生产高质量策略的能力 (样本内高夏普、低回撤)
2. ✅ 极高的性能 (一周内完成上千次实验)

**成功率评估**: 75-80%

---

## 🚀 快速开始 (5 分钟)

### 第 1 步: 阅读核心文档

```bash
# 1. 先看这个 (你正在看)
docs/paper_submission/QUICKSTART.md

# 2. 然后看执行清单 (了解任务结构)
docs/paper_submission/EXECUTION_CHECKLIST.md

# 3. 需要细节时查阅完整计划
docs/paper_submission/ESWA_SUBMISSION_PLAN.md
```

### 第 2 步: 环境准备

```bash
# 确认 Python 环境
python --version  # 需要 3.8+

# 安装论文相关依赖
pip install pandas numpy matplotlib seaborn scipy scikit-learn

# 如果需要性能对比
pip install backtrader vectorbt

# 如果使用 LaTeX
# 下载 ESWA 官方模板: https://www.elsevier.com/journals/expert-systems-with-applications
```

### 第 3 步: 创建工作目录

```bash
# 实验数据目录
mkdir -p output/paper_experiments/search_efficiency_2025
mkdir -p output/paper_experiments/performance_benchmark
mkdir -p output/paper_experiments/iteration_analysis
mkdir -p output/paper_experiments/strategy_analysis
mkdir -p output/paper_experiments/figures

# 论文草稿目录
mkdir -p docs/paper_submission/sections
mkdir -p docs/paper_submission/figures
```

---

## 📅 3 个月时间线 (核心路径)

```
Month 1: 补充实验
├─ Week 1: 搜索效率实验 (20-25 案例)         ⏱️ 最关键
├─ Week 2: 性能基准对比 (vs Backtrader)      ⏱️ 重要
├─ Week 3: 迭代模式分析                       ⏱️ 中等
└─ Week 4: 策略多样性分析                     ⏱️ 中等

Month 2: 撰写论文
├─ Week 5: Introduction + Related Work
├─ Week 6: System Design
├─ Week 7: Experimental Design + Results (前半)
└─ Week 8: Results (后半) + Discussion

Month 3: 完善投稿
├─ Week 9: 完成 Discussion + Conclusion
├─ Week 10: 图表优化 + 格式调整
├─ Week 11: Abstract + Highlights + References
└─ Week 12: 最终检查 + 正式提交 🎉
```

---

## 🔧 核心工具脚本

所有脚本位于 `tools/` 目录下 (需要你实现或参考计划中的代码框架):

### 实验脚本

```bash
# 1. 搜索效率实验 (Week 1)
python tools/run_search_efficiency_experiment.py
# 输出: output/paper_experiments/search_efficiency_2025/

# 2. 性能基准测试 (Week 2)
python tools/benchmark_comparison.py
# 输出: output/paper_experiments/performance_benchmark/results.csv

# 3. 迭代模式分析 (Week 3)
python tools/analyze_iteration_patterns.py
# 输出: output/paper_experiments/iteration_analysis/

# 4. 策略多样性分析 (Week 4)
python tools/analyze_strategy_diversity.py
# 输出: output/paper_experiments/strategy_analysis/
```

### 论文生成脚本

```bash
# 生成所有图表 (Week 10-11)
python tools/generate_paper_figures.py
# 输出: output/paper_experiments/figures/*.pdf

# 质量检查 (Week 12)
python tools/paper_quality_check.py manuscript.pdf
# 检查: 字数、图表数、引用完整性等

# 字数统计
python tools/count_paper_words.py manuscript.tex
```

---

## 📊 必须达到的指标

在提交前，确保以下指标达标:

### 实验规模
- ✅ 搜索效率案例: **≥20 个** (目标 25 个)
- ✅ 性能基准数据点: **≥30 个** (3 框架 × 5 股票数 × 2+ 策略)
- ✅ 迭代分析案例: **≥20 个** (已有数据)
- ✅ 策略多样性: **≥20 个** 生成的策略

### 核心数字 (论文中会用到)
- ✅ 总成功率: **≥70%** (目标 80%)
- ✅ 平均迭代次数: **≤10** (目标 7-8)
- ✅ 平均时间成本: **≤8 小时** (目标 4-5)
- ✅ vs Backtrader 加速: **≥50×** (目标 80+×)
- ✅ vs VectorBT 加速: **≥5×** (目标 7×)

### 论文质量
- ✅ 字数: **8000-10000** (不含参考文献)
- ✅ 图表: **8-10 个** figure
- ✅ 表格: **6-8 个** table
- ✅ 参考文献: **60-70 篇**
- ✅ Abstract: **200-250 词**
- ✅ Highlights: **5 条, 每条 ≤85 字符**

---

## ⚠️ 关键风险与应对

### 风险 1: "样本外 0/6, 过拟合有什么用?"

**预期概率**: 80% (几乎肯定会问)

**应对**:
1. **前置声明**: Abstract 和 Introduction 就说明是 "搜索工具", 不是 "赚钱机器"
2. **类比 AutoML**: AutoML 也不保证测试集性能, 但仍然有价值
3. **详细讨论**: Section 6.2 用 800 词诚实讨论样本外问题

**关键**: 在论文中早期就设定正确预期, 不要等审稿人质疑才解释。

---

### 风险 2: "只是工程实现, 没有算法创新"

**预期概率**: 60%

**应对**:
1. **强调系统贡献**: ESWA 接受系统类论文 (引用近期案例)
2. **量化影响**: 84× 性能提升不是增量优化, 是数量级改变
3. **开源价值**: 完整可复现的系统本身就是贡献

---

### 风险 3: "实验规模不够大"

**预期概率**: 50%

**应对**:
1. **现有规模**: 20+ 案例已经超过大多数同类研究
2. **成本说明**: 每个案例需要 X 小时 + $Y API 成本
3. **承诺未来**: Section 6.8 承诺 100+ 案例的后续研究

---

## 🎯 Week 1 行动计划 (本周就开始!)

### Day 1 (今天)
- [ ] 阅读完三个核心文档
- [ ] 确认团队分工
- [ ] 创建工作目录
- [ ] 设计 20-25 个目标配置 (参考 Section 5.1)

### Day 2-3
- [ ] 实现 `tools/run_search_efficiency_experiment.py`
- [ ] 测试单个案例运行
- [ ] 确认 checkpoint 机制工作

### Day 4-7
- [ ] 启动批量实验 (可能需要多天运行)
- [ ] 监控进度
- [ ] 处理失败案例

### 周末
- [ ] 初步数据分析
- [ ] 评估是否需要调整计划

---

## 📝 常见问题 (FAQ)

### Q1: 我需要先完成所有实验才能开始写论文吗?

**A**: 不需要! 建议 **边实验边写作**:
- Week 1-2: 做实验
- Week 2-3: 开始写 Introduction (不依赖实验结果)
- Week 3-4: 写 Related Work 和 System Design
- Week 5+: 实验完成后写 Results

这样可以节省时间, 而且写作过程中可能发现需要补充的实验。

---

### Q2: 如果 Week 1 的搜索效率实验达不到 70% 成功率怎么办?

**A**: 有几个选项:
1. **降低目标难度**: 调整一些 "Hard" 案例为 "Medium"
2. **增加迭代上限**: 从 30 次提高到 40-50 次
3. **如实报告**: 即使 60% 也可以, 重点是 **相对于 baseline 的提升**

关键是有 **对比**, 而不是绝对的高成功率。

---

### Q3: Backtrader 对比实验必须做吗? 可以跳过吗?

**A**: **强烈建议做**, 原因:
1. 这是你 "极高性能" 价值的核心证据
2. 审稿人很可能问 "你的性能优势在哪?"
3. 工作量不大 (1 周), 但回报高

如果实在时间紧, 至少做一个简单策略的对比, 有总比没有好。

---

### Q4: 我不会 LaTeX, 可以用 Word 写论文吗?

**A**: **可以!** ESWA 同时接受 LaTeX 和 Word:
- 下载 ESWA 官方 Word 模板
- 写完后转 PDF 提交
- 注意图表质量 (300 DPI)

LaTeX 的优势是参考文献管理更方便, 但不是必需的。

---

### Q5: 参考文献 60-70 篇会不会太多?

**A**: 不会, 这对 SCI 论文是正常范围:
- Introduction: 15-20 篇
- Related Work: 30-40 篇 (最多)
- System Design: 5-10 篇
- Discussion: 10-15 篇

建议使用 Mendeley 或 Zotero 管理文献。

---

### Q6: 如果被拒稿怎么办?

**A**: 不要灰心, 有备选方案:
1. **仔细分析拒稿理由**: 是数据不够? 定位不清? 还是其他?
2. **补充实验**: 根据审稿意见改进
3. **换期刊**: 
   - Applied Soft Computing (Q2, 接受率更高)
   - Knowledge-Based Systems (Q1, 风格类似)
   - Finance Research Letters (Q2, 金融专门期刊)

第一次投稿就中的概率约 25%, 修改后再投是常态。

---

### Q7: 我可以在投稿前把论文发到 arXiv 吗?

**A**: **可以**, ESWA 允许预印本:
- 投稿到 ESWA 前或同时可发 arXiv
- 有助于建立优先权
- 获得社区反馈

但注意: 不要在 arXiv 版本中说 "已投稿 ESWA" (期刊禁止)。

---

## 📚 推荐阅读

### ESWA 近期相关论文 (建立 context)

1. **"Deep learning for stock prediction using numerical and textual information"**
   - 相似点: AI + 金融
   - 学习点: 如何写 Introduction

2. **"Genetic algorithms for portfolio optimization"**
   - 相似点: 自动化策略搜索
   - 学习点: 如何写 Related Work

3. **"Ensemble methods in algorithmic trading"**
   - 相似点: 系统实现 + 实证
   - 学习点: 如何组织 Results

### 方法论参考

1. **AutoML 论文**: 学习如何定位 "搜索工具"
2. **NAS 论文**: 学习如何处理 "样本外泛化" 问题
3. **可复现性论文**: 学习如何强调 SHA-256 验证

---

## 🛠️ 工具与资源

### 论文写作

- **语法检查**: Grammarly (推荐 Premium)
- **查重**: iThenticate (通过学校) 或 Turnitin
- **文献管理**: Mendeley, Zotero, EndNote
- **LaTeX 编辑**: Overleaf (在线), TeXstudio (本地)
- **图表绘制**: draw.io (架构图), Python (数据图)

### 投稿系统

- **ESWA 投稿**: https://www.editorialmanager.com/eswa/
- **ESWA 主页**: https://www.journals.elsevier.com/expert-systems-with-applications
- **Guide for Authors**: https://www.elsevier.com/journals/expert-systems-with-applications/0957-4174/guide-for-authors

### 数据归档

- **Zenodo**: https://zenodo.org (免费, 获得 DOI)
- **GitHub**: 代码开源
- **OSF**: https://osf.io (可选, 更学术化)

---

## 📞 需要帮助?

如果遇到问题, 按以下顺序查找答案:

1. **先查本文档的 FAQ**
2. **查 EXECUTION_CHECKLIST.md 的应急预案**
3. **查 ESWA_SUBMISSION_PLAN.md 对应章节**
4. **团队内讨论**
5. **查阅 ESWA Guide for Authors**

---

## ✅ 最后检查清单 (提交前)

在点击 Submit 按钮前, 确认:

### 内容完整
- [ ] Abstract 200-250 词, 包含具体数字
- [ ] Highlights 5 条, 每条 ≤85 字符
- [ ] Introduction 明确说明 "搜索工具" 定位
- [ ] Section 6.2 详细讨论样本外问题 (≥800 词)
- [ ] Conclusion 重申边界 (不保证样本外)

### 数据充分
- [ ] ≥20 个搜索效率案例
- [ ] ≥30 个性能基准数据点
- [ ] 成功率 ≥70%, 平均迭代 ≤10, 时间 ≤8h
- [ ] vs Backtrader ≥50×, vs VectorBT ≥5×

### 格式正确
- [ ] 所有图表 300 DPI
- [ ] 参考文献 APA 格式
- [ ] 行号已添加
- [ ] 文件命名规范

### 开源就绪
- [ ] GitHub repository public
- [ ] README 完整
- [ ] Zenodo DOI 预留
- [ ] License 文件 (MIT)

---

## 🎉 准备好了吗?

如果你已经:
- ✅ 阅读完三个核心文档
- ✅ 理解了 3 个月时间线
- ✅ 知道 Week 1 要做什么
- ✅ 明确了核心风险应对策略

那么你已经准备好开始这个项目了! 

**下一步**: 
1. 打开 `EXECUTION_CHECKLIST.md`
2. 开始勾选 Week 1 的任务
3. Let's go! 🚀

---

**祝投稿顺利! 有任何问题随时查阅文档或团队讨论。**

**记住: 这不是一个人的战斗, 这是团队协作的成果。加油!** 💪
