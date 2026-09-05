# V1 统一 LLM-Native 回测运行时破坏性重构方案

**状态**: `DONE`

**日期**: 2026-09-05

**范围**: V1 CLI、Web 策略回测、Panel 数据面、策略 authoring/runtime、组合执行、批量调度、缓存和验收门禁。

本文记录本轮大范围破坏性改造的实施与收口证据；当前实现事实仍以
[`CURRENT_ARCHITECTURE.md`](./CURRENT_ARCHITECTURE.md) 为准；当前已批准的 V1 总计划仍以
[`V1_MARK_TO_MARKET_EXECUTION_REFACTOR_PLAN_2026-09-01.md`](./V1_MARK_TO_MARKET_EXECUTION_REFACTOR_PLAN_2026-09-01.md) 为准。
本轮按本文的阶段、精简验收和最终全量门禁推进；旧实现只保留在独立 baseline worktree 中作为一次性
oracle，不进入 candidate runtime。

## 1. 决策摘要

目标不是继续优化 `Pandas + loky + DataFrame 分区`，而是建立一条唯一的生产执行路径：

```text
Parquet / PIT snapshot
-> immutable PanelSnapshot
-> Capability-complete StrategyPlan
-> compiled feature/signal kernels
-> DecisionStream
-> canonical portfolio state machine
-> compact result arrays
-> reporting/artifact projection
```

并行的主单位按 workload 选择，但同一次运行只允许一个主并行轴：

```text
多策略/多参数:  主进程 Supervisor -> 多个独立 strategy worker
单策略大 Panel: 单个 worker -> native kernel 在 stock/date 上并行
组合资金状态:   按交易日确定性顺序执行
```

本方案明确采用以下决定：

1. 生产运行时不保留旧路径、兼容 adapter、双轨开关或新路径失败后的旧路径 fallback。
2. LLM 不直接面对 mmap、进程、内存布局或 scheduler；它使用能力目录、高层 Strategy SDK 和 typed custom kernel。
3. 所有当前有效的 LLM 策略能力必须在新 SDK 中可表达、可编译、可回测；缺失任何一个能力都阻止切换。
4. 旧实现只允许在 S0 的独立 clean worktree 中生成一次不可变基线，用于验收比较，不进入 candidate runtime。
5. 现有策略的金融结果必须 exact digest 不漂移；性能必须在预先固定的 paired A/B 协议下不下降。
6. 所有阶段精简验收通过后，才执行最终 clean candidate 的全量门禁和全量验收。

## 2. 不可协商的约束

### 2.1 不采用运行时兼容方案

“破坏性重构”定义为：旧生产实现从 candidate runtime 中删除，新 runtime 只有一个 owner 和一条调用链。

允许保留的只有：

- S0 在独立 clean worktree 中运行旧实现并保存基线；
- 不可变的 golden digest、输入 identity 和 A/B 报告；
- 验证工具中的比较器和失败定位逻辑。

以下内容禁止进入新运行时：

- `try new -> old` fallback；
- 旧策略 hook 的 adapter；
- 同一能力的两份实现由配置选择；
- 旧 engine 作为异常恢复路径；
- 为保留旧结果而在新路径后重新执行旧路径；
- `compatibility_mode`、`legacy_runtime` 等长期开关。

如果当前有效策略无法由新 SDK 表达，必须扩展新 SDK 或 kernel；不能保留旧执行器凑合通过。

### 2.2 LLM 策略生产能力不得降低

这里的“能力”不是保留当前 Python 内部实现，而是保留并扩大当前生产策略合同能够表达的语义集合。

必须完整覆盖当前 capability registry 和 agent-facing 文档中的：

- `rule`、`factor`、`panel` 三种 authoring profile；
- `feature_scope=stock` 和 `feature_scope=cross_section`；
- 股票内 rolling、shift、pct_change、窗口统计和任意组合条件；
- 额外价格/成交字段和声明式输入；
- market feature、breadth、rank、aggregate、passthrough 和 cross-section transforms；
- index timing、board timing、board membership；
- TopN、排序优先级、分组约束、交易约束和风险策略声明；
- capability registry 标记为 `available` 的 PIT/reference、成本、执行和 fixed-rebalance 能力；
- 类型化参数、策略 metadata、研究字段、六个既有 canonical Codex 命令和新的 `compile` 计划解释入口。

