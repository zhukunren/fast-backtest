# Factor Library Templates

因子模板目录提供了开箱即用的因子研究起点。每个模板都是完整可运行的因子定义，包含详细注释和自定义指南。

## 可用模板

### 基础模板 (Basic Templates)

#### 1. Momentum Template (`momentum_template.py`)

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
- 通过 `scaffold-template --periods` 覆盖 `FACTOR_PERIODS` 调整回看窗口（5日、10日、60日等）
- 设置 `direction=-1` 用于反转因子
- 添加预处理如 `preprocessing=("rank_average",)` 提高稳定性

#### 2. Volume Template (`volume_template.py`)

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

#### 3. Volatility Template (`volatility_template.py`)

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

#### 4. Value Template (`value_template.py`)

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

### 技术指标模板 (Technical Indicators)

#### 5. RSI Template (`rsi_template.py`)

**RSI 均值回归因子** - 基于相对强弱指标的反转策略

```python
# 假设：RSI 超卖水平（<30）预示反弹机会
feature = RSI(14)  # 原始 RSI
direction = -1  # 评价器反向排序，买入低 RSI（超卖）
horizons = (1, 5, 10)
```

**适用场景**：
- 短期均值回归
- 震荡市场
- 超卖反弹策略

**自定义方向**：
- 调整 `periods` 参数（6/14/24）
- 修改超卖/超买阈值
- 尝试 RSI 背离信号

#### 6. MACD Template (`macd_template.py`)

**MACD 趋势跟踪因子** - 基于快慢均线差值的动量策略

```python
# 假设：正的 MACD 柱状图表示上升趋势
feature = MACD_histogram(12, 26, 9)
direction = 1  # 跟随趋势
horizons = (1, 5, 10, 20)
```

**适用场景**：
- 中期趋势跟踪
- 趋势市场
- 动量确认

**自定义方向**：
- 调整快速/慢速/信号线周期
- 使用 MACD 线与信号线交叉
- 结合成交量确认

#### 7. Bollinger Bands Template (`bollinger_template.py`)

**布林带均值回归因子** - 基于价格偏离带宽的策略

```python
# 假设：价格接近下轨时预示反弹
feature = percent_b - 0.5  # 原始居中 %B
direction = -1  # 评价器反向排序，买入下轨附近
horizons = (1, 5, 10)
```

**适用场景**：
- 震荡市场均值回归
- 超卖/超买识别
- 波动率自适应策略

**自定义方向**：
- 调整周期和标准差倍数
- 尝试带宽收缩信号（挤压）
- 结合其他技术指标

### 事件驱动模板 (Event-Driven)

#### 8. Event Driven Template (`event_driven_template.py`)

**事件驱动因子** - 事件标记 + 动量确认

```python
# 假设：成交量突破事件结合正动量预示上涨
event = volume > 2 * avg_volume(20)
momentum = close.pct_change(5)
feature = event * momentum
direction = 1
```

**适用场景**：
- 事件驱动策略
- 基本面事件 + 技术确认
- 催化剂捕捉

**自定义方向**：
- 替换事件定义（跳空、新高、财报等）
- 调整确认窗口
- 添加事件衰减机制

## 使用方法

### 1. 直接使用模板

```powershell
# 列出所有模板
python tools/codex_factor.py templates

# 检查模板源码
python tools/codex_factor.py check --module factor_library.templates.momentum_template

# 查看可用字段
python tools/codex_factor.py fields --configured

# 运行模板评估。日期、周期和阈值由模板的 .config.ini 权威控制。
python tools/codex_factor.py evaluate --module factor_library.templates.momentum_template \
    --panel <panel_path> --calendar <trade_calendar_path> --output output/factor_runs/momentum_template
```

### 2. 基于模板创建新因子

```powershell
# 使用新的 scaffold-template 命令
python tools/codex_factor.py scaffold-template momentum_template my_momentum_10 \
    --periods 10 --horizons "1,5,10"

# 创建 RSI 因子变体
python tools/codex_factor.py scaffold-template rsi_template my_rsi_6 --periods 6

# 创建 MACD 因子（使用默认参数）
python tools/codex_factor.py scaffold-template macd_template my_macd
```

