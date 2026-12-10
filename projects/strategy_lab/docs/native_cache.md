# 原生纯节点复用与批量性能测量

原生执行继续使用公共 `run/resume/replay` 和主框架账户引擎。每个候选重建策略、
descriptor 和账户上下文；跨候选缓存只持有只读纯计算输出，不保留策略、风险或账户状态。

## 作者合同

任意 `compute_features` Python hook 缺少完整依赖合同，仍按候选计算。
需要复用时，使用主框架已有的 `SharedFeatureGraph`、`SharedFeatureNodeSpec` 和
`SharedArrayBatchKernel`，在策略实例的 `FEATURE_GRAPH` 提供图。
原生函数、装配选择、信号和账户政策保持各自职责，无需翻译任意 Python。
完整自包含示例为
[同候选缓存工作负载](../../../research/strategy_lab/workloads/native_1000_star_chinext_3x3_cached/module.py)。

节点声明实际输入、输出、参数、计算作用域、预热、观察时点、来源闭包和数值语义。
只有 pure、deterministic 且拥有完整来源和输入身份的节点可以缓存。
缓存绑定实际 descriptor，先验证 owner/source/contract/plan 身份，再按明确的同源码范围
共享子计算。缓存键保留节点依赖、实际输入内容、行空间及资格/股票池掩码、日期窗口、
参数、上游键、实现版本、样本/分组/排名和输出数值语义。只去掉已验证的整策略身份，
不把编译模板命中当作行情特征命中。

普通 `ExecutionCache` 的不可变快照准入继续生效。原生源码范围缓存额外支持通过有效
manifest 检查的 schema 3 普通 Parquet：每次节点请求核对实际输入内容，不将其标记为
不可变快照。指纹备忘只对封存存储使用弱引用；只读视图的底层可写时重新计算内容摘要。
数据、旁表、源码、配置或运行时变化仍使批次拒绝恢复；缓存不绕过运行前后检查。

横截面变换复用已有的编译节点执行器。排名仍消费完整且明确的同日样本；输入特征、参数、
样本掩码、分组、方向或并列口径改变进入依赖身份。信号、排序决策、账户风控不作为共享
纯特征；账户结果从不因信号相似而复用。默认关闭的近似筛选与计算缓存独立。

时序函数使用已按股票/日期建立的行空间和公共数组算子，避免各指标重复排序与分组。
`stock_rolling(..., mode="std", ddof=0)` 显式表达总体标准差；默认 `ddof=1` 保持原公共 API
行为。自定义自由度使用既有 Pandas 精确 rolling，保留 NaN、并列和浮点累积语义。

## 预算与诊断

`--raw-cache-mb` 单独指定行情与来源注释的总保留预算，省略时保持原默认。
`--feature-cache-mb` 限制派生纯节点结果。显式指定的两个缓存之和最多占 worker
预算的四分之三，特征预算不得超过 worker 预算的一半。运行器继续检查宿主可用内存、
进程私有内存、整批 RSS、超时和 worker 回收；预算不足保留检查点。
Windows 私有内存使用 `memory_info().private` 的提交字节，包含换出的私有页；其他系统优先
使用 USS。避免在调度循环反复扫描整个 Windows 工作集，不用较小的 RSS 代替私有提交预算。

来源注释的深层对象内存计入行情预算。注释不能保留时计算仍然正确，
`annotation_admission_rejections` 说明重新计算原因。同一行空间更换行业映射时替换一个
已计费的版本，不重复计费，不把注释写回原行情。

原生 feature_group 使用版本化的同来源/全部有效参数调度提示，不在读取候选时重新编译。
它允许不同装配落入同组，只控制任务局部性；实际计算复用仍由 descriptor 和完整依赖键决定。
分组不改变候选身份、生成顺序、账户状态或执行数量，不授予账户或特征结果复用资格。

