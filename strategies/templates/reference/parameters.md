# 类型化参数与业务量纲

Status: canonical reference

## 类型化参数

参数 schema 和运行覆盖均写在 `STRATEGY_META`：

```python
from strategies.api import resolve_declared_parameters


STRATEGY_META = {
    "strategy_parameter_specs": {
        "lookback": {
            "type": "int",
            "default": 20,
            "min": 2,
            "max": 500,
            "description": "Rolling lookback",
        }
    },
    "runtime_parameters": {"lookback": 60},
}

PARAMETERS = resolve_declared_parameters(STRATEGY_META)
```

未声明的覆盖、错误类型、越界值和非法 choice 都直接失败。resolved parameters 会进入完整合同和
hash，保证同一源码在不同参数下具有不同、可审计的运行身份。

## 生产参数圆整规则

进入生产或 `strategy_library.validated` 之前，所有策略可调参数必须按业务量纲圆整，禁止直接
保留训练搜索生成的高精度小数阈值。收益率和比例按百分比百分点或固定业务步长圆整（例如
`0.04` 表示 4%、`0.085` 表示 8.5%）；归一化指标通常不超过两位业务小数，比例比率通常
保留一位小数，交易日/窗口/数量/金额使用整数，权重和评分系数通常保留不超过两位小数。
圆整发生在信号比较或评分计算之前；只在 UI、报告或 JSON 展示层四舍五入不合格。

圆整是量纲感知的：`0.04` 表示 4% 的小数口径，不能因为规则要求“圆整”而直接截断为整数 `0`。
例外仅限明确的数据单位或数值稳定性需要，并且必须在参数合同或研究证据中记录原因。生产
晋级必须使用圆整后的源码重新完成固定窗口、样本外、成本压力和稳健性验证。

正式验证仅在用户明确要求时进入，见 [验证边界](validation.md)。
