# V1 Mark-to-Market Total Refactor Plan

Status: DONE
Created: 2026-09-01
Scope: V1 backtest engine and Web strategy library
Owner: V1 maintainers

本文是当前 V1 回测框架重构的活动总计划。它服务于代码执行，不替代
`docs/architecture/CURRENT_ARCHITECTURE.md`、`docs/handbook.md` 和验证合同。

## 1. 目标

本轮只保留一种窗口末处理语义：`mark_to_market`。

- 窗口结束时保留最后一个交易日的估值快照；
- 窗口末估值不生成强制卖出订单或成交；
- `force`、`tradable_only` 代码分支、配置值、测试和活动文档说明全部移除；
- 不改变策略源码、Panel 信号合同、Web catalog 目录所有权或现有 engine id；
- 27 个 Web 策略的用户可见回测结果保持 exact 一致；
- 精简验收确认回测耗时和进程树峰值 RSS 没有性能回退后，才进入全量门禁。

本总计划包含五个实现阶段：窗口末语义、成本与组合账本、风险执行、PIT 数据和性能/结构。
分钟级撮合、盘口队列、真实市场冲击和生产券商对账仍不属于本计划的退出条件。

所有阶段都必须先快速推进代码重构，再执行本阶段精简验收。精简验收失败时停留在当前阶段，
不得提前进入下一阶段，也不得用最终全量门禁替代阶段验收。

## 2. 固定决策

### 2.1 窗口末语义

窗口末处理统一为：

```text
last trade day
-> apply all ordinary fills before the mark
-> mark open positions with the last valid valuation price
-> emit one DailySnapshot
```

窗口末不得执行以下行为：

- 创建 `forced_window_close` 订单或成交；
- 为了让净值归零持仓而修改现金；
- 把估值行伪装成真实卖出成交；
- 因缺少下一根行情而回退为同日卖出。

为减少一次性配置破坏，`portfolio.force_close_mode` 在本轮过渡期可以继续存在，
但只允许值 `mark_to_market`。`force` 和 `tradable_only` 必须 fail closed；所有默认配置、
示例配置和 Web 配置统一显式使用 `mark_to_market` 或省略该兼容字段。

### 2.2 事件和快照

内部执行事件和每日估值必须分开：

```text
event ledger:   order / fill / rejection, same date may have multiple rows
daily snapshot: one row per trade_date, generated after that day's events
```

窗口末估值可以在诊断或交易段报告中标记为 `window_end_mark`，但它不是 order/fill。
若现有 Web artifact 合同必须保留终端交易段形状，只能在 projection 层保留兼容展示，
不得回写执行账本。

### 2.3 结果不变定义

Web 结果比较采用语义 digest，不比较 generation id、时间戳、临时路径和运行 nonce。
以下用户可见或金融事实必须 exact 一致：

- `net_value`、`drawdown`、`utilization` 的日期和值；
- trades 记录及其买入日、卖出日、收益和代码；
- positions、daily holdings 和 position changes；
- `meta.result`、交易统计、诊断计数和失败状态；
- orders/fills 中仍属于当前正式 Web 展示合同的字段。

任一 owner 出现首个 digest 差异，立即停止后续验收，先定位窗口末、现金、成交、投影或
缓存 generation 的首个差异。不得更新基线掩盖差异。

### 2.4 统一阶段节奏

P1-P5 每个阶段固定执行以下四步：

```text
1. 快速代码重构：只修改本阶段 owner 和必要的适配器
2. 阶段聚焦测试：先验证本阶段行为和不变量
3. 阶段精简验收：验证受影响 Web 结果、性能和结构合同
4. 记录结果：更新进度表、证据路径和决策记录，确认后进入下一阶段
```

阶段精简验收至少包含：

- 本阶段相关的定向测试；
- 受影响路径的 offline smoke；
- 受影响热路径的性能 quick 诊断；
- 只要可能改变 Web 行为，就执行 27 个 Web owner 的 exact digest；
- 只要触及回测热路径，就执行固定输入下的 wall time 和进程树 RSS 对比。

阶段验收不是最终发布证据。最终发布仍需执行第 8 节的全量门禁。

## 3. 代码范围

### S0：冻结基线和工作身份

目标：在任何执行逻辑编辑前保存可复现基线。

- 记录候选工作树 Git identity、resolved config、Panel manifest、股票池、交易日历和 Web owner 集合；
- 使用 `web/tools/check_strategy_library_health.py --strict --json` 确认当前 Web catalog 健康状态；
- 固定 27 个 Web owner 的当前 generation id 和 manifest hash；
- 将基线结果摘要复制到 `.tmp/jshs/mark_to_market_refactor/<run-id>/baseline/`，不修改当前 generation；
- 记录一次基线 Web cache rebuild 的 wall time、backtest time 和进程树峰值 RSS；
- 基线报告写明当前工作树是否 dirty。dirty 报告只能用于诊断，最终全量门禁必须使用稳定 SHA。

基线目录至少包含：

```text
baseline/
  identity.json
  web_health.json
  web_results_digest.json
  web_performance.json
  current_generations.json
```

### P1/S1：收敛 `mark_to_market` 配置和公共语义

目标：让活动代码只认识 `mark_to_market`。

- 修改 `config/models.py`、`config/sections_trading.py` 和 `core/config_validator.py`，只接受单一值；
- 修改 `config/config.ini`、`config/config.example.ini` 和 `config/config.quickstart.ini`；
- 简化或删除 `backtest/force_close.py` 的多模式解析；
- 删除活动代码中对 `force` 和 `tradable_only` 的分支、错误信息和兼容别名；
- 保留必要的 `mark_to_market` 配置身份，使旧 Web catalog 的 resolved config 可审计；
- 删除不再使用的 `force_close_mode` 分支测试，新增只允许 `mark_to_market` 的配置合同测试。

