# V1 清债与架构优化实施方案

Status: active
Created: 2026-07-24
Scope: V1 + Web + `src/jshs`
Execution mode: sequential small PRs

本文是后续新对话实施清债和架构优化的活动执行合同。它不替代
`CURRENT_ARCHITECTURE.md` 的架构事实源，也不替代
`MAINTAINABILITY_DEBT_REGISTER.md` 的债务棘轮；本文负责规定实施顺序、
每个工作包的边界、验证命令、完成条件和无法取得额外数据时的证据边界。

---

## 1. 目标

在不增加外部数据、不新增 engine/run mode、不改变既有交易语义的前提下，完成以下工作：

1. 让当前 HEAD 的测试、覆盖率、性能和工作树身份形成新鲜、可核验的基线。
2. 修复 V1 已识别的资源生命周期和测试基础设施问题。
3. 为核心交易、状态机、并发隔离和前端状态流补足可用现有 fixture 完成的安全网。
4. 拆分低风险大文件，收紧 Web、app、data 内部职责。
5. 分阶段拆分四个最高优先级核心函数，降低复杂度和状态耦合。
6. 扩大分组覆盖率和渐进 Mypy 边界，建立只降不升的产品代码债务指标。
7. 明确无法验证的真实数据偏差与发布证据，不用合成数据冒充真实数据认证。

本文追求的是行为等价、资源所有权明确、回归可定位和预算持续下降，不追求目录美化或一次性“清零”。

---

## 2. 现实约束与证据边界

### 2.1 当前可用条件

- 当前 Git 仓库、现有源码、配置和测试。
- `tests_support/fixtures/offline_smoke` 及仓库已有合成/离线 fixture。
- 已存在的 perf/hotpath baseline。
- 现有 V1/Web 单元、集成、离线 E2E、artifact 和缓存测试。
- 本机可用的 Python/Node 工具链。

### 2.2 当前不可用条件

- 新的 point-in-time 股票池、历史指数成分、退市样本或企业行动数据。
- 新的固定真实行情快照或可用于新旧版本 A/B 的额外数据集。
- 新的券商/模拟盘成交记录。
- 可替代真实数据的外部基准结果。

### 2.3 明确延期的事项

以下事项标记为 `deferred_external_data`，不属于本轮完成条件：

- 幸存者偏差、历史成分生效、退市覆盖和企业行动的完整实证审计。
- 固定真实数据新旧版本 A/B。
- 基于真实数据的配对 RSS 认证。
- 用券商或模拟盘记录校准成交、滑点和容量模型。
- 依赖新增真实数据的结果 oracle。

处理规则：

- 不为这些事项伪造“通过”证据。
- 不用现有合成 fixture 宣称完成真实数据偏差审计。
- 不因这些事项阻塞可由现有 fixture 验证的结构清债。
- 在最终报告中保留 `deferred_external_data`，并明确当前结果不是生产资金认证。
- 将来数据条件具备时，另立独立验收项目，不回填或改写本轮历史证据。

### 2.4 本轮仍可严格验证的内容

- 同一输入下的行为等价和确定性。
- 交易日期排序、T+1、窗口末处理、停牌/无量/涨跌停等既有合同。
- 现金、持仓、订单、成交和净值之间的不变量。
- serial/parallel、panel/逐股等已有离线路径的一致性。
- cache/artifact 的所有权、异常清理、原子发布和损坏拒绝。
- 配置、缓存和 session 的进程内隔离。
- 当前离线 fixture 上的性能与 RSS 回归。
- Web 后端合同、前端纯函数、组件和异步状态流。

---

## 3. 范围

### 3.1 纳入

- `app/`
- `backtest/`
- `config/`
- `core/`
- `data/`
- `integrations/` 中仍被 V1 保留的兼容入口
- `runtime_lifecycle/`
- `src/jshs/`
- `strategies/`
- `strategy_library/`
- `tests/`、`tests_support/`
- `tools/` 中 V1 验证与门禁工具
- `trading/`
- `web/` 和 `web/frontend/`

### 3.2 排除

- `projects/engine_v2/`
- `projects/engine_v3/`
- 新 engine、新 run mode、新缓存层和新数据源
- 策略收益优化、候选搜索和参数调优
- 公开 API 功能扩张
- 真实资金生产认证
- 与本轮清债无关的全仓改名、格式化或目录搬迁

若工作包意外需要修改 V2/V3，立即停止并将该依赖记录为边界问题，不得顺手处理。

---

## 4. 起始事实与重新基线要求

2026-07-24 只读审计得到以下参考值：

- V1/Web：`1518 passed`，耗时 `143.72s`。
- Ruff 通过。
- V1 contract Mypy 和 `src/jshs` Mypy 通过。
- maintainability audit：硬超限 `0`；500 行存量为 `68` 个文件 / `53,054` 行。
- complexity audit：硬热点 `0`；复杂度 15 热点 `41` 个 / excess `216` / max `29`。
- 手工产品代码统计约有 `32` 个运行时文件超过 500 行。
- 前端没有 `*.test.*` 或 `*.spec.*`，`package.json` 没有 test script。
- 仓库中最新可见完整 full-gate 报告属于旧提交，不证明当前 HEAD。

这些数字只用于说明起点，不是后续 PR 可直接引用的正式基线。`WP-00` 必须在实际开始实施的 clean HEAD 上重新测量，并将新结果写入本文件的进度表。若新结果不同，以 `WP-00` 的同 SHA 报告为准。

`MAINTAINABILITY_DEBT_REGISTER.md` 已记录本次实施前扫描值，但它不替代 clean HEAD
基线；在 `WP-00` 后必须用同 SHA 审计结果同步更新。

---

## 5. 总体实施规则

### 5.1 PR 规则

- 一个 PR 只处理一个工作包或一个工作包中的一个明确阶段。
- 文件搬迁、行为修改、性能优化不得混在同一个 PR。
- 纯结构 PR 不改变公开签名、异常类型、错误文本、日志 TAG、DataFrame schema、列顺序、dtype、排序键或结果原因文本。
- 行为修复必须先有失败测试，并独立于结构拆分提交。
- 不增加永久 compatibility wrapper、双实现、feature flag 或动态 registry。
- 不引入万能 `Context`、`Manager`、`Service` 或无明确领域含义的 `utils.py`。
- 新的状态对象必须最小、类型明确，并区分只读输入、可变状态和诊断结果。
- 不删除测试来降低行数，不按任意行号切分测试文件。
- 不提高复杂度、文件行数、runtime import、性能或 RSS 预算。
- 指标改善后，必须在同一 PR 下调精确棘轮，不能留下 stale budget。
- 结构 PR 中禁止更新 perf/hotpath baseline；若确需更新，另开证据充分的 baseline PR。

### 5.2 确定性规则

- 文件列表继续使用 case-insensitive 排序。
- 所有 shift/rolling 前继续按 `trade_date` 排序。
- 新增集合到列表的转换必须显式稳定排序。
- serial/parallel 结果必须在领域可观察输出上保持一致。
- 不依赖 dict/set 的偶然迭代顺序生成 order id、slot id 或报告行。

### 5.3 完成定义

一个工作包只有同时满足以下条件才可标记 `completed`：

1. 代码和测试边界符合工作包描述。
2. 聚焦测试通过。
3. 本文验证矩阵要求的所有命令通过。
4. Git diff 中没有无关改动、生成缓存或本地凭据。
5. 相关预算没有上升，改善后的预算已下调。
6. 本文件进度表记录 commit、验证命令和证据路径。
7. 文档事实与代码一致。

---

## 6. 分阶段工作包

工作包按顺序执行。除明确写明可并行外，不应跳过前置工作包。

### 实施前置：计划进入版本历史

`WP-00` 要求 clean HEAD，因此本方案和两个索引必须先进入版本历史：

- `docs/architecture/V1_DEBT_ARCHITECTURE_IMPLEMENTATION_PLAN_2026-07-24.md`
- `docs/architecture/README.md`
- `docs/README.md`

如果新对话开始时这三份文档仍未提交：

- 先检查 dirty worktree 的精确文件列表。
- 只有在 dirty 内容恰好是上述三份计划文档，且用户明确要求提交时，才创建 docs-only 计划采纳提交。
- 如果还有任何其他未提交内容，保留原状并报告；不得自动 stash、restore、reset 或把无关改动混入计划提交。
- 计划提交完成且工作树 clean 后，才开始 `WP-00`。

该 docs-only 提交不代表任何清债工作包已经完成。

### Phase 0：冻结当前事实

#### WP-00：clean HEAD 基线

类型：只读验证，不改生产代码。

操作：

```powershell
git status --short
git rev-parse HEAD
python tools/audit_full_release.py
python tools/audit_ci_constraints.py
python tools/audit_maintainability.py
python tools/audit_complexity.py
python -m mypy --config-file mypy-v1-contracts.ini
python -m mypy src/jshs
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-baseline-<short-sha>.json
```

验收：

- 开始时工作树 clean。
- full-gate 报告 `status=completed`、`ok=true`、`identity_stable=true`。
- 报告 commit 等于 `git rev-parse HEAD`。
- 记录测试数、覆盖率、maintainability、complexity、perf、hotpath、runtime import 和前端 bundle 数据。
- 更新本文件进度表以及 `MAINTAINABILITY_DEBT_REGISTER.md` 的当前数字。

停止条件：

- 任一 required gate 失败时，不进入后续结构工作。
- 对每个失败建立独立的 `WP-00-FIX-nn`，先恢复基线。
- 不允许用旧报告、提高阈值或刷新性能 baseline 使基线变绿。

#### WP-01：full-gate 证据新鲜度校验

类型：低风险工具和 CI 改进。

目标：避免仓库继续引用不属于当前 commit 的完整门禁报告。

实施：

