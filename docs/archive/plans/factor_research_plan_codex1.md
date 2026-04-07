# Factor Research Improvement Plan (Codex v1)

## 0. 文档目的

本计划用于把当前项目从“工程成熟”提升到“可投稿高水平期刊（目标 1 区）”的研究状态。  
核心目标不是增加功能数量，而是补齐**方法创新性、实验可证伪性、统计可信度、复现完备性**。

适用范围（本轮）：`app/ backtest/ core/ data/ indicators/ strategies/ tests/ tools/ docs`  
暂不依赖 `ai/` 与 `web/` 目录实现。

---

## 1. 研究主线与创新定位

## 1.1 主创新（必须完成）

**约束感知的因子策略搜索（Constraint-Aware Factor Search）**

把研究问题明确为：

> 在固定计算预算下，如何提高“满足收益/回撤/夏普约束的策略命中率”，并保证 OOS 稳定性。

方法拆成 3 个可检验模块：

1. **可行性预测器（Feasibility Estimator）**
- 输入：策略结构特征、历史回测摘要、约束文本结构化结果。
- 输出：`P(strategy meets constraints)`。

2. **多样性重排（Diversity-aware Rerank）**
- 在候选排序中加入相似度惩罚，避免同质策略反复出现。
- 目标：提高“独立有效候选”的比例。

3. **失败类型驱动修复（Failure-type Repair）**
- 按失败类型（语法/运行时/约束不达标）切分修复模板。
- 目标：降低无效迭代占比。

## 1.2 辅创新（建议完成）

**双引擎校准（Fast-to-Faithful Calibration）**

- 用 `legacy` 快速筛选候选，再预测其在 `slot/broker` 中的排名保持度与退化幅度。
- 核心指标：Top-k 一致性、排序相关、Regret、单位时间有效发现数。

---

## 2. 研究问题与假设

## RQ1
约束感知搜索是否优于纯迭代搜索（无可行性预测、无多样性控制）？

## RQ2
双引擎校准是否能在接近 broker 结果的同时显著降低总耗时？

## RQ3
方法在 OOS 与成本开启条件下是否仍具稳健性？

## 对应假设（示例）

- H1：约束感知搜索的收敛率高于基线（同预算下）。
- H2：约束感知搜索的 OOS 夏普与最大回撤显著优于基线。
- H3：双引擎校准在 Top-k 命中率不显著下降前提下，显著减少计算时间。

---

## 3. 8 周执行计划（2026-03-18 ~ 2026-05-12）

## 阶段 P0（Week 1）：协议冻结与口径修复

目标：先让实验“能被审稿人复查”。

任务：

1. 固化实验协议文档（样本纳入/排除规则、失败计入规则、统计口径）。
2. 修复现有统计口径不一致问题（例如结果总数与分析样本数不一致）。
3. 固化运行快照字段（commit、配置、数据清单、引擎、成本开关、模型标识）。

交付物：

- `docs/research/protocol_v1.md`
- `output/formal_experiments/*/analysis/quality_report.json`

验收：

- 任何统计表都能追溯到明确样本集合。

## 阶段 P1（Week 2-3）：基线与数据集构建

目标：建立可比较的实验底座。

任务：

1. 基线实现：
- Baseline-A：随机候选（Random Search）
- Baseline-B：纯迭代（无可行性预测、无多样性）
- Baseline-C：固定模板网格（无智能反馈）

2. 候选特征工程：
- 策略结构特征（指标类型、阈值复杂度、持仓规则复杂度等）
- 结果特征（收益/波动/回撤/换手等）
- 约束特征（阈值强度、约束数量）

3. 构建训练/验证切分（按时间窗切分，防止信息泄漏）。

交付物：

- `output/research_dataset/feature_table.parquet`
- `output/research_dataset/splits.json`

验收：

- 所有基线可一键运行并输出统一格式结果表。

## 阶段 P2（Week 4-5）：主创新实现

目标：完成主创新三模块并接入统一实验管道。

任务：

1. 可行性预测器训练与校准（含概率校准）。
2. 多样性重排（策略相似度度量 + 惩罚项）。
3. 失败类型驱动修复策略。
4. 统一调度入口，保证基线与新方法可公平比较。

交付物：

- `tools/run_factor_research_suite.py`
- `output/formal_experiments/exp2_main/*.csv|json`

验收：

- 至少完成一次全矩阵实验并产出可读统计。

## 阶段 P3（Week 6）：双引擎校准与现实约束

