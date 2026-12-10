# V1 并行化指南

## 总体模型

V1 只有两个并行层次，且一次运行只启用一个主并行轴：

```text
多策略/多参数
  主进程 Supervisor -> 有界常驻 worker -> 独立策略/账户

单策略大 Panel
  一个回测进程 -> StrategyPlan Feature DAG 的受控 kernel wave
  -> stock/date/row stages with barriers -> 顺序 portfolio/broker/NAV
```

主进程不再使用 `joblib worker -> Popen` 双层调度；单策略 Panel 也不再把 Pandas 分区序列化到
独立进程。并行只改变纯计算阶段，不改变 Panel 行身份、横截面输入顺序或组合资金状态。

## 多策略并行

显式传 `--dir strategy_library` 会枚举统一库并按源码去重，支持用完整模块名或 Web 发布名称选择目标。批跑使用本次 CLI 的回测配置。新批次的库内策略产物目录使用带分组的模块名，同名策略和不同安装包的产物各自保存。

`tools/multi_strategy_backtest.py` 使用内存预算内的常驻 worker 执行独立策略。策略清单按 `casefold` 排序，
配置经父进程管道传入。每项独立加载策略模块，计算特征和信号，并建立自己的账户上下文。

```powershell
# 默认在 output/tools/multi_strategy/batch_<run_id>/ 新建批次
python tools/multi_strategy_backtest.py
# 也可显式指定一个新的空目录
python tools/multi_strategy_backtest.py --dir strategy_library/generated --output-dir output/tools/multi_strategy/batch_001 --workers 1
# 中断或内存准入拒绝后恢复
python tools/multi_strategy_backtest.py --dir strategy_library/generated --output-dir output/tools/multi_strategy/batch_001 --workers 1 --resume
# 同批次重试失败及超时项
python tools/multi_strategy_backtest.py --dir strategy_library/generated --output-dir output/tools/multi_strategy/batch_001 --resume --retry-failed
```

- `batch.sqlite` 一次登记任务清单和源码 SHA-256，每个完成结果独立提交；不反复排序/序列化全部任务。
- 多 worker 从同一输出父目录的相容账本读取成功任务耗时。配置、数据、运行时、依赖和策略源码一致时，
  按该策略的耗时中位数从长到短领取任务。未见策略使用已知估计的中位数，优先级相同则按原任务 ID 领取。
  任务编号和恢复身份仍以登记的策略清单为准。
- `summary.csv` 追加写摘要；恢复时从账本流式重建，修复上次中断造成的 CSV 缺项，不重复提交结果。
- `checkpoint.json` 使用 schema 2，含固定数量的计数、身份、账本路径、状态和批次计时字段。
- `--resume` 拒绝不同配置、数据版本、运行时、依赖版本、策略源码或目标清单；运行中的未完成任务回到 pending。
- 未指定输出目录时，每次自动新建 `output/tools/multi_strategy/batch_<run_id>/`，启动日志打印实际路径。
  `--output-dir` 和 `MULTI_STRATEGY_OUTPUT_DIR` 指定的固定目录仍要求为空；已有账本或摘要不会被覆盖。
  续跑必须指定已有批次目录（或通过上述环境变量指定）；旧版只有 CSV/checkpoint 的目录不支持 SQLite 续跑。
  默认不保留明细，`--keep-artifacts` 显式保留。
- 默认 `--worker-max-jobs 256`，任务数达到上限或任务失败后回收进程；策略模块引用、环境、工作目录和子进程在任务边界清理。
- `--worker-memory-mb 6144` 是每 worker 的私有内存预算；准入保留主进程 1 GiB，以及已有 worker 尚未分配的预算。
  无法读取内存或预算不足时不启动进程；`blocked_memory` 保留待办并返回 2，可在资源充足时恢复。
- 内部 kernel、BLAS、NumExpr 和 Numba 线程固定为 1；外层 `--workers` 控制策略并发，不能以逻辑核心数替代内存预算。
- 超时、私有内存超限和宿主内存压力会终止所属 worker 树；Ctrl+C 保存可恢复状态，返回 130。正常完成有失败项返回 1。
- `--worker-max-jobs 1 --no-panel-reuse` 提供同引擎、同配置的无复用诊断路径，不改变交易规则。