`scaffold-template --periods` 只覆盖每个模板显式声明的 `FACTOR_PERIODS`：动量、成交量、
波动率、技术价值和 Bollinger 使用主窗口；RSI 使用 RSI 窗口；MACD 使用慢 EMA；事件模板
使用动量确认窗口。MACD 的快 EMA/信号线、Bollinger 的标准差倍数和事件阈值需要在生成源码中
显式修改。`--direction` 与 `--horizons` 会同时生成匹配的 `config.ini`；horizons 改动会同步
`label_tail`，若旧目标周期不再存在则目标周期改为最小的新 horizon。

手动复制仅适合需要修改模板结构的场景。必须复制 `.py` 和对应 `.config.ini`，同时更新
`FactorDefinition(name=...)`、`source_file`、标题、公式描述、周期、方向和其他重复声明；然后使用：

```powershell
python tools/codex_factor.py check --module factor_library.generated.my_momentum --config projects/factor_research/src/factor_library/generated/my_momentum.config.ini
python tools/codex_factor.py evaluate --module factor_library.generated.my_momentum --config projects/factor_research/src/factor_library/generated/my_momentum.config.ini --panel <panel_path> --calendar <trade_calendar_path> --output output/factor_runs/my_momentum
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
        "rank_average",      # 横截面平均并列名次（从 1 开始）
        "pct_rank",          # 横截面平均并列百分位（0-1）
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
# 仅当 panel 已提供数值 total_mv 和 industry_code 字段时声明这些控制列。
market_cap = BaseRef("total_mv")
industry = BaseRef("industry_code")
log_mv = graph.add("log", (market_cap,), output_name="log_mv", node_id="log_mv")
industry_group = graph.add("identity", (industry,), output_name="industry_group", node_id="industry_group")

definition = FactorDefinition(
    primary=momentum,
    exposure_refs=(log_mv, industry_group),
    neutralization={
        "group_ref": "industry_group",  # 分组控制列，不进入连续回归矩阵
        "min_samples": 10,
        "rank_deficiency": "nan",
    },
    ...
)
```

需要加权回归时，再将一个已声明的数值 `FeatureRef` 命名为 `weight_ref`。连续暴露的系数和
中性化前后相关性会写入 `exposure_report.json`；分组、权重和秩亏状态也会被记录。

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

## 结果解读

每个模板评价后都会写出 `daily_ic.json`、`layer_returns.json`、`exposure_report.json` 和
`horizon_decay.json`。方向先作用于因子值，再生成 Q1 到 QN 分位：Q1 始终表示方向调整后最高的
因子值。分层文件会记录 Q1-QN 标签收益差、单调性、完整分位日期和成员更替；暴露文件在启用
中性化时记录拟合质量和前后相关性；衰减文件记录各预测期相对最短周期的 RankIC 保留率。

这些都是前瞻标签研究诊断。多日 horizon 的标签重叠，分层累计收益和 Q1-QN 差不能解释为扣成本、
可执行组合净值。完整字段和 Web 读取接口见 [Factor Runtime](../../factor_runtime/README.md)。

## 资格阈值（可选）

```python
definition = FactorDefinition(
    objective_horizon=5,  # 主要评价期
    qualification_thresholds={
        "min_mean_rank_ic": 0.02,  # Rank IC > 2%
        "min_rank_ic_ir": 0.5,     # Rank IC IR > 0.5
        "min_coverage": 0.8,       # 覆盖率 > 80%
        "min_mean_long_short": 0.01,
    },
    qualification_comparison="strict",  # "strict" 或 "inclusive"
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
python -m pytest tests/factors/test_codex_factor_runtime.py tests/factors/test_factor_runtime_evaluator.py -v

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

- 因子运行时合同见 [contracts.py](../../factor_runtime/contracts.py)。
- 特征图 API：`src/quant_runtime/features/graph.py`
- 评价器文档：`factor_runtime/README.md`
- 工具命令：`tools/codex_factor.py --help`
