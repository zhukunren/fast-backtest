# 单次回测多核加速重构计划

**状态**: `DONE`

**批准日期**: 2026-09-05

**范围**: V1 单次 `curve/assess` 回测的 Panel 特征、信号和选择计算。

**目标**: 在不改变 27 个 Web 策略金融结果的前提下，降低一次完整回测的端到端耗时。

**验收策略**: 完整重构结束前只执行本文的精简验收；所有阶段完成后才执行全量测试、完整质量门禁和正式发布验收。

## 1. 决策摘要

未来策略以时序特征和横截面特征复合为主，因此不采用“整个策略只能按股票或按日期切分”的策略级并行模型。
最终运行时按特征依赖图调度并行波次：

```text
immutable PanelSnapshot
    -> stock-local time-series feature wave     (stock parallel)
    -> barrier
    -> same-date cross-section feature wave     (date/block parallel)
    -> barrier
    -> pure signal and candidate wave            (row/date parallel)
    -> barrier
    -> deterministic selection/topn              (date parallel where safe)
    -> barrier
    -> allocation/broker/cash/risk/NAV           (trade-date serial)
```

“一次只启用一个并行轴”解释为同一时刻只使用一个受控 kernel wave，不限制一次回测包含多个串行排列的并行 wave。
所有 wave 使用统一 CPU、线程和内存预算，不创建嵌套线程池。

最终方案由四部分组成：

1. `StrategyPlan` 持有节点级 Feature DAG，而不是单一的 `feature_scope` 或单个 `feature_kernel`。
2. immutable PanelSnapshot 同时提供 stock-major offsets 和 date-major row mapping。
3. 标准特征、横截面算子和纯信号编译为 NumPy/Numba/native kernel；Python/Pandas hook 作为迁移期顺序实现和正确性
   oracle，不作为多核性能承诺。
4. 投资组合的现金、持仓、成交优先级、风险状态和 NAV 仍由一个按交易日提交的确定性状态机拥有。

## 2. 不可协商约束

### 2.1 金融语义不变

相同 Panel/PIT identity、股票池、日期窗口、配置、策略源码和 execution policy 下，以下内容必须保持 exact digest 一致：

- panel key、行序、OHLCV 和可用性 mask；
- 股票内 feature、market feature、rank、aggregate 和 cross-section transform；
- raw buy/sell intent、candidate、selection、TopN 顺序；
- orders、fills、rejections、positions、cash、daily state、equity curve、trade segments 和 metrics；
- 27 个 Web owner 的 current generation 语义结果。

不使用浮点容差、最终净值相同或交易数量相同替代金融 digest。首个差异必须记录 owner、字段、股票、日期、行位置和两侧值。

### 2.2 只并行纯计算

可以并行：

- 股票自身历史的 rolling、shift、pct_change 和技术指标；
- 同一交易日内的 rank、aggregate、breadth、z-score、winsorize、neutralize；
- 只依赖已完成特征的纯行级信号和候选计算；
- 不涉及资金竞争的每日 selection/topn 前置计算。

必须串行：

- 跨交易日 cash、position、T+1、风险和 NAV 状态；
- 同日资金竞争、订单优先级、部分成交和成交提交；
- 任何依赖前一日组合状态或未声明可复制状态的策略逻辑。

### 2.3 不让作者管理底层调度

策略作者只声明字段、特征节点、作用域、因果性、参数和策略政策。作者不直接编写线程池、进程、分区、共享内存、数组回填
或结果清理逻辑。自定义 kernel 只能接收只读 typed arrays、RowSpace 和已声明输入，不能读写文件、网络、环境变量或组合状态。

## 3. 目标执行计划

### 3.1 节点级作用域

每个节点都必须声明以下属性：

```text
node_id
inputs / outputs
scope: stock | date | date_group | row | stateful
lookback / warmup / halo
causality / observation semantics
dtype / null policy
backend: vectorized | numba | native | python
deterministic / parallel_safe
scratch-memory estimate
source and implementation hash
```

示例：

