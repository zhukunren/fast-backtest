# ESWA 投稿执行检查清单

## 使用说明

这是 `ESWA_SUBMISSION_PLAN.md` 的配套执行清单。每完成一项任务打 ✓，追踪进度。

---

## Month 1: 补充实验 (Week 1-4)

### Week 1: 搜索效率实验

**目标**: 扩展到 20-25 个不同难度的目标配置

- [ ] **Day 1-2**: 设计实验协议
  - [ ] 创建 `experiments/search_efficiency_protocol.json`
  - [ ] 定义 8 个 Easy 目标
  - [ ] 定义 10 个 Medium 目标
  - [ ] 定义 5 个 Hard 目标
  - [ ] 定义 2 个 Very Hard 目标
  - [ ] 验证目标配置的合理性

- [ ] **Day 3-5**: 编写自动化脚本
  - [ ] 实现 `tools/run_search_efficiency_experiment.py`
  - [ ] 添加 checkpoint 机制 (中断恢复)
  - [ ] 添加实时日志记录
  - [ ] 测试单个案例运行

- [ ] **Day 6-7**: 批量运行
  - [ ] 启动批量实验
  - [ ] 监控进度和失败案例
  - [ ] 完成数据收集
  - [ ] 生成初步统计

**交付物**:
- [ ] `output/paper_experiments/search_efficiency_2025/checkpoint.json`
- [ ] `output/paper_experiments/search_efficiency_2025/summary_report.json`
- [ ] 至少 20 个完整案例数据

---

### Week 2: 性能基准对比

**目标**: 与 Backtrader、VectorBT 对比

- [ ] **Day 1-2**: 学习 Backtrader
  - [ ] 阅读官方文档
  - [ ] 实现 1 个测试策略验证理解
  - [ ] 确认数据加载方式一致

- [ ] **Day 3-4**: 翻译策略
  - [ ] 选择 3 个简单策略 (momentum_20d, dual_ma, rsi_reversal)
  - [ ] 实现 Backtrader 版本
  - [ ] 实现 VectorBT 版本
  - [ ] 验证三个版本逻辑一致性 (相同买卖信号)

- [ ] **Day 5**: 编写基准测试脚本
  - [ ] 实现 `tools/benchmark_comparison.py`
  - [ ] 添加内存监控
  - [ ] 添加重复测量 (3次取中位数)

- [ ] **Day 6-7**: 运行基准测试
  - [ ] 测试 5 个股票数配置 [100, 500, 1000, 2000, 3000]
  - [ ] 每个配置 3 次重复
  - [ ] 记录执行时间和内存峰值
  - [ ] 生成性能对比表

**交付物**:
- [ ] `output/paper_experiments/performance_benchmark/results.csv`
- [ ] 至少 45 个数据点 (3 frameworks × 5 stocks × 3 strategies)

---

### Week 3: 迭代模式分析

**目标**: 分析已有案例的 LLM 迭代模式

- [ ] **Day 1-2**: 数据提取
  - [ ] 从 22 轮纵向案例提取迭代轨迹
  - [ ] 从 6 任务前瞻案例提取迭代轨迹
  - [ ] 提取每次迭代的 diff 和状态

- [ ] **Day 3-4**: 分类分析
  - [ ] 实现 `classify_modification_type()` 函数
  - [ ] 统计修改类型分布
  - [ ] 分析收敛模式 (快速/中等/慢速)
  - [ ] 统计 Invalid vs Unmet 比例

- [ ] **Day 5-7**: 可视化
  - [ ] 实现 `tools/analyze_iteration_patterns.py`
  - [ ] 生成修改类型饼图
  - [ ] 生成收敛速度分布直方图
  - [ ] 选择 3-4 个典型收敛曲线
  - [ ] 生成状态分布堆叠柱状图

**交付物**:
- [ ] `output/paper_experiments/iteration_analysis/summary.json`
- [ ] `output/paper_experiments/iteration_analysis/iteration_pattern_analysis.pdf`

