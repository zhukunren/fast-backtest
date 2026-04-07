# Engine V2 独立项目实施计划

**文档状态**: active draft  
**创建日期**: 2026-04-05  
**当前目标**: 在仓库内以完全独立子项目方式孵化 V2 回测内核  
**项目根目录**: `projects/engine_v2/`

---

## 1. 背景与原则

V2 不再作为当前 `backtest/` 目录下的渐进重构分支实现，而是以**完全独立的新项目**推进。

本方案的核心原则：

- 不在现有 `app/ / backtest/ / web/ / ai/` 主链里混入新的 V2 运行时代码
- V2 有自己的项目根、自己的 `pyproject.toml`、自己的 `src/`、自己的 `tests/`
- V2 先建立稳定领域契约，再逐步补 execution / accounting / analytics
- 当前主项目继续维持 V1 主线；V2 在成熟前不替换现有运行入口
- 所有 V2 进度都回写到本文档，避免“代码和计划脱节”

---

## 2. 为什么必须做成独立项目

把 V2 做成独立项目，而不是继续塞进现有 `backtest/`，主要是为了避免以下问题：

1. **命名污染**
   - 如果直接在根目录下继续新增 `engine_v2/` 运行时代码，调用方很容易误把它当成“已可接入的主链模块”。
   - 独立到 `projects/engine_v2/` 后，实验性质与边界会更清晰。

2. **依赖污染**
   - V2 未来很可能拥有与当前主项目不同的测试、打包、依赖、约束。
   - 独立项目结构能避免把这些试验性依赖扩散到主项目根配置。

3. **迁移节奏可控**
   - V1 继续稳定维护，V2 独立演进。
   - 等 V2 执行内核成熟后，再通过 adapter 接入，而不是边写边污染现有入口。

4. **边界更真实**
   - 如果 V2 真的要成为“统一 simulator/accounting 内核”，它就不应该从 Day 1 就依赖当前 `portfolio_runner.py` 的历史语义。
   - 独立项目能逼着我们把契约定义清楚，而不是借旧模块暗中兜底。

---

## 3. 目标目录结构

```text
projects/engine_v2/
  pyproject.toml
  README.md
  src/
    engine_v2/
      api/
      domain/
      data/
      strategy/
      portfolio/
      execution/
      accounting/
      analytics/
      adapters/
  tests/
```

说明：

- `projects/engine_v2/src/engine_v2/` 是唯一真实包根
- `projects/engine_v2/tests/` 是 V2 自己的测试目录
- 当前主项目根目录不再放置 V2 运行时代码

---

## 4. 分阶段计划

| Phase | 状态 | 目标 | 交付物 | 验证 |
|---|---|---|---|---|
| Phase 0 | completed | 明确 V2 采用独立子项目路线 | 本计划文档 + 路径决策 | 文档审阅 |
| Phase 1 | completed | 建立独立项目根与打包骨架 | `projects/engine_v2/pyproject.toml` `projects/engine_v2/README.md` | 文件检查 |
| Phase 2 | completed | 建立 contract-first 骨架 | `src/engine_v2/*` + `tests/test_contracts.py` | `python -m pytest projects/engine_v2/tests -q` |
| Phase 3 | completed | 实现 legacy signal adapter | `strategy/legacy_signal_adapter.py` + 对应测试 | targeted pytest |
| Phase 4 | completed | 实现最小 portfolio policy | TopN + equal weight policy | targeted pytest |
| Phase 5 | completed | 实现最小 execution simulator | long-only + next_open + fees/slippage | targeted pytest |
| Phase 6 | completed | 实现最小 accounting engine | fills -> ledger -> positions_end | targeted pytest |
| Phase 7 | completed | 实现最小 reporters | curve/assess view | targeted pytest |
| Phase 8 | completed | 补 V1/V2 对照基线 | baseline docs + regression notes | smoke + slice checks |
| Phase 9 | pending | 决定是否接入主项目 adapter | app/web/ai integration RFC | review gate |

---

## 5. 详细任务清单

### Phase 0 - 路线确认

- [x] 确认 V2 改为独立子项目
- [x] 确认项目根路径使用 `projects/engine_v2/`
- [x] 确认 V2 不直接接入当前主运行入口
- [x] 创建独立项目实施计划文档

### Phase 1 - 独立项目骨架

- [x] 创建 `projects/engine_v2/`
- [x] 创建 `projects/engine_v2/pyproject.toml`
- [x] 创建 `projects/engine_v2/README.md`
- [x] 创建 `projects/engine_v2/src/`
- [x] 创建 `projects/engine_v2/tests/`
- [x] 将早期 V2 骨架迁入独立项目目录

### Phase 2 - contract-first 包骨架

- [x] 建立 `api/`
- [x] 建立 `domain/`
- [x] 建立 `data/`
- [x] 建立 `strategy/`
- [x] 建立 `portfolio/`
- [x] 建立 `execution/`
- [x] 建立 `accounting/`
- [x] 建立 `analytics/`
- [x] 建立 `adapters/`
- [x] 定义 `RunSpec`
- [x] 定义 `EngineRequest`
- [x] 定义 `RunResult`
- [x] 定义 `SignalIntent` / `TargetIntent`
- [x] 定义 `Order` / `Fill` / `PositionLot` / `DailyLedgerSnapshot`
- [x] 添加骨架测试

### Phase 3 - legacy signal adapter

- [x] 定义 adapter 输入/输出边界
- [x] 仅桥接当前 `trade_function(df)` 到 `SignalIntent`
- [x] 不把旧状态机语义继续上卷到 V2 核心
- [x] 添加针对 adapter 的最小单测

### Phase 4 - portfolio policy

- [x] 实现 `IntentNormalizer`
- [x] 实现 `TopNRankPolicy`
- [x] 实现 `EqualWeightSizingPolicy`
- [x] 输出最小 order requests

### Phase 5 - execution simulator

