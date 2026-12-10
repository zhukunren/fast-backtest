# V1 主执行链重构计划

Status: code-implemented / E08 validation paused at user request
Started: 2026-10-20
Completed packages: E00, E01, E02, E03, E04, E05, E06, E07
Next package: E08 (resume validation only when requested)

2026-11-14 保存断点：用户要求暂停测试并提交推送。本轮当前源码的真实模型 8 项、真实隔离专项
54 项（含四种信号引擎的 24 组完整金融产物 exact）、个人产物重新加载回放 1 项均通过；
类型及前端的 8 个标准分项检查通过。最近已完成的完整测试轮为 5976 passed / 1 failed /
8 skipped，覆盖率 83.95%；唯一失败是定时刷新在低内存下被准入保护拒绝，随后原用例足额资源复验通过。
第 12 轮完整门禁在全量 V1 回归期间按用户要求中止，不能记为 full/all 通过；required CI/release
和对应外部证据仍待完成。详细原始记录保留在 `output/tools/refactor_closeout_20261113/`。

2026-11-13 接续：E08 使用当前源码重新执行完整本地集成门禁，并修复作者工具循环依赖、发布文档的
绝对路径，以及普通 Web worker 的沙箱归属/回收。动态账户 NAV/DD 作为用户明确要求的新增适配，
由同一 broker 执行并纳入完整作者门禁。真实容器和当前模型单列复验；历史 Web29 的最终收益验收与
停止性能验收的用户范围不变。当前证据目录为 `output/tools/refactor_closeout_20261113/`。

## 目标与范围

用户已接受高成本重构，并要求先制定计划、随后执行。本计划重整 V1 主执行链的运行输入、
准备阶段、交易状态、输出事务和数据所有权。当前实现事实仍由 `CURRENT_ARCHITECTURE.md` 描述；
本文件中尚未完成的目标不能作为现有能力使用。

目标链路为：

```text
CLI / Web / authoring adapter
  -> one resolved session request
  -> prepare strategy, policies and data requirements
  -> execute with explicit run resources
  -> typed financial result
  -> diagnostic / report projections
  -> application-owned publication transaction
```

重构完成后，运行配置和策略只有一个确定来源；已准备任务不再接受覆盖参数；交易执行只修改
明确归属本次运行的账户状态；报告从计算结果投影；数据行空间及只读数组具有可追踪的所有权。

不会以新增 facade、搬移函数、减少行数或放宽检查作为阶段完成依据。每个新合同都必须替换真实
消费者中的旧决策逻辑。CLI、Web 和 Codex 策略生产的现有能力继续使用；不引入外部引擎插件或
第二套长期并行的 V1 实现。

## 持续成立的行为约束

- 信号时点、执行顺序、T+1、停牌、涨跌停、费用、现金可用性、持仓和 NAV 含义保持明确。
- 收益率组合、独立槽位和真实现金账户保留各自经济语义；共同实现只覆盖真正相同的规则。
- `single` 作者入口、信号交易段分析和实际成交评估不能因统一接口而被混为同一种计算。
- 策略源码、schema、因果性、行序、键和 OHLCV 校验保持；未知组合继续拒绝。
- 宿主的内存保护、账户隔离、隔离策略的会话寿命和缓存边界保持。
- 取消先于提交时不得发布；提交已经开始时保留既有提交语义。次生清理或通知错误不能替换原错误。
- 同名 Web / CLI 策略保持独立源码所有权；不提取跨策略公共公式。
- 不恢复已退役的兼容计算路径；短期入口适配必须注明移除位置和接续工作包。

## 工作包与依赖

### E00 — 当前工作面与基线

Status: done

- 起点为 `codex/engineering-simplification-20261020` 上的 `026e5bb6`。
- 本轮开始时存在发布导出、静态检查、验证提速和文档改动；它们保持原所有权，不整体覆盖或撤销。
- 保存本轮涉及文件的原文，运行变更规划器，确认没有未知路径。
- 会话、bootstrap、RuntimeHost、计划解析和 Web 执行的既有回归为 **94 passed**。
- 证据：`output/tools/execution_core_refactor_20261020/initial_plan.json`、
  `before_files.json`、`before_tests.xml`。

