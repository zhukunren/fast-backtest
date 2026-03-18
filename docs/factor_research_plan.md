# 因子化转向评估方案

本文档用于评估是否将当前“策略开发系统”调整为“高质量因子发现与验证系统”，并给出一套更适合论文写作的系统架构、指标框架和实验设计建议。

核心建议只有一句话：

**将“高 IC 因子发现”作为研究主线，将组合回测保留为下游验证层，而不是彻底放弃策略层。**

这样做的好处是：

- 因子研究比完整交易策略更标准化，更容易做统计检验。
- 可以把“信号质量”与“交易执行细节”分开，减少过拟合争议。
- 现有仓库中的 TopN 排序、组合回测、风险控制、A 股约束语义仍然可以复用。

---

## 1. 因子版系统架构

### 1.1 目标定位

建议把系统目标从：

- 自然语言 -> 策略代码 -> 回测优化

调整为：

- 自然语言 / agent 指令 -> 因子表达式 / 因子函数 -> 因子质量评估 -> 下游组合验证

研究主问题不再是“能否自动找到高收益策略”，而是：

- 能否在受控表达空间内发现 **样本外稳定、可交易、低相关、可解释** 的高质量因子。

### 1.2 分层设计

推荐的新架构如下：

```text
用户需求 / Agent 指令
        |
        v
因子表达层
  - 因子模板
  - block-level 编辑
  - 结构化 patch / expression
        |
        v
数据与标签层
  - OHLCV / 指数 / 板块
  - forward return 标签
  - 行业 / 市值 / 停牌 / 涨跌停可交易性过滤
        |
        v
因子评估层
  - IC / RankIC / ICIR
  - 分层收益 / 单调性
  - 中性化后表现
  - 稳定性 / OOS / turnover
        |
        v
搜索与选择层
  - 结构化编辑生成
  - 可归因反馈
  - validation-aware 多目标排序
        |
        v
下游验证层
  - TopN / 分组组合
  - slot / broker / legacy 回测
  - 成本、风控、容量约束
        |
        v
审计与复现层
  - prompt / edit / diff / run_meta / 指标档案
```

### 1.3 与当前仓库的对应关系

当前系统有较多模块可以直接复用：

- 数据与回测底座：
  [data/](D:/项目/急速回测_重构版/data)
  [backtest/](D:/项目/急速回测_重构版/backtest)
  [core/](D:/项目/急速回测_重构版/core)
- 现有 AI 管线可复用的执行后端：
  [ai/backtest_executor.py](D:/项目/急速回测_重构版/ai/backtest_executor.py)
  [ai/metrics_analyzer.py](D:/项目/急速回测_重构版/ai/metrics_analyzer.py)
  [ai/strategy_security.py](D:/项目/急速回测_重构版/ai/strategy_security.py)
- 排序与 TopN 验证能力：
  [backtest/signal/processor.py](D:/项目/急速回测_重构版/backtest/signal/processor.py)

建议新增或重构的模块：

- `ai/factor_schema.py`
  - 定义因子表达式、结构化编辑协议、标签窗口。
- `ai/factor_template_editor.py`
  - 提取 / 替换因子模板块。
- `ai/factor_evaluator.py`
  - 计算 IC、RankIC、分层收益、turnover、稳定性。
- `ai/factor_feedback_analyzer.py`
  - 将失败结果转成可归因诊断。
- `ai/factor_search_controller.py`
  - 执行结构化搜索与多目标选择。
- `ai/factor_neutralizer.py`
  - 行业、市值、波动率等中性化处理。

### 1.4 因子模板建议

不要再让模型直接生成完整买卖规则。建议只允许它生成：

- 因子原始表达式 `factor_raw`
- 变换表达式 `factor_score`
- 因子适用 universe
- 可选过滤条件

最小模板示意：

```python
def build_factor(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df)
    # <editable id="indicators">
    # </editable>
    # <editable id="factor_features">
    # </editable>
    # <editable id="factor_transform">
    # </editable>
    df["factor_score"] = df["factor_score"].replace([np.inf, -np.inf], np.nan)
    return df
```

### 1.5 推荐的搜索单位

最合理的搜索单位不是“整段策略代码”，而是：