- [x] 支持 `next_open`
- [x] 支持停牌/涨跌停/无量拒单
- [x] 支持手续费/印花税/滑点
- [x] 生成 `Fill`

### Phase 6 - accounting engine

- [x] 基于 fills 构建持仓
- [x] 计算 cash / realized / unrealized pnl
- [x] 构建 `DailyLedgerSnapshot`
- [x] 输出 `positions_end`

### Phase 7 - reporters

- [x] 生成 curve view
- [x] 生成 assess summary
- [x] 生成最小 diagnostics payload

### Phase 8 - 对照基线

- [x] 选定 V1 对照 case
- [x] 写差异解释文档
- [x] 明确哪些差异属于语义升级

### Phase 9 - 接入决策

- [ ] 评估是否需要 app adapter
- [ ] 评估是否需要 web/ai adapter
- [ ] 明确接入 gate，不抢跑集成

---

## 6. 当前已完成实现

截至本次更新，已完成：

1. 建立独立项目根：`projects/engine_v2/`
2. 将早期 `engine_v2/` 骨架迁移到 `projects/engine_v2/src/engine_v2/`
3. 建立独立测试目录：`projects/engine_v2/tests/`
4. 提供以下合同层模块：
   - `api/models.py`
   - `api/errors.py`
   - `api/runner.py`
   - `domain/enums.py`
   - `domain/intents.py`
   - `domain/orders.py`
   - `domain/fills.py`
   - `domain/positions.py`
   - `domain/ledger.py`
   - `domain/snapshots.py`
   - `data/bundle.py`
   - `strategy/protocol.py`
   - `portfolio/context.py`
   - `portfolio/protocols.py`
   - `execution/protocols.py`
   - `accounting/protocols.py`
   - `analytics/protocols.py`