文件长度、指标数、条件数、函数数和策略复杂度不是新 SDK 的能力上限。新 compiler 可以要求类型、scope、
因果性和资源声明，但不得借性能改造重新引入 authoring 复杂度棘轮。

### 2.3 结果不漂移

在相同的 Panel/PIT identity、股票池、日期窗口、配置、engine、执行策略和策略源码 identity 下，
以下字段必须保持 exact digest 一致：

- panel key、行序、OHLCV 和可用性 mask；
- feature columns、market columns、rank/aggregate/transform columns；
- raw buy/sell intent、selection、TopN 和候选顺序；
- order intent、orders、fills、rejections、风险事件和成交数量；
- positions、cash、daily state、equity curve、交易段和 metrics；
- 用户可见 diagnostics、失败状态和统计计数。

路径、run id、时间戳、进程 id、临时文件名等运行 metadata 不进入金融 digest，但必须单独校验 schema 和
identity。浮点数组不使用事后容差掩盖计算顺序变化；如果新 kernel 产生不同的二进制金融结果，视为漂移，
先修复确定性/计算顺序再继续。

### 2.4 性能不下降

性能验收必须使用同一台独占机器、同一 Python 和依赖版本、同一 Panel/PIT snapshot、同一配置和同一策略集合。
不能通过缩小股票池、缩短窗口、关闭真实能力、降低 artifact 范围或更新 baseline 来达标。

主硬线为：

```text
candidate wall-clock median <= baseline wall-clock median
candidate physical-memory working-set median <= baseline physical-memory working-set median
```

报告仍保留 process-tree peak RSS，便于和现有基线连续比较；但使用 mmap/共享只读 Snapshot 后，
同一物理页可能在多个进程的 RSS 中重复计数，因此正式资源判定必须同时记录并优先使用
private working set + unique shared Snapshot working set。操作系统无法可靠区分 private/shared memory 时，
该样本为 `INCONCLUSIVE`，不能把 RSS 误差当作通过或回退。

正式比较采用至少 15 个 paired samples，交替执行 baseline/candidate 顺序，包含预热，保留全部样本，不能事后
删除慢样本。测量不确定性使候选的 95% 上界超过 baseline 时，结果为 `INCONCLUSIVE`，不是通过；需要增加
测量质量或修复性能，不能扩大容差。任一 OOM、worker 泄漏、timeout、结果缺失或单次超过 baseline 的 10% 都失败。

现有 `perf_smoke.py` 和 `hotpath_smoke.py` 的 quick 命令只证明测量链可运行，不能替代本文的正式无回退协议。

## 3. 目标架构

### 3.1 Immutable PanelSnapshot

Parquet 是分发和归档格式，回测运行使用一次构建、版本化和只读映射的 `PanelSnapshot`。

Snapshot 至少包含：

- stock-major 的原始列数组；
- `stock_id`、`date_id`、`stock_offsets`、`date_offsets`、`rows_by_date`；
- 可用性、交易约束和 PIT 解析后的 mask；
- schema、dataset identity、PIT identity、source config hash 和 content hash；
- 按 stock/date 的稳定行序和 next-row 映射。

Snapshot 通过 Arrow IPC 或 `numpy.memmap` 只读映射。worker 之间只传 snapshot identity、计划 identity 和行/日期范围，
不传 Pandas DataFrame。对于 cross-section kernel，可建立受控的 date-major permutation 或按需的 date-block scratch，
但不得复制整份可变 DataFrame。

第一阶段保持当前金融计算所需的 dtype 和精度，不以 float32 压缩作为性能前提。任何 dtype 改变都必须先通过 exact
digest 验收。

### 3.2 Capability-complete Strategy SDK

策略源码面向一个稳定的高层 SDK，内部生成 `StrategyPlan`。LLM 不需要知道物理存储和调度实现。

`StrategyPlan` 包含：

```text
data_requirements
feature_graph
market_graph
signal_graph
selection_policy
timing_policy
risk_policy
portfolio_policy
execution_policy
parameters
source/contract identity
```

每个 capability 的机器可读描述必须包括：

```text
id, phase, inputs, outputs, dtype, scope, lookback,
causal rule, PIT requirement, execution backend,
resource estimate, restrictions, example, tests
```

推荐的作者抽象为：

```text
StrategyDefinition
-> require fields/capabilities
-> define stock features
-> define cross-section/market features
-> define raw signal intent
-> declare selection/timing/risk/portfolio policy
-> compile to StrategyPlan
```