```text
close, volume
  -> momentum_20       [stock, lookback=20]
  -> volatility_20     [stock, lookback=20]
  -> acceptance_rank   [date, input=momentum_20]
  -> industry_zscore   [date_group, input=momentum_20]
  -> market_breadth    [date]
  -> buy/sell intent    [row/date]
```

`feature_scope` 保留为策略级兼容元信息和静态检查提示，但不再决定整个计划能否并行。

### 3.2 数据布局

Panel 继续以 stock-major canonical row id 作为金融结果的唯一行身份：

- stock offsets 用于完整股票历史和时间序列窗口；
- date offsets/rows mapping 用于完整交易日截面；
- 横截面阶段只为所需输入列创建 date-major scratch 或使用稳定 gather，不无条件复制全部 Panel；
- 所有输出按 canonical row id 写回，任务完成顺序不得参与结果；
- 任何日期块的跨日 rolling 必须使用 lookback halo 或显式前缀状态，禁止裸切日期边界。

### 3.3 Kernel runtime

Python orchestration 负责：

- compile/validate DAG；
- 计算拓扑顺序和 barrier；
- 根据统一资源预算选择并行度；
- 记录各 wave、queue、merge 和 scratch 资源；
- 将 typed 输出交给现有 Selection/Execution pipeline。

kernel runtime 负责：

- 预分配、只读输入和列生命周期；
- stock/date/row wave 的受控并行；
- 固定 NaN、tie-break、reduction 和 dtype 语义；
- 对不满足 native 条件的节点执行同一计划下的顺序 kernel。

单次回测不使用“Python 进程池传递整份 DataFrame”。如果未来确实需要进程隔离，只允许传递 snapshot identity、plan identity
和范围，并通过只读 mmap/Arrow snapshot 共享输入。

### 3.4 交易状态机

信号、候选和订单意图可以在纯计算 wave 中并行生成，但提交顺序固定为：

```text
trade_date ascending
  -> phase order fixed
  -> stable stock/order tie-break
  -> cash/position/risk transition
  -> daily snapshot and NAV
```

并行 runtime 不直接修改 allocation、broker、cash、position、risk 或 NAV 状态。

## 4. 迁移范围

### S0: 冻结精简验收基线

- 固定 Python、依赖、OS、CPU、内存、Panel/PIT、配置和策略源码 identity；
- 捕获 27 个 Web owner 的语义 digest；
- 固定一个或多个真实大 Panel 单次回测 workload；
- 记录端到端 wall、backtest wall、阶段耗时、CPU、working set/USS 和实际并行度。

### S1: 计划合同和执行 runtime

- 将 `StrategyPlan` 扩展为节点级 feature/signal plan；
- 增加 scope、lookback、halo、dtype、determinism、source hash 和 scratch 资源合同；
- 接入统一 wave/barrier 调度器；
- 修复分区 dtype 静默转换、缓存缺少 kernel source hash 和内存保护缺口；
- 增加 compile/explain 产物，说明节点、依赖、并行边界和资源预算。

### S2: 股票内时序 wave

- 将 rolling、shift、pct_change 和标准时序算子迁移到数组/native kernel；
- 保留完整股票历史和固定 warm-up 语义；
- 对当前适合的策略提供迁移适配，但不把任意 Python hook 自声明成 native kernel；
- 完成时序节点逐列 exact 对照。

### S3: 横截面 wave

- 将 market rank、aggregate、breadth、行业分组、z-score、winsorize 和 neutralize 改为 date/date-group kernels；
- 固定 NaN、并列排名、stock_code tie-break、median/reduction 顺序；
- 支持日期块 lookback/halo；
- 完成 market/cross-section 节点逐列 exact 对照。

### S4: 纯信号、候选和 selection wave

- 将只依赖已完成特征的 signal/candidate 计算纳入计划；
- 允许 selection/topn 的纯每日部分并行；
- 统一按 canonical row id 和稳定排序合并；
- 保持资金竞争和交易提交串行。

### S5: 27 个 Web owner 迁移与验证

