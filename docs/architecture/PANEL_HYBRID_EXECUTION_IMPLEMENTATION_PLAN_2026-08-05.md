# V1 Panel 混合执行框架实施计划

Status: ABANDONED
Document ID: V1-PHEIP-2026-08-05
Opened: 2026-08-05
Closed: 2026-08-05
Superseded-By: `docs/architecture/V1_PANEL_NATIVE_PERFORMANCE_BREAKING_REFACTOR_PLAN_2026-08-05.md`
Scope: V1 curve/assess panel 框架、真实性能证据和未来多区间调度
Authority: 已否决的历史方案，不得作为实施入口

本计划已废弃。逐股多进程不能从现有任意策略 hook 自动证明隔离性和纯度，Windows `spawn` 会放大
DataFrame 序列化与内存成本，标准库进程池也不能提供本文所要求的单任务超时后可靠终止 worker 语义。
同时，本文保留 `legacy/serial/shadow/process/auto` 多路径和旧作者合同，会形成长期兼容负担；这与后续确认的
破坏性单路径目标冲突。当前实现中的首要可见成本是 panel 的 split/concat/merge/copy 往返，而不是缺少
逐股多进程。

后续实施只能依据替代计划。下文保留用于记录被否决方案及其背景，其中所有 `READY`、阶段、配置和切换
描述均已失效。

本文定义 V1 panel 回测的框架级性能改造。当前运行事实仍以
`docs/architecture/CURRENT_ARCHITECTURE.md` 为准；只有本计划全部完成、验证通过并同步当前事实文档后，
才能把本文中的候选行为视为活动合同。

本计划的硬边界是：不修改任何具体策略源码，不要求 LLM 生成策略适配并行，不改变策略作者公共接口，
也不通过放宽现有性能门禁完成切换。

## 1. 目标与完成定义

本计划采纳以下四项方向：

1. 每轮仍只逻辑读取一次本次回测所需的完整 panel；
2. 框架可证明逐股独立的时序特征和信号阶段按股票块执行，并在大负载下受控使用多进程；
3. rank、breadth、advanced cross-section 和 TopN 始终在完整日横截面上统一处理；
4. 使用覆盖短、中、长和多区间的真实 A/B 协议证明性能、内存和结果一致性。

完成状态必须同时满足：

- `strategy_library/**`、`web/strategy_library/**` 中的策略源码无需为本计划修改；
- `build_panel_features(panel)`、`build_panel_signals(panel)` 和 `STRATEGY_META` 公共合同不变；
- 当前 `perf_smoke.py` 时间 20% 与 RSS 5% 门禁原样保留；
- 当前 `hotpath_smoke.py` canonical 协议和基线更新规则原样保留；
- legacy、新串行执行器和候选并行执行器逐阶段结果一致；
- 候选实现通过第 12 节真实 A/B，之后才允许默认切换到 `auto`；
- `docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md` 和相关验证文档已同步为落地事实。

如果候选多进程实现无法同时满足性能和 RSS 门禁，不得提高基线或放宽阈值。此时保留已经通过的串行
框架优化，并让默认模式继续选择串行。

## 2. 冻结范围

### 2.1 纳入范围

- `backtest/engine_batch.py` 的完整 panel 主链；
- 框架拥有的 `TemplateRuntime` 和 `_LegacyTemplateRuntime` 逐股适配实现；
- panel feature、market rank/aggregate、advanced cross-section、signal 和 TopN 之间的内部数据合同；
- 股票块计划、Windows `spawn` worker、CPU/内存预算和运行遥测；
- panel 结果从完整 DataFrame 到 TopN 的内部直通路径；
- 独立多区间工作负载的调度语义和并行预算；
- 聚焦测试、真实 A/B 工具、nightly/release 性能证据和文档。

### 2.2 明确排除