`node_cache.lifecycle_totals` 是 worker 生命周期快照，不能逐候选相加。
`node_cache.task_delta`、`market_inputs_task_delta` 是本候选增量，`worker_instance_id`
区分回收前后实例。`report.cache_task_delta_totals` 汇总增量，`diagnostic_totals` 保存
节点数/并行任务数，`timing_totals_sec` 只汇总阶段秒数。输入指纹的命中、哈希字节和时间，
注释映射/大小统计/封存时间分开记录。阶段时间可能相互包含，不能相加冒充 wall；
RSS 是含共享页重复计费的进程树上界。

## 批次计时和行情复用

`run`、`resume` 和 `replay` 可通过 `--market-cache-dir` 使用单独目录保存经校验的只读行情视图。
首次请求按原路径构建。后续批次在完整文件状态、来源内容和请求形状一致时打开已构建的视图。
不指定目录时使用本次运行目录中的 `market_inputs`。已有 worker 预算、磁盘视图上限和租约适用于两种目录。

`progress.json` 和 `measurement.json` 中的 `batch_timings_sec` 记录本次调用的目录和账本准备、运行时冻结、
进程启动到就绪、首任务派发等待、派发和提交。首次及常驻特征计时分别累计。视图构建、打开、锁等待和租约命中
见任务的 `market_inputs_task_delta`。阶段可重叠，整批吞吐按 `measurement.wall_sec` 计算。

已就绪 worker 按实际可领取数分组登记任务。同一装配内，热 worker 优先接收与显式图参数引用或同名绑定值匹配的
近期待办。调度提示没有修改候选身份，也不充当计算缓存键。当前可调度组耗尽时按原特征组及顺序取下一条。
候选执行结果按已就绪批次提交，SQLite 同步与逐次尝试记录遵循原账本协议。进度在事务提交后更新。

## 前缀因果性检查

每个候选独立比较两个完整交易日前缀。常驻 worker 可以复用同一封存行情行空间的只读
位置列表和 PanelIndex。原始行情与注释优先占用 `--raw-cache-mb`，索引只使用当前映射租约
剩余的预算。行空间变化、租约增删或注释替换时释放索引。临时映射、不可封存数据或预算不足
时重新建立索引。逐候选切片、特征、截面、信号与比较继续使用当前输入。

`panel_prefix_audit` 记录检查总时间。阶段另记行选择、索引建立、行情切片、descriptor、
重算和逐列比较。特征、截面和信号是重算的子阶段。report 在 `cache_task_delta_totals.prefix_indexes`
汇总索引的逐任务命中、未命中和预算拒绝。账本也保留每任务结束时的索引保留字节。