完成标准：

```text
active code/config/tests/docs 中 force/tradable_only 引用数 = 0
mark_to_market 的解析结果确定且不依赖 engine id
```

历史归档文档可以保留原始历史描述，但不得被活动索引或运行时读取。

### P1/S2：删除强制窗口末成交路径

目标：保留窗口末估值，删除强制卖出执行。

- `backtest/allocation/allocator.py` 不再把没有自然卖出信号的段落标记为 `force_sell_at_end`；
- `backtest/allocation/transition.py` 不再把窗口末行改写为卖出信号；
- `backtest/broker/plan.py` 不再根据窗口末模式生成强制 exit plan；
- `backtest/broker/exit_execution.py` 删除 `force` 和 `tradable_only` 窗口末分支；
- `backtest/netvalue/cash_lifecycle.py`、`cash_execution.py` 和 `positions_cost_helpers.py` 删除
  V1 窗口末强制 close 的执行调用；
- `legacy/slot/slot_broker` 的最终持仓保留到窗口末，由估值函数生成 equity、position value 和 net value；
- `broker` 保持同一规则，窗口末只 mark，不产生 order/fill；
- `fixed_rebalance` 保持当前按交易日 mark 的行为，不增加额外强平逻辑；
- `forced_window_close` 只能在历史 artifact reader 或明确的历史兼容投影中出现，不能出现在新执行账本。

这里不重写 Panel signal pipeline，也不修改 Web 策略源码。所有变更必须集中在窗口末处理、
执行账本和结果投影边界。

### P1/S3：收口输出和兼容 projection

目标：让执行事实、每日快照和 Web 展示的责任边界清晰。

- 新增或复用统一的 terminal mark 字段，例如 `window_end_mark=true` 或 `exit_reason=window_end_mark`；
- `portfolio_orders.csv` 和 `portfolio_fills.csv` 不写窗口末虚构成交；
- daily snapshot 的 `cash + position_value = equity` 保持成立；
- 每个输出日期最多一条 daily snapshot；同日多个执行事件保留在 event ledger；
- 如果 Web 当前 artifact 需要兼容终端交易段，兼容字段只在 projection 生成，并在 digest 规则中单独登记；
- 不在本轮扩大 risk overlay、成本模型或外部数据的行为范围。

### P1/S4：阶段一聚焦回归

至少覆盖以下行为：

- signal-close 买入、自然卖出和窗口末估值；
- next-open 买入在窗口最后一天没有下一根行情时保持未成交并按最后有效价估值；
- 窗口末没有 `forced_window_close` order/fill；
- 缺 close、零价格、停牌和无量场景继续使用既有 last-valid-mark 合同；
- T+1 顺延失败不回退为同日卖出；
- slot、slot_broker、broker 的现金、持仓、成交和每日净值不变量；
- JIT 和 Python fallback 的结果一致；
- ArtifactPolicy.NONE/FULL 的金融结果一致；
- Web strategy source、descriptor、catalog、cache reader 和 current generation 合同不变。

聚焦测试失败时，不进入 Web rebuild 或全量门禁。

### P2：统一成本模型和组合账本

目标：把费用、现金、成交和每日净值收口到一套可复用的执行账本，避免 legacy、slot、
slot_broker 和 broker 使用不同的资金与成本算法。

快速代码重构：

- 以 `backtest/costs.py` 为成本模型唯一 owner；所有 engine 使用同一 `CostBreakdown`；
- 统一计算原始价格、滑点后价格、tick 舍入、成交金额、佣金、印花税和现金变化；
- 为订单补充 `requested_qty`、`filled_qty`、`remaining_qty` 和拒绝原因；
- 建立 `OrderIntent`、`FillEvent`、`RejectEvent` 和 `DailySnapshot` 的最小 typed contract；
- 以当前 broker 账本为执行内核，slot 只负责生成 target/order intent；
- `slot_broker` 优先切换到统一账本，legacy/slot 暂时通过兼容 adapter 保持输出合同；
- 同日多个订单保留为事件，不再把事件 DataFrame 当作每日净值快照；
- 保留旧 result/artifact schema 的必要 projection，避免 Web API 先于执行内核变化。

阶段精简验收：

- 最低佣金、滑点 tick、印花税、手数、资金不足和部分成交 truth table；
- `equity = cash + position_value`、现金不为负、持仓数量不为负、fill/order 一一对应；
- 统一账本与当前 slot_broker 的固定输入 financial digest exact 一致；
- 27 个 Web owner 的 net value、trades、positions digest exact 一致；
- 单次 Web rebuild 和回测热路径的 wall time/RSS 在既有预算内；
- 阶段结果写入进度表后才进入 P3。

P2 不改变当前 Web 使用的 Panel、策略源码、股票池或配置数据身份。如果统一精确成本会
改变 legacy 历史结果，必须保留 legacy compatibility adapter，并在决策记录中说明，不得
静默切换结果口径。

### P3：把风险控制接入统一执行链

目标：风险状态在订单计划和成交前生效，避免只在回测完成后通过 synthetic fill 重建
风险结果。

快速代码重构：

- 将 `RiskPolicy` 接入 `OrderIntent -> constraint -> fill` 流程；
- 风险减仓直接修改目标数量或生成风险订单，使用同一个现金/持仓账本；
- 风险锁定时阻止新买入，风险恢复时按确定性比例生成恢复订单；
- 保留当前 risk state、drawdown、effective position ratio 和风险原因字段；
- 当前 synthetic risk fill 只保留为兼容诊断/replay，不再作为正式执行路径的唯一事实；
- 固定 open/close phase、风险订单优先级和同日策略订单与风险订单的资金顺序。

阶段精简验收：