- 修改哪个 block
- 修改哪种 edit_op
- patch 内容
- 修改理由

例如：

```json
{
  "target_block": "factor_features",
  "edit_op": "add_volatility_penalty",
  "rationale": "validation RankIC unstable",
  "patch": "df['factor_score'] = base_score - 0.5 * df['vol_20']"
}
```

这样更容易形成方法创新，也更适合论文表达。

---

## 2. 因子评估指标清单

不要只追“高 IC”。论文里更重要的是 **稳定、可重复、样本外有效**。

### 2.1 核心预测能力指标

- `IC`
  - 横截面 Pearson correlation，因子值与未来收益相关性。
- `RankIC`
  - 横截面 Spearman correlation，通常比 IC 更稳。
- `ICIR`
  - `mean(IC) / std(IC)`，衡量 IC 稳定性。
- `positive_ic_ratio`
  - IC 为正的时期占比。
- `horizon_decay`
  - 1D / 5D / 10D / 20D 预测衰减曲线。

### 2.2 横截面分组表现

- `quantile_spread_return`
  - 最高分组减最低分组的收益差。
- `monotonicity_score`
  - 分组收益是否单调。
- `top_minus_bottom_sharpe`
  - 高分组相对低分组的风险调整收益。
- `long_short_drawdown`
  - 多空分层组合的回撤。

### 2.3 稳健性与泛化

- `train_rankic`
- `validation_rankic`
- `test_rankic`
- `train_val_gap`
- `val_test_gap`
- `rolling_rankic_stability`
  - 滚动窗口下的稳定性。
- `regime_consistency`
  - 不同市场状态下是否有效。

### 2.4 中性化与独立性

- `size_neutral_rankic`
- `industry_neutral_rankic`
- `beta_neutral_rankic`
- `corr_with_baselines`
  - 与已有因子相关性。
- `incremental_rankic`
  - 加入已有因子后是否仍有增量预测力。

### 2.5 可交易性与落地性

- `turnover`
- `turnover_adjusted_spread`
- `coverage_ratio`
  - 因子可覆盖股票数 / 全 universe。
- `tradable_coverage_ratio`
  - 扣除停牌、涨跌停、无量后的可交易覆盖率。
- `capacity_proxy`
  - 简化容量指标，如基于成交额分位。

### 2.6 下游组合验证指标

因子论文仍建议保留组合验证，但它属于下游验证，不应成为唯一主指标：

- `topn_return`
- `topn_drawdown`
- `topn_sharpe`
- `cost_on_return`
- `cost_drag`
- `slot/broker consistency`

### 2.7 推荐的候选选择准则

不要用“单次最高 IC”选因子，推荐按以下顺序选择：

1. 先筛掉 `coverage`、`tradable_coverage`、`turnover` 明显不合格的候选。
2. 再按 `validation RankIC` 和 `ICIR` 排序。
3. 再看 `industry/size neutral RankIC`。
4. 再看 `test/OOS retention`。
5. 最后用下游组合结果做实务价值确认。

一个可执行的综合分数示意：

```text
factor_score =
  40 * validation_rankic
+ 25 * validation_icir
+ 15 * test_rankic
+ 10 * neutral_rankic
+ 10 * monotonicity_score
- 10 * turnover_penalty
- 10 * correlation_penalty
- 15 * instability_penalty
```

---

## 3. 论文题目和实验设计建议

### 3.1 论文题目方向

下面这些题目都比“自动开发高收益策略”更稳，也更学术：

1. **Agent-Assisted Factor Engineering: A Constraint-Guided Workflow for Cross-Sectional Alpha Discovery**
2. **Controlled Factor Search with Verifiable Feedback for A-Share Cross-Sectional Prediction**
3. **From Natural Language to Alpha Factors: An Agentic Framework for Factor Discovery and Validation**
4. **Validation-Aware Factor Search under Market Constraints: A System for Agentic Quantitative Research**

中文可对应为：

- 面向 A 股横截面预测的智能体因子发现与验证框架
- 受约束反馈驱动的高质量因子搜索系统
- 从自然语言到 Alpha 因子：可验证的智能体量化研究工作流

### 3.2 建议研究问题

