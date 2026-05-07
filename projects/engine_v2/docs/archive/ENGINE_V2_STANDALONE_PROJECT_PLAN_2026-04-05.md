# Engine V2 独立项目实施计划

**文档状态**: historical draft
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
- 自 2026-04-07 起，V2 每一轮新主线修改都必须先落盘实施文档、按文档推进、随进度回写，并在完成后提交保存；流程规则单点见 `projects/engine_v2/docs/ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md`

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
101. 为 `Order` 公共合同补 `limit_price`，并冻结 `LIMIT` / `IOC` / `GTC` 的最小执行语义
102. execution 支持按 side 读取 `ask_price` / `bid_price` 作为价位引用，并把 `reference_price_source` 透出到 fill / rejection metadata
103. `LIMIT + GTC` 支持跨后续 execution bars 继续尝试，并把 `execution_attempt_index` / `execution_attempt_count` / `attempted_execution_dates` / `queue_sequence` 写入诊断元数据
104. 扩展单测与 baseline case 到 32 个，覆盖 bid/ask price reference、later-bar GTC cross，以及 short maintenance closeout 的 `forced_closeout_insufficient_cash` / `forced_closeout_unresolved`
105. execution 新增多档 orderbook depth（`ask_price_1..n` / `ask_volume_1..n`、`bid_price_1..n` / `bid_volume_1..n`）与 depth-aware VWAP 聚合 fill
106. 公共 TIF 语义扩展到 `FOK`，并冻结 FOK 在资金/流动性不足时的整单拒绝行为
107. `Order` 公共合同新增 `cancel_target_order_id` / `replace_target_order_id`，最小支持 pending `LIMIT + GTC` 的 cancel/replace 语义
108. maintenance / house-rule forced closeout 新增 depth-aware cash-gap / liquidity-gap 诊断，并把 baseline 扩展到 36 个
109. 公共合同新增 `OrderEvent`，把 cancel/replace acknowledgment 与 rejection 边界拆开
110. execution 为 resting `LIMIT + GTC` order 输出跨 bar priority / replace lineage / cancel ack 审计元数据
111. analytics 新增 `order_events` / `execution_replay` 视图，并把 lifecycle evidence 透传到 diagnostics
112. baseline case 从 36 个扩展到 39 个，覆盖 resting priority、cancel ack 与 replace lineage chain
113. 公共合同新增 `Order.modify_target_order_id`，最小支持 pending `LIMIT + GTC` 的 in-place modify 语义
114. execution 对 modify request 输出 `modify_acknowledged`，并在后续 attempt 上保留 target `order_id` / priority、仅修正 active quantity / limit
115. maintenance forced closeout 现按 `maintenance_burden` 排序候选，并在 fill / rejection / replay 中显式输出 `closeout_candidate_rank` / `closeout_candidate_count` / `closeout_maintenance_burden_before`
116. analytics / baseline 继续扩展：`execution_replay` 补 stage/control/priority/forced-closeout/modify 扁平字段，baseline cases 从 39 个扩展到 41 个，新增 `baseline_long_maintenance_prefers_largest_burden` 与 `baseline_gtc_modify_in_place`
117. control event / replay 排序继续硬化：ack event 显式补 `control_action_order_id` / `control_action_trade_date` / `control_action_sequence`，多 revision modify 不再在 replay 中按字符串 `record_id` 偶然排序
118. forced closeout 现额外显式区分 `closeout_trigger_kind` 与 `closeout_target_shortfall_before`，可以识别“raw maintenance 已满足但 house buffer 仍要求继续减仓”的场景
119. analytics 新增标准化 `broker_report`，并把 baseline cases 从 41 个扩展到 43 个，新增 `baseline_house_buffer_forced_closeout_long` 与 `baseline_gtc_multi_modify_then_cancel`
120. modify-replace crossover 现落地 same-day `modify -> replace` 语义：replace ack / terminal rejection 会冻结 modify 后的 active requested quantity，而不是回退到 root requested quantity
121. replacement lineage 上的 modify 现冻结为“只允许当前 active leaf 生效”；对已被 replace 覆盖的 stale ancestor 发出的 modify 会被忽略，不会自动追随 leaf
122. mixed long/short forced-closeout 现补跨资产 closeout chain regression，且 long-short accounting 改为保留 execution 的同日 fill 顺序，避免 forced `BUY_TO_COVER` / `SELL` 链在 ledger 重放时被 symbol 排序打乱
123. `broker_report` 继续补齐 `attempted_execution_dates` / `lineage_path` / `target_lineage_path` / `control_lineage_path` / `bar_liquidity_before` / `bar_liquidity_after` / `closeout_executable_quantity_before` / `closeout_liquidity_gap_before` / `closeout_cash_gap_before` / `depth_levels_consumed`，baseline cases 从 43 个扩展到 45 个，新增 `baseline_gtc_modify_then_replace_same_day` 与 `baseline_mixed_long_short_forced_closeout_chain`
124. replacement lineage 上的 `cancel / replace / modify` 现统一冻结为 active-leaf-only：stale ancestor 与 stale competing replacement target 的 control request 会被忽略，非选中的 stale competing replacement order 也不再误落成可执行订单
125. baseline cases 从 45 个扩展到 47 个，新增 `baseline_gtc_stale_competing_replace_ignored` 与 `baseline_gtc_replace_then_cancel_new_leaf_same_day`
126. execution 现显式输出 replacement lineage 的 priority provenance：replace 会把 active leaf priority 重置到 replacement submission，自后续 modify 只保留当前 leaf priority，不会回退到 root queue age
127. analytics `execution_replay` / `broker_report` 现平铺 `priority_origin_*`、`target_priority_*` 与 `control_priority_*` 字段，baseline cases 从 47 个扩展到 49 个，新增 `baseline_gtc_replacement_leaf_resets_queue_priority` 与 `baseline_gtc_modify_preserves_leaf_priority`

---

## 7. 当前未完成实现

当前仍未实现：

- 主项目接入 adapter
- 更完整的 broker 级资金语义（更完整的 locate/borrow recall、partial/unfunded closeout、更复杂的 house rules、corporate action）
- partial fill / queue 的更复杂 broker 语义（跨更多场景的 modify-replace residual policy、多 leaf lineage queue priority、更细成交回报与更真实订单簿）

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

---

### 2026-04-07 - limit orders / bid-ask price levels / GTC queue carry / short maintenance residual branches

**完成内容**

- `Order` 公共合同新增 `limit_price`：
  - `OrderType.LIMIT` 必须显式提供 `limit_price`
  - 当前 `TimeInForce.GTC` 仅对 `LIMIT` order 开放，避免把“永续市场单”误包装成已建模能力
- execution 现支持 side-aware 价位引用：
  - `BUY` / `BUY_TO_COVER` 优先读取 `ask_price`
  - `SELL` / `SHORT_SELL` 优先读取 `bid_price`
  - 若 side-specific 价位列缺失，则回退到 `open`
- `LIMIT` / `IOC` / `GTC` 现已有最小可回放语义：
  - `DAY` / `IOC` 只看首个 execution bar；limit 未触发时分别输出 `limit_not_reached` / `ioc_expired`
  - `LIMIT + GTC` 会跨后续 execution bars 继续尝试，直到价格触发并成交，或在 run-end 前输出 `gtc_expired`
  - 同一笔 GTC order 的 residual quantity 可跨多个 bars 继续撮合，不再被第一根 bar 的 liquidity cap 直接截断
- fill / rejection metadata 现新增：
  - `reference_price_source`
  - `order_type` / `time_in_force` / `limit_price`
  - `execution_attempt_index` / `execution_attempt_count` / `attempted_execution_dates`
  - `queue_sequence`
- forced maintenance closeout 语义继续硬化：
  - maintenance closeout target 现先按经济上需要的 closeout quantity 计算，再与最小 lot / liquidity / cash 约束组合
  - short-side maintenance margin call 现已有显式 `forced_closeout_insufficient_cash` / `forced_closeout_unresolved` regression + baseline 覆盖
- baseline cases 从 28 个扩展到 32 个，新增覆盖：
  - `baseline_bid_ask_price_reference`
  - `baseline_limit_gtc_cross_later_bar`
  - `baseline_short_maintenance_closeout_insufficient_cash`
  - `baseline_short_maintenance_closeout_unresolved`
- 单测新增 / 更新：
  - `projects/engine_v2/tests/test_contracts.py`
  - `projects/engine_v2/tests/test_execution_policy.py`
  - `projects/engine_v2/tests/baseline_cases.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_contracts.py -q
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“只有 shared liquidity + side pool”推进到“有最小 price-level / order-type / TIF / queue carry-over 语义”的阶段
- queue / orderbook 诊断现在不再只停留在单 bar：同一笔 GTC order 的尝试次数、尝试日期与 residual carry 已能回放
- short maintenance forced closeout 的 `insufficient_cash` / `unresolved` 已不再只是待补清单，而是有显式 case 冻结的已实现行为
- 下一步更值得补的是 price-level depth 的更细层级、cancel / modify / richer TIF 语义，以及更完整的 forced-closeout / house-rule 组合，而不是主项目 adapter


### 2026-04-07 - multi-level depth / FOK / cancel-replace / forced-closeout depth diagnostics

**完成内容**

- execution 现支持多档 depth：
  - `BUY` / `BUY_TO_COVER` 可读取 `ask_price_1..n` / `ask_volume_1..n`
  - `SELL` / `SHORT_SELL` 可读取 `bid_price_1..n` / `bid_volume_1..n`
  - 若不存在多档列，则继续兼容单档 `ask_price` / `bid_price` / `ask_volume` / `bid_volume` 或回退 `open` / `volume`
- 实际成交价不再只按单一 reference price 估算：
  - 同一笔 fill 会按 depth level 顺序吃量，并聚合成 VWAP 风格的 `Fill.price`
  - fill metadata 现补 `depth_levels_consumed` / `depth_level_count_consumed`
  - 同 execution bar 的后续订单会看到被前序订单吃掉后的剩余 depth，`reference_price_source` 会随 best level 移动
- TIF 继续扩展：
  - `TimeInForce.FOK` 已进入公共合同
  - 当 full size 无法在首个 execution bar 完整成交时，整单输出 `fok_expired`，不再留下 partial fill
- 最小 cancel/replace 语义已进入 V2 合同：
  - `Order.cancel_target_order_id` 支持 quantity=0 的 cancel request
  - `Order.replace_target_order_id` 支持新单替换旧的 pending `LIMIT + GTC` order
  - 被替换 / 撤销的旧单会输出 `order_replaced` / `order_cancelled`，不再错误落成 `gtc_expired`
- forced closeout 继续硬化：
  - locate recall 与 maintenance liquidation 现都能按 depth level 计算真实 cover / liquidation 成本
  - fill metadata 现补 `closeout_executable_quantity_before`、`closeout_liquidity_gap_before`、`closeout_cash_gap_before`
  - short-side house buffer + depth + covering cash gap 现已有显式 regression / baseline 覆盖
- baseline cases 从 32 个扩展到 36 个，新增覆盖：
  - `baseline_multilevel_depth_vwap`
  - `baseline_fok_rejects_insufficient_depth`
  - `baseline_gtc_replace_later_order`
  - `baseline_short_maintenance_depth_cash_gap`
- 单测新增 / 更新：
  - `projects/engine_v2/tests/test_contracts.py`
  - `projects/engine_v2/tests/test_execution_policy.py`
  - `projects/engine_v2/tests/baseline_cases.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_contracts.py -q
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 已从“只有 side pool + 最小 LIMIT/IOC/GTC”推进到“有多档 depth、FOK、pending cancel/replace 与 depth-aware forced-closeout diagnostics”的阶段
- 目前的 queue replay 已不再只回放数量，还能回放 price level 被谁吃掉、后手订单看到的 best level 如何变化
- maintenance / house-rule closeout 已不再只是静态数量约束，而是开始显式解释 `liquidity gap` / `cash gap` 与 residual 为什么残留
- 下一步更值得补的是跨 bar priority / cancel ack / modify audit trail、更复杂的 house-rule 组合与 replay payload，而不是主项目 adapter

### 2026-04-07 - priority / cancel-ack / lineage replay

**完成内容**

- 新增公共 `OrderEvent` 合同，并把 execution 输出从“fills + rejections”升级为“fills + order-events + rejections”
- `RunResult` 现显式携带 `events`，`DefaultAnalyticsPolicy` 新增：
  - `order_events`
  - `execution_replay`
- pending `LIMIT + GTC` control 语义继续硬化：
  - cancel request 现会产生 `cancel_acknowledged`
  - replace request 现会产生 `replace_acknowledged`
  - target order 仍保留 `order_cancelled` / `order_replaced`，不再把 ack 和 terminal reason 混成一个边界
- execution attempt metadata 现新增：
  - `priority_trade_date`
  - `priority_sequence`
  - `resting_bar_count_before_attempt`
  - `lineage_root_order_id`
  - `lineage_parent_order_id`
  - `lineage_path`
- 跨 bar queue priority 现有 explicit regression：
  - resting GTC 在 later execution bar 与新订单争抢同一 bar liquidity 时，会按原始 `trade_date + order_sequence + order_id` 保持优先级
- baseline cases 从 36 个扩展到 39 个，新增覆盖：
  - `baseline_gtc_resting_priority_wins`
  - `baseline_gtc_cancel_acknowledged`
  - `baseline_gtc_replace_lineage_chain`
- 单测新增 / 更新：
  - `projects/engine_v2/tests/test_contracts.py`
  - `projects/engine_v2/tests/test_execution_policy.py`
  - `projects/engine_v2/tests/test_analytics_policy.py`
  - `projects/engine_v2/tests/baseline_cases.py`
  - `projects/engine_v2/tests/test_v1_v2_baselines.py`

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

- V2 的“订单事实”边界已经从只看 fill/rejection，推进到显式保留 lifecycle event
- cancel ack / replace lineage / target terminal reason 现已拆成三类不同事实，不再挤在 rejection 这一个盒子里
- queue 语义也不再只剩 `queue_sequence` 这个单点字段，而是开始显式记录 resting priority 与 lineage
- 下一步更值得补的是更复杂的 maintenance / house-rule / forced-closeout 组合、modify 语义，以及更细的成交回报，而不是主项目 adapter

### 2026-04-07 - true modify / maintenance-burden closeout / richer replay payload

**完成内容**

- 公共 `Order` 合同新增 `modify_target_order_id`，并冻结最小 modify 形状：
  - 仅允许 pending `LIMIT + GTC`
  - modify request 本身是 control-only order，不再伪装成 replacement lineage
- execution 现支持真正的 in-place modify：
  - target order 后续 fill 仍保留原 `order_id`
  - target order 保留原始 `priority_trade_date` / `priority_sequence`
  - active requested quantity / limit price 会按最新 modify revision 生效
  - control request 会输出显式 `modify_acknowledged`
- maintenance / house-rule forced closeout 继续硬化：
  - long-only / long-short closeout 候选现按 `maintenance_burden` 排序，而不是按 symbol 顺序
  - fill / rejection / replay 已补 `closeout_candidate_rank` / `closeout_candidate_count` / `closeout_maintenance_burden_before`
  - forced closeout fill payload 的 `requested_quantity` / `unfilled_quantity` 已按最小 lot 语义对齐，不再出现负 residual
- analytics `execution_replay` 现补扁平字段：
  - `stage`
  - `lineage_root_order_id`
  - `priority_trade_date`
  - `priority_sequence`
  - `queue_sequence`
  - `execution_attempt_index`
  - `execution_attempt_count`
  - `control_action_kind`
  - `active_modify_action_order_id`
  - `modify_revision_index`
  - `modify_revision_count`
  - `system_generated`
  - `forced_closeout`
  - `closeout_reason`
  - `closeout_candidate_rank`
  - `closeout_candidate_count`
- baseline cases 从 39 个扩展到 41 个，新增覆盖：
  - `baseline_long_maintenance_prefers_largest_burden`
  - `baseline_gtc_modify_in_place`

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

- V2 已从“有 control lineage”推进到“有真正 modify 事实”的阶段；replace 与 modify 不再混成同一个语义
- forced closeout 也不再只是“找到一个能卖的 symbol”，而是开始显式冻结“为什么先动这一腿持仓”的优先级规则
- replay payload 已足够支撑 lifecycle / queue / closeout 的统一回放，而不是再让 reporter 拼装隐式上下文
- 下一步更值得补的是 multi-revision modify、更多 forced-closeout / house-rule 组合，以及更真实的 broker report 细节，而不是主项目 adapter

### 2026-04-07 - multi-revision modify / house-buffer trigger / broker report

**完成内容**

- multi-revision modify 继续硬化：
  - pending GTC target 现已补 explicit regression，覆盖 `modify -> modify -> cancel`
  - control lifecycle event / terminal rejection 现都会保留 `control_action_sequence`
  - target order 的 `target_requested_quantity` / `remaining_target_quantity` 现按最新 active modify total 口径输出，不再错误退化成“最后一次 attempt residual”
- forced-closeout / house-rule 组合继续硬化：
  - long-only / long-short forced closeout 现额外输出 `closeout_trigger_kind`
  - 当 raw maintenance 仍满足，但 broker house buffer target excess 不满足时，会显式标记 `house_maintenance_buffer`
  - 同时补 `closeout_target_shortfall_before`，把“离 target excess 还差多少”冻结到 fill / rejection / replay / broker report
- analytics 继续扩展：
  - 新增 `broker_report` 视图，统一平铺 fill / order_event / rejection
  - `broker_report` 会显式输出 `status`、`requested_quantity`、`filled_quantity`、`remaining_quantity`
  - 同时补 `order_type` / `time_in_force` / `reference_price_source` / `control_action_sequence` / `closeout_trigger_kind`
- baseline cases 从 43 个扩展到 45 个，新增覆盖：
  - `baseline_gtc_modify_then_replace_same_day`
  - `baseline_mixed_long_short_forced_closeout_chain`
- 单测新增 / 更新：
  - `projects/engine_v2/tests/test_execution_policy.py`
  - `projects/engine_v2/tests/test_analytics_policy.py`
  - `projects/engine_v2/tests/baseline_cases.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_analytics_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- modify 已不再只是“单次改数量”，而是开始支持 same-day modify-replace crossover 与 active-leaf-only replacement-lineage 语义
- forced closeout 已不再只说明“发生了强平”，还开始覆盖 mixed long/short cross-asset closeout chain 与 ledger 级同日顺序保真
- diagnostics 已从 trade-log / replay 继续推进到更接近 broker blotter 的标准化 report 视图，并开始平铺 lineage/liquidity/closeout gap 细节
- 下一步更值得补的是更复杂的 residual / queue priority / orderbook 回报细节，而不是主项目 adapter

### 2026-04-07 - active-leaf-only control semantics / stale lineage target ignore

**完成内容**

- replacement lineage 上的 control 语义现已统一：
  - `cancel`
  - `replace`
  - `modify`
  都只能命中**当前 active leaf**
- execution 内部新增统一的 interaction selection，按提交顺序收敛：
  - 哪些 order 真正进入 executable set
  - 哪些 cancel/replace 会成为 terminal control
  - 哪些 modify revision 会成为有效 in-place 修订
- stale 目标现统一按 ignore 处理：
  - 对已被 earlier replace 覆盖的 stale ancestor 发出的 cancel / modify / replace，不再错误生效
  - 对同一 target 的 stale competing replacement order，不再作为普通新单继续进入撮合
  - 对从未成为 active leaf 的 stale competing node 发出的后续 control，也不会生成错误 ack
- same-day control chain 继续保持可用：
  - `replace(root) -> cancel(new leaf)` 现有显式 regression，冻结为合法链路
- baseline cases 从 45 个扩展到 47 个，新增覆盖：
  - `baseline_gtc_stale_competing_replace_ignored`
  - `baseline_gtc_replace_then_cancel_new_leaf_same_day`
- 单测新增 / 更新：
  - `projects/engine_v2/src/engine_v2/execution/simulator.py`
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

- V2 的 replacement lineage 已不再是“modify 是 active-leaf-only，但 cancel/replace 还存在 stale 命中漏洞”的不一致状态
- execution queue 现在会先决定“谁是本轮真正 active 的叶子”，再决定谁可以被控制、谁可以继续进入执行，边界已经明显更硬
- 这轮补完后，下一步更值得继续推进的是 multi-leaf residual priority、更细的 orderbook / broker report 细节，以及更复杂的 forced-closeout 组合

### 2026-04-08 - priority provenance / multi-leaf queue priority

**完成内容**

- replacement lineage 的 queue priority provenance 现已显式冻结：
  - replacement leaf 会以自身 submission 重新开始 priority
  - modify 只保留当前 active leaf priority，不会把 queue age 回退到 root
- execution metadata 现新增：
  - `priority_origin_order_id`
  - `priority_origin_kind`
  - `target_priority_*`
  - `control_priority_*`
- analytics 现把上述字段继续平铺到：
  - `execution_replay`
  - `broker_report`
- regression / baseline 已补 multi-leaf queue priority slice：
  - older resting GTC 会优先于后来的 replacement leaf 消耗 shared bar liquidity
  - modified replacement leaf 继续保留 leaf priority，而不是借 root priority 反超
- baseline cases 从 47 个扩展到 49 个，新增覆盖：
  - `baseline_gtc_replacement_leaf_resets_queue_priority`
  - `baseline_gtc_modify_preserves_leaf_priority`
- 单测新增 / 更新：
  - `projects/engine_v2/src/engine_v2/execution/simulator.py`
  - `projects/engine_v2/src/engine_v2/analytics/replay.py`
  - `projects/engine_v2/src/engine_v2/analytics/broker_report.py`
  - `projects/engine_v2/tests/test_execution_policy.py`
  - `projects/engine_v2/tests/test_analytics_policy.py`
  - `projects/engine_v2/tests/baseline_cases.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_analytics_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- V2 现在不只是在行为上“看起来有 queue priority”，而是已经能明确回答“这个优先级来自哪次提交、为什么是这条 leaf”
- replace / modify 在 queue provenance 上的边界已经从隐含行为推进到显式 contract，可直接被 replay / broker report 消费
- 这轮补完后，下一步更值得继续推进的是 multi-leaf residual quantity policy、更细的 orderbook payload，以及更复杂的 forced-closeout / house-rule 组合

### 2026-04-08 - 评审补充：下一步推进顺序修正

**补充结论**

- 上面的“下一步候选”仍然成立，但实际推进顺序需要再插入一层 correctness gate
- 推荐顺序不再是“直接 residual -> payload -> forced-closeout”，而是：
  1. `P0 control-order correctness hardening`
  2. `multi-leaf residual quantity policy`
  3. CLI-only `v2_shadow` 最小接入
  4. diff-driven `broker_report / orderbook payload`
  5. 更复杂的 `forced-closeout / house-rule` 组合继续延后

**原因**

- 当前 control-order contract 仍应优先硬化，避免 invalid target / mismatched target / stale modify ack 这类 correctness 噪声混入 residual 与 shadow diff
- `multi-leaf residual quantity policy` 仍是最自然的下一条功能主线，因为它直接承接本轮刚冻结的 priority provenance
- “主项目最小化接入”只允许定义成 CLI `v2_shadow`，不应提前滑向 `app/ / web/ / ai/` 主链接入
- `broker_report / orderbook payload` 应由 residual / shadow diff 反推，而不是先独立膨胀
- `forced-closeout / house-rule` 组合继续保留到更靠后的真实需求阶段

**文档单点**

- 后续推进顺序与 gate 定义，统一见 `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`

### 2026-04-08 - Phase 0 control-order correctness hardening

**完成内容**

- `cancel / replace / modify` 的 control selection 现已显式区分：
  - valid control action
  - stale-lineage target ignore
  - invalid / incompatible target rejection
- truly invalid target 不再 silent no-op：
  - missing target -> `invalid_control_target`
  - future / inactive-invalid / unsupported pending-control target -> `invalid_control_target`
  - `symbol` / `side` mismatch -> `incompatible_control_target`
- invalid replace request 不再误伤 target，也不会再进入 executable attempts
- stale ancestor / stale competing replacement target 继续保持 intentional ignore，不回退 active-leaf-only contract
- long-only / long-short simulator 已对齐到同一 control-order contract
- baseline cases 从 49 个扩展到 51 个，新增：
  - `baseline_gtc_invalid_modify_target_rejected`
  - `baseline_gtc_incompatible_replace_target_rejected`
- targeted regression 新增 / 更新：
  - `projects/engine_v2/tests/test_execution_policy.py`
  - `projects/engine_v2/tests/baseline_cases.py`
  - `projects/engine_v2/src/engine_v2/execution/simulator.py`
  - `projects/engine_v2/src/engine_v2/execution/long_short_simulator.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- control-order correctness gate 已完成，原先会污染后续 residual / shadow diff 的 invalid-target 噪声已先收口
- 当前已完成的 V2 主线顺序变为：active-leaf-only control semantics -> priority provenance -> Phase 0 correctness hardening
- 下一条可进入的新主线，现明确收敛为 `Phase 1 - multi-leaf residual quantity policy`

### 2026-04-08 - Phase 1 multi-leaf residual quantity policy

**完成内容**

- replacement lineage 的 quantity contract 现已统一：
  - `replace.quantity` 按 lineage-total desired quantity 解释
  - `modify.quantity` 继续按 lineage-total desired quantity 解释
- active leaf 的 executable residual 现会扣除 target `lineage_path` 上 ancestor + leaf 已成交数量，不再把 replacement leaf 当成全新的 open residual
- cancel / replace terminal fact 现按 action 时点 lineage residual 输出：
  - `remaining_target_quantity`
  - `remaining_order_quantity`
  - `replacement_remaining_quantity`
  都不再退化成 leaf-local residual
- execution metadata / replay / `broker_report` 现补最小 residual explanation 字段：
  - `lineage_requested_quantity`
  - `lineage_filled_quantity_before/after`
  - `lineage_remaining_quantity_before/after`
  - `lineage_filled_quantity_total`
  - `lineage_remaining_quantity`
- long-only / long-short simulator 已对齐到同一 residual contract
- baseline cases 从 51 个扩展到 53 个，新增：
  - `baseline_gtc_replace_residual_uses_lineage_total`
  - `baseline_gtc_replace_modify_residual_uses_lineage_total`
- targeted regression 新增 / 更新：
  - `projects/engine_v2/src/engine_v2/execution/simulator.py`
  - `projects/engine_v2/src/engine_v2/execution/long_short_simulator.py`
  - `projects/engine_v2/src/engine_v2/analytics/replay.py`
  - `projects/engine_v2/src/engine_v2/analytics/broker_report.py`
  - `projects/engine_v2/tests/test_execution_policy.py`
  - `projects/engine_v2/tests/test_analytics_policy.py`
  - `projects/engine_v2/tests/baseline_cases.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_execution_policy.py -q
python -m pytest projects/engine_v2/tests/test_analytics_policy.py -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

**当前判断**

- replacement lineage 现已不再分裂成“modify 按 total desired quantity、replace 按 leaf-local residual”的不一致状态
- residual 归属边界已经从隐式 fill 结果推进到显式 contract，可直接被 control terminal fact、replay 与 `broker_report` 消费
- 当前已完成的 V2 主线顺序变为：active-leaf-only control semantics -> priority provenance -> Phase 0 correctness hardening -> Phase 1 residual quantity policy
- 下一条可进入的新主线，现明确收敛为 `Phase 2 - CLI-only v2_shadow`

### 2026-04-08 - Phase 2 CLI-only `v2_shadow`

**完成内容**

- 新增 repo-local CLI adapter：`projects/engine_v2/src/engine_v2/adapters/cli.py`
- selector 固定为：
  - `v1`
  - `v2_shadow`
  - `v2`
- fixed shadow case registry 先冻结为 2 个 legacy next-open parity slices：
  - `legacy_next_open_hold`
  - `legacy_next_open_round_trip`
- shadow run 现会稳定落盘最小 artifact：
  - `case_manifest.json`
  - `v1_result.json`
  - `v2_result.json`
  - `shadow_diff.json`
- diff 分类固定为：
  - `expected_parity`
  - `intentional_divergence`
  - `bug`
  - `not_yet_supported`
- 当前 fixed V1 bridge 还没有 broker lifecycle / ledger 事实时，shadow diff 会显式标记 `not_yet_supported`，不再静默缺失
- packaging 现补 console entrypoint：
  - `engine-v2-shadow = "engine_v2.adapters.cli:main"`
- regression 新增：
  - `projects/engine_v2/tests/test_cli_shadow.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests/test_runner_pipeline.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case legacy_next_open_hold --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_smoke
```

**当前判断**

- V2 现在已经具备 repo-local 的最小 shadow 消费入口，但边界仍严格限定在 `projects/engine_v2/` 内，不触碰主项目默认入口
- Phase 2 的价值不是“开始接主链”，而是先把固定切片上的 V1 正式结果与 V2 shadow diff 机制冻结下来
- 下一条更值得推进的主线，现收敛为 `Phase 3 - diff-driven broker_report / replay / orderbook payload`

### 2026-04-08 - Phase 3 diff-driven `broker_report / replay / orderbook payload`

**完成内容**

- 新增共享 payload projection：`projects/engine_v2/src/engine_v2/analytics/payload_projection.py`
- `execution_replay` 现补齐最小 shadow-diff 解释字段，包括：
  - `order_type` / `time_in_force`
  - `attempted_execution_dates`
  - `lineage_path` / `target_lineage_path` / `control_lineage_path`
  - `remaining_order_quantity` / `remaining_target_quantity`
  - `bar_liquidity_before` / `bar_liquidity_after`
  - `depth_levels_consumed` / `depth_level_count_consumed`
  - `closeout_executable_quantity_before` / `closeout_liquidity_gap_before` / `closeout_cash_gap_before`
- `broker_report` / `execution_replay` 对共享解释字段现已通过同一 projection 收口，减少后续 drift
- `v2_shadow` 输出的 `v2_result.json` 现额外稳定落盘：
  - `execution_replay`
  - `broker_report`
- regression 新增 / 更新：
  - `projects/engine_v2/tests/test_analytics_policy.py`
  - `projects/engine_v2/tests/test_cli_shadow.py`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_analytics_policy.py -q
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case legacy_next_open_round_trip --engine v2_shadow --output-dir projects/engine_v2/.tmp_phase3_shadow
```

**当前判断**

- Phase 3 的收益点已经实现：shadow diff 一旦暴露 queue / residual / orderbook / closeout 问题，不再需要回到 raw metadata 手工拼解释链
- 这轮并没有把 V2 滑向“analytics 做厚工程”，而是只补了 CLI shadow 真正需要的最小 payload
- 下一条主线仍然不是立即进入更复杂的 `forced-closeout / house-rule` 组合；这条线继续 deferred，直到 shadow diff 给出明确触发证据

### 2026-04-08 - shadow case expansion / intentional-divergence evidence

**完成内容**

- fixed shadow registry 现从 2 个 case 扩展到 4 个 case
- 新增 2 个 repo-local intentional-divergence cases：
  - `legacy_next_open_depth_vwap_hold_divergence`
  - `legacy_next_open_bid_ask_round_trip_divergence`
- 新 case 继续保持在 legacy next-open long-only frame 内，不扩大到 forced-closeout / short / broker lifecycle 适配
- `shadow_diff.json` 对上述 case 已稳定把 `summary` / `curve` 归类为 `intentional_divergence`
- `unexpected_diff_count` 继续保持为 `0`
- CLI regression 现同时覆盖：
  - expected parity
  - intentional divergence

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case legacy_next_open_bid_ask_round_trip_divergence --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_expand_smoke
```

**当前判断**

- 这轮已经把“只有 parity case，没有 intentional-divergence 证据”的缺口补上
- 继续推进时，不需要为了“有新主线”而强行重开 `forced-closeout / house-rule`；应优先等待当前 shadow case 与 future diff 给出更具体证据

### 2026-04-08 - shadow reason/evidence contracts

**完成内容**

- fixed intentional-divergence shadow case 现新增显式 expectation 合同：
  - `reason_code`
  - `summary`
  - `evidence_checks`
- `shadow_diff.json` 现新增 `intentional_divergence_explanation` block
- explanation check 现支持最小 path-based evidence 形状：
  - `equals`
  - `at_least`
- 如果 intentional-divergence case 的关键 evidence 丢失，check 会按 `bug` 计类，并进入 `unexpected_diff_count`
- CLI regression 现覆盖：
  - intentional-divergence explanation 正常通过
  - evidence 被篡改时会转成 unexpected diff

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case legacy_next_open_depth_vwap_hold_divergence --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_reason
```

**当前判断**

- 这轮已经把 intentional divergence 从“靠人读 artifact 才能确认”推进到“artifact 自带 machine-checkable 理由与证据”
- supporting shadow 线当前已经具备 parity、known divergence、diff-driven payload 和 reason/evidence 四层最小合同
- 下一步仍不需要强行重开 `Phase 4`；更合理的是继续等待真正由 shadow diff 暴露出的新证据

### 2026-04-08 - shadow bridge gaps / case coverage extension

**完成内容**

- `shadow_diff.json` 的 unsupported section 现新增显式 bridge gap 合同：
  - `reason_code`
  - `bridge_gap.missing_from`
  - `bridge_gap.v1_current_payload`
  - `bridge_gap.required_v1_payload`
  - `bridge_gap.available_v2_paths`
  - `bridge_gap.next_enablement`
- fixed shadow registry 现从 4 个 case 扩到 6 个 case，新增：
  - `legacy_next_open_neutral_orderbook_round_trip_parity`
  - `legacy_next_open_ask_spread_cash_limit_hold_divergence`
- CLI regression 现同时覆盖：
  - unsupported bridge gap 合同
  - neutral orderbook parity
  - ask-spread cash-limit divergence

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case legacy_next_open_ask_spread_cash_limit_hold_divergence --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_bridge_gap
```

**当前判断**

- 这轮已经把 `not_yet_supported` 从“知道缺”推进到“明确知道缺口在哪、V2 证据在哪、下一步怎么补”
- fixed shadow coverage 也不再只围绕 4 个基础 case，而是开始同时覆盖 neutral orderbook parity 与 cash-limit divergence
- 当前仍不需要重开 `Phase 4`；shadow supporting line 继续优先把解释和 coverage 做扎实

### 2026-04-08 - shadow coverage manifest / suite summary

**完成内容**

- `ShadowCase` 现新增最小 coverage contract：
  - `legacy_surface`
  - `portfolio_shape`
  - `trade_pattern`
  - `orderbook_shape`
  - `cash_shape`
- 每个 `case_manifest.json` 现都会稳定落 `coverage` block，不再只记录标题 / 描述 / 输入摘要
- CLI 现新增 root-level `shadow_suite_manifest.json`，用于汇总：
  - `selected_case_ids`
  - `comparison_type_counts`
  - `unexpected_diff_total`
  - `coverage_counts`
  - `unsupported_section_counts`
  - per-case artifact 路径与 coverage
- `main()` 现无论跑单 case 还是 `--case all`，都会同步写 suite manifest
- CLI regression 现同时覆盖：
  - case coverage contract
  - suite manifest 聚合合同
  - `v1` / `v2` selector 下 suite manifest 的 artifact path 合同

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_suite_manifest
```

**当前判断**

- fixed shadow coverage 现已不再只存在于 README 叙述里，而是有 machine-readable case/suite contract
- supporting shadow 线当前已经具备：
  - parity / intentional-divergence 分类
  - reason/evidence 合同
  - unsupported bridge-gap 合同
  - coverage / suite summary 合同
- 当前仍不需要重开 `Phase 4`；更合理的是继续等待真正由 shadow diff 暴露出的新语义证据

### 2026-04-08 - shadow suite status / reason summary

**完成内容**

- `shadow_suite_manifest.json` 的 per-case row 现新增：
  - `case_status`
  - `comparison_status`
  - `intentional_divergence_status`
  - `unsupported_reason_codes`
  - `unexpected_bug_checks`
- suite summary 现新增：
  - `case_status_counts`
  - `comparison_status_counts`
  - `intentional_divergence_status_counts`
  - `intentional_divergence_reason_counts`
  - `bridge_gap_reason_counts`
- selector 跑 `v1` / `v2` / `v2_shadow` 时，suite manifest 现都会稳定落对应 status：
  - `v1_formal_only`
  - `v2_only`
  - `expected_parity_verified`
  - `intentional_divergence_verified`
  - `unexpected_diff_detected`
- regression 现同时覆盖：
  - verified suite status/reason summary
  - intentional-divergence evidence fail 时的 unexpected bug summary
  - `v1` / `v2` selector 下 suite status 合同

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_suite_status
```

**当前判断**

- suite manifest 现已不再只是 coverage 汇总，还能直接回答“这些 case 当前是 verified 还是出现 unexpected diff”
- intentional-divergence reason coverage 与 bridge-gap reason coverage 现也已成为 machine-readable summary，而不必再手工翻每个 `shadow_diff.json`
- 当前仍不需要重开 `Phase 4`；supporting shadow 线继续优先把 suite 诊断边界做扎实

### 2026-04-08 - shadow V1 structured bridge

**完成内容**

- fixed shadow 的 repo-local V1 bridge 现不再只暴露 `metrics/trades/curve`
- `_run_v1_case()` 现会额外派生并落盘最小结构化：
  - `orders`
  - `fills`
  - `rejections`
  - `ledger`
- `fills` 现基于 V1 `trades` 派生：
  - buy quantity = buy 前一条 `curve.equity / buy_price`
  - sell quantity = 当前 open quantity
  - `卖出原因 = final_exit` 会被忽略，不伪装成与 V2 等价的 broker fill
