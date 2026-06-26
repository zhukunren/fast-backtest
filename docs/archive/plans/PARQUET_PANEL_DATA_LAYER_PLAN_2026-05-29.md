# Parquet Panel Data Layer Plan

日期：2026-05-29

## 背景

当前 V1 批量回测已经支持 `PRICE_PANEL_SOURCE=summary_table`，可以从 MySQL `stock_daily_all` 一次性读取全市场 panel，并在拆分单股前调用策略可选的 `build_panel_features(panel)` / `build_panel_signals(panel)`。

真实策略压测结论是：该路径结果一致，但性能提升有限。主要原因不是 panel 计算接口本身，而是 MySQL/InnoDB 仍是行式存储；所谓“列式总表”只是逻辑总表，底层读取仍有 SQL 执行、行解码、驱动传输和并发查询成本。已验证的 `panel signals + MySQL 总表并发读取` 路径中，summary table 预读耗时约 11 秒，是当前明显瓶颈。

本计划将数据主路径从数据库表维护转向本地 Parquet 列式数据集：

```text
一次性/定期同步行情
-> data/panel_cache/stock_daily/ Parquet dataset
-> 按 config.ini 过滤日期、股票池、字段
-> build_panel_features(panel) / build_panel_signals(panel)
-> TopN / 撮合 / 净值链路
```

MySQL 保留为迁移源或临时 fallback，不再作为性能优化重点。

## 目标

1. 新增 `PRICE_PANEL_SOURCE=parquet` / `[panel] source = parquet`。
2. 新增 `[panel] path = data/panel_cache/stock_daily`，支持文件或目录。
3. `preload_panel_ohlcv_result()` 根据 panel source 读取 MySQL summary table 或 Parquet dataset，策略 hook 和后续 split 逻辑保持一致。
4. 新增构建工具，从已有 MySQL `stock_daily_all` 迁移生成 Parquet panel dataset。
5. 新增校验能力，确认 Parquet 数据包含必要列、日期范围、股票数量和行数。
6. 保持旧路径兼容：`off`、`summary_table`、`auto` 不破坏现有行为。

## 非目标

- 本轮不继续优化 MySQL 索引、单股表结构或 summary table 并发读取。
- 本轮不强制引入 DuckDB/Polars 到策略接口。策略层仍接收 `pandas.DataFrame`，后续可在读取层内部替换为 DuckDB/Polars。
- 本轮不重写 TopN、撮合和净值链路。
- 本轮不移除 MySQL 读取代码。数据库路径作为兼容和迁移入口保留。

## 数据样式

推荐目录：

```text
data/panel_cache/stock_daily/
  year=2024/
    part-00000.parquet
  year=2025/
    part-00001.parquet
  year=2026/
    part-00002.parquet
```

逻辑字段：

```text
trade_date, stock_code, stock_name, open, high, low, close, volume, amount, pct_chg, ...
```

最小回测字段：

```text
trade_date, stock_code, open, high, low, close, volume
```

排序与确定性要求：

- 写入前不要求全局排序，但读取后必须按 `stock_code, trade_date` 稳定排序。
- 所有 rolling / shift 之前仍必须由策略按 `trade_date` 排序。
- 同一 `stock_code + trade_date` 不允许重复，构建工具需要提供校验。

## 配置设计

`config/config.ini`：

```ini
[panel]
# off | summary_table | parquet | auto
source = auto
table = stock_daily_all
path = data/panel_cache/stock_daily
batch_codes = 0
read_workers = 1
inject_market_rank = 0
```

环境变量：

```powershell
$env:PRICE_PANEL_SOURCE="parquet"
$env:PRICE_PANEL_PATH="data/panel_cache/stock_daily"
python main.py
```

兼容说明：

- `source=off`：旧单股读取路径。
- `source=summary_table`：现有 MySQL 总表 panel 路径。
- `source=parquet`：新 Parquet panel 路径，读取失败直接报错。
- `source=auto`：优先使用存在的 Parquet path；若不存在，继续尝试 summary table；失败后由批量引擎回退旧路径。
  - Parquet path 存在时会读取 dataset 旁的 `*.manifest.json`，校验行数、股票数、重复键、必要列与起始日期覆盖；`end_date` 可能包含 offset 扩展窗口，因此不作为硬失败条件。

## 读取层设计

新增/调整接口：

