# 数据字段与可用时点

Status: canonical reference

行、键和资格掩码的共同规则见 [作者合同](../CONTRACT.md)。

## 字段与单位

基础日线列为 `trade_date`、`stock_code`、`open`、`high`、`low`、`close`、`volume`。
运行时已规范化类型并按股票、日期排序。常用额外字段如下，完整目录通过字段工具查询：

| 字段 | 单位/类型 | 使用要点 |
| --- | --- | --- |
| `amount` | `CNY_thousand` | 成交额，使用时与分母单位一致 |
| `net_mf_amount` | `CNY_ten_thousand` | 资金流金额，不能与千元口径直接相除 |
| `float_share` | `ten_thousand_shares`（万股） | 流通股本，可缺失 |
| `total_share` | `ten_thousand_shares`（万股） | 总股本，可缺失，不与流通股本混用 |
| `net_amount_rate`、`pct_chg` | `percentage_point` | 百分点，转换后才能作为小数收益率使用 |
| `pre_close` | `CNY` | 按实际依赖声明 |
| `stock_name` | nullable string | 按实际依赖声明 |

`net_amount` 等其他可选列按字段目录核实口径。额外源字段必须同时写入 `price_columns`（请求加载）和
`required_fields`（真实依赖）。声明不保证列存在或每行非空；缺列、缺失和无穷值按实际数据处理，不能静默补零。

股本不是市值。流通盘小不等于发行人规模小；按假设选择股本定义，在本策略模块内计算市值、滞后、排名和公式。
生产策略使用统一的 `panel.path`，原始字段补充不产生策略专属数据源。

## 可用时点

`trade_date` 不等于日内发布时间。固定执行合同允许信号收盘或盘后固定价卖出时，缺乏同日发布证据的
报告字段不能直接用于该决策；使用已知的前一交易日观测，并让分母对应同一时点。停牌后过期报告须排除。
普通日期滞后只是因果保护，不构成完整 PIT 保证，也不能通过改换执行时点绕过此要求。

## 横截面输入

`cross_section_specs` 的源列、分组、暴露和权重必须来自实际输入、自有特征或前序操作；声明不会自动提供数据。
输出须唯一且逐行对齐。样本资格、缺失和分母可复用 `CrossSectionSampleSpec` 与 `cross_section_sample_mask`；
自有特征直接供后续决策消费。操作字段及自定义公式的接线见 [横截面参考](cross_section.md)。

## PIT 与参考序列

公共工具为 `StrategyDataInputs`、`point_in_time_join()` / `point_in_time_join_many()`、
`align_reference_series()` 和 `apply_declared_data_inputs()`。辅助数据必须具有真实 `available_at`；
框架只进行向后 as-of 或精确日期连接，拒绝晚于决策日才可见的记录。

声明 PIT/reference 需要完整 panel；程序化 batch 调用通过 `strategy_data_inputs` 提供已加载 frame。
标准 `main.py` session 尚无通用 provider，声明后会在 preflight 明确失败。

## 本任务的输入证据

`contract`、`fields --configured`、Web 合同/字段工具和回测摘要中的 `data_inventory` 区分字段目录、
实际物理列与本任务窗口统计。普通 Parquet panel 按固定日期和解析后的股票池分批检查，报告单位、
请求状态、有效值日期及空值/非有限值数量；扫描缓存绑定文件身份、窗口、股票池和请求字段。

这些统计不含预热及交易过滤，不证明报告发布时间或可成交性。single、hot、PIT 及独立指数/板块输入
未经核实时保持未知。模型和浏览器只接收允许的统计字段，不接收私有路径、凭据或异常原文。
