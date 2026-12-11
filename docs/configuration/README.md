# 配置参考

Status: active
Last verified: 2026-11-10
Authority: reference

配置类型由 `config/models.py` 拥有，INI 与环境变量映射由 `config/sections_runtime.py`、
`config/sections_trading.py`、`config/sections_integrations.py` 解析。
完整可用配置从 [配置示例](../../config/config.example.ini)和项目实际 `config/config.ini` 查阅；
本页只列常用入口，避免维护第二份字段定义。

## 配置文件与优先级

加载器 `config/app_config.py` 按以下顺序读取，后面的同名字段覆盖前面的值：

1. `config/config.ini`
2. `config/config.local.ini`
3. 项目根目录的 `config.ini`
4. 项目根目录的 `config.local.ini`

已登记的环境变量覆盖对应 INI 字段；不是任意大写变量都能作为覆盖。
工具显式参数仅覆盖其实现支持的选项，程序内通过 `apply_config_overrides()` 校验覆盖。
本机差异放入 local 文件，凭据通过环境变量提供，不能提交真实 token 或密码。

## 常用 section

- `[paths]`：`data_root`、`signal_data`、`stock_data`、`trade_data` 等数据与输出根。
- `[backtest]`：`start_time`、`end_time`、股票范围与基准配置。
- `[run]`：`run_mode`、日志/产物、信号可用时点、买卖执行时点和 T+1。
- `[panel]`：`source`、`path`、`price_adjustment`、不完整 OHLCV 政策及显式 PIT snapshot 身份。
- `[strategy]`：当前策略模块。
- `[performance]`：`outer_workers`、`kernel_threads`、并行分片阈值与上限。
- `[portfolio]`、`[fixed_rebalance]`、`[portfolio_signal_allocation]`、`[trade_constraints]`、
  `[transaction_cost]`：账户、目标权重、信号分配、成交约束与费用。
- `[tushare]`：在线行情维护的显式凭据变量名及交易日历范围。
- `[panel] daily_fields` / `PRICE_PANEL_DAILY_FIELDS`：单股读取的附加原始字段。原 `[mysql]` 已移除。
- `[diagnostics]`：诊断开关与阈值。