- 修改任何 builtin/generated/custom/validated/Web 策略的指标、条件、阈值、score 或 metadata；
- 要求 LLM 生成策略新增 worker、chunk、parallel-safe 或执行后端声明；
- 自动分析并改写策略公式为向量化实现；
- 根据策略函数名、`groupby` 文本或人工白名单猜测 direct full-panel 策略可逐股拆分；
- 修改 Parquet 分区布局、按年/月重建 panel 或增加新的行情存储格式；
- 并行化组合 allocator、T+1 状态机、成交账本或净值时序状态；
- 允许 rolling、持仓、缓存或净值状态跨越互不连续的回测区间；
- 降低现有时间、RSS、正确性、schema、OHLCV 或排序门禁；
- 为获得好看的 benchmark 修改被测策略源码或数据样本。

`strategies/templates/runtime.py` 属于框架运行时，不属于具体策略。本计划允许对其内部委托和私有适配器
做透明改造，但不修改 `iterative_template.py`、scaffold、策略公共 API 或任何 LLM 生成产物。

## 3. 当前实现基线

当前主链在 `backtest/engine_batch.py` 中：

1. 解析本轮 `requested_codes`、读取日期和所需列；
2. 以 `split_frames=False` 调用一次 `preload_panel_ohlcv_result()`；
3. 把完整 panel 依次传给 feature、market feature、cross-section 和 signal 阶段；
4. `build_panel_signal_batch_result()` 再拆出逐股 signal/price frames；
5. signal processor 随后重新拼接候选并执行稳定 TopN。

正常 Parquet 路径使用 PyArrow Dataset 的列和谓词过滤。它是一次逻辑读取，但会扫描多个 fragment 或
row group；PyArrow 可以在读取阶段使用内部线程。MySQL summary-table 路径可以按股票代码分批执行多个
SQL。两者都不得被策略 worker 再次访问。

标准 `TemplateRuntime` 当前在 feature 和 signal 阶段分别按 `stock_code` 循环。direct full-panel 策略则
由策略自行决定是否和如何分组。框架不能假定 direct hook 逐股独立。

当前存在以下主要成本：

- 标准 runtime 多次执行 group copy、逐股 merge 和最终 concat；
- market rank 计算后拆成逐股字典，attach 时再次 concat 和 merge；
- panel signal 已经完整存在，但 TopN 前先拆成逐股 frame，后续又拼回；
- pandas groupby/rolling/排序主体通常没有持续利用多核；
- 当前真实 benchmark 只比较少量最终摘要，不能证明阶段级结果一致或多核收益。

实施前必须先运行 `git status --short` 和相关 `git diff`。工作区允许存在用户改动，实施者不得覆盖或回退
与本计划重叠的未提交修改；需要在当前内容上增量实现。

## 4. 目标执行链

```text
解析 universe、日期和列
        |
        v
一次读取并规范化本轮完整 panel
        |
        v
框架逐股阶段 A：stock-block features
        |
        v  full-panel barrier
完整横截面阶段 B：rank / breadth / declared cross-section
        |
        v
框架逐股阶段 C：stock-block signals + guardrails
        |
        v  full-panel barrier
完整横截面阶段 D：候选过滤 / 稳定排序 / TopN
        |
        v
组合阶段 E：allocation / T+1 / trades / net value（串行）
```

阶段 B 和阶段 D 不能合并。标准策略可以使用阶段 B 注入的市场排名生成阶段 C 的买卖信号，因此 TopN
只能在信号完成后执行。

### 4.1 始终成立的不变量

- 输入 panel 的 `(stock_code, trade_date)` 唯一；
- rolling、shift、pct_change 前股票内部按 `trade_date` 排序；
- 任一股票不能跨两个 chunk；
- chunk 完成顺序不得影响最终行序；
- feature 输出保持全局键、行数、原始行序和 OHLCV；
- signal 输出保持现有完整 panel 或键保持投影合同；
- rank tie-break 继续使用稳定排序和 `stock_code`；
- worker 返回的 DataFrame attrs 不可信，父进程验证后才能重新设置 sorted/normalized marker；
- schema、键、行序、OHLCV、未来数据或信号归属错误仍使本轮回测无效；
- allocator、状态机和净值按交易日顺序执行，不进入本轮并行范围。