```python
PANEL_SOURCE_PARQUET = "parquet"

def panel_path_from_env(default="data/panel_cache/stock_daily", cfg=None) -> str: ...

def read_price_panel_from_parquet(
    stock_codes,
    *,
    start_date=None,
    end_date=None,
    columns=None,
    path=None,
    cfg=None,
) -> pd.DataFrame: ...

def read_price_panel(
    stock_codes,
    *,
    source=None,
    start_date=None,
    end_date=None,
    columns=None,
    table_name=None,
    path=None,
    batch_codes=None,
    cfg=None,
) -> pd.DataFrame: ...
```

`preload_panel_ohlcv_result()` 只依赖 `read_price_panel()`，之后仍统一执行：

```text
normalize panel
-> strategy.build_panel_features(panel)
-> split_panel_by_stock(panel)
```

`build_panel_signals(panel)` 的快路径继续由 `backtest.engine_batch` 使用同一份完整 panel。

## 构建工具设计

新增 `tools/build_panel_parquet.py`：

```powershell
python tools/build_panel_parquet.py `
  --source-table stock_daily_all `
  --output data/panel_cache/stock_daily `
  --columns trade_date,stock_code,open,high,low,close,volume,amount `
  --partition-by-year `
  --replace `
  --verify
```

工具职责：

1. 从 MySQL summary table 读取数据。
2. 只选择必要列。
3. 可按日期范围过滤。
4. 按 `year=YYYY/part-xxxxx.parquet` 写入。
5. `--verify` 读取生成结果并输出行数、股票数、最小/最大交易日、重复主键数量。

该工具是迁移/刷新工具，不再建议继续维护“单股表 -> MySQL 总表 -> 回测”作为长期主链路。

日常增量刷新使用薄入口 `tools/update_panel_cache.py`：

```powershell
python tools/update_panel_cache.py
python tools/update_panel_cache.py --end-date 20260429 --dry-run
python tools/update_panel_cache.py --incremental-days 30
```

该入口默认追加：

```text
--source-table stock_daily_all
--output data/panel_cache/stock_daily
--incremental-days 10
--partition-by-year
--verify
```

全量重建仍使用 `tools/build_panel_parquet.py --replace`，避免日常刷新命令误覆盖完整数据集。

## 验证计划

单元测试：

```powershell
python -m pytest tests/test_market_panel.py tests/test_config_sections.py tests/test_app_config.py -q
```

批量链路测试：

```powershell
python -m pytest tests/test_batch_session_cache.py -q
```

真实策略一致性：

```powershell
$env:PRICE_PANEL_SOURCE="off"
python tools/profile_backtest.py --case mysql_real --strategy-module strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py --start-date 20260401 --end-date 20260429 --offset-days 250 --stock-limit 0 --n-jobs 24 --json-out output/tools/panel_benchmark/reclaim_off.json

$env:PRICE_PANEL_SOURCE="parquet"
$env:PRICE_PANEL_PATH="data/panel_cache/stock_daily"
python tools/profile_backtest.py --case mysql_real --strategy-module strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py --start-date 20260401 --end-date 20260429 --offset-days 250 --stock-limit 0 --n-jobs 24 --json-out output/tools/panel_benchmark/reclaim_parquet.json
```

验收口径：

- `final_net_value` 与旧路径一致，容差 `1e-10`。
- `signal_stock_count` 一致。
- Parquet panel 预读耗时显著低于 MySQL summary table 预读耗时。
- 无横截面策略允许旧路径仍更快；横截面策略和 panel signals 策略优先使用 Parquet。

## 风险与回退

- 本地缺少 Parquet engine：`pandas.read_parquet()` 需要 `pyarrow` 或 `fastparquet`。工具和读取层会报告清晰错误。
- Parquet 数据过旧：后续需补增量刷新工具或校验“最大 trade_date 是否覆盖回测 end_date”。
- 小文件过多：默认按年分区，避免按日分区造成大量小文件。
- 内存峰值：读取层先实现 pandas 版本；如果后续全量数据过大，再将读取筛选替换为 DuckDB/Polars。

## 实施进度

- [x] 方案文档初版。
- [x] 配置模型支持 `source=parquet` 和 `path`。
- [x] `data.market_panel` 支持 Parquet 读取与 source 分发。
- [x] 批量引擎识别 `parquet` panel source。
- [x] 构建工具 `tools/build_panel_parquet.py`。
- [x] `.gitignore` 忽略 `data/panel_cache/` 本地生成数据。
- [x] 构建工具写出 dataset 旁路 `*.manifest.json`。
- [x] 构建工具支持 `--incremental-days N` 合并刷新窗口。
- [x] 读取层优先使用 `pyarrow.dataset` 做列裁剪与日期/年份过滤，再回退 pandas。
- [x] README / docs index / tools README 更新。
- [x] 单元测试与现有 panel 回归。
- [x] 真实策略 Parquet 性能对比。
- [x] 默认 `main.py` 的 `source=auto` 实盘入口验证。
- [x] 日常 Parquet 增量刷新入口 `tools/update_panel_cache.py`。
- [x] `source=auto` 读取本地 Parquet panel 并走 `build_panel_signals(panel)` 的轻量 e2e 回归。
- [x] 真实策略 panel hook 状态确认。