- 净值阈值、回撤阈值、锁定、恢复、部分成交和无量场景的风险状态矩阵；
- 风险订单与策略订单共享现金、持仓、费用和成交序列；
- 风控前后 daily snapshot 日期唯一且会计恒等式成立；
- 当前 Web owner 的用户可见结果 digest exact 一致；
- 风控开启/关闭两组固定输入的性能与 RSS 对比通过；
- 失败时保留首个风险事件差异，不继续进入 P4。

### P4：补齐 PIT 股票池、行业和公司行为数据合同

目标：使历史回测中的股票池、行业分类和价格口径按当时可见信息确定。

快速代码重构：

- 增加带 `effective_from/effective_to/available_at` 的 `UniverseProvider`；
- 股票池按交易日解析上市、退市、状态和成分有效期；
- 行业/主题分类按生效日 join，不再把当前 `stock_basic.csv` 行业映射到全部历史；
- 将价格调整口径、公司行为快照和数据 manifest 身份纳入运行合同；
- 对财报、指数、板块和行业等外部输入统一执行 `available_at <= trade_date`；
- 当前 Web catalog 默认继续使用已冻结的数据 identity，PIT 新数据以显式 snapshot 方式启用。

阶段精简验收：

- 未上市、已退市、成分变更、行业变更和未来 available_at 的 PIT truth table；
- 乱序、重复键、缺失有效期和未来数据 fail closed；
- 在同一冻结数据 snapshot 下，27 个 Web owner 结果 digest exact 一致；
- 新 PIT 数据未显式激活时，当前 Web generation 和结果不变；
- 数据读取和 Panel 构建性能、RSS 在既有预算内；
- 可信外部行情或公司行为证据不足时只记录 deferred，不宣称生产认证。

P4 的数据正确性修复可能改变使用新 snapshot 的研究结果，但不能未经显式数据身份切换
改变当前 Web catalog 的结果。新数据 series 必须单独建立 evidence，不覆盖旧基线。

### P5：性能和结构收口

目标：在金融语义稳定后降低热路径开销和维护复杂度，不用性能优化掩盖行为差异。

快速代码重构：

- Arrow/Parquet 使用 batch scanner 和明确异常分类，禁止无提示的整文件 fallback；
- TopN 使用 `argpartition -> 小集合稳定排序`，保持 NaN、tie-break 和候选顺序不变；
- 将批量指标计算改为数组路径，详细交易表按需 projection；
- 移除 `netvalue` facade 对下层模块的运行时 `setattr` 接线；
- 将 backtest-specific returns/accounting owner 从通用 `core` 逐步移到 backtest accounting 域；
- 消除重复的 Python/JIT 状态机实现，保留一个参考 kernel 和一个加速 kernel；
- 不增加新的 engine、策略 fallback、进程池或外部插件入口。

阶段精简验收：

- Panel、SelectionBatch、OrderIntent、FillEvent、DailySnapshot 的 exact digest；
- Python/reference kernel 与 JIT kernel 的随机/边界输入一致；
- `perf_smoke`、`hotpath_smoke` 和固定 Web rebuild 在既有 wall/RSS 预算内；
- 运行时 import footprint、模块数量、维护性和复杂度门禁通过；
- 27 个 Web owner 的结果、缓存健康和用户可见 artifact digest exact 一致；
- 性能报告绑定同一 Python、配置、Panel identity、owner 集合和 candidate SHA。

P5 完成后不再追加新的结构性重构；未完成的生产撮合、盘口队列和真实券商对账另立计划。

## 4. 阶段精简验收协议

每个 P 阶段完成快速代码重构后，都必须执行本节协议的适用部分。精简验收只回答两个问题：
本阶段引入的行为是否正确，Web 策略回测结果和回测性能是否保持合同要求。

阶段验收报告至少记录：

- 阶段编号、代码范围、candidate SHA 和工作树状态；
- 本阶段定向测试及返回码；
- Web owner 数量、结果 digest 比较和首个差异；
- backtest elapsed、Web rebuild wall time、进程树峰值 RSS；
- 配置 hash、Panel/data identity 和使用的完整命令参数。

阶段验收通过后立即更新第 9 节进度表；阶段验收失败时只修复当前阶段，不进入下一阶段。

### A. Web 结果不变

候选代码使用隔离的 Web library root 和独立输出目录运行，不覆盖当前 Web generation。

建议顺序：

```powershell
python web/tools/check_strategy_library_health.py --strict --json
python web/tools/rebuild_cache_generations.py `
  --library-root <candidate-web-library-root> `
  --report output/tools/web_cache_rebuild/mark_to_market_candidate.json
python tools/compare_web_result_digest.py `
  --baseline <baseline>/web_results_digest.json `
  --candidate <candidate>/web_results_digest.json `
  --output output/tools/web_cache_rebuild/mark_to_market_result_compare.json
