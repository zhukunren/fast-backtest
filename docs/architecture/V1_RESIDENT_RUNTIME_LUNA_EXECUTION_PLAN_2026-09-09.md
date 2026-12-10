# V1 常驻增量运行时：GPT 5.6 Luna 执行方案

**日期**：2026-09-09。**状态**：`CODE_COMPLETE / ACCEPTED_FINAL_RETURN_SCOPE`。

2026-11-13 收口核对：用户于 2026-10-27 明确停止本轮配对性能验收，改为全部 29 个冻结 owner 的
最终累计收益率精确一致。`output/tools/web29_final_returns_20261027/summary.json` 为 **29/29 PASS**，
协议 SHA-256 为 `1e4c90420c1ecd1d13f2f3c1e7c95c9db80a785fd03026198f4681aba198858e`。
这是该冻结源码与输入的验收，不是当前工作树的全金融或性能证明。后文 G2/G3 和资源重试保留为历史
合同与证据；本轮不再自动重启已停止的性能任务。日常改动恢复规划器、作者和 required CI 的原规则。
本次跨线代码与质量复验见 `output/tools/refactor_closeout_20261113/`。

2026-09-09 原授权：允许改写策略、作者合同、工具和接口；优先代码落地、开发期精简验收，
初始目标为 Web 策略库 **27 个策略回测结果不变、性能不下降**。后续接受范围按上方
2026-10-27 用户改定的冻结 Web29 最终收益率合同记录，历史性能缺测不改写为通过。
本文取代旧 R0–R7 的执行顺序和收益闸门，不要求先达到 1.5x / 2.0x 加速再允许迁移。
旧 R0–R7 设计备份已按用户 2026-11-10 的文档清理要求移出工作树，历史内容按 `docs/archive/README.md` 取回。
当前实现事实仍以源码和 `CURRENT_ARCHITECTURE.md` 为准；本文标为“新增/目标”的接口尚不存在。

## 1. 给 Luna 的启动指令

将下面整段交给 GPT 5.6 Luna 即可接续；不需要重新讨论架构或模型选择：

```text
执行 docs/architecture/V1_RESIDENT_RUNTIME_LUNA_EXECUTION_PLAN_2026-09-09.md。
先读根 AGENTS.md、本文第 2–5 节和最后的进度表，然后只读当前任务卡指定的代码。
按依赖顺序落实第一个未完成任务。每次完成一个小任务后继续下一项，不必等我逐项批准。
优先写代码，不重写方案，不反复全仓审计，不创建子代理、分支或提交。
开发期按 G0/G1 验证；G2 在集成里程碑运行；全量门禁只在 L21 集中运行。
不要默认执行 verify_changed --execute，它可能把开发期升级成完整门禁。
保持 27 个 Web 策略的金融结果 exact，不能修改金融规则、缩小正式股票池/日期或放宽数值容差。
策略源码和 API 可以改，但所有既有能力和五个 engine preset 必须保留。
保护已有工作树、原行情、Web current generation 和冻结基线。只读输入、独立实验输出。
缺内存时记录未测项，继续能离线验证的代码任务；不得关闭内存保护，也不得把未测标成通过。
每个任务结束更新进度表：实际文件、命令与结果、证据、待办、下一任务。失败只定位本任务根因。
遇到超出本文授权的金融行为变化再询问；不要因旧 R0/R3 闸门或缺少加速倍数停工。
```

