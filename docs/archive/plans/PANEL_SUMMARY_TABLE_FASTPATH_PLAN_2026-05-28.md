# Panel Summary Table Fast Path Plan

日期：2026-05-28

## 背景

当前 MySQL 已有全市场列式总表 `stock_daily_all`，由 `tools/builde_summary_table.py` 从单股表聚合生成。现有 V1 批量回测热路径仍以单股读取为主：

```text
股票池 -> 每股读取行情 -> 可选 market_rank 横截面预计算 -> backtest_one_stock() -> trade_function(df) -> signal pipeline -> TopN/portfolio
```

这对普通策略能工作，但含横截面特征时会出现重复 IO、重复滚动计算和额外 merge。目标是在不破坏旧 `trade_function(df)` 契约的前提下，引入 panel 快路径：

```text
stock_daily_all 一次/分批读取
-> build_panel_features(panel)
-> split by stock_code
-> 旧 trade_function(df)
-> 现有回测链路
```

声明式 `PANEL_FEATURES` 暂不实施，作为后续方向。

2026-05-29 第二阶段追加：

- `n_jobs > 1` 的 panel 预加载默认转为 `SharedPriceFrameCache`，让批量计划可以使用 `loky` 多进程，而不是被 mapping cache 限制到 threading。
- panel 读取会传入策略 `price_columns`，只读策略声明需要的行情列，同时避免漏字段。
- 策略工厂新增可选 `build_panel_signals(panel)` hook。策略若能在全市场 panel 上直接输出 `direction`/`score`，引擎可跳过逐股 `trade_function()`，直接进入 signal pipeline、TopN 和组合回测。
- `strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py` 已迁移到 `build_panel_features(panel)`：共享滚动指标可在 split 前计算，旧 `trade_function(df)` 仍在缺列时回退单股计算。

## 当前阶段范围

本阶段只支持策略级 hook：

```python
def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    panel = panel.sort_values(["stock_code", "trade_date"]).copy()

    g = panel.groupby("stock_code", sort=False)
    panel["ma5"] = g["close"].transform(lambda s: s.rolling(5, min_periods=5).mean())
    panel["ma10"] = g["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    panel["volume_rank_pct"] = (
        panel.groupby("trade_date")["volume"]
        .rank(ascending=False, pct=True, method="min")
    )

    return panel


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values("trade_date").copy()

    buy = (
        (df["ma5"] > df["ma10"])
        & (df["volume_rank_pct"] <= 0.20)
    )

    df["direction"] = ""
    df.loc[buy, "direction"] = "buy"
    return df
```

约束：

- `build_panel_features(panel)` 必须返回包含 `trade_date` 和 `stock_code` 的 DataFrame。
- `shift()` / rolling 前必须按 `stock_code, trade_date` 或单股内 `trade_date` 排序。
- 横截面指标必须在 split 前按 `trade_date` 计算。
- `trade_function(df)` 保持单股输入，优先复用 panel 已计算列，不要求看到全市场。

## 设计

### 1. Panel 读取兼容层

新增 `data/market_panel.py`：

- `read_price_panel_from_summary_table(...)`
  - 从 `stock_daily_all` 读取指定股票、日期窗口、字段。
  - 只读必要列。
  - 输出规范列：`trade_date` 为 datetime64，`stock_code` 为标准代码，`volume` 可由 `vol` 提升。
  - 稳定排序：`stock_code, trade_date`。
- `split_panel_by_stock(panel)`
  - 返回 `{stock_code: single_stock_df}`。
  - 单股 frame 按 `trade_date` 升序。
- `preload_panel_ohlcv_frames(...)`
  - 读取 panel。
  - 可选调用 `strategy.build_panel_features(panel)`。
  - split 成现有 `price_cache` 可消费的 mapping。

### 2. 批量回测接入

接入点：`backtest.engine_batch.run_backtest_all_stocks()`。

流程：

```text
解析 stock_code_list 和 resolved_window
-> 如果启用 panel source 且 price_cache 为空
   -> preload_panel_ohlcv_frames(...)
   -> adapt_batch_price_cache(...)
-> 后续 backtest_one_stock() 不变
```

这样 `backtest_one_stock()` 仍通过 `_read_price_df(..., price_cache=...)` 获取单股 DataFrame，旧策略无需改动。

### 3. 启用方式

当前已正式接入配置层，可通过 `config.ini` 持久化，也可用环境变量临时覆盖：