### E01 — 唯一会话请求与入口归一化

Status: done
Depends on: E00

落点：`app/runtime_request.py`、`app/backtest_session_service.py`、
`tests/runtime/test_session_request.py` 和现有 bootstrap / 会话测试。

实施：

1. 用类型明确的会话请求承接运行配置、输出政策、股票范围和唯一策略描述符。
2. 原有公开函数只在入口归一化一次；内部执行只接收会话请求和宿主资源。
3. 显式提供的 descriptor 在宿主与实际执行中必须相同；预加载策略实例从 descriptor 取得。
   未预加载的策略仍归准备阶段解析，其准备结果与计算上下文在 E02 收敛。
4. 拒绝相互冲突的 descriptor、策略实例和资源要求；拒绝同时给出显式运行请求与配置 overrides，
   防止 overrides 被静默忽略。
5. 默认调用也使用运行请求保存的配置快照；不再让宿主与执行分别持有不同配置来源。
6. 缓存从本次宿主资源取得，取消与日志身份贯穿同一请求。

退出条件：

- CLI、Web、作者工具的调用行为继续通过；冲突输入在宿主启动和清理输出前被拒绝。
- 显式请求的配置、run id、输出根和输出政策有直接回归；旧参数优先级逻辑从执行函数移除。
- 文档明确新的冲突拒绝行为。E01 不宣称策略准备和计算上下文已完全合并。

### E02 — 准备结果与运行状态分离

Status: done
Depends on: E01

落点：`app/runtime.py`、`app/runtime_bootstrap_service.py`、`app/pit_session.py`、
`backtest/context.py`、`backtest/orchestration/runner.py`。

实施：

- 将配置校验、策略加载、执行政策、股票池和数据需求解析形成类型明确的准备结果。
- 将账户、时序缓存、取消和进度句柄作为本轮执行状态注入；准备结果不持有上一轮可变账户。
- 消除两个 context 中重复携带并独立修改的策略、计划、配置字段；应用诊断状态留在应用层。
- 把任意 `object` 的能力探测收敛到所需的窄合同；不引入能够访问任意服务的容器。
- 宿主资源准入和取消检查先于昂贵准备操作；隔离策略绑定的回调不能成为跨请求缓存。

退出条件：准备完成后执行路径不再重新选择配置、加载策略或解析计划来源；连续运行、
取消后重跑、失败后重跑和隔离策略寿命均有行为证据。

### E03 — 计算结果与输出事务分离

Status: done
Depends on: E02

落点：`backtest/orchestration/`、`backtest/engines/contracts.py`、
`app/session_metadata.py`、`app/run_protocol_artifacts.py`、`web/execution.py`、
`web/library_runtime.py`。

实施：

- 计算入口消费准备结果并返回明确的计算结果；文件路径、展示和发布事务由应用 owner 负责。
- 将目前跨 session / orchestrator 的写盘顺序整理成明确的发布事务。
- 无输出计算不依赖输出目录锁；输出发布仍保留 READY/current、租约与失败回滚合同。
- Web 的运行产物和正式库产物继续履行各自职责，共用结果投影；避免把两次发布改成第二次计算。
- 保留信号交易段分析与实际成交评估的显式来源；输出投影不触发策略或引擎重算。
  账户模型与报告维度的解耦依赖 E04 的账户阶段边界，由 E05 完成。

退出条件：同一已选模式的计算结果可以供 CLI / Web 报告复用，评估来源保持明确；无输出计算没有输出目录副作用；
发布失败、租约失效和取消不会污染已发布版本。

### E04 — 统一真实账户的阶段调度与估值边界

Status: done
Depends on: E02

落点：`backtest/execution_state_machine.py`、`backtest/broker/`、
`backtest/static_allocation.py`、`backtest/target_weight/`、`backtest/portfolio_quotes.py`。

实施：