---

### Week 4: 策略质量与多样性分析

**目标**: 分析生成策略的特征

- [ ] **Day 1-3**: 特征提取
  - [ ] 实现 `extract_strategy_features()` 函数
  - [ ] 提取技术指标使用 (MA, RSI, MACD, Volume, Bollinger...)
  - [ ] 提取复杂度指标 (条件数, 嵌套深度, 代码行数)
  - [ ] 提取参数数量

- [ ] **Day 4-5**: 多样性分析
  - [ ] 实现 t-SNE 降维可视化
  - [ ] K-means 聚类分析 (k=5)
  - [ ] 生成特征使用热图

- [ ] **Day 6-7**: 质量统计
  - [ ] 统计样本内指标分布 (Sharpe, DD, WR)
  - [ ] 生成箱线图
  - [ ] 与文献基准对比

**交付物**:
- [ ] `output/paper_experiments/strategy_analysis/diversity_summary.json`
- [ ] `output/paper_experiments/strategy_analysis/strategy_diversity.pdf`

**Week 1-4 总结检查点**:
- [ ] 所有实验数据收集完毕
- [ ] 核心统计数字确定:
  - [ ] 总成功率: _____% 
  - [ ] 平均迭代次数: _____ 
  - [ ] vs Backtrader 加速比: _____×
- [ ] 决策: 是否需要补充实验? □ 是 / □ 否

---

## Month 2: 撰写论文 (Week 5-8)

### Week 5: Introduction + Related Work

- [ ] **Introduction (2000 词)**
  - [ ] Day 1: 1.1 背景与动机 (500词)
    - [ ] 量化投资增长趋势
    - [ ] 策略开发核心挑战
    - [ ] LLM 突破与应用潜力
  
  - [ ] Day 2: 1.2 研究差距 + 1.3 研究问题 (500词)
    - [ ] Gap 1: LLM 不理解金融约束
    - [ ] Gap 2: 传统回测性能瓶颈
    - [ ] Gap 3: 缺乏闭环方法论
    - [ ] RQ1-3 明确表述
  
  - [ ] Day 3: 1.4 核心贡献 (500词)
    - [ ] C1: 系统设计
    - [ ] C2: 实证验证
    - [ ] C3: 方法论洞察
    - [ ] 边界声明 (不保证样本外)
  
  - [ ] Day 4: 1.5 论文结构 + 整体润色
  
  - [ ] Day 5: 内部 review (找 2-3 人审阅)

- [ ] **Related Work (3000 词)**
  - [ ] Day 6: 2.1 LLM for Code Generation (700词)
    - [ ] Codex, GPT-4, AlphaCode
    - [ ] 金融领域应用现状
    - [ ] 迭代修复机制
  
  - [ ] Day 6: 2.2 Quantitative Trading Systems (800词)
    - [ ] Backtrader, Zipline 等传统框架
    - [ ] VectorBT 等向量化工具
    - [ ] 商业系统概览
  
  - [ ] Day 7: 2.3 Automated Strategy Discovery (700词)
    - [ ] 遗传算法 & 进化计算
    - [ ] 强化学习方法
    - [ ] AutoML 在金融中的应用
  
  - [ ] Day 7: 2.4 Reproducibility + 2.5 Gap Summary (800词)
    - [ ] 金融研究可复现性危机
    - [ ] 数据版本控制方法
    - [ ] 研究差距总结表格

**交付物**:
- [ ] `docs/paper_submission/sections/01_introduction.md`
- [ ] `docs/paper_submission/sections/02_related_work.md`

---

### Week 6: System Design