所有标准公式通过 typed expression builder 表达；非标准公式通过 `StockKernel`、`CrossSectionKernel` 或
`SignalKernel` 扩展。custom kernel 接收只读 typed arrays、RowSpace 和已声明输入，允许任意数量的数值运算、条件和
中间变量，但不能维护未声明的模块级可变状态，也不能自行实现现金、持仓、撮合或 NAV。

### 3.3 Compiler 和 ExecutionPlan

compiler 是 authoring/runtime 的唯一连接点，负责：

1. 解析 capability 和字段声明；
2. 生成并校验 feature dependency graph；
3. 检查 stock/cross-section scope、lookback、warmup 和 prefix causality；
4. 检查 PIT availability、输入行序、dtype、长度、列所有权和保留列；
5. 生成确定性的 `ExecutionPlan` 和 plan hash；
6. 选择 stock kernel、date kernel、signal kernel 和 execution policy；
7. 输出 `compile --explain`，说明每个阶段、输入、输出、并行边界和资源估计。

compiler 不提供旧 API fallback。失败信息必须能让 LLM 修复策略，例如：

```text
cross_section.rank requires scope=cross_section
field amount is declared but unavailable in snapshot
custom kernel reads undeclared state: previous_weights
execution policy cannot consume high/low as a fill price
```

### 3.4 Kernel Runtime

热路径不再创建逐股 DataFrame，也不在 worker 中重新 seal Pandas Panel。

- stock-local feature 通过显式 `StockFeatureKernel` 在完整股票边界上使用 Numba `prange` 或 native backend；
- 没有显式纯 kernel 的普通作者 hook 仍按同一个 StrategyPlan 顺序执行，不因调度配置而改变语义；
- cross-section feature 按交易日 block 执行；
- rank、aggregate、zscore、neutralize 等使用固定输入顺序和稳定 tie-break；
- feature lifetime 按 plan 的 memory plan 回收；
- signal 输出为位置对齐的 typed bool/numeric arrays；
- 报告 DataFrame 只在结果投影阶段创建。

单策略运行不启动多个 Python Panel worker。多策略运行时，每个 scenario worker 的 kernel thread 数由 Supervisor
统一限制，禁止隐式嵌套并行。

### 3.5 Canonical Portfolio State Machine

将当前多个执行实现收敛为一个状态机和显式 policy 组合：

```text
DecisionStream
-> OrderIntent
-> constraint/risk phase
-> FillEvent / RejectEvent
-> Position/Cash state
-> DailySnapshot
-> EquityCurve
```

`legacy`、`slot`、`slot_broker`、`broker` 和 `fixed_rebalance` 的业务差异作为一等 policy 和 mode 保留，
不是兼容 adapter，也不再维护重复的资金、成本、风险和净值循环。

跨交易日的现金、持仓、T+1、成交优先级和风险状态仍按确定性日期顺序执行。可并行的只是同一日期内经过证明
互不影响的纯计算；任何资金竞争和顺序敏感事件继续由一个状态机提交。

### 3.6 主进程 Supervisor

多策略和多参数批量运行由主进程直接管理实际 worker：

```text
Supervisor
-> spawn bounded workers
-> worker maps PanelSnapshot
-> as_completed
-> persist result/checkpoint
-> timeout/interrupt kills process tree
```

不使用 `joblib worker -> Popen actual backtest` 的双层 supervisor。主进程持有每个 worker 的句柄、heartbeat、
timeout 和资源 accounting，策略完成后立即写入 summary 和 checkpoint。

调度器以估算的 CPU、private RSS、shared snapshot working set 和任务权重做 admission control。`outer_workers` 和
`kernel_threads` 是两个显式字段，但由一个总资源预算约束。

### 3.7 Snapshot、Feature 和 Signal Cache

缓存 key 必须包含完整语义 identity：

```text
PanelSnapshot = dataset + PIT + schema + source config + universe + date window
FeatureCache = PanelSnapshot + StrategyPlan/source hash + feature parameters
SignalCache = FeatureCache + SignalPlan + signal parameters
RunResult = Signal/Decision identity + engine/execution/risk config
```

参数只改变 TopN、阈值或仓位时，复用 feature arrays，只重跑 signal、selection 和 portfolio。缓存按列组/日期块
分片并原子发布，不能用路径、创建时间或未声明的全局状态做 identity。

### 3.8 Web 和运维边界