- 在共享 `SimpleBroker` 基础上，统一开盘、盘中、收盘、决策和日末估值的阶段合同。
- 信号建仓、固定调仓和动态目标生成各自产生明确意图；执行 owner 统一应用相同的成交和记账规则。
- 把重试、冻结目标、受阻卖出和可卖数量作为明确状态，避免不同 runner 各自维护隐式时序。
- 按各引擎实际金融含义迁移，不能让当日收盘资金反向支持当日开盘买入。

退出条件：三个真实账户路径使用同一阶段与账户提交边界；既有订单、成交、现金、持仓、
费用和净值逐项相等，新增规则的归属能直接定位。

### E05 — 槽位政策与分析方式的显式组合

Status: done
Depends on: E03, E04

落点：`backtest/engines/contracts.py`、`backtest/engines/registry.py`、
`backtest/engines/vectorized.py`、`backtest/context.py`、`backtest/orchestration/assessment_projection.py`；
共同规则沿用 `backtest/allocation/`、`backtest/netvalue/`、`backtest/evaluation/`。

实施：

- 明确区分数据范围、决策来源、账户模型和报告要求，由准备阶段检查合法组合。
- 将 `run_mode` 隐式选择的金融执行精度改为明确的模型/报告组合；旧模式适配保持原金融口径。
- 六个现有 preset 映射到显式政策；向量化实现保留其适用语义和速度。
- 实际成交评估从真实账本投影；信号交易段分析保留独立用途与标签。
- 只合并相同的费用、报价约束和估值规则；不把不同经济模型强行换成统一现金模拟。
- 未支持的风控和组合能力保持拒绝，不能借重构默认启用。

退出条件：底层共同规则不依赖引擎名字判断；preset 的差异可从政策声明读出，
历史模式的计算与评估含义保持清楚。

### E06 — 统一行空间、数组寿命和缓存身份

Status: done
Depends on: E02

落点：`core/panel_storage.py`、`core/panel_views.py`、`quant_runtime/row_space.py`、
`quant_runtime/stores.py`、`core/caching/plan_cache_keys.py`、`backtest/engine_batch*`、
`backtest/engines/decision_program_executor.py` 与 `factor_runtime/evaluator.py`。

实施：

- 为策略与因子运行共用稳定的资产/日期行空间合同，避免重复重建同一索引。
- 明确输入所有权、只读借用和临时工作区；在输入与作者输出边界验证，内部复用已封存数据。
- 缓存身份从确定的数据、计划和参数依赖构造，避免运行中反复把大数组转成 Python 列表。
- DataFrame 保留在需要它的作者接口和展示边界；数组型核心不为跨层传递而反复转换。
- 缓存淘汰、清理失败和租约释放继续按真实留存内存计费。

退出条件：同一行空间在实际计算链中复用，借用数组不产生隐藏写入或跨运行泄漏；
固定输入结果、NaN、dtype 和舍入顺序保持，记录实际内存与阶段耗时。

### E07 — 消费者迁移与旧入口移除

Status: done
Depends on: E03, E05, E06

落点：CLI / Web / Codex 作者工具、诊断复跑与批量 worker 的实际调用处，以及架构和 API 文档。

实施：

- 全部生产消费者接入准备、执行和投影三个明确边界。
- 删除已无生产调用的旧参数组合、独立解析路径和临时适配。
- 不改写具体策略公式，不将框架重构变成策略所有权合并。

退出条件：只有一条生产执行主链；新增运行参数或报告字段不再要求多层复制同一解析规则。

### E08 — 集成验收与收口

Status: implementing
Depends on: E07

对同一最终源码进行作者门禁、完整质量/覆盖率/类型/前端验收，以及所需的真实结果和性能比较。
资源不足和外部验证缺失按事实记录；旧版本证据不直接转移到新版本。该阶段只确认重构结果，
不改变 required CI、发布合同或任何现行门槛。

## 执行节奏

按 E00 → E01 → E02 → E03 → E04 → E05 → E06 → E07 → E08 推进。
每个工作包先检查实际消费者，再修改合同和实现，随后迁移消费者并删除被替代的旧逻辑。
文档随当前事实更新；计划中的后续能力始终标为 planned。

