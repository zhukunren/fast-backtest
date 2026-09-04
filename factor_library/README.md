# Factor Library

因子库包含具体因子定义、模板和研究示例。

## 目录结构

```
factor_library/
├── generated/           # 生成的因子定义
│   └── m5.py           # M5 五日动量因子示例
├── templates/          # 因子模板（待添加）
└── examples/           # 因子研究示例（待添加）
```

## 因子定义规范

每个因子模块必须：

1. **导出 `FACTOR_FACTORY` 或 `build_factor` 函数**
   - 返回 `(FeatureGraph, FactorDefinition)` 元组
   - 使用 `quant_runtime.features.FeatureGraph` 构建特征图
   - 使用 `factor_runtime.FactorDefinition` 定义因子元数据

2. **遵循因果性约束**
   - 禁止负向 shift: `df.shift(-1)`
   - 禁止负向 pct_change: `df.pct_change(-1)`
   - 禁止 forward-fill: `df.bfill()`, `df.backfill()`
   - 禁止 center=True 的滚动计算

3. **声明必要的元数据**
   - `name`: 因子唯一标识
   - `primary`: 主特征引用 (FeatureRef)
   - `direction`: 因子方向 (1=正向, -1=反向)
   - `universe_prefixes`: 股票池前缀（如 `("300", "301", "688")`）
   - `evaluation`: 评价规格 (FactorEvaluationSpec)

## 示例：M5 五日动量因子

```python
from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef

def build_factor():
    graph = FeatureGraph()
    close = BaseRef("close")
    
    m5 = graph.add(
        "pct_change",
        (close,),
        output_name="m5",
        node_id="m5",
        params={"periods": 5},
        lookback=5,
        warmup=5,
        scope="stock",
    )
    
    definition = FactorDefinition(
        name="m5",
        primary=m5,
        direction=1,
        universe_prefixes=("300", "301", "688"),
        evaluation=FactorEvaluationSpec(
            horizons=(1, 5, 10, 20),
            quantiles=5,
            minimum_breadth=5,
        ),
        family="momentum",
        title="M5 五日动量",
        hypothesis="过去 5 个交易日收盘收益为正且更高的创业板/科创板股票，作为横截面动量候选。",
    )
    
    return graph, definition

FACTOR_FACTORY = build_factor
```

## 工具入口

```powershell
# 检查因子源码
python tools/codex_factor.py check <module>

# 查看可用字段
python tools/codex_factor.py fields --configured

# 运行因子评估
python tools/codex_factor.py evaluate <module> --start-date 2024-01-01 --end-date 2024-12-31
```

## 测试

因子定义测试见 `tests/test_codex_factor_runtime.py` 和 `tests/test_factor_runtime_evaluator.py`。

Web 因子库测试见 `web/tests/test_factor_library_catalog.py`。

## 当前限制

- 当前只支持 `universe_mode=static_snapshot`（静态股票池快照）
- 不支持 point-in-time universe 或 survivorship bias control
- Web 只读入口：catalog/detail/compare 可用，evaluate/runs 接口尚未开放
- M5 示例的 `classification=Diagnostic`，不能作为真实绩效证据

## 参考

- 因子运行时合同：`factor_runtime/contracts.py`
- 特征图 API：`quant_runtime/features/graph.py`
- 评价指标：`factor_runtime/evaluator.py`
- Web 因子目录：`web/factor_library/`