- `RQ1`
  - 结构化因子搜索是否优于 zero-shot 或纯文本反馈式迭代？
- `RQ2`
  - validation-aware 选择是否能降低样本内过拟合并提高 OOS 保持率？
- `RQ3`
  - 可归因反馈是否能提高候选收敛效率和因子稳定性？
- `RQ4`
  - 发现的因子在中性化后、成本开启后、下游组合中是否仍有价值？

### 3.3 建议对照组

至少保留以下 baseline：

- `B1 zero-shot`
  - 单次生成因子，不迭代。
- `B2 old_ai_loop`
  - 当前仓库旧 `ai/` 文本反馈自迭代。
- `B3 random_edit`
  - 随机 block mutation / 随机表达式扰动。
- `B4 classic_factors`
  - 经典基线因子，如短期反转、动量、波动率、量价因子。
- `B5 agent_workflow`
  - Codex / Claude Code 主导的外部 agent 工作流。
- `B6 proposed_method`
  - 结构化编辑 + 可归因反馈 + validation-aware 选择。

### 3.4 建议实验矩阵

#### EXP-1: 因子生成方式对比

目标：

- 比较 zero-shot、旧自迭代、agent workflow、新方法。

报告：

- executable rate
- validation RankIC
- ICIR
- OOS RankIC
- monotonicity

#### EXP-2: 结构化编辑消融

比较：

- 全量重写
- block-level patch
- block-level patch + edit_op 约束

目标：

- 证明受控搜索空间并非只是“更保守”，而是能提高稳定性。

#### EXP-3: 反馈机制消融

比较：

- 仅指标反馈
- 指标 + 失败项文本
- 结构化可归因反馈

目标：

- 证明诊断式反馈优于简单 prompt 拼接。

#### EXP-4: validation-aware 选择消融

比较：

- 只看 train IC
- 看 validation IC
- 多目标排序（validation + stability + neutrality + turnover）

目标：

- 证明新选择器能降低 train-test gap。

#### EXP-5: 下游组合验证

将入选因子用于：

- quintile 分组
- TopN long-only
- 多因子组合

并在：

- `legacy`
- `slot`
- `broker`

上验证实际落地价值。

### 3.5 数据切分建议

推荐先用最容易讲清的三段式：

- `train`
  - 用于提出编辑和初筛候选。
- `validation`
  - 用于候选选择，禁止调参后回看 test。
- `test/OOS`
  - 最终只报告，不参与搜索。

如果你的本地数据覆盖完整，建议先用：

- `train`: 2023
- `validation`: 2024
- `test`: 2025

如果希望更强，可进一步增加：

- rolling / walk-forward
- bull / bear / high-vol / low-vol 分市场状态切片

### 3.6 论文里应该强调什么

最重要的不是“IC 有多高”，而是：

- 是否 **稳定**
- 是否 **样本外保持**
- 是否 **中性化后仍有效**
- 是否 **与已有因子低相关**
- 是否 **在下游组合中仍有价值**

更适合论文的主结论形态是：

- 新方法在 validation/test 上比 baseline 更稳
- 过拟合更少
- 候选因子可执行率更高
- agent workflow 的研究效率更高

而不是：

- 找到了一个超高 IC 因子

### 3.7 最小可投稿门槛

如果下面 6 条做不到，建议不要急着投：

1. `validation RankIC` 相对 baseline 有稳定提升。
2. `test/OOS RankIC` 没有完全塌陷。
3. 中性化后仍保留主要结论。
4. 至少一组核心对比达到统计显著。
5. 下游组合在成本开启后仍有实务价值。
6. 因子与经典基线因子不是高度重复。

---

## 落地建议

如果你准备自行实现，我建议按这个顺序推进：

1. 先补因子模板和 `factor_score` 输出。
2. 再补 `factor_evaluator.py`，把 RankIC / ICIR / monotonicity 跑通。
3. 再补 validation-aware 选择器。
4. 再补可归因反馈。
5. 最后再做外部 agent 工作流整合。

最不建议的路线是：

- 先追“更高收益策略”
- 或先堆更强模型
- 或继续优化旧 `ai/` 文本反馈循环

因为这些都不如“高质量因子发现”更容易形成论文贡献。