- [ ] **System Architecture (4000 词)**
  - [ ] Day 1: 3.1 Overview + 架构图 (500词)
    - [ ] 绘制系统架构图 (建议用 draw.io 或 diagrams 库)
    - [ ] 核心设计原则阐述
  
  - [ ] Day 2: 3.2 LLM Integration Layer (1000词)
    - [ ] Prompt engineering 策略
    - [ ] 迭代协议 (Invalid/Unmet/Passed)
    - [ ] 结构化反馈机制
  
  - [ ] Day 3-4: 3.3 Panel-Native Engine (1500词) ⭐
    - [ ] Motivation (传统方法问题)
    - [ ] Panel-Native 架构设计
    - [ ] A-share 市场语义建模 (T+1, 涨跌停, 停牌, 交易成本)
    - [ ] 性能优化技术
  
  - [ ] Day 5: 3.4 Reproducibility Infrastructure (1000词)
    - [ ] SHA-256 内容寻址
    - [ ] 不可变快照协议
    - [ ] 审计轨迹设计
  
  - [ ] Day 6-7: 整体润色 + 技术审校

**交付物**:
- [ ] `docs/paper_submission/sections/03_system_design.md`
- [ ] `docs/paper_submission/figures/fig1_architecture.pdf` (手工绘制)

---

### Week 7: Experimental Design + Results (前半)

- [ ] **Experimental Design (1500 词)**
  - [ ] Day 1: 4.1-4.3 (800词)
    - [ ] 重申研究问题
    - [ ] 数据集描述 (A-share, 2015-2025, SHA-256)
    - [ ] 目标配置表格
  
  - [ ] Day 2: 4.4-4.6 (700词)
    - [ ] 评估指标定义
    - [ ] Baseline 说明
    - [ ] 实验设置细节

- [ ] **Results - RQ1 (1200 词)**
  - [ ] Day 3: 5.1.1 Overall Success Rate (400词)
    - [ ] 汇总统计表 (Table 5)
    - [ ] 按难度分组结果
  
  - [ ] Day 4: 5.1.2 Convergence Patterns (400词)
    - [ ] 典型收敛曲线 (Figure 8)
    - [ ] 快速/渐进/困难案例分析
  
  - [ ] Day 5: 5.1.3-5.1.4 (400词)
    - [ ] 迭代分解 (Figure 9)
    - [ ] Baseline 对比 (如果有)

- [ ] **生成对应图表**
  - [ ] Day 6-7: 
    - [ ] Table 5: Search Efficiency Summary
    - [ ] Figure 8: Convergence Curves
    - [ ] Figure 9: State Distribution

**交付物**:
- [ ] `docs/paper_submission/sections/04_experimental_design.md`
- [ ] `docs/paper_submission/sections/05a_results_rq1.md`

---

### Week 8: Results (后半) + Discussion 开头

- [ ] **Results - RQ2 & RQ3 (1800 词)**
  - [ ] Day 1: 5.2 RQ2: Performance (1000词)
    - [ ] 执行时间扩展性 (Table 7, Figure 10)
    - [ ] 内存效率 (Figure 11)
    - [ ] 吞吐量分析 (Table 8)
  
  - [ ] Day 2: 5.3 RQ3: Quality & Diversity (1000词)
    - [ ] 样本内指标分布 (Figure 12, Table 9)
    - [ ] 特征使用模式 (Figure 13)
    - [ ] 复杂度分析 (Figure 14)
    - [ ] 聚类分析 (Figure 15)

- [ ] **Discussion (前1500词)**
  - [ ] Day 3: 6.1 Key Findings Recap (300词)
    - [ ] RQ1-3 答案总结
  
  - [ ] Day 4-5: 6.2 Out-of-Sample Generalization (800词) ⚠️
    - [ ] 诚实承认 0/6 封存验证
    - [ ] 解释为什么工具仍有价值
    - [ ] 类比 AutoML, NAS
    - [ ] 防过拟合方向
  
  - [ ] Day 6: 6.3 Human-in-the-Loop (400词)
    - [ ] 监督必要性
    - [ ] 关键监督点

- [ ] **生成所有剩余图表**
  - [ ] Day 7:
    - [ ] Figure 10-15 (RQ2-3)
    - [ ] Table 7-9