- `orders` 现由 bridged fills 派生最小 `side/quantity/order_type/tif` 合同
- `ledger` 现由 V1 `curve` 派生最小 `trade_date/equity/cash/market_value_long/position` 快照
- `shadow_diff.json` 的 `orders/fills/rejections/ledger` 现不再整段标成 `not_yet_supported`，而是改为对最小结构化字段做逐项比较
- suite manifest 聚合结果现回落到：
  - `unsupported_section_counts = {}`
  - `bridge_gap_reason_counts = {}`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_v1_bridge
```

**当前判断**

- fixed shadow 现已不再停留在 summary/curve-only 对照，而是具备最小 broker-fact 级别比较能力
- 这轮没有扩大 V1 主项目边界，只是在 `projects/engine_v2/` 内把 fixed case 的最关键 replace-gate 缺口补齐
- 当前仍不需要重开 `Phase 4`；更合理的是继续等待真实 shadow diff 暴露的新语义证据

### 2026-04-08 - shadow rejection / liquidity case expansion

**完成内容**

- fixed shadow registry 现从 6 个 case 扩到 8 个 case，新增：
  - `legacy_next_open_volume_cap_hold_divergence`
  - `legacy_next_open_zero_volume_hold_divergence`
- 新增 `open_only_volume_cap` case 会冻结：
  - V2 `partial_fill_volume_cap`
  - V2 buy fill 来自 `liquidity_pool = volume`
  - V2 fill quantity 固定为 `5.0`
- 新增 zero-volume case 会冻结：
  - V2 `no_volume` rejection
  - V2 `fill_count = 0`
  - V2 `rejection_count = 1`
- 这 2 个 case 都继续保持：
  - repo-local CLI shadow
  - single-symbol
  - legacy next-open long-only
  - `Phase 4` deferred
- suite manifest 聚合结果现已更新为：
  - `case_count = 8`
  - `comparison_type_counts.expected_parity = 3`
  - `comparison_type_counts.intentional_divergence = 5`
  - `intentional_divergence_reason_counts` 新增：
    - `open_only_volume_cap`
    - `zero_volume_rejection`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_rejection_liquidity
```

**当前判断**

- fixed shadow 当前已不再只覆盖 orderbook spread/depth divergence，也开始固定覆盖最基础的 open-only rejection / liquidity divergence
- 这轮新增的是“replace gate 需要的高信号证据”，不是更大 scope 的 shadow harness 重构
- 当前仍不需要重开 `Phase 4`；更合理的是继续沿 fixed shadow supporting line 小步补证据

### 2026-04-08 - shadow sell-side liquidity / rejection case expansion

**完成内容**

- fixed shadow registry 现从 8 个 case 扩到 10 个 case，新增：
  - `legacy_next_open_sell_volume_cap_round_trip_divergence`
  - `legacy_next_open_sell_zero_volume_round_trip_divergence`
- 新增 sell-side volume-cap case 会冻结：
  - sell leg `partial_fill_volume_cap`
  - V2 第二笔 fill 为 `sell`
  - V2 sell fill quantity 固定为 `5.0`
  - V2 sell fill 来自 `liquidity_pool = volume`
- 新增 sell-side zero-volume case 会冻结：
  - sell leg `no_volume`
  - V2 `fill_count = 1`
  - V2 `rejection_count = 1`
  - sell leg不产生 fill，持仓继续留在账本里
- 这 2 个 case 继续保持：
  - repo-local CLI shadow
  - single-symbol
  - legacy next-open long-only
  - `Phase 4` deferred
- suite manifest 聚合结果现已更新为：
  - `case_count = 10`
  - `comparison_type_counts.expected_parity = 3`
  - `comparison_type_counts.intentional_divergence = 7`
  - `intentional_divergence_reason_counts` 新增：
    - `sell_open_only_volume_cap`
    - `sell_zero_volume_rejection`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_sell_liquidity
```

**当前判断**

- fixed shadow 现已不再只在 buy side 冻结 open-only rejection / liquidity divergence，sell side 也有了最小固定证据
- 这轮新增的是 sell-side replace-gate 高信号切片，不是更大 scope 的 execution 状态空间扩张
- 当前仍不需要重开 `Phase 4`；继续沿 fixed shadow supporting line 小步补证据仍是收益最高的路线

### 2026-04-08 - shadow sell-side bid-depth VWAP / replace-gate assessment

**完成内容**

- fixed shadow registry 现从 10 个 case 扩到 11 个 case，新增：
  - `legacy_next_open_sell_bid_depth_round_trip_divergence`
- 新增 sell-side bid-depth case 会冻结：
  - V2 第二笔 fill 为 `sell`
  - sell leg `liquidity_pool = bid_depth`
  - sell leg `reference_price_source = bid_price_1`
  - sell leg `depth_level_count_consumed >= 2`
  - sell leg VWAP fill price 固定为 `1.88`
- 本轮同时新增 replace-gate 阶段判断文档：
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- assessment 文档现单点总结：
  - 当前 fixed shadow 已覆盖的 parity / intentional-divergence 边界
  - 当前仍未覆盖的 replace blind spots
  - 为什么当前仍不能替换 V1
  - 为什么 `Phase 4` 继续 deferred
- suite manifest 聚合结果现已更新为：
  - `case_count = 11`
  - `comparison_type_counts.expected_parity = 3`
  - `comparison_type_counts.intentional_divergence = 8`
  - `intentional_divergence_reason_counts` 新增：
    - `sell_bid_depth_vwap`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_sell_bid_depth
```

**当前判断**

- fixed shadow 现已不再只在 buy side 冻结 depth-driven orderbook divergence，sell side 也有了多档 bid-depth 的最小固定证据
- replace-gate 的阶段判断现已有独立文档，不再分散在 README 与实施记录里
- 当前仍不需要重开 `Phase 4`；继续沿 fixed shadow supporting line 小步补高信号证据仍然是最优顺序

### 2026-04-08 - shadow minimal multi-symbol same-day proceeds parity

**完成内容**

- fixed shadow registry 现从 11 个 case 扩到 12 个 case，新增：
  - `legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity`
- `ShadowCase.frame` 现不再被 CLI adapter 强制压成单 symbol：
  - `RunSpec.universe` 现从 combined frame 派生
  - `PricePanel.frames` 现按 `stock_code` 拆分
  - trading calendar 现按 combined frame 共享派生
- repo-local V1 runner 对 multi-symbol fixed case 现不再复用 single-stock `backtest_results()`，而是切到最小 `run_broker_portfolio()` bridge
- 新 case 会冻结：
  - V1 / V2 `summary.end_equity` parity
  - V1 / V2 `curve` equity parity
  - V1 / V2 最小 `orders` / `fills` / `ledger` parity
  - V2 `BBB` buy fill 上的 `pending_proceeds_before > 0`
- suite manifest 聚合结果现已更新为：
  - `case_count = 12`
  - `comparison_type_counts.expected_parity = 4`
  - `comparison_type_counts.intentional_divergence = 8`
  - `coverage_counts.portfolio_shape.multi_symbol_topn_rotation = 1`
  - `coverage_counts.cash_shape.same_day_proceeds_reuse = 1`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_multi_symbol
```

**当前判断**

- fixed shadow 现已不再是绝对意义上的 single-symbol；replace-gate assessment 里最明确的一个 portfolio blind spot 已开始被固定切片收口
- 这轮新增的是最小 multi-symbol same-day proceeds parity evidence，不是通用 multi-symbol shadow framework
- 当前仍不需要重开 `Phase 4`；supporting shadow line 继续优先补高信号 blind spot 仍然是更优顺序

### 2026-04-09 - shadow portfolio blind spots follow-up

**完成内容**

- fixed shadow registry 现从 12 个 case 扩到 14 个 case，新增：
  - `legacy_next_open_multi_order_cash_chain_partial_fill_parity`
  - `legacy_next_open_multi_symbol_rank_competition_round_trip_parity`
- `ShadowCase` 现支持最小 fixed-order contract：
  - repo-local fixed-order V1 bridge 只服务 fixed shadow supporting helper
  - V2 request 对 fixed-order case 改走 `_EmptyLegacyStrategy + _FixedOrdersPortfolioPolicy`
- cash-chain partial-fill case 现冻结：
  - `portfolio_shape = multi_order_same_day_cash_chain`
  - `cash_shape = same_day_cash_chain_partial_fill`
  - V1 / V2 fills 都表现为 `8 -> 2`
  - V1 / V2 rejections 都显式输出 `partial_fill_cash_limit`
- rank-competition case 现冻结：
  - `portfolio_shape = multi_symbol_rank_competition`
  - 同一 signal date 的 2 个 buy candidates 竞争 `top_n = 1`
  - V1 / V2 都只对高分 `AAA.SZ` 产生 buy/sell fills
  - 低分 `BBB.SZ` 不产生 fill
- suite manifest 聚合结果现已更新为：
  - `case_count = 14`
  - `comparison_type_counts.expected_parity = 6`
  - `comparison_type_counts.intentional_divergence = 8`
  - `coverage_counts.portfolio_shape.multi_order_same_day_cash_chain = 1`
  - `coverage_counts.portfolio_shape.multi_symbol_rank_competition = 1`
  - `coverage_counts.cash_shape.same_day_cash_chain_partial_fill = 1`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_blindspots
```

**当前判断**

- fixed shadow 现已不再只靠 1 个 portfolio parity slice 代表全部 portfolio blind spot，而是最少补到了 same-day proceeds、same-day cash-chain partial fill、rank competition 三类最小 portfolio evidence
- 这轮新增的是 repo-local supporting evidence，不是通用 portfolio shadow framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；更高收益的顺序仍是继续等待 shadow diff 暴露新的 blind spot，再按文档小步补证据

### 2026-04-09 - shadow control-order blind spots follow-up

**完成内容**

- fixed shadow registry 现从 16 个 case 扩到 18 个 case，新增：
  - `legacy_next_open_gtc_resting_priority_queue_parity`
  - `legacy_next_open_gtc_replace_priority_reset_parity`
- `case_manifest.json` 的 `input_summary` 现补最小 control-order 维度：
  - `gtc_order_count`
  - `control_request_count`
  - `replace_request_count`
- repo-local V1 fixed-order bridge 现补最小 pending GTC + replace helper：
  - pending GTC limit 订单会跨日保留并逐日尝试 next-open 执行
  - older resting order 会先消耗 shared bar liquidity
  - replace request 会终止旧 active leaf，并让新 leaf 以 fresh queue age 重新进入竞争
  - run-end 会对未成交 residual 输出最小 `gtc_expired` rejection fact
- resting-priority case 现冻结：
  - `portfolio_shape = single_symbol_gtc_queue_priority`
  - `trade_pattern = gtc_resting_queue`
  - V1 / V2 fills 都表现为 `4 -> 1`
  - V1 / V2 rejections 都显式输出 `partial_fill_volume_cap`
- replace-priority-reset case 现冻结：
  - `portfolio_shape = single_symbol_gtc_replace_priority_reset`
  - `trade_pattern = gtc_replace_priority_reset`
  - V1 / V2 fills 都表现为 `4 -> 2`
  - V1 / V2 rejections 都显式输出 `gtc_expired` + `order_replaced`
- suite manifest 聚合结果现已更新为：
  - `case_count = 18`
  - `comparison_type_counts.expected_parity = 10`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 7 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_control_order
```

**当前判断**

- fixed shadow 现已不再只补 portfolio blind spot 与 execution guardrail blind spot，也开始补 control-order blind spot
- 这轮新增的是 repo-local supporting evidence，不是通用 pending-order / replay framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；更高收益的顺序仍是继续等待 shadow diff 暴露新的 blind spot，再按文档小步补证据

### 2026-04-09 - shadow control-event blind spots follow-up

**完成内容**

- fixed shadow registry 现从 18 个 case 扩到 20 个 case，新增：
  - `legacy_next_open_gtc_cancel_acknowledged_parity`
  - `legacy_next_open_gtc_modify_in_place_parity`
- repo-local fixed-order V1 bridge 现补最小 synthetic control-event helper：
  - cancel request 会产出 `cancel_acknowledged`
  - modify request 会产出 `modify_acknowledged`
  - 既有 `replace_acknowledged` 现也进入统一 `events` diff 面
- `shadow_diff` 现新增 `events` section，并冻结最小 control-event 对照字段：
  - `event_type`
  - `order_id`
  - `metadata.target_order_id`
  - `metadata.new_requested_quantity`
  - `metadata.new_limit_price`
  - `metadata.modify_priority_preserved`
- cancel-ack case 现冻结：
  - `portfolio_shape = single_symbol_gtc_cancel_ack`
  - `trade_pattern = gtc_cancel_ack`
  - V1 / V2 `events` 都出现 `cancel_acknowledged`
  - V1 / V2 `rejections` 都显式输出 `order_cancelled`
  - V1 / V2 fills 都为空
- modify-in-place case 现冻结：
  - `portfolio_shape = single_symbol_gtc_modify_ack`
  - `trade_pattern = gtc_modify_in_place`
  - V1 / V2 `events` 都出现 `modify_acknowledged`
  - V1 / V2 fills 都表现为 `3 -> 5`
  - V1 / V2 rejections 都为空
- suite manifest 聚合结果现已更新为：
  - `case_count = 20`
  - `comparison_type_counts.expected_parity = 12`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 9 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_control_events
```

**当前判断**

- fixed shadow 现已不再只补 control-order queue blind spot，也开始补最小 control-event blind spot
- 这轮新增的是 repo-local supporting evidence，不是通用 event replay framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向 richer lineage / stale-lineage / replace->cancel(new leaf) / multi-revision modify 这类尚未冻结的 control runtime

### 2026-04-09 - shadow execution guardrails follow-up

**完成内容**

- fixed shadow registry 现从 14 个 case 扩到 16 个 case，新增：
  - `legacy_next_open_shared_bar_liquidity_queue_parity`
  - `legacy_next_open_sell_position_limit_round_trip_parity`
- `ShadowCase` 现支持最小 `max_volume_fraction` 合同，V2 fixed-order case 可直接驱动 shared bar liquidity queue 切片
- repo-local V1 fixed-order bridge 现补最小 volume-cap aware helper：
  - 同 symbol + 同 execution bar 会共享剩余流动性
  - fixed-order helper 可对 shared bar liquidity queue 产出最小 `orders/fills/rejections/ledger` parity facts
- shared-liquidity case 现冻结：
  - `portfolio_shape = multi_order_shared_bar_liquidity_queue`
  - `orderbook_shape = open_only_volume_cap`
  - `max_volume_fraction = 0.5`
  - V1 / V2 fills 都表现为 `3 -> 2`
  - V1 / V2 rejections 都显式输出 `partial_fill_volume_cap`
- sell position-limit case 现冻结：
  - `portfolio_shape = single_symbol_position_limit_guardrail`
  - V1 / V2 fills 都表现为 `buy 10 -> sell 10`
  - V1 / V2 rejections 都显式输出 `partial_fill_position_limit`
- suite manifest 聚合结果现已更新为：
  - `case_count = 16`
  - `comparison_type_counts.expected_parity = 8`
  - `comparison_type_counts.intentional_divergence = 8`
  - `coverage_counts.portfolio_shape.multi_order_shared_bar_liquidity_queue = 1`
  - `coverage_counts.portfolio_shape.single_symbol_position_limit_guardrail = 1`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_execution_guardrails
```

**当前判断**

- fixed shadow 现已不再只补 portfolio blind spot，也已开始补 execution guardrail blind spot
- 这轮新增的是 repo-local supporting evidence，不是通用 execution replay framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；更高收益的顺序仍是继续等待 shadow diff 暴露新的 blind spot，再按文档小步补证据

### 2026-04-09 - shadow control-runtime blind spots follow-up

**完成内容**

- fixed shadow registry 现从 20 个 case 扩到 22 个 case，新增：
  - `legacy_next_open_gtc_replace_then_cancel_new_leaf_parity`
  - `legacy_next_open_gtc_multi_modify_then_cancel_parity`
- repo-local fixed-order V1 bridge 的 same-day control timing 现已修正为与当前 V2 shadow runtime 边界一致：
  - 旧 pending GTC 会先完成当日 next-open attempt
  - 然后才按同日 `order_sequence` 处理 `modify` / `replace` / `cancel` / new submission
  - same-day `replace` 会立刻激活新 leaf，允许更晚 sequence 的 cancel 指向新 leaf
  - same-day `modify` 只影响后续 attempt，不回写已经发生的当日 fill
- `shadow_diff` 对 `rejections` 现采用 canonical sorted compare，避免 V1/V2 仅因 rejection 原始顺序不同而制造假 diff
- replace-then-cancel-new-leaf case 现冻结：
  - `portfolio_shape = single_symbol_gtc_replace_cancel_leaf`
  - `trade_pattern = gtc_replace_then_cancel_new_leaf`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `rejections` 都显式输出 `order_replaced` + `order_cancelled`
- multi-modify-then-cancel case 现冻结：
  - `portfolio_shape = single_symbol_gtc_multi_modify_cancel`
  - `trade_pattern = gtc_multi_modify_then_cancel`
  - V1 / V2 fills 都表现为 `4 -> 3 -> 1`
  - V1 / V2 `events` 都出现 `modify_acknowledged -> modify_acknowledged -> cancel_acknowledged`
- suite manifest 聚合结果现已更新为：
  - `case_count = 22`
  - `comparison_type_counts.expected_parity = 14`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 11 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_control_runtime
```

**当前判断**

- fixed shadow 现已不再只补最小 control-event blind spot，也开始补最小 multi-step control-runtime blind spot
- 这轮新增的是 repo-local supporting evidence，不是通用 lineage replay framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向 stale-lineage / competing stale replacement ignore / 更长 lineage chain runtime 这类尚未冻结的 control-runtime blind spot

### 2026-04-09 - shadow stale-lineage blind spots follow-up

**完成内容**

- fixed shadow registry 现从 22 个 case 扩到 24 个 case，新增：
  - `legacy_next_open_gtc_stale_cancel_ignored_parity`
  - `legacy_next_open_gtc_stale_competing_replace_ignored_parity`
- repo-local fixed-order V1 bridge 现补最小 lineage-root / active-leaf helper：
  - original submission 建立 lineage root
  - acknowledged replacement leaf 继承 lineage root
  - stale target 若同 lineage 仍有 active leaf，则 control / replacement request 统一按 ignore 处理
- stale-cancel case 现冻结：
  - `portfolio_shape = single_symbol_gtc_stale_cancel_ignore`
  - `trade_pattern = gtc_stale_cancel_ignored`
  - V1 / V2 `events` 都只出现 `replace_acknowledged`
  - stale cancel request 不会额外产生 `cancel_acknowledged`
  - later fills 都只来自 active leaf `buy-gtc-leaf`
- stale-competing-replace case 现冻结：
  - `portfolio_shape = single_symbol_gtc_stale_competing_replace`
  - `trade_pattern = gtc_stale_competing_replace_ignored`
  - V1 / V2 `events` 都只出现 1 条 `replace_acknowledged`
  - competing stale replacement 不会成为 active / executable leaf
  - later fills 都只来自真正 active 的 `buy-gtc-mid`
- suite manifest 聚合结果现已更新为：
  - `case_count = 24`
  - `comparison_type_counts.expected_parity = 16`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 13 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_stale_lineage
```

**当前判断**

- fixed shadow 现已不再只补最小 control-runtime blind spot，也开始补最小 stale-lineage ignore blind spot
- 这轮新增的是 repo-local supporting evidence，不是通用 lineage replay framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向 stale modify ignored / 更长 lineage chain runtime 这类尚未冻结的 control-runtime blind spot

### 2026-04-09 - shadow lineage-runtime blind spots follow-up

**完成内容**

- fixed shadow registry 现从 24 个 case 扩到 26 个 case，新增：
  - `legacy_next_open_gtc_stale_modify_ignored_parity`
  - `legacy_next_open_gtc_multi_replace_chain_parity`
- stale-modify case 现冻结：
  - `portfolio_shape = single_symbol_gtc_stale_modify_ignore`
  - `trade_pattern = gtc_stale_modify_ignored`
  - V1 / V2 `events` 都只出现 `replace_acknowledged`
  - stale modify request 不会额外产生 `modify_acknowledged`
  - later fills 都只来自 active leaf `buy-gtc-leaf`
- multi-replace-chain case 现冻结：
  - `portfolio_shape = single_symbol_gtc_multi_replace_chain`
  - `trade_pattern = gtc_multi_replace_chain`
  - V1 / V2 `events` 都出现 2 条 `replace_acknowledged`
  - V1 / V2 `rejections` 都显式输出 2 条 `order_replaced`
  - later fills 都只来自最终 active leaf `buy-gtc-leaf`
- repo-local fixed shadow runtime 这轮没有再扩写新的通用 lineage helper：
  - stale modify ignore 直接复用上一轮 stale-lineage helper
  - two-step replace lineage chain 直接复用现有 lineage-root / active-leaf tracking
  - 这说明当前最小 helper 已足以承载本轮两个 blind spot
- suite manifest 聚合结果现已更新为：
  - `case_count = 26`
  - `comparison_type_counts.expected_parity = 18`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 15 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_lineage_runtime
```

**当前判断**

- fixed shadow 现已不再只补 stale-lineage ignore blind spot，也开始补最小 lineage-runtime continuation blind spot
- 这轮新增的仍是 repo-local supporting evidence，不是通用 lineage replay framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向更深或 mixed replace+modify lineage runtime 这类尚未冻结的 control-runtime blind spot

### 2026-04-09 - shadow mixed-lineage runtime blind spots follow-up

**完成内容**

- fixed shadow registry 现从 26 个 case 扩到 28 个 case，新增：
  - `legacy_next_open_gtc_modify_then_replace_same_day_parity`
  - `legacy_next_open_gtc_replace_modify_residual_parity`
- modify-then-replace-same-day case 现冻结：
  - `portfolio_shape = single_symbol_gtc_modify_replace_crossover`
  - `trade_pattern = gtc_modify_then_replace_same_day`
  - V1 / V2 `events` 都出现 `modify_acknowledged -> replace_acknowledged`
  - later fills 都只来自 replacement leaf `buy-gtc-replacement`
- replace-modify-residual case 现冻结：
  - `portfolio_shape = single_symbol_gtc_replace_modify_residual`
  - `trade_pattern = gtc_replace_modify_residual`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> modify_acknowledged`
  - V1 / V2 fills 都表现为 `buy-gtc-root:3 -> buy-gtc-leaf:2 -> buy-gtc-leaf:3`
  - active leaf modify 后的 later residual 继续按 lineage-total 推进，而不是把 leaf 当成 reopen size
- repo-local fixed-order V1 bridge 这轮只补了 1 个最小 helper 修正：
  - active leaf modify 的 `filled_quantity_before_modify` 现按 lineage-total filled quantity 计算
  - 因此 replacement leaf modify 不再只看 leaf-local filled quantity
- suite manifest 聚合结果现已更新为：
  - `case_count = 28`
  - `comparison_type_counts.expected_parity = 20`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 17 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain / GTC modify-then-replace-same-day / GTC replace-modify-residual

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_mixed_lineage_runtime
```

**当前判断**

- fixed shadow 现已不再只补 lineage-runtime continuation blind spot，也开始补 mixed replace+modify runtime blind spot
- 这轮新增的仍是 repo-local supporting evidence，不是通用 lineage replay framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向更深的 mixed replace+modify+cancel lineage runtime 这类尚未冻结的 control-runtime blind spot

### 2026-04-09 - shadow mixed-lineage cancel-runtime blind spots follow-up

**完成内容**

- fixed shadow registry 现从 28 个 case 扩到 30 个 case，新增：
  - `legacy_next_open_gtc_modify_replace_cancel_same_day_parity`
  - `legacy_next_open_gtc_replace_modify_cancel_residual_parity`
- modify-replace-cancel-same-day case 现冻结：
  - `portfolio_shape = single_symbol_gtc_modify_replace_cancel_same_day`
  - `trade_pattern = gtc_modify_replace_cancel_same_day`
  - V1 / V2 `events` 都出现 `modify_acknowledged -> replace_acknowledged -> cancel_acknowledged`
  - cancel target 都稳定落在 replacement leaf `buy-gtc-replacement`
  - V1 / V2 后续都不再出现 fill
- replace-modify-cancel-residual case 现冻结：
  - `portfolio_shape = single_symbol_gtc_replace_modify_cancel_residual`
  - `trade_pattern = gtc_replace_modify_cancel_residual`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> modify_acknowledged -> cancel_acknowledged`
  - V1 / V2 fills 都表现为 `buy-gtc-root:3 -> buy-gtc-leaf:2`
  - cancel terminal branch 继续按 lineage-total residual 口径结束，而不是把 modified leaf 当成 reopen size
- repo-local fixed-order V1 bridge 这轮未再新增 lineage helper：
  - 说明现有 active-leaf tracking、canonical rejection compare 与 lineage-total residual 合同已足以承载 mixed cancel terminal branch
- suite manifest 聚合结果现已更新为：
  - `case_count = 30`
  - `comparison_type_counts.expected_parity = 22`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 19 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_mixed_cancel_runtime
```

**当前判断**

- fixed shadow 现已不再只补 mixed replace+modify runtime blind spot，也开始补 mixed replace+modify+cancel cancel-terminal blind spot
- 这轮新增的仍是 repo-local supporting evidence，不是通用 lineage replay framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向更深的 mixed lineage runtime，尤其 mixed cancel terminal branch 后再叠加 stale-target crossover 这类尚未冻结的 control-runtime blind spot

### 2026-04-09 - shadow post-cancel target-resolution blind spots follow-up

**完成内容**

- fixed shadow registry 现从 30 个 case 扩到 32 个 case，新增：
  - `legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity`
  - `legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity`
- replace-cancel-then-stale-root-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_replace_cancel_stale_root_rejected`
  - `trade_pattern = gtc_replace_cancel_stale_root_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - 更晚的 stale-root `cancel` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `inactive_target`
- replace-modify-cancel-then-inactive-leaf-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_replace_modify_cancel_inactive_leaf_rejected`
  - `trade_pattern = gtc_replace_modify_cancel_inactive_leaf_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> modify_acknowledged -> cancel_acknowledged`
  - V1 / V2 fills 都表现为 `buy-gtc-root:3 -> buy-gtc-leaf:2`
  - 更晚的 leaf-target `modify` request 都显式落成 `invalid_control_target`
- repo-local fixed-order V1 bridge 这轮补了 1 个最小 invalid-control rejection helper：
  - post-cancel inactive target 现能产出结构化 rejection，而不再在 fixed shadow 中直接抛 `ValueError`
- suite manifest 聚合结果现已更新为：
  - `case_count = 32`
  - `comparison_type_counts.expected_parity = 24`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 21 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-cancel-stale-root-rejected / GTC replace-modify-cancel-inactive-leaf-rejected / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_post_cancel_target_resolution
```

**当前判断**

- fixed shadow 现已不再只补 mixed cancel terminal branch blind spot，也开始补 post-cancel stale/inactive target-resolution blind spot
- 这轮新增的仍是 repo-local supporting evidence，不是通用 lineage replay framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向 terminal lineage 后的 target-resolution blind spot，尤其 inactive / missing / incompatible / future target 边界的更深 crossover

### 2026-04-09 - shadow terminal target-boundary blind spots follow-up

**完成内容**

- fixed shadow registry 现从 32 个 case 扩到 34 个 case，新增：
  - `legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity`
  - `legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity`
- replace-cancel-then-stale-root-replace-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_replace_cancel_stale_root_replace_rejected`
  - `trade_pattern = gtc_replace_cancel_stale_root_replace_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - 更晚的 stale-root `replace` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `inactive_target`
- replace-modify-cancel-then-inactive-leaf-replace-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_replace_modify_cancel_inactive_leaf_replace_rejected`
  - `trade_pattern = gtc_replace_modify_cancel_inactive_leaf_replace_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> modify_acknowledged -> cancel_acknowledged`
  - V1 / V2 fills 都表现为 `buy-gtc-root:3 -> buy-gtc-leaf:2`
  - 更晚的 leaf-target `replace` request 都显式落成 `invalid_control_target`
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 现有 invalid-control rejection helper 已足以跨 `cancel / modify / replace` action 复用
  - 说明 terminal inactive-target boundary 已开始从 action-centric 补丁，收口为 target-state-centric contract
- suite manifest 聚合结果现已更新为：
  - `case_count = 34`
  - `comparison_type_counts.expected_parity = 26`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 23 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-cancel-stale-root-rejected / GTC replace-cancel-stale-root-replace-rejected / GTC replace-modify-cancel-inactive-leaf-rejected / GTC replace-modify-cancel-inactive-leaf-replace-rejected / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_boundary
```

**当前判断**

- fixed shadow 现已不再只在 post-cancel terminal branch 上冻结 `cancel` / `modify` action 的 inactive-target rejection，也把 `replace` action 一起补成固定 parity evidence
- 这轮新增的仍是 repo-local supporting evidence，不是通用 target-matrix framework，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向 terminal lineage 后 missing / incompatible / future target 与已冻结 inactive-target contract 的更深 crossover

### 2026-04-09 - shadow terminal target-precedence blind spots follow-up

**完成内容**

- fixed shadow registry 现从 34 个 case 扩到 36 个 case，新增：
  - `legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity`
  - `legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity`
- replace-cancel-then-incompatible-stale-root-replace-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_replace_cancel_incompatible_stale_root_replace_rejected`
  - `trade_pattern = gtc_replace_cancel_incompatible_stale_root_replace_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - 更晚的 stale-root wrong-side `replace` request 都显式落成 `incompatible_control_target`
  - `target_lookup_status` 都稳定为 `incompatible_target`
- post-cancel-future-target-cancel-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_future_target_cancel_rejected`
  - `trade_pattern = gtc_post_cancel_future_target_cancel_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 fills 都表现为 `buy-gtc-future:4`
  - 更晚的 future-order `cancel` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `future_target`
- repo-local fixed-order V1 bridge 这轮补了最小 target classification helper：
  - 现已先区分 `missing / unsupported / future / incompatible / inactive`
  - 再复用既有 structured rejection builder 落盘
  - 说明 terminal target-resolution 已开始从“只看最终 inactive 结果”，收口到“先分类、后拒绝”的 precedence contract
- suite manifest 聚合结果现已更新为：
  - `case_count = 36`
  - `comparison_type_counts.expected_parity = 28`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 25 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-cancel-stale-root-rejected / GTC replace-cancel-stale-root-replace-rejected / GTC replace-cancel-incompatible-stale-root-replace-rejected / GTC post-cancel-future-target-cancel-rejected / GTC replace-modify-cancel-inactive-leaf-rejected / GTC replace-modify-cancel-inactive-leaf-replace-rejected / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_precedence
```

**当前判断**

- fixed shadow 现已不再把 post-cancel terminal branch 之后的高信号 control request 一律塌缩成 `inactive_target`
- 这轮新增的仍是 repo-local supporting evidence，不是通用 target-resolution engine，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向 missing / unsupported target 与更深 multi-branch crossover

### 2026-04-10 - shadow terminal target-kind blind spots follow-up

**完成内容**

- fixed shadow registry 现从 36 个 case 扩到 38 个 case，新增：
  - `legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity`
  - `legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity`
- post-cancel-missing-target-cancel-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_missing_target_cancel_rejected`
  - `trade_pattern = gtc_post_cancel_missing_target_cancel_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都为空
  - 更晚的 missing-target `cancel` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `missing_target`
- post-cancel-unsupported-target-cancel-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_unsupported_target_cancel_rejected`
  - `trade_pattern = gtc_post_cancel_unsupported_target_cancel_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-day-unsupported-target:4`
  - 更晚的 unsupported-target `cancel` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `unsupported_target`
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 上一轮补的 target classification helper 已足以覆盖 `missing / unsupported / future / incompatible / inactive`
  - 说明 terminal target-resolution 已进一步从 precedence contract，推进到 target-kind coverage 接近闭环
- suite manifest 聚合结果现已更新为：
  - `case_count = 38`
  - `comparison_type_counts.expected_parity = 30`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 27 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-cancel-stale-root-rejected / GTC replace-cancel-stale-root-replace-rejected / GTC replace-cancel-incompatible-stale-root-replace-rejected / GTC post-cancel-future-target-cancel-rejected / GTC post-cancel-missing-target-cancel-rejected / GTC post-cancel-unsupported-target-cancel-rejected / GTC replace-modify-cancel-inactive-leaf-rejected / GTC replace-modify-cancel-inactive-leaf-replace-rejected / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_kind
```

**当前判断**

- fixed shadow 现已不再把 terminal target kind 的固定证据停留在 `inactive / future / incompatible`
- 这轮新增的仍是 repo-local supporting evidence，不是通用 target-matrix engine，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向更深的 multi-branch crossover，而不是重复补单点 target kind

### 2026-04-10 - shadow terminal target-crossover blind spots follow-up

**完成内容**

- fixed shadow registry 现从 38 个 case 扩到 40 个 case，新增：
  - `legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity`
  - `legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity`
- post-cancel-future-unsupported-target-cancel-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_future_unsupported_target_cancel_rejected`
  - `trade_pattern = gtc_post_cancel_future_unsupported_target_cancel_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-day-future-unsupported-target:4`
  - 更晚的 future+unsupported `cancel` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `unsupported_target`
- post-cancel-future-incompatible-target-replace-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_future_incompatible_target_replace_rejected`
  - `trade_pattern = gtc_post_cancel_future_incompatible_target_replace_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-gtc-future-incompatible-target:4`
  - 更晚的 future+incompatible `replace` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `future_target`
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 现有 target classification helper 已足以覆盖单点 target kind 与两段 crossover precedence
  - 说明 terminal target-resolution 已进一步从 target-kind evidence，推进到 precedence-crossover evidence
- suite manifest 聚合结果现已更新为：
  - `case_count = 40`
  - `comparison_type_counts.expected_parity = 32`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 29 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-cancel-stale-root-rejected / GTC replace-cancel-stale-root-replace-rejected / GTC replace-cancel-incompatible-stale-root-replace-rejected / GTC post-cancel-future-target-cancel-rejected / GTC post-cancel-future-unsupported-target-cancel-rejected / GTC post-cancel-future-incompatible-target-replace-rejected / GTC post-cancel-missing-target-cancel-rejected / GTC post-cancel-unsupported-target-cancel-rejected / GTC replace-modify-cancel-inactive-leaf-rejected / GTC replace-modify-cancel-inactive-leaf-replace-rejected / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_crossover
```

**当前判断**

- fixed shadow 现已不再只冻结单点 target kind，也开始冻结高收益两两 precedence crossover
- 这轮新增的仍是 repo-local supporting evidence，不是通用 target-matrix engine，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向三段式或更高阶的 multi-branch crossover，而不是重复补两两 precedence


### 2026-04-10 - shadow terminal target-multibranch blind spots follow-up

**完成内容**

- fixed shadow registry 现从 40 个 case 扩到 42 个 case，新增：
  - `legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity`
  - `legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity`
- post-cancel-future-incompatible-target-modify-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_future_incompatible_target_modify_rejected`
  - `trade_pattern = gtc_post_cancel_future_incompatible_target_modify_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-gtc-future-incompatible-target:4`
  - 更晚的 future+incompatible `modify` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `future_target`
- post-cancel-future-unsupported-incompatible-target-replace-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected`
  - `trade_pattern = gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-day-future-unsupported-incompatible-target:4`
  - 更晚的 future+unsupported+incompatible `replace` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `unsupported_target`
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 现有 target classification helper 已足以覆盖两段 crossover、三段式 multi-branch precedence 与 modify-action precedence
  - 说明 terminal target-resolution 已进一步从两两 precedence 证据，推进到三段式 multi-branch + action crossover 证据
- suite manifest 聚合结果现已更新为：
  - `case_count = 42`
  - `comparison_type_counts.expected_parity = 34`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 31 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-cancel-stale-root-rejected / GTC replace-cancel-stale-root-replace-rejected / GTC replace-cancel-incompatible-stale-root-replace-rejected / GTC post-cancel-future-target-cancel-rejected / GTC post-cancel-future-unsupported-target-cancel-rejected / GTC post-cancel-future-incompatible-target-replace-rejected / GTC post-cancel-future-incompatible-target-modify-rejected / GTC post-cancel-future-unsupported-incompatible-target-replace-rejected / GTC post-cancel-missing-target-cancel-rejected / GTC post-cancel-unsupported-target-cancel-rejected / GTC replace-modify-cancel-inactive-leaf-rejected / GTC replace-modify-cancel-inactive-leaf-replace-rejected / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_multibranch
```

**当前判断**

- fixed shadow 现已不再只冻结两两 precedence，也开始冻结 terminal multi-branch crossover 与 modify-action precedence
- 这轮新增的仍是 repo-local supporting evidence，不是通用 target-matrix engine，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向更高阶的 multi-branch crossover 或更一般的 terminal action-matrix blind spot，而不是重复补三段式 precedence


### 2026-04-10 - shadow terminal target-action-matrix blind spots follow-up

**完成内容**

- fixed shadow registry 现从 42 个 case 扩到 44 个 case，新增：
  - `legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity`
  - `legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity`
- post-cancel-missing-target-replace-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_missing_target_replace_rejected`
  - `trade_pattern = gtc_post_cancel_missing_target_replace_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都为空
  - 更晚的 missing-target `replace` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `missing_target`
- post-cancel-unsupported-target-modify-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_unsupported_target_modify_rejected`
  - `trade_pattern = gtc_post_cancel_unsupported_target_modify_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-day-unsupported-target:4`
  - 更晚的 unsupported-target `modify` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `unsupported_target`
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 现有 target classification helper 已足以覆盖 pure target kind、两段 crossover、三段式 multi-branch precedence 与 target-kind action invariance
  - 说明 terminal target-resolution 已进一步从 precedence / multi-branch 证据，推进到 pure target-kind action-matrix 证据