验证沿 `tools/verify_changed.py` 的现行路由执行：每个工作包做定向行为验证；真实消费者使用离线
实际执行链验证；框架改动运行 quick 性能诊断，涉及缓存、状态或热路径时补 hotpath。
作者公共面变更运行完整作者门禁。完整集成门禁按实质集成点和最终阶段执行，不因本计划降低覆盖。

每次交接登记：本次修改、已完成工作包、实际验证结果、未完成事项和下一落点。

## 执行记录

- 2026-10-20：E00 完成。E01 开始；基线 94 项通过，源码和文档初始状态已保存。
- 2026-10-20：E01 完成。新增 `SessionRequest`，会话内部改为仅消费已解析请求与本轮宿主资源；
  删除内部重复的 cfg、预加载策略实例、descriptor、产物政策及独立缓存参数。
  默认配置改用请求快照；描述符/策略/资源冲突和显式请求加非空 overrides 在准入前拒绝。
  没有新增生产模块或改变金融执行器，未预加载策略的准备仍由 bootstrap 完成。
- E01 验证：合同/会话/文档/层次边界 **145 passed**；真实引擎取消、元数据、CLI、诊断与
  导入足迹消费者 **83 passed**；Web 实际回测 **12 passed**；完整作者合同 **567 passed**，
  offline backtest 通过；两处改动源码的 Mypy、Ruff、全活动 Python 格式检查和依赖图检查通过。
  维护性与复杂度硬限通过，存量体积告警保持；通过规划器执行 perf/hotpath quick，结果仅为诊断。
- E01 证据位于 `output/tools/execution_core_refactor_20261020/`：`e01_contracts_final.xml`、
  `e01_consumers.xml`、`e01_web_real.xml`、`e01_authoring_final.json`、
  `e01_validation_plan.json`、`e01_diagnostics.json`。本轮没有据此宣称全量发布或真实 Web27 验收完成。
- 下一落点为 E02：将 bootstrap 的策略/政策/股票池准备结果变成明确合同，再让计算 context 从该
  合同构建；应用日志与诊断状态继续独立拥有，避免用一个更大的通用 context 代替原来的重复字段。
- 2026-10-20：E02 完成。`RunPreparation` 在准备阶段收集业务输入，完成后由同一个
  `PreparedBacktest` 替换；应用与计算上下文共用封存记录。`run_prepared_backtest()` 只创建本轮状态，
  直接调用适配器也使用同一准备函数；作者 hook / single 的补充编译从状态分配阶段移到准备阶段。
- E02 的取消与提交使用 `RunControl`；并行预算继续使用原有资源协议。新建上下文绑定失败关闭自己的
  日志并保留原异常，既有上下文重用则在变更前拒绝。日期窗口直接复用交易日历校验，保留原值，
  不通过字符串转换放行数字日期。日志、诊断、文件锁和发布事务尚未迁出，继续由 E03 接续。
- E02 验证：最终合同/日期/上下文/文档/层次回归 **271 passed**；独立金融 golden、费用/账本、
  取消和 CLI 等消费者检查 **119 passed**；最终 Web 实际回测 **12 passed**；最终串行完整作者门禁
  **567 passed**，offline backtest 通过。两套既有 Mypy 门禁及六处改动源码的附加类型检查通过；
  Ruff、格式、依赖环和维护性硬限检查通过。规划器执行 perf/hotpath quick 与既有固定日期 TopN 检查通过，
  不将这些诊断解释为真实全市场或正式配对性能证明。
- E02 证据目录为 `output/tools/execution_core_refactor_20261020/e02/`：`contracts_window_final.xml`、
  `financial_consumers.xml`、`web_real.xml`、`authoring_gate_serial_final.json`、`validation_plan.json`
  和 `diagnostics.json`。一次并发作者复验因 Web 测试临时策略文件被清理而失败，原
  `authoring_gate_final.json` 保留；停止并行消费者后完整串行复验通过，检查范围和规则没有放宽。
  后续不得并行运行会增删生成策略文件的回归与全树源码扫描。
