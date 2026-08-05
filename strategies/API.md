# Strategy Authoring API

Status: active

`strategies.api` 是策略模块唯一允许依赖的公共入口。策略不得从
`strategies.base`、`strategies.factory`、`strategies.templates.runtime`、`core`、`data` 或
`trading` 的实现模块导入作者接口。仓库不提供旧路径转发、别名 shim、双轨解析或静默降级。

## 最小策略合同

`execution_mode` 决定引擎的唯一信号入口：`panel` 只接受完整行情 panel，`single` 只接受单票
frame，`fixed_rebalance` 只走声明式目标权重配置。panel 是 `curve` / `assess` 的执行形状，不等于
所有作者 hook 都直接接收完整市场。

普通 `rule` / `factor` 策略以 `strategies/templates/iterative_template.py` 为唯一默认起点：作者在
单只股票 frame 上实现特征、条件和优先级，`TemplateRuntime` 适配出引擎要求的 panel hooks。只有
确实需要整市场向量化或跨股票计算时才使用专家 `scaffold --profile panel`，直接实现下面的完整
panel 公共合同。profile 只选择作者输入和装配方式，不限制算法、模型、辅助代码或公开 API。

类式 direct full-panel 策略从公共 API 导入基类：

```python
import pandas as pd

from strategies.api import BaseStrategy, finalize_signals


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "execution_mode": "panel",
        "name": "my_daily_strategy",
        "sort_spec": ["-score"],
        "portfolio_num_j": 2,
        "portfolio_num_i": 2,
    }

    def build_panel_features(self, panel):
        work = panel.copy()
        work["__author_row_order__"] = range(len(work))
        work = work.sort_values(["stock_code", "trade_date"], kind="mergesort")
        work["momentum"] = work.groupby("stock_code", sort=False)["close"].pct_change(20)
        return (
            work.sort_values("__author_row_order__", kind="mergesort")
            .drop(columns="__author_row_order__")
        )

    def build_panel_signals(self, panel):
        out = panel.copy()
        out["score"] = 0.0
        return finalize_signals(
            out,
            pd.Series(False, index=out.index),
            pd.Series(False, index=out.index),
        )
```

标准 rule/factor 路径使用 `create_template_runtime()`；direct full-panel 路径可使用
`create_strategy_class()`，二者都只从 `strategies.api` 导入。模块必须导出一个零参数 `Strategy`
类。标准信号列只能由
`finalize_signals()` 或模板 runtime 写入；策略不得直接写
`direction`、`buy_signal_raw`、`sell_signal_raw`、`buy_signal`、`sell_signal` 或
`next_up_limit_ok`。

`sort_spec` 只能引用策略生成的数值优先级列。所有买入候选行上的排序值必须是非布尔的有限实数；
数字字符串、`NaN` 和正负无穷不会被转换或降级处理。`stock_code` 由框架自动追加为确定性并列键，
不应写进 `sort_spec`。

## 加载生命周期

`load_strategy_descriptor()` 是加载后的唯一事实源：

```text
import module
-> instantiate Strategy
-> parse CompleteStrategySpec once
-> resolve typed parameters once
-> derive hooks and StrategyRequirements
-> publish LoadedStrategyDescriptor
-> runtime preflight
-> execute
```

`LoadedStrategyDescriptor.contract` 持有完整合同。`spec`、`risk_control`、`advanced` 和
`parameters` 是该合同的只读投影；runner、metadata 和 `strategy_spec.json` 使用同一个合同及
`contract_hash`，不会再次从模块拼装配置。

## Panel 阶段

引擎看到的 panel 阶段顺序固定为：

```text
read and normalize price panel
-> inject declared PIT auxiliary data and reference series
-> build_panel_features
-> inject market rank and breadth columns
-> apply declared cross-section transforms
-> build_panel_signals
-> engine signal processing and execution
```

`build_panel_features()` 必须保留全部键、行数、行序和 OHLCV。`build_panel_signals()` 可以
返回完整 panel 或键保持投影，但仍须保留全部 `trade_date + stock_code` 行及顺序。横截面变换
由 `cross_section_transform_specs` 声明；不要在单票 frame 中伪造市场排名。

在标准 rule/factor 路径中，上述两个 public hooks 由 `TemplateRuntime` 提供：单票作者 hook 只处理
runtime 已按 `trade_date` 排序的单只证券 frame；需要 market rank/breadth 时，在
`build_panel_feature_sources()` 中产生声明的单票源列（scaffold 会在其内提供
`market_feature_sources()` 辅助函数）。专家 panel profile 直接处理完整 panel，并在
`build_panel_features()` 中同时产生所有声明的 rank/aggregate/passthrough 源列，不再定义单票
market-source hook。

