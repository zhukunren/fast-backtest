# V1 并行化指南

## 总体模型

V1 只有两个并行层次，且一次运行只启用一个主并行轴：

```text
多策略/多参数
  主进程 Supervisor -> 独立 strategy subprocess

单策略大 Panel
  一个回测进程 -> stock-local feature task 的受控线程池
  -> 完整 Panel market/signal -> 顺序 portfolio/broker/NAV
```

主进程不再使用 `joblib worker -> Popen` 双层调度；单策略 Panel 也不再把 Pandas 分区序列化到
独立进程。并行只改变纯计算阶段，不改变 Panel 行身份、横截面输入顺序或组合资金状态。

## 多策略并行

`tools/multi_strategy_backtest.py` 由主进程直接创建和管理实际回测子进程：

- 最多同时运行 `outer_workers` 个策略；
- 每个策略拥有独立输出目录、超时和进程树；
- 子进程完成后立即写入 `summary.csv` 和 `checkpoint.json`；
- Windows 使用 `taskkill /PID <pid> /T /F`，POSIX 使用独立进程组；
- 主进程持有全部活动子进程句柄，Ctrl+C 可以统一清理；
- 子进程内强制 `KERNEL_THREADS=1`，不与 Panel 线程池嵌套。

```powershell
python tools/multi_strategy_backtest.py --n-jobs 4
python tools/multi_strategy_backtest.py --n-jobs 1
python tools/multi_strategy_backtest.py --n-jobs -1
```

策略列表按 `casefold` 排序。完成顺序只用于增量报告，不参与任何交易计算；checkpoint 会保留实际完成的
结果和状态。短任务可能被 Python 启动和 Panel 读取成本主导，应优先使用 `outer_workers=1` 或较小并发数。

## 单策略 Panel 并行

当满足以下条件时，curve/assess 的 Panel feature 阶段可启用线程分区：

- `performance.kernel_threads > 1`；
- Panel 行数达到 `parallel_partition_threshold`；
- 策略 `feature_scope="stock"`；
- `StrategyPlan` 显式挂载 `StockFeatureKernel`，并声明 `scope="stock"`、`deterministic=True`、`parallel_safe=True`；
- 至少有两只股票。

分区规则：

- 输入必须已经按 `stock_code`, `trade_date` 稳定升序排列；
- 一只股票的完整历史只能属于一个分区；
- 分区通过浅切片共享父进程 Panel 的只读列，不复制完整 DataFrame；
- 线程任务只执行 `StrategyPlan` 的 `StockFeatureKernel`；普通 Pandas/NumPy hook 即使是 stock-local 也顺序执行；
- 特征结果在父进程按原始连续行位合并；
- market features、rank、aggregate、cross-section transforms 和 `compute_signals()` 继续接收完整 Panel；
- allocation、broker、现金、持仓、风险和 NAV 继续按交易日顺序执行。

```ini
[performance]
outer_workers = 1
kernel_threads = 1
parallel_partition_threshold = 100000
parallel_partition_max = 32
```

环境变量：

```powershell
$env:KERNEL_THREADS = "4"
$env:PARALLEL_PARTITION_THRESHOLD = "100000"
$env:PARALLEL_PARTITION_MAX = "32"
```

`kernel_threads=-1` 会解析为 CPU 数，但实际线程数不会超过股票分区数和 `parallel_partition_max`。
内存保护只为父进程 Panel 和每个分区的临时 feature buffer 预留空间，不再按进程数计算整份 Panel 的副本。
内存不足时降低线程数或关闭单策略线程分区；不会在任务失败后以另一套回测实现重试。

## Plan Cache

参数扫描可以向 `run_backtest()` 或 session facade 显式注入 `ExecutionCache`。cache 只保存只读
feature/signal ndarray，且 key 必须同时绑定 immutable panel manifest、PIT、schema、sidecar、universe、
日期窗口、`StrategyPlan` hash 和声明参数 hash。没有稳定 manifest identity 时不会跨运行命中；cache 有界并由
调用方持有生命周期，不创建进程级隐式共享状态。signal 命中会直接重建当前 `ColumnStore`，不绕过 selection、
allocation 或 portfolio execution，因此 cache 不改变金融语义。

## 为什么不按日期并行

日期分区会截断单股 rolling/shift/pct_change 历史，并且无法直接并行跨交易日的现金、持仓和风险状态。
因此：

- 股票内 feature 可以按完整股票边界拆分；
- cross-section feature 必须看到完整日期截面；
- portfolio/broker/NAV 必须使用一个确定性日期状态机；
- 只有经过证明互不影响的同日纯计算才可以在 kernel 内部并行。

组合执行的日期/阶段提交由 `backtest.execution_state_machine.ExecutionStateMachine` 统一调度。broker
使用 `open_exits -> open_entries -> close_exits -> close_entries -> intraday_exits -> snapshot`；
fixed-rebalance 使用 `decision -> snapshot`。两者不并行资金、持仓、成交或风险状态。

## 策略能力边界

并行调度不改变 LLM 作者 API。策略仍只依赖 `strategies.api`，并可以使用 rule、factor、panel profile、
额外字段、market rank/breadth、横截面变换、timing、board membership、风险和类型化参数。

`StrategyPlan` 是 loader 发布的唯一策略阶段计划；调度器消费 plan，不要求作者编写进程、线程、分区、
数组回填或输出清理代码。`feature_scope` 只声明 feature 阶段的状态边界，不是降低指标、函数或条件复杂度
的限制。

## 性能诊断

先固定顺序结果，再测量并行配置：

```powershell
python tools/profile_backtest.py --case mysql_real --stock-limit 200 --start-date 20240101 --end-date 20251231 --strategy-module strategy_library.validated.codex_2021_now_star_chinext_3x2
$env:KERNEL_THREADS = "2"
python tools/profile_backtest.py --case mysql_real --stock-limit 200 --start-date 20240101 --end-date 20251231 --strategy-module strategy_library.validated.codex_2021_now_star_chinext_3x2
```

至少记录：

- `panel_load`；
- `batch_panel_build_features`；
- `batch_panel_parallel_execution`；
- `batch_panel_merge_partitions`；
- `batch_panel_build_signals`；
- `engine_run`；
- 进程树峰值 RSS 和父进程工作集。

当前 `--quick` 只验证命令链。正式性能验收必须绑定同一 Panel/PIT identity、配置、策略集合和候选 SHA，
并同时比较 wall-clock 与资源使用，不得通过缩小 workload 或更新 baseline 达标。

## 验证

并行相关变更至少执行：

```powershell
python -m pytest tests/test_panel_partitioning.py tests/test_parallel_equivalence.py tests/test_multi_strategy_timeout.py -q
python tests/test_offline_smoke.py
python tools/llm_authoring_gate.py
python tools/perf_smoke.py --quick
python tools/hotpath_smoke.py --quick
```

修改策略模板、公共 API、authoring capability 或 compiler 时，必须再执行完整
`python tools/llm_authoring_gate.py`；修改热路径、Panel、状态机或批量调度时，最终 candidate 还必须执行
`python tools/full_quality_gate.py --profile full --gate-set all --include-web-build --include-topn-slice`。

## 设计原则

1. 只并行纯计算，不并行有资金状态的交易循环。
2. 只共享只读 Panel，不共享可变策略或组合状态。
3. 只维护一个 Supervisor、一个 StrategyPlan 和一个执行状态机。
4. 先验证 exact result digest，再判断性能收益。
5. 并行没有收益时选择顺序执行，不为“使用更多核心”保留低效路径。
