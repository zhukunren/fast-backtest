# 因子研究系统完整功能演示

> 历史演示记录。当前作者流程和结果合同以
> [因子研究快速入门](FACTOR_RESEARCH_QUICKSTART.md) 与
> [因子运行时说明](../factor_runtime/README.md) 为准；以下保留的命令已采用当前 CLI 语法。

## 🎯 概述

本文档演示因子研究系统的完整工作流程，从模板选择到结果分析，涵盖所有新增功能。

---

## 📋 功能清单

### CLI命令（4个）
1. `templates` - 列出所有可用模板
2. `scaffold-template` - 从模板创建因子
3. `compare` - 比较因子定义
4. `report` - 生成研究报告

### 可视化功能（4个）
1. `plot_ic_time_series` - IC时序图
2. `plot_layer_returns_heatmap` - 分层收益热力图
3. `plot_factor_comparison` - 因子对比图
4. `create_factor_dashboard` - 综合仪表盘

### 组合功能（5个）
1. `combine_factors_weighted` - 加权组合
2. `optimize_factor_weights` - 权重优化
3. `orthogonalize_factors` - 正交化
4. `analyze_factor_correlation` - 相关性分析
5. `filter_qualified_factors` - 筛选合格因子

### 模板（8个）
1. `momentum_template` - 动量因子
2. `volume_template` - 成交量因子
3. `volatility_template` - 波动率因子
4. `value_template` - 价值因子
5. `rsi_template` - RSI指标（新）
6. `macd_template` - MACD指标（新）
7. `bollinger_template` - 布林带（新）
8. `event_driven_template` - 事件驱动（新）

---

## 🚀 完整工作流演示

### 场景：开发和评估一个新的动量因子

#### Step 1: 浏览可用模板

```bash
# 列出所有模板
python tools/codex_factor.py templates

# 输出
{
  "status": "success",
  "total_templates": 8,
  "templates": [
    {
      "name": "momentum_template",
      "title": "动量因子模板",
      "family": "momentum",
      "direction": 1,
      "horizons": [1, 5, 10, 20]
    },
    {
      "name": "rsi_template",
      "title": "RSI Mean Reversion",
      "family": "technical",
      "direction": -1,
      "horizons": [1, 5, 10]
    },
    ...
  ]
}
```

#### Step 2: 从模板创建因子

```bash
# 创建一个10日动量因子
python tools/codex_factor.py scaffold-template \
    momentum_template \
    my_momentum_10 \
    --periods 10 \
    --horizons "1,5,10"

# 输出
{
  "status": "success",
  "module": "factor_library.generated.my_momentum_10",
  "output_path": "factor_library/generated/my_momentum_10.py",
  "source_lines": 82
}
```

生成的因子文件：`factor_library/generated/my_momentum_10.py`

```python
"""Candidate factor module: my_momentum_10."""
from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef


def build_factor():
    graph = FeatureGraph()
    close = BaseRef("close")
    
    # 计算10日收益率
    factor_value = graph.add(
        "pct_change",
        (close,),
        output_name="factor_value",
        node_id="factor_value",
        params={"periods": 10},
        lookback=10,
        warmup=10,
    )
    
    definition = FactorDefinition(
        name="my_momentum_10",
        primary=factor_value,
        evaluation=FactorEvaluationSpec(
            horizons=(1, 5, 10),
            quantiles=5,
            minimum_breadth=5
        ),
        family="momentum",
        title="10日动量因子",
        hypothesis="10日价格动量可以预测未来收益",
        # ... 其他配置
    )
    
    return graph, definition


FACTOR_FACTORY = build_factor
```

#### Step 3: 检查因子定义

```bash
# 验证因子定义是否正确
python tools/codex_factor.py check --module factor_library.generated.my_momentum_10

# 输出
{
  "status": "Passed",
  "module": "factor_library/generated/my_momentum_10.py",
  "config": "factor_library/generated/my_momentum_10.config.ini",
  "factor_definition_hash": "f3a9c1...",
  "feature_graph_hash": "b7e2d4...",
  "nodes": 15
}
```

#### Step 4: 评估因子