Web API 只提交带 identity 的 run request 和读取结构化结果，不在 Flask 请求线程内执行策略。策略 worker 使用
同一 Supervisor、同一 resource budget 和同一结果协议。

不可信上传策略的文件、网络和凭据隔离属于部署级硬边界；新 scheduler 不扩大当前 Web 进程权限，也不把策略代码
加载到 API 进程中。

## 4. LLM 能力闭包

### 4.1 能力目录是唯一 agent-facing 事实源

维护者必须从当前 `strategies/authoring/**`、`strategies/templates/**`、`strategies/API.md` 和 capability registry
生成 before/after capability manifest。manifest 逐项绑定：

- capability id；
- authoring API；
- compiler node/kernel；
- runtime owner；
- fixture 和专项测试；
- 性能类别；
- 可组合的前置能力；
- 不适用条件和明确失败原因。

新 runtime 切换前必须满足：

```text
every current available capability has one new owner
every current active strategy compiles without fallback
every canonical Codex command reaches the new compiler/runtime
every capability example passes the new authoring gate
```

当前 registry 中标记为 unavailable 的高级合同继续按现有 fail-closed 语义处理，不能在文档中伪装成已接通；如果本次
重构决定接通，必须新增完整 runtime、PIT、结果和性能测试后才改变状态。

### 4.2 给 LLM 的反馈必须高层且可修复

保留并升级以下能力：

- `capabilities --runtime v1 --available-only`；
- `capabilities --id <id> --json`；
- `fields --configured`；
- `scaffold --profile rule|factor|panel`；
- `compile --explain`；
- `check`、`validate`、`backtest` 的结构化阶段产物。

LLM 看到的是 capability、字段、生命周期、因果边界和失败修复建议，不需要直接调用 scheduler、共享内存或
engine private helper。新 API 不能要求作者为获取性能而手写进程、分区、数组回填或输出清理。

### 4.3 不以兼容为名收窄表达能力

以下做法禁止：

- 只保留几个常见指标并拒绝复杂但合法的公式；
- 以 kernel 编译困难为理由删除 cross-section、timing、risk 或 portfolio capability；
- 用文件长度、圈复杂度、条件数、指标数限制 LLM 策略；
- 把无法进入 fast kernel 的当前有效策略改成“无法生产”；
- 让策略作者直接维护 state machine 或底层内存布局来绕过 SDK 缺口。

如果某类当前有效策略无法编译，必须扩展 typed expression 或 custom kernel API；扩展完成前不能删除旧基线并宣布
重构完成。

## 5. 明确删除和合并清单

完成迁移和最终验收后，删除或合并以下重复面：

- `backtest/engine_batch.py` 中 Pandas 分区、pickle task 和结果 concatenate 热路径；
- `core.parallel.parallel_apply` 在回测热路径中的使用，以及外层 joblib supervisor；
- `tools/multi_strategy_backtest.py` 中由 joblib worker 再创建实际 Popen 的双层调度；
- 重复的 Panel/RowSpace/ColumnStore/FeaturePlan owner，最终只保留一个 data/kernel owner；
- 重复的 legacy/slot/broker/净值资金循环，最终只保留 canonical state machine 和 policy；
- 旧策略 hook、隐式 helper、逐股 DataFrame adapter、旧 signal/finalization 路径和兼容别名；
- 未被实际解析的 `NUM_WORKERS`、`ENABLE_MULTICORE`、`CHUNK_SIZE` 等旧配置文档/入口；
- 不再使用的旧 benchmark、迁移脚本和无 owner 的私有导入。

删除前必须由静态路径审计确认：当前 production entrypoint、Web entrypoint、Codex canonical commands 和 full gate
都不再引用这些路径。golden digest 和正式 A/B 报告不随代码删除。

## 6. 实施阶段

### S0: 冻结基线和能力清单

工作内容：

- 使用一个 clean baseline worktree，记录 commit、Python、依赖、CPU、内存、Panel/PIT identity 和配置 hash；
- 从 `config/module_inventory.json` 枚举全部 active loadable strategy owners；当前数量以 inventory 为准，不能手工缩小；
- 对每个适用的 curve、assess、single、fixed-rebalance、engine、artifact policy 组合生成 result digest；
- 记录 keys、OHLCV、features、market columns、signals、selection、orders、fills、positions、NAV 和 metrics；
- 执行至少 15 对 baseline 性能样本，保存 wall、CPU、private RSS、process-tree RSS、worker 数和 queue wait；
- 生成 before capability manifest 和 LLM authoring baseline。

