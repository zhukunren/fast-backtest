# Factor Runtime

因子定义、评价、配置合同和结构化结果的运行时层。

## 架构

```
factor_runtime/
├── contracts.py        # FactorDefinition, FactorEvaluationSpec, FactorRunResult
├── evaluator.py        # FactorEvaluator - 核心评价引擎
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

- `"rank"`, `"pct_rank"`, `"rank_average"`: 横截面百分位排序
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

## QualificationObjective

资格判定目标（可选）：

```python
objective = QualificationObjective(
    qualification_horizon=5,
    mean_ic_threshold=0.02,
    ic_ir_threshold=0.5,
    coverage_threshold=0.8,
    positive_ic_ratio_threshold=0.55,
    comparison="strict"  # or "lenient"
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

`reporting.py` 负责结果投影和持久化（TODO：待实现完整报告 writer）。

## 测试

- `tests/test_factor_runtime_evaluator.py`: 评价器核心逻辑
- `tests/test_factor_config.py`: 配置加载和 hash
- `tests/test_codex_factor_runtime.py`: 端到端因子运行时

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

`/api/factor-runs` 和 evaluate 接口尚未开放。

## 当前限制

- 只支持 `universe_mode=static_snapshot`（静态股票池）
- 不支持 point-in-time universe 或 survivorship bias control
- `evidence_tier` 固定为 `"static_universe"`
- M5 示例的 `classification=Diagnostic`，不能作为真实绩效证据

## 参考

- 策略研究合同：`strategies/API.md`
- 量化运行时：`quant_runtime/`
- Web 因子域：`web/domains/factors/`
- 工具入口：`tools/codex_factor.py`
