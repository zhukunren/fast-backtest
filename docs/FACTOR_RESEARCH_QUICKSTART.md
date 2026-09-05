# 因子研究快速入门

## 5 分钟开始因子研究

### 1. 使用模板快速创建因子

```powershell
# 列出可用模板
python -c "from factor_runtime.authoring_tools import list_templates; from pathlib import Path; templates = list_templates(Path.cwd()); print('\n'.join(f\"- {t['name']}: {t.get('title', 'N/A')}\" for t in templates if 'error' not in t))"

# 从动量模板创建新因子
python -c "from factor_runtime.authoring_tools import scaffold_from_template; from pathlib import Path; result = scaffold_from_template('momentum_template', 'my_momentum_5', repo_root=Path.cwd(), overrides={'periods': 5, 'horizons': [1, 5]}); print(f\"Created: {result.get('output_path', 'error')}\")"
```

### 2. 检查和验证因子

```powershell
# 检查因子源码（静态分析）
python tools/codex_factor.py check factor_library.generated.my_momentum_5

# 查看可用字段
python tools/codex_factor.py fields --configured
```

### 3. 评估因子性能

```powershell
# 运行因子评估
python tools/codex_factor.py evaluate factor_library.generated.my_momentum_5 \
    --start-date 2024-01-01 --end-date 2024-12-31

# 查看评估结果
# 结果保存在 output/factor_runs/ 目录
```

### 4. 批量比较因子

```python
from factor_runtime.authoring_tools import compare_factor_definitions
from pathlib import Path

modules = [
    "factor_library.templates.momentum_template",
    "factor_library.templates.volume_template",
    "factor_library.templates.volatility_template",
]

result = compare_factor_definitions(modules, repo_root=Path.cwd())

# 查看差异
for key, values in result["differences"].items():
    print(f"\n{key}:")
    for name, value in values.items():
        print(f"  {name}: {value}")
```

## 可用模板

### 动量因子 (momentum_template.py)
- **假设**：过去涨幅高的股票继续上涨
- **适用**：短中期趋势跟踪
- **参数**：调整 periods (5/10/20/60日)

### 成交量因子 (volume_template.py)
- **假设**：高相对成交量表示强确认
- **适用**：流动性分析、与动量组合
- **参数**：调整均值窗口、使用换手率

### 波动率因子 (volatility_template.py)
- **假设**：低波动率股票获得更高收益
- **适用**：低波异象、防御性组合
- **参数**：调整波动率窗口、方向

### 技术价值因子 (value_template.py)
- **假设**：远离高点的股票存在反弹机会
- **适用**：均值回归、超卖反弹
- **参数**：调整回看窗口

## 常用工作流

### 工作流 1：单因子迭代

```python
from factor_runtime.authoring_tools import scaffold_from_template, validate_factor_suite
from pathlib import Path

# 1. 创建因子变体
for periods in [5, 10, 20]:
    scaffold_from_template(
        'momentum_template',
        f'momentum_{periods}d',
        repo_root=Path.cwd(),
        overrides={'periods': periods}
    )

# 2. 批量验证
modules = [f'factor_library.generated.momentum_{p}d' for p in [5, 10, 20]]
result = validate_factor_suite(modules, repo_root=Path.cwd())
print(f"Valid: {result['valid']}/{result['total']}")

# 3. 评估每个因子（使用 CLI）
# python tools/codex_factor.py evaluate factor_library.generated.momentum_5d
# python tools/codex_factor.py evaluate factor_library.generated.momentum_10d
# python tools/codex_factor.py evaluate factor_library.generated.momentum_20d
```

### 工作流 2：多因子比较

```python
from factor_runtime.workflow import (
    compare_factor_metrics,
    rank_factors_by_metric,
    filter_qualified_factors,
    generate_research_report,
)
from pathlib import Path

# 假设已有评估结果
results = [...]  # List of FactorRunResult

# 1. 筛选合格因子
qualified = filter_qualified_factors(
    results,
    min_ic=0.02,
    min_ic_ir=0.5,
    min_coverage=0.8,
    classification="Passed"
)

print(f"Qualified: {len(qualified)}/{len(results)}")

# 2. 按指标排序
ranked = rank_factors_by_metric(qualified, "mean_ic", horizon=5)

print("\nTop 5 by IC@5:")
for i, item in enumerate(ranked[:5], 1):
    print(f"{i}. {item['factor_name']}: IC={item['value']:.4f}")

# 3. 生成研究报告
report = generate_research_report(
    results,
    output_path=Path("output/my_research_report.json")
)

print(f"\nReport saved: {report['total_factors']} factors analyzed")
print(f"Classifications: {report['classification_counts']}")
```