```ini
[panel]
source = off
table = stock_daily_all
batch_codes = 0
inject_market_rank = 0
```

```powershell
$env:PRICE_PANEL_SOURCE="summary_table"  # off | summary_table | auto
$env:PRICE_PANEL_TABLE="stock_daily_all"
$env:PRICE_PANEL_BATCH_CODES="0"
$env:PRICE_PANEL_READ_WORKERS="1"
$env:PRICE_PANEL_INJECT_MARKET_RANK="0"
$env:PRICE_PANEL_SHARED_CACHE="1"       # 默认开启；设 0 可诊断回退 mapping/threading
```

语义：

- `off`：默认，完全旧路径。
- `summary_table`：必须从总表读取，失败即报错。
- `auto`：优先总表，失败回退旧路径。
- `PRICE_PANEL_BATCH_CODES=0`：一次读取所有代码；大股票池可设为 `500` 分批读取。
- `PRICE_PANEL_READ_WORKERS=1`：panel 分批读取并发数；仅当 `PRICE_PANEL_BATCH_CODES > 0` 时生效。实测大股票池可用 `batch=250, workers=4~8` 降低 summary table 预读耗时。
- `PRICE_PANEL_INJECT_MARKET_RANK=1`：实验项，默认关闭。
- `PRICE_PANEL_SHARED_CACHE=1`：并行 panel 模式默认使用共享内存 cache；`n_jobs=1` 时仍使用轻量 mapping adapter。

### 4. 策略加载/工厂

`strategies.factory.create_strategy_class()` 新增可选参数：

```python
build_panel_features: Callable[[pd.DataFrame], pd.DataFrame] | None = None
build_panel_signals: Callable[[pd.DataFrame], pd.DataFrame] | None = None
```

模板策略可通过：

```python
Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_panel_features=build_panel_features,
    build_panel_signals=build_panel_signals,  # 可选，进阶快路径
)
```

`validate_strategy()` 暂不强制要求该 hook；存在且可调用即可被 fast path 使用。

`build_panel_signals(panel)` 约束：

- 必须返回包含 `trade_date`、`stock_code`、`direction` 的 DataFrame。
- `direction` 只允许 `buy`、`sell` 或空字符串。
- 可返回 `score`、`time_ok`、行业/板块等排序或过滤列。
- 该 hook 表示策略已经完成信号生成，引擎会跳过逐股 `trade_function()`；因此只适合已经能在 panel 层完整表达买卖信号的策略。

### 5. 与 market_rank 的关系

本阶段两条路径并存：

- `use_market_features=True + build_market_features(df)` 继续作为市场特征预计算/注入路径。
- 新 `build_panel_features(panel)` 可直接生成横截面列给 `trade_function(df)` 使用。

短期内不移除 `market_rank`。如果两者同时存在，执行顺序为：

```text
panel preload/build_panel_features -> price_cache
-> market_rank_store 可继续从 price_cache 计算
-> backtest_one_stock attach_market_rank_columns
-> trade_function
```

策略作者应避免用相同列名表达不同语义。

`attach_market_rank_columns()` 合并 rank store 时只替换 `feature/rank/pct/count` 这类横截面排名列；`market_feature_passthrough_cols` 如果已经存在于 panel 预计算后的单股 DataFrame 中，则保留原列，不再从 rank store 重复合并。这避免出现 `mom_20_x/mom_20_y` 之类后缀列，也避免 `trade_function(df)` 因找不到原列名而回退重算。

当 `build_panel_features(panel)` 已经产出 `market_feature_source_col` 时，`market_rank_store` 可直接从完整 panel 构建，不再逐股调用 `build_market_features(df)`。如果 panel 缺少所需列，则自动回退旧 `build_market_features(df)` 路径。

实验开关 `PRICE_PANEL_INJECT_MARKET_RANK=1` 可把 rank 列提前注入 panel price cache，并让单股阶段跳过 `attach_market_rank_columns()`。实测该路径会增加一次完整 panel merge/split，且会让单股 price frame 更宽，耗时不稳定；因此默认关闭，仅保留为后续继续评估的实验选项。

panel preload 生成的 mapping price cache 会记录本次 `resolved_window`。当单股阶段请求同一读取窗口时，adapter 直接返回该股票 frame 的轻量副本，不再重复构造日期 mask；请求子窗口或其他窗口时仍走安全切片。

## 实施计划与进度