## 2026-05-29 实施记录

已完成代码变更：

- `config.models.PanelConfig` 新增 `path`。
- `[panel] source` 支持 `parquet` / `columnar` alias。
- `PRICE_PANEL_PATH` 纳入配置缓存失效跟踪。
- `data.market_panel` 新增 `panel_path_from_env()`、`read_price_panel_from_parquet()`、`read_price_panel()`。
- `preload_panel_ohlcv_result()` 改为走统一 `read_price_panel()`，使 MySQL summary table 与 Parquet dataset 共享 normalize、strategy hook、split 流程。
- `backtest.engine_batch` 将 `parquet` 纳入 panel preload source，并在日志中输出表名或路径。
- 新增 `tools/build_panel_parquet.py`，支持从 MySQL `stock_daily_all` 构建单文件或按年分区 Parquet，并执行基础 verify。
- `data/panel_cache/` 已加入 `.gitignore`，避免真实行情数据进入 git。
- `tools/build_panel_parquet.py` 现会在 dataset 旁写出 `*.manifest.json`，而不是写入 dataset 目录内部，避免干扰 Parquet reader。
- `tools/build_panel_parquet.py --incremental-days N` 支持只从 MySQL 拉取最近 N 个自然日窗口，并替换旧 dataset 中同窗口数据后重写。
- `data.market_panel.read_price_panel_from_parquet()` 优先使用 `pyarrow.dataset` 读取 Parquet directory/file，做字段裁剪、`year` 分区过滤和 `trade_date` 过滤；失败时回退 pandas 读取。
- `tools/profile_backtest.py` 支持显式 `--panel-source/--panel-path/--panel-table/--panel-batch-codes/--panel-read-workers/--panel-inject-market-rank` 参数。
- `tools/benchmark_panel_fastpath.py` 改为通过 profile 显式参数传递 panel 配置，不再依赖子进程环境变量。
- `config/config.ini` 默认从 `source=off` 调整为 `source=auto`，以便本地存在合格 Parquet panel 时自动走快路径，缺失或校验失败时回退旧路径。

已执行验证：

```powershell
python -m py_compile data\market_panel.py tools\build_panel_parquet.py config\models.py config\sections_runtime.py backtest\engine_batch.py
python -m pytest tests/test_market_panel.py tests/test_build_panel_parquet.py tests/test_config_sections.py::test_build_panel_normalizes_source_and_env_overrides tests/test_config_sections.py::test_price_panel_env_is_tracked_for_config_cache_invalidation tests/test_config_sections.py::test_build_panel_accepts_parquet_source tests/test_app_config.py::test_panel_config_is_loaded_from_config_and_env tests/test_config_package_exports.py -q
python -m pytest tests/test_batch_session_cache.py::test_run_backtest_all_stocks_panel_signals_skips_per_stock_trade_function tests/test_batch_session_cache.py::test_run_backtest_all_stocks_panel_preload_uses_shared_cache_when_parallel tests/test_batch_session_cache.py::test_run_backtest_all_stocks_panel_preload_passes_price_columns tests/test_batch_session_cache.py::test_run_backtest_all_stocks_filters_panel_missing_codes_before_parallel_plan tests/test_batch_session_cache.py::test_run_backtest_all_stocks_panel_preload_features_reach_trade_function tests/test_batch_session_cache.py::test_run_backtest_all_stocks_market_rank_uses_panel_feature_source tests/test_batch_session_cache.py::test_run_backtest_all_stocks_panel_auto_falls_back_on_failure -q
python -m pytest tests/test_benchmark_panel_fastpath.py -q
python -m pytest tests/test_market_panel.py tests/test_build_panel_parquet.py -q
python -m pytest tests/test_market_panel.py tests/test_profile_backtest_tool.py tests/test_benchmark_panel_fastpath.py -q
```

结果：

- `py_compile` 通过。
- 配置 / Parquet 读取 / 工具 verify 相关测试：18 passed。
- 批量引擎 panel 回归：7 passed。
- benchmark 工具 parquet mode 测试：2 passed。
- Parquet dataset 读取、manifest、增量合并测试已补充。
- Manifest 守卫、profile 显式 panel 参数、benchmark 显式参数测试已补充。