- suite manifest 聚合结果现已更新为：
  - `case_count = 44`
  - `comparison_type_counts.expected_parity = 36`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 33 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-cancel-stale-root-rejected / GTC replace-cancel-stale-root-replace-rejected / GTC replace-cancel-incompatible-stale-root-replace-rejected / GTC post-cancel-future-target-cancel-rejected / GTC post-cancel-future-unsupported-target-cancel-rejected / GTC post-cancel-future-incompatible-target-replace-rejected / GTC post-cancel-future-incompatible-target-modify-rejected / GTC post-cancel-future-unsupported-incompatible-target-replace-rejected / GTC post-cancel-missing-target-cancel-rejected / GTC post-cancel-missing-target-replace-rejected / GTC post-cancel-unsupported-target-cancel-rejected / GTC post-cancel-unsupported-target-modify-rejected / GTC replace-modify-cancel-inactive-leaf-rejected / GTC replace-modify-cancel-inactive-leaf-replace-rejected / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_action_matrix
```

**当前判断**

- fixed shadow 现已不再只冻结 precedence 与 multi-branch，也开始冻结 pure target-kind 的 action invariance
- 这轮新增的仍是 repo-local supporting evidence，不是通用 target-matrix engine，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向更高阶的 multi-branch crossover 或更完整的 pure target-kind × action matrix blind spot，而不是重复补已冻结的局部 action 组合


### 2026-04-10 - shadow terminal target-action-matrix closure follow-up

**完成内容**

- fixed shadow registry 现从 44 个 case 扩到 46 个 case，新增：
  - `legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity`
  - `legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity`
- post-cancel-missing-target-modify-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_missing_target_modify_rejected`
  - `trade_pattern = gtc_post_cancel_missing_target_modify_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都为空
  - 更晚的 missing-target `modify` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `missing_target`
- post-cancel-unsupported-target-replace-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_unsupported_target_replace_rejected`
  - `trade_pattern = gtc_post_cancel_unsupported_target_replace_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-day-unsupported-target:4`
  - 更晚的 unsupported-target `replace` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `unsupported_target`
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 当前最小 target classification helper 已足以把 pure `missing / unsupported` target-kind × action 从局部证据推进到 `cancel / replace / modify` 闭环证据
- suite manifest 聚合结果现已更新为：
  - `case_count = 46`
  - `comparison_type_counts.expected_parity = 38`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 35 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-cancel-stale-root-rejected / GTC replace-cancel-stale-root-replace-rejected / GTC replace-cancel-incompatible-stale-root-replace-rejected / GTC post-cancel-future-target-cancel-rejected / GTC post-cancel-future-unsupported-target-cancel-rejected / GTC post-cancel-future-incompatible-target-replace-rejected / GTC post-cancel-future-incompatible-target-modify-rejected / GTC post-cancel-future-unsupported-incompatible-target-replace-rejected / GTC post-cancel-missing-target-cancel-rejected / GTC post-cancel-missing-target-modify-rejected / GTC post-cancel-missing-target-replace-rejected / GTC post-cancel-unsupported-target-cancel-rejected / GTC post-cancel-unsupported-target-modify-rejected / GTC post-cancel-unsupported-target-replace-rejected / GTC replace-modify-cancel-inactive-leaf-rejected / GTC replace-modify-cancel-inactive-leaf-replace-rejected / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_action_matrix_closure
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `56 passed, 112 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `218 passed, 436 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_action_matrix_closure` -> 全 46 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结 pure `missing / unsupported` 的局部 action invariance，而是把 `cancel / replace / modify` 的最小 action matrix 收口成闭环证据
- 这轮新增的仍是 repo-local supporting evidence，不是通用 target-matrix engine，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向更高阶的 multi-branch crossover 或超出当前 `missing / unsupported` 闭环之外的 target-kind × action blind spot，而不是重复补已冻结的局部 action 组合


### 2026-04-10 - shadow terminal future-target action-matrix follow-up

**完成内容**

- fixed shadow registry 现从 46 个 case 扩到 48 个 case，新增：
  - `legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity`
  - `legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity`
- post-cancel-future-target-replace-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_future_target_replace_rejected`
  - `trade_pattern = gtc_post_cancel_future_target_replace_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-gtc-future:4`
  - 更晚的 pure future-target `replace` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `future_target`
- post-cancel-future-target-modify-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_future_target_modify_rejected`
  - `trade_pattern = gtc_post_cancel_future_target_modify_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-gtc-future:4`
  - 更晚的 pure future-target `modify` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `future_target`
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 当前最小 target classification helper 已足以把 pure `future_target` 从 `cancel`-only 与 crossover precedence 推进到 `cancel / replace / modify` 闭环证据
- suite manifest 聚合结果现已更新为：
  - `case_count = 48`
  - `comparison_type_counts.expected_parity = 40`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 37 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-cancel-stale-root-rejected / GTC replace-cancel-stale-root-replace-rejected / GTC replace-cancel-incompatible-stale-root-replace-rejected / GTC post-cancel-future-target-cancel-rejected / GTC post-cancel-future-target-modify-rejected / GTC post-cancel-future-target-replace-rejected / GTC post-cancel-future-unsupported-target-cancel-rejected / GTC post-cancel-future-incompatible-target-replace-rejected / GTC post-cancel-future-incompatible-target-modify-rejected / GTC post-cancel-future-unsupported-incompatible-target-replace-rejected / GTC post-cancel-missing-target-cancel-rejected / GTC post-cancel-missing-target-modify-rejected / GTC post-cancel-missing-target-replace-rejected / GTC post-cancel-unsupported-target-cancel-rejected / GTC post-cancel-unsupported-target-modify-rejected / GTC post-cancel-unsupported-target-replace-rejected / GTC replace-modify-cancel-inactive-leaf-rejected / GTC replace-modify-cancel-inactive-leaf-replace-rejected / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_future_target_action_matrix
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `58 passed, 116 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `220 passed, 440 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_future_target_action_matrix` -> 全 48 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只在 `cancel` action 或 future+incompatible crossover 上冻结 `future_target`，而是把 pure `future_target` 的 `cancel / replace / modify` 最小 action matrix 收口成闭环证据
- 这轮新增的仍是 repo-local supporting evidence，不是通用 target-matrix engine，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续更高收益的顺序应转向更高阶的 multi-branch crossover，或超出当前 pure `future / missing / unsupported` 闭环之外的 target-kind × action blind spot，而不是重复补已冻结的局部 action 组合


### 2026-04-10 - shadow terminal higher-order multi-branch action-matrix follow-up

**完成内容**

- fixed shadow registry 现从 48 个 case 扩到 50 个 case，新增：
  - `legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity`
  - `legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity`
- post-cancel-future-unsupported-incompatible-target-cancel-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected`
  - `trade_pattern = gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-day-future-unsupported-incompatible-target:4`
  - 更晚的 higher-order multi-branch `cancel` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `unsupported_target`
- post-cancel-future-unsupported-incompatible-target-modify-rejected case 现冻结：
  - `portfolio_shape = single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected`
  - `trade_pattern = gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected`
  - V1 / V2 `events` 都出现 `replace_acknowledged -> cancel_acknowledged`
  - V1 / V2 `fills` 都表现为 `buy-day-future-unsupported-incompatible-target:4`
  - 更晚的 higher-order multi-branch `modify` request 都显式落成 `invalid_control_target`
  - `target_lookup_status` 都稳定为 `unsupported_target`
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 当前最小 target classification helper 已足以把更高阶 `future + unsupported + incompatible` 从 `replace`-only 证据推进到 `cancel / replace / modify` 闭环证据
- suite manifest 聚合结果现已更新为：
  - `case_count = 50`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 8`
  - parity blind-spot slice 已补到 39 类：same-day proceeds / cash-chain partial fill / rank competition / shared liquidity queue / sell-side position-limit / GTC resting priority / GTC replace priority reset / GTC cancel acknowledged / GTC modify in place / GTC modify-then-replace-same-day / GTC modify-replace-cancel-same-day / GTC replace-modify-residual / GTC replace-modify-cancel-residual / GTC replace-cancel-stale-root-rejected / GTC replace-cancel-stale-root-replace-rejected / GTC replace-cancel-incompatible-stale-root-replace-rejected / GTC post-cancel-future-target-cancel-rejected / GTC post-cancel-future-target-modify-rejected / GTC post-cancel-future-target-replace-rejected / GTC post-cancel-future-unsupported-target-cancel-rejected / GTC post-cancel-future-incompatible-target-replace-rejected / GTC post-cancel-future-incompatible-target-modify-rejected / GTC post-cancel-future-unsupported-incompatible-target-cancel-rejected / GTC post-cancel-future-unsupported-incompatible-target-modify-rejected / GTC post-cancel-future-unsupported-incompatible-target-replace-rejected / GTC post-cancel-missing-target-cancel-rejected / GTC post-cancel-missing-target-modify-rejected / GTC post-cancel-missing-target-replace-rejected / GTC post-cancel-unsupported-target-cancel-rejected / GTC post-cancel-unsupported-target-modify-rejected / GTC post-cancel-unsupported-target-replace-rejected / GTC replace-modify-cancel-inactive-leaf-rejected / GTC replace-modify-cancel-inactive-leaf-replace-rejected / GTC replace-then-cancel-new-leaf / GTC multi-modify-then-cancel / GTC stale-cancel-ignored / GTC stale-competing-replace-ignored / GTC stale-modify-ignored / GTC multi-replace-chain

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "future_unsupported_incompatible or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_higher_order_multibranch_action_matrix
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "future_unsupported_incompatible or registry_is_stable or summarizes_coverage_contract"` -> `5 passed, 55 deselected, 120 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `60 passed, 120 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `222 passed, 444 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_higher_order_multibranch_action_matrix` -> 全 50 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只在 `replace` action 上冻结更高阶 `future + unsupported + incompatible` 三段式 multi-branch precedence，而是把 `cancel / replace / modify` 的最小 action matrix 收口成闭环证据
- 这轮新增的仍是 repo-local supporting evidence，不是通用 target-resolution engine，也不是 rollout gate 已打开
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应只处理仍有独立增益的 terminal target-resolution blind spot，或开始转向更一般 runtime / portfolio surface，而不是重复补已闭环的 pure kind 与 higher-order multi-branch action 组合


### 2026-04-10 - shadow order-type / TIF runtime blind spots follow-up

**完成内容**

- fixed shadow registry 现从 50 个 case 扩到 52 个 case，新增：
  - `legacy_next_open_fok_insufficient_depth_divergence`
  - `legacy_next_open_limit_gtc_later_bar_cross_divergence`
- `legacy_next_open_fok_insufficient_depth_divergence` 现冻结：
  - `portfolio_shape = single_symbol_fok_insufficient_depth`
  - `trade_pattern = fok_insufficient_depth`
  - V1 仍记录 `quantity=5.0` 的 legacy buy fill，而 V2 `fills` 为空
  - V2 `rejections[0].reason_code` 稳定为 `fok_expired`
  - V2 `rejections[0].metadata.time_in_force` 稳定为 `fok`
  - V2 `rejections[0].metadata.max_fillable_quantity` 稳定为 `4.0`
  - 该 case 现显式证明：即使 `summary/curve` 仍 match，fixed shadow 也能冻结 order-type runtime divergence
- `legacy_next_open_limit_gtc_later_bar_cross_divergence` 现冻结：
  - `portfolio_shape = single_symbol_limit_gtc_later_bar_cross`
  - `trade_pattern = limit_gtc_later_bar_cross`
  - V1 仍在 `2024-01-03` 以 `10.0` 提前成交，而 V2 改为 `2024-01-04` 以 `9.5` 成交
  - V2 `fills[0].metadata.is_resting_order` 稳定为 `True`
  - V2 `fills[0].metadata.execution_attempt_count` 稳定为 `2`
  - 该 case 现显式证明：fixed shadow 已能冻结 later-bar resting-order contract，而不是只盯 summary/curve 终值
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 现有 fixed shadow runner / structured diff contract 已足以承载这两类 order-type / TIF runtime divergence
  - 说明 replace-gate 的 fixed evidence 已开始从 price/liquidity drift，扩到 execution contract 本身
- suite manifest 聚合结果现已更新为：
  - `case_count = 52`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 10`
  - intentional-divergence coverage 现已同时覆盖 buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "fok or later_bar or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_order_type_tif_runtime
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "fok or later_bar or registry_is_stable or summarizes_coverage_contract"` -> `4 passed, 58 deselected, 124 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `62 passed, 124 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `224 passed, 448 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.16s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_order_type_tif_runtime` -> 全 52 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结 price / depth / volume / rejection 差异，也开始冻结核心 `FOK` / `GTC` order-type runtime contract
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先转向更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 blind spot，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-10 - shadow IOC runtime blind spots follow-up

**完成内容**

- fixed shadow registry 现从 52 个 case 扩到 54 个 case，新增：
  - `legacy_next_open_limit_ioc_buy_not_marketable_divergence`
  - `legacy_next_open_limit_ioc_sell_not_marketable_divergence`
- buy-side `IOC` not-marketable case 现冻结：
  - `portfolio_shape = single_symbol_limit_ioc_buy_not_marketable`
  - `trade_pattern = limit_ioc_buy_not_marketable`
  - V1 仍按 legacy open-price 路径记录 buy fill，而 V2 `fills` 为空
  - V2 `rejections[0].reason_code` 稳定为 `ioc_expired`
  - V2 `rejections[0].metadata.reference_price_source` 稳定为 `ask_price`
  - V2 `rejections[0].metadata.observed_price` 稳定为 `10.5`
  - 该 case 现显式证明：buy-side `IOC` 的 marketability contract 必须看 ask，而不是 legacy `open`
- sell-side `IOC` not-marketable case 现冻结：
  - `portfolio_shape = single_symbol_limit_ioc_sell_not_marketable`
  - `trade_pattern = limit_ioc_sell_not_marketable`
  - V1 仍按 legacy open-price 路径记录 sell fill，而 V2 只保留 seed buy fill 并输出 `ioc_expired`
  - V2 `rejections[0].metadata.reference_price_source` 稳定为 `bid_price`
  - V2 `rejections[0].metadata.observed_price` 稳定为 `9.5`
  - 该 case 现显式证明：sell-side `IOC` 的 marketability contract 必须看 bid，而不是 legacy `open`
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 现有 fixed shadow runner / structured diff contract 已足以承载这两类 `IOC` runtime divergence
  - 说明 replace-gate 的 fixed evidence 已从“order-type runtime 起步”继续推进到 buy/sell 两侧 `IOC` ask/bid contract
- suite manifest 聚合结果现已更新为：
  - `case_count = 54`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 12`
  - intentional-divergence coverage 现已同时覆盖 buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "ioc or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_ioc_runtime
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "ioc or registry_is_stable or summarizes_coverage_contract"` -> `4 passed, 60 deselected, 128 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `64 passed, 128 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `226 passed, 452 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.12s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_ioc_runtime` -> 全 54 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结 `FOK` / `GTC` order-type runtime，也开始冻结 buy/sell 两侧 `IOC` side-specific ask/bid marketability contract
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先转向更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 blind spot，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-10 - shadow DAY limit runtime blind spots follow-up

**完成内容**

- fixed shadow registry 现从 54 个 case 扩到 56 个 case，新增：
  - `legacy_next_open_limit_day_buy_not_marketable_divergence`
  - `legacy_next_open_limit_day_sell_not_marketable_divergence`
- buy-side `DAY` not-marketable case 现冻结：
  - `portfolio_shape = single_symbol_limit_day_buy_not_marketable`
  - `trade_pattern = limit_day_buy_not_marketable`
  - V1 仍按 legacy open-price 路径记录 buy fill，而 V2 `fills` 为空
  - V2 `rejections[0].reason_code` 稳定为 `limit_not_reached`
  - V2 `rejections[0].metadata.reference_price_source` 稳定为 `ask_price`
  - V2 `rejections[0].metadata.observed_price` 稳定为 `10.5`
  - 该 case 现显式证明：buy-side `DAY` 的 marketability contract 必须看 ask，而不是 legacy `open`
- sell-side `DAY` not-marketable case 现冻结：
  - `portfolio_shape = single_symbol_limit_day_sell_not_marketable`
  - `trade_pattern = limit_day_sell_not_marketable`
  - V1 仍按 legacy open-price 路径记录 sell fill，而 V2 只保留 seed buy fill 并输出 `limit_not_reached`
  - V2 `rejections[0].metadata.reference_price_source` 稳定为 `bid_price`
  - V2 `rejections[0].metadata.observed_price` 稳定为 `9.5`
  - 该 case 现显式证明：sell-side `DAY` 的 marketability contract 必须看 bid，而不是 legacy `open`
- repo-local fixed-order V1 bridge 这轮未再新增 helper：
  - 现有 fixed shadow runner / structured diff contract 已足以承载这两类 `DAY` runtime divergence
  - 说明 replace-gate 的 fixed evidence 现已把最小 `DAY / IOC / FOK / GTC` order-type / TIF runtime contract 都推进到结构化冻结状态
- suite manifest 聚合结果现已更新为：
  - `case_count = 56`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 14`
  - intentional-divergence coverage 现已同时覆盖 buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "day_ or limit_day or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_day_limit_runtime
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "day_ or limit_day or registry_is_stable or summarizes_coverage_contract"` -> `7 passed, 59 deselected, 132 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `66 passed, 132 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `228 passed, 456 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.12s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_day_limit_runtime` -> 全 56 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结 `IOC` / `FOK` / `GTC` order-type runtime，也开始冻结 buy/sell 两侧 `DAY` side-specific ask/bid marketability contract
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先转向更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 blind spot，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-10 - shadow cash runtime blind spot follow-up

**完成内容**

- fixed shadow registry 现从 56 个 case 扩到 57 个 case，新增：
  - `legacy_next_open_pending_proceeds_carry_at_run_end_divergence`
- run-end `pending_proceeds` carry case 现冻结：
  - `portfolio_shape = single_symbol_pending_proceeds_run_end`
  - `trade_pattern = run_end_pending_proceeds_carry`
  - V1 仍把 final sell proceeds 直接表现为 `cash=120.0`
  - V2 在相同 `end_equity=120.0` 下，稳定表现为 `cash=0.0`
  - V2 `ledger[2].pending_proceeds` 稳定为 `120.0`
  - V2 `ledger[2].available_cash` 稳定为 `0.0`
  - V2 `ledger[2].buying_power` 稳定为 `120.0`
  - 该 case 现显式证明：即使 `summary/curve/fills` 仍 match，run-end cash state 也可能已经 intentional divergence
- replace-gate assessment 这轮同步收口为：
  - suite-wide `ledger.cash` parity 继续 deferred
  - 因为 current same-day proceeds / round-trip parity slice 中，已有多条会在 run-end proceeds carry 上与 V2 cash state 分叉
  - 当前更高收益的顺序，是先把最小 cash-runtime divergence 冻成 fixed evidence，而不是仓促把 `cash` 直接提升为全局 parity 合同
- repo-local fixed shadow runner 这轮未再新增 bridge helper：
  - 现有 structured ledger + intentional-divergence evidence contract 已足以承载这条 cash-runtime blind spot
  - 说明 replace-gate 现已开始从 order-type runtime 继续推进到最小 broker cash runtime
- suite manifest 聚合结果现已更新为：
  - `case_count = 57`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 15`
  - intentional-divergence coverage 现已同时覆盖 run-end `pending_proceeds` carry、buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "pending_proceeds or ledger or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_cash_runtime
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "pending_proceeds or ledger or registry_is_stable or summarizes_coverage_contract"` -> `4 passed, 63 deselected, 134 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `67 passed, 134 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `229 passed, 458 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.10s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_cash_runtime` -> 全 57 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结 orderbook / liquidity / order-type runtime，也开始冻结最小 run-end cash runtime divergence
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 cash-runtime / portfolio surface 或真实 shadow diff 暴露的新 blind spot，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-10 - shadow portfolio cash runtime blind spot follow-up

**完成内容**

- fixed shadow registry 现从 57 个 case 扩到 58 个 case，新增：
  - `legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence`
- multi-symbol same-day proceeds run-end carry case 现冻结：
  - `portfolio_shape = multi_symbol_topn_rotation`
  - `trade_pattern = same_day_proceeds_run_end_carry`
  - `cash_shape = same_day_proceeds_run_end_carry`
  - V2 `fills[2].metadata.pending_proceeds_before` 稳定为 `1000.0`
  - V2 `fills[2].metadata.buying_power_before` 稳定为 `1000.0`
  - V1 仍把 final `BBB` sell proceeds 直接表现为 `cash=1200.0`
  - V2 在相同 `end_equity=1200.0` 下，稳定表现为 `cash=0.0`
  - V2 `fills[3].metadata.pending_proceeds_after` 稳定为 `1200.0`
  - V2 `ledger[3].pending_proceeds` 稳定为 `1200.0`
  - V2 `ledger[3].available_cash` 稳定为 `0.0`
  - V2 `ledger[3].buying_power` 稳定为 `1200.0`
  - 该 case 现显式证明：同一个 multi-symbol same-day proceeds rotation slice 可以同时表现为 execution parity 与 run-end cash-runtime divergence
- replace-gate assessment 这轮同步收口为：
  - suite-wide `ledger.cash` parity 继续 deferred
  - current same-day proceeds parity case 仍不能直接推出 cash parity
  - 当前更高收益的顺序，是继续用 case-local fixed evidence 把 portfolio cash-runtime split 逐条冻结，而不是仓促把 `cash` 直接提升为全局 parity 合同
- repo-local fixed shadow runner 这轮未再新增 bridge helper：
  - 现有 structured ledger + intentional-divergence evidence contract 已足以承载这条 portfolio cash-runtime blind spot
  - 说明 replace-gate 现已不只覆盖单-symbol run-end carry，也开始在真实 portfolio rotation slice 上区分 execution parity 与 cash-runtime divergence
- suite manifest 聚合结果现已更新为：
  - `case_count = 58`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 16`
  - intentional-divergence coverage 现已同时覆盖 single-symbol run-end `pending_proceeds` carry、multi-symbol same-day proceeds run-end cash split、buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_cash_runtime
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `5 passed, 63 deselected, 136 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `68 passed, 136 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `230 passed, 460 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.11s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_cash_runtime` -> 全 58 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只把 same-day proceeds rotation 冻结为 execution parity，也开始在同一 portfolio slice 内冻结 run-end cash-runtime divergence
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 portfolio cash-runtime / ledger-runtime blind spot，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-10 - shadow settlement-lag ledger runtime blind spot follow-up

**完成内容**

- fixed shadow registry 现从 58 个 case 扩到 59 个 case，新增：
  - `legacy_next_open_settlement_lag_two_day_carry_divergence`
- shadow case contract 这轮补了最小 case-level settlement-lag 配置：
  - `ShadowCase.sell_cash_settlement_lag`
  - case manifest `input_summary.sell_cash_settlement_lag`
  - V2 `RunSpec.sell_cash_settlement_lag` 透传
- settlement-lag two-day carry case 现冻结：
  - `portfolio_shape = single_symbol_settlement_lag_runtime`
  - `trade_pattern = settlement_lag_two_day_carry`
  - `cash_shape = settlement_lag_two_day_carry`
  - V2 `fills[1].metadata.pending_proceeds_after = 120.0`
  - V2 `ledger[2].cash = 0.0`
  - V2 `ledger[2].pending_proceeds = 120.0`
  - V2 `ledger[2].available_cash = 0.0`
  - V2 `ledger[2].buying_power = 120.0`
  - V2 `ledger[3].pending_proceeds = 120.0`
  - V2 `ledger[4].cash = 120.0`
  - V2 `ledger[4].pending_proceeds = 0.0`
  - V1 在相同切片上仍表现为 immediate settled cash
  - 该 case 现显式证明：同一个 execution-parity round-trip slice 可以在多个中间 ledger row 上持续 cash-state divergence，并在更晚 settlement 日重新收敛
- replace-gate assessment 这轮同步收口为：
  - suite-wide `ledger.cash` parity 继续 deferred
  - 当前 fixed evidence 已不再只有 run-end split，也开始覆盖 carry + convergence 这条更一般的 ledger-runtime 路径
  - 当前更高收益的顺序，仍是继续用 case-local fixed evidence 把 portfolio / ledger runtime split 逐条冻结，而不是仓促把 `cash` 直接提升为全局 parity 合同
- repo-local fixed shadow runner 这轮未新增 V1 bridge helper：
  - V1 仍保留 immediate settled-cash 口径
  - 新增的是 shadow case-level settlement-lag 透传与 evidence-check contract
  - 说明 current structured ledger + intentional-divergence evidence contract 已足以承载这条 carry + convergence blind spot
- suite manifest 聚合结果现已更新为：
  - `case_count = 59`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 17`
  - intentional-divergence coverage 现已同时覆盖 single-symbol run-end `pending_proceeds` carry、multi-symbol same-day proceeds run-end cash split、settlement-lag two-day carry + later settlement convergence、buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_settlement_lag_runtime
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `5 passed, 64 deselected, 138 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `69 passed, 138 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `231 passed, 462 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.13s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_settlement_lag_runtime` -> 全 59 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结 run-end cash split，也开始冻结 settlement-lag carry 跨多个 ledger row 持续存在、随后再 settlement convergence 的路径
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 portfolio / ledger runtime blind spot 或真实 shadow diff 暴露的新 contract gap，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-11 - shadow portfolio settlement-lag runtime blind spot follow-up

**完成内容**

- fixed shadow registry 现从 59 个 case 扩到 60 个 case，新增：
  - `legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence`
- multi-symbol same-day proceeds settlement-lag runtime case 现冻结：
  - `portfolio_shape = multi_symbol_topn_rotation`
  - `trade_pattern = same_day_proceeds_settlement_lag_runtime`
  - `cash_shape = same_day_proceeds_settlement_lag_runtime`
  - `sell_cash_settlement_lag = 2`
  - V2 `fills[2].metadata.pending_proceeds_before = 1000.0`
  - V2 `fills[2].metadata.buying_power_before = 1000.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1200.0`
  - V2 `ledger[3].cash = 0.0`
  - V2 `ledger[3].pending_proceeds = 1200.0`
  - V2 `ledger[4].pending_proceeds = 1200.0`
  - V2 `ledger[4].available_cash = 0.0`
  - V2 `ledger[4].buying_power = 1200.0`
  - V2 `ledger[5].cash = 1200.0`
  - V2 `ledger[5].pending_proceeds = 0.0`
  - V1 在同一切片上则会在 carry window 中持续表现为 immediate settled cash
  - 该 case 现显式证明：同一个 multi-symbol same-day proceeds rotation slice 可以在 `summary / curve / orders / fills` 与 final end-state 都重新对齐时，仍在中间 ledger rows 上持续表现为 portfolio-level cash-runtime divergence
- replace-gate assessment 这轮同步收口为：
  - suite-wide `ledger.cash` parity 继续 deferred
  - current fixed evidence 已不再只是 run-end split，也不只是 single-symbol carry + convergence，而开始覆盖 portfolio-level intermediate divergence + final convergence
  - 当前更高收益的顺序，仍是继续用 case-local fixed evidence 把 portfolio / ledger runtime split 逐条冻结，而不是仓促把 `cash` 直接提升为全局 parity 合同
- repo-local fixed shadow runner 这轮未新增 bridge helper：
  - 继续沿用现有 `ShadowCase.sell_cash_settlement_lag` 透传
  - 继续沿用 current structured ledger + intentional-divergence evidence contract
  - 说明现有 shadow contract 已足以承载这条 portfolio settlement-lag runtime blind spot
- suite manifest 聚合结果现已更新为：
  - `case_count = 60`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 18`
  - intentional-divergence coverage 现已同时覆盖 single-symbol run-end `pending_proceeds` carry、multi-symbol same-day proceeds run-end cash split、single-symbol settlement-lag two-day carry + later settlement convergence、portfolio same-day proceeds settlement-lag runtime divergence + final convergence、buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settlement_lag_runtime
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `7 passed, 63 deselected, 140 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `70 passed, 140 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `232 passed, 464 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.16s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settlement_lag_runtime` -> 全 60 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只在 single-symbol frame 上冻结 settlement-lag carry，也开始在真实 portfolio rotation slice 上冻结 intermediate divergence + final settlement convergence
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 portfolio / ledger runtime blind spot 或真实 shadow diff 暴露的新 contract gap，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-11 - shadow portfolio settlement-mix runtime blind spot follow-up

**完成内容**

- fixed shadow registry 现从 60 个 case 扩到 61 个 case，新增：
  - `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence`
- multi-symbol same-day proceeds partial-reuse settlement-mix case 现冻结：
  - `portfolio_shape = multi_symbol_topn_rotation`
  - `trade_pattern = same_day_proceeds_partial_reuse_settlement_mix`
  - `cash_shape = same_day_proceeds_partial_reuse_settlement_mix`
  - `sell_cash_settlement_lag = 2`
  - V2 `fills[2].metadata.pending_proceeds_before = 1000.0`
  - V2 `fills[2].metadata.buying_power_before = 1000.0`
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_before = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1090.0`
  - V2 `ledger[4].cash = 100.0`
  - V2 `ledger[4].pending_proceeds = 990.0`
  - V2 `ledger[4].available_cash = 100.0`
  - V2 `ledger[4].buying_power = 1090.0`
  - V2 `ledger[5].cash = 1090.0`
  - V2 `ledger[5].pending_proceeds = 0.0`
  - V1 在同一切片上则会把 mixed row 直接表现为 fully settled cash
  - 该 case 现显式证明：同一个 multi-symbol same-day proceeds rotation slice 可以在 `summary / curve / orders / fills` 与 final end-state 都重新对齐时，仍在中间 ledger row 上表现为 mixed `cash + pending_proceeds` runtime divergence
- replace-gate assessment 这轮同步收口为：
  - suite-wide `ledger.cash` parity 继续 deferred
  - current fixed evidence 已不再只覆盖 pure pending carry，也开始覆盖 staggered settlement 下的 mixed settled-cash + pending-proceeds split
  - 当前更高收益的顺序，仍是继续用 case-local fixed evidence 把 portfolio / ledger runtime split 逐条冻结，而不是仓促把 `cash` 直接提升为全局 parity 合同
- repo-local fixed shadow runner 这轮未新增 bridge helper：
  - 继续沿用现有 `ShadowCase.sell_cash_settlement_lag` 透传
  - 继续沿用 current structured ledger + intentional-divergence evidence contract
  - 说明现有 shadow contract 已足以承载这条 portfolio settlement-mix runtime blind spot
- suite manifest 聚合结果现已更新为：
  - `case_count = 61`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 19`
  - intentional-divergence coverage 现已同时覆盖 single-symbol run-end `pending_proceeds` carry、multi-symbol same-day proceeds run-end cash split、single-symbol settlement-lag two-day carry + later settlement convergence、portfolio same-day proceeds settlement-lag runtime divergence + final convergence、portfolio partial-reuse settlement-mix divergence + final convergence、buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settlement_mix_runtime
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `8 passed, 63 deselected, 142 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `71 passed, 142 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `233 passed, 466 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.27s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settlement_mix_runtime` -> 全 61 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只在 portfolio slice 上冻结 pure pending carry，也开始冻结 staggered settlement 下的 mixed `cash + pending_proceeds` runtime split
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 portfolio / ledger runtime blind spot 或真实 shadow diff 暴露的新 contract gap，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-11 - shadow portfolio mixed-source reentry blind spot follow-up

**完成内容**

- fixed shadow registry 现从 61 个 case 扩到 62 个 case，新增：
  - `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
- multi-symbol same-day proceeds partial-reuse mixed-source reentry case 现冻结：
  - `portfolio_shape = multi_symbol_topn_rotation`
  - `trade_pattern = same_day_proceeds_partial_reuse_mixed_source_reentry`
  - `cash_shape = same_day_proceeds_partial_reuse_mixed_source_reentry`
  - `sell_cash_settlement_lag = 2`
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1090.0`
  - V2 `fills[4].metadata.settled_cash_before = 100.0`
  - V2 `fills[4].metadata.available_cash_before = 100.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 990.0`
  - V2 `fills[4].metadata.buying_power_before = 1090.0`
  - V2 `fills[4].metadata.settled_cash_after = 0.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 1090.0`
  - V2 `ledger[7].cash = 1090.0`
  - V2 `ledger[7].pending_proceeds = 0.0`
  - V1 在同一切片上则不会显式暴露这条 fill-time funding path，而是继续把 later re-entry 看成普通 settled-cash 再买入
  - 该 case 现显式证明：同一个 multi-symbol same-day proceeds partial-reuse slice 即使在 post-fill end-state 上重新看起来与 V1 对齐，V2 仍会在更晚的买单前暴露 `settled_cash + pending_proceeds` 的 mixed funding source
- replace-gate assessment 这轮同步收口为：
  - suite-wide `ledger.cash` parity 继续 deferred
  - current fixed evidence 已不再只覆盖 static mixed row，也开始覆盖后续买单真实消费 mixed funding source 的 fill-time path
  - 当前更高收益的顺序，仍是继续用 case-local fixed evidence 把 portfolio / ledger runtime split 与 funding-path divergence 逐条冻结，而不是仓促把 `cash` 直接提升为全局 parity 合同
- repo-local fixed shadow runner 这轮未新增 bridge helper：
  - 继续沿用现有 `ShadowCase.sell_cash_settlement_lag` 透传
  - 继续沿用 current structured fills / ledger / intentional-divergence evidence contract
  - 说明现有 shadow contract 已足以承载这条 portfolio mixed-source reentry runtime blind spot
- suite manifest 聚合结果现已更新为：
  - `case_count = 62`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 20`
  - intentional-divergence coverage 现已同时覆盖 single-symbol run-end `pending_proceeds` carry、multi-symbol same-day proceeds run-end cash split、single-symbol settlement-lag two-day carry + later settlement convergence、portfolio same-day proceeds settlement-lag runtime divergence + final convergence、portfolio partial-reuse settlement-mix divergence + final convergence、portfolio partial-reuse mixed-source reentry divergence + final convergence、buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_mixed_source_reentry
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `9 passed, 63 deselected, 144 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `72 passed, 144 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `234 passed, 468 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.21s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_mixed_source_reentry` -> 全 62 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只在 portfolio slice 上冻结 static mixed `cash + pending_proceeds` row，也开始冻结后续买单真实消费 mixed funding source 的 fill-time divergence
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 portfolio / funding-path runtime blind spot 或真实 shadow diff 暴露的新 contract gap，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-11 - shadow pending-bucket-order blind spot follow-up

**完成内容**

- fixed shadow registry 现从 62 个 case 扩到 63 个 case，新增：
  - `legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence`
- multi-symbol same-day proceeds pending-bucket-order case 现冻结：
  - `portfolio_shape = multi_symbol_topn_rotation`
  - `trade_pattern = same_day_proceeds_pending_bucket_order`
  - `cash_shape = same_day_proceeds_pending_bucket_order`
  - `sell_cash_settlement_lag = 2`
  - V2 `fills[2].metadata.pending_proceeds_before = 1000.0`
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_before = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1090.0`
  - V2 `fills[4].metadata.settled_cash_before = 0.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 1090.0`
  - V2 `fills[4].metadata.buying_power_before = 1090.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 90.0`
  - V2 `ledger[4].cash = 0.0`
  - V2 `ledger[4].pending_proceeds = 90.0`
  - V2 `fills[5].metadata.settled_cash_before = 90.0`
  - V2 `fills[5].metadata.pending_proceeds_before = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 1000.0`
  - V2 `ledger[7].cash = 1090.0`
  - V2 `ledger[7].pending_proceeds = 0.0`
  - 该 case 现显式证明：即使 later buy 前的 aggregate `buying_power` 与 `pending_proceeds` total 看起来仍然正确，V2 也必须先消费更早 release 的 pending bucket，否则后续 settlement-day `cash` timing 就会分叉
- replace-gate assessment 这轮同步收口为：
  - suite-wide `ledger.cash` parity 继续 deferred
  - current fixed evidence 已不再只覆盖 mixed funding source 是否会被后续买单消费，也开始覆盖 stacked pending buckets 是否按 release-date 正确被消费
  - 当前更高收益的顺序，仍是继续用 case-local fixed evidence 把 portfolio / funding-path / later-settlement timing blind spot 逐条冻结，而不是仓促把 `pending_proceeds` 或 `cash` 提升为无条件全局 parity 合同
- repo-local fixed shadow runner 这轮未新增 bridge helper：
  - 继续沿用现有 `ShadowCase.sell_cash_settlement_lag` 透传
  - 继续沿用 current structured fill/ledger + intentional-divergence evidence contract
  - 说明现有 shadow contract 已足以承载这条 portfolio pending-bucket-order runtime blind spot
