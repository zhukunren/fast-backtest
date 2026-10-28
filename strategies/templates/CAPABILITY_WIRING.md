# 按需能力接线

本页把接口接线与投资公式分开。先从 `FRAMEWORK_CAPABILITIES.md` 确认完整能力和当前模式支持，再按
已选假设阅读本页相关小节。各段彼此独立，变量名仅代表作者自定义的因果列；不构成组合策略、推荐
因子、默认方向或必须依次尝试的清单。片段需要补齐所选方法与输入，不能直接作为策略回测。

本地与 Web 都先尊重用户要求，再根据假设与实际输入选择指标、横截面处理、市场状态和择时。在现有
说明中简述所选信息的作用及一个适用替代方案；没有可用替代时说明限制。空骨架的默认值不推荐采用或
省略任何方法。市场状态可服务于选股、排序、过滤或受支持的目标仓位，不必成为统一买入开关。
接线说明不增加实验、候选池或达标门槛：固定条件、同一策略迭代、首次有效达标即停。

## 特征、信号与信息范围

普通 panel 路径保留 `compute_features(PanelView) -> FeatureBatch` 和
`compute_signals(PanelView) -> SignalBatch`。DataFrame hooks 可通过 `compute_feature_batch` /
`compute_signal_batch` 装配；直接数组实现使用同一合同，公共接口仅从 `strategies.api` 导入。

- 股票内公式先按 `stock_code, trade_date` 稳定排序，再 grouped rolling/shift，输出恢复原位置。
- `feature_scope="stock"` 声明特征只读取该股历史，允许框架随后计算市场 rank/aggregate/transform。
- feature 本身需要其他股票时声明 `feature_scope="cross_section"`；单股输入不能冒充完整市场。
- `FeatureGraph` 可按 `stock -> date/date_group -> row/signal` 声明依赖；跨日期窗口需要正确 halo。
- 所有路径保持完整键、行数、行序及 OHLCV，信号只返回 raw 意图和有限数值候选优先级。

`feature_a`、`source_a` 等名称没有指标含义。采用描述性统计、事件或其他确定性因果公式由假设决定，基础
OHLCV 不限制只能使用常见技术指标，也不证明外部数据已提供。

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

## 指数、板块与市场状态

只有假设需要且固定模式支持时，才声明 `use_index_timing=True`、`index_code` 和
`index_timing_columns`，实现 `build_index_timing_signal(index_df) -> aligned bool Series`，通过公共
`build_index_time_ok` 装配。板块路径使用 `use_board_timing`、显式 `board_index_codes`、
`board_timing_columns` 和 `build_board_timing_signal` / `build_board_time_ok`。

这里不指定择时公式、窗口或标的。先确认服务实际提供的代码、历史与字段；接口可用不等于输入可用。
`require_board_member` 是独立的成员过滤。timing hook 只阻止新买入，不清算已有持仓；公式内嵌的市场
条件即使没有打开 timing hook，也可能构成择时。诊断中的开关不是贡献证据。

## 输入、参数与引擎风控

- 基础字段外的行情列同时列入 `price_columns` 与 `required_fields`，按字段目录核实单位和缺失值。
- 参数用 `strategy_parameter_specs` 声明类型、默认值、范围或 choices，使用 `runtime_parameters` 覆盖。
  默认值属于具体假设，不能从参考策略继承；生产值遵循公共 API 的业务量纲圆整规则。
- `risk_control.enable_nv/enable_dd` 及阈值、缩放比例由明确风险需求选择；状态和新仓缩放归引擎。
  策略不维护现金、持仓、费用或 NAV 状态机。

## 动态目标权重与其他模式

`portfolio.engine=target_weight`、`execution_mode="panel"`、`portfolio_construction.mode="target_weight"`
的 `curve/assess` 使用特征与内置分配，或 `allocation_method="custom"` 下的
`build_target_weights(context)`。它不声明 signal hooks、TopN 排序或槽位；close decision、next-open
execution 和 T+1 固定。作者可用服务提供的 panel 计算状态，返回非负绝对权重；`None` 保留目标，
`{}` 清仓。账户与实际成交仍由引擎维护，不能接入独立指数/板块 timing hook。

`single` 只接收单股历史；`fixed_rebalance` 使用声明式配置，不调用策略的动态目标权重 hook。
PIT/reference、position policy 及其他未接通的能力组合须查询当前 runtime 状态；标准 session 缺少
provider/engine 时 fail closed，不能为使用某个方法改变固定数据、股票池或引擎。

完整字段、约束与模式差异以 `strategies/API.md` 和能力注册表为准。确需核对组合执行代码时，按相关
函数查阅 `capability_showcase.py`；它及 `template.py`、`factor_template.py` 的公式保留为可执行回归
夹具，不是生成前的必读策略或效果证据。

## 完整 panel 下查看单股

在原有 curve/assess 命令上按需增加 `--panel-debug-stock <代码>`，或在 Web 填写“查看指定股票”。
计算仍使用原完整股票池，完成特征、横截面和信号后才投影指定股票。`panel_debug.csv` 保留完整输出，
摘要和 Web 提供有限预览，包括截面人口数及已声明的排名、特征和信号；实际成交以原交易账本为准。
该选项只改变结果查看，不筛选计算输入，不改变费用、引擎、绩效目标或首次有效达标即停的条件。
`single` 保持独立单股接口；固定权重配置不提供该特征调试入口。
