# Panel Real Trading State Fix

日期：2026-06-15

## 结论

本轮修复采用单一真实交易语义，不保留旧兼容开关：

```text
trade_function()/build_panel_signals()
-> 只输出 raw buy/raw sell 事件
-> 每日 TopN 汇总 raw buy 候选
-> 槽位分配器决定哪些 buy 真正成交
-> 从实际成交买入日开始，用后续 sell 事件流决定退出
-> 计算每日收益率、槽位净值、组合净值
```

批量候选生成阶段不再提前做第一层 buy/sell 配对状态机。旧状态机会把“尚未成交的买入信号”当成已经进入虚拟持仓，导致后续真实 TopN/槽位成交语义和候选筛选语义混在一起。

收益率不能按高低选版本。对于本轮讨论中的三个口径：

- `391.4%`：旧提交口径，候选生成阶段提前配对 buy/sell，不是干净的真实交易状态语义。
- `618.48%`：删除状态机后的中间口径，当时仍存在同日 buy/sell 覆盖、fast payload 可能丢 `price_df` 等风险，不应采信。
- `364.43%`：当前修复后，如果是在同一策略、同一日期、同一数据源、同一 cache 状态下由 `main.py` 跑出，应作为本轮语义正确版本。

最终基准仍必须固定配置后复跑，尤其要固定 `[panel].source` 或 `PRICE_PANEL_SOURCE`，否则 `off`、`summary_table`、`parquet`、`auto` 混用会让收益率和耗时比较失真。

## 修复背景

原始设计意图是：

- 策略函数只标记买入和卖出信号。
- 系统汇总每日 buy 候选，按 TopN 和槽位限制决定是否真实成交。
- 只有真实成交后，才抽取该买点到后续卖点之间的行情进入回测。
- 回测和分配层负责处理持仓状态，以及持仓期间出现多个 buy 信号的情况。

旧实现中，慢路径和 panel 快路径在候选生成阶段先执行了一层 buy/sell 配对状态机。这会产生一个不真实的中间状态：如果 1 月 1 日有 buy 但因 TopN 或槽位限制没有成交，1 月 2 日又有 buy 且真实成交，旧状态机可能已经从 1 月 1 日开始进入候选持仓，导致 1 月 2 日的买入候选、卖出区间、同日信号覆盖等行为被提前配对逻辑影响。

真实交易语义应当是：1 月 1 日未成交就没有持仓；1 月 2 日成交才开始持仓；退出点由 1 月 2 日之后的 sell 事件决定。

## 本轮语义

### Raw 事件

`trade_function()` 或策略级 `build_panel_signals(panel)` 输出的是事件，不是持仓区间：

- `buy_signal_raw=True` 表示当日出现买入候选。
- `sell_signal_raw=True` 表示当日出现退出事件。
- `time_ok` 只过滤 buy 候选；sell 事件仍作为退出事件流保留。
- 评估窗口外的 buy/sell 会被过滤。
- `buy_timing=next_open` 时，终端交易日 buy 不再作为候选。

统一入口是 `backtest/raw_signal_events.py::filter_raw_signal_events()`。它只做 raw 事件过滤，不做 buy/sell 配对。

### TopN 候选

TopN 只消费 buy 候选：

- 连续多日 buy 都应保留为多个候选。
- 同一行同时存在 buy 和 sell 时，TopN 候选必须保留为 buy。
- `direction` 不能再作为唯一事实来源，因为单列无法表达同日 buy+sell；事实来源应是 `buy_signal` 和 `sell_signal`。

因此，本轮修复后，`signal_frames` 中的入选候选行会强制写成 `direction=buy`，避免被同日 sell 覆盖。

### 实际成交区间

槽位分配器决定真实成交：

- 只有被 TopN 和槽位分配接受的 buy 才进入持仓。
- 持仓开始行强制写成 `direction=buy`。
- 退出点优先由 `sell_signal=True` 决定，而不是只看 `direction == sell`。
- 持仓期间出现新的 buy 事件不会重置当前持仓。

这保证了“未成交买入信号不产生持仓状态”，也保证了 panel 快路径和慢路径使用同一语义。

## 代码变更

核心变更：

- `backtest/raw_signal_events.py`
  - 新增 raw buy/sell 事件过滤器。
  - 统一处理 `time_ok`、评估窗口、终端 buy。
  - 不再调用候选阶段状态机。
- `backtest/engine_one_stock_signals.py`
  - 慢路径只输出 raw buy/raw sell 事件。
  - `_build_signal_payload()` 对 buy 候选强制 `direction=buy`。
- `backtest/engine_batch_panel.py`
  - panel 路径移除第一层 buy/sell 配对状态机。
  - TopN 候选改用 `buy_signal` 判断。
  - price frame 保留 `buy_signal`/`sell_signal` 事件流。
  - 同日 buy+sell 不再丢买入候选。
- `backtest/engine_one_stock.py`
  - fast payload 是否返回 `price_df` 改用真实 buy payload 判断，不再依赖 `direction == buy`。
- `backtest/allocation/allocator.py`
  - 分配段从真实成交买点开始。
  - 实际入场行强制 `direction=buy`。
  - 退出点优先消费 `sell_signal`。
- `backtest/allocation/segment.py`
  - TopN segment 评估优先使用 `sell_signal` 作为退出事件。
- `data/market_panel.py`
  - Parquet panel 读取增加 `stock_code` filter pushdown。
  - `split_panel_by_stock(..., assume_normalized=True)` 避免重复 normalize。