原始行情由 `BatchPanelInputs` 显式借用 `PanelHotStore` 的只读映射。同数据、股票范围、日期窗口、
复权和缺行处理口径共用基础列与位置索引。额外列只读取尚未保留的字段及对齐键，并核对股票、日期和行序。
每个策略收到自己请求的列。无 PIT/附加数据时直接消费封存输入；需要注解或
声明式数据对齐时先隔离本轮输入，再执行原对齐流程。配置继续使用 `panel.source=parquet`，无需修改 config.ini。
额外文本、对象或其他不可直接映射的字段沿用原始读取路径，保留空值和 dtype，避免存储编码改变作者可见数据。

每 worker 最多留存 4 个行情窗口、512 MiB（且不超过 worker 预算的四分之一），补充列和目录注解计入预算。
较大视图只在当前任务持有租约。磁盘默认最多保留 16 个基础视图，达到上限时新窗口按原 Parquet 路径读取。
已有形状可以更新版本，
发布后回收没有租约记录的旧版本。
不同进程通过同一派生目录共享只读文件，首次转换受进程锁保护。输入文件变化会拒绝继续当前批次。

通过 `--market-cache-dir output/tools/shared_market` 指定独立目录，可在不同输出批次中复用相同版本和请求形状的
映射。首次任务构建视图，后续进程打开经校验的视图。视图版本绑定完整行情文件清单的状态、来源内容身份和请求范围。
`--no-panel-reuse` 走诊断用冷读路径。运行结果和候选源目录与共享目录分开。

`checkpoint.json` 的 `batch_timings_sec` 记录配置准备、账本初始化、worker 启动与就绪、派发及提交。
`batch_counters` 记录本次调用的启动数、峰值在途任务数、采样私有内存、提交次数和历史耗时命中的任务数量。
任务结果中的 `market_view_task_delta` 记录映射构建、磁盘打开、内存租约命中和补列开销。
监督器把同轮已收到的结果放入一个事务，提交后追加 CSV，恢复继续以单写者 SQLite 为准。
计时含并发或嵌套阶段，吞吐以独立测得的整批墙钟为分母。

该 CLI 延续受信本地 Python 执行边界；Web 未受信策略仍使用其既有隔离执行。金融等价测试使用固定离线输入；
quick 性能检查不构成百万任务吞吐或长窗口性能非回退证明。

## 单策略行情快照

CLI、Agent 和 Web 的标准组合会话可以通过进程环境变量 PRICE_PANEL_MARKET_CACHE_DIR 借用已发布的只读行情快照。缓存目录与行情源和运行输出分开，由平台写入租约和锁文件。视图按行情版本、股票池、实际读取窗口、列、复权和 PIT 输入区分。完整列视图保留股票代码与历史名称的对象类型和空值，数值列及行位置索引直接映射。

先对固定的策略输入运行一次构建，再将 PRICE_PANEL_MARKET_CACHE_BUILD 设为 0 进行常规回测。

```powershell
$env:PRICE_PANEL_MARKET_CACHE_DIR = "D:/jshs-market-cache"
$env:PRICE_PANEL_MARKET_CACHE_BUILD = "1"
python main.py
$env:PRICE_PANEL_MARKET_CACHE_BUILD = "0"
```

部署时将变量传给启动 Agent 或 Web 的平台进程。常规运行优先借用完整列视图，也兼容已有批跑视图。缓存缺失、不可验证或超过映射预算时回到 Parquet。常驻主机可以复用同一版本的完整散列校验，文件身份、大小或变更时间不一致时重新验证。构建权限由平台持有，隔离策略继续从既有数据端口取得获准输入。

### 受信只读发布

只有平台管理员控制的本地缓存目录才适合启用 PRICE_PANEL_TRUST_READONLY_CACHE=1。用同一设置构建视图时，发布者校验内容并把数组标记为只读，记录文件身份、大小和时间标记。新进程核对已发布的标记和数组头部后可以使用该读法。快照文件改变、权限变更、标记缺失或系统无法提供可靠时间标记时执行完整 SHA-256 校验。普通缓存默认在新进程首开时执行完整校验。

## 单策略 Panel 并行

当满足以下条件时，curve/assess 的 Panel 纯计算阶段可启用受控并行：

- `performance.kernel_threads > 1`；
- Panel 行数达到 `parallel_partition_threshold`；
- 至少存在两个可独立计算的股票或交易日单元；
- 股票内阶段使用显式安全 kernel，或处于已验证的 legacy `feature_scope="stock"` 迁移适配；
  shared plan 按节点 scope 调度，混合策略中的 stock 节点也可分股执行；