5. 为未来各子目录放置了占位模块，确保边界和目录不会漂移
6. 添加独立合同测试：`projects/engine_v2/tests/test_contracts.py`
7. 实现 `projects/engine_v2/src/engine_v2/strategy/legacy_signal_adapter.py`
8. 添加 adapter 单测：`projects/engine_v2/tests/test_legacy_signal_adapter.py`
9. 实现 `projects/engine_v2/src/engine_v2/portfolio/normalizer.py`
10. 实现 `projects/engine_v2/src/engine_v2/portfolio/rankers.py`
11. 实现 `projects/engine_v2/src/engine_v2/portfolio/sizers.py`
12. 实现 `projects/engine_v2/src/engine_v2/portfolio/order_builder.py`
13. 添加 portfolio 单测：`projects/engine_v2/tests/test_portfolio_policy.py`
14. 实现 `projects/engine_v2/src/engine_v2/execution/slippage.py`
15. 实现 `projects/engine_v2/src/engine_v2/execution/fees.py`
16. 实现 `projects/engine_v2/src/engine_v2/execution/taxes.py`
17. 实现 `projects/engine_v2/src/engine_v2/execution/tradability.py`
18. 实现 `projects/engine_v2/src/engine_v2/execution/fill_model.py`
19. 实现 `projects/engine_v2/src/engine_v2/execution/simulator.py`
20. 添加 execution 单测：`projects/engine_v2/tests/test_execution_policy.py`
21. 实现 `projects/engine_v2/src/engine_v2/accounting/lot_matcher.py`
22. 实现 `projects/engine_v2/src/engine_v2/accounting/valuation.py`
23. 实现 `projects/engine_v2/src/engine_v2/accounting/pnl.py`
24. 实现 `projects/engine_v2/src/engine_v2/accounting/snapshots.py`
25. 实现 `projects/engine_v2/src/engine_v2/accounting/book.py`
26. 添加 accounting 单测：`projects/engine_v2/tests/test_accounting_policy.py`
27. 实现 `projects/engine_v2/src/engine_v2/analytics/curve.py`
28. 实现 `projects/engine_v2/src/engine_v2/analytics/assess.py`
29. 实现 `projects/engine_v2/src/engine_v2/analytics/trade_log.py`
30. 实现 `projects/engine_v2/src/engine_v2/analytics/diagnostics.py`
31. 实现 `projects/engine_v2/src/engine_v2/analytics/reporters.py`
32. 贯通 `projects/engine_v2/src/engine_v2/api/runner.py`
33. 添加 analytics / runner 单测：`projects/engine_v2/tests/test_analytics_policy.py` `projects/engine_v2/tests/test_runner_pipeline.py`
34. 实现 `projects/engine_v2/src/engine_v2/domain/rejections.py`
35. 实现 `projects/engine_v2/src/engine_v2/execution/rejections.py`
36. 将 portfolio / execution 协议升级为带 rejections 的结构化结果
37. 将 portfolio sizing 改为 execution-aware price proxy + cash-constrained sizing
38. 在 diagnostics 中输出结构化 rejections
39. 扩展单测覆盖现金约束、price proxy 与 rejection 行为
40. 新增 baseline fixtures：`projects/engine_v2/tests/baseline_cases.py`
41. 新增 baseline 测试：`projects/engine_v2/tests/test_v1_v2_baselines.py`
42. 新增差异归因文档：`projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
43. 在 portfolio order metadata 中补 `reserved_cash` / `order_sequence`
44. 在 execution 内部引入顺序现金账本与最小持仓账本
45. 支持 `partial_fill_cash_limit` / `partial_fill_volume_cap`
46. 将 baseline case 从 3 个扩展到 5 个
47. 将 `DailyLedgerSnapshot` 扩展为账本可见的 `blocked_cash` / `available_cash`
48. 让 accounting 接收 `orders + rejections`，按交易日重建 frozen cash / release 语义
49. 将 frozen cash 结果透出到 curve diagnostics，并补充 fill/rejection/multi-order 聚合测试
50. 将 `DailyLedgerSnapshot` 扩展为 `pending_proceeds` / `buying_power`，区分 settled cash 与可复用 buying power
51. 将 execution 内部现金状态升级为 settled cash + pending proceeds，并按 execution date 稳定排序订单尝试
52. 将 baseline case 从 5 个扩展到 8 个，覆盖同日卖出待回款复用、run-end pending proceeds 与多订单资金链
53. 在 fill metadata 中补 `settled_cash_before/after`、`pending_proceeds_before/after` 与 `buying_power_before/after`
54. 将 `RunSpec` 公共合同扩展为 `sell_cash_settlement_lag`，并让 execution/accounting 默认跟随 run spec 结算配置
55. 在 execution 内部引入 shared per-bar liquidity ledger，同 symbol + 同 execution bar 订单会顺序消耗同一流动性池
56. 支持 `partial_fill_position_limit`，并在 fill metadata 中补 `bar_liquidity_before/after` 与 `position_quantity_before/after`
57. 将 baseline case 从 8 个扩展到 11 个，覆盖多日 settlement lag、共享 bar 流动性队列与 sell position-limit partial fill
58. 将 `RunSpec` 公共合同扩展为 `max_margin_loan` / `margin_interest_daily_rate`
59. 在 execution/accounting 内部引入独立 `margin_loan` 状态，并将已结算卖出回款优先用于归还融资负债
60. 为账本与 diagnostics 增补 `margin_loan` / `margin_headroom`，使融资占用与剩余信用额度对外可见
61. 让 `TopNEqualWeightPortfolioPolicy` 在 day-zero sizing 时可使用配置化 margin headroom
62. 将 baseline case 从 11 个扩展到 13 个，覆盖 margin-loan buying power 与日级 financing accrual
63. 将 `RunSpec` 公共合同进一步扩展为 `intraday_credit_limit` / `margin_buffer_ratio`
64. 在 execution/accounting 内部引入 `intraday_credit_used` 日内状态，并在日终先与 cash/pending proceeds 净额对冲，再决定是否转入隔夜 margin loan
65. 为账本与 diagnostics 增补 `intraday_credit_headroom`，使日内信用额度对外可见
66. 让 `TopNEqualWeightPortfolioPolicy` 在 sizing 时应用 margin-buffer 后的有效隔夜融资上限
67. 将 baseline case 从 13 个扩展到 15 个，覆盖 intraday credit 资金链与 margin-buffered leverage
68. 将 `RunSpec` 公共合同进一步扩展为 `short_borrow_daily_rate`
69. 实现 `projects/engine_v2/src/engine_v2/execution/borrow.py`
70. 实现 `projects/engine_v2/src/engine_v2/execution/long_short_simulator.py`
71. 实现 `projects/engine_v2/src/engine_v2/accounting/long_short_book.py`
72. 为账本与 diagnostics 增补 `market_value_short` / `gross_exposure` / `net_exposure`
73. 扩展单测覆盖 short-side execution/accounting 与 `short_borrow_daily_rate`
74. 将 baseline case 从 15 个扩展到 16 个，覆盖 short sell + borrow fee + cover
75. 在 execution 内部引入 same-bar short borrow availability ledger
76. `LongShortNextOpenExecutionPolicy` 支持从 bar 列读取 `short_borrow_available`，并对同 bar short queue 顺序消耗
77. 为 fill metadata 补充 `borrow_capacity_before/after`
78. 将 baseline case 从 16 个扩展到 17 个，覆盖 short borrow capacity queue
79. 将 `RunSpec` 公共合同进一步扩展为 `long_maintenance_margin_ratio` / `short_maintenance_margin_ratio`
80. 在 execution/accounting/analytics 内部引入 `maintenance_margin_requirement` / `maintenance_margin_excess`
81. `LongOnlyNextOpenExecutionPolicy` / `LongShortNextOpenExecutionPolicy` 对 `BUY` / `SHORT_SELL` 增加 maintenance-margin gating
82. 扩展单测覆盖 long/short maintenance-margin partial fill 与账本指标
83. 将 baseline case 从 17 个扩展到 18 个，覆盖 maintenance-margin-gated leverage
84. 在 later trade dates + run-end sweep 中补 forced liquidation / margin-call workflow
85. 扩展单测与 baseline case 到 19 个，覆盖 forced maintenance liquidation
86. 在 `LongShortNextOpenExecutionPolicy` 中补 cross-day locate lifecycle / locate headroom 约束
87. 扩展单测与 baseline case 到 20 个，覆盖 short locate lifecycle
88. 在后续 trade dates + run-end sweep 中补 locate recall / forced close-out workflow
89. 扩展单测与 baseline case 到 21 个，覆盖 short locate recall closeout
90. 将 `RunSpec` 公共合同进一步扩展为 `short_borrow_rate_tiers` 与 `ShortBorrowRateTier`
91. execution/accounting 新增按 short lot 固化的 borrow pricing tiers，并在 fill metadata 中显式输出 tier allocations
92. 扩展单测与 baseline case 到 22 个，覆盖 short borrow pricing tiers
93. 将 `RunSpec` 公共合同进一步扩展为 `house_maintenance_margin_buffer_ratio`
94. execution 在 `BUY` / `SHORT_SELL` gating 与 forced maintenance closeout sizing 中同时应用 house maintenance buffer 目标
95. forced maintenance / locate recall sweep 对未完成 closeout 输出结构化 `forced_closeout_*` residual rejection
96. analytics 对 trade-log / diagnostics 保留 fill/rejection metadata 透传
97. 扩展单测与 baseline case 到 24 个，覆盖 house maintenance buffer 与 short locate recall partial closeout residual
98. execution 支持按 side 读取 `ask_volume` / `bid_volume`，并在列存在时把 same-bar liquidity 拆成独立 bid/ask pools
99. 扩展单测覆盖 short-side house maintenance buffer、`forced_closeout_insufficient_cash`、`forced_closeout_unresolved` 与 side-specific orderbook pools
100. 扩展单测与 baseline case 到 28 个，覆盖 short-side house maintenance buffer、显式 residual closeout branches 与 bid/ask side pools

---

## 7. 当前未完成实现

当前仍未实现：

- 主项目接入 adapter
- 更完整的 broker 级资金语义（更完整的 locate/borrow recall、partial/unfunded closeout、更复杂的 house rules、corporate action）
- partial fill / queue 的更复杂 broker 语义（撤单、跨 bar 优先级、price-level depth、更细成交回报与更真实订单簿）

也就是说，当前独立项目已经具备“**独立项目骨架 + 最小可运行链**”，但还不具备“可直接替换主项目”的成熟度。

---

## 8. 进度日志

### 2026-04-05 - 初始落地

**完成内容**

- 确认 V2 采用独立子项目路线，而不是继续混入主项目根运行时
- 新建 `projects/engine_v2/` 项目根
- 迁移早期 V2 骨架到 `projects/engine_v2/src/engine_v2/`
- 新建独立测试 `projects/engine_v2/tests/test_contracts.py`
- 更新索引文档，登记独立项目计划与路径

**验证**

```powershell
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- 独立项目边界已经建立
- 后续可按 contract-first 方式继续推进 Phase 3+
- 当前主项目运行链未被 V2 代码侵入