```bash
# 在真实数据上评估
python tools/codex_factor.py evaluate --module \
    factor_library.generated.my_momentum_10 \
    --panel data/stock_panel.parquet \
    --output output/my_momentum_10
```

评估完成后会生成：
- `output/my_momentum_10/summary.json` - 评估摘要
- `output/my_momentum_10/daily_ic.csv` - 每日IC
- `output/my_momentum_10/layer_returns.csv` - 分层收益
- `output/my_momentum_10/metrics.json` - 汇总指标

#### Step 5: 可视化结果

```python
from factor_runtime.visualization import create_factor_dashboard
from factor_runtime.contracts import FactorRunResult
from pathlib import Path
import json

# 加载评估结果
with open("output/my_momentum_10/summary.json") as f:
    result_dict = json.load(f)
    result = FactorRunResult.from_dict(result_dict)

# 创建完整的仪表盘
dashboard = create_factor_dashboard(
    result,
    output_dir=Path("output/my_momentum_10/dashboard")
)

print(f"仪表盘已创建: {dashboard['index_path']}")
# 输出: 仪表盘已创建: output/my_momentum_10/dashboard/index.html
```

仪表盘包含：
1. **IC时序图** - 显示每日IC和滚动统计
2. **分层收益热力图** - 显示各分位数表现
3. **因子相关矩阵** - 与其他因子的相关性
4. **统计摘要表** - 关键指标一览

#### Step 6: 创建变体并对比

```bash
# 创建20日动量因子
python tools/codex_factor.py scaffold-template \
    momentum_template \
    my_momentum_20 \
    --periods 20 \
    --horizons "1,5,10,20"

# 评估20日因子
python tools/codex_factor.py evaluate --module \
    factor_library.generated.my_momentum_20 \
    --panel data/stock_panel.parquet \
    --output output/my_momentum_20

# 比较两个因子的定义
python tools/codex_factor.py compare \
    factor_library.generated.my_momentum_10 \
    factor_library.generated.my_momentum_20

# 输出
{
  "count": 2,
  "differences": {
    "horizons": {
      "my_momentum_10": [1, 5, 10],
      "my_momentum_20": [1, 5, 10, 20]
    },
    "read_lookback": {
      "my_momentum_10": 10,
      "my_momentum_20": 20
    }
  },
  "factors": [...]
}
```

#### Step 7: 可视化对比

```python
from factor_runtime.visualization import plot_factor_comparison
import json

# 加载两个结果
with open("output/my_momentum_10/summary.json") as f:
    result1 = FactorRunResult.from_dict(json.load(f))

with open("output/my_momentum_20/summary.json") as f:
    result2 = FactorRunResult.from_dict(json.load(f))

# 生成对比图
plot_factor_comparison(
    [result1, result2],
    metric="mean_ic",
    horizon=5,
    output_path=Path("output/comparison_momentum.html")
)

# 对比多个指标
for metric in ["mean_ic", "rank_ic_ir", "mean_long_short"]:
    plot_factor_comparison(
        [result1, result2],
        metric=metric,
        horizon=5,
        output_path=Path(f"output/comparison_{metric}.html")
    )
```

#### Step 8: 生成研究报告

```bash
# 汇总多个因子的评估结果
python tools/codex_factor.py report \
    output/my_momentum_10 \
    output/my_momentum_20 \
    --output output/momentum_research_report.json

# 输出
{
  "status": "success",
  "report_path": "output/momentum_research_report.json",
  "total_factors": 2,
  "classification_counts": {
    "Passed": 2
  }
}
```

报告内容：
```json
{
  "schema_version": "factor-research-report-v1",
  "total_factors": 2,
  "classification_counts": {"Passed": 2},
  "family_counts": {"momentum": 2},
  "rankings": {
    "mean_ic": [
      {"factor_name": "my_momentum_20", "value": 0.045, ...},
      {"factor_name": "my_momentum_10", "value": 0.038, ...}
    ],
    "rank_ic_ir": [...],
    "mean_long_short": [...],
    "coverage": [...]
  },
  "factors": [...]
}
```

---

## 🔄 高级场景