- 下一落点为 E03：整理输出目录锁、结果投影、元数据和 generation 发布的事务归属，
  使无输出计算没有输出目录副作用，同时保留取消截止点、租约、READY/current 与回滚语义。
- 2026-10-20：E03 完成。`run_prepared_backtest()` 只返回计算结果，移除输出目录锁、策略合同写盘、
  图表和 generation 发布；计算 context 删除延期发布字段，引擎配置与服务删除输出路径。
  会话显式暂存结果、收集诊断、输出摘要，再进入元数据和 generation 完成提交。
- 单股计算返回信号、行情与交易帧；CSV 和图表消费这些帧，不再读取可能属于旧轮次的平面产物。
  原低层单股写出作为独立对照，净值和三份 CSV 字节一致。直接 `run_backtest()` 保留短期写出适配，
  E07 继续迁移。没有新增生产模块，金融阶段顺序与各引擎账户含义保持。
- E03 验证：合同/生命周期/发布/文档 **263 passed**；金融 golden、费用/账本、评估、Web 投影、
  generation 与旧 lease 发布拒绝等 **185 passed**；依赖边界、导入足迹与 single 全链 **60 passed**；
  Web 实际回测 **12 passed**；串行完整作者门禁 **567 passed**，offline backtest 通过。
  新增输出事务专项包含 31 项，覆盖 NONE/FULL 的六引擎 11 种模式组合、同结果投影、单股 CSV
  对照，以及暂存后四种中断；这些用例已包含在前述套件中，不另行累加。
- 两套 Mypy 门禁和 13 处生产文件的附加类型检查、Ruff、1149 个活动 Python 文件格式检查通过。
  输出控制的类型依赖回环已消除，依赖图为 796 模块、2483 条边、零环；维护性/复杂度硬限通过，
  存量体积告警保留。规划器映射本阶段 23 条变更路径，没有未知路径；perf/hotpath quick 与既有
  2025-05-16 TopN 切片通过，仅作为诊断，不构成正式性能非回退或真实全市场验收。
- E03 证据目录为 `output/tools/execution_core_refactor_20261020/e03/`：`contracts_final.xml`、
  `financial_publication_final.xml`、`boundaries_single.xml`、`web_real.xml`、`authoring_gate.json`、
  `validation_plan.json`、`diagnostics.json` 和 `summary.json`。
  文件/显示/发布边界在本阶段关闭；账户模型与报告组合的解耦明确保留在依赖 E04 的 E05，
  没有将当前 curve/assess 宣称为相同执行精度。下一落点为 E04：统一真实账户阶段调度与估值边界。
- 2026-10-20：E04 完成。`AccountPhases` / `run_account_days()` 为 broker、固定调仓和动态目标仓位
  固定同一账户阶段顺序；每天先推进结算、记录首笔成交位置，再执行开/收盘卖买、同日退出、
  日末快照和下一期决策。删除固定调仓内部的买卖排序分支与动态目标 runner 的独立每日循环。
- 固定调仓的 `RebalancePlan` 将开盘数量和现金预留封存，日状态只保留本交易日计划；
  动态目标的 `TargetSnapshot` 复制权重和资格集，`OpenOrderAttempt` 明确卖出、买入阶段状态。
  买入不能越过卖出阶段，执行中不能替换目标，失败买入阶段不能从半处理候选继续。
  受阻退出、跨日重试、T+1、同日交易政策与原有费用/现金规则保持，资产仍由同一个 `SimpleBroker` 修改。
- `portfolio_quotes` 单一拥有 `AccountMark`、阶段估值和每日账户快照。严格目标账户仍拒绝无有效
  当前/历史估值与非法账户状态；另外两条路径保留原缺价回退政策。成交资格与估值有效性仍分开检查。
  没有新增生产模块，没有把槽位账户改造成真实现金账户，也没有引入新的盘中撮合假设。
