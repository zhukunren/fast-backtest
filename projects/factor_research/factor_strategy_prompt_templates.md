# 因子域与策略域提示词模板

最后更新：2026-03-20

本文档给出适合当前仓库的提示词模板，目标不是让模型“解释思路”，而是让 Codex / Claude Code 直接在项目内完成：

1. 编写因子代码
2. 调用因子评估 CLI
3. 根据评估结果继续迭代
4. 将批准因子接入策略模板
5. 调用 `main.py` 回测并继续迭代

核心原则：

- 因子开发使用 `projects/factor_research/factors/templates/factor_template.py`
- 因子评估使用 `python -m projects.factor_research.factorlab.tools.evaluate_factor`
- 策略组合使用 `strategies/templates/factor_driven_template.py`
- 不走旧 `ai/` 执行器
- 每次都要求编码工具直接改文件并运行命令，不要只输出建议

---

## 1. 因子初次生成提示词

适用场景：从一个自然语言想法出发，先产出第一个可评估因子。

```text
你在当前仓库中工作，请直接修改代码并执行必要命令，不要只给建议。

目标：基于当前项目的因子域，实现一个新因子，并保证它可以被 `python -m projects.factor_research.factorlab.tools.evaluate_factor` 直接评估。

要求：
1. 参考 `projects/factor_research/factors/templates/factor_template.py` 新建因子文件到 `projects/factor_research/factors/generated/`。
2. 因子必须满足当前仓库契约：
   - 定义 `FACTOR_META`
   - 定义 `build_factor(df)`
   - 输出 `factor_score`
3. 必须遵守项目约束：
   - 禁止未来数据
   - rolling / shift 前先按 `trade_date` 排序
   - 不使用 for/while 做逐行逻辑
   - 不引入文件/网络访问
4. 因子方向请在 `FACTOR_META["direction"]` 中明确写成 `higher_better` 或 `lower_better`。
5. 写完后直接运行：
   `python -m projects.factor_research.factorlab.tools.evaluate_factor <你的因子模块> --start 20240101 --end 20251231 --train-end 2024-12-31 --validation-end 2025-06-30`
6. 如果评估失败，修复代码直到评估可运行。
7. 最终汇报：
   - 新建了哪个因子文件
   - 执行了什么命令
   - `summary.json` 中 validation 的主要指标
   - 是否建议继续迭代

因子研究目标：
- 因子主题：{在这里填，例如：反转 + 放量确认 + 波动惩罚}
- 预期逻辑：{在这里填}
- 预期周期：{例如 5D / 10D}
- 偏好风格：{例如 短周期 / 中周期 / 趋势 / 反转 / 量价}
```

---

## 2. 因子迭代提示词

适用场景：已有一个因子，但 validation 指标不够好，需要继续修改。

```text
你在当前仓库中继续迭代已有因子，请直接修改代码并重新评估。

目标：改进现有因子 `{因子模块路径}`，提高 validation 表现，但不要为了单一指标做明显过拟合。

当前要求：
1. 保留因子文件路径不变，直接在原文件上修改。
2. 修改前先阅读：
   - 因子源码
   - 最近一次评估产物中的 `summary.json`
   - 必要时查看 `panel.csv`、`validation_daily_rankic.csv`、`validation_quantile_returns.csv`
3. 修改方向优先级：
   - 提高 validation RankIC / ICIR
   - 改善 quantile monotonicity
   - 降低与已有因子池的相关性
   - 保持 coverage 不显著下降
4. 禁止做法：
   - 只为了某个固定起止日硬调窗口
   - 引入未来函数
   - 通过删除大量样本换取更好指标
5. 修改后重新运行：
   `python -m projects.factor_research.factorlab.tools.evaluate_factor {因子模块路径} --start {start} --end {end} --train-end {train_end} --validation-end {validation_end}`
6. 如仍不达标，继续修改，直到出现明确改进或你判断该方向应放弃。
7. 最终输出：
   - 本轮改了什么
   - validation / test 指标变化
   - 是否建议 `--register`

本轮评估结果摘要：
- validation_rankic: {填数值}
- validation_icir: {填数值}
- coverage_ratio: {填数值}
- max_corr_with_pool: {填数值}
- monotonicity: {填数值}
- 主要问题: {例如 validation 弱、test 塌陷、分组不单调、相关性过高}
```