退出条件：基线 clean、两次重复运行 digest exact 一致、能力清单完整、性能报告可重复；不得在 candidate worktree
中重新生成或修改 baseline。

### S1: 新的 Strategy SDK、CapabilityManifest 和 compiler

工作内容：

- 确定 public authoring API、typed expression、custom kernel、参数和 capability schema；
- 将现有 capability registry 接入 compiler，建立 `compile --explain`；
- 将当前模板、showcase、scaffold、static check 和 canonical Codex 命令改为新 SDK；
- 新增 capability closure tests、scope/PIT/causality tests、`compile --explain` 和结构化 compile artifact。

精简验收：`llm_authoring_gate` 覆盖全部 profile、六个既有 canonical 命令、`compile` 计划解释和至少一个 custom kernel；任何当前
available capability 缺 owner 或出现旧 API fallback 都失败。

### S2: PanelSnapshot、RowSpace 和 kernel data plane

工作内容：

- 构建 immutable Snapshot builder、manifest、mmap/Arrow reader 和 identity；
- 合并 PanelIndex、RowSpace、ColumnStore、FeaturePlan 的重复 owner；
- 实现 stock kernel、date kernel、stable rank/aggregate/transform 和 memory plan；
- 先以当前 dtype/精度实现，不做未经 digest 证明的压缩；
- 增加 snapshot corruption、PIT、输入顺序和跨 worker 只读共享测试。

精简验收：同一 snapshot 上，新旧基线的 feature/market/signal digest exact；单策略 hot path 的 wall/RSS 不下降。

### S3: 全部当前策略迁移到新 SDK

工作内容：

- 逐个迁移 inventory 中所有 CLI、generated、custom、validated 和 Web owner；
- 迁移普通 rule/factor 公式、panel direct array、market features、timing、risk、fixed-rebalance 和参数；
- 每个策略只保留一个新源码 owner；Web 目录独立 owner 也必须通过同一 compiler/runtime；
- 删除旧 hook、旧 helper 和逐股 callback，不增加隐藏 adapter。

精简验收：全部 active owners compile/import/backtest 成功；每个策略的固定窗口金融 digest exact；LLM authoring gate
和策略独立性门禁通过。任一策略失败，停留在 S3，不进入删除阶段。

### S4: Canonical execution state machine

工作内容：

- 把 allocation、broker、cost、risk、cash、position、NAV 和 fixed-rebalance policy 接入同一 typed event engine；
- 保留现有 engine mode 的业务语义，不保留重复实现；
- 固定 open/close phase、T+1、部分成交、涨跌停、无量、风险订单优先级和窗口末估值规则；
- 把 orders/fills/daily state/positions/equity 的 DataFrame 投影移到热路径外。

精简验收：全部适用 engine/mode 的 digest exact；ledger/accounting invariants、offline smoke、PIT、risk、cost 和
fixed-rebalance 专项测试通过；性能 paired A/B 不下降。

### S5: Supervisor、缓存和 Web 接线

工作内容：

- 主进程直接管理 strategy workers；完成即写 summary/checkpoint；统一 timeout、Ctrl+C、heartbeat 和 process-tree cleanup；
- 连接 Snapshot/Feature/Signal cache；建立资源 admission control，禁止 nested oversubscription；
- Web task 只提交 run request，回测由同一 Supervisor 执行；
- 增加批量调度、混合 timeout、取消、恢复和并行结果顺序测试。

精简验收：多策略批量结果 digest exact；summary/checkpoint 增量可见；无孤儿 worker；批量 wall/RSS 不低于 baseline。

### S6: 删除旧实现和单路径切换

工作内容：

- 删除第 5 节清单中的旧路径、旧配置和无 owner 模块；
- 更新 module inventory、dependency graph、authoring gate、change-impact route 和文档索引；
- 静态审计禁止旧 import、fallback、双轨开关和隐式旧入口；
- 形成 candidate clean commit，禁止 dirty worktree 作为最终验收候选。

精简验收：生产入口只剩新路径；全部当前策略、Web owner、引擎和 capability closure 测试通过；结果和性能验收报告
绑定 candidate SHA。

### S7: 全量门禁和最终验收

只有 S0-S6 的精简验收全部通过后执行。任何阶段未通过，都不能以最终全量门禁替代阶段验收。

## 7. 精简验收协议

精简验收只回答三件事：能力有没有减少、结果有没有漂移、性能有没有下降。