- `core/caching/shared_price_cache.py`
  - 共享行情缓存保留额外 object 列，避免 panel price frame 中非数值事件/标签列丢失。

这不是简单删除一处状态机。只删除候选阶段状态机会暴露同日 buy/sell、`direction` 单列覆盖、price frame 丢失、分配器只看 `direction` 等后续问题。本轮修复把事件流、候选流和真实成交流拆清楚后，统一交给分配层决定持仓区间。

## Panel 快路径性能解释

panel 快路径的设计仍是：

```text
一次性读取全市场行情
-> 列式 panel 上计算特征/信号
-> split/group 后进入现有 TopN/分配/净值流程
```

当前代码已经按这个方向实现：`read_price_panel()` 一次读取 MySQL summary table 或本地 Parquet；策略可在 `build_panel_features(panel)` / `build_panel_signals(panel)` 中一次性处理全市场；之后才 split 到单股 frame。

耗时降低不明显的原因不再主要是 IO：

- 在本轮验证的 Parquet panel benchmark 中，`batch_panel_read_price_panel` 约 `0.46s`。
- 主要耗时转移到 `batch_panel_build_features` 约 `5.33s`、`batch_panel_build_signals` 约 `2.20s`、`batch_panel_split_by_stock` 约 `0.91s`。
- `off` 路径在 `n_jobs=24`、本地/数据库 cache 命中较好时，不一定等同于“纯频繁 MySQL IO”，并行单股读取会摊薄 IO 差距。
- 旧基线中约 `4s` 的 panel 耗时不能直接作为当前语义基线；旧实现曾有候选阶段配对、同日事件覆盖、price frame 过滤等问题，可能减少了真实候选和真实持仓区间工作量，属于虚快风险。

性能优化的正确方向是继续降低 panel 特征、panel 信号和 split 成本，而不是恢复旧候选阶段状态机。

## 配置注意

`[panel].source` 的语义：

- `off`：旧单股读取路径。
- `summary_table`：读取 MySQL 总表 `stock_daily_all`。
- `panel`：当前配置层兼容别名，等价于 `summary_table`，不会使用本地 Parquet `path`。
- `parquet`：读取本地列式数据集，`path` 生效。
- `auto`：如果本地 `path` 存在，优先读取 Parquet；否则读取 MySQL summary table。

因此：

- `source=off,path=data/panel_cache/stock_daily` 中的 `path` 不生效。
- `source=panel,path=data/panel_cache/stock_daily` 实际是 MySQL summary table，不是本地 Parquet。
- 要比较本地列式 panel，应使用 `source=parquet,path=data/panel_cache/stock_daily`。
- 要比较旧路径，应使用 `source=off`。

真实库验证时，数据库密码只应通过本地环境变量传入，不写入配置文件、文档或提交历史。

## 验证记录

聚焦测试：

```powershell
python -m pytest tests\test_engine_batch_panel.py tests\test_market_panel.py tests\test_price_frame_cache.py tests\test_engine_helpers_copy_on_write.py tests\test_engine_one_stock.py tests\test_trading_allocator_basic.py tests\test_execution_semantics.py tests\test_p0_regressions.py tests\test_signal_processor_topn.py tests\test_topn_signal_segments.py -q
```

结果：

```text
85 passed
```

热路径 smoke：

```powershell
python tools\hotpath_smoke.py
```

结果：通过。

性能 smoke：

```powershell
python tools\perf_smoke.py --repeat-runs 5
```

结果：未通过旧性能基线。

```text
report: output/tools/perf_smoke/perf_smoke_20260615_104934.json
comparison_elapsed_sec: 0.107s
baseline: 0.075s
tolerance: 20%
```

该失败没有通过放宽阈值或更新基线掩盖。它是当前剩余性能风险，需要后续继续拆小型 offline micro benchmark 的回退来源。

短窗口真实策略 off vs Parquet panel 一致性：

```text
report: output/tools/panel_benchmark/benchmark_current_reclaim_short_window_cleanfix5_off_parquet_jitoff_20260615.json
strategy: strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py
window: 20260401..20260429
stock_limit: 0
n_jobs: 24
offset_days: 250
jit: off
```

结果：

```text
off elapsed: 26.2462s
parquet elapsed: 10.8342s
speedup: 2.42x
signal_stock_count: 21 -> 21
final_net_value: 1.2505386839821893 -> 1.2505386839821893
final_net_value delta: 0.0
consistency: ok
```

## 验收标准

本轮修复的验收标准是：

- 慢路径和 panel 快路径在同一数据源口径下收益一致。
- 连续 buy 候选不会被候选阶段状态机吞掉。
- 同日 buy+sell 时，buy 候选仍能参加 TopN，sell 事件仍能作为退出事件保留。
- 未真实成交的 buy 不产生持仓状态。
- 真实成交段从实际成交日开始，到后续 sell 事件退出。
- `time_ok` 在候选阶段过滤 buy，不再因为旧状态机路径遗漏或误配对。
- 性能不得通过恢复旧语义获得；任何新基线必须在上述语义成立后更新。

## 后续事项

- 固定 `PRICE_PANEL_SOURCE` / `[panel].source` 后重跑 `main.py`，把 `off`、`summary_table`、`parquet` 的收益率和耗时分开记录。
- 继续定位 `tools/perf_smoke.py` 相对旧基线的 micro 回退，不直接改阈值。
- 继续优化 `batch_panel_build_features`、`batch_panel_build_signals`、`batch_panel_split_by_stock`，优先减少重复列计算和 split 复制。
- 若更新长期性能基线，必须同时保存语义一致性报告和 benchmark JSON。