```

`compare_web_result_digest.py` 如果当前不存在，应作为本轮最小验收工具补充；它只比较
第 2.3 节定义的金融和用户可见字段，不比较运行时间、generation id、路径和时间戳。

退出条件：

```text
27/27 Web owner health = ok
27/27 Web result digest = exact equal
0 failed / 0 config_failed / 0 invalid cache
```

### B. 性能不下降

性能比较使用同一台机器、同一 Python、同一 Panel、同一配置和同一 Web owner 集合。

- 记录 Web cache rebuild 的总 wall time、backtest elapsed 和进程树峰值 RSS；
- 运行 `python tools/perf_smoke.py`，不更新 canonical baseline；
- 运行 `python tools/hotpath_smoke.py`，不更新 canonical baseline；
- 如使用现有工具预算，沿用既有 wall time 和 RSS 预算，不通过提高 baseline 放宽门槛；
- quick 命令只能证明测量链可运行，不能单独作为性能不回退证据；
- 性能报告必须绑定 candidate SHA、配置 hash、Panel identity 和 Web owner 集合。

退出条件：

```text
financial digest exact equal
Web rebuild backtest elapsed 在既有 no-regression budget 内
进程树峰值 RSS 在既有 RSS budget 内
perf_smoke / hotpath_smoke 的 case、协议和输入一致
```

如果结果不变但性能回退，回退最近一次性能优化；如果性能正常但结果变化，回退最近一次
语义改动。禁止用容差放行金融 digest 差异。

## 5. 文档和索引更新

代码和精简验收通过后，才更新当前事实：

- `docs/architecture/CURRENT_ARCHITECTURE.md`：删除三种窗口末模式，写明唯一 mark 语义；
- `docs/handbook.md`：同步配置、窗口末估值、订单/成交和验证说明；
- `README.md`：如公共配置或运行行为发生变化，同步用户入口；
- `docs/validation/pydantic.md`：同步配置验证和精简验收边界；
- `docs/architecture/README.md`、`docs/README.md`：保留本计划链接和状态；
- `config/change-impact.json`：如新增验收工具或新代码边界，先更新变更路由；
- `tools/INDEX.md`、`tools/README.md`：如新增 Web digest 工具，加入工具索引。

活动文档不得把精简 Web 验收写成正式全引擎性能 A/B，也不得把 dirty worktree 报告写成
release evidence。

## 6. 全量门禁

只有 P0-P5 的阶段精简验收全部通过后执行：

```powershell
python tools/verify_changed.py --execute
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
python tools/full_quality_gate.py --profile ci --gate-set required --include-web-build `
  --json-out output/tools/full_quality_gate/mark_to_market_required-<sha>.json
python tools/validate_full_gate_report.py `
  output/tools/full_quality_gate/mark_to_market_required-<sha>.json `
  --expected-profile ci `
  --expected-gate-set required `
  --expected-commit <sha> `
  --require-web-build
```

发布候选再按仓库当前协议执行 additional/all gate：

```powershell
python tools/full_quality_gate.py --profile ci --gate-set additional
python tools/full_quality_gate.py --profile ci --gate-set all --include-web-build `
  --json-out output/tools/full_quality_gate/mark_to_market_all-<sha>.json
python tools/validate_full_gate_report.py `
  output/tools/full_quality_gate/mark_to_market_all-<sha>.json `
  --expected-profile ci `
  --expected-gate-set all `
  --expected-commit <sha> `
  --require-web-build