---

## 3. 因子注册提示词

适用场景：你已经认可某个因子，想让它进入批准因子池。

```text
你在当前仓库中处理因子注册，请确认该因子是否应进入批准因子池。

目标：审查 `{因子模块路径}` 最近一次评估结果，如果满足当前 `[factors]` 门槛，则使用 `--register` 写入注册表。

执行要求：
1. 阅读该因子的最新 `summary.json`。
2. 对照当前配置中的 `[factors]` 门槛：
   - `min_validation_rankic`
   - `min_validation_icir`
   - `min_coverage_ratio`
   - `max_corr_with_pool`
3. 如果不满足门槛，不要注册，说明原因。
4. 如果满足门槛，则运行：
   `python -m projects.factor_research.factorlab.tools.evaluate_factor {因子模块路径} --start {start} --end {end} --train-end {train_end} --validation-end {validation_end} --register`
5. 最终输出：
   - 是否注册成功
   - 注册表路径
   - 该因子在池中的定位（例如：短期反转 / 趋势确认 / 量价）
```

---

## 4. 策略组合初次生成提示词

适用场景：不再让模型从零发明指标，而是基于批准因子组合出策略。

```text
你在当前仓库中工作，请直接修改代码并运行回测，不要只给建议。

目标：基于批准因子池，创建一个新的策略模块，并使用 `main.py` 完成回测。

要求：
1. 参考 `strategies/templates/factor_driven_template.py` 新建策略文件到 `strategies/generated/` 或 `strategies/builtin/`。
2. 优先使用批准因子池，不要重新发明一套指标：
   - 可以通过 `STRATEGY_META["factor_specs"]` 显式指定因子
   - 或通过 `use_registered_factors=1` 自动从注册表接入
3. 你的核心工作是：
   - 组合因子
   - 设计 `score`
   - 设计 `buy_cond` / `sell_cond`
   - 必要时设计 timing
4. 不要破坏模板中固定的信号生成结构。
5. 写完后直接运行主程序回测。
6. 如果结果不达标，则继续修改策略并重新回测。
7. 最终输出：
   - 新建了哪个策略模块
   - 用了哪些因子
   - 回测结果摘要
   - 下一步优化建议

策略目标：
- 回测区间：{例如 20240101-20251231}
- 目标累计收益：{例如 > 100%}
- 目标最大回撤：{例如 > -20%}
- 目标胜率：{例如 > 55%}
- 风格偏好：{例如 反转 / 趋势 / 高胜率 / 中等换手}
- 因子使用方式：{例如 只用批准因子池前3个 / 显式指定 2-3 个因子}
```

---

## 5. 策略迭代提示词

适用场景：已有 factor-driven 策略，需要根据回测和诊断继续改。

```text
继续迭代当前策略 `{策略模块路径}`。请直接修改代码并重新回测，不要停留在分析。

目标：在不脱离当前批准因子池的前提下，改进策略表现。

执行要求：
1. 先阅读：
   - 当前策略源码
   - 最近一次回测结果
   - 最近一次诊断结果（尤其是稳健性、收益集中度、多起始点、top1/top3 贡献）
2. 迭代优先级：
   - 优先改 `score` 组合逻辑
   - 再改 `buy_cond` / `sell_cond`
   - 必要时再改 timing
3. 尽量不要新增与批准因子池无关的大量临时指标，除非它们只是辅助过滤。
4. 如果结果不达标，继续迭代，直到：
   - 达到目标
   - 或你能明确指出该因子组合不适合当前目标
5. 每轮都要说明：
   - 改了什么
   - 结果如何变化
   - 问题更可能来自因子质量还是规则设计

本轮目标：
- 累计收益 > {填数值}
- 最大回撤 > {填数值}
- 胜率 > {填数值}
- 如启用稳健性：多起始点平均收益 > {填数值}

最近一次结果摘要：
- cum_return: {填数值}
- max_drawdown: {填数值}
- win_rate: {填数值}
- top1_profit_share: {填数值}
- hhi: {填数值}
- multi_start_score: {填数值}
- 主要问题: {填文本}
```