真实 Parquet 构建：

```powershell
python tools\build_panel_parquet.py --source-table stock_daily_all --output data/panel_cache/stock_daily --partition-by-year --replace --verify --json-out output/tools/panel_benchmark/build_panel_parquet_20260529.json
```

增量刷新命令：

```powershell
python tools\build_panel_parquet.py --source-table stock_daily_all --output data/panel_cache/stock_daily --partition-by-year --incremental-days 10 --verify
```

结果：

- rows: 3,605,640
- stocks: 5,511
- min_trade_date: 2008-02-21
- max_trade_date: 2026-04-29
- duplicate_keys: 0
- elapsed_sec: 88.984

2026-05-29 追加验证：

- 修复分区写入时物理 `year` 列误写入 Parquet 文件的问题。`year` 现在只作为 hive 分区目录名存在，避免 `pd.read_parquet(directory)` / `pyarrow.dataset` 合并 schema 时出现 `int32 vs dictionary<int32>` 冲突。
- 全量重建修复 dataset：rows=3,605,640，stocks=5,511，duplicate_keys=0，elapsed_sec=81.526。
- 增量刷新验证：`--incremental-days 10`，refresh_start_date=20260520，refresh_end_date=20260529，rows=3,605,640，stocks=5,511，duplicate_keys=0，elapsed_sec=9.463。
- 生成 manifest：`data/panel_cache/stock_daily.manifest.json`。

真实策略性能对比：

策略：`strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py`

窗口：`20260401` 到 `20260429`，`offset_days=250`，`stock_limit=0`，`N_JOBS=24`

| 模式 | backtest_all_stocks | elapsed | final_net_value | signal_stock_count | 说明 |
| --- | ---: | ---: | ---: | ---: | --- |
| 旧路径 `off` | 19.56s | 20.77s | 1.2505386839821893 | 21 | 之前同窗口确认结果 |
| MySQL panel signals + 并发读取 | 16.79s | 17.43s | 1.2505386839821893 | 21 | summary table 预读约 11.3s |
| Parquet panel signals | 9.76s | 10.34s | 1.2505386839821893 | 21 | Parquet 预读 4.615s |
| Parquet panel signals + Arrow dataset | 11.14s | 11.94s | 1.2505386839821893 | 21 | Parquet 预读 3.938s；总耗时受后续阶段波动影响 |

Repeats median 验证：

无横截面真实策略：

```powershell
python tools\benchmark_panel_fastpath.py --modes off,parquet --repeats 5 --stock-limit 0 --start-date 20260401 --end-date 20260429 --n-jobs 24 --strategies strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py --offset-days 250 --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/benchmark_off_parquet_reclaim_repeats5_20260529.json
```

- off elapsed median: 17.9390s
- parquet elapsed median: 9.4097s
- speedup: 1.906x
- reduction: 47.55%
- consistency: ok

横截面真实策略：

```powershell
python tools\benchmark_panel_fastpath.py --modes off,parquet --repeats 3 --stock-limit 0 --start-date 20260401 --end-date 20260429 --n-jobs 24 --strategies strategy_library/generated/codex_cross_sectional_momentum_rank.py --offset-days 80 --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/benchmark_off_parquet_cross_section_repeats3_20260529.json
```

- off elapsed median: 89.9627s
- parquet elapsed median: 28.1151s
- speedup: 3.200x
- reduction: 68.75%
- consistency: ok

结论：

- Parquet 结果与旧路径一致。
- 对该真实无横截面策略，Parquet panel signals 相对旧路径 `backtest_all_stocks` 提升约 50%，相对 MySQL panel signals + 并发读取提升约 42%。
- 主要收益来自去掉 MySQL 行式读取/驱动传输瓶颈，预读从约 11.3s 降到约 4.6s。
- Arrow dataset 读取进一步把预读降到约 3.9s；后续阶段仍有 Windows 调度、缓存和信号流水线波动，性能结论应以 repeats median 为准。
- repeats median 结果支持将默认 panel source 调整为 `auto`，而不是直接强制 `parquet`。

后续：

- 继续扩大真实策略迁移范围，但只迁移语义明确、已有一致性测试可覆盖的策略。
- 对没有横截面且没有昂贵逐股指标的短窗口策略，允许继续走旧路径；默认 `source=auto` 已提供本地有 Parquet 时的无感加速和失败回退。

## 2026-05-30 生产化记录