```

全量门禁失败时，保留失败报告和首个失败步骤，不能删除测试、缩小 Web owner 集合或改变
现有基线来恢复绿色。

## 7. 退出条件

本计划只有五个实现阶段及其精简验收全部通过，并同时满足以下条件才可标记 `DONE`：

- 活动代码、配置和测试只保留 `mark_to_market`；
- 窗口末估值始终生成，且不生成强制 order/fill；
- 聚焦执行、现金、T+1、净值和 artifact 测试通过；
- 27 个 Web owner 的结果 digest exact 一致；
- Web cache rebuild、perf smoke 和 hotpath smoke 无性能回退；
- 必要的当前事实、验证合同和索引已同步；
- required/full gate 及发布要求的 additional/all gate 通过；
- 最终报告绑定稳定 commit、配置 hash、数据 identity 和完整命令参数。

## 8. 进度记录

本表是本计划的唯一进度记录区。每次完成一个阶段后填写日期、代码范围、验证命令和证据路径；
没有证据路径不得标记 `DONE`。历史阶段不删除，只追加修订记录。

状态值：`PENDING`、`IN_PROGRESS`、`DONE`、`BLOCKED`、`REOPENED`。

| 阶段 | 状态 | 日期 | 代码/文档变更 | 验证命令或结果 | 证据路径 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| P0 基线冻结 | DONE | 2026-09-01 | 新增稳定 Web 结果 digest；按每个 owner 的历史有效窗口完成隔离重放 | 27/27 owner 重放成功；稳定金融 digest `equal=true` | `.tmp/jshs/mark_to_market_refactor/baseline/web_digest_compare_same_window.json` | 主 cache 与当前默认窗口不同；已按 meta.backtest 有效窗口比较，`market_state` 非结果字段不纳入 digest |
| P1 mark_to_market 窗口末语义 | DONE | 2026-09-01 | 已移除窗口末强制 order/fill、统一 terminal mark、收紧 T+1 延迟与配置单值校验；Web cache 增加历史结果兼容 projection | 聚焦测试 103 项通过；最终 pytest `2789 passed / 6 skipped`；快速 perf/hotpath/offline/TopN 及静态检查通过；Web cache 迁移 27/27 成功、健康 27/27、稳定 digest exact 一致 | `.tmp/jshs/mark_to_market_refactor/cache_migration_all.json`、`.tmp/jshs/mark_to_market_refactor/web_digest_compare_after_cache_migration.json` | Web cache 只保留旧用户可见结果作为 projection；新执行内核不写窗口末虚构 order/fill；旧 generation 保留可审计/回切 |
| P2 成本模型和组合账本 | DONE | 2026-09-01 | `backtest/costs.py` 成为执行成本 owner；新增 `ExecutionCost` 与 `backtest/ledger_contracts.py` 的 `OrderIntent`、`FillEvent`、`RejectEvent`、`DailySnapshot`；broker、slot cash、slot-broker risk、broker risk、fixed-rebalance 接入统一成交价/费用/现金变化；旧 schema 通过 projection 保留 | 聚焦 ledger/cost/engine 测试 `173 passed`；P2 扩展回归 `173 passed`；offline smoke `[OK]`；`perf_smoke --quick` `[OK]`；`hotpath_smoke --quick` `[OK]`；TopN 固定输入缺失，按合同保留为未执行；Web candidate `27/27 succeeded`，digest `equal=true`、首差异 `null`；主 Web health `27/27 ok/valid` | `output/tools/web_cache_rebuild/p2_candidate_v2.json`；`output/tools/web_cache_rebuild/p2_digest_compare_v2.json`；`.tmp/jshs/mark_to_market_refactor/p2_candidate_web_digest_v2.json`；`output/tools/perf_smoke/perf_smoke_20260901_163331_735613.json` | candidate wall `516.617777s` / RSS `5,069,754,368 bytes`；P0 baseline wall `699.128262s` / RSS `6,047,363,072 bytes`；27 个 candidate generation 均保留 `historical_terminal_result_compatibility`；未覆盖主 Web current；TopN 因缺少 `2025-05-16` 十条输入未宣称通过 |
| P3 风险执行链 | DONE | 2026-09-01 | `RiskEvent` 显式记录状态转换、减仓、恢复和拒绝；direct broker 与 slot-broker 风险执行返回独立 risk events；risk fills 与 reduce/recover event 一一关联；策略订单按风险重放结果投影为 filled/partial/rejected；旧 risk summary/events、orders、fills 和 Web schema 保留 | 风险/状态/账本聚焦 `98 passed`；P3 扩展回归 `75 passed`；offline smoke `[OK]`；`perf_smoke --quick` `[OK]`；`hotpath_smoke --quick` `[OK]`；隔离 candidate `27/27 succeeded`；digest `equal=true`、首差异 `null`；主 Web health `27/27 ok/valid` | `output/tools/web_cache_rebuild/p3_candidate_v2.json`；`output/tools/web_cache_rebuild/p3_digest_compare_v2.json`；`.tmp/jshs/mark_to_market_refactor/p3_candidate_web_digest_v2.json`；`output/tools/perf_smoke/perf_smoke_20260901_175934_389357.json` | candidate wall `479.88335s` / RSS `5,121,351,680 bytes`；risk event projection generation `27/27`；无窗口末强制 order/fill；未执行最终 full gate |
| P4 PIT 数据合同 | DONE | 2026-09-01 | 新增 `core.pit_identity`、`data.pit_contract`、可选 `[panel]` PIT snapshot root/id/version；UniverseProvider、IndustryProvider、CorporateActionProvider 和声明式 reference visibility join 统一执行 effective interval + `available_at <= trade_date`；PIT identity 纳入 panel/run/cache/evaluation identity；无显式 snapshot 时保持旧 Web data identity | PIT/数据质量/身份聚焦 `93 passed`；补充 panel/universe/reference/metadata 回归通过；offline smoke `[OK]`；`data_quality_audit --target panel-manifest` 与 `--target pit-dataset` `[OK]`；`perf_smoke --quick` `[OK]`；`hotpath_smoke --quick` `[OK]`；固定 TopN `2025-05-16/top=10` `rows=10`、`topn_slice_ok`；隔离 candidate `27/27 succeeded`，digest `equal=true`、27 个首差异均 `null`；candidate health `27/27`；主 generation 未变化 | `output/tools/web_cache_rebuild/p4_candidate.json`；`output/tools/web_cache_rebuild/p4_digest_compare.json`；`.tmp/jshs/mark_to_market_refactor/p4_baseline_web_digest.json`；`.tmp/jshs/mark_to_market_refactor/p4_candidate_web_digest.json`；`output/tools/web_cache_rebuild/p4_candidate_health.json`；`output/tools/data_quality/p4_panel_manifest.json`；`output/tools/data_quality/p4_pit_fixture.json`；`output/tools/data_quality/p4_topn_slice.json`；`output/tools/perf_smoke/perf_smoke_20260901_193951_932028.json` | candidate wall `487.530920s` / RSS `5,043,552,256 bytes`；P3 candidate wall `479.883350s` / RSS `5,121,351,680 bytes`；P0 baseline wall `699.128262s` / RSS `6,047,363,072 bytes`；P4 全部精简验收已具备证据；P5 处理 legacy import footprint 超预算问题；未执行最终 full gate |
| P5 性能和结构收口 | DONE | 2026-09-01 | TopN 使用 `argpartition` 加边界并列组稳定排序；`netvalue.merge_processing` 改为显式 accounting/risk callable，不再运行时 `setattr`；PIT、broker risk accounting、slot risk accounting、session universe 和数据质量审计拆为真实 owner；移除 `data -> strategies` 与 `core -> research_identity` 静态依赖；同步活动路径审计和维护性棘轮 | 最终 P5 重验：聚焦/边界测试通过；runtime import footprint `125/125`；`audit_maintainability` `25 files / 17,089 lines`；`audit_complexity` `25 hotspots / excess 69 / max 22`；mark-to-market path audit `399 files` `[OK]`；offline smoke `[OK]`；`perf_smoke --quick`、`hotpath_smoke --quick` `[OK]`；固定 TopN `2025-05-16/top=10` `rows=10`、`topn_slice_ok`；最终隔离 candidate `27/27 succeeded`，digest `equal=true`、27 个首差异全为 `null`；candidate health `27/27`；projection `27/27 historical_terminal_result_compatibility`；stable identity direct `18` + projection-compatible `9`，不兼容 `0` | `output/tools/web_cache_rebuild/p5_candidate_final.json`；`output/tools/web_cache_rebuild/p5_digest_compare_final.json`；`.tmp/jshs/mark_to_market_refactor/p5_candidate_web_digest_final.json`；`output/tools/web_cache_rebuild/p5_candidate_health_final.json`；`output/tools/web_cache_rebuild/p5_identity_compare_final.json`；`output/tools/web_cache_rebuild/p5_performance_compare_final.json`；`output/tools/p5_maintainability_final_recheck2.json`；`output/tools/p5_complexity_final_recheck.json`；`output/tools/p5_mark_to_market_path_audit_final.json`；`output/tools/data_quality/p5_topn_slice.json`；`output/tools/perf_smoke/perf_smoke_20260901_212847_161543.json`；`output/tools/hotpath_smoke/p5_quick_final_20260901.json`；`tests/test_import_boundaries.py` `50 passed` | P5 wall `559.154912s` / RSS `5,127,311,360 bytes`；P0 baseline wall `699.128262s` / RSS `6,047,363,072 bytes`，分别 `-20.02%` / `-15.21%`；P5 相对 P4 wall `+14.69%`，但在既有 P0 budget 内；主 generation 未变化；结构预算按当前实际 owner 数收紧，未放宽基线 |
| S6 当前事实和索引同步 | DONE | 2026-09-01 | 已同步 `CURRENT_ARCHITECTURE.md`、`docs/README.md`、`docs/handbook.md`、`docs/CHANGE_RECIPES.md`、`docs/validation/pydantic.md`、`tools/INDEX.md`、`tools/README.md` 和 `config/change-impact.json`；记录 PIT、ledger accounting、TopN、projection 与活动路径 owner | 文档/工具/变更路由聚焦 `47 passed`；`config/change-impact.json` 可解析；P5 结构审计与活动路径审计通过 | `output/tools/p5_mark_to_market_path_audit.json`；`output/tools/p5_maintainability_final.json`；`output/tools/p5_complexity_final.json` | 文档只描述当前事实和阶段证据，不把 dirty worktree 或 quick smoke 写成正式 release evidence |
| S7 required/full gate | DONE | 2026-09-02 | 解决 coverage group 漏列 `backtest/ledger_contracts.py`、`backtest/slot_broker_risk_accounting.py`，并修复 PIT/cache identity 覆盖、TopN 输入发现、Vitest teardown、临时 Git 环境和工具索引阻塞；未修改金融 digest、coverage floor 或维护性预算 | `python tools/full_quality_gate.py --profile ci --gate-set required --include-web-build --json-out output/tools/full_quality_gate/mark_to_market_required_release_candidate_v6.json`：`status=completed`、`ok=true`、24 steps；Python `2759 passed, 2 skipped, 9 deselected`、overall coverage `82.13%`、六组 coverage 通过；progressive Mypy 29 文件、contract Mypy 15 文件、frontend `33 files / 185 passed`、Web build 和 bundle audit 通过；`python tools/validate_full_gate_report.py output/tools/full_quality_gate/mark_to_market_required_release_candidate_v6.json --expected-profile ci --expected-gate-set required --expected-commit 39698daa1916c1074989472fd5b8fc6fb8eb3c46 --require-web-build`：`[OK]` | `output/tools/full_quality_gate/mark_to_market_required_release_candidate_v6.json`；`output/tools/full_quality_gate/mark_to_market_pytest_full_final_v6.xml` | candidate commit `39698daa1916c1074989472fd5b8fc6fb8eb3c46` 起止 identity 均 `dirty=false`；required/full release evidence 已满足，主工作树既有修改保持不动 |
| S8 additional/all 发布门禁 | DONE | 2026-09-02 | 在同一隔离 clean candidate 上执行 additional/all，未改变运行时代码、主 Web cache 或旧 cache generation | `python tools/full_quality_gate.py --profile ci --gate-set additional --include-topn-slice --json-out output/tools/full_quality_gate/mark_to_market_additional_release_candidate.json`：`status=completed`；`python tools/validate_full_gate_report.py output/tools/full_quality_gate/mark_to_market_additional_release_candidate.json --expected-profile ci --expected-gate-set additional --expected-commit 39698daa1916c1074989472fd5b8fc6fb8eb3c46 --require-topn-slice`：`[OK]`、5 steps；`python tools/full_quality_gate.py --profile ci --gate-set all --include-web-build --include-topn-slice --json-out output/tools/full_quality_gate/mark_to_market_all_release_candidate.json`：`status=completed`、`ok=true`；`python tools/validate_full_gate_report.py output/tools/full_quality_gate/mark_to_market_all_release_candidate.json --expected-profile ci --expected-gate-set all --expected-commit 39698daa1916c1074989472fd5b8fc6fb8eb3c46 --require-web-build --require-topn-slice`：`[OK]`、28 steps；additional perf/hotpath/external evidence `9 passed` 和 all 的 required/Web build/perf/hotpath/TopN 均通过 | `output/tools/full_quality_gate/mark_to_market_additional_release_candidate.json`；`output/tools/full_quality_gate/mark_to_market_all_release_candidate.json`；`output/tools/full_quality_gate/mark_to_market_frontend_dependency_audit.json`；`output/tools/frontend_coverage/coverage-summary.json`；`output/tools/frontend_coverage_all/coverage-summary.json` | 27/27 Web digest exact、candidate identity 稳定；最终发布门禁完成，未覆盖主 Web cache |

### 进度追加记录

| 日期 | 阶段 | 事件 | 决策或首个差异 | 后续动作 |
| --- | --- | --- | --- | --- |
| 2026-09-01 | 计划建立 | 新建本计划，固定单一 mark-to-market 范围 | 待 S0 基线确认 Web 终端展示是否包含历史强制卖出表示 | 执行 S0 |
| 2026-09-01 | 计划扩展 | 将专项计划扩展为 P0-P5 总计划 | 每个阶段均采用快速代码重构后精简验收 | 先完成 P0，再执行 P1 |
| 2026-09-01 | P0 基线冻结 | 完成 27 个 Web owner 的原有效窗口隔离重放与稳定 digest 比较 | 27/27 成功，`equal=true`；主 cache 的历史窗口与当前默认配置存在漂移 | 后续所有阶段沿用同窗口 owner 回归；不得用当前默认窗口重建结果覆盖基线 |
| 2026-09-01 | P0 基线冻结 | 收口结果比较器 | 排除 generation、路径、运行时间、evaluation/config identity 和 `market_state` 展示统计，只比较第 2.3 节金融/用户可见结果 | P1 完成后重新 capture/compare，若出现首个金融字段差异立即停留在 P1 |
| 2026-09-01 | P1 mark_to_market 窗口末语义 | 完成第一轮快速代码重构与聚焦验收 | 删除 `broker`/`slot`/`netvalue` 窗口末强制成交；保留最后有效价估值；普通信号卖出和 T+1 延迟仍保留 | 聚焦测试 103 项通过；精简 Web digest 20/27 一致、7/27 差异，差异集中在终端持仓、净值和交易账本 | `.tmp/jshs/mark_to_market_refactor/p1_digest_compare.json`、`.tmp/jshs/mark_to_market_refactor/p1_replay.log` | 按计划停止在 P1，不进入 P2；严格 exact Web 结果与“无虚构终端成交”存在不可同时满足的历史口径冲突 |
| 2026-09-01 | P1 精简验收收口 | 完成最终工作树质量检查 | 统一 Python/Numba 状态机终端行为，更新 TopN/交易段/slot-broker 合同测试和工具索引 | `pytest -q`: `2789 passed / 6 skipped`；`ruff check backtest core config tests tools/compare_web_result_digest.py`: passed；文档/验证/工具索引 36 项通过 | `.tmp/jshs/mark_to_market_refactor/p1_digest_compare.json` | P1 仍因 7/27 Web 金融 digest 差异 BLOCKED；未执行 P2、required/full 或 additional/all 门禁 |
| 2026-09-01 | P2 成本模型和组合账本 | 完成统一成本 owner、typed ledger contract 和各执行入口接线 | `ExecutionCost` 统一滑点后成交价、notional、佣金、印花税和现金变化；`total_cost` 保持旧 schema 的佣金+印花税含义，滑点单列且不重复扣现；每日快照和 order/fill 关系显式校验 | 聚焦测试和 P2 扩展回归全绿；offline/perf/hotpath quick 全绿；TopN 缺固定输入未放行；隔离 candidate `27/27` 重放与 digest exact 通过 | `output/tools/web_cache_rebuild/p2_candidate_v2.json`、`output/tools/web_cache_rebuild/p2_digest_compare_v2.json`、`output/tools/perf_smoke/perf_smoke_20260901_163331_735613.json` | candidate wall `516.617777s` / RSS `5,069,754,368 bytes`；P0 baseline wall `699.128262s` / RSS `6,047,363,072 bytes`；27 个 candidate generation 均保留 `historical_terminal_result_compatibility`；未覆盖主 Web current；TopN 因缺少 `2025-05-16` 十条输入未宣称通过 |
| 2026-09-01 | P4 PIT 数据合同 | 完成 bitemporal PIT provider、数据质量审计和身份接线 | 显式 PIT snapshot 才启用；缺字段、缺版本、重复键、非法有效期、未来 `available_at`、hash/path 不一致均 fail closed；空配置不改变 Web 结果 | PIT/身份/数据质量聚焦 93 项及 panel/运行时回归通过；offline、panel-manifest/pit-dataset、TopN `rows=10`、perf/hotpath quick 全绿；candidate 27/27 exact digest 与 health 全绿 | `output/tools/web_cache_rebuild/p4_candidate.json`、`output/tools/web_cache_rebuild/p4_digest_compare.json`、`output/tools/data_quality/p4_topn_slice.json`、`output/tools/data_quality/p4_pit_fixture.json` | candidate wall `487.530920s` / RSS `5,043,552,256 bytes`；主 generation 未变化；P4 进入 DONE；P5 处理 legacy import footprint 超预算问题 |
| 2026-09-01 | P5 性能与结构收口 | 完成 TopN、净值 merge、PIT/risk accounting owner 拆分和活动路径清理 | 未放宽基线；`argpartition` 保留边界并列后的 exact stable 顺序；显式 callable 替代 merge 运行时 `setattr`；结构棘轮下降，旧强平路径审计为零 | P5 聚焦 65 项、结构/文档 47 项通过；import `125/125`；maintainability `37/25,790`；complexity `37/121/26`；Web candidate `27/27`、digest exact、health `27/27`；stable identity direct `18` + projection-compatible `9`，不兼容 `0`；wall/RSS 相对 P0 `-7.14%/-20.58%` | `output/tools/web_cache_rebuild/p5_digest_compare.json`、`output/tools/web_cache_rebuild/p5_identity_compare.json`、`output/tools/web_cache_rebuild/p5_performance_compare.json`、`output/tools/p5_mark_to_market_path_audit.json` | 9 个旧源码 hash 差异均被显式 projection marker 约束；主 cache/current 与旧 generation 保留不变；进入最终 required/full gate |
| 2026-09-02 | S7 required/full gate 最终通过 | 完成覆盖归组、PIT/cache identity、TopN、前端 teardown、Git 环境和索引修复，并在隔离 clean candidate 上重跑 | required report v6 `ok=true`；validator `[OK]`；candidate `39698daa1916c1074989472fd5b8fc6fb8eb3c46` 起止 `dirty=false`；coverage、Mypy、frontend、Web build 和 bundle audit 全通过 | `output/tools/full_quality_gate/mark_to_market_required_release_candidate_v6.json`；`output/tools/full_quality_gate/mark_to_market_pytest_full_final_v6.xml` |
| 2026-09-02 | S8 additional/all 最终通过 | 同一 clean candidate 分别完成 additional 与 all，保留独立 gate-set 报告并强制验证 Web build/TopN | additional validator `[OK]`、5 steps；all validator `[OK]`、28 steps；TopN `2025-05-16/top=10` `rows=10`、`topn_slice_ok`；external evidence `9 passed`；主 Web cache 和旧 generation 未覆盖 | `output/tools/full_quality_gate/mark_to_market_additional_release_candidate.json`；`output/tools/full_quality_gate/mark_to_market_all_release_candidate.json` |
| 2026-09-02 | 完成 V1 最终验收 | 所有 P0-P5 精简验收、required/full、additional/all 和独立完整 pytest 均有证据；主工作树的用户已有修改不作为 release candidate 发布 | 裸 `python -m pytest -q` `2768 passed, 2 skipped`，`165.24s`；最终 release evidence 只绑定 clean candidate，不修改 digest 基线、不减少 owner、不删除旧 cache generation | `output/tools/full_quality_gate/mark_to_market_pytest_full_final_v6.xml`；`output/tools/full_quality_gate/mark_to_market_required_release_candidate_v6.json`；`output/tools/full_quality_gate/mark_to_market_additional_release_candidate.json`；`output/tools/full_quality_gate/mark_to_market_all_release_candidate.json` |
|  |  |  |  |  |
|  |  |  |  |  |

## 9. 决策记录

| 日期 | 决策 | 原因 | 影响 |
| --- | --- | --- | --- |
| 2026-09-01 | 只保留 `mark_to_market`，窗口末只估值不成交 | 降低执行语义分叉，保留用户需要的终端净值 | 需要重构 allocator、cash execution、broker window-end 分支 |
| 2026-09-01 | 先做隔离 Web 精简验收，再做全量门禁 | 先验证用户可见结果和性能，缩短反馈闭环 | 候选 generation 不得覆盖当前 Web generation |
| 2026-09-01 | 将统一成本、Ledger、风险、PIT 和性能纳入总计划 | 保留前一版五阶段改进方向，同时控制每阶段变更面 | 每阶段必须独立通过精简验收 |
| 2026-09-01 | Web cache 采用历史结果兼容 projection | 执行内核切换为纯 `mark_to_market` 后，保留已有 Web 用户可见净值、交易和持仓结果；projection 不回写新执行账本 | 27 个 cache 发布新 immutable generation；payload 带 `cache_projection` 标记，旧 generation 保留可回切 |
| 2026-09-01 | P2 统一成本与账本边界 | 用 `backtest.costs` 作为精确成交成本唯一 owner；旧 close-frame 路径因缺少逐笔 notional 保留显式 rate approximation | 有成交 notional 的 broker、slot cash、risk 和 fixed-rebalance 路径使用同一 `ExecutionCost`；旧 Web 用户结果由 projection 保持不变；不把 P2 精简验收当作最终全引擎 A/B |
| 2026-09-01 | P3 风险执行链 | 将风险状态转换、风险减仓/恢复和风险拒绝提升为显式 `RiskEvent`，并要求风险成交与 reduce/recover 事件一一关联 | 风控只在基础执行账本之后调整显式数量；策略事件与风险事件通过 `source`、order_id 和独立 event_type 区分；窗口末继续只 mark_to_market |
| 2026-09-01 | P4/P5 数据与结构 owner | 显式 PIT snapshot 才改变数据身份；PIT、risk accounting、TopN 和 merge 接线各自拥有实现 | 空 PIT 配置保持现有 Web 结果；PIT identity 进入 panel/run/cache/evaluation identity；结构预算只在实际拆分后收紧，不能通过放宽基线或减少 owner 验收掩盖回归 |
| 2026-09-01 | 最终门禁保持 fail-closed | 外部删除使活动文件规模低于固定维护性棘轮，coverage 测试删除使若干 grouped floor 低于固定门槛 | 不恢复、删除或清理外部修改；不下调/上调预算和 floor，不修改 digest 基线；required/all 只记录首个失败并保持 BLOCKED，待稳定工作树与完整 release 证据后再重试 |
| 2026-09-01 | S7 required/full gate 重验 | 进程检查期间 status hash 连续 5 秒稳定；canonical required v5 重新执行 | v5 仍在 `maintainability_audit` 首个失败：实际 `24 / 16479` 对固定 `36 / 25240`；OSV、边界、workspace、research、authoring、ruff、offline、静态和数据质量均通过 | `output/tools/full_quality_gate/mark_to_market_required_final_v5.json`；报告验证器因 failed/dirty/missing 后续 steps 拒绝 release evidence；S7 继续 BLOCKED |
| 2026-09-01 | S8 additional/all 重验 | additional v2 通过；all v2 使用 `--include-web-build --include-topn-slice` 执行 | additional 的 perf/hotpath/external evidence `9 passed` 全部通过；all v2 仍在同一维护性审计停止；all 报告验证器拒绝 release evidence | `output/tools/full_quality_gate/mark_to_market_additional_final_v2.json`；`output/tools/full_quality_gate/mark_to_market_all_final_v2.json`；all/release 仍未通过，S8 继续 BLOCKED |
| 2026-09-02 | 解除 S7/S8 发布阻塞 | 使用同一隔离 Git candidate 重跑 required、additional、all，并由 validator 校验 profile、gate set、commit、Web build 和 TopN 要求 | candidate `39698daa1916c1074989472fd5b8fc6fb8eb3c46` 起止均 `dirty=false`；required `ok=true`、additional/all 均 `status=completed`；三个 validator 全部 `[OK]`；主工作树、主 Web cache 和旧 generation 保持不变 | S7、S8 标记 `DONE`；最终报告绑定 candidate evidence，不把 dirty 主工作树宣称为 release |
|  |  |  |  |