- E04 验证：修改前基线 **134 passed**；最终 37 个金融/生命周期/文档套件 **464 passed**，
  包含 29 项新共享阶段测试与 3 项新增目标状态测试；Web 实际回测 **12 passed**；
  串行完整作者门禁 **570 passed**，offline backtest 通过。两套 Mypy 门禁和 8 处改动生产文件的
  附加类型检查、Ruff 与 1150 个活动 Python 文件格式检查通过；依赖图 796 模块、2487 条边、零环。
- 修改前保存的金融 oracle 为 **16/16 exact**：三个账户路径的五种 curve/assess 组合、固定调仓
  四种买卖时点乘以有/无费用，以及动态目标的普通、受阻开盘和缺行情情景。
  对照包括完整订单、成交、现金、持仓、净值和动态目标/意图表，并保留行序与 dtype。
  复现命令为 `python output/tools/execution_core_refactor_20261020/e04/capture_parity.py`；
  修改前的 `financial_before.json` 禁止覆盖，不将同实现两次运行当作旧版本对照。
- E04 规划器映射 17 条路径、零未知路径；perf/hotpath quick 和既有 2025-05-16 TopN 切片通过。
  这些是诊断，不能替代真实配对性能和正式发布验收。维护性与复杂度硬限通过；24 个大文件的
  聚合告警保留，复杂度 advisory 为 22 处，未修改任何阈值。
- E04 证据位于 `output/tools/execution_core_refactor_20261020/e04/`：`financial_contracts_final.xml`、
  `financial_before.json`、`financial_after.json`、`financial_parity.json`、`web_real.xml`、
  `authoring_gate.json`、`validation_plan.json`、`diagnostics.json`、`summary.json`。
  下一落点为 E05：在共同账户阶段上明确数据范围、决策来源、账户模型和报告要求，保留现有 preset 的经济含义。
- 2026-10-20：E05 完成。`PreparedBacktest.execution` 固定 `ResolvedExecution`，显式区分数据范围、
  决策类型/来源、账户模型、计算任务和报告用途。旧 engine/run_mode 仅在准备阶段转换；
  执行路由、引擎请求和报告消费同一政策，不再从配置字段重复推导。
- `engines.contracts.ENGINE_DEFINITIONS` 单一声明六种 preset 的金融政策，注册表将同一不可变定义
  与惰性 factory 绑定，模式和产物能力由政策派生。准备上下文只依赖合同，政策不反向依赖工厂；
  无新增生产模块，零依赖环和原运行时导入预算均保持。
- `RunSpec` 只包含日期范围，`EngineSpec.calculation` 明确金融计算。向量化 preset 按
  close-returns / cash-slots 以及 segments / aggregate / ledger 分支，不再使用引擎名称或模式
  选择计算。三种旧槽位/收益模型的 `assess` 仍评估信号交易段，broker/动态目标仍评估实际账本；
  `slot_broker.execution_kinds` 据实际模式派生为 vectorized 与 ledger，不改变任一模式的结果类型。
- 动态目标引擎只执行账户，实际成交与终端持仓的评估交易段改由 `project_ledger_assessment()` 生成，
  复用原净值、成交和持仓，不重复下单。结果 diagnostics 记录解析后的 execution profile。
  T+1、收盘决策/次日开盘、缺价、受阻重试、费用和未支持能力的拒绝规则保持。
- E05 验证：修改前专项 **109 passed**；最终 66 个金融、路由、会话、输出与边界套件
  **813 passed**，包含 31 项新政策测试；真实 Web 回测 **12 passed**；
  串行完整作者门禁 **570 passed**，offline backtest 通过。
  两套 Mypy 门禁、11 处改动生产实现的附加类型检查、Ruff 与 1151 个活动 Python 文件格式检查通过。
- 修改前保存的 **22/22 exact** 金融 oracle 覆盖六引擎 11 种受支持模式、固定调仓四种买卖时点
  乘以有/无费用，以及动态目标普通、受阻开盘和缺行情；完整金融产物保持行序、dtype 与数值。
  复现命令为 `python output/tools/execution_core_refactor_20261020/e05/capture_parity.py`，
  原 `financial_before.json` 保持不可覆盖。新的实际计算专项还验证：相同政策下改变引擎标签或旧配置
  模式，金融结果逐帧 exact；准备后修改配置不能重路由；评估投影不修改原执行结果。