### A. 能力闭包

- 对 before/after capability manifest 做逐项比较；
- 对全部 active strategy owners 做 compile/import/loader/config/backtest；
- 运行 `python tools/llm_authoring_gate.py`；
- 运行六个既有 canonical Codex 命令和 `compile` 计划解释入口的结构化 smoke；
- 检查新源码不依赖 scheduler/private storage API；
- 不允许通过减少策略、能力、模板 profile 或测试样本来修绿。

### B. 金融结果 exact digest

固定以下身份后执行 baseline/candidate 配对：

```text
candidate SHA
Panel/PIT identity
strategy source/contract hash
universe and sidecars
start/end/offset
engine/mode/execution/risk/cost config
ArtifactPolicy
```

比较器必须保留首个差异的 owner、字段、位置、日期、股票和两侧值。首个金融 digest 差异出现后立即停止，不继续
运行后续性能样本，不使用浮点容差或“最终净值看起来相同”替代定位。

### C. 性能和资源

正式报告至少包含：

- cold start wall；
- warm steady-state wall；
- backtest kernel wall；
- stage timings；
- process-tree peak RSS；
- parent/private/shared working set；
- worker 数、kernel thread 数、queue wait 和 merge/projection 时间；
- OOM、timeout、worker exit、重试和取消计数。

性能工具应新增一个专门的 `rewrite_acceptance` 报告协议；它不能复用当前仅用于 quick chain 的单次 smoke 结果。
建议入口为：

```powershell
python tools/rewrite_acceptance.py `
  --baseline <baseline-report.json> `
  --candidate <candidate-report.json> `
  --all-owners `
  --paired-runs 15
```

该工具必须拒绝 workload、identity、engine、owner 集合或测量协议不一致，并按本文的 `<= baseline` 硬线给出
`PASS`、`FAIL` 或 `INCONCLUSIVE`。

## 8. 最终全量门禁和验收

最终候选必须来自 clean worktree 和稳定 candidate SHA。至少执行：

```powershell
python tools/verify_changed.py
python tools/verify_changed.py --execute
python tools/llm_authoring_gate.py
python tests/test_offline_smoke.py
python tools/perf_smoke.py --quick
python tools/hotpath_smoke.py --quick
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python -m pytest -q
python tools/full_quality_gate.py --profile full --gate-set all --include-web-build --include-topn-slice `
  --json-out output/tools/full_quality_gate/rewrite-final.json
python tools/validate_full_gate_report.py `
  output/tools/full_quality_gate/rewrite-final.json `
  --expected-profile full --expected-gate-set all --require-web-build --require-topn-slice