**交付物**:
- [ ] `docs/paper_submission/sections/05b_results_rq2_rq3.md`
- [ ] `docs/paper_submission/sections/06_discussion.md`
- [ ] 所有图表 PDF 文件

**Week 5-8 总结检查点**:
- [ ] 论文主体完成 (Intro-Results)
- [ ] 核心图表生成 (9 figures)
- [ ] 初稿字数: _____ 词 (目标 8000-10000)
- [ ] 决策: 是否需要调整结构? □ 是 / □ 否

---

## Month 3: 完善论文 + 投稿准备 (Week 9-12)

### Week 9: 完成 Discussion + Conclusion

- [ ] **Discussion (后1500词)**
  - [ ] Day 1: 6.4 Comparison with Alternatives (500词)
    - [ ] 方法对比表格 (GA, RL, AutoML, LLM)
    - [ ] LLM 优势分析
  
  - [ ] Day 2: 6.5-6.6 (700词)
    - [ ] Limitations (5-6 条)
    - [ ] Threats to Validity
  
  - [ ] Day 3: 6.7-6.8 (600词)
    - [ ] Ethical Considerations
    - [ ] Future Work (6 个方向)

- [ ] **Conclusion (600 词)**
  - [ ] Day 4:
    - [ ] Summary
    - [ ] Contributions Recap
    - [ ] Practical Impact
    - [ ] Boundary Statement
    - [ ] Closing Remark

- [ ] **内部 Review**
  - [ ] Day 5: 自己通读全文 (大声朗读)
  - [ ] Day 6-7: 团队成员通读并反馈

**交付物**:
- [ ] 完整论文草稿 (Abstract-Conclusion)

---

### Week 10: 图表优化 + 格式调整

- [ ] **图表质量检查**
  - [ ] Day 1-2:
    - [ ] 所有图调整为 300 DPI
    - [ ] 字体统一为 Arial, ≥8pt
    - [ ] 格式转为 PDF/TIFF
    - [ ] 配色检查 (色盲友好)
    - [ ] 标题位置 (图下, 表上)

- [ ] **ESWA 格式调整**
  - [ ] Day 3:
    - [ ] 下载官方模板
    - [ ] 确认使用 LaTeX 还是 Word
  
  - [ ] Day 4:
    - [ ] 套用 ESWA 模板
    - [ ] 调整页边距、行距
  
  - [ ] Day 5:
    - [ ] 参考文献格式 (APA style)
    - [ ] 使用 BibTeX 或 Mendeley

- [ ] **完整性检查**
  - [ ] Day 6:
    - [ ] 所有图表在文中引用 ✓
    - [ ] 所有缩写首次定义 ✓
    - [ ] 表格编号连续 ✓
    - [ ] 图片编号连续 ✓
  
  - [ ] Day 7:
    - [ ] 添加行号 (审稿阶段需要)
    - [ ] 生成 PDF

**交付物**:
- [ ] `manuscript.pdf` (符合 ESWA 格式)
- [ ] `figures/` 文件夹 (所有图表 300 DPI)

---

### Week 11: Abstract + Highlights + References

- [ ] **Abstract (200-250 词)**
  - [ ] Day 1: 初稿
    - [ ] Background (2-3 句)
    - [ ] Gap (1-2 句)
    - [ ] Contribution (3-4 句)
    - [ ] Method (1-2 句)
    - [ ] Results (2-3 句, 包含具体数字)
    - [ ] Conclusion (1-2 句, 明确边界)
  
  - [ ] Day 2: 多次迭代润色
    - [ ] 字数精确控制
    - [ ] 每句话信息密度最大化

- [ ] **Highlights (5 条)**
  - [ ] Day 3:
    - [ ] 提炼 5 个最核心贡献
    - [ ] 每条≤85字符 (严格)
    - [ ] 每条包含量化数字
    - [ ] 用主动语态