目标：把结果从“理想化”提升到“准实盘”。

任务：

1. 加入 `slot/broker` 对照。
2. 开启交易成本（佣金、滑点、印花税）并做敏感性分析。
3. 训练/评估 fast-to-faithful 校准器。

交付物：

- `output/formal_experiments/exp3_calibration/*`

验收：

- 形成“精度-速度”前沿曲线。

## 阶段 P4（Week 7）：统计与稳健性

目标：把结论从“现象”变成“统计上可信”。

任务：

1. 统计检验：Mann-Whitney / permutation / bootstrap CI。
2. 报告效应量（非只 p 值），并做多重检验校正。
3. 稳健性：不同市场子区间、不同成本参数、不同约束强度。
4. 重复度分析：策略代码哈希、指标向量重复率。

交付物：

- `output/formal_experiments/exp*_analysis/stats_final.json`
- `output/formal_experiments/exp*_analysis/robustness_tables.csv`

验收：

- 核心结论在多个窗口与成本设置下方向一致。

## 阶段 P5（Week 8）：论文与投稿包

目标：生成可直接投递的材料。

任务：

1. 论文主文与附录：
- 方法定义
- 消融实验
- OOS 稳健性
- 复现协议

2. 复现实验包：
- 一键命令
- 冻结依赖
- 样例数据/接口说明

交付物：

- `docs/paper/manuscript_v1.md`
- `docs/paper/appendix_v1.md`
- `docs/paper/reproducibility_checklist.md`

验收：

- 第三方可按文档复现实验主表与主图。

---

## 4. 实验矩阵（建议最小可发表配置）

维度：

1. 方法：Baseline-A/B/C + Proposed
2. 引擎：legacy / slot / broker
3. 成本：off / on
4. 时间窗：
- Train: 2021-2023
- OOS-1: 2024
- OOS-2: 2025
5. 重复次数：每设置至少 5 次

建议样本规模：

- 最小：`4 方法 x 3 引擎 x 2 成本 x 2 OOS x 5 repeat = 240` 运行单元

---

## 5. 关键评价指标与门槛

## 5.1 研究有效性

1. 约束收敛率（Convergence Rate）
2. OOS 累计收益 / 夏普 / 最大回撤
3. Top-k 一致性（legacy vs broker）
4. 单位时间有效策略发现数

## 5.2 统计可信度

1. 显著性检验 + 效应量 + 置信区间
2. 多重检验校正后结论稳定
3. 失败样本完整纳入

## 5.3 复现质量

1. 同 commit 重跑结果偏差在容忍范围
2. 关键字段不为空（model/engine/cost/seed/run_meta）
3. 结果与分析样本数一致，无隐式筛选

---

## 6. 风险与缓解

1. **风险：重复结果过高，创新收益不显著**
- 缓解：强化多样性重排和去重机制，扩大候选空间。

2. **风险：在 broker + 成本条件下性能退化严重**
- 缓解：把目标改为“稳健收益/回撤比”而非追求极端收益。

3. **风险：统计功效不足**
- 缓解：增加重复次数与时间窗，优先保证样本独立性。

4. **风险：复现成本过高**
- 缓解：提供轻量级最小复现子集与一键脚本。

---

## 7. 每周固定执行清单

1. 运行最小回归：
- `python tests/test_offline_smoke.py`
- `python -m pytest -q tests --ignore=tests/test_ai_client_factory.py --ignore=tests/test_web_security.py`

2. 记录研究日志：
- 本周实验编号、配置差异、主要结论、失败原因 TOP3

3. 产出中间报表：
- `stats_by_method.csv`
- `stats_by_engine.csv`
- `oos_summary.csv`
- `failure_breakdown.csv`

---

## 8. 里程碑判定（Go / No-Go）

## M1（Week 1 结束）
- 统计口径一致，复现协议可执行。

## M2（Week 5 结束）
- 主创新相对基线有明确增益趋势（至少在 2 个核心指标）。

## M3（Week 7 结束）
- OOS + 成本 + broker 条件下结论不反转。

## M4（Week 8 结束）
- 完整投稿包可用，可进入目标期刊筛选与投稿阶段。

---

## 9. 目标产出（投稿视角）

1. 一篇主文（方法 + 系统 + 实证）
2. 一份完整附录（消融、稳健性、失败分析、复现）
3. 一套可审查实验包（数据清单、配置、脚本、结果）

本计划完成后，项目将从“工程可用”提升为“研究可审稿”。