2026-11-18 同一真实行情的 12 个历史冻结候选以 1 个常驻 worker 对照。基线和索引版均完成
两个截点的逐候选检查。较短前缀纯节点缓存试验使用同一 192 MiB 节点预算，虽有节点命中，
热任务累计检查时间和整批墙钟时间未获得稳定收益。因此发布路径复用索引，前缀纯节点逐候选重算。
证据、测量命令及阶段对照见 [验证与证据](validation.md#前缀索引优化)。

## 固定 1000 候选实机复现

使用已有真实行情 profile，固定日期、股票池、费用、交易时点和组合参数。
本轮范围是 2024-01-01 至 2026-11-01、创业板和科创板、3×3 槽位。

```powershell
python -m strategy_lab generate-module --source research/strategy_lab/workloads/native_1000_star_chinext_3x3_cached/module.py --count 1000 --seed 42 --output <新的冻结候选目录>
python -m strategy_lab audit-module --batch <新的冻结候选目录>
python -m strategy_lab run --batch <新的冻结候选目录> --profile <固定真实行情profile.json> --output <新的账户目录> --workers 6 --worker-memory-mb 1024 --memory-budget-mb 8192 --raw-cache-mb 384 --feature-cache-mb 192 --export-observations
python -m strategy_lab resume --batch <同一冻结候选目录> --profile <同一profile.json> --output <同一账户目录> --workers 6 --worker-memory-mb 1024 --memory-budget-mb 8192 --raw-cache-mb 384 --feature-cache-mb 192 --export-observations --retry-failed
python -m strategy_lab report --run <同一账户目录> --csv <新的summary.csv>
```

宿主内存决定实际准入并发数，6 是上限。旧冻结源码、候选和运行目录原样保留。
源码/运行时变化后生成新批次，在独立目录执行；对应关系用冻结 selection、全部有效参数
及原顺序核对，不重写旧 manifest 或 SQLite。

固定工作负载比较逐条核对 1000 个 selection/参数及真实账户输出；独立 Pandas 原实现
oracle 还比较完整金融 digest，覆盖四个支持的账户引擎和风控。记录生成/审计、编译、
特征、截面、信号、身份、账户、导出、wall/RSS/磁盘，以及实际并发、冷启动和回收。
缩小股票池或合成 fixture 不代表本轮真实行情性能；`--quick` 只验证测量链。
筛选减少任务数的收益另列，不称为固定同候选的加速；没有百万真实账户或其他设备性能承诺。

[独立金融对照入口](../examples/native_cache_comparison.py) 可针对保存的旧实现目录及新实现
分别执行同一冻结 selection/参数，输出每条完整金融 digest。实现目录必须包含其正常运行
所需的配置与本地旁表；不能用当前 checkout 覆盖旧源码来冒充改动前基线。

```powershell
python projects/strategy_lab/examples/native_cache_comparison.py --implementation-root <保存的旧实现根目录> --source <原冻结module_source.py> --catalog <原candidates.sqlite> --profile <同一真实行情profile.json> --output <旧实现对照目录>
python projects/strategy_lab/examples/native_cache_comparison.py --implementation-root . --source research/strategy_lab/workloads/native_1000_star_chinext_3x3_cached/module.py --catalog <原candidates.sqlite> --profile <同一真实行情profile.json> --feature-cache-mb 192 --raw-cache-mb 384 --output <新实现对照目录>
```

默认选定 16 个确定性序号；`--indices ""` 执行全部。对照程序的 wall 包含金融投影和 SQLite
写入，仅作为金融正确性与串行诊断；整批吞吐继续使用公共 CLI 测量。

## 本机实测证据（2026-11-17）

实际改动前源码（含原工作区未提交实现）保存在
`output/strategy_lab/native_perf_optimization_20261117/baseline_source/`，配置和依赖身份核对后
独立运行。原候选库保持原字节，新库与原库的 1000 个 selection、全部有效参数和顺序逐条一致。

固定同候选和原 profile 的成功整批各执行一次，关闭近似筛选：

- 原实现：735.57 秒，采样进程树峰值 RSS 3,936,018,432 字节，实际 6 个 worker。
- 优化实现：238.76 秒，峰值 RSS 2,768,781,312 字节，实际 4 个 worker。
- 两次均指定最多 6 worker、每 worker 1024 MiB、整批 8192 MiB；准入保持启用。
  观测 wall 比为 3.08。实际并发不同，RSS 降幅 29.7% 包含并发数影响；
  这是单次宿主实测，不是固定活跃并发、重复统计或 CI canonical 性能证明。
- 两次均为 925 条金融结果、75 条无信号，失败/待办/运行中均为 0。
  925 条已知净值路径、指标和持久化日净收益逐条 exact；75 条空结果保持空，未补零。
- 16 条真实行情独立原实现对照（14 条金融结果、2 条无信号）的完整金融 digest 一致。
  legacy 没有 materialized fills 的 1000 条事件证据保持未知；不把相等的空指纹说成成交验证。

阶段秒数为 worker 累计且可能相互包含：特征 2544.38 → 71.34，截面 513.22 → 14.60，
行情封存/注释 359.06 → 1.18。原生纯节点 8715 次命中、48 次计算，4 个 worker 各保留
12 个节点，无淘汰；行情和注释各 996 次命中、4 次冷构建，注释预算拒绝为 0。
输入身份仍实际哈希约 145.55 GB，累计耗时 74.67 秒，没有以跳过输入检查换取性能。

完整原始记录、实际数据块校验和未知证据计数见
`output/strategy_lab/native_perf_optimization_20261117/comparison_evidence.json`；
原始成功调用测量保存为两个账户目录的 `measurement_full_run.json`，避免后续空恢复覆盖。
此前内存压力下的中断/blocked_memory 目录保留，但不计入这组成功的整批 wall 对照。