- 日期/横截面阶段只使用完整交易日截面；
- 节点声明 `deterministic=True`、`parallel_safe=True`，且资源预算允许并行。

分区规则：

- 输入必须已经按 `stock_code`, `trade_date` 稳定升序排列；
- 一只股票的完整历史只能属于一个分区；
- shared stock 分区通过连续切片共享只读输入，只构造局部股票 offset/id，不重建完整 PanelIndex；
- 节点按依赖图拓扑顺序执行；每个并行 wave 完成后才进入下一个 wave；
- stock 节点保留每只股票的完整历史；date/date-group 节点保留完整交易日截面；
- 特征结果在父进程按 canonical row position 合并，并严格校验列名、长度和 dtype；
- market rank、aggregate、breadth 和 cross-section transforms 可按日期块并行；
- 显式 `SignalKernel` 可按 row/date block 并行，普通 `compute_signals()` 仍按顺序执行；
- allocation、broker、现金、持仓、风险和 NAV 继续按交易日顺序执行。

共享执行器把多输出 kernel 当作一个计算批次，在完整股票历史块中一次求出关联输出，
由各任务写入互不重叠的预分配区间，barrier 后才发布只读结果。整段 node cache 身份、
独立失效、dtype、输入保护和 warm 命中仍由同一个共享计划拥有，不另建分区缓存或第二套引擎。

日期阶段先建立稳定 date-major 分组，每个完整日期块只打包所需派生列一次，再计算所有请求的
截面统计与排名。已验证的原生 reducer 释放 GIL，保留稳定并列排名与补偿样本方差的运算顺序；
任意作者 reducer 默认保持其原始回调，不能自动替换。跨日期的补偿 rolling 状态在 barrier 后按完整
日期序列推进，不在 halo 边界重新初始化。广播复用同一行到日期的位置映射，并只物化声明输出及依赖。
需要历史状态的 native date kernel 必须提供显式 `parallel_builder`，否则保留完整上下文执行。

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

`kernel_threads=-1` 会解析为 CPU 数，但实际线程数不会超过当前 wave 的工作单元数、
`parallel_partition_max` 和内存预算。内存保护为父进程 Panel、每个 wave 的 scratch buffer 和
声明的 kernel 资源预留空间；缺少可用内存探测时关闭可选并行，而不是盲目启动 worker。
Python/Pandas hook 只能作为迁移适配，稳定性能路径应使用 NumPy/Numba/native kernel；
并行任务失败时不会用另一套回测实现重试。

Pandas 公式适配器的 copy-on-write 设置由重叠 builder 共享生命周期：首个 builder 保存并开启设置，
最后一个 builder（包括异常退出）恢复原值。锁只保护进入/退出计数，不串行执行公式；builder 自身不得
更改全局 Pandas 选项。标准股票 kernel 与 native profile 共用线性 rolling 实现，样本标准差使用
带补偿的 Welford 更新，保留 NaN、完整股票边界和 `ddof=1` 语义。

横截面 kernel 先建立稳定日期行分组，再逐组计算，禁止每个日期重新扫描完整数组。内置通用 OHLCV
profile 只求值声明输出及其依赖，同次调用内复用公共中间列，结束后立即释放未输出的 scratch 数组。
同一次特征或信号执行可以在预算内复用股票窗口的行边界，分组缩尾在一次样本访问中计算上下分位数。

内置 Numba/native kernel 使用持久化编译缓存，但每个新进程的首次调用仍可能承担编译成本。性能验收必须
分别记录 cold-start 与 warm-run，短 Panel 或简单公式可能因编译、线程调度和结果合并而变慢；不能用一次
短任务的 native 运行时间宣称整体加速。

实际 worker 数以 `panel_parallel_workers` 为准，执行证据另读 `batch_shared_parallel_stock_tasks`、
`batch_shared_parallel_date_tasks` 和各自阶段秒数；这些计时包含在 feature 总耗时内，不能再次相加。
线程配置或存在 DAG 不能替代真实执行计数。普通信号 hook 仍只调用一次，报告发布和资金状态仍顺序执行。
当前原生环境使用 `constraints-ci.txt` 的 NumPy 2.4.6 / Numba 0.68.0 / llvmlite 0.50.0；Python 3.12
也支持已验证的 NumPy 2.5.3。历史 Numba 0.65.1 拒绝 NumPy 2.5，导致 Python/Pandas 回退；当前
要求 Numba `>=0.68,<0.69`、NumPy `<2.6`，CI 的 NumPy 2.4.6 同时支持 Python 3.11。
`strategies.native_feature_runtime.native_backend_status()` 可报告后端与导入错误。