- suite manifest 聚合结果现已更新为：
  - `case_count = 63`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 21`
  - intentional-divergence coverage 现已同时覆盖 single-symbol run-end `pending_proceeds` carry、multi-symbol same-day proceeds run-end cash split、single-symbol settlement-lag two-day carry + later settlement convergence、portfolio same-day proceeds settlement-lag runtime divergence + final convergence、portfolio partial-reuse settlement-mix divergence + final convergence、portfolio partial-reuse mixed-source reentry divergence + final convergence、portfolio partial-reuse pending-bucket-order divergence + final convergence、buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_pending_bucket_order
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `10 passed, 63 deselected, 146 warnings in 21.71s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `73 passed, 146 warnings in 38.59s`
- `python -m pytest projects/engine_v2/tests -q` -> `235 passed, 470 warnings in 45.38s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.15s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_pending_bucket_order` -> 全 63 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只在 portfolio slice 上冻结“后续买单会不会消费 mixed funding source”，也开始冻结“stacked pending buckets 会不会按正确 release-order 被消费，以及这会不会改变后续 settlement-day cash timing”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 portfolio / funding-path / cash-release-order blind spot 或真实 shadow diff 暴露的新 contract gap，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合

### 2026-04-11 - shadow settled-cash-precedence blind spot follow-up

**完成内容**

- fixed shadow registry 现从 63 个 case 扩到 64 个 case，新增：
  - `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
- multi-symbol same-day proceeds partial-reuse settled-cash-precedence case 现冻结：
  - `portfolio_shape = multi_symbol_topn_rotation`
  - `trade_pattern = same_day_proceeds_partial_reuse_settled_cash_precedence`
  - `cash_shape = same_day_proceeds_partial_reuse_settled_cash_precedence`
  - `sell_cash_settlement_lag = 2`
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1090.0`
  - V2 `fills[4].metadata.settled_cash_before = 100.0`
  - V2 `fills[4].metadata.available_cash_before = 100.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 990.0`
  - V2 `fills[4].metadata.buying_power_before = 1090.0`
  - V2 `fills[4].metadata.settled_cash_after = 0.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 490.0`
  - V2 `ledger[4].cash = 0.0`
  - V2 `ledger[4].pending_proceeds = 490.0`
  - V2 `fills[5].metadata.settled_cash_before = 490.0`
  - V2 `fills[5].metadata.pending_proceeds_before = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 600.0`
  - V2 `ledger[5].cash = 490.0`
  - V2 `ledger[5].pending_proceeds = 600.0`
  - V2 `ledger[7].cash = 1090.0`
  - V2 `ledger[7].pending_proceeds = 0.0`
  - 该 case 现显式证明：即使 later buy 前的 aggregate `buying_power` 与 final end-state 重新看起来都和 V1 对齐，V2 仍必须先消费 `settled_cash`、再保留较新的 `pending_proceeds`，否则后续 funding shape 与 settlement path 都会分叉
- replace-gate assessment 这轮同步收口为：
  - current fixed evidence 已不再只覆盖 mixed funding source 会不会被 later buy 消费、多个 pending buckets 会不会按 `release_date` 被消费，也开始覆盖 partial mixed-source buy 会不会先消费 `settled_cash`
  - suite-wide `ledger.cash` parity 仍继续 deferred
  - 当前更高收益的后续顺序，已从“补 cash-source precedence”转向“补更一般的 same-day multi-order funding chain / broader portfolio runtime matrix”
- repo-local fixed shadow runner 这轮未新增 bridge helper：
  - 继续沿用现有 `ShadowCase.sell_cash_settlement_lag` 透传
  - 继续沿用 current structured fill/ledger + intentional-divergence evidence contract
  - 说明现有 shadow contract 已足以承载这条 portfolio settled-cash-precedence runtime blind spot
- suite manifest 聚合结果现已更新为：
  - `case_count = 64`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 22`
  - intentional-divergence coverage 现已同时覆盖 single-symbol run-end `pending_proceeds` carry、multi-symbol same-day proceeds run-end cash split、single-symbol settlement-lag two-day carry + later settlement convergence、portfolio same-day proceeds settlement-lag runtime divergence + final convergence、portfolio partial-reuse settlement-mix divergence + final convergence、portfolio partial-reuse mixed-source reentry divergence + final convergence、portfolio partial-reuse settled-cash-precedence divergence + final convergence、portfolio partial-reuse pending-bucket-order divergence + final convergence、buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settled_cash_precedence
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `11 passed, 63 deselected, 148 warnings in 24.01s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `74 passed, 148 warnings in 38.96s`
- `python -m pytest projects/engine_v2/tests -q` -> `236 passed, 472 warnings in 40.39s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.12s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settled_cash_precedence` -> 全 64 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只在 portfolio slice 上冻结“mixed funding source 会不会被 later buy 消费”与“stacked pending buckets 会不会按 release-order 被消费”，也开始冻结“partial mixed-source buy 会不会先消费 `settled_cash`，并把余下 `pending_proceeds` 留给后续 settlement path”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 portfolio / funding-path runtime blind spot 或真实 shadow diff 暴露的新 contract gap，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合

### 2026-04-11 - shadow same-day multi-order funding-chain blind spot follow-up

**完成内容**

- fixed shadow registry 现从 64 个 case 扩到 65 个 case，新增：
  - `legacy_next_open_multi_order_same_day_funding_chain_divergence`
- same-day multi-order funding-chain case 现冻结：
  - `portfolio_shape = multi_order_same_day_funding_chain`
  - `trade_pattern = same_day_multi_order_funding_chain`
  - `cash_shape = same_day_multi_order_funding_chain`
  - `sell_cash_settlement_lag = 2`
  - V2 `fills[2].metadata.pending_proceeds_before = 1000.0`
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_before = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1090.0`
  - V2 `fills[4].metadata.settled_cash_before = 100.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 990.0`
  - V2 `fills[4].metadata.buying_power_before = 1090.0`
  - V2 `fills[4].metadata.settled_cash_after = 0.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 490.0`
  - V2 `fills[5].metadata.settled_cash_before = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_before = 490.0`
  - V2 `fills[5].metadata.buying_power_before = 490.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 90.0`
  - V2 `ledger[4].cash = 0.0`
  - V2 `ledger[4].pending_proceeds = 90.0`
  - V2 `ledger[4].buying_power = 90.0`
  - V2 `fills[6].metadata.settled_cash_before = 90.0`
  - V2 `fills[6].metadata.pending_proceeds_after = 600.0`
  - V2 `fills[7].metadata.pending_proceeds_before = 600.0`
  - V2 `fills[7].metadata.buying_power_before = 690.0`
  - V2 `fills[7].metadata.pending_proceeds_after = 1000.0`
  - V2 `ledger[5].cash = 90.0`
  - V2 `ledger[5].pending_proceeds = 1000.0`
  - V2 `ledger[7].cash = 1090.0`
  - V2 `ledger[7].pending_proceeds = 0.0`
  - 该 case 现显式证明：第一笔 later buy 已按 `settled_cash -> pending_proceeds` 改写 funding state 后，第二笔同日更晚 buy 也必须继承这个中间态；只看 aggregate `buying_power` 或最终 end-state 仍不足以判断 funding chain continuity 是否正确
- replace-gate assessment 这轮同步收口为：
  - current fixed evidence 已不再只覆盖 mixed funding source 会不会被 later buy 消费、multiple pending buckets 会不会按 `release_date` 被消费、partial mixed-source buy 会不会先消费 `settled_cash`
  - 也开始覆盖同一 execution day 上第二个更晚 order 会不会继承前序 order 已改写后的 funding state
  - 当前更高收益的后续顺序，已从“补 same-day multi-order funding chain”转向“补更一般 portfolio / execution runtime matrix 或真实 shadow diff 暴露的新 contract gap”
- repo-local fixed shadow runner 这轮未新增 bridge helper：
  - 继续沿用 `ShadowCase.sell_cash_settlement_lag` 透传
  - 继续沿用 current structured fill/ledger + intentional-divergence evidence contract
  - 说明现有 shadow contract 已足以承载这条 same-day multi-order funding-chain runtime blind spot
- suite manifest 聚合结果现已更新为：
  - `case_count = 65`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 23`
  - `intentional_divergence_reason_counts.same_day_multi_order_funding_chain = 1`
  - intentional-divergence coverage 现已同时覆盖 single-symbol run-end `pending_proceeds` carry、multi-symbol same-day proceeds run-end cash split、single-symbol settlement-lag two-day carry + later settlement convergence、portfolio same-day proceeds settlement-lag runtime divergence + final convergence、portfolio partial-reuse settlement-mix divergence + final convergence、portfolio partial-reuse mixed-source reentry divergence + final convergence、portfolio partial-reuse settled-cash-precedence divergence + final convergence、same-day multi-order funding-chain divergence + final convergence、portfolio partial-reuse pending-bucket-order divergence + final convergence、buy/sell-side open-only liquidity / rejection、buy/sell-side depth-driven orderbook divergence，以及 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` 的 order-type / TIF runtime

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_same_day_multi_order_funding_chain
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `11 passed, 64 deselected, 150 warnings in 25.36s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `75 passed, 150 warnings in 42.53s`
- `python -m pytest projects/engine_v2/tests -q` -> `237 passed, 474 warnings in 40.67s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.10s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_same_day_multi_order_funding_chain` -> 全 65 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只在 portfolio slice 上冻结“later buy 会不会消费 mixed funding source”“pending buckets 会不会按 release-order 被消费”“partial mixed-source buy 会不会先消费 settled cash”，也开始冻结“同日第二个更晚 buy 会不会继承前序 buy 已改写后的 funding state”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 portfolio / execution runtime matrix blind spot 或真实 shadow diff 暴露的新 contract gap，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-11 - shadow portfolio top_n funding-chain blind spot follow-up

**完成内容**

- fixed shadow registry 现从 65 个 case 扩到 66 个 case，新增：
  - `legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence`
- portfolio top_n same-day funding-chain case 现冻结：
  - `portfolio_shape = multi_symbol_topn_same_day_funding_chain`
  - `trade_pattern = topn_same_day_multi_order_funding_chain`
  - `cash_shape = topn_same_day_multi_order_funding_chain`
  - `sell_cash_settlement_lag = 2`
  - V2 `fills[2].metadata.pending_proceeds_before = 1000.0`
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_before = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1090.0`
  - V2 `fills[4].metadata.settled_cash_before = 100.0`
  - V2 `fills[4].metadata.available_cash_before = 100.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 990.0`
  - V2 `fills[4].metadata.buying_power_before = 1090.0`
  - V2 `fills[4].metadata.settled_cash_after = 0.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 590.0`
  - V2 `fills[5].metadata.settled_cash_before = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_before = 590.0`
  - V2 `fills[5].metadata.buying_power_before = 590.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 90.0`
  - V2 `ledger[4].cash = 0.0`
  - V2 `ledger[4].pending_proceeds = 90.0`
  - V2 `ledger[4].buying_power = 90.0`
  - V2 `ledger[5].cash = 90.0`
  - V2 `ledger[5].pending_proceeds = 1000.0`
  - V2 `ledger[7].cash = 1090.0`
  - V2 `ledger[7].pending_proceeds = 0.0`
  - 该 case 现显式证明：fixed-order same-day funding-chain continuity 已成立，不代表真实 `TopNEqualWeightPortfolioPolicy` 生成路径也天然成立；第二笔 policy-generated 同日 later buy 仍必须继承第一笔 buy 已改写后的 funding state，否则中间 funding shape 会分叉
- replace-gate assessment 这轮同步收口为：
  - current fixed evidence 已不再只覆盖 fixed-order same-day funding-chain continuity
  - 也开始覆盖真实 `TopNEqualWeightPortfolioPolicy` 生成路径上的第二笔同日 later buy 是否继承前序 buy 已改写后的 funding state
  - 当前更高收益的后续顺序，已从“补 portfolio top_n funding chain”继续转向“补更一般 portfolio / execution runtime matrix 或真实 shadow diff 暴露的新 contract gap”
- repo-local fixed shadow runner 这轮未新增 bridge helper：
  - 继续沿用 `ShadowCase.sell_cash_settlement_lag` 透传
  - 继续沿用 current structured fill/ledger + intentional-divergence evidence contract
  - 说明现有 shadow contract 已足以承载这条 real portfolio top_n funding-chain blind spot
- suite manifest 聚合结果现已更新为：
  - `case_count = 66`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 24`
  - `intentional_divergence_reason_counts.topn_same_day_multi_order_funding_chain = 1`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "registry_is_stable or summarizes_coverage_contract or topn_same_day_funding_chain or same_day_multi_order_funding_chain"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_topn_funding_chain
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "registry_is_stable or summarizes_coverage_contract or topn_same_day_funding_chain or same_day_multi_order_funding_chain"` -> `3 passed, 73 deselected, 152 warnings in 20.99s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `76 passed, 152 warnings in 40.73s`
- `python -m pytest projects/engine_v2/tests -q` -> `238 passed, 476 warnings in 41.16s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.10s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_topn_funding_chain` -> 全 66 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只在 portfolio slice 上冻结“later buy 会不会消费 mixed funding source”“pending buckets 会不会按 release-order 被消费”“partial mixed-source buy 会不会先消费 settled cash”“同日第二个更晚 buy 会不会继承前序 buy 已改写后的 funding state”，也开始冻结“真实 `TopNEqualWeightPortfolioPolicy` 生成路径上的第二笔同日 later buy 会不会继承前序 buy 已改写后的 funding state”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 portfolio / execution runtime matrix blind spot 或真实 shadow diff 暴露的新 contract gap，而不是继续机械扩写已相对密集的 terminal target-resolution 局部组合


### 2026-04-12 - shadow legacy trade_function input blind spot follow-up

**完成内容**

- fixed shadow registry 现从 66 个 case 扩到 67 个 case，新增：
  - `legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence`
- shadow harness 现补上最小 legacy `trade_function(df)` 输入支持：
  - `ShadowCase` 新增 `legacy_trade_function`
  - V1 broker bridge 与 V2 request 现共用 adapter-aware signal helper
  - manifest 现显式冻结 `signal_input_mode` / `raw_signal_count` / `signal_count`
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 8`
  - raw frame 不再预写 `direction/score`，而是由 per-symbol legacy `trade_function(df)` 输出信号后，经 `LegacySignalAdapter` 注入 fallback symbol 并驱动 V1/V2
  - V2 `fills[4].metadata.settled_cash_before = 100.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 990.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 590.0`
  - V2 `fills[5].metadata.settled_cash_before = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_before = 590.0`
  - V2 `fills[5].metadata.buying_power_before = 590.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 90.0`
  - V2 `ledger[4].cash = 0.0`
  - V2 `ledger[4].pending_proceeds = 90.0`
  - V2 `ledger[7].cash = 1090.0`
  - V2 `ledger[7].pending_proceeds = 0.0`
- repo-local V1 broker bridge 这轮新增最小 broker 专用 overlay helper：
  - broker 所吃的 `price_frames` 不再依赖 raw frame 预写 `direction/score`
  - 而是回投 adapter-generated effective signals
  - 因此同一 funding-chain blind spot 现能在真实 legacy 输入路径下继续稳定暴露
- suite manifest 聚合结果现已更新为：
  - `case_count = 67`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 25`
  - `intentional_divergence_reason_counts.topn_same_day_multi_order_funding_chain = 2`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or topn_same_day_funding_chain or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_input
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or topn_same_day_funding_chain or registry_is_stable or summarizes_coverage_contract"` -> `4 passed, 73 deselected, 154 warnings in 22.55s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `77 passed, 154 warnings in 44.12s`
- `python -m pytest projects/engine_v2/tests -q` -> `239 passed, 478 warnings in 44.61s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.12s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_input` -> 全 67 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结“policy-generated top_n second buy 会不会继承前序 buy 已改写后的 funding state”，也开始冻结“即使输入来自真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 路径，这条 blind spot 是否仍稳定成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理更一般 portfolio / execution runtime matrix blind spot 或真实 shadow diff 暴露的新 contract gap，而不是提前滑向主项目 adapter / IO 接入


### 2026-04-12 - shadow legacy trade_function pending-bucket-order blind spot follow-up

**完成内容**

- fixed shadow registry 现从 67 个 case 扩到 68 个 case，新增：
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence`
- shadow harness 这轮把 legacy `trade_function(df)` 输入 clone path 收口成共享 helper：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - 既有 `legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence` 也已改为复用同一路径
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 6`
  - raw frame 不再预写 `direction/score`，而是由 per-symbol legacy `trade_function(df)` 输出信号后，经 `LegacySignalAdapter` 注入 fallback symbol 并驱动 V1/V2
  - V2 `fills[2].metadata.pending_proceeds_before = 1000.0`
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_before = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1090.0`
  - V2 `fills[4].metadata.settled_cash_before = 0.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 1090.0`
  - V2 `fills[4].metadata.buying_power_before = 1090.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 90.0`
  - V2 `ledger[4].cash = 0.0`
  - V2 `ledger[4].pending_proceeds = 90.0`
  - V2 `fills[5].metadata.settled_cash_before = 90.0`
  - V2 `fills[5].metadata.pending_proceeds_before = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 1000.0`
  - V2 `ledger[7].cash = 1090.0`
  - V2 `ledger[7].pending_proceeds = 0.0`
  - 该 case 现显式证明：即使真实 legacy adapter 输入会重建 effective signals、而 later buy 面前又堆叠了多个 pending buckets，V2 仍必须先消费更早 release 的 bucket；只看 aggregate `buying_power` 或最终 end-state，仍不足以判断 release-order blind spot 是否正确
- suite manifest 聚合结果现已更新为：
  - `case_count = 68`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 26`
  - `intentional_divergence_reason_counts.same_day_proceeds_pending_bucket_order = 2`
- repo-local fixed shadow runner 这轮未再新增 broker overlay helper：
  - 继续复用既有 structured fill/ledger + intentional-divergence evidence contract
  - 继续沿用 `ShadowCase.sell_cash_settlement_lag` 透传
  - 只把 legacy trade_function input clone path 收口成共享 helper，并让 top_n funding-chain 与 pending-bucket-order 两条 legacy adapter-generated blind spot 走同一条输入构造路径
  - 说明现有 shadow bridge contract 已足以承载更一般的 legacy adapter-generated pending-bucket-order blind spot

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_pending_bucket_order
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `78 passed, 156 warnings in 59.85s`
- `python -m pytest projects/engine_v2/tests -q` -> `240 passed, 480 warnings in 54.09s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.13s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_pending_bucket_order` -> 全 68 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy `trade_function(df)` 输入下的单一 top_n funding-chain blind spot 会不会成立”，也开始冻结“真实 legacy adapter 输入下 stacked pending buckets 的 release-date consumption-order blind spot 会不会仍稳定成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的更一般 runtime blind spot，或真实 shadow diff 暴露的新 contract gap，而不是提前滑向主项目 adapter / IO 接入


### 2026-04-12 - shadow legacy trade_function settled-cash-precedence blind spot follow-up

**完成内容**

- fixed shadow registry 现从 68 个 case 扩到 69 个 case，新增：
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
- shadow harness 这轮继续复用 legacy `trade_function(df)` 输入 clone path：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - 说明 pending-bucket-order 与 settled-cash-precedence 两条 legacy adapter-generated blind spot 已共享同一条输入构造路径
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 6`
  - raw frame 不再预写 `direction/score`，而是由 per-symbol legacy `trade_function(df)` 输出信号后，经 `LegacySignalAdapter` 注入 fallback symbol 并驱动 V1/V2
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1090.0`
  - V2 `fills[4].metadata.settled_cash_before = 100.0`
  - V2 `fills[4].metadata.available_cash_before = 100.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 990.0`
  - V2 `fills[4].metadata.buying_power_before = 1090.0`
  - V2 `fills[4].metadata.settled_cash_after = 0.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 490.0`
  - V2 `ledger[4].cash = 0.0`
  - V2 `ledger[4].pending_proceeds = 490.0`
  - V2 `fills[5].metadata.settled_cash_before = 490.0`
  - V2 `fills[5].metadata.pending_proceeds_before = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 600.0`
  - V2 `ledger[5].cash = 490.0`
  - V2 `ledger[5].pending_proceeds = 600.0`
  - V2 `ledger[7].cash = 1090.0`
  - V2 `ledger[7].pending_proceeds = 0.0`
  - 该 case 现显式证明：即使真实 legacy adapter 输入会重建 effective signals、later buy 面前同时存在 `settled_cash + pending_proceeds`，V2 仍必须先消费 `settled_cash`、再保留较新的 `pending_proceeds`；只看 aggregate `buying_power` 或最终 end-state，仍不足以判断 source-precedence blind spot 是否正确
- suite manifest 聚合结果现已更新为：
  - `case_count = 69`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 27`
  - `intentional_divergence_reason_counts.same_day_proceeds_partial_reuse_settled_cash_precedence = 2`
- repo-local fixed shadow runner 这轮未再新增 broker overlay helper：
  - 继续复用既有 structured fill/ledger + intentional-divergence evidence contract
  - 继续沿用 `ShadowCase.sell_cash_settlement_lag` 透传
  - 只把 legacy trade_function input clone path 继续复用到 settled-cash-precedence blind spot
  - 说明现有 shadow bridge contract 已足以承载更一般的 legacy adapter-generated settled-cash-precedence blind spot

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or settled_cash_precedence or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_settled_cash_precedence
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or settled_cash_precedence or registry_is_stable or summarizes_coverage_contract"` -> `6 passed, 73 deselected, 158 warnings in 26.05s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `79 passed, 158 warnings in 48.47s`
- `python -m pytest projects/engine_v2/tests -q` -> `241 passed, 482 warnings in 50.81s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.70s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_settled_cash_precedence` -> 全 69 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下 stacked pending buckets 的 release-date consumption-order blind spot 会不会成立”，也开始冻结“真实 legacy adapter 输入下 partial mixed-source buy 的 `settled_cash -> pending_proceeds` source-precedence blind spot 会不会仍稳定成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的更一般 runtime blind spot，或真实 shadow diff 暴露的新 contract gap，而不是提前滑向主项目 adapter / IO 接入


### 2026-04-12 - shadow legacy trade_function settlement-lag-runtime blind spot follow-up

**完成内容**

- fixed shadow registry 现从 69 个 case 扩到 70 个 case，新增：
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence`
- shadow harness 这轮继续复用 legacy `trade_function(df)` 输入 clone path：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - 说明 top_n funding-chain / pending-bucket-order / settled-cash-precedence / settlement-lag-runtime 四条 legacy adapter-generated blind spot 已共享同一条输入构造路径
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 4`
  - raw frame 不再预写 `direction/score`，而是由 per-symbol legacy `trade_function(df)` 输出信号后，经 `LegacySignalAdapter` 注入 fallback symbol 并驱动 V1/V2
  - V2 `fills[2].metadata.pending_proceeds_before = 1000.0`
  - V2 `fills[2].metadata.buying_power_before = 1000.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1200.0`
  - V2 `ledger[3].cash = 0.0`
  - V2 `ledger[3].pending_proceeds = 1200.0`
  - V2 `ledger[4].cash = 0.0`
  - V2 `ledger[4].pending_proceeds = 1200.0`
  - V2 `ledger[4].available_cash = 0.0`
  - V2 `ledger[4].buying_power = 1200.0`
  - V2 `ledger[5].cash = 1200.0`
  - V2 `ledger[5].pending_proceeds = 0.0`
  - 该 case 现显式证明：即使真实 legacy adapter 输入会重建 effective signals，V2 也仍必须把 final BBB sell proceeds 先留在 `pending_proceeds`，并在 carry window 继续暴露 `buying_power`，直到更晚 settlement 日才重新并回 `cash`；只看 final `end_equity` 或 earlier later-buy funding evidence，仍不足以判断更一般 portfolio cash-runtime blind spot 是否正确
- suite manifest 聚合结果现已更新为：
  - `case_count = 70`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 28`
  - `intentional_divergence_reason_counts.same_day_proceeds_settlement_lag_runtime = 2`
- repo-local fixed shadow runner 这轮未再新增 broker overlay helper：
  - 继续复用既有 structured fill/ledger + intentional-divergence evidence contract
  - 继续沿用 `ShadowCase.sell_cash_settlement_lag` 透传
  - 只把 legacy trade_function input clone path 继续复用到 settlement-lag-runtime blind spot
  - 说明现有 shadow bridge contract 已足以承载更一般的 legacy adapter-generated portfolio cash-runtime carry / convergence blind spot

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or settlement_lag_runtime or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_settlement_lag_runtime
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or settlement_lag_runtime or registry_is_stable or summarizes_coverage_contract"` -> `7 passed, 73 deselected, 160 warnings in 24.63s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `80 passed, 160 warnings in 46.21s`
- `python -m pytest projects/engine_v2/tests -q` -> `242 passed, 484 warnings in 46.95s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.11s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_settlement_lag_runtime` -> 全 70 个 case `unexpected_diffs=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下 later buy 如何消费 mixed funding source”，也开始冻结“真实 legacy adapter 输入下 final sell proceeds 是否仍会跨中间 ledger rows 保留在 `pending_proceeds` 并在更晚 settlement 日重新 convergence”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的更一般 runtime blind spot，或真实 shadow diff 暴露的新 contract gap，而不是提前滑向主项目 adapter / IO 接入


### 2026-04-12 - shadow legacy trade_function settlement-mix-runtime blind spot follow-up

**完成内容**

- fixed shadow registry 现从 70 个 case 扩到 71 个 case，新增：
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence`
- shadow harness 这轮继续复用 legacy `trade_function(df)` 输入 clone path：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - 说明 top_n funding-chain / pending-bucket-order / settled-cash-precedence / settlement-lag-runtime / settlement-mix-runtime 五条 legacy adapter-generated blind spot 已共享同一条输入构造路径
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 4`
  - raw frame 不再预写 `direction/score`，而是由 per-symbol legacy `trade_function(df)` 输出信号后，经 `LegacySignalAdapter` 注入 fallback symbol 并驱动 V1/V2
  - V2 `fills[2].metadata.pending_proceeds_before = 1000.0`
  - V2 `fills[2].metadata.buying_power_before = 1000.0`
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_before = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1090.0`
  - V2 `ledger[4].cash = 100.0`
  - V2 `ledger[4].pending_proceeds = 990.0`
  - V2 `ledger[4].available_cash = 100.0`
  - V2 `ledger[4].buying_power = 1090.0`
  - V2 `ledger[5].cash = 1090.0`
  - V2 `ledger[5].pending_proceeds = 0.0`
  - 该 case 现显式证明：即使真实 legacy adapter 输入会重建 effective signals，V2 也仍必须在 partial-reuse 之后暴露 mixed `cash + pending_proceeds` intermediate row；只看 earlier funding-source precedence blind spot 或 later settlement convergence blind spot，仍不足以判断更一般 settlement-mix runtime blind spot 是否正确
- suite manifest 聚合结果现已更新为：
  - `case_count = 71`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 29`
  - `intentional_divergence_reason_counts.same_day_proceeds_partial_reuse_settlement_mix = 2`
- repo-local fixed shadow runner 这轮未再新增 broker overlay helper：
  - 继续复用既有 structured fill/ledger + intentional-divergence evidence contract
  - 继续沿用 `ShadowCase.sell_cash_settlement_lag` 透传
  - 只把 legacy trade_function input clone path 继续复用到 settlement-mix-runtime blind spot
  - 说明现有 shadow bridge contract 已足以承载更一般的 legacy adapter-generated mixed `cash + pending_proceeds` intermediate runtime blind spot

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or settlement_mix or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_settlement_mix_runtime
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or settlement_mix or registry_is_stable or summarizes_coverage_contract"` -> `8 passed, 73 deselected, 162 warnings in 37.24s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `81 passed, 162 warnings in 45.66s`
- `python -m pytest projects/engine_v2/tests -q` -> `243 passed, 486 warnings in 69.23s (0:01:09)`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.13s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_settlement_mix_runtime` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=71`、`comparison_status_counts.verified=71`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下 final sell proceeds 是否仍会跨中间 ledger rows 保留在 `pending_proceeds` 并在更晚 settlement 日重新 convergence”，也开始冻结“真实 legacy adapter 输入下 partial-reuse 之后的 intermediate mixed row 是否仍会稳定表现为 `cash>0 + pending_proceeds>0`”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的更一般 runtime blind spot，或真实 shadow diff 暴露的新 contract gap，而不是提前滑向主项目 adapter / IO 接入


### 2026-04-12 - shadow legacy trade_function mixed-source-reentry blind spot follow-up

**完成内容**

- fixed shadow registry 现从 71 个 case 扩到 72 个 case，新增：
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
- shadow harness 这轮继续复用 legacy `trade_function(df)` 输入 clone path：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - `_case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence()`
  - 说明 top_n funding-chain / pending-bucket-order / settled-cash-precedence / settlement-lag-runtime / settlement-mix-runtime / mixed-source-reentry 六条 legacy adapter-generated blind spot 已共享同一条输入构造路径
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 6`
  - raw frame 不再预写 `direction/score`，而是由 per-symbol legacy `trade_function(df)` 输出信号后，经 `LegacySignalAdapter` 注入 fallback symbol 并驱动 V1/V2
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1090.0`
  - V2 `fills[4].metadata.settled_cash_before = 100.0`
  - V2 `fills[4].metadata.available_cash_before = 100.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 990.0`
  - V2 `fills[4].metadata.buying_power_before = 1090.0`
  - V2 `fills[4].metadata.settled_cash_after = 0.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 1090.0`
  - V2 `ledger[7].cash = 1090.0`
  - V2 `ledger[7].pending_proceeds = 0.0`
  - 该 case 现显式证明：即使真实 legacy adapter 输入会重建 effective signals，V2 也仍必须在更晚 CCC buy 前同时暴露 `settled_cash + pending_proceeds + buying_power`，并在买后把 mixed funding source 一起消费到 `0 / 0`；只看 intermediate mixed row 或最终 end-state，仍不足以判断更一般 fill-time funding-path blind spot 是否正确
- suite manifest 聚合结果现已更新为：
  - `case_count = 72`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 30`
  - `intentional_divergence_reason_counts.same_day_proceeds_partial_reuse_mixed_source_reentry = 2`
- repo-local fixed shadow runner 这轮未再新增 broker overlay helper：
  - 继续复用既有 structured fill/ledger + intentional-divergence evidence contract
  - 继续沿用 `ShadowCase.sell_cash_settlement_lag` 透传
  - 继续复用 `_clone_shadow_case_with_legacy_trade_function_input(...)` 与 base mixed-source reentry case
  - 说明现有 shadow bridge contract 已足以承载更一般的 legacy adapter-generated fill-time mixed-source reentry blind spot

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or mixed_source_reentry or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_mixed_source_reentry
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or mixed_source_reentry or registry_is_stable or summarizes_coverage_contract"` -> `9 passed, 73 deselected, 164 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `82 passed, 164 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `244 passed, 488 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_mixed_source_reentry` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=72`、`comparison_status_counts.verified=72`、`comparison_type_counts.intentional_divergence=30`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下 partial-reuse 之后的 intermediate mixed row 会不会成立”，也开始冻结“真实 legacy adapter 输入下更晚 CCC buy 是否仍会真实消费 `settled_cash + pending_proceeds` 并稳定暴露组合 `buying_power`”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的更一般 runtime blind spot，或真实 shadow diff 暴露的新 contract gap，而不是提前滑向主项目 adapter / IO 接入

### 2026-04-13 - shadow legacy trade_function ask-spread cash-limit blind spot follow-up

**完成内容**

- fixed shadow registry 现从 72 个 case 扩到 73 个 case，新增：
  - `legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence`
- shadow harness 这轮继续复用 legacy `trade_function(df)` 输入 clone path：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - `_case_legacy_next_open_ask_spread_cash_limit_hold_divergence()`
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 1`
  - V1 `fills[0] = buy 5 @ 1.0`
  - V1 `summary.end_equity = 6.0`
  - V2 `fills[0].quantity = 4.0`
  - V2 `fills[0].price = 1.1`
  - V2 `fills[0].metadata.reference_price_source = ask_price_1`
  - V2 `fills[0].metadata.liquidity_pool = ask_depth`
  - V2 `fills[0].metadata.available_cash_before = 5.0`
  - V2 `fills[0].metadata.settled_cash_before = 5.0`
  - V2 `fills[0].metadata.pending_proceeds_before = 0.0`
  - V2 `fills[0].metadata.buying_power_before = 5.0`
  - V2 `fills[0].metadata.unfilled_quantity = 1.0`
  - V2 `rejections[0].reason_code = partial_fill_cash_limit`
  - V2 `rejections[0].metadata.filled_quantity = 4.0`
  - V2 `rejections[0].metadata.unfilled_quantity = 1.0`
- repo-local V1 shadow bridge 这轮补了一个关键边界修正：
  - 后续 sell bid-depth follow-up 又把这条边界正式细化为：single-symbol legacy trade_function 走“effective signal rebuild + old single-stock bridge”，multi-symbol legacy trade_function 才继续走 broker bridge
  - 这既修正了 single-symbol legacy trade_function case 错误退回 raw-frame single-stock bridge 的问题，也避免把旧单标的 `signal_close` 卖出语义粗暴改写成 broker `next_open` 语义
  - 也因此明确证明：single-symbol 与 multi-symbol 的真正分界不是 symbol count 本身，而是该 case 在重建 effective signal 后应保留哪条旧语义桥接路径
- suite manifest 聚合结果现已更新为：
  - `case_count = 73`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 31`
  - `intentional_divergence_reason_counts.ask_spread_cash_limit = 2`
  - `coverage_counts.trade_pattern.hold = 8`
  - `coverage_counts.cash_shape.cash_limit_partial_fill = 2`
  - `coverage_counts.portfolio_shape.single_symbol = 12`
  - `coverage_counts.orderbook_shape.ask_spread = 2`
- repo-local fixed shadow runner 这轮没有再新增更重的 bridge overlay helper：
  - 继续复用 `_clone_shadow_case_with_legacy_trade_function_input(...)` 与既有 base ask-spread case
  - 只修正 V1 case routing boundary，使 adapter-generated single-symbol execution-runtime blind spot 也回到 shared legacy rebuild path 上
  - 说明现有 shadow contract 已足以承载“legacy adapter 输入下 execution-runtime ask-side divergence”这条更一般 blind spot

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or ask_spread or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_ask_spread_cash_limit
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or ask_spread or registry_is_stable or summarizes_coverage_contract"` -> `10 passed, 73 deselected, 166 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `83 passed, 166 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `245 passed, 490 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_ask_spread_cash_limit` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=73`、`comparison_status_counts.verified=73`、`comparison_type_counts.intentional_divergence=31`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，临时输出目录后续已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下的 funding-path / settlement-path blind spot 会不会成立”，也开始冻结“真实 legacy adapter 输入下最小 single-symbol execution-runtime ask-spread cash-limit divergence 会不会成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的更一般 execution/runtime blind spot，而不是重复已经相对密集的 funding-path-only 证据

### 2026-04-13 - shadow legacy trade_function sell bid-depth blind spot follow-up

**完成内容**

- fixed shadow registry 现从 73 个 case 扩到 74 个 case，新增：
  - `legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence`
- shadow harness 这轮继续复用 legacy `trade_function(df)` 输入 clone path：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - `_case_legacy_next_open_sell_bid_depth_round_trip_divergence()`
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 2`
  - V1 `fills[0] = buy 10 @ 1.0`
  - V1 `fills[1] = sell 10 @ 1.5`
  - V1 `summary.end_equity = 15.0`
  - V2 `fills[1].price = 1.88`
  - V2 `fills[1].metadata.reference_price_source = bid_price_1`
  - V2 `fills[1].metadata.liquidity_pool = bid_depth`
  - V2 `fills[1].metadata.depth_level_count_consumed >= 2`
  - V2 `summary.end_equity = 18.8`
- repo-local V1 shadow bridge 这轮正式收口 single-symbol legacy trade_function 的语义边界：
  - `_run_v1_case()` 现分流为 `fixed_orders -> fixed-order bridge`、`multi_symbol -> broker bridge`、`single_symbol legacy trade_function -> effective signal rebuild + old single-stock bridge`
  - 这修正了 single-symbol round-trip case 被错误改写成 broker `sell_timing=next_open` 的问题；否则新增 trade_function sell-bid-depth case 会把 V1 卖出从 `2024-01-04 @ 1.5` 错误漂移到 `2024-01-05 @ 2.0`
- suite manifest 聚合结果现已更新为：
  - `case_count = 74`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 32`
  - `intentional_divergence_reason_counts.sell_bid_depth_vwap = 2`
  - `coverage_counts.trade_pattern.round_trip = 10`
  - `coverage_counts.cash_shape.full_fill = 49`
  - `coverage_counts.portfolio_shape.single_symbol = 13`
  - `coverage_counts.orderbook_shape.sell_bid_depth_vwap = 2`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or sell_bid_depth or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_sell_bid_depth
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or sell_bid_depth or registry_is_stable or summarizes_coverage_contract"` -> `11 passed, 73 deselected, 168 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `84 passed, 168 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `246 passed, 492 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_sell_bid_depth` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=74`、`comparison_status_counts.verified=74`、`comparison_type_counts.intentional_divergence=32`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，临时输出目录已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下的 buy-side execution blind spot 会不会成立”，也开始冻结“真实 legacy adapter 输入下最小 single-symbol sell-side bid-depth VWAP exit divergence 会不会成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的更一般 execution / portfolio runtime blind spot，而不是重复已经相对密集的 buy-side / funding-path 局部变体

### 2026-04-14 - shadow legacy trade_function sell volume-cap blind spot follow-up

**完成内容**

- fixed shadow registry 现从 74 个 case 扩到 75 个 case，新增：
  - `legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence`