任务按明确输入、文件、实现步骤和完成证据拆分；不依赖 Luna 的未核实模型能力或价格假设。
一般提示组织参考 [OpenAI Docs：Prompting](https://learn.chatgpt.com/docs/prompting.md) 的目标、上下文、输出和边界说明。

## 2. 已核对的起点与保护范围

2026-09-09 本次规划核对 HEAD：`d4f2d665dfacdecff1cedc7458493a05fd5d415b`。开始编码时重新读 `git status --short`，不假设仍无其他改动。

| 当前事实 | 执行决策 |
| --- | --- |
| `quant_runtime/planning/` 已有 `FeatureCompiler`、CSE 和 `MemoryPlan`；执行器仍逐节点物化 | 在这些 owner 上扩展，不创建第三套计算运行时 |
| `strategies/protocol.py` 的 `StrategyPlan` 和 `strategies/feature_graph.py` 是当前策略合同 | 迁移到共享 IR；不存在 `strategies/plan.py`，不要凭旧上下文找文件 |
| `core/caching/plan_cache.py` 的 `ExecutionCache` 当前只有 feature/signal 阶段缓存 | 节点缓存及其真实消费者均待实现；不是只补 API 名称 |
| 未跟踪文件 `tests/backtest/test_execution_cache_nodes.py` 已有 3 个节点缓存测试 | 保留；L01/L02 实现它需要的合同，不删测试、不改成跳过 |
| 当前 `quant_runtime.planning` 不导出 `NodeCacheKey` | 新测试现在不能证明实现完成；L01 接通其公开导入 |
| `tools/rewrite_acceptance_capture.py` 仍可能将含 failed owner 的总报告标为 captured | L05 修复并测试；旧备份记载的工具修复不能当作当前实现 |
| 27 个 Web owner 已有 typed StrategyPlan 路径；`quant_runtime` 尚未接入策略生产 | 复用现有交易链，仅替换准备、计算和调度，不把 typed 标签当成可优化 IR |
| 原计划文件已被用户删除并保留另一文件名的备份 | 不恢复用户删除，不覆盖备份；本文是新执行入口 |

旧冻结目录 `output/tools/resident_runtime_r0_20260909/` 是只读证据来源，含 `baseline_source.zip`、
`baseline_source/`、`source_and_inputs.json`、`data/`、`strategy_inventory.json` 等。使用前验证存在与 hash。
其中 75-owner 小 fixture 有 53 个 no_signal，三案例 FULL 预检也不是 27-owner 真实性能基线。
旧日志中的测试通过、过期棘轮修订等必须与当前源码身份核对，不整包恢复历史补丁。

新实验统一写入 **新的** `output/tools/resident_luna_<唯一运行标识>/`，不得覆盖旧报告。
本机约 16 物理核 / 24 逻辑核、15.7 GiB RAM；可用内存波动大，24 核只是可请求上限，不是验收目标。

## 3. 固定架构决定：执行时不要重新选型

```text
版本化 Parquet/PIT/sidecar -> 有界热数组快照（stock-major + date 索引）
CLI / Web / Codex 工具 -> 同一 RuntimeHost 与隔离请求
  -> descriptor-owned StrategyPlan -> quant_runtime 共享 typed IR
  -> 依赖裁剪 / CSE / 节点复用 / 保序融合 / buffer 生命周期
  -> 统一 CPU + 内存调度 -> SelectionBatch + QuoteStore
  -> 既有交易状态机与五个 engine preset -> RunResult -> 既有 generation 发布
```

- **先单进程常驻、再本机 IPC**：同一个 Host 类先供 Web/测试内嵌调用，CLI 最后接本机服务；不是两套执行器。
- **增量先做依赖级重用**：修改阈值、窗口、TopN、费用只失效真实依赖节点。行情追加/历史修订增量不在本轮必做项。
- **保留原生算法**：复用现有 NumPy/Numba rolling、rank、TopN；不开发任意 Python 编译器，不默认引入 Rust/C++、GPU 或分布式。
- **新策略主路径可分析**：标准表达式和已注册 typed kernel；未知依赖的扩展显式 opaque、禁止融合和跨请求结果缓存，必要时隔离执行。
  不能把全部旧策略塞进 opaque，不能在编译错误后静默 fallback。安全检查不等于不可信代码沙箱。
- **数据不重复封装复制**：在既有 PricePanel 与共享 RowSpace 间建立只读适配；不可为接入 IR 每次重新排序、重新复制全表。
- **只有一个预算 owner**：热输入、编译缓存、节点缓存、active output/scratch 和 worker 私有分配共同计费；共享数组仅计一次。
- **并行的单位是大块合法分区**：股票完整历史、完整日期截面、同账户之外的独立请求；账户日期/阶段提交仍串行。
- **保留分层**：`core` 不反向 import `quant_runtime/backtest/app/web/data`；`quant_runtime` 不 import 策略或应用层。
  `NodeCacheKey` 放在 `core/caching/plan_cache.py`，从 `quant_runtime/planning/__init__.py` 重导出满足已有测试，不造成循环依赖。

### 3.1 不得改变的结果与安全边界

固定每个 owner 的有效 config、窗口、warmup、股票池、Panel/PIT/sidecar/指数输入、参数及 engine。
对比键/行序/OHLCV、可见性、声明输出、raw signal、候选/TopN、订单/成交/拒绝、持仓/现金/风险、NAV、交易段和用户指标。
源码、模块路径、schema 和中间布局允许变化；以稳定语义 ID 和**无损**投影映射比较，不以 source hash 相等验收。
只排除具名的 run id、路径、计时等非金融字段；NaN、dtype、并列顺序和浮点比较口径提前固定。
不打开 fast-math，不重排浮点归约，不删除真实差异，不以相同最终收益代替完整结果一致。

rolling/shift 前保证股票内按日期排序；横截面不提前缩小 rank 母体；禁止未来数据、跨股票状态泄漏。
保持 T+1、停牌/无量、涨跌停、缺 next_bar、资金竞争、执行时点和五个 preset 的原有合同。
所有请求独立 config/context/策略状态/账户/日志/输出根，缓存只保存验证过的纯结果，不保存可变策略实例。
保留 mandatory validation、内存保护和所属进程树取消；不杀用户其他进程，不覆盖正在映射的 Windows 文件。

## 4. 验收节奏：少运行，不降低结果要求

本节是用户对**本次重构开发期**的授权，不是全仓永久降低门禁。不要修改 CI、删除作者测试或降低棘轮。
规划器仍先运行并保留完整输出；开发期只执行当前卡的专项测试。规划器列出的完整作者门禁、full_local、coverage、
类型、全量前端和正式 release 检查登记到 L21，不逐任务重复执行。未知路径先明确分类，不当作免验路径。

| 层级 | 什么时候运行 | 最小执行内容 | 可以声明什么 |
| --- | --- | --- | --- |
| G0 定向 | 每个代码任务完成 | `verify_changed.py`；当前卡的 pytest；改动 Python 的 Ruff | 当前任务单测通过，不能声明 27 策略或性能通过 |
| G1 小闭环 | 真实消费者、缓存、宿主或某组策略变化 | G0 + 受影响 owner 的固定输入 exact；边界测试；必要 offline | 这些 owner/边界通过；缺真实输入可用 fixture 推进代码，但保留待验 |
| G2 Web 集成 | L18 完成所有 Web 迁移；L20 默认切换后对变化部分补验 | 全 27 owner 真实 config/input exact；逐 owner 配对端到端非回退 | 开发期产品验收；不等于最终发布 |
| G3 完整 | L21，代码收口后 | 27-owner 正式配对 + 作者完整门禁 + 全量质量/CI/release | 全部必需证据通过才可标记重构完成 |

**quick 调度**：L04、L08、L11、L13、L18、L20 各在该集成点结束运行一次
`python tools/perf_smoke.py --quick` 和 `python tools/hotpath_smoke.py --quick`；同一源码身份不重复运行。
其余子任务只跑 G0/G1，不为每个小补丁重复性能 smoke。quick 仅验证测量链，不能替代 G2/G3 非回退。
普通具体策略迁移只跑本组目标回测和语义测试，不每个 owner 加一次完整性能 smoke。

### 4.1 27-owner 的真实输入与金融对照

L00 从 `web/strategy_library/*/config.ini` 的活动配置生成排序清单，L05 建立可复用 runner。
不能用 `strategy_library` 同名模块代替 Web owner；现有 migration 测试会对照另一份当前源码，不能替代独立旧版本 oracle。
采用每个 owner 原有效配置及已有窗口解析规则；一次性解析并冻结日期，不能候选每次按“最新日期”重算窗口。
冻结完整所需行情、股票列表、日历、PIT、指数/板块等外部输入；禁止采样期间联网取得变化数据。
不得为了节约资源把正式用例统一缩为 100/1,000 股或短窗口；小 fixture 只能属于 G0/G1。

语义 oracle 使用独立旧源码和同一输入；基线与候选各自在采样前后校验源码依赖闭包 hash。
只读旧 generation 可以辅助定位，但 source/config/input 未匹配的历史绩效不能充当本轮基线。
原基线确实无信号的 owner 可以保持 no_signal，但仍须核对候选/信号和拒绝原因；失败、异常、缺 digest 不是 no_signal。
另用小型正向成交及 T+1/涨跌停/现金竞争 fixture 覆盖交易路径，不修改真实策略以制造信号。

### 4.2 性能协议（L05 落地，G2/G3 使用）

- 比较两侧相同 config、输出政策、依赖版本和线程资源约束；使用原有效合法配置，不人为放慢旧版。
- **COLD**：新进程/新 Host、空应用缓存，计入启动、必要热格式准备/JIT 和规定产物发布；OS 文件缓存状态另记，不冒充清空了 OS 缓存。
- **WARM**：行情与公共 JIT 已热，清空本 owner 的计划/节点结果缓存后运行；这是热数据新策略，不是返回以前的最终结果。
- **EDIT**：阈值、窗口、TopN、费用分别修改后对照同语义完整重算，至少在 bulk、star_chinext、一个择时 owner 上覆盖。
  必须检验实际依赖，不能按参数名称强行分层。完全命中耗时单列，不替代 COLD/WARM。
- Web 计时终点为规定导出及 generation 成功发布且可读取，包含队列等待/必要序列化；测 `execute_web_backtest` 核心不包含后续发布时，只能标为核心耗时。
  Codex 工具另测 `run_agent_strategy_backtest()` 完整调用；其 NONE 内核之后仍发布 summary/protocol 等产物，不能只量 NONE 内核。
- G1 每个受影响 owner 做一次旧/新金融对照；G2 每个 owner 的 COLD/WARM 先做 **3 对**交错 A/B 或 B/A 样本，EDIT 做定向对照。
  同一个样本计时/资源监测先结束，再进行额外 oracle 投影；探针开销不混入生产 wall/内存。
- G2 暂定非回退要求：每个 owner、每个必需场景候选中位耗时不大于基线，且无超时/OOM/泄漏或产物失败。
  保留所有原始配对值；出现噪声或矛盾时补到 7 对，仍不明确记 `INCONCLUSIVE`，不得声称通过或不断重测挑最快样本。
- G3 每个 owner 的 COLD/WARM 固定 **15 对**，报告 median、p95、配对差值及不确定性；沿用正式 canonical 协议的独立检查。
  不新增“允许慢 5%”条款，不用平均加速掩盖某个策略退化；单次延迟和 27 个独立任务的总吞吐分开报告。
- 进程树工作集/私有内存、可用内存最低值、CPU 时间、实际线程/worker、缓存命中、物理扫描次数一起报告。
  常驻缓存可增加驻留量，但不得突破先冻结的受管预算/系统余量，不以高 CPU 占用或关闭保护作为性能达标。

资源不足可继续 L01–L20 中独立的离线任务；G2/G3 的真实验收保留 `DEFERRED_RESOURCE`，默认发布切换不得宣称完成。
先租用快照、回收空闲缓存、限制并发或排队；最小任务仍放不下就明确拒绝，不改小正式输入偷偷重测。

## 5. 工作包顺序与共同规则

顺序：`L00 -> L01 -> L02 -> L03 -> L04 -> L05 -> L06 -> L07 -> L08 -> L09 -> L10 -> L11 -> L12 -> L13 -> L14 -> L15–L18 -> L19 -> L20 -> L21`。
L00 只冻结可重放身份，不等待全 27 次基线性能，也不等待旧 R0 通过。L05 的真实测量若缺资源，不阻塞后续离线编码。
L15–L18 的每组内部一次只改一个 owner；同类通用修复放回已有框架 owner，不复制到 27 份策略。

每张卡的“文件”是定位范围，不要求把所有文件都改一遍；新增模块必须是有真实消费者的实现，不先批量创建空架构。
涉及新模块时同步 `config/change-impact.json`、`config/module_inventory.json`、必要 coverage/type 清单和导入边界测试；
只做本任务所需登记，不提前全仓治理或随意提高行数/复杂度预算。新测试写在本卡列出的既有测试文件，确需独立文件才新增。
G0 通用起手命令是 `python tools/verify_changed.py`；不要把其他人未完成的新测试作为本次文档/无关任务验收失败。
若卡依赖的函数被先前任务替换，从调用方定位新 owner 并更新卡片，不恢复已退役旧路径。

### L00 — 保存重放入口，不先做重型实验

**文件/输入**：旧冻结目录、27 份 Web `config.ini`、`tools/strategy_backtest_smoke.py` 的 discovery、`web/library_runtime.py` 的窗口解析。

1. 核验旧冻结 SHA 与真实源文件；可用就复用 `baseline_source/`，不重新复制 620 MB 行情。不触碰旧报告。
2. 在新输出目录保存 `web27_protocol.json`：protocol/schema 版本、27 个稳定 ID、旧/新模块、有效参数/config/window、输出政策、输入及 sidecar hash、source root、依赖/数值口径、资源预算。
3. 缺少的输入逐项列 `pending_inputs`；来源可重放且未被覆盖即可进入 L01。缺完整基线源码时，先只读冻结当前候选前源码和依赖，不能修改后才把它叫基线。
4. 不预跑 75 owners，不等 1,000 股校准，不编写通用实验平台；沿用已有冻结脚本的读取/身份能力，新增文件用独占写入。

**精简验收**：`python -m pytest tests/web/test_web_strategy_panel_migration.py -q -k inventory`；协议 ID 数量和唯一性均为 27。
**完成证据**：协议路径/hash、源码和输入可用性、明确 pending 列表；性能状态仍为 `NOT_MEASURED`。

### L01 — 节点身份与参数依赖合同

**文件**：`core/caching/plan_cache.py`、`quant_runtime/planning/__init__.py`、`quant_runtime/features/graph.py`；测试扩展 `tests/backtest/test_plan_cache.py`、`tests/data/test_quant_runtime_contracts.py`。

1. 实现 frozen `NodeCacheKey`，字段以已有 `tests/backtest/test_execution_cache_nodes.py::_node_key` 为最小兼容合同；新增字段有显式版本。
2. 纳入 snapshot/PIT/sidecar/row space/window、操作版本、参数依赖值、源码闭包、上游 digest、数值语义和输出 schema；递归冻结/规范化，缺必需身份拒绝缓存。
3. 标准节点参数通过受限 `ParamRef` 解析并由编译器收集依赖；不能只信作者漏报的字符串列表。opaque 未知依赖保守失效、不缓存。
4. run/plan 完整源码身份与节点依赖身份分开：整个策略源码改变必须重新编译，但不应仅因无关阈值文字变化使纯 rolling key 全部变化。

**精简验收**：`python -m pytest tests/backtest/test_plan_cache.py tests/data/test_quant_runtime_contracts.py -q`；增补每一身份字段变化、字典顺序、未声明参数、未来引用的反例。
**完成证据**：新测试的 NodeCacheKey 导入可解析；只改阈值时 rolling key 不变，改窗口/实现/输入身份时必变。L02 前不宣称整个节点缓存测试通过。

### L02 — 有界节点缓存与 single-flight

**文件**：`core/caching/plan_cache.py`、现有用户测试 `tests/backtest/test_execution_cache_nodes.py`，补充 `tests/backtest/test_plan_cache.py`。

1. 实现 `max_node_entries`、`get_node`、`get_or_compute_node`、`invalidate_nodes`、`stats`；保留 feature/signal 接口供迁移期调用。
2. factory 不在全局锁内运行；每 key 独立 single-flight。同 key 同代只计算一次，不同 key 可同时算；命中发布只读数组和只读 mapping。
3. 每 key 有失效代号；in-flight 被失效后允许新代立即计算，旧调用可拿自己的结果但不得覆盖新缓存。
4. 异常/取消清理 in-flight 并唤醒等待者，失败结果不发布；增加字节上限、条目上限和可回收统计，为 L07 预算预留唯一接点。

**精简验收**：`python -m pytest tests/backtest/test_execution_cache_nodes.py tests/backtest/test_plan_cache.py -q`。
**完成证据**：原 3 项测试原样通过；追加不同 key 并行、factory 异常、只读别名、容量逐出/超大值不缓存测试。

### L03 — 共享 IR 与新策略合同的最小实现

**文件**：`strategies/protocol.py`、`strategies/descriptor.py`、`strategies/feature_graph.py`、`quant_runtime/features/graph.py`、`quant_runtime/planning/compiler.py`；必要时新增 `strategies/plan_lowering.py`。

1. 为 `StrategyPlan` 增加版本化共享计划与明确 feature/market/raw-signal/selection 输出边界；descriptor 仍是唯一编译 owner。
2. 用共享 FeatureNodeSpec 表达操作、输入/参数、scope/row space、dtype/null/tie/reduction、观测时间、lookback/warmup、纯度、scratch 与导出标志。
3. 旧图到新图的过渡转换放在加载边界，记录退出 owner；不在 executor 捕获异常后回旧路径。不支持的合法能力登记 typed kernel 或显式扩展去向。
4. 单股与 fixed-rebalance 保留具名计划模式，同一请求/身份/状态机合同；禁止 LabelRef 或研究未来标签进入决策计划。

**精简验收**：`python -m pytest tests/data/test_quant_runtime_contracts.py tests/strategies/test_strategy_runtime_parameters.py tests/architecture/test_import_boundaries.py -q`。
**完成证据**：至少一个小图 compile/explain 导出真实节点及参数依赖；非法依赖、混阶段归属、负 shift、重复输出被拒绝。

### L04 — 一条真实 Web 垂直链先跑起来

**文件**：`backtest/engines/decision_program_executor.py`、`quant_runtime/planning/execution_plan.py`、`quant_runtime/features/kernels.py`、`web/strategy_library/bulk_0215_rsi_reclaim/strategy.py`。

1. 把该 owner 等价改写为共享图/typed kernel；复用既有 rolling 算法和数值语义，不改 RSI 公式、阈值或排序规则。
2. 在 `DecisionProgramExecutor` 接入共享计划执行，完成 PricePanel/RowSpace 的无复制只读适配；明确是迁移开关选路，不是异常 fallback。
3. feature -> 框架 market -> raw signal -> selection -> 原交易引擎 -> FULL 产物真实走通；缺少的比较/布尔原语放在通用 kernels，不按 owner 名特判。
4. 输出实测阶段计时与节点执行计数；本卡先全量重算，无需先写所有缓存/融合/服务功能。

**精简验收**：`python -m pytest tests/web/test_web_strategy_panel_migration.py -q -k bulk_0215`；`python tests/test_offline_smoke.py`；运行两项 quick。
**完成证据**：该 owner 的金融 fixture 对照通过，真实执行轨迹进入共享 executor；真实大输入未测可记待 L05，不设倍数收益闸门。

### L05 — 补齐小型 Web 配对工具，不另造门禁平台

**文件**：`tools/rewrite_acceptance.py`、`tools/rewrite_acceptance_capture.py`、`tools/rewrite_acceptance_compare.py`、`tools/rewrite_acceptance_projection.py`；新增 `tests/tools/test_rewrite_acceptance_capture.py`、`tests/tools/test_rewrite_acceptance_compare.py`。

1. 先修复总报告 failed/no_signal/digest_stable 判定、字符串 target.path、前后源码身份和退出码；采集异常/取消不被 finally 的第二个异常掩盖。
2. 在同一 CLI 新增 `--web-protocol`、`--baseline-root`、`--candidate-root`、`--owners`、`--cases`、`--financial-only`；复用现有 `--paired-runs`、`--json-out`。
   `--owners` 接受空格分隔的稳定 ID，省略即协议全部 27 个；`--cases` 接受 `cold warm edit` 的子集；金融模式每场景一对，不假称性能通过。
3. 每侧在独立 cwd/import 环境执行真实 Web 编排并重定向所有输出到实验根；因私有入口变化需要观察适配时只做参数/结果无损适配，不能替换 baseline 计算模块。
   加测试确认 baseline 的产品 imports 全来自 baseline root，而非候选 `sys.path` 或已加载模块。
4. 用同一冻结比较投影核对金融结果；严格要求协议中必选 owners，无重复、遗漏、失败或缺 digest。逐 owner 首个差异可定位日期/股票/字段。
5. 实现第 4.2 节计时边界、交错配对、预算预检/timeout/所属进程树回收、日志持续排空、失败不发布 PASS；报告原始样本，不只打印一个总平均数。
6. 旧 `--capture-owners` 是小 fixture，不能改名冒充真实 Web 配对；没有 performance 样本只能金融通过。旧报告 schema 解析与新协议具名区分。

**精简验收**：`python -m pytest tests/tools/test_rewrite_acceptance_capture.py tests/tools/test_rewrite_acceptance_compare.py -q`；一个 owner、小 fixture 的完整工具自测，然后有资源时跑 L04 真输入一对。
**完成证据**：真实 Web 输入/产物合同和反例测试就绪；不在此重复采完 27 × 15 性能样本。

L05 后 G1 可用命令（这些新参数必须在本卡先实现，当前版本尚不可直接执行）：

```powershell
python tools/rewrite_acceptance.py --web-protocol <web27_protocol.json> --baseline-root <冻结旧源码目录> --candidate-root . --owners bulk_0215_rsi_reclaim --cases warm --financial-only --json-out <新报告.json>
```

### L06 — 可映射热快照与稳定索引

**文件**：`core/panel_snapshot.py`、`core/panel_native.py`、`data/market_panel.py`；需要时新增实际实现 `data/panel_hot_store.py`；测试扩展 `tests/data/test_panel_snapshot.py`、`tests/data/test_panel_native_index.py`。

1. 沿用 snapshot identity/READY/current 协议；发布 stock-major 连续 `.npy` 数组及索引 manifest，用 `mmap_mode='r'` 加载，Parquet 仍是权威存储输入。
2. 热格式包括 row space、完整股票历史边界、日期映射、必需额外列与 PIT/sidecar 身份；热视图按实际 window/universe key 复用，不能忽略过滤条件。
3. 发布只构建新版本、原子 READY，拒绝损坏/半成品/dtype 不符；重复请求不重做解码、规范化、全量 hash 或排序。
   完整校验在可信不可变版本首次发布/装载完成，命中只查封存身份；不是对可变路径永久跳过 hash。
4. 租约计数保护正在使用的映射；Windows 先解除映射再回收无租约版本，仅操作管理目录内核验过的绝对路径。

**精简验收**：`python -m pytest tests/data/test_panel_snapshot.py tests/data/test_panel_native_index.py tests/data/test_panel_native_contracts.py -q`。
**完成证据**：冷/热数组与现有加载 exact；spy 证明第二次不读 Parquet、不重新建索引；旧版本在引用释放前不被删除。

### L07 — 单进程 RuntimeHost 与统一资源预算

**文件**：新增 `app/runtime_host.py`、`app/runtime_request.py`；接 `app/backtest_session_service.py`、`runtime_lifecycle/reset.py`；新增 `tests/runtime/test_runtime_host.py`。

1. 实现版本化 `RuntimeRequest`：run id、快照租约身份、descriptor/source closure、独立 config/参数、输出政策与输出根、资源请求。
2. `RuntimeHost.run(request)` 统一持有热快照、ExecutionCache、编译计划缓存与一个资源预算 owner；session 作为真实消费者，不创建全局可变 strategy/config 单例。
3. 提供 `close/cancel/stats`；资源 reservation 必须先于分配，失败/取消走 finally 释放；热输入、缓存及所有 active/scratch 不能各自声称独占同一预算。
4. 初期同一 Host 请求串行，不急于 IPC 或并发。不同源码版本不得用共享 `importlib.reload` 替换在途策略；标准图按闭包编译，扩展按版本隔离。

**精简验收**：`python -m pytest tests/runtime/test_runtime_host.py tests/backtest/test_backtest_session_service.py tests/runtime/test_runtime_flags_isolation.py -q`。
**完成证据**：连续两请求输入复用但账户/输出不共享；预算不足明确排队/拒绝；关闭后租约、reservation 和自有进程归零。

### L08 — 节点缓存接真实 executor，验证编辑失效

**文件**：`quant_runtime/planning/execution_plan.py`、`backtest/engine_batch_cache.py`、`backtest/engines/decision_program_executor.py`、`app/runtime_host.py`。

1. 把纯节点的 `get_or_compute_node` 接到真实执行；缓存由 Host 显式注入，不创建全局第二缓存。
2. 按编译器真实参数依赖和上游 key 生成结果身份；计划改动重编译，但不把无关 plan hash 塞进全部节点 key。
3. 阈值变化重算 signal 下游；窗口变化重算指标下游；TopN/费用根据真实依赖失效，最终策略结果必须重新提交交易，不复用旧 RunResult 充数。
4. 同一请求只命中同代结果；取消/旧版本完成不污染后续请求。记录 miss reason、计算节点数、命中字节与回收量。

**精简验收**：L02 两组测试 + `tests/runtime/test_runtime_host.py`；对 L04 owner 做 G1 的 cold/warm/edit exact；两项 quick。
**完成证据**：计数证明部分重算而非只改 stats；每个变更与独立关闭缓存的完整重算 exact，opaque 默认不命中。

### L09 — 让 MemoryPlan 真正释放临时 buffer

**文件**：`quant_runtime/planning/memory_plan.py`、`quant_runtime/planning/execution_plan.py`、`quant_runtime/stores.py`；测试扩展 `tests/data/test_quant_runtime_contracts.py`。

1. 区分导出/审计/选择需要的 outputs 与内部 temporaries，use count 同时包含 alias、市场/信号消费者及验证节点。
2. 按 last use 释放真正的最后引用；不能仅 `del values` 而 FeatureStore 仍保存所有数组。
3. 缓存和请求租约持有的数组不原地复用；buffer 池只能复用独占、dtype/shape 相符的临时块，计入唯一预算。
4. 保留诊断探针取得原声明输出的能力；生产无需物化纯内部列，mandatory validation 仍执行。

**精简验收**：`python -m pytest tests/data/test_quant_runtime_contracts.py tests/data/test_panel_native_contracts.py -q`；L04 owner G1。
**完成证据**：分叉/alias 图无提前释放；live buffer 计数随 last use 下降，数值和金融结果不变。

### L10 — 有限保序融合，不重写金融公式

**文件**：`quant_runtime/planning/compiler.py`、`quant_runtime/planning/execution_plan.py`、`quant_runtime/features/kernels.py`；必要时新增 `quant_runtime/planning/fusion.py`。

1. 固定优化次序：校验 -> 按请求输出裁剪 -> 纯节点 CSE -> 缓存判断 -> 融合 -> lifetime -> 调度。
2. 首批只融合同 row space/scope 的算术、比较、布尔链；只在保持 NaN/dtype/原求值顺序时启用，不开启 fast-math/FMA 重关联。
3. rolling、递归、跨日期/截面、opaque、mandatory validation 为屏障；导出/多消费者/缓存命中节点不能被盲目内联重算。
4. 用现有 Numba 生成或复用通用执行块；编译缓存绑定实际表达式、dtype、依赖及数值版本，不生成每 owner 专用框架分支。

**精简验收**：`python -m pytest tests/data/test_quant_runtime_contracts.py tests/strategies/test_native_strategy_profiles.py -q`；fusion on/off 及缓存组合 exact。
**完成证据**：真实图减少扫描/临时分配；无法 exact 的块保留同一 executor 的未融合计划，不回旧 runtime。

### L11 — 大块任务调度与内存保护统一

**文件**：`backtest/engines/panel_wave_executor.py`、`backtest/engine_batch_support.py`、`app/runtime_host.py`、既有并行资源 owner（由上述调用定位）。

1. 任务从逐节点逐股票 future 改为同分区的执行块；stock 完整历史、完整 date/date_group、纯 row 选择合法分区。
2. 同一 Host 管理 CPU token 与 scratch reservation；进程数 × 内层线程数不超总预算，禁止每库各自默认 24 线程。
3. auto 以节点类型、行数、历史观测耗时和可用内存选择串行/适度并发；小任务串行。调度完成顺序不参与输出顺序。
4. 先比较 1/4/auto；8/24 只作为资源许可的诊断。强制请求仍经过保护，报告请求值、实际值及受限原因，不谎报实际用了 24 核。

**精简验收**：`python -m pytest tests/backtest/test_parallel_dag.py tests/backtest/test_parallel_equivalence.py tests/backtest/test_parallel_integration.py -q`；两项 quick。
**完成证据**：同图不同调度 exact；低内存拒绝/收敛；成本较大图有实际并行轨迹，吞吐与单次耗时分别报告。

### L12 — 应用、工具和 Web 先接同一个 Host

**文件**：`app/backtest_session_service.py`、`app/runtime_bootstrap_service.py`、`web/execution.py`、`web/library_runtime.py`、`tools/agent_strategy_backtest.py`、`main.py`。

1. 提取一次性的 snapshot/descriptor/编译准备和逐请求的账户/日志准备，接 `RuntimeRequest -> RuntimeHost`；CLI 嵌入式模式也用同一链。
2. Web 复用进程内 Host，不每次 reset 清掉所有热数据；清理只针对本 run 可变状态，不能清空其他活动请求。
3. 所有写入重定向独立输出根并复用既有 generation 发布；先保持正确锁范围，确认独立根后才缩小共享发布锁。
4. backtest 工具保留规定结构化产物与错误信息；取消、失败和导出失败不得被包装成正常完成。

**精简验收**：`python -m pytest tests/backtest/test_backtest_session_service.py tests/authoring/test_agent_strategy_backtest_tool.py tests/web/test_web_execution.py tests/web/test_web_session_isolation.py -q`。
**完成证据**：CLI/Web/工具轨迹都是同一 executor；相同请求金融 exact；两个 run 的 config、文件、元数据不串线。

### L13 — 本机常驻 IPC、版本与进程生命周期

**文件**：新增 `app/runtime_transport.py`；`app/runtime_host.py`、`app/runtime_request.py`、`main.py`、`tools/codex_strategy.py`、`runtime_lifecycle/reset.py`。

1. 使用标准库本机 socket + 版本化长度界定 JSON 消息，限定 loopback、每实例随机凭据、消息大小与超时；不对外监听、不接收任意 pickle。
2. 请求只传身份/配置/路径/小参数，大数组由 Host 内热存储/句柄持有；结果经既有产物读取合同返回，不能通过 IPC 来回复制整张面板。
3. 先实现 connect/status/run/cancel/shutdown，再加入隐藏按需启动与空闲退出；启动成本纳入 cold，不安装系统服务。
4. 源码/协议/依赖版本不兼容明确重启或拒绝；活动请求租用旧版本，禁止热 reload 污染；只管理自己创建的进程。
5. 服务未可用时允许显式选择同一个 Host 的嵌入式执行模式并记录口径；错误不静默回旧实现。默认选择在 L20 切换。

**精简验收**：L07/L12 测试 + 新增 `tests/test_runtime_transport.py` 的版本、鉴权、消息边界、取消/崩溃/退出测试；两项 quick。
**完成证据**：两个独立 CLI 调用复用数据；清晰观测一次启动、两次账户执行和两份独立产物，Windows 无残留 helper。

### L14 — 完整作者 API、脚手架、工具和写作合同

**文件**：`strategies/api.py`、`strategies/authoring/`、`strategies/authoring/skeletons/`、`strategies/templates/`、`strategies/static_check.py`、`tools/_support/`、`tools/codex_strategy.py`。

1. rule/factor/panel 三种作者入口都 lower 到同一共享计划，保留作者表达能力；PARAMS/依赖、市场/择时/板块/额外字段/风控/目标权重去向明确。
2. `scaffold/check/compile/explain/backtest/capabilities` 六个 canonical 命令同步版本化接口、明确错误和结构化输出，不能删掉命令掩盖迁移问题。
3. 自定义 typed kernel 声明完整输入/数值/纯度/源码闭包；opaque 仅为具名能力保留，明确屏障限制，不鼓励 LLM 全部写 opaque。
4. 更新 `strategies/API.md`、模板能力文档、`.agents/skills/strategy-research/SKILL.md` 和需要的工具/使用文档；迁移是等价重写，不是按收益改良策略。
5. 同步现有作者测试而非删除，增加每种 scaffold -> compile/explain -> offline backtest 的最小闭环；保留完整作者门禁在 L21 执行。

**精简验收**：`python -m pytest tests/authoring/test_codex_strategy_runtime.py tests/authoring/test_strategy_authoring.py tests/authoring/test_strategy_static_check_entrypoints.py tests/authoring/test_strategy_template_examples.py -q`。
**完成证据**：六命令与三 profile 专项覆盖、20 项既有能力迁移表无丢项；完整 `llm_authoring_gate` 状态明确为待最终验收，不冒称替代通过。

### L15–L18 — 分四组迁移 27 个 Web owner

**文件**：仅当前组 `web/strategy_library/<owner>/strategy.py`、关联源码身份/描述文件、`tests/web/test_web_strategy_panel_migration.py`；公共原语缺口回到 L03/L10/L14 owner 修复。

每个 owner 都执行：读旧模块与 config -> 等价改写共享图/typed kernel -> compile/explain 检查路径 -> G1 exact -> 更新进度。
不修改 `config.ini` 的金融参数、日期、股票池、费用或引擎；接口字段迁移必须提供无损映射。Web 独立拥有源码，不 import 根策略库代替。
源码变化应更新相关描述 hash/版本，但不能直接把旧 current generation 标成新源码产物；候选验收产物仍写实验目录。
不要求每个 owner 都手写相同代码；已完成的 L04 owner 只补复核，不重复重构。

| 任务 | owner 集合（前缀未省略） |
| --- | --- |
| L15 / A，5 个 | `bulk_0215_rsi_reclaim`、`bulk_0312_rsi_reclaim`、`bulk_0315_rsi_reclaim`、`bulk_0316_rsi_reclaim`、`codex_2021_now_star_chinext_3x2` |
| L16 / B，8 个 | `codex_2021_now_breadth_rotation_leaders_3x2`、`codex_2021_now_breadth_thrust_leaders_3x2`、`codex_2021_now_deep_gap_reversal_3x2`、`codex_2021_now_dormant_range_breakout_3x2`、`codex_2021_now_dual_horizon_restart_3x2`、`codex_2021_now_failed_floor_reclaim_3x2`、`codex_2021_now_gap_repair_impulse_3x2`、`codex_2021_now_growth_acceptance_3x2` |
| L17 / C，7 个 | `codex_2021_now_growth_pullback_rebound_3x2`、`codex_2021_now_index_confirmed_acceleration_3x2`、`codex_2021_now_intraday_repair_reclaim_3x2`、`codex_2021_now_opening_gap_rejection_3x2`、`codex_2021_now_post_burst_flag_reclaim_3x2`、`codex_2021_now_trend_pullback_reentry_3x2`、`codex_2024_2025_shock_reclaim_confirm` |
| L18 / D，7 个 | `codex_2024_2026_qualified_reclaim_chase`、`codex_2024_now_ret400_win55_2x2`、`codex_chase_dd_control_breakout`、`codex_chase_momentum_breakout`、`codex_focus_medium_frontier_ge2`、`codex_fresh_accel_chase_breakout`、`codex_post_burst_quiet_reclaim` |

**每组精简验收**：`python -m pytest tests/web/test_web_strategy_panel_migration.py -q -k '<本组 owner 的 or 表达式>'`；L05 CLI 的 `--owners` 只列本组，G1 真实金融对照。
**L18 集成验收**：全文件 migration 测试、两项 quick，然后 G2 全 27 个真实结果与性能：

```powershell
python tools/rewrite_acceptance.py --web-protocol <web27_protocol.json> --baseline-root <冻结旧源码目录> --candidate-root . --cases cold warm --paired-runs 3 --json-out <新目录/web27_g2.json>
```

**完成证据**：27/27 语义 ID 一一对应；每项 exact/performance 状态独立列出。不能因为 26 项通过把第 27 项忽略。

### L19 — 收掉其他旧调用方，保留全部能力

**文件**：`strategy_library/` 其余活动 owner、`strategies/templates/`、`tools/` 和 `app/` 中旧计划调用者；定位用 `rg`，不全仓重写。

1. 用 L00 的 75-owner 清单减去 27 Web，迁移其余 48 个 owner（开始执行时重新核对集合）；每小批最多 5 个，不要求 48 个真实长窗性能实验。
2. 分别迁移 panel、single、fixed-rebalance；20 项 capability 都有可运行新合同去向。因子作者 profile 保留，但不新增因子 evaluate/交易产品入口。
3. 根策略和 Web 可以共享框架原语，不改变两者源码所有权；不把其余 48 个 owner 静默删除或长期留旧 runtime。
4. 小批运行相应 fixture/目标回测；依赖共享 IR 的 factor runtime 做合同回归，避免策略迁移破坏现有只读因子面。

**精简验收**：按模式选 `tests/test_offline_smoke.py`、`tests/data/test_panel_native_fixed_rebalance_parity.py`、`tests/data/test_quant_runtime_contracts.py`、`tests/factors/test_codex_factor_runtime.py`；27-Web fixture 回归确认公共修改无漂移。
**完成证据**：全部活动 owner 可加载并通过对应合同；27 策略是本轮真实金融/性能验收集，不等于允许删其他策略能力。

### L20 — 删除旧生产计算路径并切换默认入口

**文件**：`strategies/protocol.py`、`strategies/feature_graph.py`、`backtest/engines/decision_program_executor.py`、`backtest/engines/panel_wave_executor.py`、`backtest/engine_batch_cache.py`、`core/caching/plan_cache.py`、`app/`。

1. 确认 L15–L19 迁移清单无消费者后，移除加载期旧图转换、旧 hook 计算分支、重复调度和 feature/signal 整段缓存写入口；必要稳定公共导出可指向同一新实现。
2. 不删除五个交易 preset，也不把 `legacy` engine 名称误判为旧计算 fallback。保留的是交易语义，不是两套计算架构。
3. CLI/Web/工具默认使用同一 Host；测试覆盖显式嵌入式与本机服务模式，源码/协议版本不支持时清楚报错。
4. 更新 `CURRENT_ARCHITECTURE.md`、README、API、工具/验证文档及 inventory；只写已实现事实。记录基于完整旧源码/配置的部署回切步骤，不内置旧引擎异常 fallback。
5. 运行全 27 fixture、两项 quick；L18 后若公共计算/发布/配置变化，对最终源码补 G2。可以复用同身份证据，不能引用切换前报告冒充最终版。

**精简验收**：`python -m pytest tests/architecture/test_retired_panel_paths.py tests/architecture/test_import_boundaries.py tests/web/test_web_strategy_panel_migration.py tests/test_runtime_transport.py -q`；G2。
**完成证据**：真实入口只有一套计划/执行器/预算/发布链，旧路径搜索有明确消除记录，27 owner 未退化；状态为 `CODE_COMPLETE_PENDING_FULL_GATE`。

### L21 — 最后集中全量门禁与完整验收

**前提**：代码/模板/工具/策略和调用方全部迁移，L20 清理完成；固定待验候选的源码闭包，验收期间不继续改代码。

```powershell
python tools/verify_changed.py
python tools/llm_authoring_gate.py
python tools/full_quality_gate.py --profile full --gate-set all --include-web-build --include-topn-slice --json-out <新目录/full_quality_gate.json>
python tools/rewrite_acceptance.py --web-protocol <web27_protocol.json> --baseline-root <冻结旧源码目录> --candidate-root . --cases cold warm --paired-runs 15 --json-out <新目录/web27_final.json>
```

1. 全量门禁必须实际覆盖全测试、coverage、渐进类型、导入/结构、前端单测/构建、作者三 profile/六命令/结构化产物/offline 链，以及 required/additional 的适用正式检查。
   先检查 gate plan，未包含的正式项目单独补跑；完整作者门禁不加 skip 参数，不用单个 compile/backtest 代替。
2. 补 EDIT 的定向失效/重算 exact、五引擎边界、常驻取消/源码更新/快照切换/内存压力测试；按正式性能协议验证，quick 不充数。
3. TopN/外部数据缺输入时补正确固定产物，不能造成功记录；没有可信外部证据保留正式 deferred 分类，不能宣称完整验收全部通过。
4. 失败先修本次引入的根因；不降低覆盖率、复杂度、性能或因果性要求。修复后重跑受影响验证；最后成功报告必须绑定最终源码身份。
5. 保存 27 逐项金融/performance 结果、协议/input/source hash、原始配对样本、进程树资源、全量门禁日志和回切说明。
   验证不会覆盖用户 Web current；若需要真正重新发布策略产物，走既有发布流程并保留旧 generation。
6. 最终关闭本轮临时精简规则，更新进度表和 AGENTS 中该段状态；完整检查未通过只报告剩余项，不能把“代码写完”标为重构完成。

**最终接受**：27 个 Web 策略结果 exact、逐项真实性能不下降、资源保护有效、作者能力/既有引擎无丢失、单一新执行链、全量门禁完成。
不要求 24 核持续满载或预设加速倍数；如果只获得很小收益，应如实交付测量结果，不再以旧 R3 闸门否定已授权的实现。

## 6. 断点交接与进度表

一次交接最多保留一个 `IN_PROGRESS` 任务。状态使用 `TODO / IN_PROGRESS / CODE_DONE / VERIFIED / DEFERRED_RESOURCE / BLOCKED`；
代码完成与验证状态分开，资源暂缓不是跳过检查。记录如下六项，不贴大段日志，不每轮重抄整份计划：

```text
任务：Lxx；代码状态：...；验证状态：...
实际变更：文件 + 主要函数
验证：完整命令；退出码；passed/failed；证据路径
27-owner：本轮覆盖 ID；exact 状态；性能状态（未测则直写未测）
未完成/阻塞：具体原因和可继续的独立任务
下一步：Lxx，先读文件/函数；不需要重复的已测内容
```

| 任务 | 代码状态 | 验证/交接 |
| --- | --- | --- |
| L00 | CODE_DONE / VERIFIED | 已核验旧只读冻结并生成新的 Web27 协议；27-owner exact/性能仍未测 |
| L01–L02 | L01/L02 CODE_DONE / VERIFIED | 节点身份、single-flight、有界回收和失效代号已接通 |
| L03 | CODE_DONE / VERIFIED | 共享 IR、ParamRef 依赖收集、descriptor loading-boundary lower 已接通；27-owner exact/性能仍未测 |
| L04 | CODE_DONE / VERIFIED | `bulk_0215_rsi_reclaim` 已进入共享 feature executor；fixture exact 通过；27-owner 真实 exact/性能仍未测 |
| L05 | CODE_DONE / VERIFIED | Web27 protocol runner、金融-only/owner/case 选择、隔离/资源/失败合同与首差定位已就绪；真实输入因内存预算 DEFERRED_RESOURCE |
| L06 | CODE_DONE / VERIFIED | stock-major mmap 热快照、稳定索引、sidecar 发布与 lease 回收已接通；27-owner 真实 exact/性能仍未测 |
| L07 | CODE_DONE / VERIFIED | 版本化 RuntimeRequest、串行 RuntimeHost、统一预算、租约/缓存失败关闭清理已接通；27-owner 真实 exact/性能仍未测 |
| L08 | CODE_DONE / VERIFIED | 节点缓存已接入真实 executor；cold/warm/edit 与独立重算 exact；真实 Web 输入仍因资源预算暂缓 |
| L09 | CODE_DONE / VERIFIED | MemoryPlan 按最后真实消费者释放临时 buffer；alias/请求输出保留；L04 owner exact 通过 |
| L10 | CODE_DONE / VERIFIED | 同 row-space/scope 安全链有限保序融合；rolling/opaque/导出分叉/缓存为屏障，on/off/cache exact |
| L11 | CODE_DONE / VERIFIED | 大块任务调度与内存保护统一；真实 Web 27-owner exact/性能仍因资源暂缓 |
| L12 | CODE_DONE / VERIFIED | 应用、工具和 Web 先接同一个 Host；真实 Web 27-owner exact/性能仍因资源暂缓 |
| L13 | CODE_DONE / VERIFIED | 本机 loopback IPC、版本/鉴权/消息边界、取消/退出；两项 quick 通过 |
| L14 | CODE_DONE / VERIFIED | 三 profile、六命令作者合同、结构化 scaffold/check/compile、offline 链；完整门禁通过 |
| L15 | CODE_DONE / VERIFIED | Web A 组 5 个 owner 进入 shared plan；fixture/shared executor exact |
| L16 | CODE_DONE / VERIFIED | Web B 组 8 个 owner；fixture/shared executor exact；正式 Web27 exact/performance 仍待资源 |
| L17 | CODE_DONE / VERIFIED | Web C 组 7 个 owner；fixture/shared executor exact；正式 Web27 exact/performance 仍待资源 |
| L18 | CODE_DONE / VERIFIED | Web D 组 7 个 owner、全文件 migration 与两项 quick 已通过；首次全 27 G2 因内存预算 `DEFERRED_RESOURCE` |
| L19 | CODE_DONE / VERIFIED | 46 个 root panel owner 已迁移；single/fixed owner 及 typed mode contract 已接通；Web27 真实 exact/performance 仍为 `DEFERRED_RESOURCE` / `NOT_MEASURED` |
| L20 | CODE_COMPLETE_PENDING_FULL_GATE / VERIFIED | 生产入口已收口到 descriptor-owned shared plan、节点缓存和统一 Host；定向门禁通过；最终 Web27 G2 因资源预检 `DEFERRED_RESOURCE` |
| L21 | CODE_COMPLETE / FULL_GATE_PASS | `full/all` 32 步骤、全量 V1、coverage/type/frontend/release/perf/TopN 均通过；Web27 正式 exact/performance 仍为 `DEFERRED_RESOURCE` / `NOT_MEASURED` |

### L00 交接记录（2026-09-09）

任务：L00；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：新增 `tools/build_web27_protocol.py`，复用 `strategy_backtest_smoke` 的 Web discovery、
`web.library_runtime` 使用的有效窗口解析链和 R0 冻结 manifest；同步登记
`config/change-impact.json`、`config/module_inventory.json`、`tools/INDEX.md`。新输出目录为
`output/tools/resident_luna_20260909_l00_001/`，使用独占写入，未触碰 R0 冻结目录、行情文件或 Web current generation。

验证：`python tools/build_web27_protocol.py --output-dir output/tools/resident_luna_20260909_l00_001`
退出码 0；协议生成 27 个唯一 ID、`1441/1441` 源文件 hash、`4/4` 冻结输入 hash，
sidecar 声明的 Parquet hash 一致，`pending_inputs=0`。`python -m ruff check tools/build_web27_protocol.py`
通过；`python -m pytest tests/web/test_web_strategy_panel_migration.py -q -k inventory`
为 `1 passed, 103 deselected`；`python tools/verify_changed.py` 退出码 0（仅规划验证，未加 `--execute`）。
证据：`output/tools/resident_luna_20260909_l00_001/web27_protocol.json`，SHA-256
`32e3d614a317dd18052e44098c570fe926a60ac4725851cfafae8b73cae31b09`。

27-owner：本轮覆盖全部 27 个 Web ID；金融 exact 状态：未测；性能状态：`NOT_MEASURED`。

未完成/阻塞：L00 不执行真实回测、配对性能或 G2；当前没有缺失冻结输入。协议保留旧/当前模块、
配置与有效窗口、输入/sidecar hash、依赖、数值口径和资源保护约束，供后续任务重放。

下一步：L01；先读 `core/caching/plan_cache.py`、`quant_runtime/planning/__init__.py`、
`quant_runtime/features/graph.py` 及 `tests/backtest/test_plan_cache.py`、`tests/data/test_quant_runtime_contracts.py`，
实现 `NodeCacheKey` 的公开合同；不重复 L00 的冻结核验。

### L01 交接记录（2026-09-09）

任务：L01；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：`core/caching/plan_cache.py` 新增冻结且可哈希的 `NodeCacheKey`、递归 identity
规范化、schema version 和完整 `to_dict/digest`；`core/caching/__init__.py` 与
`quant_runtime/planning/__init__.py` 接通公开导出；`tests/backtest/test_plan_cache.py` 增加字段变化、
字典顺序、递归冻结、缺失 PIT/窗口/参数摘要反例。接口要求显式 snapshot、PIT、sidecar、row-space、
window、operation version、parameter digest、source closure、upstream digest、numeric semantics
和 output schema，未声明/缺失身份不能形成缓存 key。

验证：`python -m ruff check core/caching/__init__.py core/caching/plan_cache.py
quant_runtime/planning/__init__.py tests/backtest/test_execution_cache_nodes.py tests/backtest/test_plan_cache.py`
通过；`python -m pytest tests/backtest/test_plan_cache.py tests/data/test_quant_runtime_contracts.py -q`
为 `32 passed`；`python tools/verify_changed.py` 退出码 0（仅规划验证，未加 `--execute`）。
节点缓存的完整测试文件已能解析 `NodeCacheKey`，但其 `ExecutionCache` 节点 API 属于 L02，
本卡不把该文件的整体执行状态标为通过。

27-owner：本轮未改变 Web 策略；金融 exact 状态：沿用 L00 的未测；性能状态：`NOT_MEASURED`。

未完成/阻塞：尚未提供节点存取、single-flight、失效代号或边界统计；这些是 L02 的实现内容。

下一步：L02；先读 `core/caching/plan_cache.py` 的 `ExecutionCache`、
`tests/backtest/test_execution_cache_nodes.py` 和 `tests/backtest/test_plan_cache.py` 的现有 feature/signal 缓存调用，
实现有界节点缓存与 single-flight；保留现有 feature/signal 接口。

### L02 交接记录（2026-09-09）

任务：L02；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：扩展 `core/caching/plan_cache.py::ExecutionCache`，新增
`max_node_entries`、`max_node_bytes`、`get_node`、`get_or_compute_node`、`invalidate_nodes`，
以及 node hit/miss/wait/failure/invalidation/eviction/reclaim/bytes/in-flight 统计；节点结果递归复制，
数组只读、mapping 只读。工厂在锁外运行；每个 key generation 独立 single-flight；失效中的旧代结果
可以返回给原调用者但不会覆盖新代；异常会唤醒等待者、清理 in-flight 且不发布失败结果。
现有 feature/signal cache 接口和统计保留。

验证：`python -m ruff check core/caching/plan_cache.py tests/backtest/test_plan_cache.py
tests/backtest/test_execution_cache_nodes.py` 通过；`python -m pytest tests/backtest/test_execution_cache_nodes.py
tests/backtest/test_plan_cache.py tests/data/test_quant_runtime_contracts.py -q` 为 `38 passed`；
`python tools/verify_changed.py` 退出码 0（仅规划验证，未加 `--execute`）。

27-owner：本轮未改变 Web 策略；金融 exact 状态：沿用 L00 的未测；性能状态：`NOT_MEASURED`。

未完成/阻塞：节点缓存尚未接入真实 quant executor 或跨请求 RuntimeHost，尚未做 G1 cold/warm/edit
金融对照；字节预算默认值需在 L07 的统一资源预算中接管。

下一步：L03；先读 `quant_runtime/features/graph.py`、`quant_runtime/planning/compiler.py`、
`quant_runtime/planning/execution_plan.py`、`strategies/protocol.py` 的 plan 合同和对应测试，
实现共享 IR 与 `ParamRef` 依赖收集；不在本卡接 executor。

### L03 交接记录（2026-09-09）

任务：L03；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：`quant_runtime/features/graph.py` 扩展共享 `FeatureNodeSpec`，增加 row-space、
tie/reduction、observation time、purity、scratch、export 和 output-stage 合同；新增受限
`ParamRef`、递归依赖收集/解析、图冻结与 explain 序列化。`FeatureCompiler` 保留节点参数依赖，
支持编译期参数解析；`CompiledFeaturePlan` 暴露 parameter dependencies 和 explain 产物。
`strategies/protocol.py` 新增版本化 `SharedStrategyPlan` 与四段
feature/market/raw-signal/selection 输出边界；`strategies/plan_lowering.py` 在 descriptor 加载边界
把旧作者图 lower 到共享编译计划，登记 extension、exit owner 和 `fallback_allowed=false`。
`strategies/descriptor.py` 是模块加载时的唯一接入点；旧图字段仍供迁移期消费者读取，未在 executor
异常时增加旧路径 fallback。single 与 fixed-rebalance 通过具名 shared plan mode 保留。
同步公开 API 导出并补充 quant runtime、策略 descriptor 和边界合同测试。

验证：`python -m ruff check quant_runtime/features/graph.py quant_runtime/features/__init__.py
quant_runtime/planning/__init__.py quant_runtime/planning/compiler.py quant_runtime/planning/execution_plan.py
quant_runtime/__init__.py strategies/protocol.py strategies/feature_graph.py strategies/descriptor.py
strategies/plan_lowering.py strategies/api.py tests/data/test_quant_runtime_contracts.py
tests/strategies/test_strategy_runtime_parameters.py` 通过；`python -m pytest
tests/data/test_quant_runtime_contracts.py tests/strategies/test_strategy_runtime_parameters.py
tests/strategies/test_strategy_panel_contract_inventory.py -q` 为 `93 passed`；其中活动策略 descriptor 加载为
`80 passed`。`python -m pytest tests/data/test_quant_runtime_contracts.py tests/strategies/test_strategy_runtime_parameters.py
tests/architecture/test_import_boundaries.py -q` 为 `31 passed`；`python tools/verify_changed.py` 退出码 0，
未使用 `--execute`；`git diff --check` 仅报告既有 CRLF 转换提示，无 whitespace 错误。

证据：每个共享小图的 `CompiledFeaturePlan.explain()` 输出真实节点、字段合同和
`parameter_dependencies`；descriptor 产物的 `SharedStrategyPlan.transition` 记录
`descriptor_loading -> quant_runtime.planning` 且 `fallback_allowed=false`。

27-owner：本轮未改变策略金融源码；金融 exact 状态：未测；性能状态：`NOT_MEASURED`。

未完成/阻塞：共享计划尚未接入 L04 的真实 Web executor，尚未执行 G1/G2 金融 exact 或性能配对；
完整作者门禁、全量质量和发布验收按 L21 集中执行。当前无资源阻塞，离线合同验证已完成。

下一步：L04；先读 `backtest/engines/decision_program_executor.py`、
`quant_runtime/planning/execution_plan.py`、`quant_runtime/features/kernels.py` 和
`web/strategy_library/bulk_0215_rsi_reclaim/strategy.py`，接通第一个真实 Web vertical slice；
保留 RSI 公式、阈值、排序和原有窗口/股票池，不重复 L03 的 descriptor 与 IR 合同测试。

### L04 交接记录（2026-09-09）

任务：L04；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：`quant_runtime/features/kernels.py` 新增 `ArrayBatchKernel` 和只读
`ArrayPanelView`；`quant_runtime/planning/execution_plan.py` 在同一计划执行中复用多输出
kernel 结果；`quant_runtime/stores.py::BaseColumnStore.borrowed` 接入已封存 PricePanel
数组而不复制原始输入。`strategies/plan_lowering.py` 将旧 native 多输出 feature kernel
lower 为共享 batch kernel；`quant_runtime/planning/compiler.py` 保留 batch kernel 的每个
输出节点，同时由执行器按 kernel identity 单次计算。`backtest/engines/decision_program_executor.py`
增加显式 `Strategy.USE_SHARED_FEATURE_PLAN` 迁移选路、PricePanel 到 RowSpace/BaseColumnStore
只读适配、共享 feature 节点计数和阶段计时；未增加异常 fallback。`bulk_0215_rsi_reclaim`
仅新增该类属性开关，未改 RSI 公式、参数、阈值、排序或配置。新增迁移测试覆盖真实 executor
路径和旧 hook 的 feature/raw signal exact。

验证：`python -m ruff check quant_runtime/planning/compiler.py
tests/web/test_web_strategy_panel_migration.py web/strategy_library/bulk_0215_rsi_reclaim/strategy.py
backtest/engines/decision_program_executor.py quant_runtime/features/kernels.py
quant_runtime/planning/execution_plan.py quant_runtime/stores.py strategies/plan_lowering.py`
通过；`python -m pytest tests/web/test_web_strategy_panel_migration.py -q -k bulk_0215`
退出码 0，为 `4 passed, 101 deselected`；`python -m pytest
tests/data/test_quant_runtime_contracts.py tests/strategies/test_strategy_runtime_parameters.py -q` 为
`13 passed`；`python tests/test_offline_smoke.py` 退出码 0。直接调用
`DecisionProgramExecutor` 的 540 行 fixture 报告 `feature_execution_path=shared`、10 个
共享节点、10 个 feature 输出，买卖 raw signal 与旧 hook exact；两项
`--quick` smoke 均退出码 0，未读取或更新 canonical performance baseline；最近证据为
`output/tools/perf_smoke/perf_smoke_20260909_111700_346784.json`。`python tools/verify_changed.py`
退出码 0，未使用 `--execute`。

27-owner：本轮覆盖 `bulk_0215_rsi_reclaim`；fixture 金融 exact：通过；真实 Web 输入
全链路 exact：未测；逐 owner 性能：`NOT_MEASURED`。其余 26 个 owner 尚未迁移。

未完成/阻塞：尚未实现 L05 的独立 Web27 小型配对工具，尚未执行真实输入/性能配对；没有
资源阻塞，离线和 fixture 路径可继续推进。L04 quick 仅验证测量链，不作为性能非回退证明。

下一步：L05；先读 `tools/` 中现有 rewrite/capture/compare 入口、L00 生成的 Web27 协议和
`tests/tools/test_rewrite_acceptance_capture.py`、`tests/tools/test_rewrite_acceptance_compare.py`，补齐
真实 Web 产物合同、首个差异定位、金融-only 与资源/失败状态，不重复 L04 的 executor 迁移。

### L05 交接记录（2026-09-09）

任务：L05；代码状态：`CODE_DONE`；验证状态：`VERIFIED`，真实 Web 样本：`DEFERRED_RESOURCE`

实际变更：`tools/rewrite_acceptance.py` 新增 `--web-protocol`、`--baseline-root`、
`--candidate-root`、`--owners`、`--cases cold warm edit` 和 `--financial-only`；旧
`--capture-owners` 继续使用本地 fixture，未改名冒充真实 Web。`tools/rewrite_acceptance_capture.py`
新增冻结协议校验、稳定 owner 选择、baseline/candidate 独立 source root staging、worker
import 隔离记录、冻结输入 hash 校验、COLD/WARM warmup、EDIT 未配置显式标记、交错 A/B
样本、进程树 RSS/working-set/USS、可用内存预算、timeout、所属进程树回收、stdout/stderr
持续排空、独立实验输出和原始样本保存。失败不会被 finally 覆盖，也不会发布 PASS；报告将
`completed`、稳定 `no_signal`、失败和资源暂缓分开。`tools/rewrite_acceptance_compare.py`
支持旧报告和具名 Web 报告 schema，严格校验 owner/case 集合、digest 稳定性和样本完整性，
并在金融差异中补充首个日期、股票和字段位置。`tools/INDEX.md` 同步入口说明；新增
`tests/tools/test_rewrite_acceptance_capture.py`、`tests/tools/test_rewrite_acceptance_compare.py` 覆盖
选择重复、交错顺序、financial-only 原始样本、no_signal、失败和首差定位。

验证：`ruff check tools/rewrite_acceptance.py tools/rewrite_acceptance_capture.py
tools/rewrite_acceptance_compare.py tests/tools/test_rewrite_acceptance_capture.py
tests/tools/test_rewrite_acceptance_compare.py` 通过；`python -m pytest
tests/tools/test_rewrite_acceptance_capture.py tests/tools/test_rewrite_acceptance_compare.py
tests/backtest/test_plan_cache.py -q` 为 `31 passed`。真实命令：
`python tools/rewrite_acceptance.py --web-protocol output/tools/resident_luna_20260909_l00_001/web27_protocol.json
--baseline-root output/tools/resident_runtime_r0_20260909/baseline_source --candidate-root .
--owners bulk_0215_rsi_reclaim --cases warm --financial-only --json-out
output/tools/resident_luna_20260909_l05_001/web27_bulk0215_financial_only.json`；退出码 1，
报告状态 `INCONCLUSIVE`，baseline/candidate 两侧均为 `deferred_resource`，因为运行时可用内存
约 `0.27 GiB`，低于协议 `4.5 GiB` 起始预算。没有缩小正式窗口、股票池或输入，也没有将暂缓
标为通过。证据：`output/tools/resident_luna_20260909_l05_001/web27_bulk0215_financial_only.json`
及其独立 `*_samples/` 日志/样本目录。

27-owner：本轮真实协议命令选择 `web:bulk_0215_rsi_reclaim`；金融 exact：`DEFERRED_RESOURCE`；
性能：未测。L05 mock worker 完整合同测试通过；其余 26 个 owner 未运行。

未完成/阻塞：缺内存导致真实 Web 输入暂缓；真实 COLD/WARM/EDIT exact 和性能配对保留到有资源
时的 G2/G3。代码、协议校验、失败/资源状态和离线合同已完成；没有关闭内存保护或绕过预算。

下一步：L06；先读 `core/panel_snapshot.py`、`core/panel_native.py`、`data/market_panel.py`
和对应 panel snapshot/index 合同测试，实现可映射的 stock-major 热快照与稳定索引；不重复
L05 的配对工具合同测试。

### L06 交接记录（2026-09-09）

任务：L06；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：`core/panel_native.py` 新增已封存 positional index 的直接恢复合同和
`PricePanel.from_mapped_arrays`，保留 NumPy memmap 类型、只读性、stock-major 行空间、完整
股票边界、date mapping 与 next-row 不变量，不调用旧 `PanelIndex.build` 重建索引。
`data/panel_hot_store.py` 新增真实的 `PanelHotStore`、`.npy` stock-major 连续数组、索引
manifest、READY/current 原子发布、窗口/股票池/PIT/sidecar identity、源 mutation marker、
`mmap_mode="r"` 只读加载、lease 文件和受管目录回收；冷建仍通过现有 Parquet reader/contract，
Parquet 继续是权威输入。`data/market_panel.py` 和 `data/__init__.py` 接通显式 hot facade，
`config/models.py`、`config/sections_runtime.py`、`config/config_cache.py` 和三份示例配置登记
可选 `hot_root`。`core/panel_snapshot.py` 在已有 READY/current 协议中复制并校验声明的
`stock_basic.csv`、`trade_calendar.csv` sidecar。新增 `tests/data/test_panel_hot_store.py` 覆盖冷/热
exact、额外列、窗口/股票池 key、损坏/租约、warm 不读 Parquet/不重建索引和 snapshot root。

验证：`python -m pytest tests/data/test_panel_snapshot.py tests/data/test_panel_native_index.py
tests/data/test_panel_native_contracts.py tests/data/test_panel_hot_store.py -q` 为 `29 passed`；
`python -m pytest tests/data/test_market_panel.py tests/data/test_market_panel_contract_matrix.py
tests/config/test_config_sections.py tests/config/test_config_validation.py tests/architecture/test_import_boundaries.py -q`
为 `117 passed`；panel-native 选择/行情/组合/分区回归为 `53 passed`；相关 Ruff 通过；
`python tests/test_offline_smoke.py` 通过；`python tools/perf_smoke.py --quick` 和
`python tools/hotpath_smoke.py --quick` 均通过且未读取或更新 canonical baseline；`git diff --check`
无 whitespace 错误。L06 G0 的最终 `python tools/verify_changed.py` 在本记录更新后重跑。

证据：新增热存储合同测试及现有 snapshot/index/market/config/import 回归；quick perf 产物为
`output/tools/perf_smoke/perf_smoke_20260909_123752_149193.json`。未触碰原行情、冻结基线或
Web current generation。

27-owner：本卡未改变策略金融源码；金融 exact 状态：沿用 L05，真实输入因资源不足仍为
`DEFERRED_RESOURCE`；逐 owner 性能：`NOT_MEASURED`。

未完成/阻塞：L05 的真实 Web 配对仍受运行时可用内存约 `0.27 GiB` 小于协议 `4.5 GiB`
起始预算的限制，不能标记通过；27-owner G1/G2、RuntimeHost、节点缓存真实 executor 接线
和 L09 以后工作仍未完成。L06 未关闭任何内存保护；热格式在运行时宿主接管统一预算前仅提供
显式可复用存储与 lease，不宣称端到端性能收益。

下一步：L07；先读 `app/backtest_session_service.py`、`runtime_lifecycle/reset.py`、配置/会话
生命周期边界和 `tests/backtest/test_backtest_session_service.py`、`tests/runtime/test_runtime_flags_isolation.py`，
实现版本化 `RuntimeRequest`、单进程 `RuntimeHost` 与统一 reservation/lease close 合同；不重复
L06 的热数组和索引验证。

### L07 交接记录（2026-09-09）

任务：L07；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：新增 `app/runtime_request.py`，实现 schema version 1 的 `RuntimeRequest`、
`ResourceRequest`、快照/descriptor/source-closure/参数/输出根身份和不可变参数投影；新增
`app/runtime_host.py`，实现串行 `RuntimeHost.run/cancel/close/stats`、统一
`ResourceBudget` reservation、常驻输入/缓存持有、`ExecutionCache` owner、有限 compiled-plan
cache、显式 snapshot lease provider 和 cooperative cancellation。reservation 在打开热输入、
解析计划和填充缓存前建立；失败、取消和关闭清理租约、计划缓存、ExecutionCache 与预算持有。
宿主不缓存可变 strategy/account，也不通过共享 `importlib.reload` 替换在途版本。
`app/backtest_session_service.py` 增加可选 RuntimeHost 消费入口；Host 请求为会话传入独立
RuntimeContext、run id、output root 和 ExecutionCache，已有无 Host 调用保持原行为。
`app/runtime_bootstrap_service.py` 支持请求 run id/output root 和 Host 路径禁用模块 reload；
`runtime_lifecycle/reset.py` 新增宿主资源清理边界 `reset_runtime_resources`；`app/runtime.py`
登记请求/资源上下文。新增 `tests/runtime/test_runtime_host.py` 覆盖跨请求输入/计划复用与账户/输出隔离、
预算不足先拒绝、失败/取消释放、关闭归零和请求参数冻结。

验证：`python -m ruff check app/runtime_request.py app/runtime_host.py app/runtime.py
app/runtime_bootstrap_service.py app/backtest_session_service.py runtime_lifecycle/reset.py
tests/runtime/test_runtime_host.py` 通过；`python -m pytest tests/runtime/test_runtime_host.py
tests/backtest/test_backtest_session_service.py tests/runtime/test_runtime_flags_isolation.py tests/runtime/test_runtime_reset.py
tests/runtime/test_runtime_bootstrap_service.py -q` 为 `33 passed`；`python -m pytest
tests/architecture/test_import_boundaries.py -q` 为 `18 passed`；`git diff --check` 无 whitespace 错误；
补充 `python tests/test_offline_smoke.py` 通过，以及入口/会话回归 `44 passed`；
`python tools/verify_changed.py` 未使用 `--execute`，当前改动路由可解析。未运行 L08/L12 集成点
quick smoke，符合计划的集成点节奏。

证据：`tests/runtime/test_runtime_host.py` 的 budget/lease/cache 统计断言；宿主关闭后
`used_memory_bytes=0`、snapshot lease 数为 0、ExecutionCache 和 compiled-plan cache 均清空；
现有 session/bootstrap/reset/import 回归保持通过。未触碰原行情、冻结基线或 Web current
generation。

27-owner：本卡未改变策略金融源码；金融 exact 状态：沿用 L05/L06，真实输入因资源不足仍为
`DEFERRED_RESOURCE`；逐 owner 性能：`NOT_MEASURED`。

未完成/阻塞：L05 的真实 Web 配对仍受运行时可用内存约 `0.27 GiB` 小于协议 `4.5 GiB`
起始预算限制；L08 尚未把节点缓存接入真实 executor，也未做 bulk 的 cold/warm/edit G1 对照。
预算默认保护和失败清理已通过离线合同，未关闭现有内存保护；完整作者门禁、全量质量和发布验收
仍集中到 L21。

下一步：L08；先读 `quant_runtime/planning/execution_plan.py`、`backtest/engine_batch_cache.py`、
`backtest/engines/decision_program_executor.py` 和 `app/runtime_host.py`，把 Host 显式缓存接到
真实纯节点执行，验证阈值/窗口/TopN/费用的依赖失效；不重复 L07 宿主生命周期测试。

### L08 交接记录（2026-09-09）

任务：L08；代码状态：`CODE_DONE`；验证状态：`VERIFIED`，真实 Web 样本：`DEFERRED_RESOURCE`

实际变更：`quant_runtime/planning/execution_plan.py` 将纯 deterministic 节点的
`get_or_compute_node` 接入共享计划执行，按解析后的实际参数、节点操作/版本、来源闭包、上游
key、窗口、row-space、数值语义和输出 schema 形成节点身份；计划 hash 不被重复塞入每个节点，
opaque extension、缺失快照/行空间/窗口身份及缺失上游 key 保守跳过缓存。共享 executor 从
descriptor 传入冻结参数和 Host 注入的 `ExecutionCache`；旧 feature/signal cache 的三参数
`ExecutionCacheContext` 构造保持兼容。`core/caching/plan_cache.py` 增加节点计算数、命中字节、
miss reason 和回收统计；缓存命中、single-flight、失效代号和失败清理语义保持不变。新增/扩展
节点缓存与 Web bulk owner 测试，覆盖阈值、窗口、无关参数、输入身份和 opaque 节点失效；并行
股票分区不复用完整 panel 的节点身份，避免跨 row-space 命中。

验证：`python -m ruff check core/caching/plan_cache.py quant_runtime/planning/execution_plan.py
backtest/engines/decision_program_executor.py tests/backtest/test_execution_cache_nodes.py
tests/web/test_web_strategy_panel_migration.py` 通过；`python -m pytest tests/backtest/test_execution_cache_nodes.py
tests/backtest/test_plan_cache.py tests/runtime/test_runtime_host.py tests/data/test_quant_runtime_contracts.py -q` 为
`48 passed`；`python -m pytest tests/web/test_web_strategy_panel_migration.py -q` 为 `104 passed, 2 skipped`，
其中 bulk owner 的共享 executor cold/warm/输入身份 edit 与无缓存结果 exact；`python tests/test_offline_smoke.py`
通过；`python tools/perf_smoke.py --quick` 和 `python tools/hotpath_smoke.py --quick` 通过，均未读取或
更新 canonical baseline；`git diff --check` 无 whitespace 错误；最新 `python tools/verify_changed.py`
退出码 0，未使用 `--execute`，仅输出改动路由和规划验证命令。

证据：节点专项测试断言部分重算而非仅 stats 变化、命中字节与 miss reason、输入身份变化重新计算、
opaque 默认不进入节点缓存；`tests/web/test_web_strategy_panel_migration.py` 的 bulk owner 对比
`DecisionProgramExecutor` 无缓存结果，且 cold/warm/edit 的特征和买卖 raw signal 均 exact。quick
性能产物为 `output/tools/perf_smoke/perf_smoke_20260909_133143_374621.json`。

27-owner：本卡覆盖 `bulk_0215_rsi_reclaim` 的 fixture cold/warm/edit；真实 Web 27-owner exact
仍为 `DEFERRED_RESOURCE`，当前可用内存约 `0.27 GiB` 小于协议 `4.5 GiB` 起始预算；逐 owner
真实性能仍为 `NOT_MEASURED`。没有缩小正式窗口/股票池、关闭内存保护或用 quick smoke 声称性能通过。

未完成/阻塞：真实 Web G1/G2 配对、逐 owner 性能和 L21 完整作者/质量/发布门禁保留待资源满足后执行；
L09 尚未完成。缓存统计为节点执行观测，完整 27-owner 证据不由 fixture 替代。

下一步：L09；先读 `quant_runtime/planning/memory_plan.py`、`quant_runtime/planning/execution_plan.py`、
`quant_runtime/stores.py` 和 `tests/data/test_quant_runtime_contracts.py`，让 MemoryPlan 按最后一次真实
消费者释放临时 buffer，先做 G0/G1，不重复 L08 的节点缓存 exact 验证。

### L09 交接记录（2026-09-09）

任务：L09；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：`quant_runtime/planning/memory_plan.py` 现在区分导出/alias/请求保留输出与内部
temporary，按输出名和真实拓扑位置记录 use count、last use、retained outputs 和静态 live
buffer 轨迹；支持外部消费者位置，为市场/信号/选择/验证阶段保留扩展边界。修复无下游
消费者且 output name 与 node_id 不同的内部列，使其在自身计算结束后释放。`quant_runtime/stores.py`
增加 distinct-array live count/bytes、只读 alias 注册、受控 release 和执行诊断；alias 不复制
数组。`quant_runtime/planning/execution_plan.py` 在每个节点最后消费者完成后同步删除 values 和
FeatureStore 内部列，批量 kernel 在最后输出后清除临时 batch 结果；缓存结果仍通过独立存储复制，
不原地复用。增加 `requested_outputs` 诊断/审计入口，生产默认不保留纯内部列；mandatory
validation 的输出可显式请求保留。

验证：`python -m ruff check quant_runtime/planning/memory_plan.py quant_runtime/planning/compiler.py
quant_runtime/planning/execution_plan.py quant_runtime/stores.py tests/data/test_quant_runtime_contracts.py`
通过；`python -m pytest tests/data/test_quant_runtime_contracts.py tests/data/test_panel_native_contracts.py -q`
为 `19 passed`；L08 节点回归 `43 passed`；`python -m pytest tests/web/test_web_strategy_panel_migration.py -q`
为 `104 passed, 2 skipped`，确认 27-owner inventory 与 bulk shared executor 输出保持 exact；
`python tests/test_offline_smoke.py` 通过；最新 `python tools/verify_changed.py` 退出码 0，未使用
`--execute`；`git diff --check` 无 whitespace 错误。

证据：`tests/data/test_quant_runtime_contracts.py` 的分叉图断言 temporary 在第二个真实消费者后
释放、alias 与 canonical 共享同一数组、live buffer 诊断随释放变化、无消费者 internal output
在自身节点后释放，以及 `requested_outputs` 可恢复原声明列；完整 Web panel migration 回归
验证金融 feature/signal exact。

27-owner：本卡未改变 Web 策略金融源码；现有 fixture/迁移回归覆盖共享 executor，真实 Web
27-owner 配对仍为 `DEFERRED_RESOURCE`，逐 owner 真实性能仍为 `NOT_MEASURED`。没有缩小正式
窗口/股票池、关闭内存保护或将未测资源项标为通过。

未完成/阻塞：L10–L21 尚未完成；真实 Web G2/G3 与最终完整作者/质量/发布门禁仍待资源满足及
后续任务，不能声明重构完成。

下一步：L10；先读 `quant_runtime/planning/compiler.py`、`quant_runtime/planning/execution_plan.py`
和 `quant_runtime/features/kernels.py`，实现同 row-space/scope 算术、比较、布尔链的有限保序
融合，保持 NaN、dtype、原求值顺序和缓存屏障，不重复 L09 生命周期验证。

### L10 交接记录（2026-09-09）

任务：L10；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：新增 `quant_runtime/planning/fusion.py`，编译阶段在 CSE 后把同 row-space/scope、
纯 deterministic、无 lookback/warmup、标准 arithmetic/comparison 节点组成连续
`FusionBlock`；rolling、shift/return 等时间递归、cross-section、opaque/custom、导出分叉、
多消费者和 alias 节点保留为屏障。融合块按原节点顺序逐节点调用 canonical standard kernel，
每一步保留 declared dtype cast 和 NaN/divide 语义，只把内部输出留在块内，避免写入
FeatureStore 再复制；请求显式 `requested_outputs` 或注入节点缓存时自动关闭融合，缓存命中
节点不被重新内联。`CompiledFeaturePlan.execute(enable_fusion=False)` 提供同一计划的诊断
对照，执行诊断记录 fusion blocks；旧策略没有启用新的金融公式或参数路径。

验证：`python -m ruff check quant_runtime/planning/fusion.py quant_runtime/planning/compiler.py
quant_runtime/planning/execution_plan.py tests/data/test_quant_runtime_contracts.py` 通过；
`python -m pytest tests/data/test_quant_runtime_contracts.py tests/strategies/test_native_strategy_profiles.py
tests/backtest/test_execution_cache_nodes.py tests/backtest/test_plan_cache.py -q` 为 `72 passed`；
`python -m pytest tests/web/test_web_strategy_panel_migration.py -q` 为 `104 passed, 2 skipped`；
`python tests/test_offline_smoke.py` 通过；最新 `python tools/verify_changed.py` 退出码 0，未使用
`--execute`；`git diff --check` 无 whitespace 错误。未运行 L10 quick smoke，符合计划中
quick 仅在 L04/L08/L11/L13/L18/L20 集成点运行的节奏。

证据：`tests/data/test_quant_runtime_contracts.py` 证明融合 on/off、节点缓存组合 exact，NaN/比较
结果不变，rolling barrier 不融合；完整 Web 迁移回归证明共享 executor 的 feature/raw signal
输出 exact。融合只减少内部 FeatureStore 注册和保留数组，未声称 quick 或 fixture 提供正式
真实性能非回退结论。

27-owner：本卡未改变 Web 策略金融源码；27-owner 真实输入 exact 仍为 `DEFERRED_RESOURCE`，
逐 owner 真实性能仍为 `NOT_MEASURED`。未缩小正式窗口/股票池、关闭内存保护或以局部融合结果
替代正式 G2/G3。

未完成/阻塞：L11–L21 尚未完成；真实 Web G2/G3、逐 owner 性能和 L21 完整门禁仍待后续资源
与任务收口，不能声明重构完成。

下一步：L11；先读 `backtest/engines/panel_wave_executor.py`、`backtest/engine_batch_support.py`
和 `app/runtime_host.py` 的并行/预算边界，把大块任务调度接入 Host 统一 CPU/scratch 保护；
运行计划要求的 parallel DAG 回归与两项 quick，不重复 L10 融合 exact。

### L11 交接记录（2026-09-09）

任务：L11；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：`app/runtime_host.py` 为 `ResourceReservation` 增加受预算约束的动态
CPU/scratch 扩展；`ResourceBudget` 默认 CPU 容量取本机逻辑核数，扩展失败时保留原有
内存/CPU保护并在请求结束统一释放。`backtest/engine_batch_parallel_support.py` 新增
`ParallelExecutionPlan` 与统一 worker 规划/Host reservation 接口，报告 requested/actual
workers、CPU tokens、scratch bytes 和受限原因；小任务串行、强制 8/24 仍经过 panel 内存
估算与 Host 预算，Host 下不重复计算旧的进程级 parent reserve。`backtest/engine_batch_support.py`
把该计划接入 panel feature/signal wave，`backtest/engine_batch.py`、
`backtest/context.py`、`backtest/orchestration/runner.py` 和
`app/backtest_session_service.py` 将 `RuntimeResources` 贯通到 panel 执行。`panel_wave_executor.py`
按完整 stock/date/row 边界将相邻纯 deterministic 节点合并到同一分区执行块；date halo
链保留 barrier，输出仍按确定 row space 合并，完成顺序不影响结果。新增分区预算收敛和
低内存合同测试。

验证：`python -m pytest tests/backtest/test_parallel_dag.py tests/backtest/test_parallel_equivalence.py
tests/backtest/test_parallel_integration.py tests/data/test_panel_partitioning.py tests/runtime/test_runtime_host.py -q`
为 `49 passed`；新增 Host 计划测试包含实际 worker/scratch reservation、CPU 上限和低内存
串行收敛。计划要求的 `python -m pytest tests/backtest/test_parallel_dag.py
tests/backtest/test_parallel_equivalence.py tests/backtest/test_parallel_integration.py -q` 为 `13 passed`
（`62.40s`）；`python tools/perf_smoke.py --quick` 退出码 0，输出
`output/tools/perf_smoke/perf_smoke_20260909_143436_798782.json`；
`python tools/hotpath_smoke.py --quick` 退出码 0，quick diagnostic 未读取/更新 canonical
baseline；`python tools/verify_changed.py` 退出码 0，未使用 `--execute`；
`git diff --check` 退出码 0，仅有既有 CRLF 转换提示；定向 ruff 通过。

证据：parallel DAG、stock/date/row 分区和 Web 离线集成输出保持 exact；Host 资源测试断言
reservation 扩展到实际 worker 数并在 release 后 `used_memory_bytes=0`、CPU token 归零；
低内存计划返回实际 worker=1 和明确 scratch 限制原因；日志/时序字段包含请求值、实际值、
CPU token 和 scratch 估算。quick smoke 只证明测量链，不构成真实性能非回退证明。

27-owner：本卡覆盖离线 parallel/Web fixture 轨迹；真实 Web 27-owner exact：
`DEFERRED_RESOURCE`；逐 owner 真实性能：`NOT_MEASURED`。未缩小正式窗口/股票池，未关闭
内存保护，未将 quick 诊断或 fixture 结果当作正式 G2/G3。

未完成/阻塞：真实 Web G2/G3、逐 owner 性能和 L21 完整作者/质量/发布门禁仍受当前可用内存
低于协议 `4.5 GiB` 起始预算影响；其余 L12–L21 代码任务可继续离线推进。

下一步：L12；先读 `app/backtest_session_service.py`、`app/runtime_bootstrap_service.py`、
`web/execution.py`、`web/library_runtime.py`、`tools/agent_strategy_backtest.py`、`main.py`
及对应入口隔离测试，把 CLI/Web/工具调用统一接到同一个 Host；不重复 L11 并行与 quick 验证。

### L12 交接记录（2026-09-09）

任务：L12；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：应用会话、bootstrap、Web execution/library runtime、Web batch、agent backtest
工具和 CLI 嵌入式入口统一构造 `RuntimeRequest` 并通过进程内 `RuntimeHost` 执行；请求继续携带
独立 run id、配置、输出根和 output policy，Host 路径关闭模块 reload。Web batch 复用 Host 的
snapshot、compiled-plan 和 execution cache，逐请求的 account/runtime state 与导出目录保持隔离。
失败、取消和导出失败沿原错误路径传播，清理只回收当前失败请求创建的资源。补充修正 Host
复用计划后的失败清理，避免 finally 分支删除共享 plan；panel wave 也将 date halo 和非并行安全
节点作为前后屏障，避免跨分区读取未完成的邻接输出。

验证：`python -m pytest tests/backtest/test_backtest_session_service.py tests/authoring/test_agent_strategy_backtest_tool.py
tests/web/test_web_execution.py tests/web/test_web_session_isolation.py -q` 为 `41 passed, 2 warnings`；
`python -m pytest tests/runtime/test_runtime_host.py tests/data/test_panel_partitioning.py -q` 为 `40 passed`；
定向 `python -m ruff check app/runtime_host.py backtest/engines/panel_wave_executor.py
tests/runtime/test_runtime_host.py tests/data/test_panel_partitioning.py` 通过；`python tools/verify_changed.py`
退出码 0，未使用 `--execute`。Web smoke 的两个 warning 仅为离线 fixture manifest 缺少稳定
`source_config_hash`，不影响测试结果；未把 quick smoke 当作真实性能证明。

证据：L12 四组入口测试验证 Host 执行轨迹、独立 output root、Web session 隔离和结构化错误；
`tests/runtime/test_runtime_host.py` 新增“第一次成功、复用后失败、再次复用”断言，证明失败请求保留
resident snapshot/plan；`tests/data/test_panel_partitioning.py` 断言 halo/non-parallel wave 不跨屏障合并。

27-owner：本卡没有改变策略金融规则、参数、正式窗口或股票池；真实 Web 27-owner exact：
`DEFERRED_RESOURCE`；逐 owner 真实性能：`NOT_MEASURED`。当前可用内存约 `0.27 GiB`，低于协议
要求的 `4.5 GiB` 起始预算，未关闭保护、缩小输入或用离线 fixture/quick 结果替代正式验收。

未完成/阻塞：L13–L21 的代码与最终门禁仍未完成；真实 Web G2/G3 和逐 owner 性能待资源满足后执行。

下一步：L13；先读 `app/runtime_transport.py`（若存在）、`app/runtime_host.py`、`app/runtime_request.py`、
`main.py`、`tools/codex_strategy.py` 和 `runtime_lifecycle/reset.py`，落实本机版本化 IPC、鉴权、
消息边界、取消/崩溃/退出与嵌入式同 Host 兜底。

### L13 交接记录（2026-09-09）

任务：L13；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：新增 `app/runtime_transport.py`，以 loopback-only TCP、版本化 4 字节长度 JSON
帧、每实例随机 token 和消息/运行 payload 上限承载 `connect/status/run/cancel/shutdown`；
请求只传身份、路径和小参数，运行结果沿既有产物合同返回。传输层校验协议版本、runtime
identity、请求边界和鉴权，结构化返回错误，不接收 pickle；shutdown 只停止自身服务并按配置
释放同一 `RuntimeHost`。补充 transport 专项测试覆盖版本、鉴权、消息边界、取消、失败和退出。

验证：`python -m pytest tests/backtest/test_parallel_dag.py tests/backtest/test_parallel_equivalence.py
tests/backtest/test_parallel_integration.py tests/backtest/test_backtest_session_service.py
tests/authoring/test_agent_strategy_backtest_tool.py tests/web/test_web_execution.py
tests/web/test_web_session_isolation.py tests/test_runtime_transport.py -q` 为 `60 passed,
4 warnings`；`python tools/perf_smoke.py --quick` 退出码 0，产物为
`output/tools/perf_smoke/perf_smoke_20260909_160515_897225.json`；`python tools/hotpath_smoke.py
--quick` 退出码 0，明确未读取或更新 canonical baseline。

证据：`tests/test_runtime_transport.py` 的专项断言和 L07/L12 入口回归证明 transport 与同一
`RuntimeHost` 链路协作；测试未创建系统服务或持久 helper。quick 仅证明命令和测量链可用，
没有被计作真实性能比较。

27-owner：本卡没有改变策略金融源码；真实 Web 27-owner exact：`DEFERRED_RESOURCE`；逐
owner 真实性能：`NOT_MEASURED`。当前可用内存约 `0.27 GiB`，低于正式协议 `4.5 GiB` 起始
预算，未缩小窗口/股票池、关闭内存保护或将未测标为通过。

未完成/阻塞：L14–L21 的代码与最终门禁仍未完成；真实 Web G2/G3 和逐 owner 性能待资源
满足后执行。L13 传输层未替代最终的 Windows 进程树/跨 CLI 正式验收，该项保留到 L21。

下一步：L14；先读 `strategies/api.py`、`strategies/authoring/`、`strategies/templates/`、
`strategies/static_check.py`、`tools/_support/`、`tools/codex_strategy.py` 及作者
专项测试，按现有合同补齐 rule/factor/panel 三 profile 和六命令闭环。

### L14 交接记录（2026-09-09）

任务：L14；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：作者公共 API、`rule`/`factor`/`panel` scaffold、能力注册与 runtime preflight、
静态检查、模板合同和 `codex_strategy` 结构化命令链已统一到共享策略计划；保留
`backtest`、`validate`、`capabilities`、`fields`、`scaffold`、`check` 与 `compile` 既有入口，
并覆盖 typed parameters、market/timing/board/risk/PIT/reference/cross-section/target-weight
等合同的显式去向。opaque/custom kernel 保留为具名扩展并带输入、输出、纯度、因果和源码 hash
约束；模板与作者文档继续声明标准 V1 对高级组合能力 fail closed。没有修改策略金融规则、
参数含义、数据可见性或交易语义。

验证：`python -m pytest tests/authoring/test_codex_strategy_runtime.py tests/authoring/test_strategy_authoring.py
tests/authoring/test_strategy_static_check_entrypoints.py tests/authoring/test_strategy_template_examples.py -q` 为
`68 passed`；`python tools/llm_authoring_gate.py` 为 `312 passed, 2 skipped`，offline smoke
通过。完整作者 gate 已运行，但全量质量、coverage、类型、前端、release 和 27-owner 正式
验收仍按 L21 执行。

证据：authoring gate 覆盖三 profile、能力闭包、六/七命令兼容入口、结构化 backtest 产物、
custom kernel 合同和 offline engine 链；未删除既有作者测试或用单个策略回测替代门禁。

27-owner：本卡没有迁移 Web owner；真实 Web 27-owner exact：`DEFERRED_RESOURCE`；逐
owner 真实性能：`NOT_MEASURED`。正式输入仍受可用内存低于协议 `4.5 GiB` 起始预算影响，
没有缩小窗口/股票池或放宽比较口径。

未完成/阻塞：L15–L21 代码、Web owner 迁移及最终完整门禁仍未完成；L14 的真实 Web G2/G3
不因作者 gate 通过而提前标记。

下一步：L15；先读 A 组五个 Web owner 的当前源码、独立旧源码/config 身份和
`tests/web/test_web_strategy_panel_migration.py` 相关用例，逐 owner 做等价计划迁移。

### L15 交接记录（2026-09-09）

任务：L15；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：A 组五个 Web owner 为 `bulk_0215_rsi_reclaim`、`bulk_0312_rsi_reclaim`、
`bulk_0315_rsi_reclaim`、`bulk_0316_rsi_reclaim` 和
`codex_2021_now_star_chinext_3x2`。其中 L04 已接通的 `bulk_0215_rsi_reclaim` 保持源码，
其余四个 owner 仅补 `Strategy.USE_SHARED_FEATURE_PLAN = True`，让已有的 owner-owned
`FEATURE_GRAPH` 和原始信号阶段进入同一 compiled shared plan；没有改动任何参数、阈值、
窗口、股票池、费用、引擎或交易规则。迁移测试增加四个 owner 的 shared executor 对照断言。

验证：`python -m pytest tests/web/test_web_strategy_panel_migration.py -q -k
"bulk_0215_rsi_reclaim or bulk_0312_rsi_reclaim or bulk_0315_rsi_reclaim or
bulk_0316_rsi_reclaim or codex_2021_now_star_chinext_3x2"` 为 `20 passed, 90 deselected`。
五个 owner 均在同一 fixture 上完成 shared feature node、feature columns、raw buy/sell
对照；既有 A 组 migration exact 用例同时通过。

证据：shared executor 输出的 feature 名称/节点数与 owner 原有 panel contract 一致，逐列
数值和 raw signal mask 使用 exact/allclose 对照；L15 没有执行或伪造正式 Web27 真实输入
性能报告。

27-owner：本卡覆盖 A 组 5 个 ID；fixture 金融 exact：`VERIFIED`；正式 Web27 真实 exact：
`DEFERRED_RESOURCE`；逐 owner 真实性能：`NOT_MEASURED`。当前可用内存仍低于正式协议
`4.5 GiB` 起始预算，未缩小窗口/股票池或放宽容差。

未完成/阻塞：B/C/D 组、L19–L21 尚未完成；L18 才运行全 27 的 G2，不能用本卡 fixture
结果代替正式验收。

下一步：L16；先读 B 组八个 Web owner 的 `strategy.py`、现有 graph/计划标志和迁移测试，
逐 owner 接入已有 shared plan，保持 owner 源码所有权和金融语义。

### L16 交接记录（2026-09-09）

任务：L16；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：B 组八个 Web owner 为 `codex_2021_now_breadth_rotation_leaders_3x2`、
`codex_2021_now_breadth_thrust_leaders_3x2`、`codex_2021_now_deep_gap_reversal_3x2`、
`codex_2021_now_dormant_range_breakout_3x2`、`codex_2021_now_dual_horizon_restart_3x2`、
`codex_2021_now_failed_floor_reclaim_3x2`、`codex_2021_now_gap_repair_impulse_3x2` 和
`codex_2021_now_growth_acceptance_3x2`，均显式启用 `USE_SHARED_FEATURE_PLAN`，未改动参数、
阈值、窗口、股票池、费用、引擎或交易规则。`DecisionProgramExecutor` 按
`plan.output_boundaries.feature` 注册最终 feature，保留中间节点参与计算和节点缓存；
`breadth_rotation` owner 增加与旧 hook 一致的最终 feature boundary。共享 lowering 保留
作者 feature hook 的输出顺序；stock/date rolling 的补偿累加顺序与旧 Pandas rolling 对齐，
消除最后一位浮点差异。迁移测试补充 feature 名称顺序和 NaN-aware bitwise array exact 断言。

验证：`python -m pytest tests/web/test_web_strategy_panel_migration.py -q -k
"bulk_0215_rsi_reclaim or bulk_0312_rsi_reclaim or bulk_0315_rsi_reclaim or
bulk_0316_rsi_reclaim or codex_2021_now_star_chinext_3x2 or
codex_2021_now_breadth_rotation_leaders_3x2 or codex_2021_now_breadth_thrust_leaders_3x2 or
codex_2021_now_deep_gap_reversal_3x2 or codex_2021_now_dormant_range_breakout_3x2 or
codex_2021_now_dual_horizon_restart_3x2 or codex_2021_now_failed_floor_reclaim_3x2 or
codex_2021_now_gap_repair_impulse_3x2 or codex_2021_now_growth_acceptance_3x2"` 为
`52 passed, 66 deselected`；B 组八个 owner 的 feature columns、feature 顺序、raw buy/sell
均 exact。`python -m pytest tests/strategies/test_native_strategy_profiles.py
tests/strategies/test_strategy_runtime_parameters.py tests/data/test_quant_runtime_contracts.py -q` 为
`43 passed`；`python tools/verify_changed.py` 退出码 0，未使用 `--execute`；定向
`python -m ruff check backtest/engines/decision_program_executor.py strategies/native_rolling.py
strategies/plan_lowering.py web/strategy_features/cross_section_profiles.py
web/strategy_library/codex_2021_now_breadth_rotation_leaders_3x2/strategy.py
tests/web/test_web_strategy_panel_migration.py` 通过。

证据：`tests/web/test_web_strategy_panel_migration.py` 的 B 组参数化迁移用例和严格
`np.array_equal(..., equal_nan=True)` 断言；共享执行器输出边界不再暴露
`efficiency20`、`gap_pct`、`path20` 中间列，且节点计数仍覆盖完整编译图。G0/G1 未运行
正式 Web27 真实窗口、逐 owner 性能或 G2；quick smoke 不在本任务重复执行。

27-owner：本卡覆盖 B 组 8 个 ID；fixture 金融 exact：`VERIFIED`；正式 Web27 真实 exact：
`DEFERRED_RESOURCE`；逐 owner 真实性能：`NOT_MEASURED`。当前可用内存仍低于正式协议
`4.5 GiB` 起始预算，未缩小窗口/股票池、放宽容差、关闭内存保护或用 fixture 结果替代正式验收。

未完成/阻塞：C/D 组、L19–L21、正式 Web27 G2/G3 和逐 owner 性能仍未完成；
`tools/audit_module_inventory.py` 的实验导入误判及过期计数问题仍留到后续质量收口，未在本卡
扩大范围处理。其余代码任务可继续离线推进。

下一步：L17；先读 C 组七个 Web owner 的 `strategy.py`、共享 profile/计划边界和现有迁移测试，
逐 owner 接入 shared plan，复用本卡已验证的输出边界与 exact 检查，不重复 B 组规划。

### L17 交接记录（2026-09-09）

任务：L17；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：C 组七个 Web owner 为 `codex_2021_now_growth_pullback_rebound_3x2`、
`codex_2021_now_index_confirmed_acceleration_3x2`、`codex_2021_now_intraday_repair_reclaim_3x2`、
`codex_2021_now_opening_gap_rejection_3x2`、`codex_2021_now_post_burst_flag_reclaim_3x2`、
`codex_2021_now_trend_pullback_reentry_3x2` 和 `codex_2024_2025_shock_reclaim_confirm`，
均显式启用 `USE_SHARED_FEATURE_PLAN`。对 index/intraday/post-burst 的共享图增加了与旧
`compute_features` 一致的最终 feature boundary，保留 `acc_gap`、`close_pos`、`gap_move`
等内部节点参与计算但不越过 owner 输出边界；日期标准差使用与旧 Pandas 分组标准差一致的
补偿 Welford 顺序。未修改参数、阈值、窗口、股票池、费用、引擎或交易规则。

验证：`python -m pytest tests/web/test_web_strategy_panel_migration.py -q -k
"codex_2021_now_growth_pullback_rebound_3x2 or codex_2021_now_index_confirmed_acceleration_3x2 or
codex_2021_now_intraday_repair_reclaim_3x2 or codex_2021_now_opening_gap_rejection_3x2 or
codex_2021_now_post_burst_flag_reclaim_3x2 or codex_2021_now_trend_pullback_reentry_3x2 or
codex_2024_2025_shock_reclaim_confirm"` 为 `28 passed, 97 deselected`；C 组 feature columns、
feature 顺序、raw buy/sell 均 NaN-aware bitwise exact。`python -m pytest
tests/strategies/test_native_strategy_profiles.py tests/strategies/test_strategy_runtime_parameters.py
tests/data/test_quant_runtime_contracts.py -q` 为 `43 passed`；`python tools/verify_changed.py` 退出码
0，未使用 `--execute`；当前改动定向 Ruff 与 `git diff --check` 通过。

证据：C 组参数化迁移用例、共享计划 output boundary 及严格数组 exact 断言；共享执行器仍
报告完整编译节点数，未用交集比较或容差掩盖差异。L17 未运行正式 Web27 真实窗口、逐 owner
性能或 G2；按计划 quick smoke 延后至 L18。

27-owner：本卡覆盖 C 组 7 个 ID；fixture 金融 exact：`VERIFIED`；正式 Web27 真实 exact：
`DEFERRED_RESOURCE`；逐 owner 真实性能：`NOT_MEASURED`。当前可用内存仍低于正式协议
`4.5 GiB` 起始预算，未缩小窗口/股票池、放宽容差、关闭内存保护或把 fixture 结果当作正式验收。

未完成/阻塞：D 组、L19–L21、正式 Web27 G2/G3 和逐 owner 性能仍未完成；模块 inventory
实验导入误判及过期计数问题留待 L21 质量收口。其余代码任务可继续离线推进。

下一步：L18；先读 D 组七个 Web owner 的 `strategy.py`、已有 shared profile/边界和迁移测试，
逐 owner 接入 shared plan；组完成后运行全文件 migration、计划指定 quick，并尝试全 27 G2，
资源不足时保留明确 deferred 证据。

### L18 交接记录（2026-09-09）

任务：L18；代码状态：`CODE_DONE`；验证状态：`VERIFIED`；正式 Web27 G2：`DEFERRED_RESOURCE`

实际变更：D 组七个 Web owner `codex_2024_2026_qualified_reclaim_chase`、
`codex_2024_now_ret400_win55_2x2`、`codex_chase_dd_control_breakout`、
`codex_chase_momentum_breakout`、`codex_focus_medium_frontier_ge2`、
`codex_fresh_accel_chase_breakout` 和 `codex_post_burst_quiet_reclaim` 均显式启用
`USE_SHARED_FEATURE_PLAN`。共享标准 profile 的 `rsi_6` 增加局部 Pandas 等价除法：
正 average gain/零 average loss 保留 `inf` 并返回 100，`0/0` 保留 NaN；全局
`safe_divide` 语义未改变。未修改参数、阈值、窗口、股票池、费用、引擎或交易规则。

验证：D 组定向迁移测试为 `28 passed, 104 deselected`；全文件迁移测试为 `130 passed, 2 skipped`；
`python tools/verify_changed.py`
退出码 0，未使用 `--execute`；D 组/profile/test 相关 Ruff 通过；`git diff --check`
通过（仅报告既有 CRLF 转换提示）；`python tools/perf_smoke.py --quick` 与
`python tools/hotpath_smoke.py --quick` 均通过，且均明确未读取或更新 canonical baseline。

证据：迁移测试逐 owner 比较 shared executor 与旧 hook 的 feature 名称、顺序、NaN-aware
bitwise 数值以及 raw buy/sell mask；RSI 的连续上涨零损失边界已覆盖旧 Pandas 输出。

G2 证据：`python tools/rewrite_acceptance.py --web-protocol
output/tools/resident_luna_20260909_l00_001/web27_protocol.json --baseline-root
output/tools/resident_runtime_r0_20260909/baseline_source --candidate-root . --cases cold warm
--paired-runs 3 --json-out output/tools/resident_luna_20260909_l18_001/web27_g2.json` 退出码 1；
报告为 27/27 owner、cold/warm 两侧预算预检 `deferred_resource`，最低可用内存约
`1.14 GiB`，低于协议 `4.5 GiB` 起始预算。未生成可比较的金融 digest 或真实执行性能
样本；报告中的预检 wall 数不作为性能结论。没有缩小正式窗口/股票池、放宽 exact/性能
标准、关闭内存保护或修改冻结 baseline/current generation。

剩余问题：全 27 真实输入 exact/逐策略性能及后续 L19–L21 尚未完成；正式真实验收若受
内存预算限制继续保留 `DEFERRED_RESOURCE`，不得以 fixture 结果替代。

下一步：L19；按 owner/调用方清单迁移剩余消费者，保留全部作者能力和五个交易引擎 preset，
先做定向搜索和验证，不重复 Web A–D 组迁移。

### L19 交接记录（2026-09-09）

任务：L19；代码状态：`CODE_DONE`；验证状态：`VERIFIED`

实际变更：46 个 root panel owner 已在本轮前完成 shared feature plan 接入；本卡完成剩余两个
非 panel owner。`strategy_library/custom/hs300_rsi_index_single.py` 增加 single 模式的显式
输入/输出字段和 raw signal `PlanOutputBoundaries`，仍由 `StrategyPlan.execute_single` 调用原
RSI、divergence、position 状态机。`strategy_library/custom/global_etf_monthly_rebalance.py`
以现有 `TargetWeightPlan` 声明固定权重及有效日期计划；`strategies/plan_lowering.py` 和
`strategies/protocol.py` 将 single/fixed 的 mode contract 纳入 descriptor-owned
`SharedStrategyPlan`。`TargetWeightDecision` 及 fixed runner 附带有效 typed target-weight
plan，原配置权重、归一化、报价、再平衡、费用和五个 engine preset 仍由原执行链负责。

验证：`python -m pytest tests/strategies/test_hs300_rsi_index_single.py tests/portfolio/test_fixed_rebalance_runner.py
tests/data/test_panel_native_fixed_rebalance_parity.py tests/strategies/test_strategy_runtime_parameters.py
tests/data/test_quant_runtime_contracts.py tests/test_offline_smoke.py -q` 退出码 0，`24 passed`；
`python -m ruff check strategies/protocol.py strategies/plan_lowering.py
strategy_library/custom/hs300_rsi_index_single.py strategy_library/custom/global_etf_monthly_rebalance.py
backtest/decisions/contracts.py backtest/fixed_rebalance_runner.py tests/portfolio/test_fixed_rebalance_runner.py
tests/strategies/test_strategy_runtime_parameters.py` 通过；`python tools/verify_changed.py` 退出码 0，未使用
`--execute`；`git diff --check` 退出码 0（仅既有 CRLF 转换提示）。

证据：新增测试核对 single/fixed descriptor 的 shared mode contract、single raw signal 边界和
固定权重计划；fixed runner 的 typed `TargetWeightPlan` 权重与 `TargetWeightDecision` 保持一致；
单股原始逻辑逐列和 raw buy/sell 对照、fixed quote-store engine 对照均 exact 通过。

27-owner：本卡不修改 Web owner；Web27 fixture exact 仍为此前 `VERIFIED`；正式真实 exact 为
`DEFERRED_RESOURCE`，逐策略真实性能为 `NOT_MEASURED`。此前 G2 报告保留在
`output/tools/resident_luna_20260909_l18_001/web27_g2.json`，未因本卡离线验证而改标。

未完成/阻塞：L20 仍需确认所有生产消费者、移除旧生产计算分支并切换默认入口；Web27 正式
输入/性能和 L21 完整作者、质量、coverage、类型、前端及 release 门禁仍待资源与代码收口，
不能以本卡 fixture 或 mode contract 代替。

下一步：L20；先读 `DecisionProgramExecutor`、`panel_wave_executor`、`engine_one_stock`、
`app` Host/transport 调用方和 `retired_panel_paths` 验收规则，逐项收口唯一新计算链。

### L20 交接记录（2026-09-09）

任务：L20；代码状态：`CODE_COMPLETE_PENDING_FULL_GATE`；验证状态：`VERIFIED`；正式 Web27 G2：`DEFERRED_RESOURCE`

实际变更：确认 L15–L19 的生产消费者已迁移到 descriptor-owned shared plan。`strategies/protocol.py`
只为直接 `StrategyPlan.compile()` 且未提供 graph、kernel 或 shared plan 的作者/测试调用保留显式
`author_hook_compatibility` 标记；descriptor 加载的生产计划必须携带编译后的 shared feature plan。
`backtest/engines/decision_program_executor.py` 对该兼容分支显式分流，生产 shared plan 继续使用
`quant_runtime` 节点执行和节点缓存。`quant_runtime/features/graph.py` 增加独立的
`canonical_topological_nodes()`；native runtime 使用 canonical 节点观察，避免依赖可变 lowering
对象。`strategies/plan_lowering.py` 按作者声明顺序保留 feature 输出边界，保证多输出 kernel 的
feature 名称和 signal 输入顺序不变。`tests/backtest/test_plan_cache.py` 改为核对节点级缓存身份与命中边界，
不把整段 feature/signal 缓存当成生产入口。

验证：
`python -m pytest tests/architecture/test_retired_panel_paths.py tests/architecture/test_import_boundaries.py tests/web/test_web_strategy_panel_migration.py tests/test_runtime_transport.py -q`
退出码 0，`164 passed, 2 skipped`；`python tools/perf_smoke.py --quick` 退出码 0，生成
`output/tools/perf_smoke/perf_smoke_20260909_230655_857776.json`，明确未读取或更新 canonical
baseline；`python tools/hotpath_smoke.py --quick` 退出码 0，明确未读取或更新 canonical baseline；
`python tools/verify_changed.py` 退出码 0，未使用 `--execute`。

G2：
`python tools/rewrite_acceptance.py --web-protocol output/tools/resident_luna_20260909_l00_001/web27_protocol.json --baseline-root output/tools/resident_runtime_r0_20260909/baseline_source --candidate-root . --cases cold warm --paired-runs 3 --json-out output/tools/resident_luna_20260909_l20_001/web27_g2.json`
退出码 1；报告覆盖 27 个 owner 和 cold/warm 两侧，但 baseline/candidate 的必需资源预检未完成，
报告状态为 `inconclusive`/`deferred_resource`，缺少可接受的完整 financial digest 与 paired
working-set/USS 样本。报告中产生的部分不完整 wall timing 仅供诊断，不能作为 exact 或性能通过
证据。未缩小正式窗口/股票池、未放宽容差、未关闭内存保护，且未触碰冻结 baseline、原行情和 Web
current generation。

证据：定向门禁、`tests/backtest/test_plan_cache.py` 节点缓存断言、descriptor shared-plan 分支、退休路径和
transport 回归；G2 原始报告位于 `output/tools/resident_luna_20260909_l20_001/web27_g2.json`。

27-owner：L20 公共执行路径覆盖全 27 个 Web owner；fixture/专项 exact：`VERIFIED`；正式真实
exact：`DEFERRED_RESOURCE`；逐策略真实性能：`NOT_MEASURED`。L20 的代码状态尚未满足最终接受，
因为 L21 的完整作者门禁、全量质量/coverage/类型/前端/release 检查和 27-owner 正式配对仍未完成。

未完成/阻塞：可离线完成的代码收口已完成；正式 Web27 exact、逐 owner 性能以及 L21 全量门禁仍
受当前可用内存和最终验收资源影响，任何 `INCONCLUSIVE` 或 `DEFERRED_RESOURCE` 均不能标为通过。

下一步：L21；固定最终源码闭包，依次运行 `verify_changed.py`、完整 `llm_authoring_gate.py`、
`full_quality_gate.py --profile full --gate-set all`、release audit 和 Web27 正式 15 对配对验收；
失败只修复本轮引入的根因并重跑受影响门禁。

### L21 交接记录（2026-09-10，进行中）

任务：L21；代码状态：`CODE_COMPLETE_PENDING_FULL_GATE`；验证状态：`IN_PROGRESS`

实际变更：为解除完整门禁发现的两个循环依赖，新增 `data/parquet_panel_reader.py` 与
`strategies/plan_contracts.py`。热面板冷加载改依赖低层 Parquet reader；`market_panel` 保留
现有 reader 公共入口及测试兼容导出。`PlanOutputBoundaries`、`SharedStrategyPlan` 和 callable
identity helper 移入低层策略合同模块，`protocol` 保留原有导出，lowering 不再反向导入 protocol。
随后将 `strategies.feature_graph` 从 `strategies.plan_lowering` 的常驻导入闭包移到显式
legacy 兼容分支，`quant_runtime.planning.execution_plan` 将不可变 memory plan 映射投影为
JSON 普通字典；同步 27 个 Web 策略描述的源码 hash，使迁移后的 source-bound 合同有效。
未改变金融规则、参数、数据可见性、交易语义、Web current generation 或冻结输入。

验证：`python tools/audit_dependency_graph.py` 退出码 0，`modules=685 edges=2085 cycles=0`；
相关 Ruff 退出码 0；Parquet/热面板/策略协议定向测试 `68 passed`；`git diff --check` 退出码 0
（仅既有 CRLF 转换提示）。`full_quality_gate.py --profile full --gate-set all --include-web-build
--include-topn-slice` 已运行，release、inventory、Web drift、dependency graph、CI constraints
均通过；`python_dependency_audit` 因 OSV 网络连接重置退出，不能计为通过。一次授权的外部重试仍
因同一网络错误失败，未伪造依赖报告。修复后运行时 footprint `1 passed`（预算 137），
共享计划/迁移定向测试 `142 passed, 2 skipped`，完整作者门禁 `338 passed, 2 skipped`，
边界门禁 `130 passed`，Web 描述合同 `9 passed`，offline validation fixture `1 passed`；
syntax check、相关 Ruff 和 plan JSON 序列化均通过。

27-owner：本次未改变 owner 结果；正式 Web27 exact：`DEFERRED_RESOURCE`；逐 owner 真实性能：
`NOT_MEASURED`。已有最终 G2 报告保留在 `output/tools/resident_luna_20260909_l20_001/web27_g2.json`。

未完成/阻塞：Python 依赖漏洞服务不可达；全量测试/coverage、类型、前端、release 收口和
Web27 15 对正式配对仍待完成。可离线执行的完整门禁步骤继续推进，未将网络失败或资源暂缓
标为通过。

### L21 维护性收口记录（2026-09-10，进行中）

任务：L21 维护性收口；代码状态：`IN_PROGRESS`；验证状态：`VERIFIED`。

实际变更：将 `tools/rewrite_acceptance_capture.py` 拆为顶层兼容入口、公共测量辅助、离线
捕获、Web 协议/worker/采样器/报告模块。保留原有公开函数、`_capture_offline_sample` 与
`_run_web_sample` 的可替换 hook、Web baseline/candidate 交错顺序、financial-only 采样口径、
报告 schema 以及资源不足时的 `deferred_resource` 状态。同步将新增
`tools/build_web27_protocol_support.py` 纳入 `config/change-impact.json`，使变更验证保持
fail-closed 分类。

验证：`python -m py_compile` 覆盖七个捕获模块通过；`python -m pytest
tests/tools/test_rewrite_acceptance_capture.py tests/backtest/test_plan_cache.py -q` 为 `29 passed`；相关
七个模块 Ruff 通过；`python tools/verify_changed.py` 已运行但在清理临时审计 JSON 前报告
了未映射的临时路径和既有 `tools/build_web27_protocol_support.py`，已分别清理并完成分类，
待本子任务结束后重跑确认。

证据：捕获测试仍验证 owner 选择去重、baseline/candidate 交错顺序、raw sample 保留和
financial-only 报告字段；七个新模块均低于 500 行，顶层入口 69 行。未执行真实 Web27
窗口或性能比较，未将 fixture/quick smoke 当作正式验收。

剩余问题：维护性大文件总预算和 advisory complexity 仍待重新审计；`rewrite_acceptance_compare`、
`cross_section_profiles`、`backtest_session_service` 及五个超限测试文件尚未拆分；完整 L21
门禁、Web27 真实 exact 和逐策略性能仍未完成。

下一任务：重跑 `verify_changed.py` 确认分类后，继续拆分 `rewrite_acceptance_compare.py`，
并同步其定向测试与计划记录。

### L21 维护性收口记录（二）（2026-09-10，进行中）

任务：L21 维护性收口；代码状态：`IN_PROGRESS`；验证状态：`VERIFIED`。

实际变更：将 `tools/rewrite_acceptance_compare.py` 的通用报告解析、差异定位和性能样本
比较移入 `tools/rewrite_acceptance_compare_support.py`，将 owner 集合、状态、金融 digest
差异和最终状态判定拆为独立 helper；保留报告 schema、finding 顺序、exact digest、性能
回退判定以及 `PASS`/`FAIL`/`INCONCLUSIVE` 优先级。

验证：比较器与捕获相关定向测试 `31 passed`；两个比较模块及捕获模块 `ruff check` 通过；
相关模块 `py_compile` 通过。比较器主文件 363 行、support 文件 295 行，均低于 500 行。

证据：`tests/tools/test_rewrite_acceptance_compare.py`、`tests/tools/test_rewrite_acceptance_capture.py`
和计划缓存中的报告合同测试均通过，覆盖 digest mismatch、unstable digest、缺配对样本、
owner 集合差异、DataFrame 差异位置和 Web 捕获 hook。

剩余问题：`cross_section_profiles`、`backtest_session_service` 和五个超限测试文件仍待
拆分；维护性/复杂度总预算尚未重新审计；完整 L21 门禁、Web27 真实 exact 与逐策略性能仍
未完成。

下一任务：重新运行维护性和复杂度审计，依据新的热点继续拆分
`web/strategy_features/cross_section_profiles.py` 与 `app/backtest_session_service.py`。

### L21 维护性收口记录（三）（2026-09-10，进行中）

任务：L21 维护性收口；代码状态：`IN_PROGRESS`；验证状态：`VERIFIED`。

实际变更：将 `web/strategy_features/cross_section_profiles.py` 拆为共享配置/输出合同、
日期计算、股票计算和图构造模块，顶层保留原常量、图工厂、配置入口及测试兼容私有 helper。
配置入口同步 facade 与共享状态，确保 author hook、日期统计顺序、滚动补偿算法和异常行为
保持不变。

验证：`python -m pytest tests/strategies/test_native_strategy_profiles.py -q` 为 `28 passed`；相关
cross-section 模块 Ruff 通过；模块 `py_compile` 通过。原迁移测试此前已覆盖这些图工厂的
shared executor exact 输出，当前未改变策略参数或金融规则。

证据：日期/股票 helper 的 NaN、rank、threshold、unsupported family 和配置缺失分支均通过；
顶层 `_STANDARD_FEATURE_BUILDER` 的测试替换 seam 保持可用。新文件均低于 500 行，原 593
行文件已降为 37 行 facade。

剩余问题：维护性大文件总预算和 advisory complexity 仍待重审；`backtest_session_service`
及五个超限测试文件尚未拆分；完整 L21 门禁、Web27 真实 exact 和逐策略性能仍未完成。

下一任务：重跑维护性/复杂度审计，随后拆分 `app/backtest_session_service.py` 并验证运行时
会话合同。

### L21 维护性收口记录（四）（2026-09-10，进行中）

任务：L21 维护性收口；代码状态：`IN_PROGRESS`；验证状态：`VERIFIED`。

实际变更：将会话执行主体移入 `app/backtest_session_workflow.py`，顶层
`backtest_session_service.py` 保留公共 API、运行时合同、元数据/错误处理和可注入 hooks。
workflow 通过显式 `SessionWorkflowHooks` 接收顶层实现，保留现有 monkeypatch seam、嵌套诊断
隔离 host、五个 engine preset、失败 stage、运行事件和 metadata 处理；同时把上下文构造、
策略准备、universe、回测、诊断和摘要阶段拆成小函数。

验证：会话、运行身份和 override 定向测试 `23 passed`；两个会话模块 `py_compile` 与 Ruff
均通过。`app/backtest_session_service.py` 为 382 行、workflow 为 470 行，均低于 500 行。

证据：覆盖普通 panel、fixed_rebalance 跳过策略加载、策略加载失败、配置失败、执行失败、
universe 失败、nested diagnostics、logger cleanup 和 running metadata callback 的既有测试
均通过；未改变回测调用参数、交易规则或输出发布流程。

剩余问题：五个超限测试文件仍待拆分，维护性和 advisory complexity 总预算需重跑；完整
L21 门禁、Web27 真实 exact 与逐策略性能仍未完成。

下一任务：重跑审计确认会话拆分效果，然后拆分 `tests/backtest/test_plan_cache.py` 和
`tests/web/test_web_strategy_panel_migration.py`，保持测试覆盖内容不变。

下一步：L21；按既定 full gate 顺序执行未运行的本地门禁，随后尝试在网络恢复时重跑 Python 依赖审计，
再执行正式 Web27 15 对配对并绑定最终源码身份。

### L21 维护性收口记录（五）（2026-09-10，已完成代码收口，进入完整门禁）

任务：L21 维护性收口；代码状态：`CODE_COMPLETE_PENDING_FULL_GATE`；验证状态：`VERIFIED`。

实际变更：完成五组拆分测试文件的公共导入清理，并将 Web 样本执行器拆为资源状态、worker
规格、进程启动、资源监控和结果合并 helper；将并行 worker 计划容量计算移入
`backtest/engine_batch_parallel_plan.py`，将 mapped panel index 校验移入
`core/panel_storage_validation.py`；同时拆分策略排序校验、安全 AST 校验、冻结证据校验和
净值绘图辅助，保持原入口、错误语义、资源保护、输出合同和交易语义不变。同步更新维护性预算、
复杂度预算、模块 inventory 计数及其合同测试。

验证命令及结果：五组拆分测试与 hotpath 基线共 `236 passed, 2 skipped`；策略/面板/协议边界
定向测试 `81 passed, 3 warnings`，随后维护性相关合同 `76 passed, 3 warnings`；模块 inventory
专项 `6 passed`，`python tools/audit_module_inventory.py` 通过；`python tools/audit_maintainability.py`
通过（large files `22` 个、`15082` 行）；`python tools/audit_complexity.py` 通过（advisory
hotspots `24`、excess `67`、max `22`）；目标文件 Ruff、py_compile 均通过。资源警告来自离线
fixture 缺少稳定 manifest identity，不是本轮结果漂移。

证据：原五组测试拆分后覆盖内容未减少；模块新增路径已纳入 inventory/change-impact，维护性和复杂度
预算保持棘轮下降；未运行真实 Web27 正式窗口，未将 fixture、quick smoke 或 deferred resource
标记为 exact/performance 通过。

剩余问题：最终 `verify_changed.py`、完整作者门禁、全量质量/coverage/type/frontend/release
门禁、Python 依赖漏洞审计及 Web27 15 对正式 exact/逐策略性能仍待执行；可用内存不足时保留
`DEFERRED_RESOURCE`/`NOT_MEASURED`，不能声明重构完成。

下一任务：固定最终源码闭包，依次执行 `verify_changed.py`、`llm_authoring_gate.py`、
`full_quality_gate.py --profile full --gate-set all --include-web-build --include-topn-slice`、
release audit 和正式 Web27 配对；失败只修复本轮引入根因并重跑受影响门禁。

### L21 作者门禁记录（2026-09-10，已完成）

任务：L21 作者合同与离线引擎完整门禁；代码状态：`CODE_COMPLETE_PENDING_FULL_GATE`；验证状态：`VERIFIED`。

验证命令及结果：`python tools/verify_changed.py` 退出码 0；`python tools/llm_authoring_gate.py` 退出码 0，
作者合同与离线引擎链 `263 passed, 14 warnings`，offline smoke 通过。警告为依赖库
matplotlib/pyparsing 的弃用提示，不影响本轮门禁结果。

证据：作者能力、模板、策略检查、公共 API、结构化回测产物、offline 引擎链及迁移路径均通过；未将
quick smoke 或 fixture 结果当作 Web27 正式 exact/性能证据。未改变金融规则、参数含义、数据可见性、
交易语义或冻结输入。

剩余问题：完整 `full_quality_gate`、coverage/type/frontend/release 门禁、Python 依赖漏洞审计以及
Web27 15 对正式 exact/逐策略性能仍待完成；资源不足或网络失败继续保留为待验，不标记为通过。

下一任务：运行 `full_quality_gate.py --profile full --gate-set all --include-web-build --include-topn-slice`，
随后执行 release audit 与正式 Web27 配对验收。

### L21 完整门禁收口记录（2026-09-11，代码门禁完成，Web27 正式资源证据待验）

任务：L21 完整收口；代码状态：`CODE_COMPLETE`；本地门禁状态：`FULL_GATE_PASS`；正式 Web27
状态：`DEFERRED_RESOURCE` / `NOT_MEASURED`。

实际变更：补齐 descriptor-owned plan 在轻量 panel/curve/assess consumer 上的 author-hook
compatibility fallback，保持生产 descriptor 仍必须携带真实 `StrategyPlan`；将 quant runtime 的
共享合同通过 lazy API facade 暴露，清理静态 owner 反向依赖；恢复 stock feature partition
入口与 `batch_panel_parallel_execution` timing；补充 runtime host/transport、panel hot-store、
partition/index、parallel DAG 和 plan-cache 合同覆盖；更新工具索引与 27-owner Web drift baseline。
前端测试依赖升级到 `vitest` / `@vitest/coverage-v8` `4.1.11`，修复 GHSA-82fw-gwwq-j7x9
审计命中，未放宽零漏洞策略。未改变金融规则、信号可见性、交易语义、冻结输入或 Web current
generation。

验证证据：`output/tools/full_quality_gate/l21_full_all_20260911_v4.json` 的 `full/all` 门禁
`32/32` 步骤通过并保持 worktree identity 稳定。全量 V1 为 `3163 passed, 2 skipped,
9 deselected`，覆盖率 `82.48%`（分组 coverage 全部达到既定阈值）；边界 `130 passed`、
workspace `15 passed`、research trust `116 passed`、作者门禁 `263 passed`，依赖图
`modules=709 edges=2092 cycles=0`。维护性审计为 `large=22, large_lines=15082`，复杂度审计
为 `hard_hotspots=0, advisory_hotspots=24, advisory_excess=67`。Python 依赖审计 `95` 个依赖、
漏洞 `0`；前端 all/production 漏洞均 `0`，Vitest 单元 `33 files / 186 passed`，全源覆盖
`78.35% statements`，build 与 bundle 审计通过（最大 chunk `369011 < 500000`）。perf smoke
与 hotpath smoke 均通过；TopN `2025-05-16` 输出 `10/10`；external evidence `9 passed`。

正式 Web27 15 对 exact 与逐 owner 真实性能仍未执行：`output/tools/resident_luna_20260909_l20_001/web27_g2.json`
继续记录 `exact=DEFERRED_RESOURCE`、`performance=NOT_MEASURED`。该资源证据补齐前，不将本轮
代码门禁通过等同于 Web27 正式发布验收完成。

下一步：保留上述 deferred evidence，待可用内存/正式窗口资源恢复后运行 Web27 15 对 exact 与
逐策略性能配对，并绑定最终源码身份；日常改动继续按 `verify_changed.py` 与完整 CI 协议验收。

本记录写回后的收口检查：`python tools/verify_changed.py` 退出码 0，`git diff --check` 退出码 0
（仅保留既有 CRLF 转换提示）。

### Web27 正式验收资源重试记录（2026-09-11，仍待资源）

在用户释放部分内存后启动了新的正式命令：
`python tools/rewrite_acceptance.py --web-protocol output/tools/resident_luna_20260909_l00_001/web27_protocol.json
--baseline-root output/tools/resident_runtime_r0_20260909/baseline_source --candidate-root . --cases cold warm
--paired-runs 3 --json-out output/tools/resident_luna_20260911_web27_001/web27_g2.json`。

首轮发现并修复 `tools/rewrite_acceptance_capture_web_runner.py` 的隔离路径错误：baseline worker
的 cwd 是冻结源码根，但 spec 参数为相对路径，导致 `FileNotFoundError`；现改为传递绝对
`worker_spec.json` 路径，并新增回归测试。定向捕获/比较测试为 `5 passed`，Ruff 通过。

修复后使用新目录 `output/tools/resident_luna_20260911_web27_002/` 重试；本轮在第一个
baseline worker 启动前即因可用内存 `4826820608 < 4831838208` 被协议保护标记
`DEFERRED_RESOURCE`，没有任何 owner 形成完整 paired samples，未生成可接受 exact/performance
证据。当前资源仍不足，不调整正式预算、不缩小 owner/窗口、不使用部分样本宣称通过。

下一步：请继续释放至少约 1–2 GiB（建议关闭占用约 3.3 GiB 的开发进程），确认可用内存稳定高于
4.5 GiB 后，再用新输出目录重跑同一正式命令；只有 27 owner、cold/warm、每侧 3 次全部完成且
financial digest exact、性能无回退，才更新本计划的 Web27 状态。

### Web27 正式验收工具修复与探针记录（2026-09-11，仍待资源）

在用户要求重试后，使用新目录 `output/tools/resident_luna_20260911_web27_003/` 按冻结
27-owner、cold/warm、每侧 3 次协议启动正式验收。第 1 个 owner 形成了样本，但 baseline
隔离 worker 被 staged 源码路径安全检查拒绝，candidate 又因输出目录未完整物化及随后可用
内存低于 `4.5 GiB` 启动门槛而无法形成配对；报告 `status=FAIL`，未计入 exact/performance
通过。

修复：`tools/rewrite_acceptance_capture_web_worker.py` 仅在 disposable worker 内设置
`ALLOW_UNSAFE_STRATEGY_PATH=1`，并物化协议声明的六个 session-owned 输出目录；
`web/library_cache_publication._persist_library_outputs` 同步确保六个配置目录根存在并将
`stock_data`/`trade_data` 传给输出 writer。定向回归为 `8 passed`，相关 Ruff 通过。

随后用新目录 `output/tools/resident_luna_20260911_web27_probe_001/` 做 1 owner、cold、
1 对探针：baseline 真实完成，金融 digest 为
`c61f023b5ae6922220b173299f39d9fde69a1ba2060a9a395b5aa639beabc8a2`，六类输出目录均为
`true`；candidate 在启动前记录 `4730208256 < 4831838208`（约 4.40 GiB < 4.5 GiB）并
`DEFERRED_RESOURCE`。因此不能把探针或 `_003` 报告标为正式通过；旧报告和 current generation
均未删除或覆盖。

验证：`python tools/verify_changed.py` 退出码 0；正式 Web27 仍需在每个新 worker 启动前稳定
高于 4.5 GiB 后，用全 27 owner、cold/warm、每侧 3 次命令重跑，且必须满足金融 exact 与
逐项性能无回退。

### Web27 正式验收完整重试记录（2026-09-11，资源再次不足且存在已完成样本回退）

在用户释放部分内存后，以全新目录 `output/tools/resident_luna_20260911_web27_004/` 实际运行
冻结协议：27 个 owner、cold/warm、baseline/candidate 每侧 3 次。启动时可用内存约 `9.2 GiB`，
首个 owner 的两种 case 及第二个 owner 的 cold case 在两侧各完成 3 次；这 3 个完整 paired case
的金融 digest 均一致（分别为 `c61f023b5ae69222…`、`c9b8bbe963d9cca2…`）。随后可用内存降至
约 `3.7 GiB`，协议在其余 51 个 case 记录 `deferred_resource`，两侧报告均为 `inconclusive`，
顶层报告 `status=FAIL`，不能据此宣称 27/27 exact 或真实性能通过。

修正比较器后，已完成 case 仍有候选侧性能回退：`web:bulk_0215_rsi_reclaim` warm 的
`backtest_wall_sec` 中位数 `26.0259 -> 54.2888 s`、`wall_sec` `68.5538 -> 111.6143 s`；
`web:bulk_0312_rsi_reclaim` cold 的 `backtest_wall_sec` `12.0452 -> 13.4406 s`、`wall_sec`
`13.4732 -> 15.1147 s`，并伴随已完成样本 USS/WSET 增长。资源暂缓样本的启动耗时不再参与
性能比较，避免把 `deferred_resource` 误报成回退；该修正由 `tests/tools/test_rewrite_acceptance_compare.py`
回归覆盖。

证据：`output/tools/resident_luna_20260911_web27_004/web27_g2.json`（原始报告，保留未覆盖），
修正后的比较结论仍为 `FAIL`：`financial_exact=false`（完整 owner/case 集不齐），性能比较仅对
已完成 case 生效且发现回退。旧冻结目录与 Web current generation 均未删除或覆盖。

本轮验证：比较器、捕获与 Web session 定向测试 `9 passed`，Ruff 通过，`python tools/verify_changed.py` 退出码 0，
`git diff --check` 退出码 0。正式 Web27 状态继续保持 `DEFERRED_RESOURCE` / `NOT_MEASURED`；
下一次必须在更高且持续稳定的可用内存环境中，用不变的 27-owner、cold/warm、每侧 3 次协议重跑，
并先解释上述已完成样本的真实性能回退后，才可进入正式接受判断。