### Windows 原生滞后算子

Windows x64 使用 Visual Studio C++ x64 工具，在仓库根目录构建 DLL。

```powershell
python tools/build_native_stock_shift.py
```

构建工具用 MSVC 分别编译 `stock_shift`、滚动均值和逐股持仓收益的内核。独立进程验证 DLL 的 ABI、边界和逐位输出后，按源码版本放入 `JSHS_CACHE_ROOT` 管理的本地缓存。构建后启动的回测进程会自动使用兼容的 DLL。滞后算子适用输入为对齐的连续 float64 数值列和同长的 int32 或 int64 股票 ID 列。其它输入及 DLL 缺失时走现有后端。设置 `JSHS_STOCK_SHIFT_AOT=0` 可单独切换滞后算子的后端。

### Windows 原生滚动均值

同一构建命令生成独立的滚动均值 DLL。标准回测的 `stock_rolling(..., mode="mean")` 在 Numba 后端初始化之前尝试此路径，沿用现有的按股窗口、`min_periods`、有限值计数和补偿累加顺序。其余滚动模式使用各自的现有实现。设置 `JSHS_STOCK_ROLLING_AOT=0` 可单独切换滚动均值后端，供两种实现做配对对照。

### Windows 原生逐股收益

逐股报告的持仓、买卖标记和日收益计算可以直接调用同一命令构建的 DLL。现有 `performance.net_value_jit` 控制是否使用编译后端。兼容输入为等长的连续 float64 价格与布尔交易标记列。设置 `JSHS_POSITIONS_RETURNS_AOT=0` 可单独切换逐股收益后端。

## Feature DAG

受信的一次性 Codex 回测默认旁路节点缓存指纹，设置 `JSHS_FEATURE_NODE_CACHE=1` 可恢复缓存对照。常驻和批量入口沿用其缓存配置。图执行可按原运算顺序融合符合条件的双目逐行运算，并保留显式输出、别名和时序窗口的边界。

复合策略不再使用一个全局 `feature_scope` 决定整个策略的执行方式。策略可以在 `StrategyPlan` 中声明
多个节点：

```text
close, volume
  -> momentum_20       [stock]
  -> volatility_20     [stock]
  -> momentum_rank     [date]
  -> industry_zscore   [date_group]
  -> buy/sell intent    [row/date]
```

节点必须声明输入、输出、scope、lookback/warmup/halo、dtype、backend、确定性、并行安全标志、
scratch 资源和实现 hash。`date` 节点的跨日期窗口必须通过 halo 或前缀状态处理，不能直接切断窗口。
计划会拒绝循环依赖、未对齐输出、跨分区 dtype 漂移和未声明的未来输入。

并行只发生在纯计算 wave；wave 之间有 barrier，资金和成交状态永远不进入线程池。任务完成顺序、
线程调度顺序和 worker 数变化不参与金融结果。

## Plan Cache

参数扫描可以向 `run_backtest()` 或 session facade 显式注入 `ExecutionCache`。cache 只保存只读
feature/signal ndarray，且 key 必须同时绑定 immutable panel manifest、PIT、schema、sidecar、universe、
日期窗口、`StrategyPlan` hash 和声明参数 hash。没有稳定 manifest identity 时不会跨运行命中；cache 有界并由
调用方持有生命周期，不创建进程级隐式共享状态。signal 命中会直接重建当前 `ColumnStore`，不绕过 selection、
allocation 或 portfolio execution，因此 cache 不改变金融语义。

feature cache 的列名在 feature 阶段结束时冻结，不能包含随后注入的市场列或 signal score。信号缓存
未命中而特征缓存命中时，仍完整执行市场与信号阶段；顺序、股票分区和 FeatureGraph 路径遵守同一边界。

## 为什么不按日期并行

日期分区会截断单股 rolling/shift/pct_change 历史，并且无法直接并行跨交易日的现金、持仓和风险状态。
因此：

