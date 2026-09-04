# Factor Library Templates

因子模板目录提供了开箱即用的因子研究起点。每个模板都是完整可运行的因子定义，包含详细注释和自定义指南。

## 可用模板

### 1. Momentum Template (`momentum_template.py`)

**动量因子** - 基于价格动量的横截面预测因子

```python
# 假设：过去 N 天涨幅更高的股票倾向于继续上涨
feature = close.pct_change(20)  # 20日动量
direction = 1  # 做多高动量
horizons = (1, 5, 10, 20)
```

**适用场景**：
- 短期到中期趋势跟踪
- 横截面动量策略
- 技术面因子研究

**自定义方向**：
- 改变 `periods` 参数调整回看窗口（5日、10日、60日等）
- 设置 `direction=-1` 用于反转因子
- 添加预处理如 `preprocessing=("rank_average",)` 提高稳定性

### 2. Volume Template (`volume_template.py`)

**成交量因子** - 基于交易量和流动性的因子

```python
# 假设：高相对成交量表明强确认，可能预测未来收益
feature = volume / rolling_mean(volume, 20)  # 成交量相对强度
direction = 1  # 做多高成交量
preprocessing = ("winsorize",)  # 去极值
```

**适用场景**：
- 成交量确认信号
- 流动性因子
- 与动量因子组合使用

**自定义方向**：
- 改用 `turnover_rate` 替代 `volume`
- 添加成交量-价格相关性特征
- 尝试不同的均值窗口

### 3. Volatility Template (`volatility_template.py`)

**波动率因子** - 基于风险和波动性的因子

```python
# 假设：低波动率股票获得更高的风险调整收益（低波异象）
feature = rolling_std(close.pct_change(1), 20)  # 20日历史波动率
direction = -1  # 做多低波动率
preprocessing = ("winsorize", "zscore")
```

**适用场景**：
- 低波动异象研究
- 风险因子
- 防御性投资组合构建

**自定义方向**：
- 改变窗口长度测试不同波动周期
- 使用 high-low range 作为日内波动率
- 尝试波动率变化率（volatility-of-volatility）

### 4. Value Template (`value_template.py`)

**技术价值因子** - 基于价格偏离的技术面价值代理

```python
# 假设：距离近期高点较远的股票可能被低估（均值回归）
feature = (rolling_max(high, 60) - close) / rolling_max(high, 60)
direction = 1  # 做多偏离高点的股票
horizons = (5, 10, 20)  # 价值因子通常用较长预测期
```

**适用场景**：
- 均值回归策略
- 超卖反弹
- 技术面价值投资

**注意**：
- 这是技术价值代理，真实基本面价值因子需要财务数据（PE、PB 等）
- 当基础字段集扩展时，可改用基本面价值指标

## 使用方法

### 1. 直接使用模板

```powershell
# 检查模板源码
python tools/codex_factor.py check factor_library.templates.momentum_template

# 查看可用字段
python tools/codex_factor.py fields --configured

# 运行模板评估
python tools/codex_factor.py evaluate factor_library.templates.momentum_template \
    --start-date 2024-01-01 --end-date 2024-12-31
```

### 2. 基于模板创建新因子

```powershell
# 1. 复制模板到新文件
cp factor_library/templates/momentum_template.py factor_library/generated/my_momentum.py

# 2. 修改因子参数
# - 改变 FACTOR_NAME
# - 调整 periods, direction, preprocessing
# - 更新 title 和 hypothesis

# 3. 测试新因子
python tools/codex_factor.py check factor_library.generated.my_momentum
python tools/codex_factor.py evaluate factor_library.generated.my_momentum
```

### 3. 组合多个特征

模板可以组合使用多个特征：

```python
def build_factor():
    graph = FeatureGraph()
    
    close = BaseRef("close")
    volume = BaseRef("volume")
    
    # 动量特征
    momentum = graph.add("pct_change", (close,), params={"periods": 20}, ...)
    
    # 成交量特征
    volume_avg = graph.add("rolling_mean", (volume,), params={"window": 20}, ...)
    volume_ratio = graph.add("divide", (volume, volume_avg), ...)
    
    # 组合信号：动量 * 成交量确认
    combined = graph.add("multiply", (momentum, volume_ratio), 
                         output_name="momentum_volume", node_id="combined", ...)
    
    definition = FactorDefinition(
        name="momentum_volume_combined",
        primary=combined,
        ...
    )
    return graph, definition
```