本轮按 1-5 项完成生产化收口：

1. 默认 `main.py` auto 入口验证。
2. 日常 Parquet 增量刷新命令。
3. `source=auto` 的轻量 Parquet e2e 回归。
4. 真实策略 panel hook 状态确认。
5. 文档与提交边界说明。

默认入口验证：

```powershell
python main.py
```

结果：

- exit code: 0
- `[panel] source=auto` 自动使用 `data/panel_cache/stock_daily`
- panel 预加载：stocks=1,942，rows=1,561,243，elapsed_sec=11.570
- `strategy.build_panel_signals(panel)` 进入全市场信号快路径
- 总耗时：39.64s
- 区间：20220101 到 20260506
- signal stocks: 977
- cumulative return: 621.23%
- diagnostics issues: 0

日常刷新入口：

- 新增 `tools/update_panel_cache.py`。
- 默认刷新 `stock_daily_all -> data/panel_cache/stock_daily` 最近 10 个自然日，按年分区并执行 verify。
- 支持继续透传 `tools/build_panel_parquet.py` 的参数，例如 `--end-date`、`--dry-run`、`--incremental-days`。
- 已补单元测试覆盖默认参数追加与显式参数保留。

轻量 e2e：

- 新增 `tests/test_batch_session_cache.py::test_run_backtest_all_stocks_auto_reads_parquet_panel_signals`。
- 使用临时分区 Parquet dataset 和 sidecar manifest。
- 验证 `source=auto` 能从 Parquet 读取 panel，执行 `build_panel_signals(panel)`，并跳过逐股 `backtest_one_stock`。

真实策略 hook 状态：

- `strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py`：已提供 `build_panel_features(panel)` 与 `build_panel_signals(panel)`，是当前无横截面策略 panel signals 快路径的主验证对象。
- `strategy_library/generated/codex_cross_sectional_momentum_rank.py`：已提供 `build_panel_features(panel)` 与 `build_panel_signals(panel)`，并通过真实横截面策略 benchmark 验证。
- `strategy_library/generated/codex_ma5_ma10_volume_rank_growth_boards_2025.py`：文件名包含 volume rank，但当前实现实际只用单股 MA 与 `score=volume` 做 TopN 排序，没有横截面成交量占比条件；本轮不迁移，避免改变策略语义。

真实回测性能基线：

无横截面真实策略：

```powershell
python tools\benchmark_panel_fastpath.py --modes off,parquet --repeats 5 --stock-limit 0 --start-date 20260401 --end-date 20260429 --n-jobs 24 --strategies strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py --offset-days 250 --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/benchmark_off_parquet_reclaim_repeats5_20260529.json
```

- off elapsed median: 17.9390s
- parquet elapsed median: 9.4097s
- speedup: 1.906x
- reduction: 47.55%
- consistency: ok
- final_net_value: 1.2505386839821893
- signal_stock_count: 21

横截面真实策略：

```powershell
python tools\benchmark_panel_fastpath.py --modes off,parquet --repeats 3 --stock-limit 0 --start-date 20260401 --end-date 20260429 --n-jobs 24 --strategies strategy_library/generated/codex_cross_sectional_momentum_rank.py --offset-days 80 --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/benchmark_off_parquet_cross_section_repeats3_20260529.json
```

- off elapsed median: 89.9627s
- parquet elapsed median: 28.1151s
- speedup: 3.200x
- reduction: 68.75%
- consistency: ok
- final_net_value: 1.1223914743592762
- signal_stock_count: 388

提交边界建议：

- 本次提交可以作为一个完整边界：`parquet panel auto path + daily refresh + validation`。
- 应包含代码、测试和文档；不包含 `data/panel_cache/` 真实行情数据和 `output/tools/panel_benchmark/` benchmark 产物。
- 若后续继续迁移更多策略，应按“单策略 hook 迁移 + 一致性测试 + benchmark 记录”单独提交，避免把策略语义调整混入数据层提交。

## 2026-05-30 Panel 后半段 profiling

为定位 Parquet panel 之后的瓶颈，`BatchBacktestResult` 新增可选 `stage_timings_sec`，由 `portfolio_runner.StageTimer` 合并到最终 profile JSON。新增的子阶段包括：

- `batch_panel_preload`
- `batch_panel_read_price_panel`
- `batch_panel_build_features`
- `batch_panel_split_by_stock`
- `batch_panel_build_signals`
- `batch_panel_apply_raw_signals`
- `batch_panel_signal_split`
- `batch_worker_run_total`
- `batch_collect_results`