### 场景2：因子组合优化

假设我们有3个表现不错的因子，想要组合它们：

```python
from factor_runtime.combination import (
    optimize_factor_weights,
    combine_factors_weighted,
    analyze_factor_correlation
)
from factor_runtime.contracts import FactorRunResult
import json

# 加载3个因子的评估结果
results = []
for name in ["momentum_10", "rsi_14", "volume_ratio"]:
    with open(f"output/{name}/summary.json") as f:
        results.append(FactorRunResult.from_dict(json.load(f)))

# Step 1: 分析相关性
correlation_analysis = analyze_factor_correlation(
    results,
    horizon=5,
    threshold=0.7
)

print("相关性矩阵:")
print(correlation_analysis["correlation_matrix"])

print("\n高度相关的因子对:")
for pair in correlation_analysis["redundant_pairs"]:
    print(f"  {pair['factor_a']} vs {pair['factor_b']}: {pair['correlation']:.2f}")

# 输出
# 相关性矩阵:
#                  momentum_10  rsi_14  volume_ratio
# momentum_10          1.00     0.25      0.42
# rsi_14               0.25     1.00      0.18
# volume_ratio         0.42     0.18      1.00
#
# 高度相关的因子对:
# (无高度相关的因子对 - 都低于0.7阈值)

# Step 2: 优化权重
weights = optimize_factor_weights(
    results,
    horizon=5,
    method="ir_weighted"
)

print("\n优化后的权重:")
for name, weight in weights.items():
    print(f"  {name}: {weight:.3f}")

# 输出
# 优化后的权重:
#   momentum_10: 0.352
#   rsi_14: 0.285
#   volume_ratio: 0.363

# Step 3: 创建组合因子
combined = combine_factors_weighted(
    results,
    weights=list(weights.values()),
    name="optimized_combo"
)

print(f"\n组合因子 '{combined['name']}' 已创建")
```

### 场景3：因子正交化

当两个因子高度相关时，可以正交化：

```python
from factor_runtime.combination import orthogonalize_factors

# 假设momentum和trend高度相关
results_to_orthogonalize = [momentum_result, trend_result]

# 方法1: Gram-Schmidt正交化
ortho_gs = orthogonalize_factors(
    results_to_orthogonalize,
    method="gram_schmidt"
)

print("Gram-Schmidt正交化:")
print(f"  方法: {ortho_gs['method']}")
print(f"  因子: {ortho_gs['factors']}")

# 方法2: PCA
ortho_pca = orthogonalize_factors(
    results_to_orthogonalize,
    method="pca"
)

print("\nPCA正交化:")
print(f"  主成分数: {len(ortho_pca['factors'])}")
print(f"  解释方差比: {ortho_pca.get('explained_variance_ratio', 'N/A')}")
```

### 场景4: 批量创建和验证

```python
from factor_runtime.authoring_tools import (
    scaffold_from_template,
    validate_factor_suite
)
from pathlib import Path

# 批量创建多个动量因子
periods = [5, 10, 20, 60]
factor_modules = []

for period in periods:
    result = scaffold_from_template(
        "momentum_template",
        f"momentum_{period}",
        repo_root=Path.cwd(),
        overrides={
            "periods": period,
            "horizons": [1, 5, 10, 20]
        }
    )
    factor_modules.append(result["module"])
    print(f"创建: {result['module']}")

# 批量验证
print("\n批量验证...")
validation_results = validate_factor_suite(
    factor_modules,
    repo_root=Path.cwd()
)

print(f"\n验证结果:")
print(f"  总数: {validation_results['total']}")
print(f"  通过: {validation_results['passed']}")
print(f"  失败: {validation_results['failed']}")

if validation_results["failed"] > 0:
    print("\n失败的因子:")
    for name, errors in validation_results["errors"].items():
        print(f"  {name}:")
        for error in errors:
            print(f"    - {error}")
```

### 场景5: 筛选高质量因子