### 2026-04-05 - Phase 3 完成

**完成内容**

- 实现 `LegacySignalAdapter`，明确输入边界为 legacy `trade_function(df)` + `MarketDataBundle.prices.frames`
- 实现 `convert_legacy_trade_frame_to_intents()`，只把 `direction` 解释为 `SignalIntent`
- 将 legacy `buy_signal_raw/sell_signal_raw/score` 等旧列收敛为 metadata，而不是继续上卷为 V2 核心协议
- 添加 `projects/engine_v2/tests/test_legacy_signal_adapter.py`
- 为独立子项目测试补 `projects/engine_v2/tests/conftest.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“纯合同骨架”进入“迁移桥接层已落地”阶段
- legacy 策略可以开始通过 adapter 输出规范化 intent
- 旧状态机、slot 语义、broker 语义尚未进入 V2 核心，边界仍然干净

### 2026-04-05 - Phase 4 完成

**完成内容**

- 实现 `IntentNormalizer`，明确当前 portfolio 层只接受 `SignalIntent`
- 实现 `TopNRankPolicy`，按 `score desc + symbol asc` 做确定性选股
- 实现 `EqualWeightSizingPolicy`
- 实现 `TopNEqualWeightPortfolioPolicy`，把 long-only / exit-long intent 转成最小 `Order`
- 添加 `projects/engine_v2/tests/test_portfolio_policy.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已具备最小的“signal intent -> order request”能力
- 当前 portfolio policy 仍是 Phase 4 过渡版本，使用 same-day reference price 做 sizing proxy
- execution / accounting 尚未落地，因此完整 run pipeline 仍未贯通

### 2026-04-05 - Phase 5 完成

**完成内容**

- 实现 `LongOnlyNextOpenExecutionPolicy`
- 实现 `BpsSlippageModel` / `PercentageFeeModel` / `SellOnlyPercentageTaxModel`
- 实现 `TradabilityGuard`，覆盖无量、停牌、涨跌停拒单
- 实现 `build_fill()` 辅助函数
- 添加 `projects/engine_v2/tests/test_execution_policy.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已具备最小的“order request -> fill”能力
- 目前拒单信息仍以内核内部跳过为主，后续可在 diagnostics/rejections 中结构化输出
- accounting 与 reporters 完成后，才适合真正贯通 `run_backtest_v2()`

### 2026-04-05 - Phase 6 完成

**完成内容**

- 实现 `LongOnlyAccountingPolicy`
- 实现 FIFO lot matching：`accounting/lot_matcher.py`
- 实现 close-based valuation / unrealized pnl / daily snapshot 构建
- 添加 `projects/engine_v2/tests/test_accounting_policy.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已具备最小的“fill -> ledger -> positions_end”能力
- 当前 accounting 仍限定 long-only + FIFO + daily close valuation
- 更复杂的现金冻结、保证金、借券与 corporate action 仍留待后续阶段

### 2026-04-05 - Phase 7 完成

**完成内容**

- 实现 curve / assess / trade_log / diagnostics 生成
- 提供 `DefaultAnalyticsPolicy`
- 贯通 `run_backtest_v2()` 最小执行链：intent -> order -> fill -> ledger -> diagnostics
- 添加 `projects/engine_v2/tests/test_analytics_policy.py`
- 添加 `projects/engine_v2/tests/test_runner_pipeline.py`
- 调整 `projects/engine_v2/tests/test_contracts.py`，改为验证 runner 可返回结构化结果

**验证**

```powershell
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已经可以作为独立子项目跑通最小端到端链路
- 当前 portfolio sizing 仍使用 same-day reference price proxy，不适合作为最终资金约束语义
- 下一阶段重点应转向 V1/V2 对照基线，而不是继续把主项目适配提前接进来

### 2026-04-05 - 运行链硬化（现金约束 / 拒单结构化 / 价格代理）

**完成内容**

- 新增 `OrderRejection` 结构化拒单记录
- 将 portfolio / execution 层输出升级为结构化结果，runner 可汇总 portfolio-stage 与 execution-stage rejections
- `TopNEqualWeightPortfolioPolicy` 改为使用 execution-aware price proxy；`next_open` 场景下按 next bar open 估算 sizing
- portfolio 层新增最小现金约束：预算不足以覆盖最小 lot 时输出结构化 rejection，而不是静默忽略
- execution 层新增结构化 rejection：`no_next_bar` / `no_volume` / `limit_up` / `limit_down` / `halted`
- diagnostics 新增 rejection 日志与 `rejection_count`
- 扩展测试覆盖 price proxy / cash rejection / execution rejection / diagnostics rejection 输出

**验证**

```powershell
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 当前已经具备最小的 execution-aware sizing 与结构化拒单能力
- 资金约束仍是轻量估算口径，不等同于最终 broker 级现金冻结/预占模型
- 在继续深化 execution/accounting 细节之前，优先回到 Phase 8 做 V1/V2 对照基线更合适

### 2026-04-05 - Phase 8 完成