这些字段只在 `run.profile_timing=1` 时进入 profile，不改变交易链路语义。

真实 profile 结果：

无横截面 panel signals 策略：

```powershell
python tools\profile_backtest.py --case mysql_real --strategy-module strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py --start-date 20260401 --end-date 20260429 --offset-days 250 --stock-limit 0 --n-jobs 24 --panel-source parquet --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/profile_reclaim_parquet_detail_20260530.json
```

优化前关键耗时：

- `backtest_all_stocks`: 12.15s
- `batch_panel_preload`: 4.20s
- `batch_panel_build_features`: 2.76s
- `batch_panel_build_signals`: 1.40s
- `batch_panel_apply_raw_signals`: 5.48s
- `batch_panel_signal_split`: 0.07s
- `run_signal_pipeline`: 0.70s
- `merge_net_value`: 0.07s

结论：该策略已经跳过逐股 `trade_function()`，后半段主要瓶颈是 panel raw signal 状态机对大量“无买入候选股票”的空处理。

已实施优化：

- `_apply_panel_raw_signals()` 在评估窗口内 `buy_raw` 全 False 时直接跳过该股票。
- 状态机之后若 `buy_trade` 全 False，也不再进入后续 signal panel。
- 该优化只剪掉无买入候选股票的空处理；有买入候选股票仍走原状态机。

优化后单次 profile：

```powershell
python tools\profile_backtest.py --case mysql_real --strategy-module strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py --start-date 20260401 --end-date 20260429 --offset-days 250 --stock-limit 0 --n-jobs 24 --panel-source parquet --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/profile_reclaim_parquet_detail_skip_empty_20260530.json
```

- `backtest_all_stocks`: 7.25s
- `batch_panel_apply_raw_signals`: 1.47s
- `batch_panel_signal_total`: 1.82s
- `run_signal_pipeline`: 0.62s
- `merge_net_value`: 0.06s

repeats benchmark：

```powershell
python tools\benchmark_panel_fastpath.py --modes off,parquet --repeats 3 --stock-limit 0 --start-date 20260401 --end-date 20260429 --n-jobs 24 --strategies strategy_library/generated/codex_2024_2026_qualified_reclaim_chase.py --offset-days 250 --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/benchmark_off_parquet_reclaim_repeats3_skip_empty_20260530.json
```

- off elapsed median: 17.4528s
- parquet elapsed median: 7.7194s
- off `backtest_all_stocks` median: 16.4037s
- parquet `backtest_all_stocks` median: 7.1385s
- speedup: 2.261x
- reduction: 55.77%
- consistency: ok

横截面策略 profile：

```powershell
python tools\profile_backtest.py --case mysql_real --strategy-module strategy_library/generated/codex_cross_sectional_momentum_rank.py --start-date 20260401 --end-date 20260429 --offset-days 80 --stock-limit 0 --n-jobs 24 --panel-source parquet --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/profile_cross_section_parquet_detail_20260530.json
```

关键耗时：

- `backtest_all_stocks`: 36.33s
- `batch_panel_preload`: 1.94s
- `batch_panel_build_features`: 1.09s
- `batch_panel_adapt_price_cache`: 3.52s
- `batch_worker_run_total`: 29.05s
- `batch_collect_results`: 6.13s
- per stock avg: read=0.0016s, trade_func=0.0202s, state_machine=0.0360s
- `run_signal_pipeline`: 0.68s
- `merge_net_value`: 0.63s

结论：横截面策略的主要剩余瓶颈不在 TopN 或净值阶段，而在逐股 `trade_function()` + 状态机，以及 loky 结果回收。下一步若要继续优化横截面策略，应优先为这类策略增加 `build_panel_signals(panel)`，让横截面特征和信号状态机都在 panel 内一次完成。

## 2026-05-30 横截面策略 build_panel_signals 迁移

本轮将真实横截面策略 `strategy_library/generated/codex_cross_sectional_momentum_rank.py` 从“panel 预计算特征 + 拆分逐股 `trade_function()`”升级为“panel 预计算特征 + panel 级 raw signals”。交易状态机仍由批量引擎 `_apply_panel_raw_signals()` 统一执行，避免策略内复制持仓状态语义。

代码调整：