不同 preset 的支持模式与约束由 [执行政策](../architecture/CURRENT_ARCHITECTURE.md#execution-policies)维护。
`target_weight` 的配置、限制和作者接口见 [作者合同](../../strategies/templates/CONTRACT.md)与
[动态仓位计划](../architecture/DYNAMIC_TARGET_WEIGHT_REFACTOR_PLAN_2026-09-15.md)。

## 执行报价与参考价

成交限制与参考价的默认规则见[手册交易语义](../handbook.md)：`TC_REQUIRE_PRE_CLOSE=1`
要求执行日参考价；`TC_LIMIT_BUFFER_PCT=0` 默认关闭额外研究缓冲。框架自动读取已有的
`pre_close/up_limit/down_limit`，与策略特征依赖分离。只有 OHLCV 的旧 panel 需补真实参考字段；
显式 `TC_REQUIRE_PRE_CLOSE=0` 是原始昨收近似，不认证除权日执行。CLI 回测的
`execution_contract` 会记录实际开关、普通日主板比例与缓冲。

## 全空仓后的槽位资金均分

独立槽位组合净值回测可在所用配置的 `[portfolio]` 设置：

```ini
[portfolio]
engine = slot_broker
rebalance_on_reentry = 1
```

`rebalance_on_reentry` 默认 `0`，环境变量为 `PORTFOLIO_REBALANCE_ON_REENTRY`。
仅支持 `slot` / `slot_broker` 的 `run.run_mode=curve`；其他引擎或模式开启时会明确报错。
所有槽位在交易日开始时已经实际清仓，且当日有新买入执行请求时，先将当前现金按配置总槽位数均分，
再执行买入。没有信号的槽位也获得一份现金；`empty_reentry_mode=fill_all/staggered` 继续控制建仓节奏。
每轮空仓只在重新入场时均分一次，无须等待固定天数；当日才卖出的资金不用于更早的买入阶段。
停牌、跌停、部分卖出或待卖出仍有实际持仓时不均分。买入受阻仍保留均分后的现金。

资金内部划转记录在每槽结果的 `cash_transfer`（流入为正）和 `cash_rebalanced` 中；
划转不产生股票订单、成交或费用，槽位 `daily_return` 排除内部划转影响。
`net_value` 仍表示槽位资金相对初始资金的贡献，组合净值由总权益计算，划转本身不改变组合净值。
启用风控时，实际影子账本按自己的持仓和现金判断并均分；`cash_transfer_raw` / `cash_rebalanced_raw`
保留未加风控账户的对应记录。无费用对照也独立计算自己的均分时点与金额。

## 本地行情

```ini
[panel]
source = parquet
path = data/panel_cache/stock_daily.parquet

[backtest]
start_time = 20240101
end_time = 20251231

[run]
run_mode = curve
```

`PRICE_PANEL_PATH` / `PRICE_PANEL_SOURCE` 对应 panel 配置；运行时只接受已接通的数据源。
股票资料与交易日历默认位于 panel 同目录；`LOCAL_DATA_DIR` / `SAMPLE_DATA_DIR` 覆盖整个本地目录，
`STOCK_BASIC_PATH` / `TRADE_CALENDAR_PATH` 分别覆盖 sidecar。价格目录不能代替官方交易日历。
指数与基准在缺少本地 fixture 时仍可能通过 AkShare 联网。

在线维护脚本的 `--output` 是独立 CLI 参数，应显式对齐 `panel.path`；Web 会传入配置路径。
模式和原始字段单位见 [工具说明](../../tools/README.md#panel-重建与更新)。

## 复权行情

在 `config/config.local.ini`（全局）或策略自己的 `config.ini` 中设置：

```ini
[panel]
price_adjustment = hfq
```

`none` 为默认值，使用不复权行情；`hfq` 开启后复权，也可通过环境变量
`PRICE_PANEL_ADJUSTMENT=hfq` 或 `apply_config_overrides(cfg, {"panel.price_adjustment": "hfq"})` 覆盖。
CLI、Web 策略配置、单股读取与批量 panel 使用同一个选项，切换后需重新回测。

开启后，读取器自动请求 `adj_factor` 和 `pre_close`，按每行的当日因子转换
`open/high/low/close/pre_close` 及已请求的 `change/up_limit/down_limit`。公式为
`复权价 = 原始价 × 当日 adj_factor`，与 [TuShare A 股后复权定义](https://tushare.pro/document/2?doc_id=146) 一致。
不使用窗口末或未来日期的因子，不对因子前填、后填或默认补 1；因子缺失、非正数、非有限数以及
`pre_close` 缺失或无效会直接失败。因而只需已有 panel 包含这些完整字段，无需另建复权 Parquet。
原始文件、成交量、成交额、资金流与比例字段保持原值；指数、基准和板块指数保持原口径。

本选项支持 `portfolio.engine=legacy` 的收益率回测及 `run.run_mode=single`。
`slot/slot_broker/broker/fixed_rebalance/target_weight` 的股数和现金账本不能将后复权价当作真实成交价；
配置校验会拒绝这些组合，成交量参与率约束也要求 `trade_constraints.enable_volume_limit=0`。
现金及股数账本的税前分红送转见下节。
运行配置、Web 结果缓存、批量映射视图及共享计算缓存均区分复权模式。

## 现金分红与送转入账

`broker`、`slot_broker`、`target_weight`、`fixed_rebalance` 使用原始成交价。在 `[portfolio]` 开启
`account_corporate_actions = 1`（环境变量 `PORTFOLIO_ACCOUNT_CORPORATE_ACTIONS`）并绑定
含 `corporate_actions` 的 PIT 快照。默认值为 0。快照仍需提供该策略实际使用的历史股票池和其他数据。

事件表保存 `stock_code`、唯一的 `event_id`、PIT 有效期和 `available_at`，以及
`record_date`、`ex_date`、`pay_date`、`share_credit_date`、`share_trade_date`、
`cash_per_share`（每股税前现金，元）和 `bonus_per_share`（每股新增股数）。
现金和送转比例均须显式给出，单一类型事件的另一比例填 0。现金发放日仅对派息必填，股份到账和交易日仅对送转必填。
空事件表保留列名和内容哈希，并在数据集声明中设置 `required: false`。使用实施公告形成的最终条款，
在登记日收盘前可见。只有到账日期时，现金在该交易日收盘成交后入账；休市日到账的红利于下一交易日开盘可用。
数据源明确确认开盘前可用时，事件可指定 `cash_available_phase=open`。

登记日收盘按实际持仓登记。除权日计入应收现金及送转权益，支付阶段结束后现金可供后续下单，
新增股在可交易日才可卖出。原始股数和现金独立于成交费用；本合同按税前金额计，未模拟个人持有期补扣税。
零碎股需登记机构的实际分配才能逐股复核，计算产生非整数应得股数时返回数据错误。
完整报告中的 `portfolio_corporate_actions.csv` 单列登记、确认、到账和解锁流水。

## 常用环境变量

```powershell
$env:PRICE_PANEL_PATH = "data/panel_cache/stock_daily.parquet"
$env:OUTER_WORKERS = "1"
$env:KERNEL_THREADS = "1"
$env:TUSHARE_TOKEN = "..."
```

`TUSHARE_TOKEN` 也可使用 `TS_TOKEN`；项目不再读取数据库连接或密码配置。
`CLEAR_ALL_TABLES=1` 仅清理 `config.paths.*` 输出目录内的 CSV/XLSX。
`require_next_bar=0` 只放行缺行情/缺 next_bar，停牌、无量及涨跌停仍按成交合同过滤。
Web 的端口、鉴权、CORS、worker 和任务状态变量由 [Web 说明](../../web/README.md)与
[安全模型](../../web/SECURITY.md)维护。

## 读取与验证

```python
from config import get_config

cfg = get_config(reload=True)
print(cfg.panel.source)
print(cfg.panel.path)
```

`get_config()` 使用受控缓存并检测登记的环境变量变化；需要明确重读时传 `reload=True`。
不要输出整个配置对象排障，以免将凭据写入日志。
配置改动按 `python tools/verify_changed.py` 的路由验证，不能仅凭读取成功判定金融组合合法。
更多运行说明见 [项目手册](../handbook.md)，失败定位见 [故障排查](../TROUBLESHOOTING.md)。