```python
from factor_runtime.workflow import filter_qualified_factors, rank_factors_by_metric
import json

# 加载所有评估结果
all_results = []
result_dirs = Path("output").glob("*/summary.json")

for summary_path in result_dirs:
    with open(summary_path) as f:
        all_results.append(FactorRunResult.from_dict(json.load(f)))

print(f"总共加载了 {len(all_results)} 个因子结果")

# Step 1: 筛选合格因子
qualified = filter_qualified_factors(
    all_results,
    min_ic=0.03,           # 最小IC > 3%
    min_ic_ir=0.8,         # 最小IR > 0.8
    min_coverage=0.8,      # 最小覆盖率 > 80%
    classification="Passed"
)

print(f"\n合格因子: {len(qualified)} 个")

# Step 2: 按不同指标排名
metrics = ["mean_ic", "rank_ic_ir", "mean_long_short", "coverage"]

for metric in metrics:
    ranked = rank_factors_by_metric(qualified, metric, horizon=5)
    
    print(f"\n按 {metric} 排名 (Top 5):")
    for i, factor in enumerate(ranked[:5], 1):
        print(f"  {i}. {factor['factor_name']}: {factor['value']:.4f}")

# 输出示例
# 按 mean_ic 排名 (Top 5):
#   1. momentum_20: 0.0452
#   2. macd_fast: 0.0421
#   3. rsi_14: 0.0398
#   4. volume_ratio: 0.0376
#   5. momentum_10: 0.0355
```

---

## 🎨 可视化完整示例

### 创建专业的因子分析报告

```python
from factor_runtime.visualization import (
    plot_ic_time_series,
    plot_layer_returns_heatmap,
    plot_factor_comparison,
    plot_factor_correlation_matrix,
    create_factor_dashboard
)
from pathlib import Path
import json

# 加载因子结果
with open("output/my_factor/summary.json") as f:
    result = FactorRunResult.from_dict(json.load(f))

# 创建输出目录
viz_dir = Path("output/my_factor/visualizations")
viz_dir.mkdir(parents=True, exist_ok=True)

# 1. IC时序图（多个预测期）
for horizon in [1, 5, 10, 20]:
    plot_ic_time_series(
        result,
        horizon=horizon,
        metric="rank_ic",
        rolling_window=20,
        output_path=viz_dir / f"ic_series_h{horizon}.html"
    )

# 2. 分层收益热力图
for horizon in [1, 5, 10, 20]:
    plot_layer_returns_heatmap(
        result,
        horizon=horizon,
        output_path=viz_dir / f"heatmap_h{horizon}.html"
    )

# 3. 如果有多个因子，创建对比图
if len(all_results) > 1:
    plot_factor_comparison(
        all_results,
        metric="mean_ic",
        horizon=5,
        output_path=viz_dir / "comparison.html"
    )
    
    # 相关性矩阵
    plot_factor_correlation_matrix(
        all_results,
        horizon=5,
        output_path=viz_dir / "correlation_matrix.html"
    )

# 4. 创建综合仪表盘
dashboard = create_factor_dashboard(
    result,
    output_dir=viz_dir / "dashboard"
)

print(f"✅ 所有可视化已创建")
print(f"📊 仪表盘: {dashboard['index_path']}")
print(f"📁 可视化目录: {viz_dir}")
```

---

## 📝 最佳实践

### 1. 因子命名规范
```python
# 好的命名
"momentum_20"          # 清晰的策略+参数
"rsi_14_mean_revert"   # 指标+周期+逻辑
"volume_spike_3sigma"  # 特征+阈值

# 避免的命名
"factor1"              # 无意义
"my_test"              # 不描述性
"new_factor_v2"        # 版本号不是参数
```

### 2. 模板选择指南

| 策略类型 | 推荐模板 | 适用场景 |
|---------|---------|---------|
| 趋势跟踪 | `momentum_template` | 中长期趋势，牛市 |
| 均值回归 | `rsi_template`, `bollinger_template` | 震荡市场，超买超卖 |
| 流动性 | `volume_template` | 需要成交量确认 |
| 波动率 | `volatility_template` | 低波异象策略 |
| 技术复合 | `macd_template` | 多维度确认 |
| 事件驱动 | `event_driven_template` | 异常事件捕捉 |

### 3. 参数调优流程

