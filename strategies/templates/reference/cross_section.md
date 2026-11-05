# 横截面计算

Status: canonical reference

按需读取；共同的输入输出与阶段规则见 [作者合同](../CONTRACT.md)。

## 统一横截面声明与样本准备

所有框架横截面操作只通过 `STRATEGY_META["cross_section_specs"]` 声明，由
`CrossSectionSpec` 校验并编译为现有 FeatureGraph 的日期节点。股票特征完成后执行该图，再把自有
输出交给信号或目标仓位决策。串行与并行调用同一计算核；并行层只负责完整日期分块及原位置回填。

下面仅表示接线形状，方法、源列和参数由假设决定，不构成指标推荐：

```python
"cross_section_specs": [{
    "method": selected_method,
    "source_col": "source_a",
    "output_col": "result_a",
    "group_by": [],
    "sample": {
        "population": "eligible",
        "mask_col": "",
        "missing": "drop",
        "finite_only": True,
        "group_missing": "drop",
    },
}],
```

- `rank` 一次计算名次及按需声明的 `pct_col/count_col`。默认 `rank_method="average"`；也支持
  `ordinal/min/max/dense`。`ascending` 决定方向；`denominator="valid"` 使用有效观测数，
  `population` 使用筛选数值缺失前的合格样本数。只需要百分位或计数时可省略 `output_col`。
- `mean/sum/median/count/min/max/std` 提供聚合。`mean` 可显式选 `population` 分母；加权均值同时
  声明 `weight_col` 和 `denominator="weight_sum"`，加权和声明 `sum` 与权重列。
- `winsorize/zscore/winsorized_zscore` 提供截面变换；分位边界显式可配。`std` 和 z-score 使用统一
  `ddof=0` 默认值，需要样本标准差时显式设为 1。
- `neutralize` 使用描述性暴露残差，支持 `exposure_cols`、`categorical_exposure_cols`、可选正权重
  `weight_col`、`fit_intercept`、`min_samples` 和 `rank_deficiency=nan/allow/error`。
  类别暴露按当日有效样本稳定编码，并配合截距去掉基准类别；类别编号不会被当作连续数值回归。
  数值样本不足保留缺失，默认秩亏也保留缺失。权重来源由策略选择，不默认选择某种风格暴露。

`sample` 在所有操作上具有相同含义：`eligible` 使用决策时可知的股票池资格；`panel` 显式使用已提供
panel 的全部行情行。`mask_col` 必须是对齐且无缺失的布尔列。`missing=drop/error` 控制无效数值；
`finite_only=True` 同时排除无穷值。`group_missing=drop/keep/error` 控制缺失分组。
有效观测、总体数和有效权重和是不同的统计定义，使用时明确选择。筛选仅影响统计样本，输出仍回填全部原行。

公开 `CrossSectionSampleSpec` 和 `cross_section_sample_mask(panel, columns=..., sample=..., group_by=...)`
供自定义公式复用相同规则；正权重和类别有效性可通过 `positive_columns/categorical_columns` 声明。
实际解析后的完整声明进入计划身份和回测摘要 `cross_section_specs`，不创建额外研究日志。

旧的分散横截面入口已删除；存量策略迁移到此声明并显式写出原数学口径。运行时拒绝旧字段，不自动
转换、不按策略名选择默认值。选择方法不会增加回测轮次、候选池或达标条件。

## 自定义横截面计算

需要跨股票信息时，使用现有 panel feature 入口，不必给 `cross_section_specs` 增加方法，
也不必声明虚假的横截面操作。按假设选择内置接口或自定义公式，
二者没有优先级；下面仅展示接线，不推荐任何指标或市场条件。

DataFrame 路径：在 metadata 声明 `feature_scope="cross_section"`，在
`_compute_panel_features(df)` 中新增自有列，通过原有 `compute_feature_batch` 返回。自有新增列会直接
进入 `FeatureBatch`，无需额外传递开关。同日自定义统计可以按 `trade_date`
分组；跨日期历史须先排序，严格限定到每个决策日的可知前缀。保持全部原键行，子样本统计后回填原位置。

直接数组路径：在同样的 scope 下实现 `compute_features(PanelView) -> FeatureBatch`。以下形状需要作者
补齐 `custom_same_date_formula`，其返回值须与 `sample_rows` 等长；它不是可直接回测的投资公式：

```python
def compute_features(self, panel: PanelView) -> FeatureBatch:
    values = np.full(panel.row_count, np.nan, dtype=float)
    eligible = panel.universe_eligible
    for date_id in np.unique(panel.date_id_by_row):
        rows = panel.date_rows(int(date_id))
        sample_rows = rows if eligible is None else rows[eligible[rows]]
        if len(sample_rows):
            values[sample_rows] = custom_same_date_formula(panel, sample_rows)
    return FeatureBatch(columns={"custom_feature": values})
```

该形状显式采用 `universe_eligible` 作为统计样本资格；其他合法统计母体须与固定股票池及假设一致并说明。
资格掩码不会自动应用到自定义公式。不假定 DataFrame 存在普通业务资格列；需要时在外层
`compute_features` 中读取 `panel.universe_eligible` 并显式传给公式。若输入已含框架资格列，它仍是
受保护的只读输入，不能改写或依赖未提供的字段。

- 输入与口径：额外字段须实际存在并声明；行业、暴露、权重和历史可用时点不能凭空生成。明确缺失值、
  有效样本、并列值、权重和分母，不把未采集数据当零。
- 因果性：同日统计只使用当日有效截面，历史估计或模型只使用截至该决策日可知的数据；完整 panel
  包含后续日期不代表允许读取它们。前缀因果性、确定性和输入顺序不变量仍须满足。
- 输出与阶段：最终每列是一维、与原 panel 等长且位置对齐；中间矩阵仅在计算内使用。保留键、行序和
  OHLCV，不能覆盖框架列或 specs 声明的内置输出。feature 阶段不能读取稍后才注入的框架
  rank/aggregate/transform，signal 只消费已有列；动态目标权重路径消费已生成的特征，不新增 signal hook。
  预热或无有效样本可保留缺失，后续决策显式处理；实际买入候选的排序值仍须是有限实数。
- 图与资源：普通 hook 仍可由 loader 自动接线。显式图必须声明全部真实输入、输出、dtype 和依赖，
  跨股票节点看到完整日期截面，跨日期窗口声明足够 halo；不能将其放入 stock 分区。复杂度和内存受
  资源预算约束，支持自定义公式不等于自动并行或已有性能收益。
- 模式：`single` 无完整市场截面，`fixed_rebalance` 不消费该特征 hook；不能为了接入自定义计算切换
  固定引擎、数据或股票池。

这些边界不新增指标偏好、强制对照回测、候选池或达标条件；同策略固定条件迭代、首次有效达标即停。