python tools/audit_full_release.py
```

此外必须执行本文第 7 节的正式 `rewrite_acceptance`，以及所有适用的 Web owner health、digest、cache/current、
PIT、engine、ledger、risk、data-quality 和 frontend 回归。外部行情缺失时只能沿用现有
`deferred_external_data` 合同，不能把 deferred 写成通过；产品和本地适用门禁不得 deferred。

最终验收报告必须记录：

- baseline/candidate SHA 和 clean status；
- Python、依赖、OS、CPU、内存、线程环境；
- Panel/PIT/config/universe identity；
- capability closure 结果；
- 全部策略 owner 数和失败/跳过原因；
- 金融 digest compare 结果和首差异；
- paired performance wall/RSS 结果；
- full gate report、release audit 和所有证据路径。

任何一项缺失、失败、`INCONCLUSIVE` 或 identity 不一致，都不能把计划标记为 `DONE`。

## 9. 失败和停止规则

1. 当前有效 LLM 能力无法编译：停止，扩展 SDK/kernel，不引入 fallback。
2. 任一现有策略金融 digest 变化：停止在当前 owner，修复数据顺序、dtype、kernel 或 execution state machine。
3. 性能 wall 或 RSS 超过 baseline：停止最近一次优化，不能修改 baseline 或扩大 workload 豁免。
4. 发现重复 owner、旧 import、双轨开关或隐式兼容入口：停止 S6。
5. 结果相同但资源泄漏、checkpoint 丢失、timeout 不能清理进程树：验收失败。
6. 测量协议不完整或置信区间无法证明不回退：状态为 `INCONCLUSIVE`，不能提前通过。
7. full gate 失败：保留失败报告和首个失败步骤，不能删测试、缩小 owner 集合或把 additional 结果写成 required 通过。

## 10. 预计交付物

代码交付物：

- immutable PanelSnapshot builder/reader/manifest；
- CapabilityManifest、StrategyPlan、compiler 和 `compile --explain`；
- typed expression、stock/cross-section/signal custom kernel SDK；
- 单一 kernel runtime 和 deterministic memory plan；
- canonical DecisionStream/ExecutionState/ledger/NAV engine；
- 主进程 Supervisor、resource admission、timeout/checkpoint 和 cache；
- 全部当前策略和 Web owner 的新源码；
- rewrite digest/performance acceptance tool 和专项测试；
- 删除旧路径后的 module inventory、dependency graph 和静态防回潮规则。

文档交付物：

- 本方案的阶段进度和最终证据；
- `strategies/API.md`、`strategies/templates/FRAMEWORK_CAPABILITIES.md` 和 authoring gate 更新；
- `docs/handbook.md` 的新运行时事实；
- `docs/validation/pydantic.md` 的验证边界同步；
- `docs/architecture/CURRENT_ARCHITECTURE.md`、`DIAGRAMS.md` 和索引更新；
- `config/change-impact.json`、`tools/INDEX.md` 和 full-gate 路由更新。

## 11. 进度记录

本表是本文的唯一进度记录区。没有精简验收证据不得标记 `DONE`；阶段进行中必须保留首个失败或未完成原因。

| 阶段 | 状态 | 日期 | 代码/文档变更 | 精简验收 | 证据路径 |
| --- | --- | --- | --- | --- | --- |
| S0 基线和能力清单 | DONE | 2026-09-05 | 独立 baseline worktree 已冻结 Panel/PIT identity、环境和 15 样本基线；before/after capability manifest 已生成 | 20 个 registry capability、3 个 profile、stock/cross_section scope、标准 runtime 状态逐项 exact match | `.tmp/rewrite_baseline_20260905`、`output/tools/rewrite_acceptance/capability-before-after-final.json` |
| S1 Strategy SDK/compiler | DONE | 2026-09-05 | `StrategyPlan`、descriptor plan artifact、`compile --json`、single canonical plan 已接线；旧 single builder resolver 已删除 | `llm_authoring_gate`: 282 passed, 2 skipped；7 个 canonical Codex 命令完整保留，custom stock kernel 合同通过 | `output/tools/rewrite_acceptance/capability-before-after-final.json`、`tests/test_strategy_protocol.py` |
| S2 PanelSnapshot/kernel data plane | DONE | 2026-09-05 | immutable PanelSnapshot 已接入 panel path；stock-range zero-copy；显式纯 stock kernel 按完整单股执行；ExecutionCache identity/key | panel/parallel 回归、offline resource paired 和 75 owner fixture 回测通过 | `tests/test_panel_partitioning.py`、`tests/test_plan_cache.py`、`output/tools/rewrite_acceptance/compare-15-resource-final-paired.json` |
| S3 全部策略迁移 | DONE | 2026-09-05 | active inventory 的 75 个 owner 均完成 loader/plan/行为合同与固定 fixture 回测；允许直接修改策略源码适配 plan | owner-level baseline/candidate exact financial payload compare: PASS，0 个 digest mismatch；owner smoke: 75 owners, 0 failed | `config/module_inventory.json`、`output/tools/rewrite_acceptance/owners-compare-final.json`、`output/tools/rewrite_acceptance/owners-candidate-final.json` |
| S4 canonical execution state machine | DONE | 2026-09-05 | broker 与 fixed-rebalance 日循环已迁移到 `ExecutionStateMachine`，保留各 policy 的资金/成交语义 | broker/static/ledger 专项回归、全量 Python 回归和 75 owner exact digest 通过 | `backtest/execution_state_machine.py`、`tests/test_execution_state_machine.py`、`output/tools/rewrite_acceptance/owners-compare-final.json` |
| S5 Supervisor/cache/Web | DONE | 2026-09-05 | 主进程 Supervisor/增量 checkpoint 已落地；显式 `ExecutionCache` 接入 batch/session facade；Web owner 已收口 | cache 命中等价性、Supervisor timeout/checkpoint、Web 回归和正式 paired resource 通过 | `tools/multi_strategy_backtest.py`、`tests/test_multi_strategy_timeout.py`、`tests/test_plan_cache.py`、`output/tools/rewrite_acceptance/compare-15-resource-final-paired.json` |
| S6 删除旧路径和单路径切换 | DONE | 2026-09-05 | 旧 runtime owner、兼容入口和双轨路径已删除；module inventory、依赖图和静态防回潮规则已同步 | clean candidate；`653` modules、`1,831` edges、`0` cycles；无旧 import/fallback/双轨开关 | `config/module_inventory.json`、`output/tools/full_quality_gate/rewrite-final-clean.json` |
| S7 全量门禁和最终验收 | DONE | 2026-09-05 | 在最终 clean candidate 上执行 full/all gate、owner digest 和正式 paired resource protocol | full gate、75 owner exact digest、15 paired wall/RSS/working-set/USS 全部通过 | `output/tools/full_quality_gate/rewrite-final-clean.json`、`output/tools/rewrite_acceptance/owners-compare-final.json`、`output/tools/rewrite_acceptance/compare-15-resource-final-paired.json` |

### 11.1 2026-09-05 收口证据

本轮没有放宽门禁、增加兼容 adapter、缩小 owner 集合或修改 baseline。最终证据由同一 clean
candidate 生成；旧实现只存在于独立 baseline worktree，未进入 candidate runtime：

- **能力闭包**：`capability-before-after-final.json` 记录 20 个 registry capability、3 个 profile、
  `stock`/`cross_section` feature scope、标准 runtime availability、七个 Codex 命令、`StrategyPlan`
  和 `StockFeatureKernel`。before/after registry、profile defaults 和 runtime status exact match；
  owner capture 为 75 个 owner，`0 failed`、`0 empty digest`、`0 unstable digest`。
- **金融结果**：`owners-compare-final.json` 为 `PASS`，`owner_set_match=true`、`financial_exact=true`、
  `0` 个 financial digest mismatch；覆盖 75 个 active owner，其中 27 个 Web owner 也全部通过。
- **正式 paired 资源**：`compare-15-resource-final-paired.json` 为 `PASS`，严格交替执行 15 对样本。
  当前配对中 candidate 相对 baseline 的中位数为：wall `1.850858s <= 1.870854s`、backtest
  `1.253224s <= 1.283039s`、working set `167411712 <= 167575552`、USS
  `113229824 <= 113430528`；RSS 仍完整记录在两侧报告中。测量协议包含 warmup、process-tree
  资源采样和交替顺序，未使用容差掩盖回退。
- **全量门禁**：`rewrite-final-clean.json` 为 `profile=full`、`gate_set=all`、`status=completed`，
  起止 `dirty=false`、`identity_stable=true`；Python `2924 passed, 3 skipped, 9 deselected`，
  总覆盖率 `82.55%`，Mypy `29 + 15` 个文件通过，前端 `185 passed`，external evidence `9 passed`，
  TopN `rows=10`，维护性 `25 / 17068`，复杂度 `24 / excess 69 / max 22`。
- **结构与技术债**：module inventory 为 `324` 个 Python 文件、`285` 个 root tests、`39` 个 Web tests；
  dependency graph 为 `653` modules / `1831` edges / `0` cycles；oversize 和 hard complexity hotspot 均为 `0`。

维护者已授权清理工作树；源代码、测试和文档以 checkpoint commit 保留，baseline worktree 和结构化
验收报告保留在 `.tmp`/`output`。因此 S0-S7 均已完成，方案状态为 `DONE`。真实数据偏差、全市场
容量、生产发布演练、跨主机协调/沙箱和券商成交校准仍属于部署或外部验证边界，不被本方案的离线
fixture 与本地门禁结果宣称覆盖。

## 12. 决策记录

| 日期 | 决策 | 原因 |
| --- | --- | --- |
| 2026-09-05 | 不保留运行时兼容路径 | 避免维护两套语义和长期 fallback 分支 |
| 2026-09-05 | 以 capability-complete SDK 保持 LLM 能力 | IR 是内部执行目标，不把底层实现暴露给策略作者 |
| 2026-09-05 | 旧实现只作为一次性 baseline oracle | 需要证明结果不漂移，但不接受旧代码进入新 runtime |
| 2026-09-05 | 结果使用 exact digest | 不用浮点容差掩盖时间语义、排序或会计漂移 |
| 2026-09-05 | 性能使用 paired A/B 且硬线不超过 baseline | 防止 quick smoke 或宽松容差掩盖回退 |
| 2026-09-05 | 多策略用主进程 Supervisor，单策略用 kernel 并行 | 消除双层进程和 DataFrame pickle，同时保留状态顺序 |