- 增加一个小型报告校验入口，验证 profile、required steps、Git SHA、dirty 状态和 identity stability。
- CI 生成 `ci-<full-sha>.json` 后立即校验，再上传 artifact。
- 本地 dirty 报告可以诊断，但不得标记为 release evidence。
- 不使用可变 `latest.json` 作为发布证据。

验收：

- 错误 SHA、dirty、缺 step、失败 step 和不稳定 identity 都返回非零。
- 当前 SHA 的 clean 完整报告通过。
- 该工具本身有单元测试。

#### WP-02：pytest 临时目录和默认收集范围

类型：低风险测试基础设施。

实施：

- 修复 `_pytest_tmp` 中 `tmp_path_*` 历史目录积累。
- session 使用单一、可识别的 `run_<id>` 根目录，并避免并发运行互删。
- 删除失败输出明确路径；CI 中失败，本地至少发出 warning。
- 尊重显式 `--basetemp`，不得回退到用户 Home。
- 让根 `pytest` 默认收集 `tests` 和 `web/tests`，或在唯一入口中显式保证二者都被收集；不得维持两个含义不同的“全量测试”。

验收：

- 连续两次运行后顶层不新增孤立 `tmp_path_*`。
- active、stale、非法路径、并发 run 和删除失败路径均有测试。
- 全量测试数量与显式执行 `tests web/tests` 一致。

### Phase 1：先补安全网和资源所有权

#### WP-10：batch shared cache 生命周期

类型：聚焦行为修复，优先级最高。

目标文件：`backtest/engine_batch.py`。

问题：`owned_shared_cache.cleanup()` 位于正常返回末尾；创建 shared cache 后发生异常时可能漏清理。

实施：

- 明确外部注入 cache 与函数内部创建 cache 的所有权差异。
- 用 `try/finally`、小型 owner 对象或 `ExitStack` 保证 owned cache 恰好清理一次。
- worker 仍只能 attach/read，不能获得 cleanup 权限。
- cleanup 失败保留原始业务异常，并记录结构化告警。

验收：

- 正常结束、panel 提前返回、market-rank 异常、并行异常和 cleanup 自身异常均有测试。
- 外部 cache 不被关闭。
- owned cache 在所有退出路径恰好 cleanup 一次。
- runtime import footprint 不增长。

#### WP-11：核心函数 characterization tests

类型：只加测试，不改生产行为。

目标函数：

- `backtest.metrics.engine_metrics_trade_ops.build_trades_result_from_signals`
- `backtest.slot_broker.build_slot_broker_risk_fills`
- `backtest.engine_batch.run_backtest_all_stocks`
- `backtest.allocation.allocator.build_trade_segments`

最低覆盖场景：

- 两种 buy/sell timing、T+1、末日买入、孤立卖出、未平仓结算和止损阈值。
- `direction_override` 的 index、长度、列名和触发位置。
- strategy fill 后再 risk fill、风险降低和恢复、partial fill、lot rounding、现金不足、费用和滑点。
- 多 slot 稳定排序、连续 order id、现金和股数逐笔守恒。
- serial/parallel fallback、panel 快路径、market-rank 注入和缺行情路径。
- group cap、reentry、slot ownership、缺 next bar、停牌/无量和窗口末处理。

测试原则：

- 比较领域结果和合同，不断言私有 helper 的存在。
- 固定输出 schema、排序、原因文本和诊断计数。
- 使用已有 fixture 或最小合成输入，不新增外部数据依赖。

#### WP-12：离线不变量与确定性

类型：测试增强，可与 WP-11 分多个 PR 顺序执行。

新增不变量：

- `cash + position market value == total equity`，使用项目既有舍入规则和容差。
- 无订单不得有成交，无成交不得改变持仓。
- 股数非负，卖出量不超过可卖持仓。
- 无合法 held quote 时不得凭空生成 fill。
- 同一输入重复运行两次，归一化结果 hash 一致。
- 输入行重新排列后，按合同排序的结果一致。
- 已支持的 serial/parallel、panel/逐股路径输出一致。

注意：这些不变量证明的是实现内部一致性，不证明真实市场偏差已经消除。

#### WP-13：session 配置和运行状态隔离

类型：中风险架构安全网。

实施顺序：

1. 盘点 V1/Web 运行中对 `os.environ`、模块级可变状态和进程 cache 的写入。
2. 为两个不同配置的 session 增加交错或并发测试。
3. 对框架自有状态优先改为显式 config/context 传递。
4. 第三方策略若修改模块全局状态，继续要求进程隔离或调用方串行化，不承诺无法保证的线程安全。

验收：

- 两个 session 的配置、缓存、输出目录和结果身份互不污染。
- session 结束后框架自有环境覆盖全部恢复。
- 普通 session 不调用进程级 reset。
- 不引入仓库级全局锁来掩盖状态所有权问题。

#### WP-14：前端测试基础

类型：低到中风险前端基础设施。

实施：

- 引入与当前 Vite/Vue 兼容的 Vitest、Vue Test Utils、DOM environment 和 coverage provider。
- 第一批测试覆盖 API 成功/HTTP 错误/网络错误/非 JSON、持仓聚合、收益热图、图表数据转换和小型组件空状态。
- 第二批覆盖目录加载、搜索/筛选/排序、回测提交、运行中禁用、成功、失败恢复、详情和比较页。
- ECharts 使用窄 stub；禁止依赖 canvas 像素和大块 snapshot。
- full quality gate 在 frontend build 前运行前端测试。

阶段目标：

- 首批稳定模块 statement coverage `>=90%`、branch coverage `>=80%`。
- 前端整体建立门槛后 statement coverage `>=60%`、branch coverage `>=50%`，之后只升不降。
- 不使用固定 sleep；异步测试等待可观察状态。

### Phase 2：低风险结构清债

本阶段只做职责拆分和内部依赖收口，不改变算法。

#### WP-20：Web holdings 投影拆分

目标文件：`web/export_holdings.py`。

目标结构：

```text
web/holdings/
  common.py
  slot_like.py
  broker.py
```

实施：

- `common.py` 只保留共享值规范化和账户汇总原语。
- `slot_like.py` 负责 slot/legacy daily holdings 投影。
- `broker.py` 负责 ledger position snapshot/fill 投影。
- 原入口只做 execution 类型分派并返回稳定 payload。
- 更新内部 imports；不新增永久兼容 re-export。

验收：

- JSON schema、日期顺序、金额、股数、费用和已实现盈亏逐字段一致。
- 每个新实现文件少于 500 行。
- 原 500 行债务指标下降。

#### WP-21：Web insights 拆分

目标文件：`web/library_insights.py`。

目标结构：

```text
web/insights/
  metrics.py
  strategy_analysis.py
  holding_review.py
  health.py
```

验收：

- API payload、零收益处理、回撤区间、月份排序和 health 状态不变。
- 每个模块职责单一且少于 500 行。
- 不在拆分 PR 中修改分析公式。

#### WP-22：run protocol artifacts 拆分

目标文件：`app/run_protocol_artifacts.py`。

目标结构：

```text
app/run_protocol/
  compiled_plan.py
  research_audit.py
  experiment_record.py
  artifact_manifest.py
```

验收：

- artifact schema、stable hash、issue code、decision 和 manifest 路径不变。
- app 仍不依赖 `tools` 或 `integrations`。
- 写盘顺序和 generation 发布时机不变。

#### WP-23：market_data 内部参数和职责收口

目标文件：`data/market_data.py`。

约束：该文件继续作为稳定 reader facade，不迁移公开入口。

实施：

- 引入最小 frozen `_MysqlReadContext`，统一数据库、代码标签/值和日期窗口等重复参数。
- 先改错误构造、空结果验证和 query frame 私有 helper。
- 再让 daily、THS、OHLCV candidate probe 使用 context。
- 仅当私有 MySQL helper 形成清晰职责时迁入独立内部模块。

验收：

- 所有公开 reader 签名不变，`cfg` 仍为显式 keyword-only 参数。
- local/MySQL fallback、缺表、缺列、空结果和错误分类不变。
- runtime import footprint 和 hotpath 不回退。

Phase 2 目标：

- 产品运行时 `>500` 行文件从 WP-00 基线至少减少 4 个。
- 新增模块均不超过 500 行。
- 不以拆分测试文件抵消产品代码债务。

### Phase 3：核心热路径清债

本阶段严格按 `metrics -> slot broker -> batch -> allocator` 顺序执行。每项至少分为“准备/纯计算”和“状态迁移/收口”两个 PR。

#### WP-30：engine metrics trade ops

目标函数：`build_trades_result_from_signals`。

拆分顺序：

1. 将 summary 纯函数迁到已有 stats 模块，保持 import footprint。
2. 引入私有 `_PreparedTradeInputs`，只包含规范化 frame、价格数组、resolved flags 和 execution semantics。
3. 提取 `_prepare_trade_inputs`、普通交易窗和结果投影。
4. 单独提取止损状态机；返回 rows、direction override 和计数，不直接写日志。

禁止顺手删除当前未使用参数或改变公开 API；API 清理另开项目。

目标：

- 顶层函数少于 80 行。
- 顶层 C901 `<=12`。
- signal/stop-loss/final-exit 原因文本和结果 schema 完全不变。

#### WP-31：slot broker risk fills

目标函数：`build_slot_broker_risk_fills`。

拆分顺序：

1. 引入最小 `_RiskDayContext` 和 `_SlotShadowState`。
2. 提取 strategy fills replay、desired quantities 和 risk note 纯函数。
3. 让 fill builder 接收 day context，降低长参数链。
4. 提取单 slot/单日 delta 应用；函数返回 fill 和新状态，不由调用方重复修改 cash/shares。
5. 稳定后再考虑将风险投影实现迁入专用模块，迁移和行为改动不得同 PR。

目标：