- 策略内抽出 `FEATURE_COLUMNS` / `RANK_COLUMNS`。
- `trade_function(df)` 继续兼容单股输入；若外部已注入 `market_rank` / `market_rank_count` / `market_pct_rank`，沿用旧链路排名。
- 新增 `_attach_panel_rank_columns(panel)`，按 `trade_date, cross_section_score desc, stock_code asc` 计算全市场排名，与 `backtest.market_rank` 的排序口径一致。
- 新增 `_signal_conditions(df)`，由 `trade_function(df)` 和 `build_panel_signals(panel)` 共用，避免买卖条件漂移。
- 新增 `build_panel_signals(panel)`，输出 `buy_signal_raw` / `sell_signal_raw` / `direction` 等引擎必需列，让 parquet panel 快路径跳过逐股 `trade_function()` 和 loky 结果回收。

新增一致性测试：

```powershell
python -m py_compile strategy_library\generated\codex_cross_sectional_momentum_rank.py
python -m pytest tests\test_generated_cross_sectional_panel_features.py tests\test_generated_cross_sectional_strategy.py -q
python -m pytest tests\test_market_panel.py tests\test_batch_session_cache.py::test_run_backtest_all_stocks_auto_reads_parquet_panel_signals tests\test_benchmark_panel_fastpath.py -q
```

结果：

- strategy compile: passed
- cross-sectional strategy tests: 4 passed
- panel/framework regression: 19 passed

真实 profile：

```powershell
python tools\profile_backtest.py --case mysql_real --strategy-module strategy_library/generated/codex_cross_sectional_momentum_rank.py --start-date 20260401 --end-date 20260429 --offset-days 80 --stock-limit 0 --n-jobs 24 --panel-source parquet --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/profile_cross_section_parquet_panel_signals_20260530.json
```

该单次 profile 发生冷缓存/系统调度波动，`backtest_all_stocks=42.53s`，其中：

- `batch_panel_preload`: 12.78s
- `batch_panel_build_features`: 8.46s
- `batch_panel_build_signals`: 1.80s
- `batch_panel_apply_raw_signals`: 16.62s
- `batch_panel_signal_split`: 8.60s

因此真实性能结论不使用单次 profile，而使用 repeats median。

真实 repeats benchmark：

```powershell
python tools\benchmark_panel_fastpath.py --modes off,parquet --repeats 3 --stock-limit 0 --start-date 20260401 --end-date 20260429 --n-jobs 24 --strategies strategy_library/generated/codex_cross_sectional_momentum_rank.py --offset-days 80 --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/benchmark_off_parquet_cross_section_panel_signals_repeats3_20260530.json
```

结果：

- off elapsed median: 104.0249s
- parquet elapsed median: 8.4192s
- off `backtest_all_stocks` median: 102.0013s
- parquet `backtest_all_stocks` median: 6.2458s
- speedup: 12.356x
- reduction: 91.91%
- consistency: ok
- final_net_value: 1.1223914743592762
- signal_stock_count: 388

Parquet panel signals 的 median 阶段耗时：

- `batch_panel_preload`: 1.7713s
- `batch_panel_read_price_panel`: 0.4150s
- `batch_panel_build_features`: 1.0178s
- `batch_panel_build_signals`: 0.4112s
- `batch_panel_apply_raw_signals`: 1.9694s
- `batch_panel_signal_split`: 1.2657s
- `run_signal_pipeline`: 2.0044s
- `merge_net_value`: 0.1286s

对比上一版只有 `build_panel_features(panel)` 的横截面 benchmark：

- parquet elapsed median: 28.1151s -> 8.4192s
- parquet `backtest_all_stocks` 主要瓶颈从逐股 `trade_function()` / 状态机 / loky 回收，转为 panel 状态机与信号拆分。

结论：

- 对包含横截面排名的策略，工程最优路径是 `Parquet panel -> build_panel_features(panel) -> build_panel_signals(panel) -> 引擎统一状态机/TopN/净值`。
- 只做 `build_panel_features(panel)` 能保证横截面指标一次性计算，但仍会把单股信号生成和状态机分发到 loky，性能收益有限。
- 后续优化优先级应转向 `_apply_panel_raw_signals()` 的状态机内核和 `run_signal_pipeline`，而不是继续改数据库读取。

## 2026-05-30 Panel Raw Signals 与 Split 优化

本轮继续优化上节结论中的两项后半段瓶颈：

1. `_apply_panel_raw_signals()`。
2. `batch_panel_signal_split`。

实现调整：

- `_apply_panel_raw_signals()` 不再复制完整 `signal_panel` 后逐股票处理全量行。
- 先用向量化 mask 筛出评估窗口内存在 `buy_signal_raw=True` 的股票，只对这些股票执行状态机。
- 状态机仍按单股 `trade_date` 顺序执行，继续使用 `apply_trade_state_machine()`，不改变 T+1、terminal buy 和持仓状态语义。
- 状态机完成后，中间 `work` 只保留买/卖事件行，不再把大量空 `direction` 行传给 split。
- `batch_panel_signal_split` 不再反复 `grouped.get_group(code)` 和逐组排序；直接遍历已经按 `stock_code, trade_date` 排序的事件行。
- `_price_frame_with_panel_directions()` 只复制价格回测需要的基础列，避免把 panel feature/signal 扩展列带入 `price_frames`。