- E05 规划器映射 27 条路径、零未知路径；perf/hotpath quick 和既有 2025-05-16 TopN 切片通过，
  不构成全市场性能非回退或正式发布验收。依赖图 796 模块、2491 条边、零环；维护性/复杂度硬限
  通过，24 个大文件聚合告警与 22 处复杂度 advisory 保留，没有放宽阈值或导入预算。
- 证据位于 `output/tools/execution_core_refactor_20261020/e05/`：`financial_contracts_final.xml`、
  `financial_before.json`、`financial_after.json`、`financial_parity.json`、`web_real.xml`、
  `authoring_gate.json`、`validation_plan.json`、`diagnostics.json`、`dependency_graph.json`、`summary.json`。
  下一落点为 E06：统一行空间、数组寿命和缓存身份，减少重复规范化、哈希与复制，同时保留边界校验。
- 2026-10-21：E06 完成。策略 `RowSpace.from_panel()` 在同一面板内复用行空间与 `PanelIndex`
  数组，因子 `from_frame()` 使用同一索引构造算法；原策略 int32、因子 int64 id 保持。
  horizon 视图借用基础索引并按完整日历精确定位，缺目标行情仍记 -1；按行 Python 字典改为索引查询视图。
- 布局身份升级为包含实际资产/日期排列及 dtype 的封存数组摘要，补齐原仅靠集合和分组长度无法区分的
  缺行情位置。RowSpace 身份包含资格、可用性、日历及目标映射，因子评估同一对象直接复用，异实例校验
  完整身份。NodeCacheKey 字段和序列化协议保持，构造时计算一次 digest，查找不再反复序列化。
- 外部 DataFrame 和作者输出在边界复制；内部已封存 FeatureStore 输出专门借用，带可写父存储的
  只读 view 被拒绝。切片的 store 字节计数覆盖完整底层存储并去重；无 PIT 列时的默认可用性 mask
  是只读标量广播，不增加按行常驻缓冲区。mapped snapshot 的租约、缓存失效和清空失败计费保持。
- 批量入口只把 PricePanel、内存估计字节数和 sidecar 交给执行，不再保留仅用于并行内存估算的
  DataFrame。估计包括输入深度内存与位置索引；原 worker 门槛、资源预留和缩量规则保持。
  原输入别名测试改为外部隔离和内部分区共享的双重断言，没有移除金融、内存额度或资源清理断言。
- E06 验证：修改前专项 **139 passed**；最终 88 个金融、panel、缓存、资源、会话与边界套件
  **1091 passed**，包含 28 项新所有权/布局测试及 4 项新增因子行空间测试；真实 Web 回测
  **12 passed**；串行完整作者门禁 **574 passed**，offline backtest 通过。
  修改前冻结的六引擎及账户边界 oracle 为 **22/22 exact**，包括 NaN、dtype、行序和完整金融产物。
- 两套受管 Mypy 门禁通过，4 个核心布局/身份文件的附加类型检查通过；对额外 8 文件用修改前源码
  shadow 对照，类型错误从 31 降至 26、无新增。该额外范围仍有存量类型债务，未宣称全部清零。
  Ruff 与 1152 个活动 Python 文件格式检查通过。依赖图 796 模块、2496 条边、零环；
  原导入预算保持，没有新增生产模块。维护性/复杂度硬限通过，24 个大文件与 22 处复杂度 advisory 保留。
- 固定 20 万行、每阶段三次带 tracemalloc/RSS 采样的诊断全部留档。因子行空间构造中位数
  2.609s → 0.852s，tracemalloc 峰值中位数约 67.7MB → 26.6MB；重复适配、身份读取和节点键读取
  使用封存缓存，详见逐样本报告。输入封存因独立复制有所增加：0.211s → 0.223s、峰值约
  17.8MB → 21.0MB；执行链随后不再持有原始 DataFrame。上述结果只描述固定输入及重复热访问，
  不代表全市场性能非回退或发布验收。
