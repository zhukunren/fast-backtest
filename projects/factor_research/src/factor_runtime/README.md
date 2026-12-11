# Factor Runtime

因子定义、评价、配置合同和结构化结果的运行时层。
实现位于 `projects/factor_research/src/factor_runtime/`，Python 导入使用 `factor_runtime`。

## 架构

```
projects/factor_research/src/factor_runtime/
├── contracts.py        # FactorDefinition, FactorEvaluationSpec, FactorRunResult
├── evaluator.py        # FactorEvaluator - 核心评价引擎
├── analysis.py          # 分层和跨 horizon 分析投影
├── config.py           # FactorConfig loader 和 canonical hash
├── objective.py        # QualificationObjective - 因子资格判定
├── reporting.py        # 结构化报告投影
└── authoring.py        # 作者侧源码检查和 factory 加载
```

## 核心合同

### FactorDefinition

定义单个因子的完整元数据：

```python
@dataclass(frozen=True, slots=True)
class FactorDefinition:
    name: str                              # 因子唯一标识
    primary: FeatureRef                    # 主特征引用
    exposure_refs: tuple[FeatureRef, ...]  # 中性化暴露特征（可选）
    direction: int = 1                     # 1=正向, -1=反向
    universe_prefixes: tuple[str, ...]     # 股票池前缀
    preprocessing: tuple[str, ...]         # 预处理步骤
    neutralization: Mapping[str, Any]      # 中性化配置
    evaluation: FactorEvaluationSpec       # 评价规格
    family: str = "custom"                 # 因子族
    title: str = ""                        # 显示标题
    hypothesis: str = ""                   # 假设描述
```

### FactorEvaluationSpec

评价参数规格：

```python
@dataclass(frozen=True, slots=True)
class FactorEvaluationSpec:
    horizons: tuple[int, ...] = (1,)       # 预测期（交易日）
    quantiles: int = 5                     # 分层数量
    minimum_breadth: int = 2               # 最小横截面宽度
    tie_policy: str = "average_rank_stable_bucket"
    availability_fields: tuple[str, ...]   # 可用性过滤字段
    metric_schema_version: str = "factor-metrics-v1"
```

### FactorMetrics

单个 horizon 的评价指标：

```python
@dataclass(frozen=True, slots=True)
class FactorMetrics:
    horizon: int                # 预测期
    mean_ic: float | None       # 平均 IC
    mean_rank_ic: float | None  # 平均 Rank IC
    ic_ir: float | None         # IC 信息比率
    rank_ic_ir: float | None    # Rank IC 信息比率
    mean_long_short: float | None  # 平均多空收益
    valid_dates: int            # 有效日期数
    total_dates: int            # 总日期数
    coverage: float             # 覆盖率
    positive_ic_ratio: float | None  # 正 IC 比例
```

### FactorRunResult

完整运行结果：

```python
@dataclass(frozen=True, slots=True)
class FactorRunResult:
    run_contract: RunContract           # 运行合同（唯一身份）
    factor_definition: FactorDefinition # 因子定义
    metrics: tuple[FactorMetrics, ...]  # 各 horizon 指标
    daily_records: tuple[Mapping, ...]  # 每日 IC/多空记录
    layer_records: tuple[Mapping, ...]  # 分层收益记录
    causality: Mapping[str, Any]        # 因果性检查结果
    exposure_report: Mapping[str, Any]  # 中性化诊断
    layer_analysis: Mapping[str, Any]   # 分层聚合、单调性和成员变动
    horizon_decay: Mapping[str, Any]    # 跨预测期保留率和趋势
    factor_records: tuple[Mapping, ...] # 股票-日期原始因子值，用于组合与相关性
    classification: str = "Diagnostic"  # Invalid/Unmet/Passed/Diagnostic
    invalid_reasons: tuple[str, ...]    # 失败原因
```

## FactorEvaluator

核心评价引擎，不依赖策略执行引擎：

```python
evaluator = FactorEvaluator()

result = evaluator.evaluate(
    definition=factor_definition,
    feature_store=feature_store,      # FeatureStore with aligned rows
    label_store=label_store,          # LabelStore with aligned rows
    row_space=row_space,              # RowSpace identity
    label_refs_by_horizon={1: label_ref, 5: label_ref_5, ...},
    run_contract=run_contract,        # RunContract with canonical hash
    objective=qualification_objective  # Optional QualificationObjective
)
```

评价流程：

1. **验证合同一致性**：horizons, quantiles, minimum_breadth, direction 必须匹配
2. **读取主特征**：从 feature_store 读取 `definition.primary`
3. **应用方向**：`values = direction * primary`
4. **预处理**：按 `preprocessing` 顺序执行 rank/winsorize/zscore
5. **中性化**（可选）：对 `exposure_refs` 做横截面回归残差
6. **逐日 IC 计算**：
   - 每日过滤有效样本（>=minimum_breadth）
   - 计算 Pearson IC 和 Rank IC
   - 记录多空收益（top bucket - bottom bucket）