## 5. 策略零改动的执行资格

### 5.1 标准模板策略

`create_template_runtime()` 创建的框架 runtime 本身已经拥有逐股 feature source 和 signal hook。框架在
`create_strategy_class()` 时自动挂载一个私有、类型化的 stockwise adapter。该 adapter：

- 不是 `STRATEGY_META`；
- 不属于公共 `strategies.api`；
- 不要求策略文件声明或引用；
- 不参与策略业务 contract hash；
- 由 worker 重新加载策略后进行类型和版本校验；
- 同时覆盖当前 `TemplateRuntime` 和兼容 `_LegacyTemplateRuntime`。

公共 `build_panel_features(panel)` 和 `build_panel_signals(panel)` 仍各正常进入一次。runtime 内部通过一个
run-scoped `PanelComputeSession` 选择 legacy、串行 block 或进程 block kernel。

### 5.2 Direct Full-Panel 策略

没有框架 stockwise adapter 的策略必须继续在单区间内对完整 panel 串行调用原 hook。不得根据源码中出现
`groupby("stock_code")` 就自动拆分，因为 hook 还可能包含：

- 按 `trade_date` 的跨股票排名；
- 市场宽度或行业聚合；
- 全局模型拟合；
- 依赖完整 universe 的缺失值或阈值逻辑；
- 任意其他不可由框架证明独立的跨股票状态。

direct full-panel 策略仍可在第 8 节的多区间外层并行中使用多核，因为每个 worker 会完整执行一个独立区间。

### 5.3 不建立策略白名单

未来 LLM 生成的标准模板策略只要继续使用现有 runtime，就自动走相同框架能力。不得维护策略名到并行
模式的人工映射，也不得为了让某个策略通过并行资格而修改其源码。

## 6. 框架内部设计

建议新增 `backtest/panel_compute/` 包，至少包含：

- `contracts.py`：`PanelComputePolicy`、`PanelComputePlan`、`PanelChunk`、`PanelStageResult`、
  `PanelStageTelemetry`；
- `planner.py`：执行模式、worker 数、股票边界、负载和内存预算决策；
- `executor.py`：legacy/serial/process/shadow 路由、进程池生命周期和稳定汇总；
- `worker.py`：只使用标准库的 Windows spawn-safe 顶层 worker 入口；
- `context.py`：run-scoped `PanelComputeSession` 和 `ContextVar` scope；
- `digest.py`：计时范围外的 canonical DataFrame 摘要和逐阶段差分。

首版使用标准库 `concurrent.futures.ProcessPoolExecutor`，不因本计划增加 joblib、Ray、Dask 或 Modin 运行时
依赖。

### 6.1 确定性分块

panel 已按 `stock_code, trade_date` 稳定排序。planner 应直接从连续股票边界形成 chunk，不先构造数千个
DataFrame 字典。分块依据累计行数和估算字节数，而不是固定每块股票数：

```text
target_tasks = effective_workers * tasks_per_worker
target_rows  = total_rows / target_tasks
target_bytes = estimated_panel_bytes / target_tasks
```

边界只能落在股票之间。`tasks_per_worker`、最小行数和内存预算由真实 A/B 校准，不在实现前凭经验固化。

父进程保存 `chunk_id -> source slice`。future 可以乱序完成，但结果必须按 `chunk_id` 收集并拼接。传给策略
的 frame 不得包含框架隐藏行号；全局行位置只由父进程持有。

### 6.2 Worker 生命周期

一个单区间 session 的进程池在 feature 和 signal 阶段之间复用：