## 模板约束

所有模板遵循因果性约束：

✅ **允许**：
- 向前 shift: `df.shift(1)`, `df.shift(5)`
- 向前变化: `df.pct_change(5)`, `df.diff(10)`
- Rolling 窗口：`rolling(...).mean()`, `rolling(...).std()`
- 前向填充：`df.ffill()`

❌ **禁止**：
- 负向 shift: `df.shift(-1)` ⚠️ 使用未来数据
- 负向变化: `df.pct_change(-5)` ⚠️ 使用未来数据
- 向后填充：`df.bfill()`, `df.backfill()` ⚠️ 使用未来数据
- Center=True: `rolling(..., center=True)` ⚠️ 使用未来数据

## 预处理选项

所有模板支持以下预处理步骤（按顺序执行）：

```python
definition = FactorDefinition(
    preprocessing=(
        "rank_average",      # 横截面排序（0-1 百分位）
        "winsorize",         # 1%/99% 去极值
        "zscore",            # 横截面标准化（均值0，标准差1）
        "winsorized_zscore", # 先去极值再标准化（推荐）
    ),
    ...
)
```

## 中性化（高级）

模板可以添加中性化以控制暴露：

```python
# 需要添加暴露特征
industry = BaseRef("industry_code")  # 行业代码
market_cap = BaseRef("total_mv")     # 总市值

industry_dummies = graph.add("one_hot", (industry,), ...)
log_mv = graph.add("log", (market_cap,), ...)

definition = FactorDefinition(
    primary=momentum,
    exposure_refs=(industry_dummies, log_mv),  # 暴露特征
    neutralization={
        "min_samples": 3,       # 最小样本数
        "rank_deficiency": "nan"  # 秩亏处理
    },
    ...
)
```

## 评价参数调整

```python
evaluation = FactorEvaluationSpec(
    horizons=(1, 5, 10, 20),  # 预测期（交易日）
    quantiles=5,               # 分层数量（5=五分位）
    minimum_breadth=5,         # 每日最小横截面宽度
)
```

**建议**：
- 短期因子：horizons=(1, 5)
- 中期因子：horizons=(5, 10, 20)
- 长期因子：horizons=(10, 20, 60)
- 高频数据：minimum_breadth=10+
- 小股票池：minimum_breadth=5

## 资格阈值（可选）

```python
definition = FactorDefinition(
    objective_horizon=5,  # 主要评价期
    qualification_thresholds={
        "mean_ic": 0.02,           # IC >= 2%
        "ic_ir": 0.5,              # IC IR >= 0.5
        "coverage": 0.8,           # 覆盖率 >= 80%
        "positive_ic_ratio": 0.55, # 正 IC 比例 >= 55%
    },
    qualification_comparison="strict",  # "strict" 或 "lenient"
    ...
)
```

设置阈值后，结果将分类为：
- `"Passed"`: 所有阈值通过
- `"Unmet"`: 部分阈值未达标
- `"Invalid"`: 数据质量问题
- `"Diagnostic"`: 未设置阈值（默认）

## 股票池配置

```python
# 创业板 + 科创板
UNIVERSE_PREFIXES = ("300", "301", "688")

# 沪深主板
UNIVERSE_PREFIXES = ("000", "001", "600", "601", "603")

# 全市场（除北交所）
UNIVERSE_PREFIXES = ("000", "001", "002", "300", "301", "600", "601", "603", "688")

# 科创板
UNIVERSE_PREFIXES = ("688",)
```

## 测试模板

```powershell
# 运行所有因子测试
python -m pytest tests/test_codex_factor_runtime.py tests/test_factor_runtime_evaluator.py -v

# 运行因子研究 gate
python tools/factor_research_gate.py

# 性能基准测试
python tools/benchmark_quant_runtime.py paired --repeat 3 --stocks 10 --dates 20
```

## 下一步

1. **从模板开始**：选择最接近你假设的模板
2. **小步迭代**：先调整一个参数，评估效果
3. **记录假设**：在 `hypothesis` 字段清晰描述你的逻辑
4. **比较版本**：保存不同参数版本，使用 Web compare 对比
5. **组合因子**：当单因子稳定后，尝试组合多个信号

## 参考

- 因子运行时合同：`factor_runtime/contracts.py`
- 特征图 API：`quant_runtime/features/graph.py`
- 评价器文档：`factor_runtime/README.md`
- 工具命令：`tools/codex_factor.py --help`