**完成内容**

- 选定 3 个可复现 baseline cases，并落盘到 `projects/engine_v2/tests/baseline_cases.py`
- 添加 baseline 回归测试：`projects/engine_v2/tests/test_v1_v2_baselines.py`
- 新增差异归因文档：`projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
- 在差异文档中明确：
  - 哪些行为应追求与 V1 对齐
  - 哪些行为属于 V2 的有意升级
  - 当前应先补 broker 级资金语义，而不是主项目 adapter

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已经有最小可复现对照基线，不再只是“感觉上差不多”
- 当前最值得优先补的仍是 broker 级资金语义
- 在这一步之前，不建议推进主项目 adapter 接入

### 2026-04-05 - broker 级资金语义硬化（reserved cash / partial fill / baseline 扩展）

**完成内容**

- portfolio order metadata 补充 `reserved_cash` 与 `order_sequence`
- execution 层引入顺序现金账本与最小持仓账本
- 支持：
  - `partial_fill_cash_limit`
  - `partial_fill_volume_cap`
- fill metadata 新增 `requested_quantity / filled_quantity / unfilled_quantity / partial_fill`
- baseline case 从 3 个扩展到 5 个
- 更新差异归因文档，明确 cash reservation / partial fill 已进入第一轮可用状态

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已经进入“最小 broker-like 资金语义”阶段
- 当前还不等于完整 broker 模型，但已经不再是纯 all-or-nothing execution
- 下一步应继续把 frozen cash 从买侧扩展到更完整的 broker buying power / pending proceeds 语义，而不是转去做主项目 adapter

---

### 2026-04-06 - frozen cash 账本化（blocked_cash / available_cash / release）

**完成内容**

- `DailyLedgerSnapshot` 新增 `blocked_cash` 与 `available_cash`，使资金冻结不再只存在于 order metadata / execution 内部状态
- `LongOnlyAccountingPolicy` 现接收 `orders + rejections`，会在账本层按交易日重建买单冻结、fill release 与 rejection release
- `run_backtest_v2()` 已把 order / rejection 信息传入 accounting，end-to-end 结果会保留日级 frozen cash 轨迹
- analytics curve 现同步透出 `blocked_cash` / `available_cash`
- 新增测试覆盖：fill 后释放、execution rejection 后释放、同日多订单冻结汇总

**验证**

```powershell
python -m pytest projects/engine_v2/tests -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已经从“reserved cash 仅存在于 metadata/执行器内部”升级到“账本与 diagnostics 可见的 frozen cash”
- 买单冻结 / 解冻已经进入 accounting 主链，但卖出待回款 / pending proceeds 仍未显式建模
- 下一步最合适的是继续补 buying power / pending proceeds，而不是提前做主项目 adapter

---

### 2026-04-06 - pending proceeds / buying power / multi-order 资金链

**完成内容**

- `DailyLedgerSnapshot` 进一步新增 `pending_proceeds` 与 `buying_power`，显式区分 settled cash、冻结资金与可复用买入力
- `LongOnlyAccountingPolicy` 升级为 settled cash + pending proceeds 两段式账本；卖出成交后先进入 pending proceeds，按结算日转回 settled cash
- `LongOnlyNextOpenExecutionPolicy` 现也使用 settled cash + pending proceeds 内部现金状态，同日卖出待回款可供后续买单复用
- execution 层按实际 execution date 稳定排序 order attempts，降低多日 next-bar 差异对同日资金链的干扰
- baseline cases 从 5 个扩展到 8 个，新增覆盖：同日卖出待回款复用、期末 pending proceeds 保留、多订单顺序耗尽 buying power

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_accounting_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已经从“只有 frozen cash”推进到“frozen cash + pending proceeds + buying power”三层资金语义
- 同日卖出待回款复用与多订单顺序耗尽 buying power 已进入最小可用状态
- 下一步更值得补的是多日 settlement lag、margin/borrow 与 queue 级 partial fill，而不是主项目 adapter

---

### 2026-04-06 - configurable settlement lag / shared liquidity queue / sell position-limit

**完成内容**

- `RunSpec` 新增公共配置 `sell_cash_settlement_lag`，`LongOnlyNextOpenExecutionPolicy` 与 `LongOnlyAccountingPolicy` 默认都会读取该值，保证 execution/accounting 结算口径一致
- execution 层引入 shared per-bar liquidity ledger；同 symbol、同 execution date 的订单会按 `order_sequence` 顺序消费同一 bar 流动性
- fill metadata 新增 `bar_liquidity_before/after` 与 `position_quantity_before/after`，让 queue 与持仓约束结果可回放
- sell order 超过当前 long position 时，execution 会按 position cap partial fill，并显式输出 `partial_fill_position_limit`
- baseline cases 从 8 个扩展到 11 个，新增覆盖：
  - 两日 settlement lag carry
  - 共享 bar 流动性队列
  - sell position-limit partial fill

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_accounting_policy.py -q
python -m pytest projects/engine_v2/tests/test_contracts.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- `sell_cash_settlement_lag` 已从内部策略参数提升为 public run contract，execution/accounting 的现金结转边界更统一
- V2 已具备最小可复现的 shared-liquidity queue 与 sell position-cap 语义，但还不等于完整 broker 订单簿模型
- 下一步更值得补的是 borrow / intraday credit / margin buffer 与更细成交回报，而不是主项目 adapter

---

### 2026-04-06 - margin loan / financing accrual / funding headroom

**完成内容**