```python
# 步骤1: 创建参数网格
param_grid = {
    "periods": [5, 10, 20, 60],
    "horizons": [[1, 5], [1, 5, 10], [5, 10, 20]],
    "direction": [1, -1]
}

# 步骤2: 批量创建
for periods in param_grid["periods"]:
    for horizons in param_grid["horizons"]:
        for direction in param_grid["direction"]:
            name = f"momentum_{periods}_d{direction}"
            scaffold_from_template(
                "momentum_template",
                name,
                overrides={
                    "periods": periods,
                    "horizons": horizons,
                    "direction": direction
                }
            )

# 步骤3: 批量评估
# 步骤4: 筛选最优参数
# 步骤5: 精细调优
```

### 4. 性能优化建议

```python
# 1. 使用批量验证而不是逐个验证
validate_factor_suite(all_modules)  # ✅
# 而不是
for module in all_modules:
    check_factor_source(module)     # ❌

# 2. 生成可视化时指定输出路径
plot_ic_time_series(result, output_path=path)  # ✅
# 而不是
fig = plot_ic_time_series(result)
fig.savefig(path)                              # ❌

# 3. 一次性创建仪表盘
create_factor_dashboard(result, output_dir)    # ✅
# 而不是
plot_ic_time_series(...)
plot_layer_returns_heatmap(...)
...                                            # ❌
```

---

## 🔧 故障排除

### 问题1: 模板加载失败

```bash
# 错误
ImportError: cannot import name 'build_factor'

# 解决
# 1. 检查模板文件是否存在
python tools/codex_factor.py templates

# 2. 验证模板格式
python tools/codex_factor.py check --module factor_library.templates.momentum_template
```

### 问题2: 可视化生成失败

```python
# 错误
ValueError: No daily records found for horizon 5

# 解决
# 1. 检查评估结果是否包含该预测期
print(result.metrics)  # 查看有哪些预测期

# 2. 使用存在的预测期
available_horizons = [m.horizon for m in result.metrics]
plot_ic_time_series(result, horizon=available_horizons[0])
```

### 问题3: 因子组合权重全为0

```python
# 原因: 所有因子的IC都是负数

# 解决: 使用绝对值或equal权重
weights = optimize_factor_weights(
    results,
    method="equal"  # 改用等权重
)
```

---

## 🎓 学习路径

### 初学者（第1-2周）
1. ✅ 使用现有模板创建因子
2. ✅ 理解因子评估指标
3. ✅ 学习基本可视化

### 进阶（第3-4周）
4. ✅ 自定义模板参数
5. ✅ 使用对比和报告功能
6. ✅ 尝试因子组合

### 高级（第5-8周）
7. ✅ 开发自己的模板
8. ✅ 优化因子权重
9. ✅ 构建因子库

### 专家（第9周+）
10. ✅ 自动化研究流程
11. ✅ 集成到生产系统
12. ✅ 贡献新功能

---

## 📚 参考资源

### 内部文档
- `factor_library/README.md` - 因子库概览
- `factor_runtime/README.md` - 运行时文档
- `factor_library/templates/README.md` - 模板详细说明
- `docs/FACTOR_RESEARCH_QUICKSTART.md` - 快速入门
- `docs/PRIORITY_TASKS_COMPLETION.md` - 功能完成报告

### 代码示例
- `tests/test_factor_visualization.py` - 可视化示例
- `tests/test_factor_combination.py` - 组合示例
- `tests/test_factor_authoring_tools.py` - 作者工具示例

### CLI帮助
```bash
python tools/codex_factor.py --help
python tools/codex_factor.py templates --help
python tools/codex_factor.py scaffold-template --help
python tools/codex_factor.py compare --help
python tools/codex_factor.py report --help
```

---

## 🎉 总结

因子研究系统现已具备完整的研发能力：

1. **8个模板** - 覆盖主要因子类型
2. **4个CLI命令** - 高效的命令行工具
3. **完整可视化** - 专业级图表
4. **因子组合** - 优化和正交化
5. **自动化报告** - 一键生成研究报告

从模板选择到最终报告，整个流程完全自动化！🚀