---

## 6. 因子优先、策略随后的一体化提示词

适用场景：你希望编码工具自己跑完“先因子后策略”的完整闭环。

```text
你在当前仓库中完成一个两阶段任务，请直接改代码和运行命令，不要只给方案。

阶段 1：因子开发
1. 基于 `projects/factor_research/factors/templates/factor_template.py` 新建 1 个候选因子到 `projects/factor_research/factors/generated/`
2. 用 `python -m projects.factor_research.factorlab.tools.evaluate_factor` 评估
3. 如果 validation 太弱，继续迭代该因子
4. 如果达到门槛，则 `--register`

阶段 2：策略组合
1. 基于 `strategies/templates/factor_driven_template.py` 新建策略模块
2. 使用刚刚注册通过的因子，必要时再叠加 1-2 个已有批准因子
3. 运行 `main.py` 回测
4. 若回测不达标，则继续迭代策略，不要回头大改因子，除非你明确判断问题在因子层

总目标：
- 因子层先获得 validation 上合格的 building block
- 策略层再追求收益 / 回撤 / 胜率

最终输出：
- 因子文件路径
- 因子评估摘要
- 是否注册
- 策略文件路径
- 策略回测摘要
- 你对“问题主要在因子层还是策略层”的判断
```

---

## 7. 建议的占位符填写规则

### 因子开发时

- `{因子主题}`：反转、动量、量价、波动率惩罚、趋势确认、事件后漂移
- `{预期周期}`：优先写 5D / 10D / 20D，不要写得太模糊
- `{主要问题}`：只填 1-2 个最关键问题，不要把所有指标都塞进去

### 策略开发时

- `{因子使用方式}`：优先写清楚“显式指定哪些因子”
- `{风格偏好}`：高胜率 / 高收益 / 低回撤三者不要同时极端化
- `{目标}`：建议加入稳健性而不只写单区间收益

---

## 8. 推荐你的实际日常用法

### 8.1 因子生成

```text
参考 `projects/factor_research/factors/templates/factor_template.py`，在 `projects/factor_research/factors/generated/` 下实现一个短周期反转+放量确认因子。要求输出 `factor_score`，不能使用未来数据，完成后直接运行 `python -m projects.factor_research.factorlab.tools.evaluate_factor` 在 20240101-20251231 上评估；如果 validation 指标不理想则继续修改，直到可运行并给出明确结论。
```

### 8.2 因子迭代

```text
继续迭代 `projects/factor_research/factors/generated/my_factor.py`。最近一次评估中 validation RankIC=0.018，ICIR=0.21，coverage=0.93，但分组单调性较弱。请直接修改代码并重新评估，优先改善 validation 稳定性与分组单调性，不要为了单次区间过拟合。
```

### 8.3 策略组合

```text
基于 `strategies/templates/factor_driven_template.py` 新建策略，显式接入 `projects.factor_research.factors.generated.my_factor` 和 `projects.factor_research.factors.builtin.price_volume_trend` 两个因子。目标是在 20240101-20251231 回测中实现累计收益>100%、最大回撤>-20%、胜率>55%；如不达标则继续修改策略并重新回测。
```

### 8.4 从批准因子池自动接入

```text
基于 `strategies/templates/factor_driven_template.py` 新建策略，使用注册表中已批准的前 3 个因子自动接入，不要重新发明大量指标。你的任务是组合这些因子构造 score，并设计买卖条件，然后运行回测，直到达到目标或明确说明当前因子池不适合该目标。
```