1. 父进程完成一次 panel 读取和规范化；
2. worker initializer 重新加载同一个策略 descriptor；
3. 校验策略源码 SHA-256、contract hash、adapter 类型和执行器版本；
4. 调用现有 runtime reset；
5. 每个任务只接收一个包含完整股票历史的 chunk；
6. worker 只执行私有串行 stockwise kernel，不读取数据库、不写策略产物；
7. 父进程进行局部结果汇总和全局不变量校验；
8. session 结束时关闭全部 worker，不把策略状态带入下一轮回测。

为避免过度订阅，创建 worker 前必须建立线程预算，并让每个子进程的 BLAS、OpenMP、NumExpr 和 Numba
内部线程额度为 1。PyArrow 读取发生在父进程、进程计算池启动前，读取线程数和计算 worker 数分别记录。

### 6.3 内存和在途任务

Windows spawn 会序列化 DataFrame chunk。executor 必须限制在途任务数量，不能一次提交全部 chunk。
planner 使用以下最小值确定 worker 上限：

- 本次 session 的 CPU token；
- 物理核心数减预留核心；
- 实际 chunk 数；
- 由 panel 估算字节、每 worker 放大系数和可用内存计算出的 worker 上限。

如果预计内存不满足预算，`auto` 在执行前选择串行。不得先造成内存压力再尝试降级。

## 7. 完整横截面与 TopN 改造

### 7.1 Market Rank/Aggregate

当前 `MarketRankStore.frames_by_stock` 会在完整 rank panel 已经生成后再次逐股拆分，attach 时又重新 concat。
候选实现改为 `MarketFeatureResult`：

- 保存与源 panel 键对齐的完整输出列；
- 计算时可以按 `trade_date` 排序；
- 保留父进程原始行位置；
- rank/aggregate 完成后将输出数组 scatter 回原始 panel 行序；
- 生产主链不再生成逐股 rank 字典；
- stable tie-break、NaN 和 count 语义保持不变。

advanced cross-section 继续在完整 panel 上执行。可以共享一次工作副本和阶段遥测，但不得把不同语义的
transform 合并成改变运算顺序的公式。

### 7.2 完整 Signal Panel 到 TopN

增加内部 `PanelBatchArtifacts`，至少携带：

- `signal_panel`；
- `price_panel`；
- raw-signal 统计；
- panel compute 和不变量诊断。

panel 路径将完整 signal panel 直接交给现有候选过滤和稳定 TopN 实现。TopN 完成后，只为最终涉及的股票
惰性构造后续真正需要的 price/signal frames。非 panel、文件或字典输入路径继续保留，不强制迁移。

该改造不得改变：

- 连续买入候选保留规则；
- sort_spec 校验；
- T+1、涨跌停、停牌、无量和 next-bar 过滤；
- TopN 稳定排序和交易日集合；
- signal/price frame 的 normalized marker 传播规则。

## 8. 多区间语义与并行预算

多区间第一版定义为“等价于 N 次当前单区间独立回测”，不是一条跨空档连续持仓曲线。

每个 window 独立拥有：

- `window_id`；
- `read_start/read_end`；
- `eval_start/eval_end`；
- warmup/offset 解析结果；
- strategy/runtime reset；
- market rank 和 TopN；
- allocator、交易状态和净值状态；
- 输出和阶段摘要。

传给单个策略 hook 的 panel 仍保持 `(stock_code, trade_date)` 二键唯一，不向策略暴露 `window_id`。

不相交、相邻、重叠和嵌套 window 都必须等价于分别独立运行。首版不跨 window 复用特征，因为额外历史
可能改变 expanding、EWM 或依赖 panel 边界的 direct 策略。只有后续另立计划证明 prefix-causal 后，才可
增加特征复用。

### 8.1 并行轴选择

全局 `ParallelBudget` 只允许一个主要进程并行轴：

