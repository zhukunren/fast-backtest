# Factor Library

因子库包含具体因子定义、八个可运行模板和由模板生成的研究候选。因子公式与策略执行链独立，
每个模块旁的 `.config.ini` 是评价 RunContract 的权威输入。

## 目录结构

```
factor_library/
├── generated/           # scaffold-template 生成、可编辑的因子和 .config.ini
└── templates/           # 八个 checked reference 模板和 .config.ini
    ├── momentum_template.py / volume_template.py / volatility_template.py
    ├── value_template.py / rsi_template.py / macd_template.py
    └── bollinger_template.py / event_driven_template.py
```

模板的真实公式、方向、周期和参数覆盖语义见 [templates/README.md](templates/README.md)。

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
# 列出模板并创建源码和配套 config.ini
python tools/codex_factor.py templates
python tools/codex_factor.py scaffold-template momentum_template my_momentum_10 --periods 10 --horizons 1,5,10

# 检查因子源码和权威配置
python tools/codex_factor.py check --module factor_library.generated.my_momentum_10

# 查看可用字段
python tools/codex_factor.py fields --configured

# 使用本地行情和完整交易日历评估，再生成研究报告
python tools/codex_factor.py evaluate --module factor_library.generated.my_momentum_10 --panel <panel.csv-or-parquet> --calendar <trade_calendar.csv-or-parquet> --output output/factor_runs/my_momentum_10
python tools/codex_factor.py report output/factor_runs/my_momentum_10 --output output/factor_research_report.json
```

`scaffold-template` 同时生成 `.py` 和 `.config.ini`。手动复制时必须同步复制配置，并修改
`FactorDefinition(name=...)` 和每个对应配置字段；源码/配置漂移会 fail closed。

## 测试

因子定义测试见 `tests/test_codex_factor_runtime.py` 和 `tests/test_factor_runtime_evaluator.py`。

Web 因子库测试见 `web/tests/test_factor_library_catalog.py`。

## 当前限制

- 当前只支持 `universe_mode=static_snapshot`（静态股票池快照）
- 不支持 point-in-time universe 或 survivorship bias control
- 默认 Web 只读入口包含 catalog/detail/compare，以及 generation 固定的 daily IC、layers、
  exposures；`horizon_decay` 位于 detail/compare payload。默认 host 拒绝 evaluate、activate 和 runs。
- M5 示例的 `classification=Diagnostic`，不能作为真实绩效证据

## 参考

- 因子运行时合同：`factor_runtime/contracts.py`
- 特征图 API：`quant_runtime/features/graph.py`
- 评价指标：`factor_runtime/evaluator.py`
- Web 因子目录：`web/factor_library/`
- 模板与参数覆盖：`factor_library/templates/README.md`
- 当前 CLI 工作流：`docs/FACTOR_RESEARCH_QUICKSTART.md`