- shadow harness 这轮继续复用 legacy `trade_function(df)` 输入 clone path：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - `_case_legacy_next_open_sell_volume_cap_round_trip_divergence()`
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 2`
  - V1 `fills[0] = buy 10 @ 1.0`
  - V1 `fills[1] = sell 10 @ 1.5`
  - V1 `summary.end_equity = 15.0`
  - V2 `fills[1] = sell 5 @ 2.0`
  - V2 `fills[1].metadata.reference_price_source = open`
  - V2 `fills[1].metadata.liquidity_pool = volume`
  - V2 `fills[1].metadata.bar_liquidity_before = 5.0`
  - V2 `rejections[0].reason_code = partial_fill_volume_cap`
  - V2 `rejections[0].metadata.filled_quantity = 5.0`
  - V2 `rejections[0].metadata.unfilled_quantity = 5.0`
  - V2 `summary.end_equity = 20.0`
- 这轮说明 single-symbol legacy trade_function 的 V1 bridge 边界在上一轮 sell bid-depth follow-up 收口后已经足够稳定：
  - 本轮未再改 `_run_v1_case()` 路由
  - 继续沿用“single-symbol legacy trade_function -> effective signal rebuild + old single-stock bridge”
  - 因而新增 sell-volume-cap case 可以直接冻结真正的 sell-side open-only liquidity-cap blind spot，而不会再被 bridge 噪声污染
- suite manifest 聚合结果现已更新为：
  - `case_count = 75`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 33`
  - `intentional_divergence_reason_counts.sell_open_only_volume_cap = 2`
  - `coverage_counts.trade_pattern.round_trip = 11`
  - `coverage_counts.cash_shape.full_fill = 50`
  - `coverage_counts.portfolio_shape.single_symbol = 14`
  - `coverage_counts.orderbook_shape.sell_open_only_volume_cap = 2`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "sell_volume_cap or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_sell_volume_cap
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "sell_volume_cap or registry_is_stable or summarizes_coverage_contract"` -> `5 passed, 81 deselected, 172 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `86 passed, 172 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `248 passed, 496 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_sell_volume_cap` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=75`、`comparison_status_counts.verified=75`、`comparison_type_counts.intentional_divergence=33`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，临时输出目录随后已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下的 sell-side price/depth blind spot 会不会成立”，也开始冻结“真实 legacy adapter 输入下最小 single-symbol sell-side open-only liquidity-cap partial-exit blind spot 会不会成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的更一般 execution / portfolio runtime blind spot，而不是重复已经相对密集的单标 execution 局部变体

### 2026-04-14 - shadow legacy trade_function sell zero-volume blind spot follow-up

**完成内容**

- fixed shadow registry 现从 75 个 case 扩到 76 个 case，新增：
  - `legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence`
- shadow harness 这轮继续复用 legacy `trade_function(df)` 输入 clone path：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - `_case_legacy_next_open_sell_zero_volume_round_trip_divergence()`
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 2`
  - V1 `fills[0] = buy 10 @ 1.0`
  - V1 `fills[1] = sell 10 @ 1.5`
  - V1 `summary.end_equity = 15.0`
  - V2 `fills = [buy 10 @ 1.0]`
  - V2 `rejections[0].reason_code = no_volume`
  - V2 `rejections[0].metadata.reference_price_source = open`
  - V2 `rejections[0].metadata.next_bar_trade_date = 2024-01-05`
  - V2 `rejections[0].metadata.blocking_reason_code = no_volume`
  - V2 `rejections[0].metadata.lineage_remaining_quantity_before = 10.0`
  - V2 `summary.end_equity = 20.0`
- 这轮说明 single-symbol legacy trade_function 的 V1 bridge 边界在前两轮 sell-side follow-up 收口后已经足够稳定：
  - 本轮未再改 `_run_v1_case()` 路由
  - 继续沿用“single-symbol legacy trade_function -> effective signal rebuild + old single-stock bridge”
  - 因而新增 sell-zero-volume case 可以直接冻结真正的 sell-side hard-rejection blind spot，而不会再被 bridge 噪声污染
- suite manifest 聚合结果现已更新为：
  - `case_count = 76`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 34`
  - `intentional_divergence_reason_counts.sell_zero_volume_rejection = 2`
  - `coverage_counts.trade_pattern.round_trip = 12`
  - `coverage_counts.cash_shape.full_fill = 51`
  - `coverage_counts.portfolio_shape.single_symbol = 15`
  - `coverage_counts.orderbook_shape.sell_zero_volume_open_only = 2`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or sell_zero_volume or zero_volume or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_sell_zero_volume
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or sell_zero_volume or zero_volume or registry_is_stable or summarizes_coverage_contract"` -> `16 passed, 71 deselected, 174 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `87 passed, 174 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `249 passed, 498 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_sell_zero_volume` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=76`、`comparison_status_counts.verified=76`、`comparison_type_counts.intentional_divergence=34`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，临时输出目录随后已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下的 sell-side partial-exit blind spot 会不会成立”，也开始冻结“真实 legacy adapter 输入下最小 single-symbol sell-side zero-volume hard-rejection blind spot 会不会成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的更一般 execution / portfolio runtime blind spot，而不是重复已经相对密集的单标 execution 局部变体

### 2026-04-14 - shadow legacy trade_function buy volume-cap blind spot follow-up

**完成内容**

- fixed shadow registry 现从 76 个 case 扩到 77 个 case，新增：
  - `legacy_next_open_trade_function_volume_cap_hold_divergence`
- shadow harness 这轮继续复用 legacy `trade_function(df)` 输入 clone path：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - `_case_legacy_next_open_volume_cap_hold_divergence()`
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 1`
  - V1 `fills[0] = buy 10 @ 1.0`
  - V1 `summary.end_equity = 20.0`
  - V2 `fills[0] = buy 5 @ 1.0`
  - V2 `fills[0].metadata.reference_price_source = open`
  - V2 `fills[0].metadata.liquidity_pool = volume`
  - V2 `fills[0].metadata.bar_liquidity_before = 5.0`
  - V2 `rejections[0].reason_code = partial_fill_volume_cap`
  - V2 `rejections[0].metadata.filled_quantity = 5.0`
  - V2 `rejections[0].metadata.unfilled_quantity = 5.0`
  - V2 `summary.end_equity = 15.0`
- 这轮说明 single-symbol legacy trade_function 的 V1 bridge 边界在 ask-spread / sell-side follow-up 收口后已经足够稳定：
  - 本轮未再改 `_run_v1_case()` 路由
  - 继续沿用“single-symbol legacy trade_function -> effective signal rebuild + old single-stock bridge”
  - 因而新增 buy-side volume-cap case 可以直接冻结真正的 buy-side liquidity-cap blind spot，而不会再被 bridge 噪声污染
- suite manifest 聚合结果现已更新为：
  - `case_count = 77`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 35`
  - `intentional_divergence_reason_counts.open_only_volume_cap = 2`
  - `coverage_counts.trade_pattern.hold = 9`
  - `coverage_counts.cash_shape.full_fill = 52`
  - `coverage_counts.portfolio_shape.single_symbol = 16`
  - `coverage_counts.orderbook_shape.open_only_volume_cap = 11`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or volume_cap or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_buy_volume_cap
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or volume_cap or registry_is_stable or summarizes_coverage_contract"` -> `18 passed, 70 deselected, 176 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `88 passed, 176 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `250 passed, 500 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_buy_volume_cap` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=77`、`comparison_status_counts.verified=77`、`comparison_type_counts.intentional_divergence=35`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，临时输出目录随后已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下的 buy-side ask-spread cash-limit blind spot 会不会成立”，也开始冻结“真实 legacy adapter 输入下最小 single-symbol buy-side open-only volume-cap partial-fill blind spot 会不会成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的 buy-side zero-volume 或更一般 runtime / portfolio blind spot，而不是重复已经相对密集的单标 execution 局部变体

### 2026-04-14 - shadow legacy trade_function buy zero-volume blind spot follow-up

**完成内容**

- fixed shadow registry 现从 77 个 case 扩到 78 个 case，新增：
  - `legacy_next_open_trade_function_zero_volume_hold_divergence`
- shadow harness 这轮继续复用 legacy `trade_function(df)` 输入 clone path：
  - `_shadow_legacy_trade_function_from_hints(frame)`
  - `_build_legacy_trade_function_shadow_frame(frame)`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - `_case_legacy_next_open_zero_volume_hold_divergence()`
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 1`
  - V1 `fills[0] = buy 1 @ 1.0`
  - V1 `summary.end_equity = 1.0`
  - V2 `fills = []`
  - V2 `rejections[0].reason_code = no_volume`
  - V2 `rejections[0].metadata.reference_price_source = open`
  - V2 `rejections[0].metadata.next_bar_trade_date = 2024-01-03`
  - V2 `rejections[0].metadata.blocking_reason_code = no_volume`
  - V2 `rejections[0].metadata.lineage_remaining_quantity_before = 1.0`
  - V2 `summary.end_equity = 1.0`
- 这轮说明 single-symbol legacy trade_function 的 V1 bridge 边界在 buy-side volume-cap follow-up 收口后已经足够稳定：
  - 本轮未再改 `_run_v1_case()` 路由
  - 继续沿用“single-symbol legacy trade_function -> effective signal rebuild + old single-stock bridge”
  - 因而新增 buy-side zero-volume case 可以直接冻结真正的 buy-side hard-rejection blind spot，而不会再被 bridge 噪声污染
- suite manifest 聚合结果现已更新为：
  - `case_count = 78`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 36`
  - `intentional_divergence_reason_counts.zero_volume_rejection = 2`
  - `coverage_counts.trade_pattern.hold = 10`
  - `coverage_counts.cash_shape.full_fill = 53`
  - `coverage_counts.portfolio_shape.single_symbol = 17`
  - `coverage_counts.orderbook_shape.zero_volume_open_only = 2`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or zero_volume or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_buy_zero_volume
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or zero_volume or registry_is_stable or summarizes_coverage_contract"` -> `18 passed, 71 deselected, 178 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `89 passed, 178 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `251 passed, 502 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_buy_zero_volume` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=78`、`comparison_status_counts.verified=78`、`comparison_type_counts.intentional_divergence=36`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，临时输出目录随后已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下的 buy-side open-only volume-cap blind spot 会不会成立”，也开始冻结“真实 legacy adapter 输入下最小 single-symbol buy-side zero-volume hard-rejection blind spot 会不会成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先转向真实 adapter-generated 输入下更一般 runtime / portfolio blind spot，而不是继续重复已相对密集的单标 execution 局部变体

### 2026-04-14 - shadow legacy trade_function run-end carry blind spot follow-up

**完成内容**

- fixed shadow registry 现从 78 个 case 扩到 79 个 case，新增：
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence`
- shadow harness 这轮继续复用 multi-symbol same-day proceeds run-end carry base + legacy `trade_function(df)` 输入 clone path：
  - `_case_legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence()`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - `_case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence()`
- 新 case 现稳定冻结：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 4`
  - V1 `fills = [AAA buy 10 @ 100.0, AAA sell 10 @ 100.0, BBB buy 10 @ 100.0, BBB sell 10 @ 120.0]`
  - V2 `fills = [AAA buy 10 @ 100.0, AAA sell 10 @ 100.0, BBB buy 10 @ 100.0, BBB sell 10 @ 120.0]`
  - V2 `fills[2].metadata.pending_proceeds_before = 1000.0`
  - V2 `fills[2].metadata.buying_power_before = 1000.0`
  - V2 `fills[3].metadata.pending_proceeds_after = 1200.0`
  - V1 `summary.end_equity = 1200.0`
  - V2 `summary.end_equity = 1200.0`
  - V1 `ledger[-1].cash = 1200.0`
  - V2 `ledger[-1].cash = 0.0`
  - V2 `ledger[-1].pending_proceeds = 1200.0`
  - V2 `ledger[-1].available_cash = 0.0`
  - V2 `ledger[-1].buying_power = 1200.0`
- 这轮说明 multi-symbol legacy trade_function 的 broker bridge 边界在 top_n funding-chain / pending-bucket-order / settled-cash-precedence / settlement-lag-runtime / settlement-mix-runtime / mixed-source-reentry follow-up 收口后已经足够稳定：
  - 本轮未再改 `_run_v1_case()` 路由
  - 继续沿用 multi-symbol legacy trade_function -> broker bridge
  - 因而新增 run-end carry case 可以直接冻结真正的 adapter-generated portfolio cash-runtime split，而不会再被 bridge 噪声污染
- suite manifest 聚合结果现已更新为：
  - `case_count = 79`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 37`
  - `intentional_divergence_reason_counts.same_day_proceeds_run_end_carry = 2`
  - `coverage_counts.trade_pattern.same_day_proceeds_run_end_carry = 2`
  - `coverage_counts.cash_shape.same_day_proceeds_run_end_carry = 2`
  - `coverage_counts.portfolio_shape.multi_symbol_topn_rotation = 13`
  - `coverage_counts.orderbook_shape.open_only = 49`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or run_end or carry or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_run_end_carry
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or run_end or carry or registry_is_stable or summarizes_coverage_contract"` -> `19 passed, 71 deselected, 180 warnings in 30.53s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `90 passed, 180 warnings in 51.45s`
- `python -m pytest projects/engine_v2/tests -q` -> `252 passed, 504 warnings in 57.91s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.15s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_run_end_carry` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=79`、`comparison_status_counts.verified=79`、`comparison_type_counts.intentional_divergence=37`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，并确认新增 case 的 `signal_input_mode=legacy_trade_function`、`raw_signal_count=0`、`signal_count=4`、run-end `cash=0.0 / pending_proceeds=1200.0 / available_cash=0.0 / buying_power=1200.0`；临时输出目录随后已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下 single-symbol buy-side zero-volume blind spot 会不会成立”，也开始冻结“真实 legacy adapter 输入下 multi-symbol same-day proceeds final run-end cash split blind spot 会不会成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；后续如继续补 fixed shadow，应优先继续处理真实 adapter-generated 输入下尚未冻结的更一般 runtime / portfolio blind spot，而不是重新回到已经相对密集的单标 execution 局部变体


### 2026-04-14 - shadow legacy trade_function pure orderbook price-path follow-up

**完成内容**

- fixed shadow registry 现从 79 个 case 扩到 81 个 case，新增：
  - `legacy_next_open_trade_function_depth_vwap_hold_divergence`
  - `legacy_next_open_trade_function_bid_ask_round_trip_divergence`
- shadow harness 这轮继续复用 single-symbol non-fixed base + legacy `trade_function(df)` 输入 clone path：
  - `_case_legacy_next_open_depth_vwap_hold_divergence()`
  - `_case_legacy_next_open_bid_ask_round_trip_divergence()`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
- 新 case 现稳定冻结：
  - depth-VWAP hold: `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 1`
  - depth-VWAP hold: `v2_result.fills[0].metadata.reference_price_source = ask_price_1`
  - depth-VWAP hold: `v2_result.fills[0].metadata.liquidity_pool = ask_depth`
  - depth-VWAP hold: `v2_result.fills[0].metadata.depth_level_count_consumed = 2`
  - bid/ask round-trip: `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 2`
  - bid/ask round-trip: `v2_result.fills[0].metadata.reference_price_source = ask_price_1`
  - bid/ask round-trip: `v2_result.fills[1].metadata.reference_price_source = bid_price_1`
  - bid/ask round-trip: `v2_result.fills[0].metadata.liquidity_pool = ask_depth`
  - bid/ask round-trip: `v2_result.fills[1].metadata.liquidity_pool = bid_depth`
- 这轮对 symmetric bid/ask round-trip clone 额外把 `initial_capital` 提升到 `5.25`，使 V2 侧 entry/exit 都走 full-fill 的 pure price-reference path，而不再被 cash-limit / position-limit partial fill 污染
- 这轮说明 single-symbol legacy trade_function 的 V1 bridge 边界在 ask-spread / sell-side / buy-side liquidity follow-up 收口后已经足够稳定：
  - 本轮未再改 `_run_v1_case()` 路由
  - 继续沿用 `single-symbol legacy trade_function -> effective signal rebuild + old single-stock bridge`
  - 因而新增两个 pure orderbook case 可以直接冻结真正的 adapter-generated execution reference/liquidity blind spot，而不会再被 bridge 噪声污染
- suite manifest 聚合结果现已更新为：
  - `case_count = 81`
  - `comparison_type_counts.expected_parity = 42`
  - `comparison_type_counts.intentional_divergence = 39`
  - `intentional_divergence_reason_counts.bid_ask_round_trip_spread = 2`
  - `intentional_divergence_reason_counts.orderbook_depth_vwap = 2`
  - `coverage_counts.trade_pattern.hold = 11`
  - `coverage_counts.trade_pattern.round_trip = 13`
  - `coverage_counts.cash_shape.full_fill = 55`
  - `coverage_counts.portfolio_shape.single_symbol = 19`
  - `coverage_counts.orderbook_shape.bid_ask_spread = 2`
  - `coverage_counts.orderbook_shape.multi_level_ask_depth_vwap = 2`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or depth_vwap or bid_ask or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_orderbook_price_path
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or depth_vwap or bid_ask or registry_is_stable or summarizes_coverage_contract"` -> `22 passed, 72 deselected, 188 warnings in 36.19s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `94 passed, 188 warnings in 55.50s`
- `python -m pytest projects/engine_v2/tests -q` -> `256 passed, 512 warnings in 62.53s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.11s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_orderbook_price_path` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=81`、`comparison_status_counts.verified=81`、`comparison_type_counts.intentional_divergence=39`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，并确认新增两条 case 的 `signal_input_mode=legacy_trade_function`、depth-VWAP `ask_depth / depth_level_count_consumed=2` 与 bid/ask round-trip `ask_price_1 -> bid_price_1` 结构化证据；临时输出目录随后已清理

**当前判断**

- fixed shadow 现已不再只冻结“真实 legacy adapter 输入下 portfolio cash-runtime blind spot 会不会成立”，也开始冻结“真实 legacy adapter 输入下更纯的 buy-side ask-depth walking 与 symmetric bid/ask price-reference split blind spot 会不会成立”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；在 adapter-generated pure orderbook price-path blind spot 已收口后，后续如继续补 fixed shadow，应优先回到更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 contract gap，而不是继续重复单标 execution 局部变体



### 2026-04-15 - shadow legacy trade_function parity surface follow-up

**完成内容**

- fixed shadow registry 现从 81 个 case 扩到 84 个 case，新增：
  - `legacy_next_open_trade_function_hold_parity`
  - `legacy_next_open_trade_function_neutral_orderbook_round_trip_parity`
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity`
- shadow harness 这轮继续复用 non-fixed parity base + legacy `trade_function(df)` 输入 clone path：
  - `_case_legacy_next_open_hold()`
  - `_case_legacy_next_open_neutral_orderbook_round_trip_parity()`
  - `_case_legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity()`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
- `_clone_shadow_case_with_legacy_trade_function_input(...)` 这轮最小放宽为也可承接 `expectation is None` 的 parity base case，但仍继续拒绝 `uses_fixed_orders`，避免 fixed-order line 被误接到 legacy adapter clone path
- 新 case 现稳定冻结：
  - hold parity: `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 1`、`v1_result.summary.end_equity = 1.3`、`v2_result.summary.end_equity = 1.3`
  - neutral bid/ask parity: `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 2`、buy leg `reference_price_source = ask_price_1`、sell leg `reference_price_source = bid_price_1`、`v1_result.summary.end_equity = 6.0`、`v2_result.summary.end_equity = 6.0`
  - multi-symbol same-day proceeds parity: `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 4`、`v2_result.fills[2].metadata.pending_proceeds_before = 1000.0`、`v2_result.fills[2].metadata.buying_power_before = 1000.0`、`v1_result.summary.end_equity = 1200.0`、`v2_result.summary.end_equity = 1200.0`
- suite manifest 聚合结果现已更新为：
  - `case_count = 84`
  - `comparison_type_counts.expected_parity = 45`
  - `comparison_type_counts.intentional_divergence = 39`
  - `coverage_counts.portfolio_shape.single_symbol = 21`
  - `coverage_counts.portfolio_shape.multi_symbol_topn_rotation = 14`
  - `coverage_counts.trade_pattern.hold = 12`
  - `coverage_counts.trade_pattern.round_trip = 15`
  - `coverage_counts.cash_shape.full_fill = 57`
  - `coverage_counts.cash_shape.same_day_proceeds_reuse = 2`
  - `coverage_counts.orderbook_shape.open_only = 51`
  - `coverage_counts.orderbook_shape.neutral_bid_ask = 2`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or parity or neutral_orderbook or same_day_proceeds_round_trip or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_parity_surface
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or parity or neutral_orderbook or same_day_proceeds_round_trip or registry_is_stable or summarizes_coverage_contract"` -> `64 passed, 33 deselected, 194 warnings in 51.88s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `97 passed, 194 warnings in 62.76s`
- `python -m pytest projects/engine_v2/tests -q` -> `259 passed, 518 warnings in 57.70s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.10s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_parity_surface` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=84`、`comparison_status_counts.verified=84`、`comparison_type_counts.expected_parity=45`、`comparison_type_counts.intentional_divergence=39`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，并确认新增三条 case 的 `signal_input_mode=legacy_trade_function`、hold `end_equity=1.3`、neutral bid/ask `ask_price_1 -> bid_price_1` 与 multi-symbol same-day proceeds `pending_proceeds_before=1000.0 / buying_power_before=1000.0` 结构化证据；临时输出目录随后已清理

**当前判断**

- fixed shadow 现已不再只有“真实 legacy adapter 输入下 blind spot 会不会稳定暴露”，也开始冻结“真实 legacy adapter 输入下 benign parity surface 会不会被 shared path 误伤”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；在 adapter-generated parity surface 已收口后，后续如继续补 fixed shadow，应回到更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 contract gap，而不是继续机械重复单标 execution 局部变体



### 2026-04-15 - shadow legacy trade_function open-only parity closure follow-up

**完成内容**

- fixed shadow registry 现从 84 个 case 扩到 86 个 case，新增：
  - `legacy_next_open_trade_function_round_trip_parity`
  - `legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity`
- shadow harness 这轮继续复用 remaining non-fixed open-only parity base + legacy `trade_function(df)` 输入 clone path：
  - `_case_legacy_next_open_round_trip()`
  - `_case_legacy_next_open_multi_symbol_rank_competition_round_trip_parity()`
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`
- 新 case 现稳定冻结：
  - round-trip parity: `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 2`、`v1_result.summary.end_equity = 1.2`、`v2_result.summary.end_equity = 1.2`
  - rank-competition parity: `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 3`、只让 AAA 成交、`v1_result.summary.end_equity = 1200.0`、`v2_result.summary.end_equity = 1200.0`
- 这轮说明 shared legacy adapter clone path 现已不再只覆盖部分 benign surface，而是把 remaining non-fixed open-only parity base case 也收口成 fixed evidence：
  - single-symbol old bridge 继续沿用 `effective signal rebuild + old single-stock bridge`
  - multi-symbol broker bridge 继续沿用 top_n competition / broker bridge
  - 因而 non-fixed open-only parity closure 现已不再依赖 raw-frame 预写 `direction/score`
- suite manifest 聚合结果现已更新为：
  - `case_count = 86`
  - `comparison_type_counts.expected_parity = 47`
  - `comparison_type_counts.intentional_divergence = 39`
  - `coverage_counts.portfolio_shape.single_symbol = 22`
  - `coverage_counts.portfolio_shape.multi_symbol_rank_competition = 2`
  - `coverage_counts.trade_pattern.round_trip = 17`
  - `coverage_counts.cash_shape.full_fill = 59`
  - `coverage_counts.orderbook_shape.open_only = 53`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q --basetemp projects/engine_v2/manual_pytest_open_only_parity -p no:cacheprovider -k "trade_function or round_trip or rank_competition or registry_is_stable or summarizes_coverage_contract"
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs -p no:cacheprovider
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_open_only_parity_closure
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q --basetemp projects/engine_v2/manual_pytest_open_only_parity -p no:cacheprovider -k "trade_function or round_trip or rank_competition or registry_is_stable or summarizes_coverage_contract"` 在当前环境下会在 pytest `tmp_path` cleanup 阶段触发 `PermissionError: [WinError 5]`，因此未采用该结果作为本轮验收依据
- `python -` direct harness（顺序执行 registry / suite manifest / rank-competition / trade-function parity 相关断言）-> `9 targeted validation calls passed`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs -p no:cacheprovider` -> `3 passed in 0.10s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_open_only_parity_closure` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=86`、`comparison_status_counts.verified=86`、`comparison_type_counts.expected_parity=47`、`comparison_type_counts.intentional_divergence=39`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`；并确认 `coverage_counts.portfolio_shape.single_symbol=22`、`coverage_counts.portfolio_shape.multi_symbol_rank_competition=2`、`coverage_counts.trade_pattern.round_trip=17`、`coverage_counts.cash_shape.full_fill=59`、`coverage_counts.orderbook_shape.open_only=53`；临时输出目录随后已清理

**当前判断**

- fixed shadow 现已不再只是“真实 legacy adapter 输入下已有若干 benign parity surface 稳定”，而是已经把 remaining non-fixed open-only parity base case 收口为 fixed evidence
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；在 non-fixed open-only parity closure 已完成后，后续如继续补 fixed shadow，应回到更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 contract gap，而不是继续机械重复 open-only benign 变体



### 2026-04-15 - shadow legacy trade_function order-intent runtime bridge follow-up

**完成内容**

- fixed shadow registry 现从 86 个 case 扩到 88 个 case，新增：
  - `legacy_next_open_trade_function_fok_insufficient_depth_divergence`
  - `legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence`
- signal-driven shared path 这轮已补最小 order intent bridge：
  - `SignalIntent.metadata["requested_order_type"]`
  - `SignalIntent.metadata["requested_time_in_force"]`
  - `SignalIntent.metadata["requested_limit_price"]`
- `projects/engine_v2/src/engine_v2/portfolio/order_builder.py` 现会把上述 metadata override 落到真实 `Order.order_type` / `Order.tif` / `Order.limit_price`
- `projects/engine_v2/src/engine_v2/adapters/cli.py` 现会把 legacy hint path 的：
  - `legacy_order_type_hint`
  - `legacy_time_in_force_hint`
  - `legacy_limit_price_hint`
  映射成 shared adapter path 可消费的最小 order intent metadata
- 新 case 现稳定冻结：
  - adapter-generated FOK runtime：`requested_order_type_counts = {"market": 1}`、`requested_time_in_force_counts = {"fok": 1}`、V1 保留 `buy 5 @ 10.0`、V2 `fok_expired`
  - adapter-generated resting GTC runtime：`requested_order_type_counts = {"limit": 1}`、`requested_time_in_force_counts = {"gtc": 1}`、`requested_limit_price_count = 1`、V1 于 `2024-01-03` 买入、V2 于 `2024-01-04` 以 `9.5` later-bar cross 成交
- suite manifest 聚合结果现已更新为：
  - `case_count = 88`
  - `comparison_type_counts.expected_parity = 47`
  - `comparison_type_counts.intentional_divergence = 41`
  - `intentional_divergence_reason_counts.fok_insufficient_depth = 2`
  - `intentional_divergence_reason_counts.later_bar_gtc_limit_cross = 2`
  - `coverage_counts.cash_shape.fok_full_or_kill = 2`
  - `coverage_counts.cash_shape.full_fill = 60`

**验证**

```powershell
python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q --basetemp projects/engine_v2/manual_pytest_order_intent_policy -p no:cacheprovider
python -m pytest projects/engine_v2/tests/test_legacy_signal_adapter.py -q --basetemp projects/engine_v2/manual_pytest_order_intent_adapter -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_order_intent -p no:cacheprovider
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_order_intent_runtime
python -  # direct harness，顺序执行 registry / 新增两条 case / suite manifest 断言
```

- `python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q --basetemp projects/engine_v2/manual_pytest_order_intent_policy -p no:cacheprovider` -> `9 passed in 1.05s`
- `python -m pytest projects/engine_v2/tests/test_legacy_signal_adapter.py -q --basetemp projects/engine_v2/manual_pytest_order_intent_adapter -p no:cacheprovider` -> `3 passed in 1.00s`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_order_intent -p no:cacheprovider` -> `3 passed in 0.10s`
- `python -` direct harness -> `4 targeted validation calls passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_order_intent_runtime` -> `case_count=88`、`comparison_status_counts.verified=88`、`comparison_type_counts.expected_parity=47`、`comparison_type_counts.intentional_divergence=41`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`

**当前判断**

- fixed shadow 现已不再只是“真实 legacy adapter 输入下能否稳定重建 direction/score”，也开始冻结“真实 legacy adapter 输入下最小 order-intent runtime 语义能否稳定传导”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；在 adapter-generated order-intent runtime bridge 已补通后，后续如继续补 fixed shadow，应回到更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 contract gap，而不是机械补 IOC / DAY 全矩阵变体



### 2026-04-15 - shadow legacy trade_function limit marketability runtime follow-up

**完成内容**

- fixed shadow registry 现从 88 个 case 扩到 90 个 case，新增：
  - `legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence`
  - `legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence`
- shadow harness 这轮继续复用上一轮已补通的最小 order-intent runtime bridge：
  - `requested_order_type`
  - `requested_time_in_force`
  - `requested_limit_price`
- 新 case 现稳定冻结：
  - trade-function IOC buy：`signal_count = 1`、`requested_order_type_counts = {"limit": 1}`、`requested_time_in_force_counts = {"ioc": 1}`、`requested_limit_price_count = 1`、V2 `ioc_expired`
  - trade-function DAY sell：`signal_count = 2`、`requested_order_type_counts = {"limit": 1, "market": 1}`、`requested_time_in_force_counts = {"day": 2}`、`requested_limit_price_count = 1`、V2 `limit_not_reached`
- 这轮说明 adapter-generated order-intent bridge 现已不再只覆盖 FOK / resting GTC 这类 non-immediate branch，也开始覆盖：
  - buy-side ask-side marketability immediate expiry
  - sell-side bid-side marketability single-bar expiry
- suite manifest 聚合结果现已更新为：
  - `case_count = 90`
  - `comparison_type_counts.expected_parity = 47`
  - `comparison_type_counts.intentional_divergence = 43`
  - `intentional_divergence_reason_counts.ioc_buy_limit_not_marketable = 2`
  - `intentional_divergence_reason_counts.day_sell_limit_not_marketable = 2`
  - `coverage_counts.cash_shape.ioc_immediate_cancel = 3`
  - `coverage_counts.cash_shape.day_single_bar_expiry = 3`

**验证**

```powershell
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_limit_marketability -p no:cacheprovider
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_limit_marketability_runtime
python -  # direct case smoke
python -  # direct harness，顺序执行 registry / 新增两条 case / suite manifest 断言
```

- direct case smoke 已确认两条新增 case 的 `signal_count`、requested order-intent counts、V1 fills、V2 rejection/runtime evidence 均符合预期
- `python -` direct harness -> `4 targeted validation calls passed`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_limit_marketability -p no:cacheprovider` -> `3 passed in 0.11s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_limit_marketability_runtime` -> `case_count=90`、`comparison_status_counts.verified=90`、`comparison_type_counts.expected_parity=47`、`comparison_type_counts.intentional_divergence=43`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`

**当前判断**

- fixed shadow 现已不再只是“adapter-generated 输入已能覆盖 FOK / resting GTC 这类 non-immediate branch”，也开始冻结“adapter-generated 输入是否能稳定携带 side-specific immediate-expiry marketability 语义”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；在 representative limit marketability runtime evidence 已补通后，后续如继续补 fixed shadow，应回到更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 contract gap，而不是机械补齐 IOC / DAY 全矩阵


### 2026-04-15 - shadow legacy trade_function multi-order runtime follow-up

- fixed shadow registry 现从 90 个 case 扩到 92 个 case，新增：
  - `legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity`
  - `legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence`
- V2 portfolio 层现新增 `SignalPassthroughPortfolioPolicy`，可以从 `SignalIntent.metadata.requested_quantity` 直接 materialize exact order，不再强制经过 equal-weight sizing。
- shadow CLI 现新增 `legacy_requested_quantity_hint -> requested_quantity` bridge，并可从 signal hints 反向 materialize repo-local V1 fixed orders。
- 新增 adapter-generated multi-order runtime 证据：
  - trade-function multi-order cash-chain parity case 现稳定保持 `fills = [(AAA buy 8), (BBB buy 2)]`、`partial_fill_cash_limit` rejection parity 与 `end_equity = 100.0`
  - trade-function same-day funding-chain divergence case 现稳定冻结 `fills[4].metadata.pending_proceeds_before = 990.0`、`fills[5].metadata.pending_proceeds_before = 490.0` 与 `intentional_divergence_explanation.status = verified`
- suite summary 现更新为：
  - `case_count = 92`
  - `comparison_type_counts.expected_parity = 48`
  - `comparison_type_counts.intentional_divergence = 44`
  - `intentional_divergence_reason_counts.same_day_multi_order_funding_chain = 2`
  - `coverage_counts.portfolio_shape.multi_order_same_day_cash_chain = 2`
  - `coverage_counts.portfolio_shape.multi_order_same_day_funding_chain = 2`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮说明当前边界之前确实不对：
  - 过去 generic same-day multi-order blind spot 只存在于 `fixed_orders`，绕过了 `LegacySignalAdapter -> portfolio policy -> order emission`
  - `top_n` policy-generated runtime 又无法替代 exact-order continuity 本身
  - 现在至少已有一条 real legacy trade_function exact-order runtime bridge，能把 generic multi-order cash/runtime blind spot 接回 adapter-generated 路径
- 验证：
  - `python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q --basetemp projects/engine_v2/manual_pytest_passthrough_portfolio -p no:cacheprovider` -> `11 passed`
  - 直接 `run_shadow_case(...)` 验证 2 个新 case -> 均 `unexpected_diff_count = 0`
  - `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=92`、`expected_parity=48`、`intentional_divergence=44`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
- 当前更高收益的后续顺序仍不变：继续优先寻找更一般 runtime / portfolio blind spot 或真实 shadow diff 暴露的新 contract gap，而不是机械补充 order-intent matrix。


### 2026-04-15 - shadow legacy trade_function exact-order funding-source runtime follow-up

- fixed shadow registry 现从 92 个 case 扩到 94 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence`
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
- shadow CLI 现可把 policy-generated base case 先 materialize 成真实 order stream，再把 `requested_quantity / requested_order_sequence / requested_order_type / requested_time_in_force / requested_reason` 反向注入 legacy hint frame。
- `SignalPassthroughPortfolioPolicy` 现会按 `requested_order_sequence` 排序，并把该字段保留进 order metadata，因此 exact-order adapter path 不再只证明 quantity continuity，也开始证明 order emission ordering continuity。
- 新增 adapter-generated exact-order funding-source runtime 证据：
  - pending-bucket-order case 现稳定冻结 `requested_quantity_count = 6`、`requested_order_sequence_count = 6`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`，以及 CCC buy 前 `pending_proceeds_before = 1090.0`、买后 `pending_proceeds_after = 90.0`
  - settled-cash-precedence case 现稳定冻结 `requested_quantity_count = 6`、`requested_order_sequence_count = 6`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`，以及 CCC buy 前 `settled_cash_before = 100.0`、`pending_proceeds_before = 990.0`、买后 `pending_proceeds_after = 490.0`
- suite summary 现更新为：
  - `case_count = 94`
  - `comparison_type_counts.expected_parity = 48`
  - `comparison_type_counts.intentional_divergence = 46`
  - `intentional_divergence_reason_counts.same_day_proceeds_pending_bucket_order = 3`
  - `intentional_divergence_reason_counts.same_day_proceeds_partial_reuse_settled_cash_precedence = 3`
  - `coverage_counts.portfolio_shape.multi_symbol_exact_order_rotation = 2`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么不对：
  - 如果 exact-order bridge 只覆盖 same-day continuity，就仍无法回答 blind spot 是否依赖 `top_n` sizing
  - funding-source blind spot 的一般性并不止于“后一个同日 order 是否继承前一个 order 改写后的状态”，还包括 multi-day pending bucket release order 与 mixed-source source precedence
  - 现在这两类 blind spot 已经能通过 real legacy trade_function exact-order path 稳定冻结，因此 supporting line 已从 symbol-level order intent bridge 与 same-day exact-order continuity，推进到更一般 multi-day funding-source runtime
- 验证：
  - `python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q --basetemp projects/engine_v2/manual_pytest_passthrough_portfolio -p no:cacheprovider` -> `11 passed`
  - `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_funding_source -p no:cacheprovider` -> `3 passed`
  - 直接 `run_shadow_case(...)` 验证 2 个新 case -> 均 `unexpected_diff_count = 0`
  - `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=94`、`expected_parity=48`、`intentional_divergence=46`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "pending_bucket_order or settled_cash_precedence or registry_is_stable or summarizes_coverage_contract"` 在当前 Windows 环境仍会于 pytest session finish 阶段触发 `basetemp` 清理 `PermissionError [WinError 5]`；本轮因此以 direct case smoke 与 full suite manifest assertion 补足同一 contract 验证


### 2026-04-15 - shadow legacy trade_function exact-order settlement-runtime follow-up

- fixed shadow registry 现从 94 个 case 扩到 96 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence`
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence`
- exact-order hint bridge 本轮继续保持不变：
  - 继续复用上一轮 policy-generated materialize -> legacy hint injection helper
  - 不新增新的 signal DSL，也不改默认 `TopNEqualWeightPortfolioPolicy`