- 顶层 C901 `<=12`。
- 每笔交易后 shadow cash/shares 与输出 fill 一致。
- order id、槽位排序、费用、滑点和 partial-fill 语义不变。

#### WP-32：batch orchestration

目标函数：`run_backtest_all_stocks`。

在 WP-10 已解决生命周期后，按以下阶段拆分：

```text
resolve window/universe
-> prepare panel/price source
-> prepare market rank
-> build execution plan
-> execute serial/parallel
-> collect result
```

实施要求：

- 集中当前重复的 batch-plan 重算，不让 n_jobs/backend/price_cache 状态分散同步。
- 每个阶段返回窄 typed result，不共享任意 dict。
- 保留 panel signal 快路径的显式早返回合同。
- 保留所有 stage timing key、fallback 日志和诊断计数。
- 顶层继续拥有 owned resource 生命周期。

目标：

- 顶层函数少于 120 行。
- 顶层 C901 `<=15`。
- 默认 runtime import 模块数不增加。
- serial/parallel/panel 离线结果不变。

#### WP-33：allocation state machine

目标函数：`build_trade_segments`。

引入：

- `AllocationInputs`：只读输入和已解析 policy。
- `AllocationState`：slot、候选游标和 revisit schedule。
- `AllocationDiagnostics`：所有跳过原因和计数。

拆分：

```text
prepare allocation inputs
-> initialize slots/schedule
-> process one trade day
-> assign one candidate/slot
-> finalize rows and diagnostics
```

实施要求：

- 消除核心循环中的闭包/nonlocal 状态。
- 选择、写入和诊断分开，但不改变候选优先级。
- 保持 `str.casefold` 排序、trade-day 顺序、slot ownership、group cap 和 reentry 语义。

目标：

- 顶层函数少于 120 行。
- 顶层 C901 `<=15`。
- 固定 TopN 切片、交易段行顺序、告警计数和离线净值不变。

Phase 3 目标：

- 四个目标顶层函数全部低于复杂度 15 advisory 线，或达到本文更严格的单项指标。
- complexity advisory count 和 excess 相对 WP-00 明确下降；同 PR 更新精确棘轮。
- 产品代码 max complexity 降至不高于 25，之后继续棘轮下降。
- perf、hotpath 和 RSS 不越过现有预算。

### Phase 4：质量收口和非核心债务

#### WP-40：分组覆盖率与渐进 Mypy

覆盖率分组至少包括：

- execution/netvalue/trading
- orchestration/allocation
- data/cache
- config/contracts
- Web backend
- strategies runtime/static checks

规则：

- 先生成分组 baseline，再收紧；不得凭空设置无法达到的总门槛。
- 每个活跃 Python 文件必须归组或有明确排除理由。
- `strategy_library/generated` 和 Web 发布快照可排除，但框架策略运行时不得排除。
- 全局 combined coverage 最终目标 `>=80%`。
- execution/netvalue/trading 和核心 contracts 的 branch coverage 目标 `>=70%`。
- 其他产品组不得低于 WP-00 后建立的精确 baseline。

Mypy 按已清债模块逐区纳入：

```text
contracts/result
-> metrics/slot broker
-> batch/allocation
-> data readers
-> Web backend
```

不一次性全仓 strict，不使用大量 `type: ignore` 伪造完成。

#### WP-41：策略源码单向发布

目标：消除 `strategy_library` 与 `web/strategy_library` 人工双改风险。

实施：

- 明确 canonical source。
- 用发布工具生成 Web snapshot 和 source/config manifest。
- CI 校验 snapshot SHA，不允许手工漂移。
- 先验证所有现有消费者，再删除重复人工维护路径。

该工作包不改变策略逻辑，不重新验证策略收益。

#### WP-42：deprecated compatibility 审计

目标：处理仍存在于 `integrations/agent_runtime` 等位置的兼容入口。

规则：

- 仓库内无调用者不等于外部一定无调用者。
- 能确认无消费者的入口可独立删除。
- 无法确认外部消费者时，保留并记录 deprecation owner/expiry，不强删。
- 不为兼容入口增加新能力。

#### WP-43：最终验收与文档收口

操作：

- 重新执行 WP-00 的完整命令矩阵。
- 更新 `CURRENT_ARCHITECTURE.md` 的真实结构。
- 更新 `MAINTAINABILITY_DEBT_REGISTER.md` 的最终精确棘轮。
- 更新 `docs/architecture/README.md` 和 `docs/README.md`。
- 生成同 SHA、clean、identity stable 的最终 full-gate 报告。

最终报告必须分开声明：

- `completed_offline_engineering_evidence`
- `deferred_external_data`
- `not_production_capital_certification`

---

## 7. 验证矩阵

### 7.1 所有代码 PR

先运行聚焦测试，然后至少运行：

```powershell
python tests/test_offline_smoke.py
python tools/audit_maintainability.py
python tools/audit_complexity.py
python tools/perf_smoke.py
```

`perf_smoke.py` 是本项目对所有代码/架构修改的固定要求，即使改动不在明显热路径也不跳过。

### 7.2 热路径、状态机、净值、行情、缓存和批调度 PR

追加：