- [ ] **References (60-70 篇)**
  - [ ] Day 4-5: 补齐所有引用
    - [ ] LLM & Code Generation: 12篇 ✓
    - [ ] Trading & Backtesting: 15篇 ✓
    - [ ] AutoML & Search: 12篇 ✓
    - [ ] Financial ML: 10篇 ✓
    - [ ] Reproducibility: 8篇 ✓
    - [ ] ESWA 近期相关: 8篇 ✓

- [ ] **Graphical Abstract**
  - [ ] Day 6:
    - [ ] 设计单张图视觉摘要
    - [ ] 展示: Objective → LLM → Backtest → Iteration
    - [ ] 尺寸: 宽度 ≤ 10cm

- [ ] **完整性检查**
  - [ ] Day 7:
    - [ ] 运行 `python tools/paper_quality_check.py`
    - [ ] 修复所有报告的问题

**交付物**:
- [ ] `abstract.md` (最终版本)
- [ ] `highlights.txt`
- [ ] `references.bib` (60-70 篇)
- [ ] `graphical_abstract.pdf`

---

### Week 12: 最终检查 + 提交

- [ ] **质量终审**
  - [ ] Day 1: 全文通读
    - [ ] 大声朗读检查流畅性
    - [ ] 检查逻辑连贯性
  
  - [ ] Day 2: 查重检查
    - [ ] 使用 iThenticate 或 Turnitin
    - [ ] 重复率目标 <15%
  
  - [ ] Day 3: 数据一致性检查
    - [ ] 表格数字 vs 文中引用 ✓
    - [ ] 图表编号 vs 文中引用 ✓
    - [ ] Abstract 数字 vs Results 数字 ✓

- [ ] **准备补充材料**
  - [ ] Day 4:
    - [ ] Code availability statement
    - [ ] Data availability statement
    - [ ] CRediT authorship contribution
    - [ ] Competing interest declaration

- [ ] **Cover Letter**
  - [ ] Day 5:
    - [ ] 撰写 Cover Letter (1页)
    - [ ] 强调 gap, contribution
    - [ ] 说明为什么适合 ESWA

- [ ] **提交前终极检查**
  - [ ] Day 6: 对照 ESWA Guide for Authors
    - [ ] Title page 信息完整 ✓
    - [ ] Author affiliations 正确 ✓
    - [ ] Corresponding author 标注 ✓
    - [ ] Keywords 4-6 个 ✓
    - [ ] Highlights 5 条 ✓
    - [ ] Figures 300 DPI ✓
    - [ ] References APA style ✓
    - [ ] Line numbers 添加 ✓
    - [ ] 文件命名规范 ✓

- [ ] **正式提交**
  - [ ] Day 7:
    - [ ] 登录 Editorial Manager
    - [ ] 上传 manuscript.pdf
    - [ ] 上传所有 figures
    - [ ] 上传 cover_letter.pdf
    - [ ] 填写元数据
    - [ ] 提交 suggested reviewers (可选)
    - [ ] 最终确认
    - [ ] **点击 Submit!** 🚀

**交付物**:
- [ ] Editorial Manager 提交成功截图
- [ ] Manuscript ID: _____________
- [ ] 提交日期: _____________

---

## 投稿后追踪

### 状态监控

- [ ] **初审阶段 (2-4周)**
  - [ ] 收到确认邮件
  - [ ] 状态: "With Editor"
  - [ ] 日期: _____________

- [ ] **外审阶段 (6-12周)**
  - [ ] 状态变为: "Under Review"
  - [ ] 日期: _____________
  - [ ] 预期外审完成: _____________

- [ ] **决定通知**
  - [ ] 收到决定邮件
  - [ ] 决定: □ Accept / □ Minor Revision / □ Major Revision / □ Reject
  - [ ] 日期: _____________

### Major Revision 应对 (如果适用)

- [ ] **分析审稿意见**
  - [ ] 列出所有 comments
  - [ ] 按重要性排序
  - [ ] 评估所需工作量