- 单个大区间且为框架 stockwise runtime：使用区间内股票块并行；
- 多个独立区间：优先区间级并行，每个区间内部 worker 压为 1；
- direct full-panel 策略：单区间内部串行，多区间使用区间级并行；
- 禁止无预算的“区间进程数 × 股票 worker 数 × BLAS 线程数”嵌套。

重叠读取范围未来可以在内存预算内合并为 panel snapshot，但每个 window 必须得到独立 slice 和独立运行
状态。该 I/O 复用不是切换候选框架的前置条件。

## 9. 配置、失败语义和灰度

建议在 `[performance]` 增加：

```ini
panel_compute_mode = legacy
panel_compute_workers = 0
panel_compute_min_rows = 0
panel_compute_memory_limit_pct = 60
```

字段含义：

- `legacy`：当前生产路径，作为开发期基准和回滚入口；
- `serial`：新 block executor，但只使用一个 worker；
- `shadow`：串行结果为权威，同时运行候选并记录首个差异阶段；
- `process`：显式要求进程执行，不满足资格或初始化失败时明确报错；
- `auto`：按策略执行形状、负载、CPU 和内存预算在执行前选择 serial/process；
- `panel_compute_workers=0`：自动计算，不等于无限使用逻辑核；
- `panel_compute_min_rows=0`：在正式 A/B 前表示尚未冻结阈值，不能直接作为生产 auto 阈值；
- `panel_compute_memory_limit_pct`：整个回测进程树可使用的物理内存预算上限。

`panel.read_workers` 继续只控制行情读取，不能复用为计算 worker 配置。

### 9.1 Fail-Closed 规则

- 不具备 stockwise adapter、负载太小或预计内存不足：`auto` 在执行前选择串行并记录原因；
- worker 尚未执行任何策略代码前的进程初始化失败：`auto` 可以关闭池并选择串行；
- 任一 chunk 开始执行后发生 worker 异常、超时或进程退出：整轮失败，不静默重跑；
- 策略异常、schema、重复键、缺行、外来股票、行序或 OHLCV 错误：整轮失败，不得用 legacy 回退掩盖；
- contract hash 或源码 SHA 不一致：整轮 A/B 无效并失败；
- shadow 模式仅串行结果可作为输出，候选差异必须被记录为失败证据；
- 异常后不得留下部分结果、可信 marker、活动 worker 或发布为成功的 artifact。

## 10. 实施阶段与退出条件

每个阶段独立提交、独立验证并可单独回滚。不得把全部行为一次性切换后再定位差异。

### S0：遥测与 Legacy 金标准

代码动作：

- 扩展 `tools/profile_backtest.py`，记录报告 schema、框架模式、完整阶段耗时和输入身份；
- 采样进程树 CPU 秒、有效核心数和峰值 RSS；
- 增加 input/features/cross-section/signals/TopN/equity canonical digest；
- 新增 `tools/benchmark_panel_pipeline.py`，保留 `benchmark_panel_fastpath.py` 的数据源诊断职责；
- 冻结 legacy 原始样本，不更新 `perf_baseline.json` 或 `hotpath_baseline.json`。

退出条件：固定策略、股票池和 panel manifest 可以重复产生身份完整的 legacy 报告。

### S1：新串行 Block Executor

代码动作：

- 新增 `backtest/panel_compute/` contracts、planner、executor、context 和 digest；
- 把标准 runtime 的逐股循环抽成框架私有串行 kernel；
- 自动附加私有 stockwise adapter，不改策略源文件；
- 引入 `legacy/serial/shadow` 配置，默认仍为 `legacy`；
- 用累计行数/字节生成确定性 chunk，serial 模式也走同一计划和汇总合同。

退出条件：legacy 与 serial 的所有阶段摘要精确一致，现有测试和性能门禁均通过。

### S2：完整 Market Feature 结果

代码动作：