- `RunSpec` 新增公共配置 `max_margin_loan` 与 `margin_interest_daily_rate`，execution/accounting 默认都会读取该值
- `LongOnlyNextOpenExecutionPolicy` 现支持 basic margin-loan buying power；buy fill 可在 settled cash + pending proceeds 用尽后继续占用融资额度
- execution 会在跨日继续处理订单前，对已占用融资余额做日级 financing accrual，因此后续订单会看到真实剩余 headroom
- `LongOnlyAccountingPolicy` 现显式跟踪 `margin_loan`，并在 pending proceeds 结转为 settled cash 时优先归还融资负债
- `DailyLedgerSnapshot` / analytics curve 新增 `margin_loan` 与 `margin_headroom`
- `TopNEqualWeightPortfolioPolicy` 已可在 day-zero sizing 时使用配置化 margin headroom
- baseline cases 从 11 个扩展到 13 个，新增覆盖：
  - margin loan 扩展 buying power
  - financing 日级累计

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_accounting_policy.py -q
python -m pytest projects/engine_v2/tests/test_runner_pipeline.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“现金 + 待回款”推进到“现金 + 待回款 + 融资余额/剩余额度”的四层资金语义
- 当前已经具备 basic margin buying power 与 financing accrual，但还没有 borrow / intraday credit / margin buffer 等更完整 broker 资金模型
- 下一步更值得补的是 borrow / intraday credit 与更细 queue-report 语义，而不是主项目 adapter

---

### 2026-04-06 - intraday credit / margin buffer / effective overnight leverage

**完成内容**

- `RunSpec` 新增公共配置 `intraday_credit_limit` 与 `margin_buffer_ratio`
- execution 现支持日内信用额度：buy order 会在 settled cash / pending proceeds 之后，再消耗 intraday credit，再消耗 margin loan
- execution 在切换到下一 execution date 前，会先把当日 `intraday_credit_used` 与 cash / pending proceeds 对冲，剩余部分才转入隔夜 `margin_loan`
- accounting 现按同一规则处理 intraday credit，`DailyLedgerSnapshot` / analytics curve 新增 `intraday_credit_headroom`
- `TopNEqualWeightPortfolioPolicy` 现使用 margin-buffer 后的有效隔夜融资上限，而不是直接吃满原始 `max_margin_loan`
- baseline cases 从 13 个扩展到 15 个，新增覆盖：
  - intraday credit 支持同日资金链
  - margin buffer 限制隔夜杠杆

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_accounting_policy.py -q
python -m pytest projects/engine_v2/tests/test_runner_pipeline.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“现金 + 待回款 + 融资余额/剩余额度”进一步推进到“现金 + 待回款 + 日内信用额度 + 隔夜融资余额/剩余额度”的更完整资金语义
- 当前已经具备 basic intraday credit 与 margin buffer，但还没有 securities borrow、maintenance/house margin 与更复杂 broker 资金规则
- 下一步更值得补的是 borrow / richer intraday-credit report / 更细 queue-report，而不是主项目 adapter

---

### 2026-04-06 - minimal short borrow / collateral / cover

**完成内容**

- `RunSpec` 新增公共配置 `short_borrow_daily_rate`
- execution 新增 `LongShortNextOpenExecutionPolicy`，支持 `SHORT_SELL` / `BUY_TO_COVER`
- execution 内部引入 `held_short_proceeds`：
  - short-sale proceeds 会进入总现金与 collateral
  - 但不会进入普通 long buy 的 `buying_power`
  - `BUY_TO_COVER` 会优先释放并消费对应 collateral
- accounting 新增 `LongShortAccountingPolicy`：
  - 支持 short lots 的 FIFO 持仓
  - `DailyLedgerSnapshot` 正确输出 `market_value_short`
  - equity / exposure 现在能反映 short-side 风险
  - open short positions 会按 `short_borrow_daily_rate` 计提日级 borrow fee
- analytics curve 新增 `market_value_short` / `gross_exposure` / `net_exposure`
- baseline cases 从 15 个扩展到 16 个，新增覆盖：
  - short sell + borrow fee + cover

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_contracts.py -q
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_accounting_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“只有 long-side 资金语义”推进到“最小 long-short + borrow/collateral 账本语义”
- 现在已经具备 minimal short borrow / cover 能力，但还没有 locate、borrow availability、house rules、maintenance margin 与更复杂 short financing 规则
- 下一步更值得补的是 richer borrow / maintenance margin / 更细 queue-report，而不是主项目 adapter

---

### 2026-04-06 - short borrow availability / locate-cap queue

**完成内容**

- `LongShortNextOpenExecutionPolicy` 新增 same-bar short borrow availability ledger
- 当 execution bar 存在 `short_borrow_available` 列时，`SHORT_SELL` 会把它视为可借数量上限
- 同 symbol、同 execution date 的多个 short orders 会按 `order_sequence` 顺序消耗同一 borrow pool
- short-side fill metadata 新增：
  - `borrow_capacity_before`
  - `borrow_capacity_after`
- borrow availability 不足时：
  - 全部无法成交会显式输出 `insufficient_borrow`
  - 部分成交会显式输出 `partial_fill_borrow_limit`
- baseline cases 从 16 个扩展到 17 个，新增覆盖：
  - short borrow capacity queue

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“最小 short borrow/collateral”推进到“最小 locate-cap / borrow-availability queue”语义
- 现在已经具备 same-bar borrow availability 限制，但还没有 locate 生命周期、borrow availability 跨日状态、borrow pricing tiers 与 maintenance margin
- 下一步更值得补的是 maintenance margin / richer locate lifecycle / 更细成交回报，而不是主项目 adapter

---

### 2026-04-06 - maintenance margin / house-margin checks + forced liquidation

**完成内容**

- `RunSpec` 新增公共配置：
  - `long_maintenance_margin_ratio`
  - `short_maintenance_margin_ratio`
- execution 新增 maintenance-margin gating：
  - `LongOnlyNextOpenExecutionPolicy` 会在 `BUY` fill 前检查成交后账户是否仍满足 maintenance requirement
  - `LongShortNextOpenExecutionPolicy` 会在 `BUY` / `SHORT_SELL` fill 前做同类检查
  - 当 maintenance margin 成为约束时：
    - 全部无法成交会显式输出 `insufficient_maintenance_margin`
    - 部分成交会显式输出 `partial_fill_maintenance_margin`