- 新增 adapter-generated exact-order settlement-runtime 证据：
  - settlement-mix case 现稳定冻结 `requested_quantity_count = 4`、`requested_order_sequence_count = 4`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`，以及 intermediate row `ledger[4].cash = 100.0`、`ledger[4].pending_proceeds = 990.0`
  - settlement-lag-runtime case 现稳定冻结 `requested_quantity_count = 4`、`requested_order_sequence_count = 4`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`，以及 carry row `ledger[3].pending_proceeds = 1200.0`、`ledger[4].pending_proceeds = 1200.0` 与 later convergence `ledger[5].cash = 1200.0`
- suite summary 现更新为：
  - `case_count = 96`
  - `comparison_type_counts.expected_parity = 48`
  - `comparison_type_counts.intentional_divergence = 48`
  - `intentional_divergence_reason_counts.same_day_proceeds_partial_reuse_settlement_mix = 3`
  - `intentional_divergence_reason_counts.same_day_proceeds_settlement_lag_runtime = 3`
  - `coverage_counts.portfolio_shape.multi_symbol_exact_order_rotation = 4`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - exact-order funding-source blind spot 如果只停在 fill-time metadata，就仍无法回答 downstream ledger projection 是否正确
  - 真正的 blind spot 一般性还包括 intermediate mixed row 与 carry-window 里的 `pending_proceeds` 投影
  - 现在这两类 blind spot 已经能通过 real legacy trade_function exact-order path 稳定冻结，因此 supporting line 已从 fill-time funding-source blind spot，推进到 downstream settlement-runtime blind spot
- 验证：
  - 直接 `run_shadow_case(...)` 验证 2 个新 case -> 均 `unexpected_diff_count = 0`
  - `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=96`、`expected_parity=48`、`intentional_divergence=48`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "settlement_lag_runtime or settlement_mix or registry_is_stable or summarizes_coverage_contract"` 在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `basetemp` 清理 `PermissionError [WinError 5]`；本轮仍以 direct case smoke 与 full suite manifest assertion 补足同一 contract 验证


### 2026-04-15 - shadow legacy trade_function exact-order mixed-source reentry follow-up

- fixed shadow registry 现从 96 个 case 扩到 97 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
- exact-order hint bridge 本轮继续保持不变：
  - 继续复用现有 policy-generated materialize -> legacy hint injection helper
  - 不新增新的 signal DSL，也不改默认 `TopNEqualWeightPortfolioPolicy`
- 新增 adapter-generated exact-order mixed-source reentry 证据：
  - mixed-source reentry case 现稳定冻结 `requested_quantity_count = 6`、`requested_order_sequence_count = 6`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`
  - later CCC buy 现稳定冻结 `fills[4].metadata.settled_cash_before = 100.0`、`pending_proceeds_before = 990.0`、`buying_power_before = 1090.0`
  - 同一笔 CCC buy 买后也稳定冻结 `settled_cash_after = 0.0`、`pending_proceeds_after = 0.0`，说明 mixed source 不只是被看见，而是被真实消费
  - final CCC sell 与后续 settlement 继续稳定冻结 `fills[5].metadata.pending_proceeds_after = 1090.0`、`ledger[7].cash = 1090.0` 与 `ledger[7].pending_proceeds = 0.0`
- suite summary 现更新为：
  - `case_count = 97`
  - `comparison_type_counts.expected_parity = 48`
  - `comparison_type_counts.intentional_divergence = 49`
  - `intentional_divergence_reason_counts.same_day_proceeds_partial_reuse_mixed_source_reentry = 3`
  - `coverage_counts.portfolio_shape.multi_symbol_exact_order_rotation = 5`
  - `coverage_counts.trade_pattern.same_day_proceeds_partial_reuse_mixed_source_reentry = 3`
  - `coverage_counts.cash_shape.same_day_proceeds_partial_reuse_mixed_source_reentry = 3`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果 exact-order bridge 只补到 settlement-mix row 或 settlement-lag carry，就仍无法回答 later buy 会不会继续消费 mixed source
  - mixed-source blind spot 的一般性不只是“中间 row 有没有 `cash + pending_proceeds`”，还包括“后续 reentry buy 会不会真实联合消费这两种 source”
  - 现在这条 blind spot 已经能通过 real legacy trade_function exact-order path 稳定冻结，因此 supporting line 已从静态 settlement projection，推进到 later mixed-source consumption
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - 直接 `run_shadow_case(...)` 验证新增 case -> `comparison_type = intentional_divergence`、`unexpected_diff_count = 0`
  - `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=97`、`expected_parity=48`、`intentional_divergence=49`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
  - `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_mixed_source_reentry -p no:cacheprovider` 作为本轮文档契约验证入口；`projects/engine_v2/tests/test_cli_shadow.py` 的相关目标子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `basetemp` 清理 `PermissionError [WinError 5]`，因此本轮继续以 direct case smoke 与 full suite manifest assertion 补足同一 contract 验证


### 2026-04-17 - shadow legacy trade_function exact-order run-end carry follow-up

- fixed shadow registry 现从 97 个 case 扩到 98 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence`
- exact-order hint bridge 本轮继续保持不变：
  - 继续复用现有 policy-generated materialize -> legacy hint injection helper
  - 不新增新的 signal DSL，也不改默认 `TopNEqualWeightPortfolioPolicy`
- 新增 adapter-generated exact-order run-end carry 证据：
  - run-end carry case 现稳定冻结 `requested_quantity_count = 4`、`requested_order_sequence_count = 4`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`
  - BBB entry 前仍稳定冻结 `fills[2].metadata.pending_proceeds_before = 1000.0` 与 `buying_power_before = 1000.0`
  - final BBB sell 后也稳定冻结 `fills[3].metadata.pending_proceeds_after = 1200.0`
  - terminal ledger row 现稳定冻结 `cash = 0.0`、`pending_proceeds = 1200.0`、`available_cash = 0.0` 与 `buying_power = 1200.0`
- suite summary 现更新为：
  - `case_count = 98`
  - `comparison_type_counts.expected_parity = 48`
  - `comparison_type_counts.intentional_divergence = 50`
  - `intentional_divergence_reason_counts.same_day_proceeds_run_end_carry = 3`
  - `coverage_counts.portfolio_shape.multi_symbol_exact_order_rotation = 6`
  - `coverage_counts.trade_pattern.same_day_proceeds_run_end_carry = 3`
  - `coverage_counts.cash_shape.same_day_proceeds_run_end_carry = 3`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果 exact-order bridge 只补到 mixed-source reentry，就仍无法回答 final sell 之后 terminal cash split 会不会继续成立
  - run-end carry blind spot 的一般性不只是过程里的 source consumption，还包括最后一行 ledger 是否仍保留 `pending_proceeds`
  - 现在这条 blind spot 已经能通过 real legacy trade_function exact-order path 稳定冻结，因此 supporting line 已从中途资金消费，推进到 terminal carry
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - 直接 `run_shadow_case(...)` 验证新增 case -> `comparison_type = intentional_divergence`、`unexpected_diff_count = 0`
  - `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=98`、`expected_parity=48`、`intentional_divergence=50`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
  - `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_run_end_carry -p no:cacheprovider` 作为本轮文档契约验证入口；`projects/engine_v2/tests/test_cli_shadow.py` 的相关目标子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `basetemp` 清理 `PermissionError [WinError 5]`，因此本轮继续以 direct case smoke 与 full suite manifest assertion 补足同一 contract 验证


### 2026-04-17 - shadow legacy trade_function exact-order parity surface follow-up

- fixed shadow registry 现从 98 个 case 扩到 99 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity`
- exact-order hint bridge 本轮继续保持不变：
  - 继续复用现有 policy-generated materialize -> legacy hint injection helper
  - 不新增新的 signal DSL，也不改默认 `TopNEqualWeightPortfolioPolicy`
- 新增 adapter-generated exact-order parity surface 证据：
  - parity case 现稳定冻结 `requested_quantity_count = 4`、`requested_order_sequence_count = 4`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`
  - same-day proceeds reuse 路径继续稳定冻结 `fills[2].metadata.pending_proceeds_before = 1000.0` 与 `buying_power_before = 1000.0`
  - final end state 继续稳定冻结 `v1_result.summary.end_equity = 1200.0`、`v2_result.summary.end_equity = 1200.0` 与 `comparison_type = expected_parity`
- suite summary 现更新为：
  - `case_count = 99`
  - `comparison_type_counts.expected_parity = 49`
  - `comparison_type_counts.intentional_divergence = 50`
  - `coverage_counts.portfolio_shape.multi_symbol_exact_order_rotation = 7`
  - `coverage_counts.trade_pattern.round_trip = 18`
  - `coverage_counts.cash_shape.same_day_proceeds_reuse = 3`
  - `coverage_counts.orderbook_shape.open_only = 62`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果 exact-order bridge 只冻结 divergence blind spot，就仍无法回答 shared hint bridge 会不会把本来 benign 的 same-day proceeds surface 误伤成伪 diff
  - run-end carry 证据虽然已证明这条桥能把 blind spot 一直投影到 terminal row，但还不能证明它在 benign base case 上同样稳定
  - 现在这条 benign parity surface 已经能通过 real legacy trade_function exact-order path 稳定冻结，因此 supporting line 已从“只会暴露 divergence”，推进到“也能证明 benign same-day proceeds surface 不会漂移”
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - 直接 `run_shadow_case(...)` 验证新增 case -> `comparison_type = expected_parity`、`unexpected_diff_count = 0`、`requested_quantity_count = 4`、`requested_order_sequence_count = 4`
  - `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=99`、`expected_parity=49`、`intentional_divergence=50`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
  - `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_parity_surface -p no:cacheprovider` 作为本轮文档契约验证入口；`projects/engine_v2/tests/test_cli_shadow.py` 的相关目标子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `basetemp` 清理 `PermissionError [WinError 5]`，因此本轮继续以 direct case smoke、full suite manifest assertion 与语法编译共同覆盖相同 contract


### 2026-04-17 - shadow legacy trade_function exact-order rank-competition parity follow-up

- fixed shadow registry 现从 99 个 case 扩到 100 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity`
- exact-order policy-generated hint bridge 本轮做了一个最小但关键的边界修正：
  - 新增 `_build_blank_legacy_trade_function_shadow_frame(frame)`，用于先清空 raw frame 原始 signal hints
  - `_inject_order_hints_into_legacy_trade_function_frame(...)` 现显式支持 `preserve_original_signal_hints`
  - `_build_policy_generated_exact_order_legacy_trade_function_shadow_frame(...)` 现在固定走 `preserve_original_signal_hints = False`
- 新增 adapter-generated exact-order rank-competition parity 证据：
  - parity case 现稳定冻结 `requested_quantity_count = 2`、`requested_order_sequence_count = 2`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`
  - raw frame 虽仍保留 AAA / BBB 两个同日 buy candidate rows，但最终 fills 继续稳定冻结为 `AAA.SZ -> AAA.SZ`
  - loser symbol `BBB.SZ` 不再会因为原始 signal hints 残留而被 exact-order hint bridge 误泄漏回 runtime
  - final end state 继续稳定冻结 `comparison_type = expected_parity` 与 `unexpected_diff_count = 0`
- suite summary 现更新为：
  - `case_count = 100`
  - `comparison_type_counts.expected_parity = 50`
  - `comparison_type_counts.intentional_divergence = 50`
  - `coverage_counts.portfolio_shape.multi_symbol_exact_order_rank_competition = 1`
  - `coverage_counts.trade_pattern.round_trip = 19`
  - `coverage_counts.cash_shape.full_fill = 61`
  - `coverage_counts.orderbook_shape.open_only = 63`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果 exact-order bridge 只补到 same-day proceeds parity，就仍无法回答 raw frame 里残留的 loser candidate rows 会不会被误重新发射
  - same-day proceeds benign parity 只能证明 selected order stream 不漂移，不能替代 candidate-filter benign parity
  - 现在这条 benign boundary 已经能通过 real legacy trade_function exact-order path 稳定冻结，因此 supporting line 已从“same-day proceeds benign”推进到“policy-resolved candidate filtering 也 benign”
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "rank_competition or exact_order or registry_is_stable or summarizes_coverage_contract" --basetemp projects/engine_v2/manual_pytest_exact_order_rank_competition -p no:cacheprovider` 在当前 Windows 环境仍会于 pytest session finish 阶段触发 `PermissionError [WinError 5]`，因此未作为本轮唯一验收依据
  - 直接 `run_shadow_case(...)` 验证新增 case -> `comparison_type = expected_parity`、`unexpected_diff_count = 0`、`signal_count = 2`、`requested_quantity_count = 2`、`requested_order_sequence_count = 2`、`fills = [AAA.SZ, AAA.SZ]`
  - `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=100`、`expected_parity=50`、`intentional_divergence=50`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
  - `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_rank_competition -p no:cacheprovider` -> `3 passed`


### 2026-04-17 - shadow legacy trade_function exact-order order-intent runtime follow-up

- fixed shadow registry 现从 100 个 case 扩到 102 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence`
  - `legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence`
- exact-order policy-generated hint bridge 本轮继续复用原有 materialize -> legacy hint injection helper，但冻结边界进一步前移到了 order-intent runtime：
  - policy-generated exact-order stream 不再只验证 `requested_quantity / requested_order_sequence`
  - 同一条桥现在也稳定保留 `requested_order_type / requested_time_in_force / requested_limit_price`
  - V1 仍继续走 repo-local `fixed_orders_from_signal_hints` bridge，因此 exact-order baseline 仍固定在“同一条 exact order stream + 同一组 order-intent hints”
- 新增 adapter-generated exact-order order-intent runtime 证据：
  - exact-order `FOK` case 现稳定冻结 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_order_type_counts = {market: 1}`、`requested_time_in_force_counts = {fok: 1}`、`requested_limit_price_count = 0`
  - 同一 `FOK` case 继续稳定冻结 `comparison_type = intentional_divergence`、`rejections[0].reason_code = fok_expired`、`rejections[0].metadata.time_in_force = fok` 与 `rejections[0].metadata.max_fillable_quantity = 4.0`
  - exact-order limit `GTC` case 现稳定冻结 `requested_order_type_counts = {limit: 1}`、`requested_time_in_force_counts = {gtc: 1}`、`requested_limit_price_count = 1`
  - 同一 limit `GTC` case 继续稳定冻结 `fills[0].trade_date = 2024-01-04`、`fills[0].metadata.is_resting_order = True`、`fills[0].metadata.execution_attempt_count = 2` 与 `fills[0].price = 9.5`
- suite summary 现更新为：
  - `case_count = 102`
  - `comparison_type_counts.expected_parity = 50`
  - `comparison_type_counts.intentional_divergence = 52`
  - `intentional_divergence_reason_counts.fok_insufficient_depth = 3`
  - `intentional_divergence_reason_counts.later_bar_gtc_limit_cross = 3`
  - `coverage_counts.portfolio_shape.single_symbol_fok_insufficient_depth = 3`
  - `coverage_counts.portfolio_shape.single_symbol_limit_gtc_later_bar_cross = 3`
  - `coverage_counts.trade_pattern.fok_insufficient_depth = 3`
  - `coverage_counts.trade_pattern.limit_gtc_later_bar_cross = 3`
  - `coverage_counts.cash_shape.fok_full_or_kill = 3`
  - `coverage_counts.cash_shape.full_fill = 62`
  - `coverage_counts.orderbook_shape.fok_multi_level_ask_depth = 3`
  - `coverage_counts.orderbook_shape.later_bar_limit_cross = 3`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果 exact-order bridge 只冻结 `requested_quantity / requested_order_sequence`，就仍无法回答 policy-generated exact-order path 会不会把 runtime intent 降级回默认 market/DAY
  - same-day proceeds benign parity 与 rank-competition candidate-filter benign parity 只能证明 selected stream 不漂移，不能替代 order-intent runtime fidelity
  - 现在这两条 runtime divergence 已经能通过 real legacy trade_function exact-order path 稳定冻结，因此 supporting line 已从“exact-order stream continuity”推进到“exact-order minimum order-intent runtime fidelity”
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - 直接 `run_shadow_case(...)` 验证两条新增 case -> 均为 `comparison_type = intentional_divergence`、`unexpected_diff_count = 0`，且 requested order-intent counts 与预期一致
  - direct assertion smoke -> 两条新增 case 均确认 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`，并确认 V2 order metadata 继续保留 `requested_order_type / requested_time_in_force / requested_limit_price`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_order_intent_runtime` -> `case_count=102`、`expected_parity=50`、`intentional_divergence=52`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
  - `python -m pytest tests/test_documentation_contracts.py -q --basetemp C:\Users\11705\.codex\memories\engine_v2_manual_pytest_docs_exact_order_order_intent_runtime -p no:cacheprovider` -> `3 passed`
  - `projects/engine_v2/tests/test_cli_shadow.py` 的 targeted pytest 子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + direct smoke + full suite + docs contracts` 作为主验收依据


### 2026-04-17 - shadow legacy trade_function exact-order limit-marketability runtime follow-up

- fixed shadow registry 现从 102 个 case 扩到 104 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence`
  - `legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence`
- exact-order policy-generated hint bridge 本轮继续复用原有 materialize -> legacy hint injection helper，但冻结边界继续从 keyword-level order intent 前移到了 side-specific marketability runtime：
  - policy-generated exact-order stream 不再只验证 `requested_order_type / requested_time_in_force / requested_limit_price` 还在
  - 同一条桥现在也稳定保留 buy-side `limit + IOC` ask-side expiry 与 sell-side `limit + DAY` bid-side expiry
  - V1 仍继续走 repo-local `fixed_orders_from_signal_hints` bridge，因此 exact-order baseline 仍固定在“同一条 exact order stream + 同一组 order-intent hints + 同一条 legacy fill 基线”
- 新增 adapter-generated exact-order side-specific limit-marketability runtime 证据：
  - exact-order `limit + IOC` buy case 现稳定冻结 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_order_type_counts = {limit: 1}`、`requested_time_in_force_counts = {ioc: 1}`、`requested_limit_price_count = 1`
  - 同一 `limit + IOC` buy case 继续稳定冻结 `comparison_type = intentional_divergence`、`rejections[0].reason_code = ioc_expired`、`rejections[0].metadata.reference_price_source = ask_price` 与 `rejections[0].metadata.observed_price = 10.5`
  - exact-order `limit + DAY` sell case 现稳定冻结 `requested_order_type_counts = {limit: 1, market: 1}`、`requested_time_in_force_counts = {day: 2}`、`requested_limit_price_count = 1`
  - 同一 `limit + DAY` sell case 继续稳定冻结 `rejections[0].reason_code = limit_not_reached`、`rejections[0].metadata.reference_price_source = bid_price` 与 `rejections[0].metadata.observed_price = 9.5`
- suite summary 现更新为：
  - `case_count = 104`
  - `comparison_type_counts.expected_parity = 50`
  - `comparison_type_counts.intentional_divergence = 54`
  - `intentional_divergence_reason_counts.ioc_buy_limit_not_marketable = 3`
  - `intentional_divergence_reason_counts.day_sell_limit_not_marketable = 3`
  - `coverage_counts.portfolio_shape.single_symbol_limit_ioc_buy_not_marketable = 3`
  - `coverage_counts.portfolio_shape.single_symbol_limit_day_sell_not_marketable = 3`
  - `coverage_counts.trade_pattern.limit_ioc_buy_not_marketable = 3`
  - `coverage_counts.trade_pattern.limit_day_sell_not_marketable = 3`
  - `coverage_counts.cash_shape.ioc_immediate_cancel = 4`
  - `coverage_counts.cash_shape.day_single_bar_expiry = 4`
  - `coverage_counts.orderbook_shape.ioc_ask_above_limit = 3`
  - `coverage_counts.orderbook_shape.day_bid_below_limit = 3`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果 exact-order bridge 只冻结 `requested_order_type / requested_time_in_force / requested_limit_price` keyword fidelity，就仍无法回答 policy-generated exact-order path 会不会把 ask/bid marketability runtime branch 降级回默认 open-price fill
  - exact-order `FOK / GTC` 与 benign parity surface 只能证明 non-immediate branch 与 selected stream 不漂移，不能替代 buy/sell 两侧 side-specific limit-marketability fidelity
  - 现在这两条 runtime divergence 已经能通过 real legacy trade_function exact-order path 稳定冻结，因此 supporting line 已从“exact-order minimum order-intent runtime fidelity”推进到“exact-order side-specific limit-marketability runtime fidelity”
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - 直接 `run_shadow_case(...)` 验证两条新增 case -> 均为 `comparison_type = intentional_divergence`、`unexpected_diff_count = 0`，并确认 requested order-intent counts、`portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints` 符合预期
  - manual assertion smoke -> 手工调用 `test_shadow_case_registry_is_stable`、`test_shadow_suite_manifest_summarizes_coverage_contract` 与两条新增 case test，全部通过
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_limit_marketability_runtime` -> `case_count=104`、`expected_parity=50`、`intentional_divergence=54`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
- manual documentation-contract invocation -> 手工调用 `tests/test_documentation_contracts.py` 中 3 个合同测试函数，全部通过
- `projects/engine_v2/tests/test_cli_shadow.py` 与 `tests/test_documentation_contracts.py` 的 targeted pytest 子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + direct smoke + full suite + manual assertion/docs contracts` 作为主验收依据

### 2026-04-20 - shadow legacy trade_function exact-order orderbook price-path follow-up

- fixed shadow registry 现从 104 个 case 扩到 106 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence`
  - `legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence`
- exact-order policy-generated hint bridge 本轮继续复用原有 materialize -> legacy hint injection helper，但冻结边界继续从 side-specific limit-marketability runtime fidelity 前移到了 pure orderbook price-path runtime fidelity：
  - policy-generated exact-order stream 不再只验证 `requested_order_type / requested_time_in_force / requested_limit_price` 与 ask/bid marketability branch 还在
  - 同一条桥现在也稳定保留 buy-side ask-spread cash-limit partial fill 与 sell-side bid-depth VWAP exit
  - V1 仍继续走 repo-local `fixed_orders_from_signal_hints` bridge，因此 exact-order baseline 仍固定在“同一条 exact order stream + 同一组 order-intent hints + 同一条 legacy fill 基线”
- 新增 adapter-generated exact-order pure orderbook price-path runtime 证据：
  - exact-order ask-spread cash-limit case 现稳定冻结 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_order_type_counts = {market: 1}`、`requested_time_in_force_counts = {day: 1}`、`reference_price_source = ask_price_1`、`liquidity_pool = ask_depth`、`filled_quantity = 4.0`、`unfilled_quantity = 1.0` 与 `partial_fill_cash_limit`
  - exact-order sell bid-depth case 现稳定冻结 `requested_order_type_counts = {market: 2}`、`requested_time_in_force_counts = {day: 2}`、`reference_price_source = bid_price_1`、`liquidity_pool = bid_depth`、`depth_level_count_consumed = 2` 与 VWAP exit `price = 1.88`
- suite summary 现更新为：
  - `case_count = 106`
  - `comparison_type_counts.expected_parity = 50`
  - `comparison_type_counts.intentional_divergence = 56`
  - `intentional_divergence_reason_counts.ask_spread_cash_limit = 3`
  - `intentional_divergence_reason_counts.sell_bid_depth_vwap = 3`
  - `coverage_counts.orderbook_shape.ask_spread = 3`
  - `coverage_counts.orderbook_shape.sell_bid_depth_vwap = 3`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果 exact-order bridge 只冻结 keyword-level order intent 与 ask/bid marketability fidelity，就仍无法回答 policy-generated exact-order path 会不会把更纯的 execution price-path 压扁回默认 open-price / shallow-price fill
  - exact-order `FOK / GTC`、benign parity surface 与 `limit + IOC / DAY` 只能证明 selected stream、keyword intent 与 marketability branch 不漂移，不能替代 ask-depth cash-limit partial fill 与 bid-depth VWAP exit 这类更纯 execution-runtime fidelity
  - 现在这两条 runtime divergence 已经能通过 real legacy trade_function exact-order path 稳定冻结，因此 supporting line 已从“exact-order side-specific limit-marketability runtime fidelity”推进到“exact-order pure orderbook price-path runtime fidelity”
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - 直接 `run_shadow_case(...)` 验证两条新增 case -> 均为 `comparison_type = intentional_divergence`、`unexpected_diff_count = 0`
  - manual assertion smoke -> 手工调用 `test_shadow_case_registry_is_stable`、`test_shadow_suite_manifest_summarizes_coverage_contract` 与两条新增 case test，全部通过
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_orderbook_price_path_20260420` -> `case_count=106`、`expected_parity=50`、`intentional_divergence=56`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
- manual documentation-contract invocation -> 手工调用 `tests/test_documentation_contracts.py` 中 3 个合同测试函数，全部通过
- `projects/engine_v2/tests/test_cli_shadow.py` 与 `tests/test_documentation_contracts.py` 的 targeted pytest 子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + direct smoke + manual assertion smoke + full suite + docs contracts` 作为主验收依据

### 2026-04-20 - shadow legacy trade_function exact-order open-only liquidity runtime follow-up

- fixed shadow registry 现从 106 个 case 扩到 108 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence`
  - `legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity`
- exact-order policy-generated hint bridge 本轮继续复用原有 materialize -> legacy hint injection helper，但冻结边界继续从 pure orderbook price-path runtime fidelity 前移到了 open-only liquidity-guardrail runtime surface：
  - policy-generated exact-order stream 不再只验证 `requested_order_type / requested_time_in_force / requested_limit_price`、ask/bid marketability branch 与 ask/bid depth execution path 还在
  - 同一条桥现在也必须继续保留 buy-side zero-volume hard rejection，并证明相邻的 sell-side volume-cap partial exit 不会在 exact-order bridge 上被误伤成伪 diff
  - V1 仍继续走 repo-local `fixed_orders_from_signal_hints` bridge，因此 exact-order baseline 仍固定在“同一条 exact order stream + 同一组 order-intent hints + 同一条 legacy fill 基线”
- 新增 / 修正的 runtime 证据：
  - exact-order zero-volume runtime 现稳定冻结 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_order_type_counts = {market: 1}`、`requested_time_in_force_counts = {day: 1}`、`rejections[0].reason_code = no_volume`、`rejections[0].metadata.reference_price_source = open` 与 `rejections[0].metadata.next_bar_trade_date = 2024-01-03`
  - exact-order zero-volume runtime 同时稳定暴露 V1 fixed baseline 仍把同一 slice 压成 `partial_fill_volume_cap`，因此这条 case 仍是 `intentional_divergence + verified`
  - exact-order sell volume-cap runtime 现稳定冻结 `requested_order_type_counts = {market: 2}`、`requested_time_in_force_counts = {day: 2}`、`fills[1].metadata.reference_price_source = open`、`fills[1].metadata.liquidity_pool = volume`、`rejections[0].reason_code = partial_fill_volume_cap` 与 `summary.end_equity = 20.0`
  - exact-order sell volume-cap runtime 的真实结果已从原计划的 divergence 修正为 `expected_parity + match`，说明 exact-order bridge 在这条 sell-side open-only partial-exit surface 上已经 benign
- suite summary 现更新为：
  - `case_count = 108`
  - `comparison_type_counts.expected_parity = 51`
  - `comparison_type_counts.intentional_divergence = 57`
  - `intentional_divergence_reason_counts.zero_volume_rejection = 3`
  - `intentional_divergence_reason_counts.sell_open_only_volume_cap = 2`
  - `coverage_counts.portfolio_shape.single_symbol = 26`
  - `coverage_counts.trade_pattern.hold = 15`
  - `coverage_counts.trade_pattern.round_trip = 21`
  - `coverage_counts.cash_shape.full_fill = 65`
  - `coverage_counts.orderbook_shape.zero_volume_open_only = 3`
  - `coverage_counts.orderbook_shape.sell_open_only_volume_cap = 3`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果 exact-order bridge 只冻结 pure orderbook price-path fidelity，就仍无法回答 policy-generated exact-order path 会不会把 buy-side open-only zero-volume hard rejection 压回默认 legacy baseline
  - 如果 exact-order bridge 只继续补 remaining divergence、而不验证相邻 benign guardrail surface，就仍无法回答 sell-side open-only volume-cap partial exit 会不会被桥误伤成伪 diff
  - 因此这轮要补的不是“再多两个 liquidity 变体”，而是 exact-order open-only liquidity-runtime 的 `remaining divergence + benign parity pair`
- 验证：
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_open_only_liquidity_runtime_20260420` -> `case_count=108`、`expected_parity=51`、`intentional_divergence=57`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
  - manual documentation-contract invocation -> `tests/test_documentation_contracts.py` 中 3 个合同测试函数全部通过

### 2026-04-20 - shadow legacy trade_function exact-order open-only liquidity closure follow-up

- fixed shadow registry 现从 108 个 case 扩到 110 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_volume_cap_hold_parity`
  - `legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence`
- exact-order policy-generated hint bridge 本轮继续复用原有 materialize -> legacy hint injection helper，但冻结边界继续从 open-only liquidity-runtime pair 前移到了最小 matrix closure：
  - policy-generated exact-order stream 不再只证明 buy-side `no_volume` 与 sell-side volume-cap benign surface
  - 同一条桥现在也继续证明 buy-side volume-cap partial fill 不会被误伤成伪 diff，同时 sell-side zero-volume hard rejection 仍不会退化回 legacy baseline
  - V1 仍继续走 repo-local `fixed_orders_from_signal_hints` bridge，因此 exact-order baseline 仍固定在“同一条 exact order stream + 同一组 order-intent hints + 同一条 legacy fill / rejection 基线”
- 新增 / 修正的 runtime 证据：
  - exact-order buy volume-cap runtime 现稳定冻结 `input_summary.signal_input_mode = legacy_trade_function`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_order_type_counts = {market: 1}`、`requested_time_in_force_counts = {day: 1}`、`fills[0].metadata.reference_price_source = open`、`fills[0].metadata.liquidity_pool = volume`、`rejections[0].reason_code = partial_fill_volume_cap` 与 `summary.end_equity = 15.0`
  - exact-order buy volume-cap runtime 的真实结果已从原计划预估修正为 `expected_parity + match`，说明 exact-order bridge 在这条 buy-side open-only partial-fill surface 上也已经 benign
  - exact-order sell zero-volume runtime 现稳定冻结 `requested_order_type_counts = {market: 2}`、`requested_time_in_force_counts = {day: 2}`、`rejections[0].reason_code = no_volume`、`rejections[0].metadata.reference_price_source = open`、`rejections[0].metadata.next_bar_trade_date = 2024-01-05` 与 buy-leg retention `summary.end_equity = 20.0`
  - exact-order sell zero-volume runtime 的真实 divergence 已收口到 structured rejection：`summary / curve / fills` 均继续 match，只有 V1 `partial_fill_volume_cap` 与 V2 `no_volume` 仍稳定分叉
- suite summary 现更新为：
  - `case_count = 110`
  - `comparison_type_counts.expected_parity = 52`
  - `comparison_type_counts.intentional_divergence = 58`
  - `intentional_divergence_reason_counts.open_only_volume_cap = 2`
  - `intentional_divergence_reason_counts.sell_zero_volume_rejection = 3`
  - `coverage_counts.portfolio_shape.single_symbol = 28`
  - `coverage_counts.trade_pattern.hold = 16`
  - `coverage_counts.trade_pattern.round_trip = 22`
  - `coverage_counts.cash_shape.full_fill = 67`
  - `coverage_counts.orderbook_shape.open_only_volume_cap = 12`
  - `coverage_counts.orderbook_shape.sell_zero_volume_open_only = 3`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果 exact-order bridge 只冻结一组 representative open-only guardrail pair，就仍无法回答另两个象限会不会退化
  - 现在这两个 remaining quadrant 已用真实 legacy adapter exact-order path 补齐，因此边界从“runtime pair”推进到了“最小 closure”
  - replace-gate 现终于可以把 exact-order open-only liquidity surface 说成“最小闭环”，而不只是“有代表样本”
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - manual test invocation -> 手工调用 `test_shadow_case_registry_is_stable`、`test_shadow_suite_manifest_summarizes_coverage_contract`、4 条 exact-order open-only liquidity 相关 case test 与 `tests/test_documentation_contracts.py` 中 3 个合同测试函数，全部通过
  - 直接 `run_shadow_case(...)` 验证两条新增 case -> `volume_cap_hold_parity` 为 `expected_parity`、`sell_zero_volume_round_trip_divergence` 为 `intentional_divergence`，且均 `unexpected_diff_count = 0`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_open_only_liquidity_closure_20260420` -> `case_count=110`、`expected_parity=52`、`intentional_divergence=58`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
  - 当前 Windows 环境下 targeted pytest 子集在 session finish 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + manual test invocation + direct case smoke + full suite + manual docs-contract invocation` 作为主验收依据

### 2026-04-20 - shadow legacy trade_function exact-order limit-marketability closure follow-up

- fixed shadow registry 现从 110 个 case 扩到 112 个 case，新增：
  - `legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence`
  - `legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence`
- exact-order policy-generated hint bridge 本轮继续复用原有 materialize -> legacy hint injection helper，但冻结边界这轮不是转向全新 surface，而是把此前 representative limit-marketability runtime 纠正为最小 closure：
  - policy-generated exact-order stream 不再只证明 buy-side `limit + IOC` ask-side immediate expiry 与 sell-side `limit + DAY` bid-side single-bar expiry
  - 同一条桥现在也继续证明 buy-side `limit + DAY` ask-side single-bar expiry 不会退化回 legacy open-price fill，同时 sell-side `limit + IOC` bid-side immediate expiry 也不会退化回 legacy same-bar exit
  - V1 仍继续走 repo-local `fixed_orders_from_signal_hints` bridge，因此 exact-order baseline 仍固定在“同一条 exact order stream + 同一组 order-intent hints + 同一条 legacy fill / rejection 基线”
- 新增 / 修正的 runtime 证据：
  - exact-order DAY buy runtime 现稳定冻结 `input_summary.signal_input_mode = legacy_trade_function`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_order_type_counts = {limit: 1}`、`requested_time_in_force_counts = {day: 1}`、`requested_limit_price_count = 1`、`rejections[0].reason_code = limit_not_reached` 与 `rejections[0].metadata.reference_price_source = ask_price`
  - exact-order IOC sell runtime 现稳定冻结 `input_summary.signal_input_mode = legacy_trade_function`、`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_order_type_counts = {limit: 1, market: 1}`、`requested_time_in_force_counts = {day: 1, ioc: 1}`、`requested_limit_price_count = 1`、`rejections[0].reason_code = ioc_expired` 与 `rejections[0].metadata.reference_price_source = bid_price`
- suite summary 现更新为：
  - `case_count = 112`
  - `comparison_type_counts.expected_parity = 52`
  - `comparison_type_counts.intentional_divergence = 60`
  - `intentional_divergence_reason_counts.day_buy_limit_not_marketable = 2`
  - `intentional_divergence_reason_counts.ioc_sell_limit_not_marketable = 2`
  - `coverage_counts.portfolio_shape.single_symbol_limit_day_buy_not_marketable = 2`
  - `coverage_counts.portfolio_shape.single_symbol_limit_ioc_sell_not_marketable = 2`
  - `coverage_counts.cash_shape.day_single_bar_expiry = 5`
  - `coverage_counts.cash_shape.ioc_immediate_cancel = 5`
  - `unexpected_diff_case_count = 0`
  - `unexpected_diff_total = 0`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果 exact-order limit-marketability 只冻结一组 representative pair，就仍无法回答另两个象限会不会退化
  - 现在这两个 remaining branch 已用真实 legacy adapter exact-order path 补齐，因此边界从“representative pair”推进到了“`IOC / DAY x buy / sell` 最小 closure”
  - replace-gate 现终于可以把 exact-order side-specific limit-marketability surface 说成“最小闭环”，而不只是“有代表样本”
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - manual test invocation -> 手工调用 `test_shadow_case_registry_is_stable`、`test_shadow_suite_manifest_summarizes_coverage_contract`、2 条新增 exact-order limit-marketability case test 与 `tests/test_documentation_contracts.py` 中 3 个合同测试函数，全部通过
  - 直接 `run_shadow_case(...)` 验证两条新增 case -> `limit_day_buy_not_marketable_divergence` 与 `limit_ioc_sell_not_marketable_divergence` 均为 `intentional_divergence`，且均 `unexpected_diff_count = 0`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_limit_marketability_closure_20260420` -> `case_count=112`、`expected_parity=52`、`intentional_divergence=60`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
  - 当前 Windows 环境下 targeted pytest 子集在 session finish 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + manual test invocation + direct case smoke + full suite + manual docs-contract invocation` 作为主验收依据

### 2026-04-20 - post-112-case high-ROI blind spot selection follow-up

- 本轮不改 V2 代码，只做进入下一轮主线前的排序与选线，并新建：
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_NEXT_HIGH_ROI_BLIND_SPOT_SELECTION_PLAN_2026-04-20.md`
- 当前排序结论明确为：
  - 第 1 名：`cash-runtime divergence / convergence contract closure`
  - 第 2 名：exact-order generic multi-order cash/runtime closure
  - 第 3 名：直接提升 `ledger.cash` 为 suite-wide expected-parity contract（当前不应推进）
  - 第 4 名：重开 `Phase 4` forced-closeout / house-rule（继续 deferred）
- 本轮为什么把 cash-runtime contract closure 放到第 1 名：
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md` 已明确写出：当前更高收益的顺序，是先冻结最小 cash-runtime divergence / convergence 路径，再决定哪些 `ledger.cash` 字段值得进入更广的 parity 约束
  - 112-case 阶段之后，exact-order order-intent / marketability / price-path / open-only liquidity 的单标 execution 局部边界已相对收口；继续在这些面上机械补局部矩阵，replace-gate 收益已明显下降
  - 当前真正还没被正式收口成合同边界的，是 cash-runtime family：哪些 row 应该 intentional divergence、哪些 later row 应该 convergence、哪些相邻 benign surface 不应被误提成伪 diff