- `MarketRankStore` 生产主链改为完整 keyed result；
- 删除生产主链的 rank split/concat/merge 往返；
- 保持 rank tie、NaN、aggregate 和 passthrough 语义；
- advanced cross-section 仍在完整 panel 上执行；
- 补充 rank/aggregate/cross-section 阶段 digest 和耗时。

退出条件：市场特征逐列精确一致，且真实中大 panel 的 wall/RSS 均不劣于 legacy 门槛。

### S3：完整 Signal Panel 直达 TopN

代码动作：

- 增加 `PanelBatchArtifacts` 或等价内部结构化结果；
- panel signal 不再为 TopN 预先拆成全部逐股 frame；
- signal processor 接受完整 DataFrame 输入；
- TopN 后只为需要的股票惰性生成 frame；
- 保留非 panel 输入路径和现有外部结果 schema。

退出条件：候选、daily summary、TopN、trade segments、成交和净值均精确一致。

### S4：Windows Spawn 多进程

代码动作：

- 增加标准库 ProcessPool backend 和受控在途任务；
- 一个 session 复用同一进程池执行 feature 和 signal；
- worker 重新加载并校验策略身份，只调用框架私有 stockwise kernel；
- 设置子进程线程预算；
- 实现 `process` 和 `shadow`，`auto` 仍不作为默认；
- 记录启动、IPC、计算、等待、汇总、校验和负载不均衡率。

退出条件：worker 1/2/4/8 重复运行结果一致，故障测试通过，真实 A/B 达到第 12 节阈值。

### S5：多区间调度

代码动作：

- benchmark/workload schema 使用 `windows: [{start, end}, ...]`；
- 每个 window 独立解析 warmup 和状态；
- 增加区间级进程调度和共享 `ParallelBudget`；
- 多区间时禁止内层无预算进程池；
- 初期不复用跨区间特征；
- 输出逐 window 身份、摘要和 digest。

退出条件：不相交、相邻、重叠、嵌套 window 的批量结果与逐个独立运行一致，改变 window 调度顺序不改变结果。

### S6：默认切换与收尾

代码动作：

- 完成 quick、nightly 和正式 release A/B；
- 只有全部硬门禁通过后，把默认从 `legacy` 切换到 `auto`；
- 至少保留一个 nightly 周期的 legacy 回滚能力；
- 候选稳定后删除 shadow 双跑默认入口，但保留诊断模式；
- 更新当前架构、handbook、配置、工具索引和验证文档。

退出条件：第 1 节完成定义全部满足，且没有依赖提高基线或策略改造。

## 11. 正确性测试计划

### 11.1 Canonical Digest

摘要必须使用结构化列、dtype、NaN mask 和 `pandas.util.hash_pandas_object()` 等稳定方法，不得对
`str(DataFrame)` 做文本 hash。摘要在正式计时范围外生成。

以下内容必须 exact：

- 输入 keys、行序、列序、dtype 和 OHLCV；
- local feature 列及 NaN 位置；
- rank、pct-rank、count、breadth 和 cross-section；
- raw buy/sell、direction、score 和 sort-spec 列；
- candidate、daily summary 和 TopN 键及排序；
- signal frames、price frames、交易段和成交；
- 净值曲线的日期键和数值。

最终汇总浮点可以同时报告现有容差比较，但不能替代上述阶段 exact digest。

### 11.2 单元与属性测试

至少覆盖：

- worker 数 1/2/4、奇数股票数、单股票和空结果；
- 不同 chunk 目标、输入股票顺序和 future 完成顺序；
- IPO 短历史、停牌缺日、NaN、并列因子、大小写股票代码；
- feature projection、条件性新增列和无新增列；
- rank tie-break、aggregate、neutralize、winsorize 和 zscore；
- legacy template、标准 TemplateRuntime 和 direct full-panel；
- direct full-panel 永远保持完整 panel 单次串行路径；
- 子进程 attrs 不能未经父进程验证传播；
- legacy、serial、process 三者的阶段差分。

### 11.3 故障测试