- 股票内 feature 可以按完整股票边界拆分；
- cross-section feature 必须看到完整日期截面，并可在日期块之间并行；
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
python tools/profile_backtest.py --case panel_real --stock-limit 200 --start-date 20240101 --end-date 20251231 --strategy-module strategy_library.validated.codex_2021_now_star_chinext_3x2
$env:KERNEL_THREADS = "2"
python tools/profile_backtest.py --case panel_real --stock-limit 200 --start-date 20240101 --end-date 20251231 --strategy-module strategy_library.validated.codex_2021_now_star_chinext_3x2
```

至少记录：

- `panel_load`；
- `batch_panel_build_features`；
- `batch_panel_parallel_execution`；
- `batch_panel_merge_partitions`；
- `batch_panel_cross_section_wave`（如适用）；
- `batch_panel_build_signals`；
- `engine_run`；
- 进程树峰值 RSS 和父进程工作集。

当前 `--quick` 只验证命令链。正式性能验收必须绑定同一 Panel/PIT identity、配置、策略集合和候选 SHA，
并同时比较 wall-clock 与资源使用，不得通过缩小 workload 或更新 baseline 达标。

根策略库与 Web 目录是不同源码 owner；性能样本必须覆盖实际运行的 owner 和执行计划，不能使用根目录
Pandas 策略的计时替代 Web FeatureGraph 策略验收。worker 请求值也不能替代实际启用并行的记录；内存
预算降为顺序的样本只说明顺序路径的耗时。

策略内部迁移时，推荐先保留 Pandas/NumPy hook 作为 correctness oracle，再把已确认的热点封装为
`FeatureGraph` 节点。`StandardStockKernel` 适合单一常用算子，`NativeStockFeatureKernel` 适合把多个
股票内公式合并为一次数组扫描；两者都必须声明真实输入、输出、窗口和 backend，不能把任意 Python
函数仅通过设置 `parallel_safe=True` 伪装成并行 kernel。可直接运行的参考入口是
`strategies/templates/native_feature_graph_template.py`。

复合策略内部的边界固定为 `stock -> barrier -> date/date_group -> barrier -> signal`。Graph signal
阶段只能消费已经物化的特征和框架注入列，不能再次调用 feature builder；否则会产生重复计算、输入列
所有权冲突或结果变化。与旧策略做迁移时，必须先逐列和 raw buy/sell exact，再比较 selection、成交、
持仓、净值和 metrics；`allclose` 或最终净值相同不足以证明正确。

市场 aggregate 的调度有一个特例：当同一策略声明多个日期 aggregate 时，runtime 保留一次完整
panel 的 Pandas reduction；按日期块为每个 aggregate 重复创建 groupby 的调度成本通常高于计算本身。
只有单一 aggregate 才进入 date wave。该选择不改变 reduction 结果，只避免在多 aggregate 策略上把并行
开销误认为加速。

## 验证

并行相关变更在完整重构期间至少执行：

```powershell
python -m pytest tests/data/test_panel_partitioning.py tests/backtest/test_parallel_equivalence.py tests/tools/test_multi_strategy_timeout.py -q
python -m pytest tests/tools/test_strategy_batch_runner.py tests/tools/test_strategy_batch_worker.py tests/tools/test_strategy_batch_ledger.py -q
python tests/test_offline_smoke.py
python tools/llm_authoring_gate.py
python tools/perf_smoke.py --quick
python tools/hotpath_smoke.py --quick
```

此外，当前活动重构计划要求 27 个 Web owner 的语义 digest exact 不变，并要求相同 workload 的
端到端 wall/backtest wall 和 working set/USS 不劣于精简基线；完整重构收口后才执行 full test、
full quality gate 和 release audit。

修改策略模板、公共 API、authoring capability 或 compiler 时，必须再执行完整
`python tools/llm_authoring_gate.py`；修改热路径、Panel、状态机或批量调度时，最终 candidate 还必须执行
`python tools/full_quality_gate.py --profile full --gate-set all --include-web-build --include-topn-slice`。

## 设计原则

1. 只并行纯计算，不并行有资金状态的交易循环。
2. 只共享只读 Panel，不共享可变策略或组合状态。
3. 只维护一个 Supervisor、一个 StrategyPlan 和一个执行状态机。
4. 先验证 exact result digest，再判断性能收益。
5. 并行没有收益时选择顺序执行，不为“使用更多核心”保留低效路径。