- [x] 写入本实施文档。
- [x] 新增 `data/market_panel.py`。
- [x] `data/__init__.py` / `data/data_loader.py` 导出 panel preload helper。
- [x] `strategies.factory.create_strategy_class()` 支持 `build_panel_features`。
- [x] `backtest.engine_batch.run_backtest_all_stocks()` 在 price_cache 为空时按环境变量尝试 panel preload。
- [x] 更新模板文档，说明 `build_panel_features(panel)` 用法。
- [x] 补单元测试。
- [x] 跑真实库小窗口性能/一致性验证。
- [x] 修复 `market_feature_passthrough_cols` 与 panel 已有列重复合并问题。
- [x] 支持从预计算 panel 直接构建 `market_rank_store`。
- [x] 评估 rank 预注入 panel；默认关闭，仅作为实验开关保留。
- [x] panel mapping cache 增加 resolved_window 快路径，减少单股重复日期切片。
- [x] 将 panel source/table/batch/inject 开关接入 `config.ini` 与配置 dataclass。
- [x] 增加 `tools/benchmark_panel_fastpath.py`，对真实策略做多轮 off/panel 性能与一致性对比。
- [x] panel 并行模式改用 `SharedPriceFrameCache`，解除 mapping cache 的 threading 限制。
- [x] panel preload 传递策略 `price_columns`。
- [x] 支持策略可选 `build_panel_signals(panel)`，直接输出全市场信号。
- [x] 真实策略 `codex_2024_2026_qualified_reclaim_chase.py` 迁移到 `build_panel_features(panel)`，并保留旧单股回退。
- [x] panel summary table 支持分批并发读取：`PRICE_PANEL_BATCH_CODES` + `PRICE_PANEL_READ_WORKERS`。

## 当前实施结果

2026-05-28 已完成第一阶段 fast path：

- `data.market_panel.read_price_panel_from_summary_table()` 可从 `stock_daily_all` 读取 panel。
- `data.market_panel.preload_panel_ohlcv_frames()` 可调用策略可选 `build_panel_features(panel)` 并 split 为 `{stock_code: df}`。
- `backtest.engine_batch.run_backtest_all_stocks()` 在 `PRICE_PANEL_SOURCE=summary_table|auto` 且外部 `price_cache` 为空时启用 panel preload。
- `strategies.factory.create_strategy_class()` 支持导出 `build_panel_features`。
- 旧 `trade_function(df)` 输入仍是单股 DataFrame。

配置启用：

```ini
[panel]
source = summary_table
table = stock_daily_all
batch_codes = 0
```

或临时启用：

```powershell
$env:PRICE_PANEL_SOURCE="summary_table"
$env:PRICE_PANEL_TABLE="stock_daily_all"
python main.py
```

回退：

```powershell
$env:PRICE_PANEL_SOURCE="off"
```

小窗口真实库验证：

```text
strategy=strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py
stock_limit=100
window=2025-05-01..2025-05-31
n_jobs=1
offset_days=250
```

结果：

```text
PRICE_PANEL_SOURCE=off:
  elapsed=7.4555s
  backtest_all_stocks=7.4310s
  per_stock_avg_read≈0.0202s
  signal_stock_count=0

PRICE_PANEL_SOURCE=summary_table:
  elapsed=5.9911s
  backtest_all_stocks=5.9690s
  per_stock_avg_read≈0.0018s
  signal_stock_count=0
```

该样本无信号，因此只证明读取路径一致和热路径耗时下降；含信号策略仍需继续做 TopN/净值一致性验证。

## 真实策略一致性验证

2026-05-28 使用项目真实策略和真实 MySQL `stock_data_qfq` 完成两组 `PRICE_PANEL_SOURCE=off` vs `summary_table` 对比。

### 2026-05-29 reclaim_chase panel signal 快路径

策略：`strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py`

窗口：`20260401~20260429`，`offset_days=250`，全市场 2003 只，`N_JOBS=24`，V1，FAST_PIPELINE。

| 模式 | 关键配置 | backtest_all_stocks | elapsed_sec | final_net_value | signal_stock_count |
| --- | --- | ---: | ---: | ---: | ---: |
| 旧路径 | `PRICE_PANEL_SOURCE=off` | 19.56s | 20.76s | 1.2505386839821893 | 21 |
| panel 共享 cache | `summary_table`，一次读取，逐股 trade_function | 44.13s | 45.33s | 1.2505386839821893 | 21 |
| panel signals 向量化 | `summary_table`，一次读取 | 23.51s | 24.23s | 1.2505386839821893 | 21 |
| panel signals + 并发读取 | `batch_codes=250, read_workers=8` | 16.79s | 17.45s | 1.2505386839821893 | 21 |