```powershell
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

并运行相关专项测试，例如：

```powershell
python -m pytest tests/test_execution_semantics.py tests/test_end_to_end_consistency.py -q
python -m pytest tests/test_slot_broker_engine.py tests/test_slot_cash_regressions.py -q
python -m pytest tests/test_batch_parallel_planning.py tests/test_batch_session_cache.py -q
python -m pytest tests/test_allocator_progress.py tests/test_allocator_group_cap.py tests/test_allocator_empty_reentry_mode.py -q
```

### 7.3 Web 后端 PR

```powershell
python -m pytest web/tests tests/test_web_execution.py tests/test_web_exporter.py -q
python tools/perf_smoke.py
```

### 7.4 Web 前端 PR

以实际新增 script 名为准，至少应等价于：

```powershell
Set-Location web/frontend
npm ci
npm run test:unit
npm run build
```

回到仓库根目录后仍运行 `python tools/perf_smoke.py`，并在波次结束运行完整 full gate。

### 7.5 每个 Phase 结束

```powershell
python -m ruff check app backtest config core data integrations runtime_lifecycle src strategies strategy_library tests tests_support tools trading web
python -m mypy --config-file mypy-v1-contracts.ini
python -m mypy src/jshs
python -m pytest -q tests web/tests
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-phase-<n>-<short-sha>.json
```

报告必须绑定当前 commit；旧 Phase 报告不能替代新 Phase 报告。

---

## 8. 偏差、失败和停止协议

### 8.1 发现既有行为缺陷

- 停止当前结构 PR。
- 先添加能稳定复现的失败测试。
- 用独立 bugfix PR 修复并完成全套相关门禁。
- bugfix 合并后重新开始结构工作，不把行为变化藏在搬迁 diff 中。

### 8.2 性能或 RSS 失败

- 不立即更新 baseline。
- 先确认运行协议、机器负载、输入身份和 Git SHA。
- 使用现有重复采样定位是稳定回退还是环境噪声。
- 稳定回退必须修复或撤销结构改动。
- baseline 更新只能在算法/硬件/测量协议确有独立理由时另开 PR。

### 8.3 缺少额外数据

- 若任务只影响 `deferred_external_data`，记录延期，不阻塞当前离线工程工作。
- 若某项代码行为无法用现有 fixture 或合成最小输入证明，停止该项，不凭假设合并。
- 不下载未知来源数据，不用未经身份固定的本地文件生成正式 oracle。

### 8.4 预算改善或恶化

- 恶化：PR 失败，不提高预算。
- 改善：同 PR 下调精确预算和债务登记。
- 文件拆分后总产品代码显著膨胀：视为失败，即使 500 行计数下降。
- 通过新增薄 wrapper 把复杂度转移到更多模块：视为失败。

---

## 9. 量化退出条件

本轮实施完成至少满足：

- 当前 SHA 有 clean、完整、identity-stable 的 full-gate 报告。
- 现有 1200 行和复杂度 30 硬红线继续保持零例外。
- 产品运行时 `>500` 行文件相对 WP-00 至少减少 4 个，第二轮目标再降至不超过 20 个。
- 四个核心目标函数达到本文行数和复杂度目标。
- complexity advisory count/excess 明确低于 WP-00，预算已同步下调。
- shared cache 所有异常退出路径有确定清理测试。
- pytest 临时目录不再持续泄漏，默认全量测试包含 V1 和 Web。
- 前端单测进入 full gate，并建立只升不降的覆盖率门槛。
- 后端全局 combined coverage 达到 `>=80%`，或若首次分组基线证明短期不可达，则每组均严格高于 WP-00 且有下一轮数字目标；不得降低现有 75% 门槛。
- 清债涉及的核心模块进入渐进 Mypy 范围。
- strategy/Web 重复源码改为单向发布，或明确记录不能迁移的消费者和期限。
- `deferred_external_data` 保持明确，不被误写为完成。

---

## 10. 进度表

状态只使用：`pending`、`in_progress`、`completed`、`blocked`、`deferred_external_data`。

| 工作包 | 状态 | Commit/PR | 关键证据 | 备注 |
| --- | --- | --- | --- | --- |
| WP-00 clean HEAD 基线 | completed | `3298a3b` | `output/tools/full_quality_gate/v1-debt-baseline-3298a3b.json` | `1534 passed`，coverage `76.59%`，clean/identity stable |
| WP-00-FIX-01 active lint 运行时归档边界 | completed | `ef2e5f7` | `20 passed`；全量活动源码 Ruff；offline/perf smoke | `web/data` 是被忽略的运行时数据根，不扫描可恢复删除快照 |
| WP-00-FIX-02 删除策略后的 Web 合同 | completed | `3298a3b` | Web 回归 `168 passed`；offline/perf smoke；维护性和复杂度审计 | 保留 canonical 资金流字段合同，Web 目录断言改为删除态 |
| WP-01 full-gate 证据校验 | completed | `55dafaa` | `output/tools/full_quality_gate/v1-debt-wp01-55dafaa.json`；validator required steps `20/20` | `1547 passed`，coverage `76.59%`，clean/identity stable |
| WP-02 pytest 临时目录与收集 | completed | `a46b3d7`, `aaf2c2a` | `output/tools/full_quality_gate/v1-debt-wp02-aaf2c2a.json`；validator required steps `20/20` | `1577 passed`，coverage `76.59%`，下一项 `WP-10` |
| WP-10 shared cache 生命周期 | completed | `8b05b3d` | `output/tools/full_quality_gate/v1-debt-wp10-8b05b3d.json`；validator required steps `20/20` | `1587 passed`，coverage `76.62%`，下一项 `WP-11` |
| WP-11 characterization tests | completed | `85c4e8d` | `output/tools/full_quality_gate/v1-debt-wp11-85c4e8d.json`；validator required steps `20/20` | `1610 passed`，coverage `76.78%`，下一项 `WP-12` |
| WP-12 离线不变量与确定性 | completed | `8cb80e3`, `9eeba2b` | `output/tools/full_quality_gate/v1-debt-wp12-9eeba2b.json`；validator required steps `20/20` | `1654 passed`，coverage `76.89%`，下一项 `WP-13` |
| WP-13 session 隔离 | completed | `c3f7a35` | `output/tools/full_quality_gate/v1-debt-wp13-c3f7a35.json`；validator required steps `20/20` | `1692 passed`，coverage `77.05%`，下一项 `WP-14` |
| WP-14 前端测试基础 | completed | `97266f3` | `output/tools/full_quality_gate/v1-debt-wp14-97266f3.json`；validator required steps `21/21` | 前端 `85 passed`，稳定白名单 coverage `98.62% / 92.74%`，下一项 `WP-20` |
| WP-20 Web holdings | completed | `8fe93fa` | Web/边界 `187 passed`；offline/perf smoke；维护性和复杂度审计 | 500 行存量降至 `67` 个 / `51,948` 行，下一项 `WP-21` |
| WP-21 Web insights | completed | `4f9fde1` | 相关回归 `79 passed`；边界 `66 passed`；offline/perf smoke；债务审计 | 500 行存量降至 `66` 个 / `50,919` 行，下一项 `WP-22` |
| WP-22 run protocol artifacts | completed | `fae6d83` | 协议/边界 `88 passed`；offline/perf smoke；债务审计 | 500 行存量降至 `65` 个 / `49,998` 行，下一项 `WP-23` |
| WP-23 market_data 内部收口 | completed | `f6d3cc3` | data 回归 `184 passed`；runtime footprint；offline/perf/hotpath；债务审计 | Phase 2 累计减少 4 个大文件，下一项 `WP-30` |
| WP-30 engine metrics | completed | `a71d2b1` | metrics 回归 `28 passed`；offline/perf/hotpath/TopN；债务审计 | 顶层 54 行，复杂度降至 `40 / 200 / 29`，下一项 `WP-31` |
| WP-31 slot broker | completed | `6c8ac0a` | slot/cash 回归 `46 passed`；offline/perf/hotpath/TopN；债务审计 | facade 213 行，复杂度降至 `39 / 188 / 29`，下一项 `WP-32` |
| WP-32 batch orchestration | completed | `d0a8d90` | batch 回归 `140 passed`；offline/perf/hotpath/TopN；债务审计 | 顶层 25 行，复杂度降至 `38 / 177 / 29`，下一项 `WP-33` |
| WP-33 allocation state machine | completed | `e25ce3e` | allocator/consumer 回归 `139 passed`；offline/perf/hotpath/TopN；债务审计 | 顶层 24 行，复杂度降至 `37 / 164 / 29`，下一项 `WP-40` |
| WP-40 coverage/Mypy | completed | `7887785` | fresh `1738 passed`；overall combined `31,014/41,067 = 75.52%`；六组 0 violation；progressive Mypy 15 files；offline/perf/hotpath/TopN；债务审计 | 全局 75% 未降低，下一目标 80%；下一项 `WP-41` |
| WP-41 策略单向发布 | completed | `064db19` | publication/full-gate 合同 `32 passed`；Web 注册/catalog `28 passed`；`--check`、offline/perf/hotpath/TopN；债务审计 | 7 个 managed snapshot 单向发布，5 个 Web-only 保持独立；下一项 `WP-42` |
| WP-42 deprecated compatibility | completed | `6efcaa9` | 兼容回归 `69 passed`；静默导入/产品 import gate；offline/perf；runtime footprint；债务审计 | callable surface 冻结并追加统一退役元数据；下一项 `WP-43` |
| WP-43 最终验收和文档 | pending |  |  |  |
| 真实数据偏差完整审计 | deferred_external_data |  |  | 等待新增可信数据条件 |
| 真实数据 A/B 与配对 RSS | deferred_external_data |  |  | 不阻塞离线清债 |
| 券商成交模型校准 | deferred_external_data |  |  | 另立项目 |

### WP-00 基线记录

- 基线 commit：`3298a3bc7b62ea75ade5d3bd8ad1187976ff1a08`。
- 主报告：`output/tools/full_quality_gate/v1-debt-baseline-3298a3b.json`；`profile=ci`、
  `status=completed`、`ok=true`、起止 `dirty=false`、`identity_stable=true`，耗时 `217.39s`。
- 测试和覆盖率：`1534 passed`，combined statement/branch coverage `76.59%`。
- 维护性：1200 行硬超限 `0`；500 行存量 `68` 个 / `53,054` 行。
- 复杂度：复杂度 30 硬热点 `0`；复杂度 15 热点 `41` 个 / excess `216` / max `29`。
- 性能：comparison `0.041s` 对 baseline `0.054s`；进程树峰值 RSS `90.6MiB` 对
  baseline `90.1MiB`，均在既有预算内。
- hotpath：`price_normalize=1.936ms`、`price_slice=0.098ms`、`shared_slice=0.149ms`、
  `parquet_l2_roundtrip=2.206ms`，证据为
  `output/tools/full_quality_gate/v1-debt-hotpath-3298a3b.json`，四项均通过 50% 回退门槛。
- 运行时与前端：`legacy + curve` 本地模块数 `117`、可选模块命中 `0`；前端 bundle
  `26` 个 chunk、最大 `307,194 bytes`；V1 contract Mypy `13` 文件和 `src/jshs` Mypy
  `8` 文件均通过。

执行命令：

```powershell
git status --short
git rev-parse HEAD
python tools/audit_full_release.py
python tools/audit_ci_constraints.py
python tools/audit_maintainability.py
python tools/audit_complexity.py
python -m mypy --config-file mypy-v1-contracts.ini
python -m mypy src/jshs
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-baseline-3298a3b.json
```

### WP-01 证据新鲜度记录

- 实现 commit：`55dafaac14adccdde758b1d618ec137655024cf4`。
- 报告：`output/tools/full_quality_gate/v1-debt-wp01-55dafaa.json`；`profile=ci`、
  `status=completed`、`ok=true`、起止 `dirty=false`、`identity_stable=true`。
- 校验：`tools/validate_full_gate_report.py` 复用 full-gate 命令矩阵，验证同一 full SHA、
  profile、起止 clean Git identity、实际 identity 相等以及 required steps `20/20` 成功。
- 失败合同：错误 SHA、dirty、缺 step、失败 step、不稳定 identity、起止 identity 不一致和
  `latest.json` 均由单元测试覆盖并返回非零；聚焦测试 `33 passed`。
- CI：生成 `ci-${{ github.sha }}.json` 后以 `if: always()` 立即校验，再以 immutable SHA
  artifact 名上传；失败或缺失报告不能成为 release evidence，但仍保留可用诊断 artifact。
- 完整门禁：`1547 passed`，combined coverage `76.59%`，comparison `0.037s`，峰值 RSS
  `90.5MiB`；维护性和复杂度精确棘轮均未变化。

验证命令：

```powershell
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-wp01-55dafaa.json
python tools/validate_full_gate_report.py output/tools/full_quality_gate/v1-debt-wp01-55dafaa.json --expected-profile ci --expected-commit 55dafaac14adccdde758b1d618ec137655024cf4 --require-web-build
```

### WP-02 pytest 临时目录与默认收集记录

- 实现 commits：`a46b3d70ba02c12d2a36d82829689d5a2f9eca92`（session 隔离、清理和
  收集合同）与 `aaf2c2ab65879b24e62c193fe01818d3aa467803`（teardown 资源所有权收口）。
- 默认 session 在仓库 `_pytest_tmp/run_<id>` 下使用唯一临时根；active marker 通过跨进程
  文件锁保护，并发 session 不互删。stale、legacy `tmp_path_*` 和 orphan marker 按名称、
  路径边界与宽限期受控清理；非法名称、越界路径和 reparse point 均拒绝。
- 裸 `python -m pytest` 默认收集 `tests` 与 `web/tests`，合同测试验证其完整 nodeid 集合与
  显式执行两棵测试树一致。调用方显式提供的 `--basetemp` 原样保留，不进入仓库默认
  session 生命周期，也不回退到用户 Home。
- 删除失败会输出绝对路径：本地至少产生 warning，`CI=true` 时 session 非零。teardown
  还会定向关闭本次 run 内已从 logger 解绑但仍存活的 FileHandler，外部 handler 不受影响；
  SQLite 测试连接也显式关闭，不依赖进程退出释放 Windows 文件句柄。
- 聚焦合同 `30 passed`；`research_trust` 在 `CI=true` 下 `142 passed` 且无 teardown warning；
  连续和四进程并发 session 均未新增 run/marker，显式 `--basetemp` 合同通过。
- clean 实现 SHA 报告：`output/tools/full_quality_gate/v1-debt-wp02-aaf2c2a.json`；
  `profile=ci`、`status=completed`、`ok=true`、起止 `dirty=false`、
  `identity_stable=true`，validator required steps `20/20`。
- 完整门禁：`1577 passed`，combined coverage `76.59%`，comparison `0.040s`，峰值 RSS
  `90.6MiB`；维护性仍为 `68` 个 / `53,054` 行，复杂度仍为 `41` 个 / excess `216` /
  max `29`，hotpath、Mypy 和 Web build 全部通过。

验证命令：

```powershell
python -m pytest tests/test_pytest_temp_lifecycle.py tests/test_pytest_collection_and_temp_contract.py -q
$env:CI = "true"
python tools/run_curated_regression.py --group research_trust
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-wp02-aaf2c2a.json
python tools/validate_full_gate_report.py output/tools/full_quality_gate/v1-debt-wp02-aaf2c2a.json --expected-profile ci --expected-commit aaf2c2ab65879b24e62c193fe01818d3aa467803 --require-web-build
```

### WP-10 batch shared cache 生命周期记录

- 实现 commit：`8b05b3d205db7982d243526981334c1091693357`。
- `run_backtest_all_stocks` 现在由 batch 级 owner 在外层 `try/finally` 统一管理内部创建的
  panel、source-off 和 market-rank shared cache；外部注入 cache 不进入 owner，worker 仍只持有
  attach/read proxy，不具备 cleanup 权限。
- owner 在 cleanup 前先解除自身引用，保证每个 cache 最多清理一次。panel rank 注入重建时先
  释放旧 shared cache 再适配 replacement，覆盖 shared、mapping、空 frames 和构建失败路径，
  避免新旧大 cache 同时驻留导致峰值内存翻倍。
- cleanup 或结构化告警输出失败均不改写正常结果或原始业务异常；告警使用
  `[WARN] [BATCH_SHARED_CACHE_CLEANUP_FAILED]`，记录 stage、cache/error 类型和原始异常类型。
- 生命周期聚焦测试 `10 passed`；batch lifecycle/planning/session/support/worker/runtime-import
  相关回归 `125 passed`；全量活动源码 Ruff、离线 smoke、固定 `2025-05-16` TopN 均通过。
- clean 实现 SHA 报告：`output/tools/full_quality_gate/v1-debt-wp10-8b05b3d.json`；
  `profile=ci`、`status=completed`、`ok=true`、起止 `dirty=false`、
  `identity_stable=true`，validator required steps `20/20`。
- 完整门禁：`1587 passed`，combined statement/branch coverage `76.62%`，comparison
  `0.037s`，峰值 RSS `90.8MiB`；hotpath 四项通过。维护性降至 `68` 个 / `53,053` 行，
  复杂度降至 `41` 个 / excess `214` / max `29`，运行时本地模块数仍为 `117`，Mypy 和
  Web build 全部通过。

验证命令：

```powershell
python -m pytest tests/test_batch_shared_cache_lifecycle.py tests/test_batch_parallel_planning.py tests/test_batch_session_cache.py tests/test_engine_batch_support.py tests/test_batch_worker_runtime.py tests/test_runtime_import_footprint.py -q
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
$env:CI = "true"
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-wp10-8b05b3d.json
python tools/validate_full_gate_report.py output/tools/full_quality_gate/v1-debt-wp10-8b05b3d.json --expected-profile ci --expected-commit 8b05b3d205db7982d243526981334c1091693357 --require-web-build
```

### WP-11 核心函数 characterization tests 记录

- 实现 commit：`85c4e8d3e96f2cc55afe682d661666605791f507`；仅新增四个测试文件，
  未修改生产代码、配置、性能 baseline 或 V2/V3。
- engine metrics 新增 `11` 个 case，覆盖四种 buy/sell timing 组合、T+1、末日买入、
  孤立卖出、未平仓结算、止损阈值，以及 `direction_override` 的 index、长度、列名和触发位置；
  同时固定八列交易 schema、排序、价格、收益、原因与诊断文本。
- slot broker 新增 `4` 个 case，覆盖 strategy fill 后执行 risk fill、风险降低与真实
  `0.5 -> 1.0` 风控恢复、partial fill、lot rounding、现金不足、费用、滑点、多 slot
  casefold 稳定排序、连续 order id，以及逐笔现金/股数守恒。
- batch 新增 `3` 个 case，固定 parallel 初始化失败回退 serial 后的结果等价、panel 信号
  快路径 schema/排序，以及 market-rank 注入结合缺行情过滤的 rank、结果顺序和告警文本。
- allocator 新增 `5` 个 case，覆盖 group cap strict/relax、reentry、slot ownership、缺
  next bar、停牌/无量、窗口末过滤和强制退出；固定八列输出、slot 顺序、完整 diagnostics
  schema、计数与中文原因文本。四组共 `23 passed`，相关专项联合回归 `209 passed`。
- clean 实现 SHA 报告：`output/tools/full_quality_gate/v1-debt-wp11-85c4e8d.json`；
  `profile=ci`、`status=completed`、`ok=true`、起止 `dirty=false`、
  `identity_stable=true`，validator required steps `20/20`。
- 完整门禁：`1610 passed`，combined statement/branch coverage `76.78%`，comparison
  `0.036s`，峰值 RSS `90.5MiB`；hotpath 四项通过。维护性保持 `68` 个 / `53,053` 行，
  复杂度保持 `41` 个 / excess `214` / max `29`，运行时本地模块数仍为 `117`，Ruff、
  offline smoke、固定 TopN、Mypy 和 Web build 全部通过。

验证命令：

```powershell
python -m pytest tests/test_engine_metrics_trade_ops_characterization.py tests/test_slot_broker_characterization.py tests/test_engine_batch_characterization.py tests/test_allocator_trade_segments_characterization.py -q
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
$env:CI = "true"
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-wp11-85c4e8d.json
python tools/validate_full_gate_report.py output/tools/full_quality_gate/v1-debt-wp11-85c4e8d.json --expected-profile ci --expected-commit 85c4e8d3e96f2cc55afe682d661666605791f507 --require-web-build
```

### WP-12 离线不变量与确定性记录

- 实施期间先通过公开 `SimpleBroker` API 发现非法 held quote 会生成伪成交、清空持仓并污染
  现金，按停止协议以独立 bugfix commit `8cb80e34db9b3102d3c80b81f85c876a6c36749b`
  修复。broker 现在只接受有限正 raw/execution price，成本开启时拒绝缺失、不可转换、非有限或
  负 slippage 配置，并在记录卖出订单前验证 proceeds 和更新后现金，避免异常留下悬空
  `filled` order。专用回归覆盖 buy、sell、close-all、sub-tick、最大浮点和现金溢出边界。
- WP-12 tests-only commit `9eeba2b9d969691c1a100bae7a7d479564348ceb` 新增三个测试文件、
  `7` 个领域 case：逐操作验证 `cash + position market value == equity`、order/fill/position
  守恒、非负股数和 oversell 上限；固定 metrics/allocator 重复运行和输入重排后的 normalized
  hash；比较真实 serial/threading、parallel 初始化失败 fallback，以及 panel/逐股路径结果。
- 路径测试直接固定公开 summaries、frame key 和 `trade_date` 顺序，hash 测试先固定 schema、
  日期、浮点精度、slot 和行顺序，并以非空交易和买入代码防止空结果误通过。真实 threading
  case 连续五轮稳定，透明 spy 确认 `joblib.Parallel(backend="threading", n_jobs=2)` 被调用。
- bugfix clean SHA 报告：
  `output/tools/full_quality_gate/v1-debt-wp12-bugfix-8cb80e3.json`；`1647 passed`、coverage
  `76.83%`，validator required steps `20/20`。
- WP-12 clean 实现 SHA 报告：`output/tools/full_quality_gate/v1-debt-wp12-9eeba2b.json`；
  `profile=ci`、`status=completed`、`ok=true`、起止 `dirty=false`、
  `identity_stable=true`，validator required steps `20/20`。
- 最终实现门禁：`1654 passed`，combined statement/branch coverage `76.89%`，comparison
  `0.036s`，峰值 RSS `90.5MiB`；hotpath 四项通过。维护性保持 `68` 个 / `53,053` 行，
  复杂度保持 `41` 个 / excess `214` / max `29`，运行时本地模块数仍为 `117`，Ruff、
  offline smoke、固定 TopN、Mypy 和 Web build 全部通过。

验证命令：

```powershell
python -m pytest tests/test_offline_accounting_invariants.py tests/test_offline_determinism_invariants.py tests/test_offline_execution_path_equivalence.py -q
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-wp12-bugfix-8cb80e3.json
python tools/validate_full_gate_report.py output/tools/full_quality_gate/v1-debt-wp12-bugfix-8cb80e3.json --expected-profile ci --expected-commit 8cb80e34db9b3102d3c80b81f85c876a6c36749b --require-web-build
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-wp12-9eeba2b.json
python tools/validate_full_gate_report.py output/tools/full_quality_gate/v1-debt-wp12-9eeba2b.json --expected-profile ci --expected-commit 9eeba2b9d969691c1a100bae7a7d479564348ceb --require-web-build
```

### WP-13 session 配置和运行状态隔离记录

- 实现 commit：`c3f7a353e5d73328e0830e6a779caedf09eebfe9`。`BacktestContext` 现在为每个
  session 独立持有 `TradeStateRuntime`、`TradeCalendarCache` 和 `NetValueRuntime`，并经
  single、batch、panel、metrics、merge、assess 与 engine services 显式传递；普通 session
  不调用进程级 reset。
- `RuntimeFlags` 默认只通过 `ContextVar` 绑定，不再回写进程环境。threading task 显式绑定并
  恢复 flags；loky task 携带 run-id session token，复用 worker 遇到新 token 时重建状态机与
  交易日历 runtime。第三方策略修改模块全局状态仍要求进程隔离或调用方串行化。
- application 与 Web session 在成功、配置早退、策略加载失败和异常路径统一恢复配置并关闭
  owned logger；broker 与 multi-strategy 入口只关闭内部创建的 logger，best-effort cleanup
  不覆盖原结果或异常。run id 增加 128-bit nonce，固定时钟高并发下仍保持唯一。
- Web timing callback 使用 session config scope；library curves、metadata、runtime 及其六类输出
  路径全部从当前 session 配置派生，移除了无生产调用的 Web 环境写 helper。
- MySQL engine cache 由组件锁保护并发 miss；probe 失败立即 dispose，primary/fallback URL alias
  复用同一 pool，多个 primary 可共享 fallback pool，诊断 URL 隐去密码。普通 runtime reset 不清
  进程级 pool，进程退出由显式 shutdown 统一 dispose。
- 新增七个 lifecycle/isolation 测试文件并扩展既有 worker、panel、MySQL、reset 与 Web 回归；
  最终手动完整回归 `1692 passed`。独立终审未发现剩余高/中严重度问题；低风险测试空白为真实
  loky 复用子进程端到端和 MySQL `atexit` subprocess 退出测试，现有 worker/pool 单元合同已覆盖
  所有实现分支。
- clean 实现 SHA 报告：`output/tools/full_quality_gate/v1-debt-wp13-c3f7a35.json`；
  `profile=ci`、`status=completed`、`ok=true`、起止 `dirty=false`、
  `identity_stable=true`，validator required steps `20/20`，耗时 `482.40s`。
- 完整门禁：`1692 passed`，combined statement/branch coverage `77.05%`，comparison
  `0.035s`，峰值 RSS `90.6MiB`；hotpath 四项通过。维护性收紧至 `68` 个 / `53,049` 行，
  复杂度保持 `41` 个 / excess `214` / max `29`，Mypy、Ruff、offline smoke、固定 TopN、
  Web build 和 bundle audit 全部通过。

验证命令：

```powershell
python -m pytest tests web/tests -q
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-wp13-c3f7a35.json
python tools/validate_full_gate_report.py output/tools/full_quality_gate/v1-debt-wp13-c3f7a35.json --expected-profile ci --expected-commit c3f7a353e5d73328e0830e6a779caedf09eebfe9 --require-web-build
```

### WP-14 前端测试基础记录

- 实现 commit：`97266f3ba30e71a44f55ad8f92c9a87e44e78900`。前端引入精确同版的
  Vitest 与 `@vitest/coverage-v8` `4.1.10`、Vue Test Utils `2.4.11` 和
  happy-dom `20.11.1`；统一 setup 负责 auto-unmount、DOM/browser stub 和 storage/timer 清理。
- 新增 `12` 个测试文件、`85` 个测试，覆盖 API 成功、HTTP/网络/非 JSON 响应，持仓聚合、
  收益热图、图表转换和空状态组件，以及目录加载、错误重试、搜索/筛选/排序、回测提交、
  运行中禁用、成功刷新、失败恢复、详情与比较页。测试不使用固定 sleep、大 snapshot、canvas
  像素断言或宽泛 ECharts mock。
- 稳定白名单包括全部 `src/api`、`chart.ts`、`returnHeatmap.ts`、
  `holdingsAggregation.ts` 和 `EmptyState.vue`；coverage 逐文件门禁 statements `>=90%`、
  branches `>=80%`，实现证据实测聚合为 `98.62% / 92.74%`，没有用大文件平均掩盖低覆盖文件。
- 独立全量可执行 TS/Vue 测量为 statements `40.22%`、branches `32.44%`；当前不能宣称或启用
  整体 `60% / 50%` 门槛。主要缺口为 App、admin、DataTable 和 ECharts 面板，留给后续覆盖率
  工作包补齐后首次锁定，现有稳定白名单门槛只升不降。
- 测试发现并修复两个生产合同问题：管理 API 不再让成功但非对象/非 JSON 响应以 `null` 冒充
  `Promise<T>`；日期字符串按本地正午归一，避免负 UTC 时区下 `2025-01-01` 被归入上一年季度。
  跨时区回归覆盖 `America/Los_Angeles` 与 `Pacific/Honolulu`。
- `full_quality_gate.py --include-web-build` 现在按 required unit tests、build、bundle audit 顺序执行，
  每个命令显式记录 cwd；validator 从同一命令矩阵要求 `21/21` 步骤，报告仍绑定起止 clean
  Git identity。
- `npm audit --audit-level=critical --json` 为 critical `0`。当前 registry 对 Vite Windows 路径、
  PostCSS source map 和 ECharts XSS 公告没有可用兼容修复，直接依赖链 `fixAvailable=false`；未执行
  会破坏兼容性的 `npm audit fix --force`，该依赖风险保留为后续升级事项。
- clean 实现 SHA 报告：`output/tools/full_quality_gate/v1-debt-wp14-97266f3.json`；
  `profile=ci`、`status=completed`、`ok=true`、起止 `dirty=false`、
  `identity_stable=true`，validator required steps `21/21`，耗时 `529.63s`。
- 完整门禁：Python `1692 passed`、combined coverage `77.05%`；前端 `85 passed`；comparison
  `0.037s`、峰值 RSS `90.3MiB`；hotpath 四项、Ruff、两组 Mypy、offline smoke、Web build 与
  bundle audit 全部通过。维护性保持 `68` 个 / `53,049` 行，复杂度保持 `41` 个 /
  excess `214` / max `29`。

验证命令：

```powershell
Set-Location web/frontend
npm run typecheck
npm run test:unit
npm run build
Set-Location ../..
python -m pytest tests/test_full_release_tools.py tests/test_validate_full_gate_report.py -q
python tools/perf_smoke.py
python tools/full_quality_gate.py --profile ci --include-web-build --json-out output/tools/full_quality_gate/v1-debt-wp14-97266f3.json
python tools/validate_full_gate_report.py output/tools/full_quality_gate/v1-debt-wp14-97266f3.json --expected-profile ci --expected-commit 97266f3ba30e71a44f55ad8f92c9a87e44e78900 --require-web-build
```

### WP-20 Web holdings 投影拆分记录

- 实现 commit：`8fe93fa1015e7fab3f856318707c545f2d7c5869`。公开
  `web.exporter.build_daily_holdings_payload` 签名和导出保持不变，`web/export_holdings.py`
  收口为 91 行的稳定分派入口。
- 新增 `web/holdings/common.py`、`slot_like.py` 和 `broker.py`，分别拥有共享值规范化与账户
  汇总、slot/legacy daily holdings 投影、ledger position snapshot/fill 投影；实现文件分别为
  `341`、`441`、`378` 行，包入口不提供 compatibility re-export，内部依赖保持单向。
- 新增分派 characterization 和层级合同，固定 vectorized、ledger hybrid、snapshot fallback、
  assess/single 边界、同代码跨 slot 成本隔离、risk fill 去重、公开签名、payload schema、日期顺序
  以及 500 行上限。clean 实现 SHA 上 Web/边界专项 `187 passed`，离线 smoke 通过。
- 维护性审计从 `68` 个 / `53,049` 行收紧至 `67` 个 / `51,948` 行；复杂度保持
  `41` 个 / excess `214` / max `29`。性能 smoke comparison `0.038s`、峰值 RSS
  `90.8MiB`，证据为
  `output/tools/perf_smoke/perf_smoke_20260725_102048_866984.json`。
- 本工作包按用户明确的节时验收范围执行用例、offline/perf smoke 和债务门禁；它不是
  full quality gate 或 release evidence。Phase 2 结束时仍按 7.5 节生成 clean SHA 完整报告。

验证命令：

```powershell
python -m pytest web/tests tests/test_web_execution.py tests/test_web_exporter.py tests/test_web_holdings_projection_dispatch.py tests/test_layer_ownership_boundaries.py -q
python tests/test_offline_smoke.py
python tools/audit_maintainability.py
python tools/audit_complexity.py
python tools/perf_smoke.py
```

### WP-21 Web insights 拆分记录

- 实现 commit：`4f9fde19b1aa89a3da69b690d2508f141dacd186`。删除 1,029 行的
  `web/library_insights.py`，不保留兼容 facade；新增空 `web/insights` 包及 `metrics.py`、
  `strategy_analysis.py`、`holding_review.py`、`health.py` 四个单一职责实现模块。
- 四个实现文件分别为 `208`、`424`、`337`、`142` 行；peer 依赖仅允许
  `strategy_analysis -> metrics`。`web/library.py` 直接登记四个模块，既有六个公开入口签名和
  动态 monkeypatch 同步合同保持不变。
- 公式、零收益处理、回撤区间、月份排序、比较排名、持仓/交易切片和 health issue 顺序均为
  机械迁移。library 聚焦回归 `79 passed`，层级合同 `13 passed`，导入边界与运行时 footprint
  `49 passed`，根线程关键复核 `59 passed`；Ruff、py_compile 和 offline smoke 通过。
- 维护性审计从 `67` 个 / `51,948` 行收紧至 `66` 个 / `50,919` 行；复杂度保持
  `41` 个 / excess `214` / max `29`。性能 smoke comparison `0.040s`、峰值 RSS
  `90.5MiB`，证据为 `output/tools/perf_smoke/perf_smoke_20260725_120018_137912.json`。

验证命令：

```powershell
python -m pytest web/tests/test_library_regressions.py web/tests/test_library_runtime_regressions.py web/tests/test_cache_generation.py tests/test_layer_ownership_boundaries.py tests/test_import_boundaries.py tests/test_runtime_import_footprint.py -q
python tests/test_offline_smoke.py
python tools/audit_maintainability.py
python tools/audit_complexity.py
python tools/perf_smoke.py
```

### WP-22 run protocol artifacts 拆分记录

- 实现 commit：`fae6d83dfc738779d96dab67a3022cf40e183de3`。原入口收口为 112 行的
  真实编排器，继续拥有 completed protocol artifact 的构建、写盘、experiment 注册和 meta
  mutation 顺序，不是兼容 re-export。
- 新增空 `app/run_protocol` 包及 `compiled_plan.py`、`research_audit.py`、
  `experiment_record.py`、`artifact_manifest.py`，分别为 `173`、`499`、`247`、`194` 行；
  子模块保持单向依赖且不反向依赖原入口、session metadata、tools 或 integrations。
- stable hash、artifact schema、issue code、decision、manifest 路径与发布时序不变；新增写盘顺序
  spy 和公开签名/依赖/行数合同。协议、session metadata、generation 和边界回归 `88 passed`，
  runtime footprint/棘轮 `5 passed`，Ruff 与 offline smoke 通过。
- 维护性审计从 `66` 个 / `50,919` 行收紧至 `65` 个 / `49,998` 行；复杂度保持
  `41` 个 / excess `214` / max `29`。性能 smoke comparison `0.038s`、峰值 RSS
  `90.8MiB`，证据为 `output/tools/perf_smoke/perf_smoke_20260725_130926_226566.json`。

验证命令：

```powershell
python -m pytest tests/test_run_protocol_artifacts.py tests/test_backtest_session_metadata.py tests/test_artifact_generation.py tests/test_layer_ownership_boundaries.py tests/test_import_boundaries.py -q
python tests/test_offline_smoke.py
python tools/audit_maintainability.py
python tools/audit_complexity.py
python tools/perf_smoke.py
```

### WP-23 market_data 内部收口记录

- 实现 commit：`f6d3cc37ee268d0901dc9a36f89a99c0c00d2525`。`data/market_data.py`
  从 959 行收口至 479 行，并保持六个公开 reader 的参数顺序、默认值及 keyword-only `cfg`
  合同不变。
- 新增 414 行的 `market_data_mysql.py`，以 frozen/slots `_MysqlReadContext` 统一数据库、代码
  标签/值和日期窗口；纯列/query helper 迁入 `market_data_frames.py`，local availability 与
  local L2 bundle 分别归入既有 local/L2 模块。所有实现文件均低于 500 行。
- 删除仅被 facade eager import 的 `preload_support.py` 并内联 iterator，再 eager import 新 MySQL
  模块，运行时模块一出一进，legacy footprint 保持 `117`。MySQL/THS/OHLCV fallback、异常文本/
  分类、候选顺序、trade_date 排序及 facade private patch seam 保持不变。
- data 扩展回归 `184 passed`，根线程 facade/边界复核 `138 passed`，runtime footprint、Ruff、
  offline smoke 和 hotpath 四项通过。维护性审计从 `65` 个 / `49,998` 行收紧至
  `64` 个 / `49,035` 行；复杂度保持 `41` 个 / excess `214` / max `29`。
- 性能 smoke comparison `0.037s`、峰值 RSS `90.0MiB`，证据为
  `output/tools/perf_smoke/perf_smoke_20260725_132845_090075.json`。Phase 2 已相对 WP-00
  累计减少四个 500 行产品文件；按用户节时范围未在此处重复 full gate，最终由 WP-43 收口。

验证命令：

```powershell
python -m pytest tests/test_read_daily_aliases.py tests/test_read_thsindex_fallback.py tests/test_read_ohlcv_fallback.py tests/test_thsindex_member_contract.py tests/test_thsindex_local_source.py tests/test_preload_ohlcv_frames.py tests/test_import_boundaries.py tests/test_runtime_import_footprint.py tests/test_layer_ownership_boundaries.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/audit_maintainability.py
python tools/audit_complexity.py
```

### WP-30 engine metrics trade ops 拆分记录

- 实现 commit：`a71d2b1a6515de265ac422fa7a36cbcdf3a9d3f0`。summary 纯函数迁入既有
  `engine_metrics_stats.py`，trade ops 通过 `_PreparedTradeInputs` 和 `_StopLossBuildResult`
  明确只读输入、状态机结果与诊断计数。
- `build_trades_result_from_signals` 收口为 prepare、regular/stop-loss branch、project 三段的
  54 行编排；单文件 Ruff C901 `<=12`。普通交易窗、止损优先级/阈值、末仓结算、原因文本、
  schema、警告顺序及 `direction_override` index/name/触发位置保持不变。
- metrics characterization、execution semantics、summary、stop-loss equity 和 runtime footprint
  回归 `28 passed`；offline smoke、hotpath 四项和固定 `2025-05-16` TopN 通过。
- 复杂度审计从 `41` 个 / excess `214` / max `29` 收紧为 `40` 个 / excess `200` /
  max `29`。trade ops 为 492 行，维护性保持 `64` 个 / `49,035` 行。性能 smoke comparison
  `0.037s`、峰值 RSS `90.7MiB`，证据为
  `output/tools/perf_smoke/perf_smoke_20260725_153911_029739.json`。

验证命令：

```powershell
python -m pytest tests/test_engine_metrics_trade_ops_characterization.py tests/test_execution_semantics.py tests/test_engine_metrics_summary_only.py tests/test_stop_loss_equity_curve.py tests/test_runtime_import_footprint.py -q
python -m ruff check backtest/metrics/engine_metrics_trade_ops.py --select C901 --config "lint.mccabe.max-complexity=12"
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/audit_maintainability.py
python tools/audit_complexity.py
```

### WP-31 slot broker risk fills 拆分记录

- 实现 commit：`6c8ac0a4b137702db700f3e0d4e03532abd2f0ac`。公开模块保留延迟 facade，
  专用 `slot_broker_risk_fills.py` 引入 `_RiskDayContext` 与 `_SlotShadowState`，默认
  legacy 路径仍不加载 slot-broker 可选模块。
- strategy fills 规范化/replay、每日 desired quantities、risk note、affordable buy 和单笔
  risk delta 已分离；已发生成交统一推进 shadow cash/shares 与 order id，跳过成交不推进状态。
- characterization、slot engine、cash regression、broker edge 与 runtime footprint 联合回归
  `46 passed`；offline smoke、hotpath 四项和固定 `2025-05-16` TopN 通过。
- facade 从 534 行降至 213 行，专用实现为 498 行；500 行存量降至 `63` 个 / `48,501`
  行，复杂度降至 `39` 个 / excess `188` / max `29`，运行时模块预算保持 `117`。
  性能 smoke comparison `0.038s`、峰值 RSS `90.3MiB`，证据为
  `output/tools/perf_smoke/perf_smoke_20260725_155123_372241.json`。

验证命令：

```powershell
python -m pytest tests/test_slot_broker_characterization.py tests/test_slot_broker_engine.py tests/test_slot_cash_regressions.py tests/test_broker_edge_regressions.py tests/test_runtime_import_footprint.py -q
python -m ruff check backtest/slot_broker_risk_fills.py --select C901 --config "lint.mccabe.max-complexity=12"
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/audit_maintainability.py
python tools/audit_complexity.py
```

### WP-32 batch orchestration 拆分记录

- 实现 commit：`d0a8d90981ca282ebcaab7139da66b89317ef840`。`_BatchRunState` 集中
  resolved window、runtime flags、price/rank source 与执行上下文，主编排收口为 request、
  price source、market rank、execute、collect 五段共 25 行。
- panel signal 继续显式早返回；serial generator 和 Joblib `return_as=generator` 保持惰性。
  BatchPlan 从多处分散重算改为最终 cache/rank 状态后的单次构建；loky 继续传完整
  `market_rank_store`，direct/threading 继续传 `worker_market_rank_store`。
- characterization、cache lifecycle、parallel planning、session、support、worker、panel、payload
  与 runtime footprint 回归共 `140 passed`；offline smoke、hotpath 四项和固定 TopN 通过。
- `engine_batch.py` 从 948 行降至 917 行，execution helper 合并进已加载且仅 378 行的
  collect 模块；500 行存量降至 `63` 个 / `48,469` 行，复杂度降至 `38` 个 / excess
  `177` / max `29`，运行时预算保持 `117`。性能 smoke comparison `0.045s`、峰值 RSS
  `90.5MiB`，证据为 `output/tools/perf_smoke/perf_smoke_20260725_180954_186094.json`。

验证命令：

```powershell
python -m pytest tests/test_engine_batch_characterization.py tests/test_batch_shared_cache_lifecycle.py tests/test_batch_parallel_planning.py tests/test_batch_session_cache.py tests/test_engine_batch_support.py tests/test_batch_worker_runtime.py tests/test_runtime_import_footprint.py -q
python -m pytest tests/test_engine_batch_panel.py tests/test_engine_batch_worker_payload.py -q
python -m ruff check backtest/engine_batch.py --select C901 --config "lint.mccabe.max-complexity=15"
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/audit_maintainability.py
python tools/audit_complexity.py
```

### WP-33 allocation state machine 拆分记录

- 实现 commit：`e25ce3e00b5cc31fee723c6d31ff5db1708167dd`。新增 287 行的
  `allocation/state.py`，以 frozen/slots `AllocationInputs`、mutable/slots `AllocationState`
  和 `AllocationDiagnostics` 分离只读输入、候选/slot 状态及诊断计数；旧 reentry import
  路径保留兼容 facade，默认 runtime 以新模块替换旧模块而非叠加加载。
- `build_trade_segments` 收口为 prepare、initialize、process、finalize 共 24 行；共享
  `sig_idx`、同日 deferred 顺序、slot ownership/reentry、round-robin 推进条件、price/meta
  cache 复用、进度计数、validation precedence 和诊断 schema 保持不变。
- allocator、execution、end-to-end、determinism、runtime cache、slot cash、window-end 与 import
  boundary 联合回归 `139 passed`；offline smoke、hotpath 四项和固定 TopN 通过。
- allocator 从 1,100 行降至 1,044 行，state 模块为 287 行；500 行存量降至 `63` 个 /
  `48,413` 行，复杂度降至 `37` 个 / excess `164` / max `29`，runtime 模块数保持 `117`。
  性能 smoke comparison `0.037s`、峰值 RSS `90.8MiB`，证据为
  `output/tools/perf_smoke/perf_smoke_20260725_183041_759900.json`。

验证命令：

```powershell
python -m pytest tests/test_allocator_empty_reentry_mode.py tests/test_allocator_group_cap.py tests/test_allocator_price_meta.py tests/test_allocator_progress.py tests/test_allocator_slot_assignment_mode.py tests/test_allocator_trade_segments_characterization.py tests/test_end_to_end_consistency.py tests/test_execution_policy_propagation.py tests/test_execution_semantics_matrix.py tests/test_import_boundaries.py tests/test_offline_determinism_invariants.py tests/test_p0_regressions.py tests/test_runtime_cache_boundaries.py tests/test_slot_cash_regressions.py tests/test_trading_allocator_basic.py tests/test_window_end_next_open.py tests/test_runtime_import_footprint.py -q
python -m ruff check backtest/allocation/allocator.py backtest/allocation/state.py --select C901 --config "lint.mccabe.max-complexity=15"
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/audit_maintainability.py
python tools/audit_complexity.py
```

### WP-40 分组覆盖率与渐进 Mypy 记录

- 实现 commit：`7887785`。`config/coverage-groups-v1.json` 将 320 个 tracked 产品 Python
  文件固定为 289 个六组成员和 31 个具名排除项；清单自缩、重复归组、陈旧 pattern、缺失或
  未跟踪 coverage 文件及 floor 回退全部 fail closed。full gate 复用完整测试生成的同一 JSON，
  原有 `--cov-fail-under=75` 未降低。
- fresh `1738 passed` 后 overall statement/branch/combined 分别为 `79.23% / 64.97% / 75.52%`。
  六组 combined 为 contracts `72.93%`、data/cache `77.82%`、execution/netvalue/trading
  `79.61%`、orchestration/allocation `80.75%`、strategies runtime/static `47.86%`、Web backend
  `75.35%`；floor 按 raw ratio 向下截断，overall 下一目标 80%，execution 与 contracts branch
  下一目标 70%。
- `mypy-v1-progressive.ini` 按五个阶段纳入 15 个代表文件，启用 `check_untyped_defs`，不使用
  `ignore_errors`、`disable_error_code` 或批量 `type: ignore`。渐进 Mypy、13 文件 contract
  Mypy 和 `src/jshs` Mypy 均通过。
- 分组门禁聚焦合同、Ruff、offline smoke、hotpath 四项、固定 `2025-05-16` TopN 9 行和 runtime
  footprint 通过。性能 comparison `0.037s`、峰值 RSS `90.7MiB`，证据为
  `output/tools/perf_smoke/perf_smoke_20260725_190503_496175.json`。新增门禁模块均低于 500 行；
  维护性保持 `63 / 48,413`，复杂度保持 `37 / 164 / 29`，runtime 模块数保持 `117`。

验证命令：

```powershell
python -m pytest tests/test_grouped_coverage_audit.py tests/test_mypy_progressive_contract.py tests/test_full_release_tools.py -q
python -m mypy --config-file mypy-v1-progressive.ini
python -m mypy --config-file mypy-v1-contracts.ini
python -m mypy src/jshs
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/audit_maintainability.py
python tools/audit_complexity.py
```

### WP-41 策略单向发布记录

- 实现 commit：`064db19`。`web/strategy_publication_manifest.json` 固定 7 个 canonical source、
  Web snapshot、config 和 LF-normalized SHA-256；6 个 generated source/snapshot 原始字节不变，
  `codex_focus_medium_frontier_ge2` 从 builtin source 单向同步缺失的 timing-cache 注入。
- 发布器先验证 schema、唯一所有权、路径、全路径 symlink/junction、UTF-8 source/config 和 config
  module，再暂存全部 replacement/rollback。manifest 最后替换，发布后复核仍处于回滚事务内；
  中途 replace 或最终复核失败都会逆序恢复，故障注入验证 snapshot/manifest 逐字节恢复且无临时
  文件残留。`--check` 全程只读并已接入所有 full-gate profile。
- 实际 Web 目录固定为 7 个 managed + 5 个 Web-only；`web/data/admin` uploads 不属于 manifest，
  发布器不会扫描、删除或覆盖未声明目录。该同步只消除源码漂移，不重新解释策略收益或验证状态。
- publication/full-gate 合同 `32 passed`，Web 注册/catalog 消费者 `28 passed`；Ruff、offline、
  hotpath 四项、固定 TopN 和 runtime footprint 通过。性能 comparison `0.036s`、峰值 RSS
  `90.7MiB`，证据为 `output/tools/perf_smoke/perf_smoke_20260725_215813_710735.json`。
  发布器为 491 行；维护性保持 `63 / 48,413`，复杂度保持 `37 / 164 / 29`。

验证命令：

```powershell
python tools/publish_web_strategy_snapshots.py --check
python -m pytest tests/test_strategy_snapshot_publication.py tests/test_full_release_tools.py -q
python -m pytest tests/test_strategy_snapshot_publication.py web/tests/test_library_persistence_regressions.py::test_codex_focus_medium_frontier_ge2_is_registered_in_web_library web/tests/test_library_persistence_regressions.py::test_unique_generated_strategies_are_registered_in_web_library web/tests/test_strategy_library_catalog.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
python tools/audit_maintainability.py
python tools/audit_complexity.py
```

### WP-42 deprecated compatibility 审计记录

- 实现 commit：`6efcaa99e03959c7bc3978108effeeb86ebd2fa5`。保留
  `integrations/agent_runtime`、`integrations/openclaw` 及 MCP/HTTP callable surface，不因仓库内
  无调用者推断外部消费者不存在；中央不可变元数据固定 owner `V1 architecture maintainers`、
  since `2026-07-14`、review/expiry `2027-01-14` 和三项 canonical replacements。
- Agent CLI、MCP CLI/tool、OpenClaw CLI/workflow/HTTP route 集合按原有值精确冻结。所有兼容
  JSON 路径只追加 `deprecation`，原 `status` / `phase`、HTTP code 和错误语义不变；导入中央模块
  及两个兼容包的全部 13 个 Python 模块无 warning、stdout 或 stderr。
- 产品 import gate 扫描所有受 Git 跟踪的非测试 Python，不依赖已知顶层根清单，并覆盖普通、
  `from`、相对和可静态解析的 literal dynamic import，包括 importlib alias、关键字参数、字符串
  literal 拼接及 `__package__` / `__name__` 相对解析。兼容实现自身保留内部调用豁免。
- 聚焦兼容回归 `69 passed`，Ruff、`py_compile`、offline smoke 和 runtime footprint 通过。
  性能 comparison `0.039s`、峰值 RSS `90.6MiB`，证据为
  `output/tools/perf_smoke/perf_smoke_20260725_221651_747454.json`；维护性保持
  `63 / 48,413`，复杂度保持 `37 / 164 / 29`，runtime 模块数保持 `117`。

验证命令：

```powershell
python -m pytest tests/test_deprecated_compatibility_contract.py tests/test_agent_runtime.py tests/test_agent_runtime_protocols.py tests/test_openclaw_adapters.py tests/test_openclaw_runtime.py tests/test_experiment_registry_tools.py -q
python -m pytest tests/test_runtime_import_footprint.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
python tools/audit_maintainability.py
python tools/audit_complexity.py
```

---

## 11. 新对话启动模板

新对话不要一次领取多个工作包。第一轮使用：

```text
请先完整阅读 AGENTS.md、docs/architecture/CURRENT_ARCHITECTURE.md、
docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md 和
docs/architecture/V1_DEBT_ARCHITECTURE_IMPLEMENTATION_PLAN_2026-07-24.md。