- execution 新增 forced liquidation / margin-call workflow：
  - 在后续 execution date 与 run-end sweep 时，会重新检查 `maintenance_margin_excess`
  - 若账户已跌破 maintenance requirement，会自动生成 synthetic forced fills
  - long-only 会生成 forced `SELL`
  - long-short 会生成 forced `BUY_TO_COVER` / `SELL`
  - synthetic fill metadata 会显式输出：
    - `system_generated=True`
    - `forced_liquidation=True`
    - `liquidation_reason=\"maintenance_margin_call\"`
- fill metadata 新增：
  - `maintenance_margin_requirement_before/after`
  - `maintenance_margin_excess_before/after`
- accounting / analytics 新增日级账本字段：
  - `maintenance_margin_requirement`
  - `maintenance_margin_excess`
- execution 单测新增覆盖：
  - long-only later-date forced liquidation
  - long-short margin-call `BUY_TO_COVER`
- baseline cases 从 17 个扩展到 19 个，新增覆盖：
  - maintenance-margin-gated leverage
  - forced maintenance liquidation

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_contracts.py -q
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_accounting_policy.py -q
python -m pytest projects/engine_v2/tests/test_analytics_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“只有融资 headroom / intraday credit / margin buffer”推进到“execution + accounting 可见的 maintenance margin + later-date forced liquidation”
- 当前 house 风控语义已经不再只有“压缩有效 `max_margin_loan`”这一条，而是扩展到了 post-mark-to-market 的自动去杠杆 / 自动减仓
- 但 locate recall / forced close-out、borrow pricing tiers 与更复杂 house rules 仍未进入主链
- 下一步更值得补的是 locate recall / borrow pricing tiers / 更复杂 house rules，而不是主项目 adapter

---

## 9. 接下来应该做什么

建议严格按顺序推进，不要跳步：

1. 先补 partial/unfunded closeout / 更复杂 house rules / richer broker financing 等更完整 broker 资金口径
2. 再补更复杂的 partial fill / queue / cancellation / report 语义
3. 再增加 2-3 个 baseline cases 覆盖 partial closeout / richer house rules / 更复杂 order interaction
4. 再评估是否进入主项目 adapter 接入门
5. 最后决定是否提供 app/web/ai 侧桥接

---

### 2026-04-06 - richer locate lifecycle / cross-day locate headroom

**完成内容**

- `LongShortNextOpenExecutionPolicy` 新增 `short_locate_available` execution-bar 语义：
  - 当 bar 存在 `short_locate_available` 列时，会把它视为 execution date 上的总 locate cap
  - 已持有的 short position 会占用 locate headroom，而不是只约束同 bar 新单
- locate lifecycle 现在具备最小闭环：
  - 后续 `SHORT_SELL` 会先扣减当前已开的 short quantity，再决定当日剩余 locate headroom
  - `BUY_TO_COVER` 在同 execution bar 与后续 trade dates 都会释放 locate headroom
- short-side fill metadata 新增：
  - `locate_capacity_before`
  - `locate_capacity_after`
- locate capacity 不足时：
  - 全部无法成交会显式输出 `insufficient_locate`
  - 部分成交会显式输出 `partial_fill_locate_limit`
- execution 单测新增覆盖：
  - later short order 被 cross-day locate headroom 限制
  - `BUY_TO_COVER` 在同 execution bar 释放 locate headroom 后，后续 short order 可复用
- baseline cases 从 19 个扩展到 20 个，新增覆盖：
  - short locate lifecycle queue

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“same-bar borrow availability queue”推进到“cross-day locate headroom + locate release”语义
- 当前 short-side broker 语义已经不再只是 execution-bar borrow cap，而是开始区分“同 bar borrow pool”与“execution-date total locate cap”
- 但 locate recall / forced close-out、borrow pricing tiers 与更复杂 house rules 仍未进入主链
- 下一步更值得补的是 locate recall / borrow pricing tiers / 更复杂 house rules，而不是主项目 adapter

在完成更完整的 broker 资金语义之前，不建议开始 app/web/ai 接入。

---

### 2026-04-06 - locate recall / forced close-out

**完成内容**

- `LongShortNextOpenExecutionPolicy` 现会在后续 execution date 与 run-end sweep 中检查 `short_locate_available`
- 若当前 open short quantity 高于当日 locate cap，会自动生成 synthetic `BUY_TO_COVER`，把仓位收缩回 locate 上限
- locate recall closeout 现在与现有 cross-day locate lifecycle 接成最小闭环：
  - `short_locate_available` 既约束新开 short，也约束后续已持有 short 的允许上限
  - 同时保留 `BUY_TO_COVER` 释放 locate headroom 的语义
- synthetic fill metadata 新增 / 固化：
  - `system_generated=True`
  - `locate_recall=True`
  - `closeout_reason=\"locate_recall\"`
  - `locate_limit_before/after`
  - `locate_required_reduction_before/after`
- execution 单测新增覆盖：
  - later-date locate recall forced `BUY_TO_COVER`
- baseline cases 从 20 个扩展到 21 个，新增覆盖：
  - short locate recall closeout

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“cross-day locate headroom”推进到“locate cap drift -> automatic closeout”的最小 locate recall 语义
- 当前 short-side broker 语义已经不再只是‘能不能再开新 short’，而是开始约束‘已开 short 是否仍允许继续持有’
- 但 borrow pricing tiers、partial/unfunded closeout 处置与更复杂 house rules 仍未进入主链
- 下一步更值得补的是 borrow pricing tiers / 更复杂 house rules，而不是主项目 adapter

---

### 2026-04-06 - borrow pricing tiers

**完成内容**

- `RunSpec` 新增公共合同：
  - `ShortBorrowRateTier`
  - `short_borrow_rate_tiers`
- execution 新增 tiered borrow pricing：
  - `SHORT_SELL` 会按 symbol 当前已开 short quantity 做累计分层定价
  - 同一笔 short fill 可拆成多个 tier-priced lots
  - fill metadata 现显式输出 `borrow_rate_tier_allocations` 与 `short_borrow_daily_rate_effective`