- 规划器映射 23 条改动路径、零未知路径；perf/hotpath quick 与既有 2025-05-16 TopN 切片通过。
  证据位于 `output/tools/execution_core_refactor_20261020/e06/`：`contracts_final.xml`、`web_real.xml`、
  `authoring_gate.json`、`financial_before.json`、`financial_after.json`、`financial_parity.json`、
  `stages_before.json`、`stages_after.json`、`stage_comparison.json`、`type_comparison.json`、
  `validation_plan.json`、`diagnostics.json`、`dependency_graph.json` 与 `summary.json`。
  原金融及阶段基线禁止覆盖；下一落点为 E07：迁移生产消费者，移除无用途的旧参数和兼容入口。

- 2026-10-26：E07 完成消费者迁移。CLI、Web、作者工具、结构化验证与诊断复跑均使用
  `run_backtest_session(SessionRequest, ...)`；配置覆盖只在适配器执行一次。预加载策略只由 descriptor
  提供，会话不再接受 cfg、runtime_request、策略实例、产物政策、资源或缓存的第二套输入。
  删除 `run_backtest_session_with_overrides()`、`SessionRequest.resolve()` 及 CLI/作者工具的签名探测。
- 离线、profile、批量、策略 smoke 和验收采集工具显式使用准备、执行、结果投影边界。
  删除生产 `run_backtest()` 和 `create_backtest_context()`；重复测试输入的组合辅助仅在
  `tests_support`。投影使用执行时的同一 RunControl；quiet smoke 的准备失败仍进入原清理边界。
- 删除无生产调用的整批特征/信号缓存、旧批次键、恢复/发布入口与 scheduler 的 DataFrame 适配。
  节点缓存保留并发去重、失效、字节/条目上限、发布前计费与清理失败合同；统计字段有明确类型。
  并行调度要求已估算的非负整数字节数，保持 600/2048/8192 MiB → 1/5/24 worker 等原预算断言。
- E07 验证：修改前 158 项入口/缓存回归通过；最终合同与消费者回归 **1278 passed / 1 skipped**，
  跳过项为需要显式不可变镜像的真实 Docker 测试。真实 Web **12 passed**；串行完整作者门禁
  **574 passed**，offline backtest 通过；额外 FULL 产物采集真实执行成功。原 22 组金融 oracle
  **22/22 exact**，保留订单、成交、现金、持仓、净值、行序与 dtype。
- 两套受管 Mypy 门禁通过（19/67 文件）；20 个改动生产文件的源码 shadow 对照为
  **78 → 22** 个存量类型问题、无新增。附加范围仍未全部清零，门禁与忽略规则没有放宽。
  E07 的 57 个 Python 文件 Ruff 与格式检查通过，前端 `vue-tsc -b && vite build` 通过。
  当前依赖图为 807 模块、2520 条边、零环；维护性/复杂度硬限通过，24 个大文件与 22 处复杂度
  advisory 保留。计数包含工作区中其他任务新增的策略，E07 没有新增生产模块或改写策略公式。
- 原规划器全仓 `python_format` 检查仍失败：11 个其他任务新增的生成策略/研究辅助文件与
  `web/task_store.py` 尚未格式化。原失败日志保留，未改这些文件或缩小仓库检查范围。
  随后继续由同一规划器执行 perf/hotpath quick 及既有 2025-05-16 TopN 切片，均通过；这些仅为诊断，
  不构成全市场性能或正式发布证明。全仓格式问题、真实 Docker 证据及完整 CI/release 留待 E08 收口。
- E07 证据位于 `output/tools/execution_core_refactor_20261020/e07/`：`contracts_final.xml`、
  `web_real.xml`、`authoring_gate.json`、`financial_before.json`、`financial_after.json`、
  `financial_parity.json`、`direct_full_output.json`、`type_comparison.json`、`validation_plan.json`、
  `diagnostics.log`、`remaining_diagnostics.json`、`dependency_graph.json`、`docs_final.xml` 与 `summary.json`。
  下一落点为 E08：对同一最终源码执行集成验收，保留并明确处理上述未完成的全仓/外部验证。
