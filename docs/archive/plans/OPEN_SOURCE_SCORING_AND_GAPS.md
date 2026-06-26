# 开源项目评分和差距分析（10 分版，2026-06-04）

本文件保留原始差距分析，并同步 `OPEN_SOURCE_REFACTOR_PLAN_2026-06-04.md` v3.0 的 10 分执行口径：原计划约 7.2/10，完整执行 10 分版后发布前评分目标为 10/10。10 分的关键变化不是增加更多装饰功能，而是补齐公开仓库边界、依赖分层、先门面后搬家、Beta 验证、性能证据和安全审计。

## 评分标准（业界共识 2025）

根据 [OpenSSF 评估指南](https://best.openssf.org/Concise-Guide-for-Evaluating-Open-Source-Software) 和 [MCP 生态系统最佳实践](https://gist.github.com/NathanNorman/0b4214e89c87be58c036e26932cdba57)，开源项目评价维度：

| 维度 | 权重 | 子维度 |
|------|------|--------|
| **用户体验** | 25% | 安装便捷性、快速开始、API 简洁度 |
| **文档质量** | 20% | README、教程、API 参考、架构文档 |
| **技术基础设施** | 20% | CI/CD、测试覆盖、类型注解、代码质量 |
| **项目健康度** | 15% | 活跃维护、社区参与、发布节奏 |
| **安全与合规** | 10% | 许可证、安全披露、依赖审计 |
| **差异化价值** | 10% | 技术创新、性能优势、领域专精 |

注：GitHub Stars 不作为主要指标，只是"注意力"信号。

## 原计划实施后评分：7.2/10

### 1. 用户体验：8/10 (权重 25% → 2.0)

**做得好**：
- ✅ 已启动 `src/jshs` alpha 公开 API：`Backtest(strategy, data).run()`
- ✅ 已有 quickstart、custom strategy、cross-sectional rank 三个 examples
- ✅ 已有 synthetic 离线 sample data
- ✅ 已有初始 `python -m jshs.doctor` 环境检查入口
- ✅ 已有本地 installed-wheel smoke，验证 examples 使用已安装 wheel

**缺失**：
- ❌ 尚未完成 PyPI/TestPyPI 或外部 clean environment 安装验收
- ❌ 尚未完成 notebooks 和更完整的 sample data release 校验
- ❌ 没有 Web Playground（对比：Zipline/Backtrader 有在线体验）
- ❌ 没有 Jupyter Notebook 教程（快速试验场景）

### 2. 文档质量：7/10 (权重 20% → 1.4)

**做得好**：
- ✅ 重写的用户友好 README
- ✅ 已有内部 README 和架构文档基础
- ✅ architecture.md（内部实现说明）

**缺失**：
- ❌ 没有交互式文档站点（MkDocs/Docusaurus）
- ❌ FAQ / troubleshooting 仍是 alpha 草案，尚未经过外部用户反馈校准
- ❌ 没有文档站点导航和链接检查
- ❌ 没有迁移指南（从其他框架迁移）
- ❌ 没有性能调优指南
- ❌ API Reference 是"生成或手写"（不确定）

### 3. 技术基础设施：9/10 (权重 20% → 1.8)

**做得好**：
- ✅ 已有 pytest、offline smoke、perf smoke 和 hotpath smoke
- ✅ 主项目有较完整的回归入口
- ✅ 已有 public package CI workflow 骨架和 release-surface audit 测试

**缺失**：
- ❌ 公开包 CI 尚未在公开仓库托管环境跑绿
- ❌ 没有公开包 ruff + mypy + coverage 门禁强制阈值
- ❌ 没有代码覆盖率徽章（codecov.io）
- ❌ 没有性能回归检测（benchmark CI）

### 4. 项目健康度：6/10 (权重 15% → 0.9)

**做得好**：
- ✅ 已有内部工程文档和固定回归入口
- ✅ 已有 CHANGELOG.md / CONTRIBUTING.md / Issue 模板 / PR 模板 / ROADMAP.md

**缺失**：
- ❌ Roadmap 仍是 alpha 草案，尚未经过公开仓库和 Beta 反馈校准
- ❌ 没有社区支持渠道（Discord/Discussions）
- ❌ 没有贡献者指南的实际示例
- ❌ 没有 "Good First Issue" 标签策略
- ❌ 没有发布节奏承诺（多久一个版本）

### 5. 安全与合规：8/10 (权重 10% → 0.8)

**做得好**：
- ✅ 已移除源码内 TuShare token / MySQL 密码默认值
- ✅ 已增加 agent 工具目录边界测试
- ✅ 已有 MIT LICENSE、SECURITY.md、CODE_OF_CONDUCT.md 和 release-surface audit

**缺失**：
- ❌ Dependabot 只有配置骨架，尚未在公开仓库中跑出告警/修复闭环
- ❌ 没有完整 secret scan、SBOM 和第三方漏洞扫描证据
- ❌ 没有 SBOM（Software Bill of Materials）

### 6. 差异化价值：7/10 (权重 10% → 0.7)

**做得好**：
- ✅ 性能优先（5000 股 × 3000 天 < 10s）
- ✅ 横截面策略支持（`build_panel_features`）
- ✅ A 股日线专精

**缺失**：
- ❌ 没有性能对比基准（vs Zipline/Backtrader/自研）
- ❌ 没有真实案例研究（Case Study）
- ❌ 没有学术引用或研究报告支持

**总分计算**：2.0 + 1.4 + 1.8 + 0.9 + 0.8 + 0.7 = **7.2/10**

---

## 达到 10 分的关键差距

### Critical Gap 1：交互体验不足

**问题**：用户需要"看到"效果才会信任项目

**行业标杆**：
- Streamlit：首页就是交互 Demo
- Gradio：Web UI 展示模型
- Zipline：Jupyter Notebook 教程

**对于回测框架**：
- Backtrader 提供在线可视化
- QuantConnect 提供 Web IDE

### Critical Gap 2：社区机制缺失

**问题**：0.1.0 发布后用户去哪里提问？

**行业标杆**：
- FastAPI：Discord + GitHub Discussions
- Pandas：Discourse 论坛
- Scikit-learn：Gitter + Mailing List

### Critical Gap 3：缺少"Aha Moment"

**问题**：用户看完 quickstart 不觉得"这比其他框架好"

**对标项目的 Aha Moment**：
- FastAPI：`@app.get("/")` 一行写接口
- Streamlit：`st.write()` 自动变 Web 应用
- 你的项目：需要一个让用户"wow"的瞬间

---

## 改进后的 10 分计划补充

### Phase 2.5：适配验证

**目标**：该阶段原用于验证适配层可行性。

**任务**：
- 写 50 行原型 `Backtest` 类
- 硬编码从简单参数到 `cfg/spec/execution_policy` 的转换
- 跑通一个最小示例
- 测量适配层性能开销（< 100ms）

**验收**：
```python
# 原型可运行
bt = Backtest(strategy=DemoStrategy(), data=sample_df, cash=100000)
result = bt.run()
assert result.metrics['total_return'] > 0
```

**工期**：2-3 天

### 新增 Phase 3.5：交互体验层

**目标**：让用户"看到"回测效果

**任务**：

1. **Jupyter Notebook 教程**（优先级最高）
   ```
   examples/notebooks/
     01_quickstart.ipynb
     02_custom_strategy.ipynb
     03_cross_sectional_rank.ipynb
   ```
   - 包含内联图表（`result.plot()` 输出）
   - 可在 GitHub/Colab 直接预览

2. **result.plot() 增强**
   ```python
   result.plot(
       mode='interactive',  # Plotly 交互图
       save='output.html'   # 可分享的 HTML
   )
   ```

3. **可选：Streamlit Demo**
   ```
   examples/streamlit_demo/
     app.py  # 20 行 Streamlit 应用
   ```
   - 部署到 Streamlit Cloud（免费）
   - README 放链接："Try it online"

**验收**：
```powershell
jupyter nbconvert --execute examples/notebooks/01_quickstart.ipynb
python examples/streamlit_demo/app.py
```

**工期**：1 周

### 新增 Phase 5.5：社区基础设施

**目标**：用户知道去哪里寻求帮助

**任务**：

1. **GitHub Discussions**
   - 启用 Discussions 功能
   - 创建分区：Q&A / Ideas / Show and Tell
   - 写欢迎帖和社区指南

2. **FAQ 文档**
   ```markdown
   docs/faq.md
   - 为什么选择这个框架而不是 Zipline？
   - 如何处理停牌数据？
   - 如何接入实时行情？
   - 性能优化建议？
   ```

3. **Troubleshooting 指南**
   ```markdown
   docs/troubleshooting.md
   - 常见错误和解决方案
   - 环境检查清单
   - 日志收集方法
   ```

4. **ROADMAP.md**
   ```markdown
   ## 2026 Q3
   - [ ] 分钟级回测支持
   - [ ] 实盘接口适配器
   
   ## 2026 Q4
   - [ ] 多因子组合优化
   - [ ] 风险归因分析
   ```

**工期**：0.5 周

### 新增 Phase 6.5：差异化展示

**目标**：证明项目的独特价值

**任务**：

1. **性能基准对比**
   ```
   benchmarks/
     comparison.md          # vs Zipline/Backtrader
     benchmark_results.csv  # 实测数据
     plot_comparison.py     # 生成对比图
   ```
   - 对比维度：速度、内存、API 简洁度
   - 写进 README："3x faster than Zipline"

2. **案例研究**
   ```
   examples/case_studies/
     momentum_strategy.md   # 完整策略开发流程
     results/               # 净值曲线、回撤图
   ```
   - 真实策略从构思到回测的完整过程
   - 展示横截面排名的独特能力

3. **技术亮点文档**
   ```markdown
   docs/technical_highlights.md
   - 为什么快：Parquet L2 缓存 + Panel 预计算
   - 横截面策略：避免未来函数的设计
   - 内存优化：共享价格框架
   ```

**工期**：1 周

### 新增 Phase 7：Beta 用户计划

**目标**：外部验证前收集反馈

**任务**：

1. **招募 Beta 用户**
   - 目标：5-10 个真实用户
   - 渠道：量化社区、知乎、Reddit

2. **反馈收集**
   ```
   - 安装体验（记录安装时间、错误）
   - API 直觉度（哪些概念难理解）
   - 文档缺失（卡在哪里）
   - 功能优先级（最需要什么）
   ```

3. **迭代优化**
   - 根据反馈修复 Top 3 问题
   - 补充 Top 3 缺失文档

**验收标准**：
- 5 个用户中至少 4 个能在 30 分钟内跑通自定义策略
- 收集至少 10 条可执行的改进建议

**工期**：1 周

---

## 完整时间规划（10 分目标）

| Phase | 原计划 | 新增任务 | 总工期 | 累计 |
|-------|--------|---------|--------|------|
| Phase 0 | 0.5 周 | - | 0.5 周 | 0.5 周 |
| Phase 1 | 1 周 | - | 1 周 | 1.5 周 |
| **Phase 2.5** | - | **0.5 周** | **0.5 周** | **2 周** |
| Phase 2 | 2 周 | - | 2 周 | 4 周 |
| Phase 3 | 1 周 | - | 1 周 | 5 周 |
| **Phase 3.5** | - | **1 周** | **1 周** | **6 周** |
| Phase 4 | 1 周 | - | 1 周 | 7 周 |
| Phase 5 | 1 周 | - | 1 周 | 8 周 |
| **Phase 5.5** | - | **0.5 周** | **0.5 周** | **8.5 周** |
| Phase 6 | 1 周 | - | 1 周 | 9.5 周 |
| **Phase 6.5** | - | **1 周** | **1 周** | **10.5 周** |
| **Phase 7** | - | **1 周** | **1 周** | **11.5 周** |

**总工期**：11.5 周（约 3 个月）

**安全预算**：14 周（预留 20% 缓冲）

---

## 10 分评分预测

实施 `OPEN_SOURCE_REFACTOR_PLAN_2026-06-04.md` v3.0 后，发布前预期评分：

| 维度 | 改进前 | 改进后 | 提升 |
|------|--------|--------|------|
| 用户体验 | 8/10 | **10/10** | `jshs` API、离线 examples、Notebook、`jshs.doctor`、结果可视化 |
| 文档质量 | 7/10 | **10/10** | README、文档站、API reference、FAQ、Troubleshooting、数据/迁移指南 |
| 技术基础设施 | 9/10 | **10/10** | CI 矩阵、ruff、mypy、coverage、examples/docs build、benchmark workflow |
| 项目健康度 | 6/10 | **10/10** | Discussions、Roadmap、Issue/PR 模板、Beta 反馈、发布节奏承诺 |
| 安全与合规 | 8/10 | **10/10** | LICENSE、SECURITY、secret scan、依赖扫描、package 审计、SBOM 推荐 |
| 差异化价值 | 7/10 | **10/10** | 可复现性能基准、A 股日线专精、横截面案例、技术亮点文档 |

**加权总分**：(10×0.25) + (10×0.20) + (10×0.20) + (10×0.15) + (10×0.10) + (10×0.10) = **10/10**

---

## 优先级排序（如果时间有限）

### Must Have（必须做，否则 < 8 分）
1. Phase 0-1：冻结、审计、公开包骨架
2. Phase 2.5：适配层验证（避免 Phase 2 失败）
3. Phase 2：薄门面适配现有引擎
4. Phase 3：离线 examples 和 sample data
5. Phase 4：内部收口，公开包不暴露旧顶层模块
6. Phase 5-6：基础文档、CI 和发布

### Should Have（应该做，达到 9 分）
7. Phase 3.5：Jupyter Notebook 教程和 `jshs.doctor`
8. Phase 5.5：FAQ、Troubleshooting、GitHub Discussions
9. Phase 6.5：性能对比（差异化证明）

### 10 分门槛
10. Phase 7：Beta 用户计划（外部验证）
11. Streamlit Demo 或在线 demo（二选一）
12. 至少 1 个完整案例研究和可复现性能报告

---

## 关键成功指标（KPI）

开源 3 个月后应达到：

| 指标 | 目标 | 衡量标准 |
|------|------|---------|
| GitHub Stars | 200+ | 注意力信号 |
| 真实用户 | 50+ | 非 fork/star，有 Issues/Discussions |
| PyPI 下载量 | 1000+/月 | 真实使用 |
| Issues 响应时间 | < 24h | 项目活跃度 |
| 文档访问量 | 500+/月 | 用户参与度 |
| PR 贡献者 | 3+ | 社区健康度 |

---

## 风险与缓解

### 风险 1：Phase 2 适配层失败
**概率**：30%  
**影响**：项目延期 2-4 周  
**缓解**：Phase 2.5 提前验证

### 风险 2：Beta 用户反馈负面
**概率**：20%  
**影响**：需要重做 API/文档  
**缓解**：Phase 7 在正式发布前执行

### 风险 3：性能对比输给竞品
**概率**：15%  
**影响**：差异化价值丧失  
**缓解**：Phase 6.5 前确认性能优势真实存在

### 风险 4：维护者精力不足
**概率**：40%（最大风险）  
**影响**：项目健康度评分低  
**缓解**：
- 设定可持续的发布节奏（每季度一版）
- 使用 GitHub Actions 自动化重复工作
- 建立"Good First Issue"吸引贡献者