7. **聚合指标**：mean_ic, ic_ir, coverage, positive_ic_ratio
8. **资格判定**：通过 QualificationObjective 分类为 Invalid/Unmet/Passed/Diagnostic

## 预处理操作

支持的 `preprocessing` 操作（按声明顺序执行）：

- `"rank"`, `"rank_average"`: 横截面平均并列名次，从 1 开始
- `"pct_rank"`: 平均并列名次除以当日有限样本数
- `"winsorize"`: 去极值（1%/99% 缩尾）
- `"zscore"`, `"standardize"`: 横截面标准化
- `"winsorized_zscore"`, `"winsorized-zscore"`: 先去极值再标准化

## 中性化

当 `neutralization` 非空时：

```python
definition = FactorDefinition(
    primary=momentum_feature,
    exposure_refs=(industry_ref, market_cap_ref),
    neutralization={
        "min_samples": 3,
        "rank_deficiency": "nan"  # or "zero"
    },
    ...
)
```

- 对每日横截面做线性回归：`factor ~ exposure_matrix`
- 使用残差作为中性化后的因子值
- `min_samples`: 最小样本数，不足时该日为 NaN
- `rank_deficiency`: 当 exposure_matrix 秩亏时的处理策略
- `weight_ref`、`group_ref`: 可选的已声明 `exposure_refs` 输出名称，用于加权回归和组内回归。
  这两类辅助列不再作为连续回归暴露；未知名称、未声明引用和未知配置键会被拒绝。

中性化的 `exposure_report.json` 保存每个日期的候选/拟合/残差样本数、分组状态、加权或非加权
R2、残差均值和标准差、可识别时的平均回归系数，以及每个连续暴露在中性化前后的加权相关性。
分组回归的 R2 相对各组均值计算，表示组内解释度；`rank_deficiency=allow` 时残差可用，
但系数不唯一，因此报告明确将系数标为不可识别。`weight_ref` 和 `group_ref` 是控制字段，
不会作为连续暴露系数输出。

## 分层与衰减

每个交易日、每个 horizon 先按方向调整后的因子值稳定排序，`Q1` 为最高分组、`QN` 为最低分组。
`layer_returns.json.records` 保存每个分位组的等权前瞻标签收益、样本数和与上一可评价日期相比的
成员更替。成员更替是分组证券集合的单向替换比例，不是订单换手，也不包含成本。

同一文件的 `analysis` 投影包含每个 horizon 的分位组均值、波动、IR、正收益比例、累计标签收益、
成员更替、`Q1-QN` 标签收益差和高分到低分分位的 Spearman 单调性。分位组不全的日期会计入
`partial_quantile_dates`，不会进入多空差或单调性统计。大于一天的前瞻标签彼此重叠，所有分层
累计值和多空差都是研究诊断，不能解释为可交易、扣成本后的净值。

`horizon_decay.json` 继续保留原始 `metrics`，并增加各周期相对最短周期的 IC/Rank IC 差值和保留率、
峰值周期、以 `log(horizon)` 回归的 Rank IC 趋势，以及在可估时的 50% 保留阈值。该阈值只描述
离散前瞻标签的相对衰减，不是策略持有期或经济半衰期。

## QualificationObjective

资格判定目标（可选）：

```python
objective = QualificationObjective(
    horizon=5,
    min_mean_rank_ic=0.02,
    min_rank_ic_ir=0.5,
    min_coverage=0.8,
    min_mean_long_short=0.01,
    strict=True,
)

classification, reasons = objective.classify(metrics)
```

- `"Passed"`: 所有阈值通过
- `"Unmet"`: 部分阈值未达标
- `"Invalid"`: 关键指标缺失或数据质量问题
- `"Diagnostic"`: 未设置阈值或仅作诊断

## FactorConfig

从 `config.ini` 加载因子配置：

```python
from factor_runtime.config import load_factor_config

config = load_factor_config("web/factor_library/m5/config.ini")

# 返回 FactorConfig with canonical hash
assert config.factor_name == "m5"
assert config.universe_prefixes == ("300", "301", "688")
```

配置字段包括：

- 因子基本信息：name, feature, direction
- 股票池：universe_mode, universe_prefixes, universe_label
- 时间范围：start_date, end_date, read_lookback, label_tail
- 交易时点：observation_time, decision_time, label_price
- 评价参数：horizons, quantiles, minimum_breadth
- 资格阈值：objective_horizon, qualification_thresholds

## 作者工具

`authoring.py` 提供轻量作者侧检查：

```python
from factor_runtime.authoring import (
    check_factor_source,
    load_factor_factory,
    invoke_factor_factory,
)

# 静态源码检查
check = check_factor_source("factor_library.generated.m5", repo_root=Path.cwd())
assert check.valid

# 加载 factory
factory, path, module = load_factor_factory("factor_library.generated.m5", repo_root=Path.cwd())

# 调用 factory
graph, definition = invoke_factor_factory("factor_library.generated.m5", repo_root=Path.cwd())
```