结论：

- 单纯 panel 预读 + 逐股 `trade_function()` 在该无横截面策略上不是最优，主要被 summary table 预读和 panel 中间列成本拖慢。
- `build_panel_signals(panel)` 将买卖条件、涨停 guardrails 和状态机前 raw 信号向量化后，才开始超过旧路径。
- 当前最有效组合是 `build_panel_signals(panel)` + `PRICE_PANEL_BATCH_CODES=250` + `PRICE_PANEL_READ_WORKERS=4~8`；本机实测相对旧路径 `backtest_all_stocks` 提升约 14%。
- 结果一致性通过 `final_net_value` 和 `signal_stock_count` 校验。

### 普通策略

```text
strategy=strategy_library/generated/codex_ma5_ma10_volume_rank_growth_boards_2025.py
stock_limit=500
window=2026-04-01..2026-04-29
n_jobs=1
offset_days=20
```

结果一致：

```text
signal_stock_count: 476 -> 476
final_net_value: 1.0372383186744778 -> 1.0372383186744778
merged_signals rows: 557 -> 557
T+1 顺延/失败: 34/3 -> 34/3
```

性能：

```text
elapsed: 17.3279s -> 8.5744s
backtest_all_stocks: 16.2440s -> 7.6577s
per_stock_avg_read: 0.0197s -> 0.0012s
```

### 现有横截面策略

```text
strategy=strategy_library/generated/codex_cross_sectional_momentum_rank.py
stock_limit=500
window=2026-04-01..2026-04-29
n_jobs=1
offset_days=80
```

结果一致：

```text
signal_stock_count: 7 -> 7
final_net_value: 1.0659466343161974 -> 1.0659466343161974
merged_signals rows: 7 -> 7
market_rank_precompute rows/stocks/dates: 12137/500/100 -> 12137/500/100
```

性能：

```text
elapsed: 22.4692s -> 13.9134s
backtest_all_stocks: 21.5008s -> 13.5426s
```

说明：该横截面策略使用 `use_market_features/build_market_features`，本验证证明 panel 总表预加载不改变现有横截面排名与回测结果。下一步若将该策略迁移到 `build_panel_features(panel)`，还需要单独验证“panel 统一预计算指标 + trade_function(df)”路径的等价性。

## build_panel_features 真实策略迁移验证

2026-05-28 已将 `strategy_library/generated/codex_cross_sectional_momentum_rank.py` 增加 `build_panel_features(panel)`：

- panel 内按 `stock_code` 统一计算 `mom_20/mom_60/ma_20/ma_60/vol_20/volume_ratio_20`。
- panel 内统一计算 `cross_section_score`。
- `build_market_features(df)` 保持市场特征预计算接口；如果上述列已存在，直接返回窄表给 `market_rank` 使用，否则走单股计算。
- `trade_function(df)` 仍是单股输入，继续复用已有列。

单元验证：

```text
tests/test_generated_cross_sectional_panel_features.py
```

验证内容：同一 panel split 后，每只股票的 `build_panel_features(panel)` 结果与旧 `build_market_features(single_df)` 关键列数值一致。

真实库验证：

```text
strategy=strategy_library/generated/codex_cross_sectional_momentum_rank.py
stock_limit=500
window=2026-04-01..2026-04-29
n_jobs=1
offset_days=80
```

结果一致：

```text
signal_stock_count: 7 -> 7
final_net_value: 1.0659466343161974 -> 1.0659466343161974
merged_signals rows: 7 -> 7
```

性能：