### 工作流 3：IC 时序分析

```python
from factor_runtime.workflow import (
    extract_daily_ic_series,
    calculate_rolling_ic_stats,
)

# 提取每日 IC
daily_ics = extract_daily_ic_series(result, horizon=5)

# 计算 20 日滚动统计
rolling = calculate_rolling_ic_stats(daily_ics, window=20)

# 分析稳定性
mean_ic = sum(r["rolling_mean_ic"] for r in rolling) / len(rolling)
mean_std = sum(r["rolling_std_ic"] for r in rolling) / len(rolling)

print(f"Average IC: {mean_ic:.4f}")
print(f"Average Volatility: {mean_std:.4f}")
print(f"Stability Ratio: {mean_ic/mean_std:.2f}" if mean_std > 0 else "N/A")
```

## 自定义因子参数

### 预处理选项

```python
# 原始因子值
preprocessing=()

# 横截面排序（推荐）
preprocessing=("rank_average",)

# 去极值
preprocessing=("winsorize",)

# 标准化
preprocessing=("zscore",)

# 组合（推荐）
preprocessing=("winsorize", "zscore")
```

### 评价参数

```python
evaluation = FactorEvaluationSpec(
    horizons=(1, 5, 10, 20),  # 预测期
    quantiles=5,               # 分层数
    minimum_breadth=5,         # 最小样本数
)
```

### 资格阈值

```python
definition = FactorDefinition(
    objective_horizon=5,
    qualification_thresholds={
        "mean_ic": 0.02,           # IC >= 2%
        "ic_ir": 0.5,              # IR >= 0.5
        "coverage": 0.8,           # 覆盖率 >= 80%
        "positive_ic_ratio": 0.55, # 正IC比例 >= 55%
    },
    qualification_comparison="strict",
)
```

## 测试和验证

```powershell
# 运行因子相关测试
python -m pytest tests/test_factor*.py tests/test_codex_factor*.py -v

# 运行作者工具测试
python -m pytest tests/test_factor_authoring_tools.py -v

# 运行工作流测试
python -m pytest tests/test_factor_workflow.py -v

# 运行完整因子研究 gate
python tools/factor_research_gate.py

# 性能基准测试
python tools/benchmark_quant_runtime.py paired --repeat 3 --stocks 10 --dates 20
```

## 因子库组织

```
factor_library/
├── templates/           # 模板（只读参考）
│   ├── momentum_template.py
│   ├── volume_template.py
│   ├── volatility_template.py
│   └── value_template.py
├── generated/          # 生成的因子（可编辑）
│   ├── m5.py
│   ├── my_momentum_5.py
│   └── ...
└── examples/           # 研究示例（待添加）
```

## 因子研究最佳实践

### 1. 从简单开始
- 使用模板创建第一个因子
- 先在短窗口测试（1-2个月）
- 验证因果性（无未来数据泄露）

### 2. 迭代优化
- 调整一个参数，观察效果
- 记录每个版本的假设
- 使用 compare 功能对比版本

### 3. 多维度验证
- IC 稳定性（时间维度）
- 分层单调性（横截面）
- 覆盖率（样本充足性）

### 4. 组合策略
- 单因子稳定后再组合
- 检查因子相关性
- 考虑因子正交化

### 5. 文档记录
- 清晰的假设描述
- 参数选择理由
- 失败尝试也记录

## 下一步

1. **可视化**：添加 IC 时序图、分层收益热力图
2. **因子组合**：多因子加权、正交化
3. **统计检验**：IC 显著性 t 检验
4. **Web 集成**：模板浏览器、在线对比

## 参考文档

- [因子库 README](../factor_library/README.md)
- [因子运行时文档](../factor_runtime/README.md)
- [模板使用指南](../factor_library/templates/README.md)
- [增强总结](./factor_research_enhancement_summary.md)
- [完整架构文档](./architecture/CURRENT_ARCHITECTURE.md)

## 常见问题

**Q: 模板无法导入？**
A: 确保在仓库根目录运行，并且 Python 路径正确。

**Q: 评估结果为 Diagnostic？**
A: 这是默认分类。设置 `qualification_thresholds` 以获得 Passed/Unmet 分类。

**Q: IC 值为 None？**
A: 检查数据覆盖率和 minimum_breadth 设置。

**Q: 如何添加基本面因子？**
A: 等待基础字段集扩展（PE、PB 等），当前可使用技术指标代理。

**Q: 如何并行评估多个因子？**
A: 使用进程池或分布式任务队列（待实现）。

---

**最后更新**: 2026-09-05
**状态**: ✅ 已验证并测试通过