新增/复跑测试：

```powershell
python -m py_compile backtest\engine_batch.py
python -m pytest tests\test_batch_session_cache.py::test_run_backtest_all_stocks_panel_signals_skips_per_stock_trade_function tests\test_batch_session_cache.py::test_run_backtest_all_stocks_auto_reads_parquet_panel_signals tests\test_market_panel.py tests\test_generated_cross_sectional_panel_features.py -q
python -m pytest tests\test_batch_session_cache.py::test_run_backtest_all_stocks_panel_signals_skips_per_stock_trade_function tests\test_batch_session_cache.py::test_run_backtest_all_stocks_auto_reads_parquet_panel_signals tests\test_batch_session_cache.py::test_run_backtest_all_stocks_panel_preload_features_reach_trade_function tests\test_market_panel.py tests\test_generated_cross_sectional_panel_features.py tests\test_generated_cross_sectional_strategy.py tests\test_benchmark_panel_fastpath.py -q
```

结果：

- compile: passed
- 第一组回归：19 passed
- 第二组回归：25 passed

真实 profile：

```powershell
python tools\profile_backtest.py --case mysql_real --strategy-module strategy_library/generated/codex_cross_sectional_momentum_rank.py --start-date 20260401 --end-date 20260429 --offset-days 80 --stock-limit 0 --n-jobs 24 --panel-source parquet --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/profile_cross_section_parquet_panel_signals_split_opt_20260530.json
```

结果：

- `backtest_all_stocks`: 5.73s
- `batch_panel_apply_raw_signals`: 1.62s
- `batch_panel_signal_split`: 1.19s
- `batch_panel_signal_total`: 2.94s
- `run_signal_pipeline`: 1.89s
- `merge_net_value`: 0.14s
- `final_net_value`: 1.1223914743592762
- `signal_stock_count`: 388

真实 repeats benchmark：

```powershell
python tools\benchmark_panel_fastpath.py --modes off,parquet --repeats 3 --stock-limit 0 --start-date 20260401 --end-date 20260429 --n-jobs 24 --strategies strategy_library/generated/codex_cross_sectional_momentum_rank.py --offset-days 80 --panel-path data/panel_cache/stock_daily --json-out output/tools/panel_benchmark/benchmark_off_parquet_cross_section_panel_signals_split_opt_repeats3_20260530.json
```

结果：

- off elapsed median: 103.3182s
- parquet elapsed median: 6.9246s
- off `backtest_all_stocks` median: 101.5788s
- parquet `backtest_all_stocks` median: 4.8429s
- speedup: 14.921x
- reduction: 93.30%
- consistency: ok
- final_net_value: 1.1223914743592762
- signal_stock_count: 388

Parquet panel signals 的 median 阶段耗时：

- `batch_panel_apply_raw_signals`: 0.8459s
- `batch_panel_signal_split`: 1.1610s
- `batch_panel_signal_total`: 2.0926s
- `batch_panel_preload`: 1.7447s
- `batch_panel_build_features`: 0.9724s
- `batch_panel_build_signals`: 0.3650s
- `run_signal_pipeline`: 1.9650s
- `merge_net_value`: 0.1305s

对比迁移 `build_panel_signals(panel)` 后、但未做本轮后半段优化的 repeats median：

- parquet elapsed median: 8.4192s -> 6.9246s
- parquet `backtest_all_stocks` median: 6.2458s -> 4.8429s
- `batch_panel_apply_raw_signals`: 1.9694s -> 0.8459s
- `batch_panel_signal_split`: 1.2657s -> 1.1610s
- `batch_panel_signal_total`: 3.4413s -> 2.0926s

结论：

- 这两项优化主要收益来自减少 raw signal 状态机前后的全量 DataFrame 拷贝与空行传递。
- `batch_panel_signal_split` 的可优化空间已明显缩小，剩余主要是为每个信号股票构建 price frame 时的日期映射和复制。
- 当前新的第一瓶颈是 `run_signal_pipeline` 约 2s，其次是 Parquet preload 与特征计算。继续追求 5s 以下需要优化 TopN/信号流水线或缓存派生特征，工程边界会比本轮更大。