```text
初次迁移:
  elapsed: 26.3012s -> 18.9932s
  backtest_all_stocks: 25.7235s -> 18.4939s
  market_rank_precompute elapsed: 7.729s -> 3.908s
  market_rank build_feature_sec: 4.371s -> 0.205s

修复 passthrough 重复合并后:
  elapsed: 19.1325s -> 9.5084s
  backtest_all_stocks: 18.7314s -> 9.1706s
  final_net_value: 1.0659466343161974 -> 1.0659466343161974
  signal_stock_count: 7 -> 7

market_rank 直接使用预计算 panel 后:
  elapsed: 19.1325s -> 7.9874s
  backtest_all_stocks: 18.7314s -> 7.6057s
  panel preload: 0.737s
  market_rank_precompute: 0.215s
  final_net_value: 1.0659466343161974 -> 1.0659466343161974
  signal_stock_count: 7 -> 7

后续近邻复测存在明显系统/数据库波动，但结果仍一致：
  off elapsed/backtest_all_stocks: 63.2805s / 62.7148s
  panel default elapsed/backtest_all_stocks: 10.9930s / 10.4859s

resolved_window cache 快路径后:
  elapsed: 9.7776s
  backtest_all_stocks: 9.2775s
  per_stock_avg_read: 0.0005s
  final_net_value: 1.0659466343161974
  signal_stock_count: 7
```

说明：初次迁移时 `market_feature_passthrough_cols` 会和 panel 中已存在的指标列重复 merge，生成后缀列并触发旧策略兼容重算。修复后，panel on 路径不再重复合并已有 passthrough 列。进一步让 `market_rank_store` 直接从预计算 panel 构建后，本样本整体耗时下降约 58.3%，`backtest_all_stocks` 下降约 59.4%。

`PRICE_PANEL_INJECT_MARKET_RANK=1` 的预注入实验结果一致，但没有稳定性能收益；该开关默认关闭，主路径仍为“panel 预计算特征 + feature_panel 构建 rank store + 单股 attach rank”。

注意：横截面策略必须给足预热窗口。该策略使用 `mom_60/ma_60`，`offset_days=20` 时旧路径和 panel 路径均无信号；`offset_days=80` 才是本策略本窗口的一致性验证基准。

## 系统 benchmark 结果

2026-05-28 新增 `tools/benchmark_panel_fastpath.py`，用于多轮调用 `tools/profile_backtest.py` 并聚合 median/p95、一致性和 speedup。

普通策略样本：

```text
strategy=strategy_library/generated/codex_ma5_ma10_volume_rank_growth_boards_2025.py
stock_limit=300
window=2026-04-01..2026-04-29
n_jobs=1
offset_days=20
repeats=2
```

结果：

```text
signal_stock_count: 284 -> 284
final_net_value: 1.027918313133 -> 1.027918313133
elapsed median: 9.5853s -> 5.4706s
backtest_all_stocks median: 8.8605s -> 4.6967s
elapsed median speedup: 1.75x
elapsed median reduction: 42.9%
summary: output/tools/panel_benchmark/agent_20260528_summary.json
```

横截面策略样本：

```text
strategy=strategy_library/generated/codex_cross_sectional_momentum_rank.py
stock_limit=500
window=2026-04-01..2026-04-29
n_jobs=1
offset_days=80
repeats=2
```

结果：

```text
signal_stock_count: 7 -> 7
final_net_value: 1.065946634316 -> 1.065946634316
elapsed median: 22.0252s -> 6.2416s
backtest_all_stocks median: 21.5758s -> 5.9110s
elapsed median speedup: 3.53x
elapsed median reduction: 71.7%
summary: output/tools/panel_benchmark/agent_20260528_cross500_summary.json
```

### 全市场首轮 benchmark

2026-05-28 已完成 `stock-limit=0` 全市场首轮验证。该组为单轮基线，主要用于确认全量路径一致性和量级收益；正式性能基线仍建议后续跑 `repeats=3`。

索引检查：

```text
table=stock_data_qfq.stock_daily_all
PRIMARY: stock_code, trade_date
idx_trade_date_stock_code: trade_date, stock_code
idx_ts_code_trade_date: ts_code, trade_date
status: ok
report: output/tools/panel_benchmark/summary_table_indexes_20260528.json
```

普通策略全市场：

```text
strategy=strategy_library/generated/codex_ma5_ma10_volume_rank_growth_boards_2025.py
stock_limit=0
window=2026-04-01..2026-04-29
n_jobs=1
offset_days=20
repeats=1

signal_stock_count: 1967 -> 1967
final_net_value: 1.0934598604 -> 1.0934598604
elapsed: 63.4465s -> 25.2549s
backtest_all_stocks: 60.5275s -> 22.2520s
elapsed speedup: 2.51x
elapsed reduction: 60.2%
summary: output/tools/panel_benchmark/agent_20260528_ma_all_njobs1_summary.json
```

横截面策略全市场：