- 因而下一轮主线已正式选为：
  - `cash-runtime divergence / convergence contract closure`
- 这轮进一步说明当前边界为什么仍不对：
  - 如果下一步直接重开 `Phase 4`，会在没有新 shadow diff 的情况下过早放大状态空间
  - 如果下一步直接把 `ledger.cash` 提升成 suite-wide parity，又会把当前已知 intentional divergence 错误地提升成 bug
  - 如果下一步继续机械补单标 execution 变体，又会继续增加 case 数量，却不会实质提升 replace-gate 对 portfolio runtime 的判断力
- 因此当前更高收益的顺序，已经明确不是“继续补 execution matrix”，而是“先把 cash-runtime blind spot 收口成更清晰的 contract surface”

### 2026-04-21 - cash-runtime divergence / convergence contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 执行，不新增 V2 engine 会计语义，也不扩 fixed shadow case 数量；核心目标是把已有 cash-runtime family 从离散 evidence 收口成 machine-readable contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `cash_runtime_contract` selector
    - 新增 cash-runtime contract family 映射
    - `case_manifest.json` 新增 `cash_runtime_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.cash_runtime_contract_case_count`
      - `summary.cash_runtime_contract_counts`
      - `summary.cash_runtime_contract_focus_counts`
      - `cases[*].cash_runtime_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative case-manifest contract checks
    - 新增 suite-level contract closure summary checks
    - 新增 `cash_runtime_contract` selector smoke
- 本轮把 cash-runtime family 明确冻结成以下最小 closure：
  - `cash_runtime_contract_case_count = 23`
  - `benign_parity = 3`
  - `divergence_only = 4`
  - `divergence_then_convergence = 16`
  - focus counts：
    - `run_end_pending_proceeds_carry = 1`
    - `same_day_proceeds_reuse = 3`
    - `same_day_proceeds_run_end_carry = 3`
    - `settlement_lag_two_day_carry = 1`
    - `same_day_proceeds_settlement_lag_runtime = 3`
    - `same_day_proceeds_partial_reuse_settlement_mix = 3`
    - `same_day_proceeds_partial_reuse_mixed_source_reentry = 3`
    - `same_day_proceeds_partial_reuse_settled_cash_precedence = 3`
    - `same_day_proceeds_pending_bucket_order = 3`
- 这轮为什么说明“现有边界本身就不对”：
  - 之前 `coverage_counts.cash_shape` 只能说明“某类 cash case 出现了几次”，却不能直接回答它属于 benign parity、divergence-only，还是 divergence-then-convergence
  - individual tests / docs 虽然已经有证据，但 replace-gate 仍不能直接从 manifest 层消费这些合同边界
  - 如果此时直接把 `ledger.cash` 提升成 suite-wide parity，会把当前已知 intentional divergence 错误升级成 bug
  - 如果继续机械补 cash/execution matrix，只会继续增加 case 数量，而不会提升 replace-gate 对 cash-runtime family 的判断力
- 因此本轮的真正产出不是“多几个 cash case”，而是“让 replace-gate 终于能 machine-readably 区分 cash-runtime family 内的三种合同形状”。
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python tests/test_documentation_contracts.py` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - 4 条 representative case-manifest contract checks（`not_applicable / benign_parity / divergence_only / divergence_then_convergence`）
    - 全量 `112-case` `run_shadow_suite(engine_mode="v2_shadow")` contract summary 验证
    - `main(["--case", "legacy_next_open_hold", "--engine", "v1|v2"])` selector smoke
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` 23-case selector smoke
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + manual harness + docs contracts` 作为主验收依据
- 本轮完成后，fixed shadow 的 case 总数不变，但 cash-runtime blind spot 已从“散落的已知证据集合”推进到“manifest 可直接读取的 contract surface”；下一轮如继续推进，应优先考虑更一般的 runtime / portfolio blind spot，而不是回到机械补 execution matrix。

### 2026-04-21 - portfolio runtime contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 执行，不新增 engine runtime 语义，也不扩 fixed shadow case 数量；目标是把已有更一般 runtime / portfolio evidence 收口成 machine-readable contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `portfolio_runtime_contract` selector
    - `case_manifest.json` 新增 `portfolio_runtime_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.portfolio_runtime_contract_case_count`
      - `summary.portfolio_runtime_contract_counts`
      - `summary.portfolio_runtime_contract_focus_counts`
      - `cases[*].portfolio_runtime_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative portfolio-runtime contract checks
    - 新增 suite-level portfolio-runtime summary checks
    - 新增 `portfolio_runtime_contract` selector smoke
- 本轮实际收口的 portfolio-runtime family：
  - `portfolio_runtime_contract_case_count = 9`
  - `benign_parity = 5`
  - `divergence_then_convergence = 4`
  - focus counts：
    - `same_day_cash_chain_partial_fill = 2`
    - `rank_competition_candidate_filter = 3`
    - `same_day_multi_order_funding_chain = 2`
    - `topn_same_day_multi_order_funding_chain = 2`
- 这轮为什么说明“现有边界本身就不对”：
  - 之前更一般 portfolio evidence 虽然已经存在，但主要分散在 case id、coverage axes、tests 与 docs 文字里
  - replace-gate 仍不能直接从 manifest 层回答哪些 portfolio cases 是 benign parity、哪些是 intermediate divergence 后再 convergence
  - 如果此时直接跳到 exact-order generic multi-order closure，会在非 exact-order 的更一般 portfolio family 还没正式收口前继续横向扩面
  - 所以更合理的顺序，是先把已存在的 multi-order cash-chain parity、rank-competition parity 与 same-day funding-chain continuity 这组更一般 evidence 收口成 contract surface
- 因而本轮产出不是“新增 portfolio case”，而是“让 replace-gate 终于能 machine-readably 读取更一般 runtime / portfolio family 的合同边界”。
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python tests/test_documentation_contracts.py` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - representative case-manifest checks（`not_applicable / benign_parity / divergence_then_convergence`）
    - 全量 `112-case` `run_shadow_suite(engine_mode="v2_shadow")` portfolio-runtime summary 验证
    - `main(["--case", "portfolio_runtime_contract", "--engine", "v1"])` selector smoke
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + manual harness + docs contracts` 作为主验收依据
- 本轮完成后，更一般 runtime / portfolio blind spot 已不再只是“散落的已知案例集合”，而是 manifest 可直接读取的 contract surface；下一轮如继续推进，应转向真正新增的 runtime blind spot，而不是回到机械补局部 execution matrix。

### 2026-04-21 - exact-order generic multi-order contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_MULTI_ORDER_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 执行，不新增 case，也不改 runtime 语义；目标是把已有 exact-order generic multi-order supporting evidence 收口成 machine-readable contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `exact_order_multi_order_contract` selector
    - `case_manifest.json` 新增 `exact_order_multi_order_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.exact_order_multi_order_contract_case_count`
      - `summary.exact_order_multi_order_contract_counts`
      - `summary.exact_order_multi_order_contract_focus_counts`
      - `cases[*].exact_order_multi_order_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative exact-order multi-order contract checks
    - 新增 suite-level contract summary checks
    - 新增 `exact_order_multi_order_contract` selector smoke
- 本轮实际收口的 exact-order generic multi-order family：
  - `exact_order_multi_order_contract_case_count = 2`
  - `benign_parity = 1`
  - `divergence_then_convergence = 1`
  - focus counts：
    - `same_day_cash_chain_partial_fill = 1`
    - `same_day_multi_order_funding_chain = 1`
- 这轮为什么说明“现有边界本身就不对”：
  - 之前这两条 case 虽然已经存在，但它们主要被埋在 broader portfolio-runtime family 里
  - replace-gate 仍不能直接从 manifest 回答 exact-order generic multi-order bridge 自己是否已经具备最小 parity + divergence closure
  - 如果不单独收口，就仍只能说“这两条 case 通过了”，却不能 machine-readably 说“这条 exact-order generic multi-order supporting line 已闭环到什么程度”
  - 因此本轮不是重复上一轮 portfolio-runtime contract，而是把 exact-order bridge 自己的 generic multi-order family 从 broader family 里独立出来，正式定义成合同边界
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python tests/test_documentation_contracts.py` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - representative case-manifest checks（`not_applicable / benign_parity / divergence_then_convergence`）
    - 全量 `112-case` `run_shadow_suite(engine_mode="v2_shadow")` exact-order multi-order summary 验证
    - `main(["--case", "exact_order_multi_order_contract", "--engine", "v1"])` selector smoke
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
- 本轮完成后，replace-gate 已不再只“知道 generic multi-order exact-order runtime 有两条 supporting evidence”，而是能直接从 manifest 读出：这条 exact-order bridge 现在已经具备 `1 条 benign parity + 1 条 divergence_then_convergence` 的最小 closure；下一轮如继续推进，应再转向真正新增的 exact-order blind spot，而不是继续重复做 contract 收口。


### 2026-04-21 - exact-order pure orderbook price-path closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDERBOOK_PRICE_PATH_CLOSURE_PLAN_2026-04-21.md` 执行，不新增 selector，也不改 runtime 语义；目标是把 exact-order pure orderbook price-path 从 representative pair 推进到最小 closure。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence`
    - 新增 `legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 2 条 exact-order pure orderbook price-path case assertions
    - 更新 registry / suite summary / coverage contract 到 `114-case` 阶段
- 本轮实际补齐的 exact-order pure orderbook price-path closure pair：
  - `legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence`
  - `legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence`
- 本轮为什么说明“现有边界本身就不对”：
  - 之前 exact-order line 虽然已经有 ask-spread cash-limit partial fill 与 sell-side bid-depth VWAP 两条 representative pair，但它们仍不能替代更纯的 buy-side ask-depth walking 与 symmetric bid/ask reference split
  - 如果此时停下，就仍只能说 exact-order bridge 已覆盖一组 price-path sample，而不能说 pure orderbook price-path 已具备最小 closure
  - 因而本轮真正补齐的不是“再多两条 orderbook case”，而是“让 replace-gate 终于能把 exact-order pure orderbook price-path 说成最小闭环，而不是 representative pair”
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - `legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence` -> `intentional_divergence + unexpected_diff_count = 0`
    - `legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence` -> `intentional_divergence + unexpected_diff_count = 0`
    - 全量 `114-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
- 本轮完成后，exact-order pure orderbook price-path 已不再只停留在 representative pair，而是已具备最小 closure；下一轮如继续推进，应继续优先寻找真正新增的 runtime / portfolio blind spot，而不是重复在已闭环 surface 上机械补矩阵。


### 2026-04-21 - exact-order single-symbol cash-runtime base closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_SINGLE_SYMBOL_CASH_RUNTIME_PLAN_2026-04-21.md` 执行，不新增 selector，也不改 runtime 语义；目标是把 exact-order cash-runtime supporting line 从“偏重 multi-symbol same-day proceeds family”推进到“也覆盖 single-symbol base carry / settlement-lag family”。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence`
    - 新增 `legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 2 条 exact-order single-symbol cash-runtime case assertions
    - 更新 registry / suite summary / `cash_runtime_contract` selector contract 到 `116-case` 阶段
- 本轮实际补齐的 exact-order single-symbol cash-runtime base pair：
  - `legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence`
  - `legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence`
- 本轮为什么说明“现有边界本身就不对”：
  - 之前 exact-order cash-runtime evidence 虽然已经覆盖更复杂的 multi-symbol same-day proceeds family，但仍没有 single-symbol base carry / settlement-lag evidence
  - 如果此时停下，就仍只能说 exact-order bridge 在 complex rotation family 上有证据，而不能说它也稳定承接更基础的 single-symbol base cash-runtime contract
  - 因而本轮真正补齐的不是“再多两条 cash case”，而是“让 replace-gate 终于能直接判断 exact-order hint bridge 是否也覆盖 single-symbol base carry / settlement-lag family”
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - `legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence` -> `intentional_divergence + unexpected_diff_count = 0`
    - `legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence` -> `intentional_divergence + unexpected_diff_count = 0`
    - 全量 `116-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
- 本轮完成后，exact-order cash-runtime supporting line 已不再只偏向 multi-symbol same-day proceeds family，而是也开始以 single-symbol base pair 明确证明：hint bridge 不会把更基础的 terminal carry / later-settlement contract 压回 fixed-order bridge；下一轮如继续推进，应继续优先寻找真正新增的 runtime / portfolio blind spot，而不是回到已闭环 contract surface 上机械补矩阵。

### 2026-04-21 - post-116-case exact-order top_n funding-chain selection

- 本轮不改 V2 代码，只做进入下一轮主线前的选线与计划落盘，并新建：
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_TOPN_FUNDING_CHAIN_PLAN_2026-04-21.md`
- 当前选线结论明确为：
  - 下一轮最高 ROI blind spot 是 `legacy trade_function exact-order top_n same-day funding-chain divergence`
- 本轮为什么把这条线放到第 1 位：
  - 当前 `116-case` replace-gate 已分别具备：
    - `legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity`
    - `legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence`
  - 也就是说，exact-order line 已分别证明：
    - policy-resolved loser candidate filtering 是 benign parity
    - generic multi-order later-buy 会继承前序 buy 改写后的 funding state
  - 但它还没有证明：
    - 这两者叠加到真实 `TopNEqualWeightPortfolioPolicy` 生成路径后，exact-order hint bridge 是否仍稳定
- 这轮进一步说明当前边界为什么仍不对：
  - non-exact-order top_n family 已经有：
    - `legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence`
    - `legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence`
  - 但 exact-order top_n family 仍没有对应 case
  - 因而当前边界还不能被准确说成“exact-order 已覆盖真实 top_n funding-chain blind spot”，只能说“exact-order 已分别覆盖 top_n 邻近 benign parity surface 与 generic funding continuity”
  - 这会让当前 `portfolio_runtime_contract` 的 `topn_same_day_multi_order_funding_chain = 2` 看起来像 family 已够完整，实际上 exact-order 这条高信号输入边界仍未接上
- 因此下一轮实施应锁定：
  - 新增 `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence`
  - 继续复用 `_clone_policy_generated_case_with_exact_order_legacy_trade_function_input(...)`
  - 不新开 selector，只更新既有 `portfolio_runtime_contract` family
- 本轮产出不是“继续补 execution matrix”，也不是“再做一轮 contract closure”，而是把 exact-order line 从“两个相邻 surface 各自成立”推进到“真实 top_n policy-generated path 也接通”。

### 2026-04-21 - exact-order top_n funding-chain closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_TOPN_FUNDING_CHAIN_PLAN_2026-04-21.md` 执行，不新增 selector，也不改 runtime 语义；目标是把 exact-order supporting line 从“rank-competition benign parity + generic multi-order funding continuity 各自成立”推进到“真实 exact-order top_n same-day funding-chain blind spot 也已冻结”。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence`
    - 将该 case 接入 `portfolio_runtime_contract` family
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 1 条 exact-order top_n funding-chain case assertion
    - 更新 registry / suite summary / `portfolio_runtime_contract` selector contract 到 `117-case` 阶段
- 本轮实际补齐的 exact-order top_n funding-chain blind spot：
  - `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence`
- 本轮为什么说明“现有边界本身就不对”：
  - 之前 exact-order line 虽然已经分别有 rank-competition benign parity 与 generic multi-order funding continuity，但它们还没有在真实 `TopNEqualWeightPortfolioPolicy` 生成路径上接到一起
  - 如果此时停下，就仍只能说 exact-order bridge 在两个邻近 surface 上各有证据，而不能说它也稳定承接真实 top_n later-buy funding chain
  - 因而本轮真正补齐的不是“再多一条 top_n case”，而是“让 replace-gate 终于能直接判断 exact-order hint bridge 是否也覆盖真实 top_n same-day funding-chain family”
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence` -> `intentional_divergence + unexpected_diff_count = 0`
    - 全量 `117-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证
    - `main(["--case", "portfolio_runtime_contract", "--engine", "v1"])` selector smoke -> `case_count = 10`
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
- 本轮完成后，exact-order supporting line 已不再只分别证明 candidate filtering benignity 与 generic funding continuity，而是也开始以真实 policy-generated top_n path 直接证明：hint bridge 不会把更复杂的 exact-order top_n later-buy funding chain 压回非 exact-order bridge；下一轮如继续推进，应继续优先寻找新的 runtime / portfolio blind spot，而不是回到已闭环 surface 上机械补矩阵。

### 2026-04-21 - exact-order cash-runtime contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 执行，不新增 case，也不改 runtime 语义；目标是把 broad `cash_runtime_contract` 与 narrow `exact_order_multi_order_contract` 之间缺失的 broader exact-order cash-runtime bridge family 收口成 machine-readable contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `exact_order_cash_runtime_contract` selector
    - `case_manifest.json` 新增 `exact_order_cash_runtime_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.exact_order_cash_runtime_contract_case_count`
      - `summary.exact_order_cash_runtime_contract_counts`
      - `summary.exact_order_cash_runtime_contract_focus_counts`
      - `cases[*].exact_order_cash_runtime_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative exact-order cash-runtime contract family assertions
    - 更新 suite summary contract
    - 新增 `exact_order_cash_runtime_contract` selector smoke
- 本轮为什么说明“现有边界本身就不对”：
  - broad `cash_runtime_contract` 虽然已经 machine-readable，但它混合了 fixed-order、non-exact adapter path 与 exact-order hint bridge，不能直接回答 exact-order bridge 本身是否也已闭环
  - `exact_order_multi_order_contract` 虽然已经 machine-readable，但它只覆盖 generic multi-order exact-order bridge，不能代表 broader exact-order cash-runtime family
  - 如果此时停下，就仍只能从 two-level indirect surface 去推断 exact-order cash-runtime bridge，而不能直接 machine-readably 判断这条桥本身是否具备 `benign_parity + divergence_only + divergence_then_convergence` 的最小 closure
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - manual harness validation -> 通过，已覆盖：
    - 全量 `117-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证
      - `case_count = 117`
      - `expected_parity = 52`
      - `intentional_divergence = 65`
      - `unexpected_diff_total = 0`
      - `exact_order_cash_runtime_contract_case_count = 9`
    - `main(["--case", "exact_order_cash_runtime_contract", "--engine", "v1"])` selector smoke
      - `case_count = 9`
      - `exact_order_cash_runtime_contract_counts = { benign_parity: 1, divergence_only: 2, divergence_then_convergence: 6 }`
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
- 本轮完成后，fixed shadow 的 case 总数仍保持 `117` 不变，但 replace-gate 已不再只能从 broad cash-runtime family 或 narrow generic multi-order exact-order family 间接推断，而是能直接 machine-readably 判断：exact-order hint bridge 本身是否也具备 broader cash-runtime minimal closure；下一轮如继续推进，应继续优先寻找新的 runtime / portfolio blind spot 或真实 shadow diff 暴露的新 contract gap，而不是回到已闭环 contract surface 上机械补矩阵。

### 2026-04-21 - exact-order portfolio-runtime contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 执行，不新增 case，也不改 runtime 语义；目标是把 broad `portfolio_runtime_contract` 与 narrow `exact_order_multi_order_contract` 之间缺失的 broader exact-order portfolio-runtime bridge family 收口成 machine-readable contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `exact_order_portfolio_runtime_contract` selector
    - `case_manifest.json` 新增 `exact_order_portfolio_runtime_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.exact_order_portfolio_runtime_contract_case_count`
      - `summary.exact_order_portfolio_runtime_contract_counts`
      - `summary.exact_order_portfolio_runtime_contract_focus_counts`
      - `cases[*].exact_order_portfolio_runtime_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative exact-order portfolio-runtime contract family assertions
    - 更新 suite summary contract
    - 新增 `exact_order_portfolio_runtime_contract` selector smoke
- 本轮为什么说明“现有边界本身就不对”：
  - broad `portfolio_runtime_contract` 虽然已经 machine-readable，但它混合了 fixed-order、non-exact adapter path 与 exact-order hint bridge，不能直接回答 exact-order bridge 本身是否也已闭环
  - `exact_order_multi_order_contract` 虽然已经 machine-readable，但它只覆盖 generic multi-order exact-order bridge，不能代表 broader exact-order portfolio-runtime family
  - 如果此时停下，就仍只能从 two-level indirect surface 去推断 exact-order portfolio-runtime bridge，而不能直接 machine-readably 判断这条桥本身是否具备 `benign_parity + divergence_then_convergence` 的最小 closure
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q` -> 通过（`3 passed`）
  - manual harness validation -> 通过，已覆盖：
    - 全量 `117-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证：`expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0`、`exact_order_portfolio_runtime_contract_case_count = 4`
    - `main(["--case", "exact_order_portfolio_runtime_contract", "--engine", "v1"])` selector smoke -> `case_count = 4`、`exact_order_portfolio_runtime_contract_counts = { benign_parity: 2, divergence_then_convergence: 2 }`
- 本轮完成后，fixed shadow 的 case 总数仍保持 `117` 不变，但 replace-gate 将不再只能从 broad portfolio-runtime family 或 narrow generic multi-order exact-order family 间接推断，而是能直接 machine-readably 判断：exact-order hint bridge 本身是否也具备 broader portfolio-runtime minimal closure。

### 2026-04-21 - exact-order execution-runtime contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_EXECUTION_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 执行，不新增 case，也不改 runtime 语义；目标是把 order-intent / limit-marketability / pure orderbook price-path / open-only liquidity 这组分散的 exact-order execution closure 收口成 broader machine-readable contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `exact_order_execution_runtime_contract` selector
    - `case_manifest.json` 新增 `exact_order_execution_runtime_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.exact_order_execution_runtime_contract_case_count`
      - `summary.exact_order_execution_runtime_contract_counts`
      - `summary.exact_order_execution_runtime_contract_focus_counts`
      - `cases[*].exact_order_execution_runtime_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative exact-order execution-runtime contract family assertions
    - 更新 suite summary contract
    - 新增 `exact_order_execution_runtime_contract` selector smoke
- 本轮为什么说明“现有边界本身就不对”：
  - exact-order order-intent / marketability / orderbook / open-only liquidity 虽然都已有各自 closure note，但它们仍只是四份 local closure，manifest 还不能直接回答 broader exact-order execution bridge 本身是否已经闭环
  - `exact_order_cash_runtime_contract` 与 `exact_order_portfolio_runtime_contract` 虽然已经 machine-readable，但它们回答的是 funding / carry / portfolio continuity，不是 execution-side 的 requested intent、marketability、depth walking 与 open-only guardrail fidelity
  - 如果此时停下，就仍只能从四组 local closure note 去人工拼接 exact-order execution bridge，而不能直接 machine-readably 判断这条桥本身是否具备 `benign_parity + divergence_only` 的最小 closure
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q` -> 通过（`3 passed`）
  - manual harness / direct script validation -> 通过，已覆盖：
    - representative per-case contract checks：`legacy_next_open_hold`、`legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence`、`legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence`、`legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence`、`legacy_next_open_trade_function_exact_order_volume_cap_hold_parity`、`legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence`
    - 全量 `117-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证：`expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0`、`exact_order_execution_runtime_contract_case_count = 14`
    - `main(["--case", "exact_order_execution_runtime_contract", "--engine", "v1"])` selector smoke -> `case_count = 14`、`exact_order_execution_runtime_contract_counts = { benign_parity: 2, divergence_only: 12 }`
  - 当前 Windows 环境下 pytest `tmp_path` setup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
- 本轮完成后，fixed shadow 的 case 总数仍保持 `117` 不变，但 replace-gate 将不再只能从 exact-order order-intent / marketability / orderbook / liquidity 四组 local closure note 间接拼接，而是能直接 machine-readably 判断：exact-order hint bridge 本身是否也具备 broader execution-runtime minimal closure。

### 2026-04-21 - exact-order bridge contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_BRIDGE_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 执行，不新增 case，也不改 runtime 语义；目标是把已经 machine-readable 的 `exact_order_cash_runtime_contract` / `exact_order_portfolio_runtime_contract` / `exact_order_execution_runtime_contract` 三个相邻 surface 再向上收口成更高层的 broader exact-order hint bridge contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `exact_order_bridge_contract` selector
    - `case_manifest.json` 新增 `exact_order_bridge_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.exact_order_bridge_contract_case_count`
      - `summary.exact_order_bridge_contract_counts`
      - `summary.exact_order_bridge_contract_focus_counts`
      - `cases[*].exact_order_bridge_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative exact-order bridge contract family assertions
    - 更新 suite summary contract
    - 新增 `exact_order_bridge_contract` selector smoke
- 本轮为什么说明“现有边界本身就不对”：
  - `exact_order_cash_runtime_contract`、`exact_order_portfolio_runtime_contract` 与 `exact_order_execution_runtime_contract` 虽然都已经 machine-readable，但它们各自回答的是 cash-side、portfolio-side 与 execution-side 是否闭环，而不是 exact-order hint bridge 作为一条完整 bridge 是否已经闭环
  - `exact_order_multi_order_contract` 虽然也已 machine-readable，但它只覆盖 generic multi-order 这条 exact-order 子桥，不能替代更高层的 broader exact-order hint bridge summary
  - 如果此时停下，replace-gate 仍要跨三个 selector 人工拼接 maturity judgment；也就是说 evidence 已经存在，但真正服务 replace-gate 的 higher-level bridge boundary 还没有被 machine-readably 冻结出来，这就是现有边界本身不对的地方
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q` -> 通过（`3 passed`）
  - manual harness / direct script validation -> 通过，已覆盖：
    - representative per-case contract checks：`legacy_next_open_hold`、`legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity`、`legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity`、`legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence`、`legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence`、`legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence`
    - 全量 `117-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证：`expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0`、`exact_order_bridge_contract_case_count = 27`
    - `main(["--case", "exact_order_bridge_contract", "--engine", "v1"])` selector smoke -> `case_count = 27`、`exact_order_bridge_contract_counts = { benign_parity: 5, divergence_only: 14, divergence_then_convergence: 8 }`
  - 当前 Windows 环境下 pytest `tmp_path` setup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
- 本轮完成后，fixed shadow 的 case 总数仍保持 `117` 不变，但 replace-gate 将不再只能跨 `exact_order_cash_runtime_contract` / `exact_order_portfolio_runtime_contract` / `exact_order_execution_runtime_contract` 三个 selector 人工拼接，而是能直接 machine-readably 判断：exact-order hint bridge 本身是否已经具备 broader minimal closure。

### 2026-04-21 - execution-runtime contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXECUTION_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 执行，不新增 case，也不改 runtime 语义；目标是把 execution guardrails、order-type / TIF、side-specific limit-marketability、pure orderbook price-path 与 open-only liquidity 这组分散的 broader execution-side evidence 收口成 machine-readable contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `execution_runtime_contract` selector
    - `case_manifest.json` 新增 `execution_runtime_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.execution_runtime_contract_case_count`
      - `summary.execution_runtime_contract_counts`
      - `summary.execution_runtime_contract_focus_counts`
      - `cases[*].execution_runtime_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative execution-runtime contract family assertions
    - 更新 suite summary contract
    - 新增 `execution_runtime_contract` selector smoke
- 本轮为什么说明“现有边界本身就不对”：
  - `cash_runtime_contract` 与 `portfolio_runtime_contract` 已经能 direct-read broader runtime family，但 execution-side 之前仍只能靠 execution-guardrail、order-intent / TIF、marketability、orderbook、open-only liquidity 多份 local note 人工拼接
  - `exact_order_execution_runtime_contract` 甚至已经 machine-readable，但它回答的是 exact-order hint bridge 在 execution-side 是否闭环，不是 broader execution runtime family 本身是否闭环
  - 如果此时停下，就会继续维持一种错位：narrower exact-order execution surface 已能 direct-read，broader execution family 却仍只能靠文档叙事总括
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`3 passed`）
  - manual harness / direct script validation -> 通过，已覆盖：
    - 全量 `117-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证：`expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0`、`execution_runtime_contract_case_count = 42`
    - `main(["--case", "execution_runtime_contract", "--engine", "v1"])` selector smoke -> `case_count = 42`、`execution_runtime_contract_counts = { benign_parity: 4, divergence_only: 38 }`
  - 当前 Windows 环境下 pytest `tmp_path` setup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
- 本轮完成后，fixed shadow 的 case 总数仍保持 `117` 不变，但 replace-gate 将不再只能跨 execution guardrails、order-type / TIF、limit-marketability、pure orderbook 与 open-only liquidity 多份 local note 人工拼接，而是能直接 machine-readably 判断：broader execution-runtime family 本身是否已经具备 minimal closure。

### 2026-04-21 - control-runtime contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md` 执行，不新增 case，也不改 runtime 语义；目标是把 queue priority、control event、mixed lineage、stale-lineage ignore、post-cancel target resolution、terminal target boundary / precedence / kind / higher-order multi-branch 这组分散的 broader control evidence 收口成 machine-readable contract surface。
- 计划产物：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `control_runtime_contract` selector
    - `case_manifest.json` 新增 `control_runtime_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.control_runtime_contract_case_count`
      - `summary.control_runtime_contract_counts`
      - `summary.control_runtime_contract_focus_counts`
      - `cases[*].control_runtime_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative control-runtime contract checks
    - 更新 suite summary contract
    - 新增 `control_runtime_contract` selector smoke
- 本轮为什么说明“现有边界本身就不对”：
  - cash / portfolio / execution 这些 broader runtime families 虽然都已经 machine-readable，但 control-side 仍只能靠 queue / control-event / lineage / terminal-target 多份 local note 人工拼接
  - fixed shadow 虽然已经能稳定回答 resting-priority、replace-priority-reset、stale-lineage ignore、post-cancel target precedence，以及 higher-order multi-branch action invariance 等 control 问题，但 manifest 还不能直接回答这组 control evidence 本身是否已经具备 broader minimal closure
  - 因而当前错的不是“control case 不够”，而是真正服务 replace-gate 的 higher-level control boundary 还没有被独立冻结出来
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`3 passed`）
  - manual harness / direct validation -> 通过，已覆盖：
    - 全量 `117-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证：`expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0`、`control_runtime_contract_case_count = 34`
    - `main(["--case", "control_runtime_contract", "--engine", "v1"])` selector smoke -> `case_count = 34`、`control_runtime_contract_counts = { benign_parity: 34 }`
- 本轮完成后，fixed shadow 的 case 总数仍保持 `117` 不变，但 replace-gate 将不再只能跨 queue priority、control event、mixed lineage、stale-lineage ignore、post-cancel target resolution 与 terminal target 多份 local note 人工拼接，而是能直接 machine-readably 判断：broader control-runtime family 本身是否已经具备 minimal closure。

### 2026-04-22 - ledger-runtime contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEDGER_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-22.md` 执行，不新增 case，也不改 runtime 语义；目标是把 `cash_runtime_contract` 与 `portfolio_runtime_contract` 这两个相邻 carry / funding surface 再向上收口成更高层的 `ledger_runtime_contract` machine-readable contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `ledger_runtime_contract` selector
    - `case_manifest.json` 新增 `ledger_runtime_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.ledger_runtime_contract_case_count`
      - `summary.ledger_runtime_contract_counts`
      - `summary.ledger_runtime_contract_focus_counts`
      - `cases[*].ledger_runtime_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative ledger-runtime contract checks
    - 更新 suite summary contract
    - 新增 `ledger_runtime_contract` selector smoke
- 本轮为什么说明“现有边界本身就不对”：
  - `cash_runtime_contract` 与 `portfolio_runtime_contract` 虽然都已 machine-readable，但它们回答的是相邻 surface 是否成立，不是更高层 broader ledger / funding runtime family 本身是否已闭环
  - 当前真正剩下的高价值 gap，不是新的 control / execution 矩阵，而是 carry / settlement / mixed-source / funding-chain 这组 ledger evidence 仍没有独立 higher-level boundary
  - 因而当前错的不是“case 不够”，而是真正服务 replace-gate 的 ledger-runtime boundary 还没有被单独冻结出来
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct validation / selector smoke -> 通过，已覆盖：
    - non-overlapping union 检查：`cash_runtime_contract` 与 `portfolio_runtime_contract` 当前 union 无重叠
    - `ledger_runtime_contract` summary 预期：`case_count = 35`、`benign_parity = 8`、`divergence_only = 5`、`divergence_then_convergence = 22`
    - `main(["--case", "ledger_runtime_contract", "--engine", "v1"])` selector smoke -> `case_count = 35`
    - 全量 `117-case` `main(["--case", "all", "--engine", "v1"])` harness summary 验证：`expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0`、`ledger_runtime_contract_case_count = 35`
- 本轮完成后，fixed shadow 的 case 总数仍保持 `117` 不变，但 replace-gate 将不再只能跨 `cash_runtime_contract`、`portfolio_runtime_contract` 与 carry / settlement / funding-chain 多份 local note 人工拼接，而是能直接 machine-readably 判断：broader ledger-runtime family 本身是否已经具备 minimal closure。

### 2026-04-22 - broader runtime contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-22.md` 执行，不新增 case，也不改 runtime 语义；目标是把 `ledger_runtime_contract` / `execution_runtime_contract` / `control_runtime_contract` 这三个相邻 broader runtime surface 再向上收口成更高层的 `runtime_contract` machine-readable contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `runtime_contract` selector
    - `case_manifest.json` 新增 `runtime_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.runtime_contract_case_count`
      - `summary.runtime_contract_counts`
      - `summary.runtime_contract_focus_counts`
      - `cases[*].runtime_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative runtime-contract checks
    - 更新 suite summary contract
    - 新增 `runtime_contract` selector smoke
- 本轮为什么说明“现有边界本身就不对”：
  - `ledger_runtime_contract`、`execution_runtime_contract` 与 `control_runtime_contract` 虽然都已 machine-readable，但它们回答的是三个相邻子面是否成立，不是更高层 broader runtime family 本身是否已闭环
  - `exact_order_bridge_contract` 虽然同样重要，但它是 cross-cutting bridge axis，不是与 `ledger / execution / control` 同层的第四块 runtime 子面，不能误并入本轮 union
  - 当前真正错的不是“case 不够”，而是真正服务 replace-gate 的 broader runtime boundary 还没有被单独冻结出来；同时剩余 6 条 `hold / round_trip / neutral orderbook` base parity case 也不应被硬塞进 runtime blind-spot union
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct validation / selector smoke -> 通过，已覆盖：
    - non-overlapping union 检查：`ledger_runtime_contract`、`execution_runtime_contract` 与 `control_runtime_contract` 当前 union 无重叠
    - `main(["--case", "runtime_contract", "--engine", "v1"])` selector smoke -> `case_count = 111`
    - `runtime_contract_counts = { benign_parity: 46, divergence_only: 43, divergence_then_convergence: 22 }`
    - 全量 `117-case` `main(["--case", "all", "--engine", "v2_shadow"])` harness summary 验证：`expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0`、`runtime_contract_case_count = 111`
- 本轮完成后，fixed shadow 的 case 总数仍保持 `117` 不变，但 replace-gate 将不再只能跨 `ledger_runtime_contract`、`execution_runtime_contract` 与 `control_runtime_contract` 三份 selector 人工拼接，而是能直接 machine-readably 判断：broader runtime family 本身是否已经具备 minimal closure，而 6 条 baseline parity floor 仍继续保持在 union 外。

### 2026-04-22 - top-level replace-gate contract closure

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_CONTRACT_CLOSURE_PLAN_2026-04-22.md` 执行，不新增 case，也不改 runtime / bridge 语义；目标是把 `runtime_contract` 的 `111` 条 broader runtime cases 与 `6` 条 baseline parity floor 再向上收口成更高层的 `replace_gate_contract` machine-readable contract surface。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - 新增 `replace_gate_contract` selector
    - `case_manifest.json` 新增 `replace_gate_contract.kind / focus / summary`
    - `shadow_suite_manifest.json` 新增：
      - `summary.replace_gate_contract_case_count`
      - `summary.replace_gate_contract_counts`
      - `summary.replace_gate_contract_focus_counts`
      - `cases[*].replace_gate_contract`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 representative replace-gate contract checks
    - 更新 suite summary contract
    - 新增 `replace_gate_contract` selector smoke
- 本轮为什么说明“现有边界本身就不对”：
  - `all` 虽然能运行全部 case，但它只是 CLI convenience selector，不是 machine-readable contract surface
  - `runtime_contract` 虽然已回答 `111` 条 broader runtime family 是否闭环，但它有意把 6 条 baseline parity floor 留在 union 外，因此仍不能代表顶层 replace-gate 总体
  - 当前真正缺的不是更多 case，而是把“111 条 runtime family + 6 条 baseline parity floor”这条顶层 fixed-shadow replace-gate boundary 单独冻结出来
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct validation / selector smoke -> 通过，已覆盖：
    - `main(["--case", "replace_gate_contract", "--engine", "v1"])` selector smoke -> `case_count = 117`
    - `replace_gate_contract_counts = { benign_parity: 52, divergence_only: 43, divergence_then_convergence: 22 }`
    - 全量 `117-case` `main(["--case", "all", "--engine", "v2_shadow"])` harness summary 验证：`expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0`、`replace_gate_contract_case_count = 117`