- accounting 现按 short lot 固化的 `borrow_daily_rate` 逐 lot 计提 borrow fee，而不再假设所有 short lots 共用单一费率
- tier 定价现在与现有 locate / collateral / maintenance 语义接成闭环：
  - 已持有 short quantity 会影响后续新开仓位落在哪个 borrow tier
  - `BUY_TO_COVER` 释放数量后，后续新开 short 可重新使用更低 tier
- execution / accounting 单测新增覆盖：
  - 同一 execution bar 内，后序 short order 会承接前序 order 已占用的 borrow tier
  - accounting 直接消费 short fills 时，也能基于 `RunSpec.short_borrow_rate_tiers` 重建 tier-priced short lots
- baseline cases 从 21 个扩展到 22 个，新增覆盖：
  - short borrow pricing tiers

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_contracts.py -q
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_accounting_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“minimal short borrow/collateral + locate recall”推进到“按 lot 固化的 borrow pricing tiers”语义
- 当前 short-side broker 语义已经不再只有 borrow cap / locate cap，还开始显式区分不同 borrow inventory 区间对应的 fee schedule
- 但 partial/unfunded closeout 处置、richer house rules 与更细 queue/report 语义仍未进入主链
- 下一步更值得补的是 partial/unfunded closeout / 更复杂 house rules，而不是主项目 adapter


---

### 2026-04-07 - house maintenance buffer / forced-closeout residual rejection / metadata passthrough

**完成内容**

- `RunSpec` 新增公共合同 `house_maintenance_margin_buffer_ratio`，默认值为 `0.0`，用于表达 broker house rule 要求的 maintenance excess buffer
- `LongOnlyNextOpenExecutionPolicy` / `LongShortNextOpenExecutionPolicy` 现会把 house buffer 目标同时用于：
  - `BUY` / `SHORT_SELL` 前的 maintenance-margin gating
  - later-date maintenance margin call 的 forced closeout sizing
- forced locate recall / maintenance closeout sweep 现支持结构化 residual rejection：
  - `forced_closeout_untradable`
  - `forced_closeout_insufficient_liquidity`
  - `forced_closeout_insufficient_cash`
  - `forced_closeout_unresolved`
- system-generated fill / rejection metadata 现会显式保留：
  - `maintenance_margin_target_excess_before/after`
  - `house_maintenance_margin_buffer_ratio`
  - `closeout_target_quantity_before`
  - `closeout_remaining_quantity_after`
  - `closeout_status_after`
  - `forced_closeout_*` 相关上下文
- analytics 已不再丢弃这些执行元数据：
  - `trade_log` 逐笔保留 `metadata`
  - `diagnostics.rejections` 逐条保留 `metadata`
- baseline cases 从 22 个扩展到 24 个，新增覆盖：
  - `baseline_house_maintenance_buffer_caps_levered_buy`
  - `baseline_short_locate_recall_partial_closeout`
- 单测新增 / 更新：
  - `projects/engine_v2/tests/test_contracts.py`
  - `projects/engine_v2/tests/test_execution_policy.py`
  - `projects/engine_v2/tests/test_analytics_policy.py`
  - `projects/engine_v2/tests/baseline_cases.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_contracts.py -q
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_analytics_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“maintenance margin / locate recall 可触发 forced closeout”推进到“house rule target、closeout 进度与 residual failure reason 都可回放”的阶段
- 强平/回补失败原因现在不再只停留在执行器内部，trade-log / diagnostics 已能保留 closeout 过程证据
- 下一步更值得补的是 `forced_closeout_insufficient_cash` / `forced_closeout_unresolved` 的显式 case、更多 short-side house-buffer case，以及更细的 queue / orderbook 语义，而不是主项目 adapter

---

### 2026-04-07 - explicit residual closeout branches / short-side house buffer / side-specific orderbook pools

**完成内容**

- `LongShortNextOpenExecutionPolicy` 已补 short-side house maintenance buffer regression slice：`SHORT_SELL` 现有显式 case 冻结 house buffer 对 short leverage 上限的压缩效果
- `forced_closeout_insufficient_cash` 现已有显式 locate-recall case：当 high-price cover 超过 collateral + available cash + credit headroom 时，会稳定输出结构化 residual rejection
- `forced_closeout_unresolved` 现已有显式 locate-recall case：当 required closeout 小于最小 lot、系统无法执行任何最小成交单位时，会稳定保留 unresolved residual rejection
- execution 新增 side-specific orderbook liquidity pools：
  - `BUY` / `BUY_TO_COVER` 优先读取 `ask_volume`
  - `SELL` / `SHORT_SELL` 优先读取 `bid_volume`
  - 若 side-specific depth 列不存在，则回退到通用 `volume`
  - 同 symbol + 同 execution bar 的 opposite-side orders 在存在 bid/ask depth 时，不再误抢同一个 generic liquidity pool
- fill / rejection metadata 现新增 `liquidity_pool`，便于回放当前成交消耗的是 `ask_volume`、`bid_volume` 还是 fallback `volume`
- baseline cases 从 24 个扩展到 28 个，新增覆盖：
  - `baseline_house_maintenance_buffer_caps_short_sell`
  - `baseline_short_locate_recall_insufficient_cash`
  - `baseline_short_locate_recall_unresolved`
  - `baseline_side_specific_orderbook_pools`
- execution 单测新增 / 更新：
  - `projects/engine_v2/tests/test_execution_policy.py`
  - `projects/engine_v2/tests/baseline_cases.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“只有 shared bar liquidity queue”推进到“存在 bid/ask depth 时可切成 side-specific orderbook pools”的阶段
- closeout residual branches 已从“代码分支存在”推进到“有 explicit regression / baseline 覆盖”的阶段
- 下一步更值得补的是 maintenance-margin forced closeout 的 short-side `insufficient_cash` / `unresolved` 分支、price-level depth / order-type / tif 语义，以及更细的 queue / orderbook 语义，而不是主项目 adapter