至少覆盖：

- worker 初始化或策略导入失败；
- 策略源码 SHA/contract hash 不一致；
- worker 超时、异常或意外退出；
- chunk 缺行、重复键、外来股票、行序改变；
- OHLCV 改写、dtype 或 schema 分歧；
- 部分 future 完成后另一个 future 失败；
- 失败后没有部分发布、错误 marker 或遗留进程；
- Windows `spawn` 使用真实可导入 fixture，不依赖 monkeypatch lambda 跨进程。

### 11.4 多区间测试

至少覆盖：

- 不相交、相邻、重叠和嵌套 window；
- 每个 window 单独运行与批量运行一致；
- warmup 不足、区间首日信号和末日 next-bar；
- rolling、runtime cache、交易状态和净值无跨 window 污染；
- 改变 window 输入或调度顺序后，按 `window_id` 对齐结果不变。

## 12. 真实 A/B 与性能门禁

### 12.1 工具职责

- `tools/perf_smoke.py`：继续执行现有轻量时间/RSS 门禁；
- `tools/hotpath_smoke.py`：继续执行现有 canonical 局部热路径门禁；
- `tools/benchmark_panel_fastpath.py`：继续比较 Parquet/summary-table 数据源；
- 新 `tools/benchmark_panel_pipeline.py`：只比较 legacy 与候选框架实现。

框架 A/B 除候选模式和 worker 数外，策略、策略 SHA、股票池、window、offset、panel source、配置和 JIT
必须相同。任一身份变化都会使配对样本无效。

### 12.2 固定工作负载包络

| Case | 股票池 | Window | 主要压力 |
| --- | ---: | ---: | --- |
| `short_wide` | 全部合格股票 | 约 20 交易日 | 启动、读取和横截面 |
| `medium_balanced` | 分层固定 2,000 | 约 252 交易日 | 常见综合负载 |
| `long_narrow` | 分层固定 500 | 约 1,250 交易日 | rolling/shift |
| `long_wide_stress` | 全部合格股票 | 约 504 交易日 | 峰值 RSS 和吞吐 |
| `multi_disjoint` | 分层固定 2,000 | 12 个分散短 window | 区间隔离与外层调度 |
| `multi_overlap` | 分层固定 1,000 | 8 个重叠中长 window | 重叠窗口和状态隔离 |

股票样本应按交易所和历史长度分层后固定，记录完整代码列表 SHA；不得简单取排序后前 N 只并随数据变化。

至少冻结两种不修改源码的现有策略：

- 一个使用标准 runtime 且声明市场 rank/aggregate 的策略；
- 一个 direct full-panel 策略，用于证明候选正确选择串行且没有回退回归。

### 12.3 采集指标

每个样本至少记录：

- end-to-end、panel pipeline 和各阶段 wall time；
- 进程树 CPU 秒和 `effective_cores = process_tree_cpu_sec / wall_sec`；
- worker CPU 合计和并行效率；
- 进程树峰值 RSS、样本最大 RSS 和可用内存；
- panel 行数、列数、估算字节、股票数和交易日数；
- worker/chunk 数、chunk 行数/字节分位数和负载不均衡率；
- pool startup、serialization/IPC、compute、wait、merge、validation 时间；
- panel manifest SHA、股票池 SHA、策略 SHA、config hash、commit/dirty identity；
- CPU 型号、物理/逻辑核、affinity、RAM、OS、Python/pandas/numpy/pyarrow 版本。

### 12.4 统计协议

- 每个 mode 至少一次预热并丢弃；
- pair 交替执行 `legacy -> candidate` 和 `candidate -> legacy`；
- 保留全部原始样本，不删除异常值；
- quick 使用 3 pairs；nightly 使用 7 pairs；正式切换至少使用 15 pairs；
- 汇总中位数、trimmed mean、CV、paired ratio 和 95% CI；
- CI 跨越阈值时报告 `inconclusive`，正式切换不得当作通过；
- Parquet 作为硬门禁数据源，MySQL/summary-table 只作诊断；
- 协议定义为进程冷、文件系统暖，不执行不可复现的 OS page-cache 清理。