- 本轮完成后，fixed shadow 的 case 总数仍保持 `117` 不变，但 replace-gate 将不再只能依赖 `all + runtime_contract + raw suite counters` 人工拼接，而是能直接 machine-readably 判断：当前 fixed shadow suite 本身是否已经构成独立的 top-level replace-gate boundary。

### 2026-04-22 - adapter-gate / rollout-gate boundary freeze

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_ROLLOUT_GATE_PLAN_2026-04-22.md` 执行，不新增 case，也不改 runtime / bridge 语义；目标是在 `replace_gate_contract` 已闭环之后，正式拆开 `replace_gate` / `adapter_gate` / `rollout_gate` 三层边界，并把当前阶段判断落成 machine-readable manifest contract。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `shadow_suite_manifest.json` 新增 top-level `gate_assessment`
    - `gate_assessment` 现显式冻结：
      - `replace_gate.status / summary / blocking_reasons / evidence`
      - `adapter_gate.status / summary / blocking_reasons / evidence`
      - `rollout_gate.status / summary / blocking_reasons / evidence`
    - gate judgment 现只在 full-suite `engine_mode = v2_shadow` 时正式评估；partial selector 或 `v1 / v2` run 会显式标成 `not_evaluated`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 full-suite gate assessment contract assertions
    - 新增 partial selector 与 non-shadow mode 的 `not_evaluated` assertions
- 本轮为什么说明“现有边界本身就不对”：
  - `replace_gate_contract` 回答的是 fixed shadow diagnostics boundary 是否闭环，不是 adapter-facing boundary 是否闭环
  - 如果没有把 `adapter_gate` 与 `rollout_gate` 单独冻结出来，调用方就会把“117-case replace-gate 已闭环”误判成“已经接近主项目接入或 V1 cutover”
  - 因而当前真正缺的不是更多 case，而是把“诊断器已成熟”和“接入 / rollout 仍未打开”这两层 maturity judgment 拆开
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - targeted `test_cli_shadow` -> 仍因 Windows `tmp_path` 基础目录权限触发 `PermissionError [WinError 5]`
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`stage = replace_gate_ready_adapter_gate_closed`、`replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`、`unexpected_diff_total = 0`
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`、`replace_gate.blocking_reasons = [shadow_diff_required, full_suite_required]`
    - `main(["--case", "legacy_next_open_hold", "--engine", "v2"])` -> `evaluation_scope = not_evaluated`、`replace_gate.blocking_reasons = [shadow_diff_required, full_suite_required]`
- 本轮完成后，replace-gate 已不再只是“当前 fixed shadow suite 自身是否闭环”的 machine-readable boundary，`shadow_suite_manifest.json` 也开始直接回答：当前这条线虽然已 `replace_gate = ready`，但仍然 `adapter_gate = not_ready`、`rollout_gate = not_ready`。

### 2026-04-22 - adapter-gate checklist freeze

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_GATE_CHECKLIST_PLAN_2026-04-22.md` 执行，不新增 case，也不改 runtime / bridge 语义；目标是在 gate 分层已经落地之后，继续把 `adapter_gate` / `rollout_gate` 从“只有 blocker 原因”推进到 machine-readable checklist contract。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.replace_gate` 现补最小 readiness item：`replace_gate_contract_closed`
    - `gate_assessment.adapter_gate` 现新增 `readiness_items`
      - `replace_gate_boundary_closed`
      - `fixed_shadow_only_boundary_lifted`
      - `suite_wide_ledger_cash_policy_decided`
      - `non_cli_adapter_contract_frozen`
    - `gate_assessment.rollout_gate` 现新增 `readiness_items`
      - `adapter_gate_open`
      - `production_runtime_surfaces_closed`
      - `default_entrypoint_cutover_approved`
    - `not_evaluated` 场景现也会稳定返回空 checklist，而不是让调用方猜测字段是否缺失
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 full-suite checklist item / status assertions
    - 新增 `not_evaluated` 场景下 empty checklist assertions
- 本轮为什么说明“现有边界本身还不够对”：
  - 上一轮虽然已经把 gate 分成 `replace / adapter / rollout` 三层，但 `adapter_gate` 仍只有 blocker，缺少可持续跟踪的 progress 坐标
  - 如果不把“已完成 prerequisite”“blocked gap”“deferred item”拆开，下一轮仍只能靠长文档推断该优先推进哪一项
  - 因而当前修正的不是 case 覆盖，而是 gate-progress 表达层级仍然太粗
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `stage = replace_gate_ready_adapter_gate_closed`
    - `adapter_gate.readiness_items = [(replace_gate_boundary_closed, ready), (fixed_shadow_only_boundary_lifted, blocked), (suite_wide_ledger_cash_policy_decided, deferred), (non_cli_adapter_contract_frozen, blocked)]`
    - `rollout_gate.readiness_items = [(adapter_gate_open, blocked), (production_runtime_surfaces_closed, blocked), (default_entrypoint_cutover_approved, blocked)]`
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`、`replace_gate.readiness_items = []`
- 本轮完成后，`gate_assessment` 已不再只能回答“为什么现在不开 gate”，也开始能 machine-readably 回答“当前 gate 到底卡在哪些 checklist item 上、哪些 prerequisite 已经完成”。

### 2026-04-22 - non-CLI adapter contract checklist split

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_NON_CLI_ADAPTER_CONTRACT_PLAN_2026-04-22.md` 执行，不新增 case，也不改 runtime / bridge 语义；目标是在 gate checklist 已落地之后，继续把 `adapter_gate` 中过粗的 `non_cli_adapter_contract_frozen` 拆成更细的 machine-readable adapter contract checklist。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.adapter_gate.readiness_items` 不再把 non-CLI adapter gap 压成单一 `non_cli_adapter_contract_frozen`
    - 当前已拆成 4 条 blocked item：
      - `adapter_input_contract_frozen`
      - `adapter_output_contract_frozen`
      - `adapter_consumer_boundary_frozen`
      - `adapter_invocation_ownership_frozen`
    - `blocking_reasons` 与 gate 顶层结论保持不变，仍冻结为 `adapter_gate = not_ready`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - full-suite `gate_assessment.adapter_gate.readiness_items` 断言已同步改成 7 项 checklist
    - `not_evaluated` contract 继续保持稳定
- 本轮为什么说明“现有边界本身就不对”：
  - `non_cli_adapter_contract_frozen` 把输入 contract、输出 contract、消费边界与调用 ownership 四层不同问题混成了一个 blocked item
  - 这样会让 manifest 无法表达“具体推进的是哪一层 contract”，也让后续主线继续只能靠长文猜
  - 因而当前要修正的不是 V2 功能面，而是 adapter-gate 对 contract gap 的建模方式本身过粗
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`unexpected_diff_total = 0`、`stage = replace_gate_ready_adapter_gate_closed`
    - `adapter_gate.readiness_items = [(replace_gate_boundary_closed, ready), (fixed_shadow_only_boundary_lifted, blocked), (suite_wide_ledger_cash_policy_decided, deferred), (adapter_input_contract_frozen, blocked), (adapter_output_contract_frozen, blocked), (adapter_consumer_boundary_frozen, blocked), (adapter_invocation_ownership_frozen, blocked)]`
    - `rollout_gate.readiness_items = [(adapter_gate_open, blocked), (production_runtime_surfaces_closed, blocked), (default_entrypoint_cutover_approved, blocked)]`
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`、`replace_gate.readiness_items = []`
- 本轮完成后，`adapter_gate` 仍不会被误读成已打开，但“non-CLI adapter 还没冻结”这件事也不再是一个无法跟踪的大 blocker，而会被拆成四条独立 contract gap，便于后续主线逐项冻结。

### 2026-04-22 - adapter consumer-boundary freeze

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_CONSUMER_BOUNDARY_PLAN_2026-04-22.md` 执行，不新增 case，也不改 runtime / bridge 语义；目标是在 non-CLI adapter gap 已拆成四条 checklist 后，优先把 `adapter_consumer_boundary_frozen` 推进成 machine-readable consumer-boundary contract。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.adapter_gate.readiness_items` 中的 `adapter_consumer_boundary_frozen` 现补强了 boundary evidence
    - 当前 evidence 现显式冻结：
      - `boundary_contract_status = cli_only_not_frozen`
      - `allowed_consumer_surfaces = [repo_local_cli_v2_shadow]`
      - `blocked_consumer_surfaces = [main_project_cli_entrypoint, main_project_runtime_chain, default_engine_entrypoint, web_surface, ai_surface, non_cli_adapter_callers]`
      - `default_entrypoint_status = blocked`
      - `main_project_runtime_chain_status = blocked`
      - `broader_non_cli_callers_status = blocked`
    - `adapter_gate` 顶层结论继续保持 `not_ready`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - full-suite `adapter_consumer_boundary_frozen` 的 evidence 已新增精确断言
- 本轮为什么说明“现有边界本身就不对”：
  - 之前虽然已经有 `adapter_consumer_boundary_frozen`，但它仍只是 blocked 文案，无法 machine-readably 说明“谁被允许、谁被禁止”
  - 这会让“repo-local CLI-only”继续停留在自然语言层，而不是稳定 contract
  - 因而当前修正的不是 adapter 运行能力，而是消费边界仍缺少显式 boundary matrix
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`unexpected_diff_total = 0`、`stage = replace_gate_ready_adapter_gate_closed`
    - `adapter_consumer_boundary_frozen.evidence.allowed_consumer_surfaces = [repo_local_cli_v2_shadow]`
    - `adapter_consumer_boundary_frozen.evidence.blocked_consumer_surfaces = [main_project_cli_entrypoint, main_project_runtime_chain, default_engine_entrypoint, web_surface, ai_surface, non_cli_adapter_callers]`
    - `adapter_consumer_boundary_frozen.evidence.boundary_contract_status = cli_only_not_frozen`
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`、`replace_gate.readiness_items = []`
- 本轮完成后，manifest 已能直接回答“当前究竟哪些 consumer surface 被允许、哪些 surface 明确 blocked”，因此 `adapter_consumer_boundary_frozen` 不再只是口头上的 CLI-only 说法，而是稳定的 machine-readable boundary contract。

### 2026-04-23 - adapter input-contract freeze

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_INPUT_CONTRACT_PLAN_2026-04-23.md` 执行，不新增 case，也不改 runtime / bridge 语义；目标是在 consumer-boundary 已冻结后，继续把 `adapter_input_contract_frozen` 推进成 machine-readable input contract。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.adapter_gate.readiness_items` 中的 `adapter_input_contract_frozen` 现补强了 input evidence
    - 当前 evidence 现显式冻结：
      - `input_contract_status = cli_arg_surface_not_frozen`
      - `invocation_mode = argparse_cli`
      - `selector_argument = --case`
      - `supported_selectors = [all, cash_runtime_contract, portfolio_runtime_contract, ledger_runtime_contract, execution_runtime_contract, control_runtime_contract, runtime_contract, replace_gate_contract, exact_order_cash_runtime_contract, exact_order_portfolio_runtime_contract, exact_order_execution_runtime_contract, exact_order_bridge_contract, exact_order_multi_order_contract]`
      - `engine_argument = --engine`
      - `supported_engine_modes = [v1, v2_shadow, v2]`
      - `output_directory_argument = --output-dir`
      - `list_cases_flag = --list-cases`
      - `full_suite_selector = all`
      - `partial_selector_support = enabled`
      - `non_cli_request_object = not_frozen`
    - `adapter_gate` 顶层结论继续保持 `not_ready`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - full-suite `adapter_input_contract_frozen` 的 evidence 已新增精确断言
- 本轮为什么说明“现有边界本身就不对”：
  - 之前虽然已经有 `adapter_input_contract_frozen`，但它仍只是 blocked 文案，无法 machine-readably 说明当前输入面究竟由哪些 CLI 参数与 selector 组成
  - 这会让 output / ownership contract 缺少稳定的 request-side 对照
  - 因而当前修正的不是运行能力，而是输入边界仍缺少显式 request contract
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`unexpected_diff_total = 0`、`stage = replace_gate_ready_adapter_gate_closed`
    - `adapter_input_contract_frozen.evidence.invocation_mode = argparse_cli`
    - `adapter_input_contract_frozen.evidence.supported_selectors = [all, cash_runtime_contract, portfolio_runtime_contract, ledger_runtime_contract, execution_runtime_contract, control_runtime_contract, runtime_contract, replace_gate_contract, exact_order_cash_runtime_contract, exact_order_portfolio_runtime_contract, exact_order_execution_runtime_contract, exact_order_bridge_contract, exact_order_multi_order_contract]`
    - `adapter_input_contract_frozen.evidence.supported_engine_modes = [v1, v2_shadow, v2]`
    - `adapter_input_contract_frozen.evidence.non_cli_request_object = not_frozen`
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`、`replace_gate.readiness_items = []`
- 本轮完成后，manifest 已能直接回答“当前 input surface 到底由哪些 CLI 参数、selector 与 engine mode 组成”，因此 `adapter_input_contract_frozen` 不再只是口头上的 CLI args 说法，而是稳定的 machine-readable request contract。

### 2026-04-23 - adapter output-contract freeze

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_OUTPUT_CONTRACT_PLAN_2026-04-23.md` 执行，不新增 case，也不改 runtime / bridge 语义；目标是在 input-contract 已冻结后，继续把 `adapter_output_contract_frozen` 推进成 machine-readable output contract。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.adapter_gate.readiness_items` 中的 `adapter_output_contract_frozen` 现补强了 output evidence
    - 当前 evidence 现显式冻结：
      - `output_contract_status = cli_json_artifact_surface_not_frozen`
      - `current_output_surface = cli_shadow_json_artifacts`
      - `suite_level_artifacts = [shadow_suite_manifest.json]`
      - `suite_manifest_sections = [summary, gate_assessment, cases]`
      - `case_level_artifacts = [case_manifest.json, v1_result.json, v2_result.json, shadow_diff.json]`
      - `case_artifact_index_surface = shadow_suite_manifest.cases[].artifacts`
      - `case_artifact_presence_by_engine_mode.v1 = [case_manifest.json, v1_result.json]`
      - `case_artifact_presence_by_engine_mode.v2_shadow = [case_manifest.json, v1_result.json, v2_result.json, shadow_diff.json]`
      - `case_artifact_presence_by_engine_mode.v2 = [case_manifest.json, v2_result.json]`
      - `shadow_diff_presence_by_engine_mode = {v1: absent, v2_shadow: present, v2: absent}`
      - `non_cli_output_object = not_frozen`
    - `adapter_gate` 顶层结论继续保持 `not_ready`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - full-suite `adapter_output_contract_frozen` 的 evidence 已新增精确断言
- 本轮为什么说明“现有边界本身就不对”：
  - 之前虽然已经有 `adapter_output_contract_frozen`，但它仍只是 blocked 文案，无法 machine-readably 说明当前输出面究竟由哪些 suite/case artifact 组成
  - 这会让 invocation ownership contract 缺少稳定的 artifact-side 对照
  - 因而当前修正的不是运行结果能力，而是输出边界仍缺少显式 output contract
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`unexpected_diff_total = 0`、`stage = replace_gate_ready_adapter_gate_closed`
    - `adapter_output_contract_frozen.evidence.suite_level_artifacts = [shadow_suite_manifest.json]`
    - `adapter_output_contract_frozen.evidence.case_level_artifacts = [case_manifest.json, v1_result.json, v2_result.json, shadow_diff.json]`
    - `adapter_output_contract_frozen.evidence.case_artifact_presence_by_engine_mode.v2_shadow = [case_manifest.json, v1_result.json, v2_result.json, shadow_diff.json]`
    - `adapter_output_contract_frozen.evidence.shadow_diff_presence_by_engine_mode = {v1: absent, v2_shadow: present, v2: absent}`
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`、`replace_gate.readiness_items = []`
- 本轮完成后，manifest 已能直接回答“当前 output surface 到底由哪些 suite/case artifact 组成、不同 engine mode 下哪些 artifact 会出现”，因此 `adapter_output_contract_frozen` 不再只是口头上的 CLI artifact 说法，而是稳定的 machine-readable output contract。

### 2026-04-23 - adapter invocation-ownership freeze

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_INVOCATION_OWNERSHIP_PLAN_2026-04-23.md` 执行，不新增 case，也不改 runtime / bridge 语义；目标是在 input/output/consumer contract 已冻结后，继续把 `adapter_invocation_ownership_frozen` 推进成 machine-readable invocation ownership contract。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.adapter_gate.readiness_items` 中的 `adapter_invocation_ownership_frozen` 现补强了 ownership evidence
    - 当前 evidence 现显式冻结：
      - `ownership_contract_status = cli_orchestration_not_frozen`
      - `invocation_owner = cli_local`
      - `output_root_owner = run_shadow_suite`
      - `case_output_directory_owner = run_shadow_case`
      - `json_persistence_owner = _write_json`
      - `suite_manifest_write_owner = run_shadow_suite`
      - `case_manifest_write_owner = run_shadow_case`
      - `stdout_progress_owner = main`
      - `list_cases_owner = main`
      - `unexpected_diff_exit_code_owner = main`
      - `unexpected_diff_exit_code_rule = any_unexpected_diff_sets_exit_code_1`
      - `non_cli_orchestrator = not_frozen`
    - `adapter_gate` 顶层结论继续保持 `not_ready`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - full-suite `adapter_invocation_ownership_frozen` 的 evidence 已新增精确断言
- 本轮为什么说明“现有边界本身就不对”：
  - 之前虽然已经有 `adapter_invocation_ownership_frozen`，但它仍只是 blocked 文案，无法 machine-readably 说明当前由谁创建目录、写文件、输出进度与决定 exit code
  - 这会让 input / output / consumer contract 虽然都已冻结，却仍缺少 orchestration-side owner matrix
  - 因而当前修正的不是运行结果能力，而是 invocation ownership 边界仍缺少显式 ownership contract
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`unexpected_diff_total = 0`、`stage = replace_gate_ready_adapter_gate_closed`
    - `adapter_invocation_ownership_frozen.evidence.output_root_owner = run_shadow_suite`
    - `adapter_invocation_ownership_frozen.evidence.case_output_directory_owner = run_shadow_case`
    - `adapter_invocation_ownership_frozen.evidence.json_persistence_owner = _write_json`
    - `adapter_invocation_ownership_frozen.evidence.stdout_progress_owner = main`
    - `adapter_invocation_ownership_frozen.evidence.unexpected_diff_exit_code_owner = main`
    - `adapter_invocation_ownership_frozen.evidence.unexpected_diff_exit_code_rule = any_unexpected_diff_sets_exit_code_1`
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`、`replace_gate.readiness_items = []`
- 本轮完成后，manifest 已能直接回答“当前 invocation ownership 到底由谁拥有 output root、case dir、artifact 落盘、stdout 与 exit code 语义”，因此 `adapter_invocation_ownership_frozen` 不再只是口头上的 CLI-owned 说法，而是稳定的 machine-readable orchestration contract。

### 2026-04-23 - fixed-boundary lift freeze

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_FIXED_BOUNDARY_LIFT_PLAN_2026-04-23.md` 执行，不新增 case，也不改 runtime / bridge 语义；目标是在 adapter input/output/consumer/invocation 四层 contract 已冻结后，继续把 `fixed_shadow_only_boundary_lifted` 推进成 machine-readable fixed-boundary contract。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.adapter_gate.readiness_items` 中的 `fixed_shadow_only_boundary_lifted` 现补强了 boundary evidence
    - 当前 evidence 现显式冻结：
      - `boundary_contract_status = fixed_shadow_surface_not_lifted`
      - `evaluation_scope = full_suite_v2_shadow`
      - `shadow_entry_boundary = repo_local_cli_only`
      - `current_boundary_surface = repo_local_fixed_shadow_suite`
      - `full_suite_selector = all`
      - `replace_gate_selector = replace_gate_contract`
      - `runtime_contract_selector = runtime_contract`
      - `fixed_case_count = 117`
      - `replace_gate_contract_case_count = 117`
      - `runtime_contract_case_count = 111`
      - `baseline_parity_floor_case_count = 6`
      - `expected_parity_case_count = 52`
      - `intentional_divergence_case_count = 65`
      - `non_fixed_input_space = not_frozen`
      - `production_runtime_surface = not_frozen`
      - `default_entrypoint_surface = not_frozen`
    - `adapter_gate` 顶层结论继续保持 `not_ready`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - full-suite `fixed_shadow_only_boundary_lifted` 的 evidence 已新增精确断言
- 本轮为什么说明“现有边界本身就不对”：
  - 之前虽然已经有 `fixed_shadow_only_boundary_lifted`，但它仍只是 blocked 文案，无法 machine-readably 说明当前 fixed boundary 到底由哪些 selector / case-count 组成
  - 这会让已经冻结好的 input / output / consumer / ownership contract 仍然缺少“为什么它们还只能依附于 fixed shadow diagnostics”的边界前提
  - 因而当前修正的不是 replace-gate 结论本身，而是 fixed-shadow-only boundary 仍缺少显式 composition contract
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`unexpected_diff_total = 0`、`stage = replace_gate_ready_adapter_gate_closed`
    - `fixed_shadow_only_boundary_lifted.evidence.current_boundary_surface = repo_local_fixed_shadow_suite`
    - `fixed_shadow_only_boundary_lifted.evidence.replace_gate_contract_case_count = 117`
    - `fixed_shadow_only_boundary_lifted.evidence.runtime_contract_case_count = 111`
    - `fixed_shadow_only_boundary_lifted.evidence.baseline_parity_floor_case_count = 6`
    - `fixed_shadow_only_boundary_lifted.evidence.expected_parity_case_count = 52`
    - `fixed_shadow_only_boundary_lifted.evidence.intentional_divergence_case_count = 65`
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`、`replace_gate.readiness_items = []`
- 本轮完成后，manifest 已能直接回答“当前 fixed-shadow-only boundary 到底由什么构成，以及哪些 surface 仍在 boundary 外”，因此 `fixed_shadow_only_boundary_lifted` 不再只是口头上的 fixed-shadow-only 说法，而是稳定的 machine-readable boundary contract。

### 2026-04-24 - ledger-cash policy decision freeze

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEDGER_CASH_POLICY_DECISION_PLAN_2026-04-24.md` 执行，不新增 case，也不改 ledger / funding / settlement 语义；目标是在 fixed-boundary 与 non-CLI adapter contract 都已冻结后，继续把 `suite_wide_ledger_cash_policy_decided` 推进成 machine-readable policy contract。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.adapter_gate.readiness_items` 中的 `suite_wide_ledger_cash_policy_decided` 现补强了 policy evidence
    - 当前 evidence 现显式冻结：
      - `policy_decision_status = intentionally_deferred`
      - `suite_wide_cash_policy = contract_scoped_only`
      - `relevant_contract_selectors = [cash_runtime_contract, portfolio_runtime_contract, ledger_runtime_contract]`
      - `cash_runtime_contract_case_count = 25`
      - `cash_runtime_contract_counts = {benign_parity: 3, divergence_only: 5, divergence_then_convergence: 17}`
      - `portfolio_runtime_contract_case_count = 10`
      - `portfolio_runtime_contract_counts = {benign_parity: 5, divergence_then_convergence: 5}`
      - `ledger_runtime_contract_case_count = 35`
      - `ledger_runtime_contract_counts = {benign_parity: 8, divergence_only: 5, divergence_then_convergence: 22}`
      - `replace_gate_contract_case_count = 117`
      - `runtime_contract_case_count = 111`
      - `intermediate_ledger_rows_status = contains_intentional_divergence_and_later_convergence`
      - `global_expected_parity_contract = not_frozen`
    - `adapter_gate` 顶层结论继续保持 `not_ready`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - full-suite `suite_wide_ledger_cash_policy_decided` 的 evidence 已新增精确断言
- 本轮为什么说明“现有边界本身就不对”：
  - 之前虽然已经有 `suite_wide_ledger_cash_policy_decided`，但它仍只是 deferred 文案加粗略计数，无法 machine-readably 说明当前结论其实是“明确继续 deferred”
  - 这会让已经冻结好的 ledger-runtime contract surface 容易被误读成“全局 `ledger.cash` parity 已经可用”
  - 因而当前修正的不是 ledger runtime 能力，而是 suite-wide `ledger.cash` policy decision 仍缺少显式 contract
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`4 passed`）
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`unexpected_diff_total = 0`、`stage = replace_gate_ready_adapter_gate_closed`
    - `suite_wide_ledger_cash_policy_decided.evidence.policy_decision_status = intentionally_deferred`
    - `suite_wide_ledger_cash_policy_decided.evidence.ledger_runtime_contract_case_count = 35`
    - `suite_wide_ledger_cash_policy_decided.evidence.ledger_runtime_contract_counts = {benign_parity: 8, divergence_only: 5, divergence_then_convergence: 22}`
    - `suite_wide_ledger_cash_policy_decided.evidence.intermediate_ledger_rows_status = contains_intentional_divergence_and_later_convergence`
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`、`replace_gate.readiness_items = []`
- 本轮完成后，manifest 已能直接回答“当前 suite-wide `ledger.cash` policy 到底是什么、为什么仍继续 deferred”，因此 `suite_wide_ledger_cash_policy_decided` 不再只是口头上的 deferred 说法，而是稳定的 machine-readable policy contract。

### 2026-04-25 - non-CLI shadow adapter API

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_NON_CLI_ADAPTER_API_PLAN_2026-04-25.md` 执行，不新增 case，不接主项目入口，也不改变 runtime / ledger / execution 语义；目标是在 CLI shadow contract 已冻结后，新增 V2 内部 Python adapter API，让 non-CLI 调用方不再只能绕回 argparse。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/shadow.py`
    - 新增 `ShadowAdapterRequest`
    - 新增 `ShadowAdapterResult`
    - 新增 `run_shadow_adapter(request)`
    - 新增 `list_shadow_adapter_selectors()`
  - `projects/engine_v2/src/engine_v2/adapters/__init__.py`
    - 暴露最小 public adapter API
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `adapter_input_contract_frozen` 现为 `ready`，并冻结 `ShadowAdapterRequest` / `run_shadow_adapter`
    - `adapter_output_contract_frozen` 现为 `ready`，并冻结 `ShadowAdapterResult`
    - `adapter_consumer_boundary_frozen` 现为 `ready`，允许 `repo_local_cli_v2_shadow` 与 `repo_local_python_shadow_adapter`
    - `adapter_invocation_ownership_frozen` 现为 `ready`，并冻结 `run_shadow_adapter` 为 non-CLI orchestrator
    - `adapter_gate` 顶层结论继续保持 `not_ready`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - 新增 single-case non-CLI adapter API 测试
    - full-suite gate contract 断言已更新
- 本轮为什么说明“现有边界本身就不对”：
  - 之前虽然 input/output/consumer/invocation 四层都有 evidence，但 evidence 仍全部指向 CLI
  - 这会让非 CLI 调用方没有稳定 request/result object，只能绕回 `main()` 与 argparse
  - 因而当前修正的是 adapter 调用边界，而不是 fixed shadow case 或 runtime 语义
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/src/engine_v2/adapters/shadow.py projects/engine_v2/src/engine_v2/adapters/__init__.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider --basetemp projects/engine_v2/tmp_pytest_docs_non_cli_adapter` -> 通过（`4 passed`）
  - targeted pytest 因 Windows pytest temp 目录权限失败，仍使用 direct harness 作为本轮主验收路径
  - direct harness -> 通过，已覆盖：
    - `run_shadow_adapter(ShadowAdapterRequest(selector="legacy_next_open_hold"))` -> `case_count = 1`、`unexpected_diff_total = 0`、`evaluation_scope = not_evaluated`
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`unexpected_diff_total = 0`、`stage = replace_gate_ready_adapter_gate_closed`
    - `adapter_gate.blocking_reasons = [fixed_shadow_only, suite_wide_ledger_cash_parity_deferred]`
    - `adapter_input_contract_frozen.status = ready`
    - `adapter_output_contract_frozen.status = ready`
    - `adapter_consumer_boundary_frozen.status = ready`
    - `adapter_invocation_ownership_frozen.status = ready`
    - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`、`replace_gate.readiness_items = []`
- 本轮完成后，manifest 已能直接回答“当前 V2 shadow adapter 是否存在非 CLI request/result contract”，因此 `CLI-only` 不再是 adapter gate 的真实 blocker；剩余 blocker 已收敛为 fixed-shadow-only boundary 与 suite-wide ledger-cash policy。

### 2026-04-25 - fixed-boundary runtime-surface split

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_SHADOW_FIXED_BOUNDARY_RUNTIME_SURFACE_PLAN_2026-04-25.md` 执行，不新增 case，不接主项目入口，也不改变 runtime / ledger / execution 语义；目标是在 V2 内部 Python shadow adapter API 已落地后，修正 `fixed_shadow_only_boundary_lifted` 中 stale 的 CLI-only evidence，把 invocation boundary 与 runtime-surface boundary 明确拆开。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.adapter_gate.evidence.shadow_entry_boundary` 现为 `repo_local_cli_and_python_adapter`
    - `gate_assessment.adapter_gate.evidence.allowed_shadow_entry_surfaces` 现为 `[repo_local_cli_v2_shadow, repo_local_python_shadow_adapter]`
    - `fixed_shadow_only_boundary_lifted.evidence.boundary_contract_status` 现为 `fixed_runtime_surface_not_lifted`
    - `fixed_shadow_only_boundary_lifted.evidence.adapter_invocation_surface_status` 现为 `v2_internal_cli_and_python_adapter_frozen`
    - `fixed_shadow_only_boundary_lifted.evidence.runtime_boundary_status` 现为 `fixed_diagnostics_only`
    - `fixed_shadow_only_boundary_lifted.evidence.covered_surfaces` 现为 `[repo_local_fixed_shadow_suite, repo_local_cli_v2_shadow, repo_local_python_shadow_adapter]`
    - `fixed_shadow_only_boundary_lifted.evidence.uncovered_surfaces` 现为 `[non_fixed_input_space, production_runtime_surface, default_entrypoint_surface]`
    - `fixed_shadow_only_boundary_lifted.evidence.required_next_surface` 现为 `non_fixed_runtime_surface_contract`
    - `adapter_gate` 顶层结论继续保持 `not_ready`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - full-suite gate contract 断言已更新，显式覆盖 adapter gate 顶层 entry evidence 与 fixed-boundary surface matrix
- 本轮为什么说明“现有边界本身就不对”：
  - non-CLI adapter API 已经让 V2 shadow 可以通过 Python request/result object 调用，所以 fixed-boundary evidence 继续写 `repo_local_cli_only` 已经不成立
  - 当前真正仍未 lifted 的不是 invocation surface，而是 fixed suite 之外的 runtime input / production runtime / default entrypoint surface
  - 因而当前修正的是 gate boundary model，而不是 shadow case 数量或 runtime 语义
- 验证：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - 其余验证见本轮计划文档完成记录
- 本轮完成后，manifest 已能直接回答“当前 shadow entry 已经扩到 V2 内部 CLI + Python adapter，但 runtime maturity 仍只停在 fixed diagnostics boundary”，因此 `fixed_shadow_only` blocker 后续应围绕 `non_fixed_runtime_surface_contract` 推进，而不是再围绕 CLI-only invocation 讨论。

### 2026-04-25 - non-fixed runtime adapter contract

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_NON_FIXED_RUNTIME_ADAPTER_CONTRACT_PLAN_2026-04-25.md` 执行，不新增 shadow case，不改变 runtime / ledger / execution 语义，也不接主项目入口；目标是在 shadow entry 已扩展为 CLI + Python adapter 后，继续冻结 `non_fixed_runtime_surface_contract`。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/runtime.py`
    - 新增 `RuntimeAdapterRequest`
    - 新增 `RuntimeAdapterResult`
    - 新增 `run_runtime_adapter(request)`，以 V2 内部 request/result object 包装 `run_backtest_v2(EngineRequest)`
  - `projects/engine_v2/src/engine_v2/adapters/__init__.py`
    - 暴露 runtime adapter public symbols
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.adapter_gate.evidence.runtime_entry_boundary` 现为 `v2_internal_non_fixed_runtime_adapter`
    - `fixed_shadow_only_boundary_lifted.status` 现为 `ready`
    - `fixed_shadow_only_boundary_lifted.evidence.non_fixed_input_space` 现为 `v2_internal_runtime_adapter_frozen`
    - 新增 `non_fixed_runtime_surface_contract_frozen = ready`
    - `fixed_shadow_only` 不再作为 adapter-gate blocking reason；`adapter_gate` 顶层仍保持 `not_ready`，blocking reason 收敛为 `suite_wide_ledger_cash_parity_deferred`
  - `projects/engine_v2/tests/test_runtime_adapter.py`
    - 新增 runtime adapter request/result contract 测试
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - full-suite gate contract 断言已更新，显式覆盖 non-fixed runtime adapter evidence
- 本轮为什么说明“现有边界本身就不对”：
  - 上一轮已经证明 shadow adapter 不再 CLI-only，但 manifest 仍把 `non_fixed_input_space` 写成 `not_frozen`
  - 这会让 `fixed_shadow_only` blocker 混淆“fixed shadow diagnostics evidence”与“V2 内部任意 `EngineRequest` runtime 调用 surface”
  - 因而当前修正的是 adapter-facing runtime surface contract，而不是 shadow case 数量、生产 IO 或默认入口 cutover
- 验证：
  - `python -m py_compile src/engine_v2/adapters/cli.py src/engine_v2/adapters/runtime.py src/engine_v2/adapters/__init__.py tests/test_cli_shadow.py tests/test_runtime_adapter.py` -> 通过
  - `python -m pytest tests/test_runtime_adapter.py -q -p no:cacheprovider --basetemp tmp_pytest_runtime_adapter_contract` -> 通过（`2 passed`）
  - `python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_non_fixed_runtime_surface_contract` -> 通过（`1 passed`）
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`unexpected_diff_total = 0`
    - `adapter_gate.blocking_reasons = [suite_wide_ledger_cash_parity_deferred]`
    - `fixed_shadow_only_boundary_lifted.status = ready`
    - `non_fixed_runtime_surface_contract_frozen.status = ready`
    - `fixed_shadow_only_boundary_lifted.evidence.required_next_surface = production_runtime_surface_contract`
- 本轮完成后，manifest 已能直接回答“V2 内部是否具备 non-fixed `EngineRequest -> RunResult` adapter surface”：答案是 yes；但这不代表 production runtime surface、default entrypoint 或 suite-wide `ledger.cash` parity 已打开。

### 2026-04-25 - adapter-gate ledger-cash acceptance

- 本轮按 `projects/engine_v2/docs/ENGINE_V2_ADAPTER_GATE_LEDGER_CASH_ACCEPTANCE_PLAN_2026-04-25.md` 执行，不新增 shadow case，不改变 ledger/accounting/runtime 语义，也不接主项目入口；目标是在 non-fixed runtime adapter contract 已冻结后，把 suite-wide `ledger.cash` deferred-by-design 从 adapter-gate blocker 修正为 adapter-facing consumer policy。
- 代码层实际落地：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
    - `gate_assessment.stage` 现为 `adapter_gate_ready_rollout_gate_closed`
    - `adapter_gate.status` 现为 `ready`
    - `adapter_gate.blocking_reasons` 现为空
    - `adapter_gate.evidence.ledger_cash_policy` 现为 `adapter_consumer_caveat_frozen`
    - `suite_wide_ledger_cash_policy_decided.status` 现为 `ready`
    - `suite_wide_ledger_cash_policy_decided.evidence.adapter_gate_policy` 现为 `ready_with_ledger_cash_caveat`
    - `suite_wide_ledger_cash_policy_decided.evidence.global_expected_parity_contract` 继续保持 `not_frozen`
    - `rollout_gate.status` 继续保持 `not_ready`，blocking reasons 收敛为 `production_runtime_surfaces_unclosed` 与 `default_entrypoint_not_open`
  - `projects/engine_v2/tests/test_cli_shadow.py`
    - full-suite gate contract 断言已更新
- 本轮为什么说明“现有边界本身就不对”：
  - `suite_wide_ledger_cash_policy_decided` 已经能 machine-readably 说明当前 policy 是 contract-scoped-only，而不是 policy 未决定
  - 将这个 caveat 继续作为 adapter-gate blocker，会误导 adapter consumers 以为 V2 内部 adapter surface 不可用
  - 因而当前修正的是 gate classification：adapter gate 可以 ready，但 consumers 必须遵守 `do_not_assert_global_ledger_cash_parity`，rollout/default cutover 继续关闭
- 验证：
  - `python -m py_compile src/engine_v2/adapters/cli.py tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_summarizes_coverage_contract -q -p no:cacheprovider --basetemp tmp_pytest_adapter_gate_ledger_cash_acceptance` -> 通过（`1 passed`）
  - direct harness -> 通过，已覆盖：
    - full-suite `run_shadow_suite(engine_mode="v2_shadow")` -> `case_count = 117`、`unexpected_diff_total = 0`
    - `stage = adapter_gate_ready_rollout_gate_closed`
    - `adapter_gate.status = ready`
    - `adapter_gate.blocking_reasons = []`
    - `suite_wide_ledger_cash_policy_decided.status = ready`
    - `rollout_gate.status = not_ready`
    - `rollout_gate.blocking_reasons = [production_runtime_surfaces_unclosed, default_entrypoint_not_open]`
- 本轮完成后，manifest 已能直接回答“V2 内部 adapter-facing contract 是否可用”：答案是 yes；但 production runtime surface 与 default entrypoint cutover 仍未打开，suite-wide `ledger.cash` 也仍不是 global expected-parity contract。