- 对每个 Web owner 判定其节点图和适用 wave；
- `feature_scope=cross_section` 的策略不得错误按股票切分；
- 迁移期间逐 owner 比较 current generation 语义结果；
- 不重写、删除或覆盖旧 Web generation 作为“修复”手段。

### S6: 收敛和性能优化

- 统一线程、Numba/BLAS/OpenMP 线程和内存预算，禁止 nested oversubscription；
- 预分配输出、控制 feature lifetime、减少 DataFrame 投影；
- 增加真实 workload 的 paired A/B 测量；
- 只有完整回测端到端性能改善且 27 owner digest 不变时才保留某项优化。

### S7: 完整重构后的最终门禁

S0-S6 全部完成后，才执行：

```powershell
python tools/verify_changed.py --execute
python tools/llm_authoring_gate.py
python tests/test_offline_smoke.py
python tools/perf_smoke.py --quick
python tools/hotpath_smoke.py --quick
python -m pytest -q
python tools/full_quality_gate.py --profile full --gate-set all --include-web-build --include-topn-slice
python tools/audit_full_release.py
```

最终候选必须来自 clean worktree，并绑定 candidate SHA、输入 identity、27 owner digest 和正式性能报告。

## 5. 精简验收合同

完整重构前只要求以下最小充分验证：

### 5.1 结果不变

- 27 个 Web owner 的 semantic result digest exact 一致；
- 代表性本地 Panel 的 feature、market、signal、selection、equity 和 metrics exact 一致；
- 同一并行配置重复运行结果 digest 稳定；
- 任何不一致都阻止进入下一阶段。

### 5.2 性能不下降

- 使用相同 workload、相同输入 identity 和相同配置；
- 比较端到端 wall-clock 和 backtest wall-clock；
- 同时记录 peak working set/USS、CPU、worker/thread 数和各阶段耗时；
- 不能通过缩短日期、减少股票、关闭能力或更换 baseline 达标；
- 精简阶段以 paired median 不超过基线为硬条件，无法证明时记为 `INCONCLUSIVE`。

### 5.3 工程正确性

- 专项单元/集成测试覆盖 DAG 拓扑、scope、halo、dtype、NaN、稳定 tie-break、worker 完成乱序和内存降级；
- 交易状态机继续使用已有专项合同测试；
- full test、full quality gate 和 release audit 在 S7 之前不作为阶段通过条件。

## 6. 停止规则

1. 27 个 Web owner 任一金融结果变化：停止并定位首差异。
2. 端到端性能或 working set 退化：停止最近一次优化，不能放宽阈值。
3. 任一节点存在未声明的跨股票/跨日期依赖：降级顺序执行或扩展节点合同，不能错误切分。
4. 发现 dtype 静默转换、非确定性排序、缓存身份不足或 worker 泄漏：阻止阶段收口。
5. 资源估算、采样或输入 identity 不完整：报告 `INCONCLUSIVE`，不能写成通过。
6. 完整重构未结束前，不以 `full_quality_gate` 替代精简验收。

## 7. 进度记录

| 阶段 | 状态 | 精简验收 | 证据 |
| --- | --- | --- | --- |
| S0 基线 | `DONE` | 75 owner（含 27 Web）固定 fixture digest、真实 1,000 股票 Panel workload 和 paired 资源协议已冻结 | `output/tools/rewrite_acceptance/owners-baseline-final.json`、`output/tools/perf_smoke/real-panel-single-dag-final-v2.json` |
| S1 计划/runtime | `DONE` | FeatureGraph、scope/halo/dtype/determinism/source hash/scratch 合同和统一 wave runtime 已接入 | `tests/test_strategy_protocol.py`、`tests/test_parallel_dag.py` |
| S2 时序 wave | `DONE` | stock-local native/Numba kernel 保留完整股票历史并支持顺序降级 | `tests/test_parallel_equivalence.py`、`tests/test_parallel_dag.py` |
| S3 横截面 wave | `DONE` | date/date-group rank、aggregate、transform 使用完整日期块并保持确定性合并 | `tests/test_panel_native_market.py`、`tests/test_parallel_dag.py` |
| S4 信号/selection wave | `DONE` | 纯 signal/selection 计算可按 row/date wave 并行，allocation/broker/cash/risk/NAV 仍按交易日串行 | `tests/test_panel_native_selection.py`、`tests/test_parallel_equivalence.py` |
| S5 Web owner | `DONE` | 27/27 Web owner financial digest exact，一致 owner 集合且无 findings | `output/tools/rewrite_acceptance/owners-compare-final-v3.json` |
| S6 收敛优化 | `DONE` | 真实大 Panel 4 worker paired median wall、RSS、working set、USS 均未超过 1 worker | `output/tools/perf_smoke/real-panel-single-dag-final-v2.json` |
| S7 全量门禁 | `DONE` | clean candidate 上 full tests、all gate、Web build、TopN、release audit 全部通过 | `output/tools/full_quality_gate/single-backtest-dag-final-v4.json` |