禁止的非因果模式（`FORBIDDEN_SOURCE_PATTERNS`）：

- `.shift(-N)`: 负向 shift
- `.pct_change(-N)`: 负向变化率
- `center=True`: 中心化（会使用未来数据）
- `.bfill()`, `.backfill()`: 向后填充

## 结构化报告

`reporting.py` 提供 `write_factor_artifacts()` 与 `load_factor_result()`，保存并读取
summary、运行合同、定义、逐日 IC、分层收益、因子值、衰减和中性化诊断。
读取时校验运行/定义 hash 和指标一致性；失败运行的 summary 不能借用目录里的旧产物。
`web_generation/` 保存可供只读 Web 发布的独立产物集合。

`python tools/codex_factor.py report <result-directory> ...` 按数据、股票池、窗口、标签和度量
合同分组，再按 horizon 排名；方向、预处理、中性化和资格目标可以不同。Invalid 与非有限指标
不进入排名。报告包含六类指标排名与各组内成对比较。

成对检验在共同日期的 Rank IC 差值上使用 Bartlett/Newey-West HAC 方差与双侧正态近似，
带宽至少为 `horizon - 1`。至少需要 `max(20, 2 * (lags + 1))` 个有效配对；样本不足或
退化方差返回空 p 值与明确状态。`significant` 是未做多重比较校正的 5% 探索性诊断，
不构成样本外或因子挖掘后的有效性证明。滚动 IC 按日期排序，保留缺失日期窗口并使用样本标准差。

`combination.py` 提供权重组合与逐日 Gram-Schmidt/PCA 正交化。日期间不共享拟合参数，
PCA 固定符号；重复股票日期键被拒绝，非有限因子值不进入组合。新旧结果混用时，相关性
统一回退到每日 IC 序列，避免混用股票日期索引与日期索引。

评价器要求特征与标签 store 都已封存，并记录实际封存状态；封存本身不证明调用先后顺序。
CLI 在特征执行完成后才编译和执行 forward labels。

CSV 行情保留股票代码前导零，支持 `YYYYMMDD` 日期与 Parquet 输入，验证键唯一性和已有
OHLCV 列的不变量。显式日历按 `cal_date`/`trade_date`/`date`/`calendar_date` 读取，支持
`is_open` 过滤；日历缺失或不能覆盖行情日期时失败，不退回面板推断。未传日历时仍使用
面板日期并集，因此精确 horizon 研究应提供完整交易日历。

## 测试

- `tests/factors/test_factor_runtime_evaluator.py`: 评价器核心逻辑
- `tests/factors/test_factor_config.py`: 配置加载和 hash
- `tests/factors/test_codex_factor_runtime.py`: 端到端因子运行时

## 与 quant_runtime 集成

`factor_runtime` 消费 `quant_runtime` 的以下合同：

- `RowSpace`: 统一行空间身份
- `FeatureStore` / `LabelStore`: 对齐的特征和标签存储
- `FeatureRef` / `LabelRef`: 特征/标签引用
- `RunContract`: 完整运行身份和 canonical hash
- `UniverseEvidence`: 股票池证据层级

## Web 集成

Web 因子库位于 `web/factor_library/<name>/`：

- `factor.py`: 因子模块（导出 FACTOR_FACTORY）
- `config.ini`: 配置文件（由 `factor_runtime.config` 解析）
- 描述文件：LLM 生成的结构化描述（绑定源码 SHA-256）
- `web_cache/artifact_generations/`: 独立 generation root

当前 Web 只读入口：

- Catalog: `/api/factors`
- Detail: `/api/factors/<name>`
- Compare: `/api/factors/compare?names=a,b`
- Daily IC: `/api/factors/<name>/ic?generation=<optional-id>`
- Layer diagnostics: `/api/factors/<name>/layers?generation=<optional-id>`
- Exposure diagnostics: `/api/factors/<name>/exposures?generation=<optional-id>`

详情 payload 的 `horizon_decay` 和 layer resource 的 `analysis` 是跨 horizon 与分位分析入口。
前端在加载 detail 后用其 generation 固定懒加载资源，避免 current generation 切换时混合两次运行。

`/api/factor-runs` 和 evaluate 接口尚未开放。

## 当前限制

- 只支持 `universe_mode=static_snapshot`（静态股票池）
- 不支持 point-in-time universe 或 survivorship bias control
- `evidence_tier` 固定为 `"static_universe"`
- M5 示例的 `classification=Diagnostic`，不能作为真实绩效证据

## 参考

- 策略研究合同：`strategies/API.md`
- 量化运行时：`src/quant_runtime/`
- Web 因子域：`web/domains/factors/`
- 工具入口：`tools/codex_factor.py`
