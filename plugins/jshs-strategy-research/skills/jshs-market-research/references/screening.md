# 从工作区读取日线

从工作区根目录运行 Python。标准 Parquet 面板使用工作区的 `config.get_config()` 和 `data.read_price_panel_from_parquet`，它们处理面板路径、清单、字段归一化和配置的价格复权。显式指定另一个面板时，用 `config.apply_config_overrides(cfg, {"panel.path": 路径})` 同时绑定行情及配套目录文件。用户直接提供一张表时也可用其字段计算，说明实际数据来源。

下例中的 `start` 和 `end` 是本次需要读取的首个预热交易日和筛选交易日（YYYYMMDD 字符串）。先核对面板实际覆盖和交易日历。用户给了股票代码时使用其代码，否则确认工作区配置的市场范围。跨历史时点的全市场或指数成分问题，使用当时的成分或 PIT 股票池，注明实际覆盖。

```python
from backtest.runners.batch_support import resolve_backtest_universe
from config import get_config
from data import read_price_panel_from_parquet

cfg = get_config()
codes = resolve_backtest_universe(cfg=cfg).stock_code_list
bars = read_price_panel_from_parquet(codes, start_date=start, end_date=end, cfg=cfg)
```

读取范围需覆盖目标窗口之前的足够历史。在信号日应用所要求的股票池、历史 ST、停牌等资格；现时的名称和成分不能证明历史资格。保留计算均线所需的原始历史。对用户指定的既有策略，沿用其复权、资格、择时和排名规则。已有运行的名单切片只在策略、股票池和日期都吻合时复用。

对于收盘突破此前最高价且放量的条件，可以从本技能已安装的位置加载示例函数。它在每只股票上排除当日后计算历史窗口，保留足够历史的信号日行；阈值由用户的条件给出。

```python
from runpy import run_path

volume_breakouts = run_path(str(skill_dir / "scripts" / "screening.py"))["volume_breakouts"]
matches = volume_breakouts(bars, end, price_days=20, volume_days=5, volume_multiple=1.5)
```

这里的价格条件是收盘价严格大于前 20 根日线最高价，量比条件是当日量大于或等于前 5 根日线均量的 1.5 倍。用户如果指定的是交易所连续交易日，先用交易日历核对各股票窗口完整性。用户指定更强的条件、另一种价格或其他公式时，直接对同一份行情计算。筛选答案应能追溯到日期、报价及比较基准。