### 12.5 硬门禁

安全门禁：

- 所有正确性 digest 一致；
- 每个场景 candidate/legacy wall ratio 的 95% CI 上界 `< 1.02`；
- 每个场景 RSS 配对中位数、CI 上界和样本最大值不超过 legacy 的 `1.05`；
- direct full-panel 串行场景不要求加速，但仍满足 2%/5% no-regression；
- 当前 `perf_smoke` 的 20%/5% 与 `hotpath_smoke` 全部通过。

切换默认实现的性能目标：

- 适用的大负载 feature+signal 阶段中位数至少快 25%；
- 适用场景端到端 paired ratio 的等权几何平均值 `<= 0.90`；
- 大负载 `effective_cores >= max(2, 0.5 * workers)`；
- 并行效率至少 50%；
- 任一单场景不能由其他场景收益抵消回归。

## 13. 基线、门禁分层与回滚

### 13.1 基线迁移

1. 代码改动前冻结相同 runner 上的 legacy 原始样本和身份；
2. 候选开发期间禁止执行 `--update-baseline`；
3. 候选先通过现有基线，再执行正式 paired A/B；
4. 全部通过后才切换默认；
5. 新基线只能取旧基线和候选合格中位数中更严格者；
6. 现有 tolerance 不变；
7. `hotpath_baseline.json` 不因 panel 架构改造整体重置。

### 13.2 门禁分层

- PR/普通 CI：现有 perf/hotpath，加小型确定性 legacy/serial/process 等价测试；
- 本地 quick：3 pairs，运行缩小 short、medium 和 4-window multi case；
- nightly self-hosted：固定 manifest SHA，完整矩阵 7 pairs；
- weekly/release：完整矩阵至少 15 pairs，正式判断 default switch；
- 缺少数据、身份、指标或协议字段时 fail closed，不能跳过后宣称通过。

### 13.3 回滚

默认切换后至少保留一个完整 nightly 周期的 `legacy` 模式。出现正确性、稳定性或资源回归时，配置回切
`legacy`，不回退策略源码、不改 panel 数据、不抬高 baseline。候选修复后重新执行完整 paired A/B。

## 14. 固定验证命令

每个代码阶段先运行直接覆盖改动的聚焦测试。涉及框架、panel、热路径和批量调度时，至少还需执行：

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

候选多进程完成后追加：

```powershell
python tools/benchmark_panel_pipeline.py --suite quick
```

正式切换前必须执行项目完整质量门禁，以及固定 self-hosted runner 上的 nightly/release panel suite。命令参数
以实施后工具 `--help` 和 `docs/handbook.md` 的活动合同为准。

## 15. 新对话实施顺序

下一轮实施应严格按以下顺序开始：

1. 完整阅读本文件、`AGENTS.md`、`docs/handbook.md` 和 `CURRENT_ARCHITECTURE.md`；
2. 检查 `git status --short` 与重叠文件 diff，保护现有用户改动；
3. 只实施 S0，不同时开始进程池或 TopN 重构；
4. S0 产出 legacy 金标准后实施 S1；
5. S1 精确一致并通过现有门禁后，按 S2、S3、S4、S5 顺序推进；
6. 每阶段记录实际验证结果，但不在本文维护 commit SHA 或状态流水；
7. 任一阶段需要修改具体策略源码时停止，该动作超出本计划范围；
8. 任一阶段只能通过放宽门禁或提高基线时停止，不得宣称完成；
9. 只有 S0-S6 全部完成后，才把本文状态改为 `DONE` 并更新当前事实文档。

本文是下一轮实施的范围和验收依据，不是策略研究任务，也不触发策略生成或回测指标优化。