### 7.1 最终收口证据（2026-09-06）

本轮已完成从单一策略级切分到节点级 DAG wave 的重构。最终候选绑定同一 Panel/PIT/config/workload
identity；旧的资金、持仓、成交、风险和净值状态继续由按交易日提交的串行状态机拥有。

- **金融结果**：`owners-compare-final-v3.json` 为 `PASS`，`owner_set_match=true`、
  `financial_exact=true`、`findings=0`；候选包含 `75` 个 owner，其中 `27` 个 Web owner。
- **真实大 Panel 性能**：`real-panel-single-dag-final-v2.json` 为 `PASS`。1 worker 与 4 worker
  各 1 次预热、3 对交错正式样本；中位 wall 为 `5.692s` 与 `5.686s`（`1.001x`），backtest
  duration 为 `4.945s` 与 `4.931s`，RSS 为 `1796247552` 与 `1792569344` bytes，working set
  为 `1796247552` 与 `1792569344` bytes，USS 为 `1864646656` 与 `1850720256` bytes；4 worker
  实际启用 4 个并行 wave worker，最终净值和信号数量在 6 次正式样本中稳定。
- **默认运行时 footprint**：legacy+curve import 合同为 `130` 个模块，依赖图为 `661` modules /
  `1859` edges / `0` cycles；并行 support、market kernel、selection wave 和 graph contract 均按需加载。
- **结构棘轮**：受控大文件为 `23` 个 / `15721` 行，复杂度为 `24` 个 advisory hotspot /
  `excess=69` / `max=22`，hard hotspot 为 `0`，均未通过提高预算放行。
- **全量验证**：`single-backtest-dag-final-v4.json` 应为 clean candidate 的 `profile=full`、
  `gate_set=all`、`status=completed`、`identity_stable=true` 报告；其中包含 Python 全量测试、
  grouped coverage、progressive/contract Mypy、Web 185 项测试、Web build/bundle、external evidence、
  TopN slice、perf/hotpath 和 release steps。报告需通过 `validate_full_gate_report.py` 的 expected
  commit、Web build 和 TopN 要求。

### 7.2 性能专项第一轮（2026-09-06）

在保持 `a55ba1bd` 结果基线的前提下，针对 profile 暴露的 market aggregate 回退做了局部优化：
多 aggregate 策略不再为每个日期块和每个 aggregate 重复创建 Pandas groupby，改为完整 panel 的
一次 reduction；单 aggregate 仍允许 date wave。固定真实 Panel 的复测结果为：1 worker 的
`backtest_all_stocks` 约 `4.63s`，2 worker 约 `4.17s`，4 worker 约 `4.20s`；2 worker 为当前
拐点，最终净值与 1 worker exact 一致。该轮不保留会使默认 1 worker 变慢的 validated 策略 native
graph 实验，避免用并行收益掩盖顺序基线回退。

在完整重构完成前采用的精简验收已由上述 exact digest 和 paired resource 证据覆盖；本轮之后不再以
quick smoke 代替 full gate。真实市场数据偏差、全市场容量、生产部署隔离和券商成交校准仍是外部/部署
边界，不被本地回测结果宣称覆盖。