panel、single、fixed_rebalance 是互斥执行阶段。panel 和 `use_market_features` 策略固定读取
`auto`、`parquet` 或 `summary_table` 的完整 panel；缺少 panel 或所需 hook 会在执行前失败，
不会回退到另一条路径。single 只解析 `build_single_signals(frame)`，fixed_rebalance 不解析信号 hook。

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

## PIT 与参考序列

公共工具包括：

- `StrategyDataInputs`
- `point_in_time_join()` / `point_in_time_join_many()`
- `align_reference_series()`
- `apply_declared_data_inputs()`

辅助数据必须使用真实 `available_at`，框架只做向后 as-of 或精确日期连接，并验证输出未使用晚于
信号日的信息。声明 PIT 或 reference 输入会强制要求完整 panel 数据源；程序化 batch 调用通过
`strategy_data_inputs` 提供已加载 frame。当前标准
`main.py` session 没有通用数据 provider，因此 bootstrap 不宣称支持该能力；声明后会在
preflight 显式失败，而不是忽略数据合同。

## 组合高级合同

以下公共类型和校验器已经可用于 schema、scaffold、静态检查及独立工具：

- `PositionPolicySpec`
- `PortfolioConstructionSpec`
- `TargetWeightContext`
- `TargetWeightPlan`
- `validate_target_weights()`
- `build_target_weights` hook 合同

现有 V1 signal engines 尚未消费 `PositionPolicySpec`，配置驱动的 `fixed_rebalance` 也不会调用策略
的 `build_target_weights`。标准 bootstrap 因此对 `position_policy`、`portfolio_construction` 和
`target_weight_decision` 执行 fail-closed preflight。新增执行支持时应使用独立 engine ownership，
不能把策略权重语义隐式塞进现有 `fixed_rebalance`，也不能保留两套解释路径。

## 当前运行能力

| 能力 | 标准 V1 session | 程序化工具 | 行为 |
| --- | --- | --- | --- |
| 单票时序、TopN、择时、市场 rank/breadth | 支持 | 支持 | 现有 signal engines 执行 |
| panel features / panel signals | 支持 | 支持 | 强制完整 panel 和 `execution_mode=panel` |
| cross-section transforms | 支持 | 支持 | 在 panel signals 前执行 |
| typed parameters | 支持 | 支持 | 加载时解析并写入合同 hash |
| PIT auxiliary / reference series | 无通用 provider | 支持传入 `StrategyDataInputs` | 标准 session preflight 拒绝 |
| position / portfolio / target weight | 不支持 | schema 和校验工具可用 | 标准 session preflight 拒绝 |

能力注册表描述依赖、输入、hook 和运行前提，不是指标或模型白名单。日线 OHLCV 策略通常已经由
时序特征、市场 rank/breadth、panel、择时、类型化参数和引擎风控覆盖；只有策略确实需要新的
数据所有权或执行语义时，才应增加高级工具。

查询时显式传 `--runtime v1`，使每项记录同时返回当前标准 runtime 的 `status`、缺失能力和原因。
`--available-only` 只隐藏当前 runtime 不可执行的注册项，不代表底层数据一定完整。字段目录与当前
配置请求列分别通过 `fields` 和 `fields --configured` 查看：

```powershell
python tools/codex_strategy.py capabilities --runtime v1 --available-only
python tools/codex_strategy.py capabilities --runtime v1 --id <capability> --json
python tools/codex_strategy.py fields --id <field> --json
python tools/codex_strategy.py fields --configured
```

## 验证入口

```powershell
python tools/codex_strategy.py capabilities --runtime v1 --id <capability> --json
python tools/codex_strategy.py fields --configured
python tools/codex_strategy.py scaffold --name <name> --profile <rule|factor|panel> --runtime v1
python tools/codex_strategy.py backtest --module strategy_library.generated.<name> --start-time <yyyymmdd> --end-time <yyyymmdd>
python tools/codex_strategy.py check --module strategy_library.generated.<name>
python tools/validate_strategy_spec.py strategy_library.generated.<name>
```

普通单策略循环直接运行固定的 `backtest` 命令；独立 `check` 和 spec validator 是按需诊断，不是
前置门禁。capability 和 scaffold 同样不是普通 OHLCV 策略的前置步骤。scaffold 默认拒绝标准 V1
不可用的能力；`--allow-unavailable-runtime` 只允许为 schema 或自备程序化 runtime 生成源码，
不会使该模块在标准 V1 session 中变为可执行。

`validate_strategy_module()`、`probe_strategy_behavior()` 和 runtime preflight 均从
`strategies.api` 暴露。不存在第二套 spec validator 或可选 loader fallback。