如果当前未提交内容恰好只有该实施方案、docs/architecture/README.md 和
docs/README.md，请先核对 diff 并创建一个 docs-only 计划采纳提交；本提示明确授权该提交。
如果存在其他未提交内容，不得处理或混入提交，先报告并停止。

本轮只执行计划中的 WP-00，不修改 V2/V3，不新增或下载数据。
先检查工作树和当前 HEAD，按文档生成 clean baseline；若门禁失败，停止后续工作，
定位失败并给出独立修复建议。完成后更新实施方案进度表，记录 commit、命令和证据路径。
```

WP-00 完成后的后续对话使用：

```text
请读取 AGENTS.md 和
docs/architecture/V1_DEBT_ARCHITECTURE_IMPLEMENTATION_PLAN_2026-07-24.md，
确认进度表与当前 Git HEAD。本轮只执行下一个 pending 工作包 <WP-ID>。

遵守一项 PR 一个职责、不得提高预算、不得更新性能 baseline、不得触碰 V2/V3、
不得新增或下载数据。先补聚焦测试，再实施，按验证矩阵完成所有门禁，最后更新进度表。
如果发现需要外部数据或会改变交易语义，立即停止并按偏差协议记录，不自行扩展范围。
```

---

## 12. 文档关系

- 当前架构事实：`docs/architecture/CURRENT_ARCHITECTURE.md`
- 当前债务和预算：`docs/architecture/MAINTAINABILITY_DEBT_REGISTER.md`
- 产品边界：`docs/PRODUCT_BOUNDARY.md`
- 使用和验证入口：`docs/handbook.md`
- 历史文档取回：`docs/archive/README.md`

若本文与当前代码事实冲突，以代码、同 SHA 的门禁报告和 `CURRENT_ARCHITECTURE.md` 为准，并在当前工作包中修正文档。