- [ ] **补充实验** (如果要求)
  - [ ] 实验1: _____________
  - [ ] 实验2: _____________
  - [ ] 实验3: _____________

- [ ] **修改论文**
  - [ ] 逐条回复审稿意见
  - [ ] 修改文稿
  - [ ] 高亮修改部分

- [ ] **重新提交**
  - [ ] 上传 revised manuscript
  - [ ] 上传 response to reviewers
  - [ ] 上传 track-changes version
  - [ ] 提交日期: _____________

---

## 应急预案

### 如果遇到以下情况:

**实验数据不足**:
- [ ] 优先级1: 先通过 `eswa_protocol_audit.py`，确认 objectives、PIT、universe 和 hash 完整
- [ ] 优先级2: E1/E2 matched-budget search efficiency
- [ ] 优先级3: E3 ablation、E4 OOS 和 E7 trajectory analysis
- [ ] Random / Evolutionary baseline 是否纳入必须在 protocol freeze 前固定，不能看结果后决定

**时间不够**:
- [ ] 核心路径: E1 + E2 + E3 + E4 + E7；objective 数量和 replicates 由功效分析固定
- [ ] 可延后: E5 walk-forward、E6 scalability、E8 multi-LLM，以及 graphical abstract
- [ ] 不得用少量案例、未经匹配的性能数字或历史 SoftwareX 结果替代核心证据

**审稿被拒**:
- [ ] 仔细分析拒稿理由
- [ ] 补充实验
- [ ] 考虑备选期刊:
  - [ ] Applied Soft Computing (Q2)
  - [ ] Knowledge-Based Systems (Q1)
  - [ ] Finance Research Letters (Q2)

---

## 最终确认

**在提交前，确认以下所有项目打 ✓**:

### 论文质量
- [ ] 字数: 8000-10000 (不含参考文献)
- [ ] 图表数: 8-10 个
- [ ] 表格数: 6-8 个
- [ ] 参考文献: 60-70 篇
- [ ] Abstract: 200-250 词
- [ ] Highlights: 5 条, 每条 ≤85 字符

### 实验完整性
- [ ] 搜索效率: objectives、replicates、budget 和 primary endpoint 已由 formal protocol 固定
- [ ] 数据治理: PIT snapshot、历史 universe、成本、T+1 和 OOS freeze 已通过审计
- [ ] 迭代分析: 修改类型分布 + 收敛模式
- [ ] 统计分析: paired effect size、95% CI、power 和 multiple-comparison strategy 已冻结
- [ ] 性能/多样性分析: 仅在预注册并完成同口径测量后纳入

### 核心数字
- [ ] Success@Budget: 由 formal 结果脚本填充，不预设方向或阈值
- [ ] Objective Gap / Best Objective: 由统一指标脚本填充，跨 objective 归一化已预注册
- [ ] Search cost: 由 token、wall-clock 和 candidate-evaluation 日志填充
- [ ] OOS retention: 由冻结候选的一次性 OOS 结果填充，不预设必须盈利
- [ ] Benchmark speedup: 只有在外部框架、版本、输入、warm-up 和 workload 全部固定后填充

### 文件清单
- [ ] manuscript.pdf ✓
- [ ] figures/ (所有图表 300 DPI) ✓
- [ ] cover_letter.pdf ✓
- [ ] highlights.txt ✓
- [ ] author_declaration.pdf ✓
- [ ] graphical_abstract.pdf (可选) ✓

### 开源准备
- [ ] GitHub repository public ✓
- [ ] README 完整 ✓
- [ ] Zenodo DOI 预留 ✓
- [ ] License 文件 (MIT) ✓

---

**提交前必须以 formal protocol 和自动化结果脚本为准。**

**预期时间线**:
- 投稿日期: _____________
- 初审通过: _____________ (预计 +2-4 周)
- 外审完成: _____________ (预计 +6-12 周)
- 最终接收: _____________ (预计 +4-8 个月)