```text
strategy=strategy_library/generated/codex_cross_sectional_momentum_rank.py
stock_limit=0
window=2026-04-01..2026-04-29
offset_days=80
repeats=1

n_jobs=1:
  signal_stock_count: 388 -> 388
  final_net_value: 1.122391474359 -> 1.122391474359
  elapsed: 96.9915s -> 32.3553s
  backtest_all_stocks: 95.9563s -> 31.3608s
  elapsed speedup: 3.00x
  elapsed reduction: 66.6%
  summary: output/tools/panel_benchmark/agent_20260528_cross_all_njobs1_summary.json

n_jobs=4:
  signal_stock_count: 388 -> 388
  final_net_value: 1.122391474359 -> 1.122391474359
  elapsed: 85.1933s -> 35.9366s
  backtest_all_stocks: 83.5810s -> 35.0851s
  elapsed speedup: 2.37x
  elapsed reduction: 57.8%
  summary: output/tools/panel_benchmark/agent_20260528_cross_all_njobs4_summary.json
```

观察：

- 全市场下 `summary_table` 结果与旧路径一致。
- 当前样本中 `n_jobs=4` 没有优于 `n_jobs=1` 的 panel 路径，说明全市场横截面样本在 panel 预处理/进程调度/宽表传递上已有明显固定成本。
- 配置默认值建议短期保持 `source=off` 或在个人环境使用 `source=auto`；团队默认改为 `summary_table` 前，建议补跑 `repeats=3` 和更长日期窗口。

## 测试计划

单元测试：

- `read_price_panel_from_summary_table()` 构造 SQL、规范 `trade_date/stock_code/volume`、按 `stock_code/trade_date` 排序。
- `split_panel_by_stock()` 保持单股日期升序。
- `preload_panel_ohlcv_frames()` 会调用策略 `build_panel_features(panel)` 并把新增列带入每只股票。
- `run_backtest_all_stocks()` 在 `PRICE_PANEL_SOURCE=summary_table` 且 `price_cache=None` 时使用 panel preload，后续单股读取不触碰 MySQL 单表路径。
- `PRICE_PANEL_SOURCE=auto` 遇到 panel 读取失败时回退旧路径。
- `attach_market_rank_columns()` 不会把 panel 已有 passthrough 列重复 merge 成 `_x/_y` 后缀列。
- `build_market_rank_store_from_feature_panel()` 可直接从预计算 panel 构建排名，且缺列时由批量回测回退旧路径。
- `PRICE_PANEL_INJECT_MARKET_RANK=1` 可选预注入 rank；默认关闭。
- `MappingPriceFrameCacheAdapter` 在同一 resolved window 请求下跳过重复日期 mask，其他窗口保持原切片语义。

验证命令：

```powershell
python -m pytest tests/test_market_rank.py tests/test_market_panel.py tests/test_batch_session_cache.py -q
python -m py_compile data/market_panel.py backtest/engine_batch.py backtest/market_rank.py strategies/factory.py
```

真实库性能对比可使用单次 profile：

```powershell
$env:PRICE_PANEL_SOURCE="off"
python tools/profile_backtest.py --case mysql_real --strategy-module strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py --stock-limit 100 --start-date 20250501 --end-date 20250531 --n-jobs 1 --offset-days 250 --json-out D:\tmp\panel_off.json

$env:PRICE_PANEL_SOURCE="summary_table"
python tools/profile_backtest.py --case mysql_real --strategy-module strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py --stock-limit 100 --start-date 20250501 --end-date 20250531 --n-jobs 1 --offset-days 250 --json-out D:\tmp\panel_on.json
```

也可使用多轮 benchmark 工具：

```powershell
python tools/benchmark_panel_fastpath.py --repeats 3 --stock-limit 500 --start-date 20260401 --end-date 20260429 --n-jobs 1 --offset-days 20 --strategy-offsets codex_cross_sectional_momentum_rank=80 --json-out output/tools/panel_benchmark/summary.json
```

输出会包含每轮原始 profile JSON、各模式 median/mean/p95、`final_net_value`/`signal_stock_count` 一致性检查和相对旧路径的 median speedup。

验收：

- 无 panel hook 的策略结果一致。
- 有 `build_panel_features(panel)` 的策略能在 `trade_function(df)` 中读取 panel 预计算列。
- `PRICE_PANEL_SOURCE=off` 旧路径不受影响。
- `PRICE_PANEL_SOURCE=auto` 有安全回退。
