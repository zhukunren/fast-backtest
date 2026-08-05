# AI Strategy Contract

Status: optional deep reference

策略模块只从 `strategies.api` 导入公共接口，并导出零参数 `Strategy`。执行模式必须明确：

| 模式 | 必需入口 | 适用运行 |
| --- | --- | --- |
| `panel` | `build_panel_features(panel)`、`build_panel_signals(panel)` | `curve`、`assess` |
| `single` | `build_single_signals(frame)` | `single` |
| `fixed_rebalance` | 无策略信号 hook | 声明式目标权重再平衡 |

## Authoring paths

panel 是 `curve` / `assess` 的执行形状，不是唯一的作者输入形状：

- 默认 `rule` / `factor`：从 `iterative_template.py` 开始，在单票 frame 上实现作者 hook，交给
  `TemplateRuntime` 生成必需的 panel 入口。市场 rank/breadth 的单票 source 列由
  `build_panel_feature_sources()` 产生；scaffold 可在其内提供 `market_feature_sources()` 辅助函数。
- 专家 full-panel：只在需要整市场向量化或跨股票计算时使用 `scaffold --profile panel`，直接实现
  `build_panel_features(panel)` 和 `build_panel_signals(panel)`；所有声明的市场 source 列在前者中产生。

`template.py`、`factor_template.py` 和 `examples/` 是 `REFERENCE_ONLY` 公式型参考，不是默认模板；
其中的公式、日期和章节边界都不限制真实策略实现。

## Panel lifecycle

```text
完整行情 panel
-> 声明的辅助数据
-> build_panel_features
-> market rank/breadth
-> cross_section_transform_specs
-> build_panel_signals
-> signal processor / TopN / broker
```

直接 `build_panel_features` 必须保留所有 `trade_date + stock_code` 键行、行序和 OHLCV。市场 rank
和 breadth 由完整 panel 计算；策略不要在单票 frame 中伪造横截面结果。`build_panel_signals`
返回完整 panel 或键保持投影，并使用 `strategies.api.finalize_signals(panel, buy, sell)`。
默认 `TemplateRuntime` 路径会自行完成 panel 装配和标准信号生成，普通作者不重写这些 wrapper。

## Signal contract

- `buy_cond=True` 只表示进入候选池。
- `sell_cond=True` 只表示退出意图。
- `sort_spec` 只决定同日候选优先级，不是仓位权重。
- 策略不得直接写 `direction`、`buy_signal_raw`、`sell_signal_raw`、`buy_signal`、
  `sell_signal` 或 `next_up_limit_ok`。
- 不得使用未来数据；时间序列运算前按 `stock_code`、`trade_date` 稳定排序。
- 成交、持仓、现金、费用、涨跌停、T+1、组合风控和 NAV 始终归引擎所有。

## Optional capabilities

只有确实需要时才声明 `market_rank_specs`、`market_aggregate_specs`、择时、额外字段、PIT
辅助数据、参考序列或横截面变换。声明能力后，完整 panel 和对应输入缺失会直接失败；不会
静默忽略，也不会切换到其他信号路径。能力注册表是发现入口，不是指标、模型或代码白名单。

```powershell
python tools/codex_strategy.py fields --configured
python tools/codex_strategy.py capabilities --runtime v1 --available-only
python tools/codex_strategy.py capabilities --runtime v1 --id <capability> --json
```

runtime 状态区分“注册表存在该合同”和“标准 V1 能执行该合同”。scaffold 默认拒绝标准 V1 不可用
的能力；`--allow-unavailable-runtime` 只用于 schema 或自备程序化 runtime 工作，不会让标准 session
获得该能力。

## Iteration

固定回测命令和用户目标，修改同一个策略文件，先读取 `summary.json`。无效运行修复合同问题，
有效但未达标继续调整，所有指标达标后立即停止。独立 check、campaign、promotion 和 sealed
validation 不属于默认循环。
