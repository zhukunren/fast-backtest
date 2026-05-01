# Engine V2 / V1 基线对照与差异归因

**文档状态**: historical baseline audit
**创建日期**: 2026-04-05  
**目标**: 为 `projects/engine_v2/` 选择可复现 baseline cases，明确哪些行为应与 V1 保持语义对齐，哪些行为属于 V2 的有意升级。

---

## 1. 结论先行

当前结论很明确：

1. V2 已经具备最小可运行链，可以开始做小型 V1/V2 对照
2. V2 已经完成新一轮 broker 级资金语义硬化：execution-aware sizing、reserved cash 元数据、账本可见的 frozen cash / release、pending proceeds / buying power / intraday_credit_headroom / margin_loan / margin_headroom / maintenance_margin_requirement / maintenance_margin_excess、公共 settlement lag / max_margin_loan / margin_interest_daily_rate / intraday_credit_limit / margin_buffer_ratio / long_maintenance_margin_ratio / short_maintenance_margin_ratio / house_maintenance_margin_buffer_ratio / short_borrow_daily_rate / short_borrow_rate_tiers、shared bar liquidity queue、side-specific bid/ask orderbook pools、cash/volume/position-limit partial fill、maintenance-margin checks、house maintenance buffer、later-date forced liquidation、forced-closeout residual rejection、explicit `forced_closeout_insufficient_cash` / `forced_closeout_unresolved` cases、short-side house maintenance buffer、minimal short borrow/collateral 语义、cross-day locate lifecycle、locate recall、borrow pricing tiers、trade-log / diagnostics metadata passthrough、显式 `OrderEvent` lifecycle 事件、`Order.limit_price` + `LIMIT/IOC/FOK/GTC` 最小语义、pending GTC cancel/replace/modify、`ask_price` / `bid_price` 价位引用、多档 price-level depth、execution attempt / queue metadata、跨 bar priority / replace lineage / modify 审计、priority provenance projection、depth replay / execution replay metadata、maintenance-burden-ranked closeout diagnostics、short maintenance closeout residual branches、depth-aware forced-closeout cash/liquidity-gap diagnostics、replacement lineage active-leaf-only cancel/replace/modify control 语义、stale lineage target ignore，以及结构化 rejection
3. 现阶段最有价值的下一步，不是主项目 adapter 接入，而是继续补 **更完整的 broker 级资金语义**
4. 原因不是“接口还不够多”，而是“钱和成交语义还不够硬”

换句话说，V2 当前最大的剩余风险不在入口层，而在：

- richer borrow / residual forced closeout / house-rule consistency
- partial fill / queue / orderbook depth 的剩余细节
- corporate action
- 更细的拒单与成交回报
- 更真实的 portfolio sizing 与 execution/accounting 一致性

如果现在过早做主项目 adapter，会把“最小可运行链”误包装成“可替换主链内核”，收益很低，误导风险很高。

---

## 2. 已落盘的 baseline cases

基线用例已落盘在（当前共 53 个）：

- `projects/engine_v2/tests/baseline_cases.py`
- `projects/engine_v2/tests/test_v1_v2_baselines.py`

运行方式：

```powershell
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
```

---

## 3. Case 清单

### Case A - `baseline_topn_next_open_hold`

**目标**

- 对齐 V1 的最小 TopN + next_open 持有语义

**V1 参考**

- `tests/test_signal_processor_topn.py`
- `tests/test_net_value_positions_next_open.py`

**V2 关注点**

- legacy signal adapter 能否把旧 `direction/score` 流转成 intent
- portfolio 能否给出稳定 TopN 结果
- execution 能否按 next_open 成交
- accounting/analytics 能否得到稳定 equity 终值

**当前期望**

- 这是一个 **expected_parity** case
- V2 终值应稳定为 `12000.0`
- 不应出现 rejection

---

### Case B - `baseline_buy_sell_with_costs`

**目标**

- 对齐 V1 在 slippage 成本口径上的最小 round-trip 语义

**V1 参考**

- `tests/test_broker_slippage_cost.py`
- `tests/test_execution_semantics.py`

**V2 关注点**

- slippage 是否只体现在成交价中，而不是重复扣减
- buy/sell round-trip 后的现金终值是否稳定

**当前期望**

- 这是一个 **expected_parity** case
- V2 终值应稳定为 `99.0`
- 不应出现 rejection

---

### Case C - `baseline_structured_rejections_upgrade`

**目标**

- 明确哪些行为不应追求“和 V1 一模一样”，而应该被视为 V2 的语义升级

**V1 参考**

- `tests/test_require_next_bar.py`
- `tests/test_signal_processor_topn.py`

**V2 关注点**

- portfolio 层现金不足时是否给出显式 rejection
- execution 层无量/无 next bar 时是否给出显式 rejection
- diagnostics 是否能把 rejection 回传给上层

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应显式输出：
  - `insufficient_cash`
  - `no_volume`
- 终值应稳定为 `1000.0`

---

### Case D - `baseline_partial_fill_cash_limit`

**目标**

- 对齐 V1 在“现金不足时按最大可负担数量 partial fill”的最小语义

**V1 参考**

- `tests/test_broker_slippage_cost.py`
- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- execution 内部现金账本是否能限制 buy fill
- partial fill 后是否保留正确现金余额
- 是否显式输出 `partial_fill_cash_limit`

**当前期望**

- 这是一个 **expected_parity** case
- V2 终值应稳定为 `909.1`
- 应显式输出：
  - `partial_fill_cash_limit`

---

### Case E - `baseline_partial_fill_volume_cap`

**目标**

- 覆盖“流动性上限导致 partial fill”的细粒度成交语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- next_open bar 的 volume cap 是否能限制 fill quantity
- partial sell 后 accounting 是否能保留剩余仓位并正确估值
- diagnostics 是否能回传 `partial_fill_volume_cap`

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 终值应稳定为 `200.0`
- 应显式输出：
  - `partial_fill_volume_cap`

---

### Case F - `baseline_pending_proceeds_same_day_reuse`

**目标**

- 覆盖“同日卖出待回款可供后续买单复用”的最小 buying power 语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`
- `tests/test_execution_semantics.py`

**V2 关注点**

- execution 是否会把 sell fill 先记为 `pending_proceeds` 而不是立即并入 settled cash
- 后续同 execution date 的 buy order 是否仍可复用这部分 buying power
- accounting 是否能在次一交易日把剩余 pending proceeds 结转回 settled cash

**当前期望**

- 这是一个 **expected_parity** case
- V2 应完成 3 笔 fills：`10 -> 10 -> 15`
- 终值应稳定为 `230.0`

---

### Case G - `baseline_pending_proceeds_carry_at_run_end`

**目标**

- 覆盖“run 结束时仍存在未结转卖出待回款”的账本口径

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- final day sell fill 后，`pending_proceeds` 是否留在 ledger，而不是被错误并入 settled cash
- equity 是否仍把这部分未结转资金计入组合权益
- diagnostics / baseline 是否能稳定冻结这一差异

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 终值应稳定为 `120.0`
- `ledger[-1].pending_proceeds` 应稳定为 `120.0`

---

### Case H - `baseline_multi_order_cash_chain_partial_fill`

**目标**

- 覆盖“同日多订单按顺序耗尽 buying power，后续订单发生 partial fill”的多订单互动语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`
- `tests/test_broker_slippage_cost.py`

**V2 关注点**

- execution order sequence 是否决定多订单现金链
- 第一笔买单占用 buying power 后，第二笔买单是否按剩余 buying power partial fill
- baseline 是否能稳定冻结 `8 -> 2` 的 fill 结果

**当前期望**

- 这是一个 **expected_parity** case
- V2 应显式输出：
  - `partial_fill_cash_limit`
- fills 应稳定为：`8.0`、`2.0`
- 终值应稳定为 `100.0`

---

### Case I - `baseline_settlement_lag_two_day_carry`

**目标**

- 覆盖公共 `RunSpec.sell_cash_settlement_lag` 对 execution/accounting 结算路径的统一约束

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- sell fill 后资金是否先保留在 `pending_proceeds`
- 两个交易日 lag 内，ledger 是否保持 `cash` 与 `pending_proceeds` 的正确拆分
- baseline 是否能冻结“期末仍未完成结转”的结果

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 终值应稳定为 `120.0`
- `ledger[-1].pending_proceeds` 应稳定为 `120.0`

---

### Case J - `baseline_shared_bar_liquidity_queue`

**目标**

- 覆盖“同一 execution bar 的多个订单共享同一 symbol 流动性池”的最小 queue 语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- `order_sequence` 是否决定同 bar 队列顺序
- 前序订单消耗流动性后，后序订单是否只能吃剩余 bar capacity
- diagnostics / baseline 是否能稳定冻结 `3 -> 2` 的 fill 结果

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应显式输出：
  - `partial_fill_volume_cap`
- fills 应稳定为：`3.0`、`2.0`
- 终值应稳定为 `100.0`

---

### Case K - `baseline_partial_fill_position_limit`

**目标**

- 覆盖“卖单超出可卖 long position 时按持仓上限 partial fill”的最小 broker 语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- execution 是否会用当前 open position 限制 sell fill quantity
- fill metadata 是否能暴露 position before/after
- diagnostics 是否能显式输出 `partial_fill_position_limit`

**当前期望**

- 这是一个 **expected_parity** case
- V2 应显式输出：
  - `partial_fill_position_limit`
- fills 应稳定为：`10.0`、`10.0`
- 终值应稳定为 `100.0`

---

### Case L - `baseline_margin_loan_buying_power`

**目标**

- 覆盖“初始现金不足但在配置化融资额度内仍可完成买单”的最小 margin buying-power 语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- `RunSpec.max_margin_loan` 是否能扩展 execution/accounting 的可用资金边界
- ledger 是否能显式保留 `margin_loan` 与 `margin_headroom`
- baseline 是否能冻结“持仓市值 > 现金，权益仍保持正确”的结果

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 1 笔 fill：`15.0`
- `ledger[-1].margin_loan` 应稳定为 `50.0`
- 终值应稳定为 `100.0`

---

### Case M - `baseline_margin_interest_accrual`

**目标**

- 覆盖“融资余额会按日累计 financing cost，并压缩后续权益”的最小账本语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- `RunSpec.margin_interest_daily_rate` 是否能驱动日级融资成本累计
- realized pnl / equity 是否会把这部分 financing cost 计入结果
- baseline 是否能稳定冻结融资成本的复利累计结果

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 1 笔 fill：`15.0`
- `ledger[-1].margin_loan` 应稳定为 `66.55`
- 终值应稳定为 `83.45`

---

### Case N - `baseline_intraday_credit_same_day_chain`

**目标**

- 覆盖“日内信用额度支持同 execution date 资金链，但日终先与 cash/pending proceeds 净额对冲”的最小语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- `RunSpec.intraday_credit_limit` 是否能放宽同日执行阶段的资金上限
- accounting 是否会在日终把这部分日内信用额度先与 pending proceeds 对冲，而不是直接留成隔夜 margin
- baseline 是否能稳定冻结“同日放大成交、次日不留融资”的结果

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 2 笔 fills：`15.0`、`15.0`
- `ledger[-1].intraday_credit_headroom` 应稳定为 `50.0`
- `ledger[-1].margin_loan` 应稳定为 `0.0`
- 终值应稳定为 `100.0`

---

### Case O - `baseline_margin_buffer_caps_overnight_leverage`

**目标**

- 覆盖“house/maintenance style margin buffer 会压缩有效隔夜融资上限”的最小语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- `RunSpec.margin_buffer_ratio` 是否会降低 portfolio/execution/accounting 共同使用的有效 `max_margin_loan`
- 订单是否会因此触发 partial fill，而不是继续吃满原始融资额度
- baseline 是否能稳定冻结 buffer 后的 `17` 股成交结果

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应显式输出：
  - `partial_fill_cash_limit`
- fills 应稳定为：`17.0`
- `ledger[-1].margin_loan` 应稳定为 `70.0`
- 终值应稳定为 `100.0`

---

### Case P - `baseline_maintenance_margin_caps_levered_buy`

**目标**

- 覆盖“融资 headroom 尚有余额，但 maintenance margin requirement 已阻止继续加杠杆”的最小 house-risk 语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- `RunSpec.long_maintenance_margin_ratio` 是否会对 `BUY` fill 形成独立于 `buying_power` 的第二层约束
- fill / rejection / ledger 是否能稳定冻结 maintenance-margin gating 的结果
- accounting / analytics 是否能显式输出 `maintenance_margin_requirement` 与 `maintenance_margin_excess`

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 1 笔 fill：`20.0`
- 应显式输出：
  - `partial_fill_maintenance_margin`
- `ledger[-1].maintenance_margin_requirement` 应稳定为 `100.0`
- `ledger[-1].maintenance_margin_excess` 应稳定为 `0.0`
- 终值应稳定为 `100.0`

---

### Case Q - `baseline_house_maintenance_buffer_caps_levered_buy`

**目标**

- 覆盖“raw maintenance requirement 还满足，但 broker house buffer 已要求额外 excess，因此继续加杠杆会被更早拦截”的最小 house-rule 语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- `RunSpec.house_maintenance_margin_buffer_ratio` 是否会把 maintenance target 从“刚好 >= 0”提升到“需保留额外 excess”
- execution / accounting / analytics 是否能对同一 house-buffer 目标保持一致口径
- fill / rejection / ledger 是否能稳定冻结 buffer 后的杠杆上限

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 1 笔 fill：`16.0`
- 应显式输出：
  - `partial_fill_maintenance_margin`
- `ledger[-1].maintenance_margin_requirement` 应稳定为 `80.0`
- `ledger[-1].maintenance_margin_excess` 应稳定为 `20.0`
- 终值应稳定为 `100.0`

---

### Case R - `baseline_forced_maintenance_liquidation_long`

**目标**

- 覆盖“后续 trade date 上价格回撤导致 maintenance excess 失守，系统会自动生成 forced `SELL` 把仓位收缩回允许区间”的最小强平语义

**V1 参考**

- `tests/test_slot_cash_regressions.py`

**V2 关注点**

- later-date maintenance margin call 是否会触发 system-generated closeout fill
- forced fill metadata 是否能稳定冻结 `forced_liquidation` / `liquidation_reason`
- closeout 后 ledger 是否能正确保留 `pending_proceeds`、`margin_loan` 与剩余 maintenance excess

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 2 笔 fills：`20.0`、`5.0`
- 不应输出 rejection
- `ledger[-1].pending_proceeds` 应稳定为 `40.0`
- 终值应稳定为 `60.0`

---

### Case S - `baseline_short_sell_borrow_fee_cover`

**目标**

- 覆盖“short sell proceeds 被阻塞为 collateral、cover 时释放、持仓期间按日计提 borrow fee”的最小 short-side 语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- `SHORT_SELL` 后的 proceeds 是否进入 `held_short_proceeds` / `blocked_cash`，但不会直接进入普通 long buy `buying_power`
- `BUY_TO_COVER` 是否优先释放并消费对应 short collateral
- accounting 是否能正确输出 `market_value_short`、short-side equity、borrow fee 与 cover 后的 collateral release

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 2 笔 fills：`10.0`、`10.0`
- `ledger[-1].market_value_short` 应稳定为 `0.0`
- `ledger[-1].available_cash` 应稳定为 `109.0`
- 终值应稳定为 `109.0`

---

### Case T - `baseline_short_borrow_capacity_queue`

**目标**

- 覆盖“execution bar 上 short borrow availability 有上限，且同 bar 多个 short orders 会顺序争抢同一 borrow pool”的最小 locate-cap 语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- `short_borrow_available` 是否会限制 `SHORT_SELL` 的最大可成交数量
- 同 symbol + 同 execution bar 的多个 short orders 是否会按 `order_sequence` 共享同一 borrow pool
- rejection / fill metadata 是否能稳定冻结 borrow-cap queue 的结果

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 2 笔 fills：`4.0`、`2.0`
- 应显式输出：
  - `partial_fill_borrow_limit`
- `ledger[-1].available_cash` 应稳定为 `100.0`
- 终值应稳定为 `100.0`

---

### Case U - `baseline_short_locate_lifecycle_queue`

**目标**

- 覆盖“后续 execution date 上 open short position 会持续占用 locate headroom，而 `BUY_TO_COVER` / 已有持仓变化会影响后续 short 可开数量”的最小 locate lifecycle 语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- `short_locate_available` 是否会限制 execution date 上的总 short quantity，而不只是同 bar 新单
- 已有 short position 是否会消耗后续 locate headroom
- fill metadata 是否能稳定冻结 `locate_capacity_before/after`

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 2 笔 fills：`4.0`、`2.0`
- 应显式输出：
  - `partial_fill_locate_limit`
- `ledger[-1].available_cash` 应稳定为 `100.0`
- 终值应稳定为 `100.0`

---

### Case V - `baseline_short_locate_recall_closeout`

**目标**

- 覆盖“后续 trade date 上 locate cap 下调后，系统会自动把 open short position 收缩回 locate 上限”的最小 locate recall / forced close-out 语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- `short_locate_available` 是否会在后续 trade date 上触发 system-generated `BUY_TO_COVER`
- synthetic fill metadata 是否能稳定冻结 `locate_recall` / `locate_limit_before` / `locate_required_reduction_before`
- locate recall closeout 之后，ledger 是否能稳定反映新的 short exposure 与 available cash

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 2 笔 fills：`8.0`、`3.0`
- 不应输出 rejection
- `ledger[-1].available_cash` 应稳定为 `100.0`
- 终值应稳定为 `100.0`

---

### Case W - `baseline_short_locate_recall_partial_closeout`

**目标**

- 覆盖“locate recall 已触发 forced closeout，但同一 closeout bar 流动性不足，只能先部分回补并留下 residual rejection”的最小 partial-closeout 语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- forced `BUY_TO_COVER` 是否会先成交可得数量，再把剩余缺口显式建模为 residual rejection
- rejection metadata 是否能稳定冻结 `remaining_closeout_quantity` / `closeout_status_after` / `bar_liquidity_before`
- trade-log / diagnostics 是否都能保留这类 system-generated closeout metadata

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 2 笔 fills：`8.0`、`2.0`
- 应显式输出：
  - `forced_closeout_insufficient_liquidity`
- `ledger[-1].available_cash` 应稳定为 `100.0`
- 终值应稳定为 `100.0`

---

### Case X - `baseline_short_borrow_pricing_tiers`

**目标**

- 覆盖“同一 symbol 的累计 short quantity 跨 tier 递增时，不同数量区间使用不同 borrow fee rate”的最小 tiered-borrow 语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- `RunSpec.short_borrow_rate_tiers` 是否会按当前已开 short quantity 对后续 `SHORT_SELL` 做累计分层定价
- fill metadata 是否能稳定冻结 `borrow_rate_tier_allocations`
- accounting 是否能把同一笔 short fill 拆成多个 tier-priced lots，并按 lot 费率累计 borrow cost

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 2 笔 fills：`3.0`、`4.0`
- 不应输出 rejection
- `ledger[-1].available_cash` 应稳定为 `98.2`
- 终值应稳定为 `98.2`

---

### Case Y - `baseline_house_maintenance_buffer_caps_short_sell`

**目标**

- 覆盖“short-side raw maintenance requirement 还可接受，但 broker house buffer 已要求额外 excess，因此继续放大 short exposure 会被更早拦截”的最小 house-rule 语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- `RunSpec.house_maintenance_margin_buffer_ratio` 是否会在 `SHORT_SELL` 场景下压缩允许的 short leverage 上限
- execution / accounting / analytics 是否能对同一 short-side house-buffer target 保持一致口径
- fill / rejection / ledger 是否能稳定冻结 buffer 后的 short position 上限

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 1 笔 fill：`16.0`
- 应显式输出：
  - `partial_fill_maintenance_margin`
- `ledger[-1].maintenance_margin_requirement` 应稳定为 `80.0`
- `ledger[-1].maintenance_margin_excess` 应稳定为 `20.0`
- 终值应稳定为 `100.0`

---

### Case Z - `baseline_short_locate_recall_insufficient_cash`

**目标**

- 覆盖“locate recall 已要求 forced `BUY_TO_COVER`，但高价回补时 covering power 连最小 lot 都付不起，因此 closeout 直接落入 insufficient-cash residual rejection”的最小 closeout 失败语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- `forced_closeout_insufficient_cash` 是否会在 locate recall 场景下稳定触发
- rejection metadata 是否能稳定冻结 `covering_power_before` / `available_cash_before` / `remaining_closeout_quantity`
- baseline 是否能冻结“short position 仍残留、equity 大幅恶化”的账本结果

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 1 笔 fill：`8.0`
- 应显式输出：
  - `forced_closeout_insufficient_cash`
- `ledger[-1].available_cash` 应稳定为 `1.0`
- 终值应稳定为 `-719.0`

---

### Case AA - `baseline_short_locate_recall_unresolved`

**目标**

- 覆盖“locate recall 已要求 forced `BUY_TO_COVER`，但 required closeout 小于最小 lot，系统无法执行任何最小成交单位，因此 closeout 保持 unresolved residual”的最小 min-lot 失败语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- `forced_closeout_unresolved` 是否会在 locate recall 场景下稳定触发
- rejection metadata 是否能稳定冻结 `required_closeout_quantity` / `remaining_closeout_quantity` / `covering_power_before`
- baseline 是否能冻结“closeout 尝试发生，但最终一个 lot 也没法成交”的结果

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 1 笔 fill：`200.0`
- 应显式输出：
  - `forced_closeout_unresolved`
- `ledger[-1].available_cash` 应稳定为 `100.0`
- 终值应稳定为 `100.0`

---

### Case AB - `baseline_side_specific_orderbook_pools`

**目标**

- 覆盖“当 bar 提供 `ask_volume` / `bid_volume` 时，同 symbol + 同 execution bar 的 opposite-side orders 应消耗不同 orderbook side pool，而不是误抢同一个 generic volume”的最小 orderbook 语义

**V1 参考**

- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

**V2 关注点**

- `BUY` / `BUY_TO_COVER` 是否优先读取 `ask_volume`，`SELL` / `SHORT_SELL` 是否优先读取 `bid_volume`
- fill metadata 是否能稳定冻结 `liquidity_pool` 与 side-specific `bar_liquidity_before/after`
- baseline 是否能冻结 opposite-side same-bar flow 不再互相挤占流动性的结果

**当前期望**

- 这是一个 **intentional_divergence** case
- V2 应完成 3 笔 fills：`5.0`、`3.0`、`3.0`
- 不应输出 rejection
- `ledger[-1].available_cash` 应稳定为 `100.0`
- 终值应稳定为 `100.0`

---

## 4. 差异归因

### 4.1 当前应保持对齐的区域

这些是当前最值得维持和 V1 一致的区域：

1. **TopN 排序的确定性**
   - 同日高分优先，分数相同按稳定顺序落位
   - 这是后续所有对照的前提

2. **`next_open` 基本成交语义**
   - 信号日不成交
   - 下一根 bar 的 open 才是最小成交锚点

3. **滑点/费用不重复计提**
   - slippage 应反映在 exec price
   - commission/stamp duty 作为额外费用单独记账

4. **现金不足时的最大可负担 partial fill**
   - 这在 V1 的 slot/broker 路线上已经存在
   - V2 现在也需要保持同类方向的资金语义

5. **卖出持仓上限约束**
   - long-only 语义下，sell fill 不应超过当前可卖持仓
   - 这属于 broker/accounting 一致性的基础约束

6. **基础融资额度与融资成本**
   - 当 `RunSpec.max_margin_loan > 0` 时，execution/accounting 应对同一融资余额口径保持一致
   - financing cost 必须进入 ledger，而不能只停留在执行器内部

7. **intraday credit / margin buffer**
   - intraday credit 用于放宽日内链路，不应无约束地直接变成隔夜杠杆
   - margin buffer 应同时约束 portfolio sizing、execution fill 与 accounting headroom

8. **minimal short borrow / tiered pricing / collateral**
   - `SHORT_SELL` 形成的 proceeds 应进入 collateral，而不是直接变成普通 long-side buying power
   - `BUY_TO_COVER` 与 short-side equity / borrow fee 必须和 accounting 口径一致
   - 当 `RunSpec.short_borrow_rate_tiers` 开启后，execution/accounting 必须对同一 symbol 的累计 short quantity 落在同一 borrow tier

9. **borrow availability / locate-cap queue**
   - 同一 execution bar 上，short borrow capacity 也应像 liquidity 一样是共享资源
   - short-side `partial_fill_borrow_limit` 与 `insufficient_borrow` 必须可回放、可诊断

10. **maintenance margin / house-risk checks**
   - 融资 headroom 不应等同于可无限继续加杠杆
   - `maintenance_margin_requirement` / `maintenance_margin_excess` 与 `partial_fill_maintenance_margin` 必须和 execution/accounting 口径一致
   - 当 `RunSpec.house_maintenance_margin_buffer_ratio` 开启后，execution / accounting / analytics 还必须对同一 house-buffer target 与 forced closeout 目标数量保持一致

11. **side-specific orderbook liquidity pools**
   - 当 bar 提供 `ask_volume` / `bid_volume` 时，BUY/BUY_TO_COVER 与 SELL/SHORT_SELL 不应误共享同一个 generic volume pool
   - side-specific pool 的选择、耗尽顺序与 remaining liquidity 轨迹必须可回放、可诊断

---

### 4.2 当前应接受差异的区域

这些不是“偏差”，而是 V2 当前的有意升级：

1. **结构化 rejection**
   - V1 里很多“不成交”发生在预检/过滤/跳过阶段
   - V2 明确把它们建模成 `OrderRejection`

2. **execution-aware price proxy**
   - V1 某些路径里，组合层与执行层的价格代理并不完全同构
   - V2 现在明确在 `next_open` 场景下用 next bar open 做 sizing proxy

3. **portfolio 层最小现金约束**
   - V1 某些阶段是“先选后裁”或在 broker 层处理
   - V2 当前选择在 portfolio 层先做最小可解释现金约束，并显式拒单

4. **rejection/fill 结果更结构化**
   - V1 更多是在 DataFrame 或日志层表达成交失败/部分成交
   - V2 当前明确把它拆成 `Fill` + `OrderRejection`

5. **shared bar liquidity queue**
   - V1 某些路径对同 bar 多订单的流动性竞争并不稳定或不可显式回放
   - V2 当前明确按 `order_sequence` 消耗共享 bar liquidity，并保留 metadata 以便诊断

6. **margin_loan / margin_headroom 显式出账**
   - V1 更多把融资能力混在 broker 内部现金路径里
   - V2 当前把融资余额与剩余 headroom 显式暴露到 ledger / diagnostics

7. **intraday credit 的日终净额对冲**
   - V1 很少显式区分“日内信用额度”和“隔夜融资余额”
   - V2 当前明确把 `intraday_credit_limit` / `intraday_credit_headroom` 与隔夜 `margin_loan` 拆开建模

8. **short collateral / short exposure 显式出账**
   - V1 主链几乎没有稳定的 short-side broker 口径
   - V2 当前明确把 `held_short_proceeds`、`market_value_short`、`gross_exposure` 与 `net_exposure` 透出到执行元数据与 ledger

9. **borrow-cap queue 显式建模**
   - V1 主链没有稳定的“同 bar 借券容量竞争”口径
   - V2 当前明确把 `short_borrow_available` 视为 same-bar shared resource，并保留前后容量元数据

10. **maintenance margin / house maintenance buffer 显式建模**
   - V1 主链几乎没有把“融资余额还没吃满，但权益已不允许继续扩 exposure”建成稳定契约
   - V2 当前明确把 maintenance requirement / excess 透出到账本与 fill metadata，并把它作为独立于 `buying_power` 的第二层成交约束
   - 当 `house_maintenance_margin_buffer_ratio` 开启后，V2 还会把 broker house rule 明确建模成“必须保留额外 excess”的更严格 target

11. **forced closeout residual rejection 显式建模**
   - V1 主链没有稳定的“系统已尝试强平/强平回补，但 closeout 仍未完全解决”的契约
   - V2 当前会把这类 failure 显式建模为 `forced_closeout_untradable` / `forced_closeout_insufficient_liquidity` / `forced_closeout_insufficient_cash` / `forced_closeout_unresolved`

12. **trade-log / diagnostics metadata 透传**
   - V1 很多执行上下文会在报表层被扁平化或丢失
   - V2 当前明确把 fill / rejection 的 `metadata` 原样透传到 trade-log 与 diagnostics，便于回放强平、queue 与 house-rule 语义

13. **side-specific orderbook pools 显式建模**
   - V1 主链没有稳定的 bid/ask depth pool 契约，opposite-side same-bar flow 往往混在 generic volume 里
   - V2 当前会在 `ask_volume` / `bid_volume` 存在时拆成 side-specific liquidity pool，并把 `liquidity_pool` 透出到 fill / rejection metadata

---

### 4.3 当前仍未解决、因此还不能拿去接主项目的区域

1. **richer borrow / locate / house-rule 一致性**
   - 当前 `DailyLedgerSnapshot` 已经显式输出 `blocked_cash / available_cash / pending_proceeds / buying_power`，也已补 `maintenance_margin_requirement` / `maintenance_margin_excess`
   - `sell_cash_settlement_lag`、`max_margin_loan`、`margin_interest_daily_rate`、`intraday_credit_limit`、`margin_buffer_ratio`、`long_maintenance_margin_ratio`、`short_maintenance_margin_ratio`、`house_maintenance_margin_buffer_ratio`、`short_borrow_daily_rate` 与 `short_borrow_rate_tiers` 也已进入公共合同并有 baseline 覆盖
   - `forced_closeout_insufficient_cash` / `forced_closeout_unresolved` 已有 explicit baseline 覆盖，maintenance-margin forced closeout 的 short-side 残余分支也已补齐；但更复杂 borrow recall / partial closeout、更复杂 borrow 规则与更复杂 house rules 还没有全部进入账本

2. **partial fill 的剩余细节**
   - 当前已支持现金不足、流动性上限与持仓上限导致的 partial fill
   - 也已补同 bar shared-liquidity queue、borrow-cap queue、side-specific bid/ask pools 与 maintenance-margin partial fill
   - 但还没有更完整的撤单、跨 bar priority、price-level depth、订单类型 / TIF 与成交回报语义

3. **corporate action / richer borrow / richer financing**
   - 当前只落地了 minimal short borrow/collateral slice，这些更复杂规则仍未进入 V2 的最小主链

4. **真实 portfolio sizing 与 execution/accounting 一致性**
   - 当前 price proxy 与 execution 已更贴近
   - 但尚未覆盖 richer intraday-credit rules、partial/unfunded locate closeout 与更复杂 broker 资金口径

---

## 5. 决策：先补 broker 级资金语义，不先做主项目 adapter

这是本轮的明确决策。

### 原因 1 - 风险主轴不在入口，而在资金语义

如果入口先接上，但资金语义还不完整，后续所有对比结果都会混入“接口接通了，但账不对”的噪音。

### 原因 2 - 当前 V2 已经足够独立

`projects/engine_v2/` 已经有自己的：

- `pyproject.toml`
- `src/engine_v2/`
- `tests/`
- `run_backtest_v2()`

也就是说，“独立孵化”的目的已经达到了，不需要靠主项目 adapter 来证明它存在。

### 原因 3 - 过早接 adapter 的收益太低

现在接 adapter，能得到的只是：

- 主项目可以调用 V2

但得不到：

- 可直接信任的资金结果
- 可直接信任的 rejection 语义
- 可直接信任的对照结论

所以当前最优顺序应当是：

1. 继续补 broker 级资金语义
2. 再做更多 V1/V2 对照切片
3. 最后再讨论主项目 adapter

---

## 6. 本轮新增结论

本轮已新增完成：

1. **cash reservation / frozen cash / pending proceeds（第三轮）**
   - portfolio order metadata 已写入 `reserved_cash`
   - accounting / ledger 已显式输出 `blocked_cash` / `available_cash` / `pending_proceeds` / `buying_power`
   - fill / rejection 都会在账本层触发 release 还原，同日卖出待回款也可进入 buying power
   - `sell_cash_settlement_lag` 已进入公共 `RunSpec` 合同，execution/accounting 默认跟随 run spec 结算配置

2. **partial fill / queue（扩展轮）**
   - 已支持：
     - `partial_fill_cash_limit`
     - `partial_fill_volume_cap`
     - `partial_fill_position_limit`
   - 同 symbol + 同 execution bar 的订单会按 `order_sequence` 顺序共享同一流动性池

3. **basic margin buying power / financing（新一轮）**
   - `RunSpec.max_margin_loan` / `margin_interest_daily_rate` 已进入公共合同
   - execution/accounting 已共享 `margin_loan` 余额与 settled-proceeds repayment 规则
   - ledger / diagnostics 已显式输出 `margin_loan` / `margin_headroom`

4. **intraday credit / margin buffer（再下一轮）**
   - `RunSpec.intraday_credit_limit` / `margin_buffer_ratio` 已进入公共合同
   - execution/accounting 已共享 intraday-credit 日终净额对冲规则
   - portfolio sizing 也已改用 margin-buffer 后的有效隔夜融资上限

5. **minimal short borrow / collateral（最新一轮）**
   - `RunSpec.short_borrow_daily_rate` 已进入公共合同
   - execution/accounting 已共享 short-side collateral、`BUY_TO_COVER` 与日级 borrow fee 的最小账本口径
   - analytics 已显式输出 `market_value_short` / `gross_exposure` / `net_exposure`

6. **borrow availability / locate-cap queue（再下一轮）**
   - execution 已支持从 `short_borrow_available` 读取 same-bar borrow capacity
   - 同 bar 多个 short orders 会顺序消耗同一 borrow pool，并显式输出 `borrow_capacity_before/after`

7. **maintenance margin / house-risk checks（本轮）**
   - `RunSpec.long_maintenance_margin_ratio` / `short_maintenance_margin_ratio` / `house_maintenance_margin_buffer_ratio` 已进入公共合同
   - execution 现会对 `BUY` / `SHORT_SELL` 做 maintenance-margin gating，并把 house buffer 目标同时用于准入检查与 forced closeout sizing
   - short-side house maintenance buffer 现也已有 explicit regression / baseline 覆盖

8. **forced liquidation / closeout residual rejection（本轮继续）**
   - execution 现会在后续 execution date 与 run-end sweep 中重新检查 `maintenance_margin_excess` 与 `short_locate_available`
   - 若账户已跌破 maintenance requirement 或 locate cap 下调，会自动生成 synthetic forced `SELL` / `BUY_TO_COVER`
   - `forced_closeout_insufficient_cash` / `forced_closeout_unresolved` 现已补 explicit case，不再只是代码分支存在

9. **trade-log / diagnostics metadata passthrough（本轮继续）**
   - analytics 现会完整保留 fill / rejection `metadata`
   - forced closeout、house-rule、queue 与 tiered-borrow 诊断上下文不再在 reporter 层丢失

10. **side-specific orderbook pools（本轮继续）**
   - execution 现会在 bar 提供 `ask_volume` / `bid_volume` 时拆出独立的 bid/ask liquidity pool
   - opposite-side same-bar flow 不再误共享一个 generic `volume` pool
   - fill / rejection metadata 现会显式输出 `liquidity_pool`

11. **richer locate lifecycle / cross-day locate headroom（本轮继续）**
   - execution 现会把 `short_locate_available` 视为 execution date 上的总 locate cap，而不是只约束同 bar 新单
   - open short position 会持续占用 locate headroom，`BUY_TO_COVER` 会释放 headroom
   - fill metadata 会显式输出 `locate_capacity_before/after`
   - rejection 现已补 `partial_fill_locate_limit` / `insufficient_locate`

12. **locate recall / forced close-out（本轮继续）**
   - execution 现会在后续 execution date 与 run-end sweep 中检查 `short_locate_available`
   - 当 locate cap 下调后，会自动生成 synthetic `BUY_TO_COVER`
   - fill metadata 会显式输出 `locate_recall` / `closeout_reason` / `locate_limit_before` / `locate_required_reduction_before`

13. **borrow pricing tiers（本轮继续）**
   - `RunSpec.short_borrow_rate_tiers` / `ShortBorrowRateTier` 已进入公共合同
   - execution 现会按 symbol 当前已开 short quantity 为新 short fill 分配 `borrow_rate_tier_allocations`
   - accounting 现按 short lot 固化的 `borrow_daily_rate` 逐 lot 计提 borrow fee

14. **额外 baseline cases**
   - 已从 3 个增加到 53 个 baseline cases
   - 新增覆盖：同日卖出待回款复用、期末 pending proceeds 保留、多订单顺序耗尽 buying power、两日 settlement lag carry、共享 bar 流动性队列、sell position-limit partial fill、margin-loan buying power、financing accrual、intraday credit、margin-buffered leverage、maintenance-margin-gated leverage、house-maintenance-buffer leverage、house-buffer-triggered forced closeout、house-maintenance-buffer short leverage、forced maintenance liquidation、maintenance-burden-ranked liquidation、short sell + borrow fee + cover、short borrow capacity queue、short locate lifecycle queue、short locate recall closeout、short locate recall partial closeout / unresolved residual、short locate recall insufficient cash、short locate recall unresolved、side-specific bid/ask orderbook pools、bid/ask price reference、多档 depth VWAP、FOK insufficient depth、limit GTC later-bar cross、GTC replace later order、resting GTC priority、cancel acknowledgment、in-place GTC modify、multi-revision GTC modify + cancel、replace lineage chain、stale competing replacement ignore、invalid modify target rejection、incompatible replace target rejection、same-day replace->cancel(new leaf)、replacement-leaf priority reset、modify-preserved leaf priority、short maintenance closeout insufficient cash、short maintenance closeout unresolved、short maintenance depth cash gap、short borrow pricing tiers

---

15. **bid/ask price reference + order-type / TIF（本轮继续）**
   - execution 现会优先读取 `ask_price` / `bid_price`，在 side-specific 价位缺失时再回退到 `open`
   - 多档 `ask_price_1..n` / `ask_volume_1..n`、`bid_price_1..n` / `bid_volume_1..n` 已可直接驱动 depth-aware VWAP fill
   - `Order.limit_price` 已进入公共合同，`LIMIT + DAY/IOC/FOK/GTC` 现已有最小可回放语义
   - fill / rejection metadata 现会显式输出 `reference_price_source`、`execution_attempt_index`、`execution_attempt_count`、`attempted_execution_dates`、`queue_sequence` 与 `depth_levels_consumed`

16. **short maintenance closeout residual branches（本轮继续）**
   - maintenance-margin forced closeout 现会先计算经济上需要的 closeout target，再与最小 lot / liquidity / cash 约束组合
   - short-side `forced_closeout_insufficient_cash` / `forced_closeout_unresolved` 现已补 explicit regression / baseline 覆盖
   - 这让 maintenance-margin forced closeout 不再只验证“能不能强平”，还开始验证“为什么这次没法把 residual 清干净”

---

17. **cancel/replace + richer TIF（本轮继续）**
   - `Order.cancel_target_order_id` / `replace_target_order_id` 已进入公共合同，最小支持 pending `LIMIT + GTC` 的 cancel / replace
   - `TimeInForce.FOK` 已进入合同：当 full size 无法在首个 execution bar 完整成交时，会整单输出 `fok_expired`
   - 被替换 / 撤销的旧单现会输出 `order_replaced` / `order_cancelled`，不再误判成 `gtc_expired`
   - control request 本身现会输出显式 `replace_acknowledged` / `cancel_acknowledged` lifecycle event，不再把 ack 和 rejection 混在一起

18. **forced closeout / house-rule 组合（本轮继续）**
   - locate recall 与 maintenance liquidation 已支持按 depth level 计算真实 cover / liquidation 成本
   - fill metadata 现会显式输出 `closeout_executable_quantity_before`、`closeout_liquidity_gap_before`、`closeout_cash_gap_before`
   - 已新增 short-side house buffer + depth + covering cash gap 的 explicit baseline case

---

19. **priority / lineage / replay（本轮继续）**
   - execution metadata 现会显式输出 `priority_trade_date` / `priority_sequence` / `resting_bar_count_before_attempt`
   - replacement order 现会保留 `lineage_root_order_id` / `lineage_parent_order_id` / `lineage_path`
   - analytics 现已补 `order_events` / `execution_replay`，用于回放 cancel ack、replace lineage 与 target terminal reason

20. **true modify / richer closeout report / replay flatten（本轮完成）**
   - 公共 `Order` 合同新增 `modify_target_order_id`，最小支持 pending `LIMIT + GTC` 的 in-place modify
   - modify request 会输出 `modify_acknowledged`，target order 后续 fill 继续保留原 `order_id` / priority，只更新 active quantity / limit
   - maintenance forced closeout 现按 `maintenance_burden` 排序候选，而不再只是按 symbol 顺序扫描
   - fill / rejection / replay 现已补 `closeout_candidate_rank` / `closeout_candidate_count` / `closeout_maintenance_burden_before`
   - `execution_replay` 现额外补 `stage`、`control_action_kind`、`active_modify_action_order_id`、`modify_revision_index` / `modify_revision_count`、`system_generated`、`forced_closeout`、`closeout_reason` 等扁平字段
   - 新增 baseline：
     - `baseline_long_maintenance_prefers_largest_burden`
     - `baseline_gtc_modify_in_place`

21. **multi-revision modify / house-buffer trigger / broker report（本轮完成）**
   - multi-revision modify 现已补 explicit regression，覆盖 `modify -> modify -> cancel`
   - control event / terminal rejection 现补 `control_action_sequence`，replay 不再依赖 `record_id` 偶然排序
   - maintenance forced closeout 现补 `closeout_trigger_kind` / `closeout_target_shortfall_before`，可区分 raw maintenance 与 house-buffer target 触发
   - analytics 现新增 `broker_report`，统一输出 fill / order_event / rejection 的 broker-style 平铺记录
   - 新增 baseline：
     - `baseline_house_buffer_forced_closeout_long`
     - `baseline_gtc_multi_modify_then_cancel`

---

22. **modify-replace crossover / mixed closeout chain / richer broker payload（本轮完成）**
   - same-day `modify -> replace` 现会把 modify 后的 active requested quantity 冻结到 `replace_acknowledged` 与 target terminal rejection
   - replacement lineage 上的 modify 现显式冻结为“只允许当前 active leaf 生效”；stale ancestor target 会被忽略，不会错误追随到 leaf
   - mixed long/short maintenance closeout 现已补 explicit regression / baseline，覆盖 `BUY_TO_COVER -> SELL -> BUY_TO_COVER` 的跨资产 closeout chain
   - long-short accounting 现保留 execution 返回的同日 fill 顺序，不再因按 symbol 重排而打乱 forced-closeout cash/proceeds 传递
   - `broker_report` 现继续补齐 `attempted_execution_dates`、`lineage_path`、`target_lineage_path`、`control_lineage_path`、`bar_liquidity_before` / `after`、`closeout_executable_quantity_before`、`closeout_liquidity_gap_before`、`closeout_cash_gap_before`、`depth_levels_consumed`
   - 新增 baseline：
     - `baseline_gtc_modify_then_replace_same_day`
     - `baseline_mixed_long_short_forced_closeout_chain`

---

23. **active-leaf-only control semantics / stale lineage target ignore（本轮完成）**
   - replacement lineage 上的 `cancel / replace / modify` 现统一冻结为“只允许当前 active leaf 生效”
   - stale ancestor target 与 stale competing replacement target 现统一按 ignore 处理，不再生成错误 ack，也不再被当成普通 executable order 继续撮合
   - same-day `replace(root) -> cancel(new leaf)` 现已有 explicit regression / baseline，冻结为合法链路
   - 新增 baseline：
     - `baseline_gtc_stale_competing_replace_ignored`
     - `baseline_gtc_replace_then_cancel_new_leaf_same_day`

---

24. **priority provenance / multi-leaf queue priority（本轮完成）**
   - replacement leaf 现显式以自身 submission 重新开始 queue priority，不再只是从 fill 顺序里间接推断
   - modify 现显式保留当前 active leaf priority，不会把 queue age 回退到 root
   - `execution_replay` / `broker_report` 现已平铺 `priority_origin_*`、`target_priority_*` 与 `control_priority_*`
   - 新增 baseline：
     - `baseline_gtc_replacement_leaf_resets_queue_priority`
     - `baseline_gtc_modify_preserves_leaf_priority`

---

25. **lineage-total residual quantity policy（本轮完成）**
   - `replace.quantity` 与 `modify.quantity` 现统一解释为 lineage total desired quantity，不再在 replacement leaf 上退化成“新的 open residual”
   - active leaf 的 executable residual 现会扣除 `lineage_path` 上 ancestor + leaf 已成交数量
   - `cancel` / `replace` terminal fact、`execution_replay` 与 `broker_report` 现已平铺最小 residual explanation 字段
   - 新增 baseline：
     - `baseline_gtc_replace_residual_uses_lineage_total`
     - `baseline_gtc_replace_modify_residual_uses_lineage_total`

---

26. **repo-local V1 structured shadow bridge（本轮完成）**
   - fixed shadow 的 V1 result 现已补最小结构化 `orders` / `fills` / `rejections` / `ledger`，不再只剩 `metrics/trades/curve`
   - `fills` quantity 现按 V1 `curve` + `trades` 派生，`final_exit` 会被显式忽略，避免把 run-end summary 伪装成与 V2 等价的 broker fill
   - `shadow_diff.json` 现会直接比较最小 `orders/fills/rejections/ledger` 字段，而不是把这 4 个 section 整段记成 `not_yet_supported`
   - `shadow_suite_manifest.json` 的 fixed suite 聚合结果现已回落到 `unsupported_section_counts = {}` / `bridge_gap_reason_counts = {}`

---

27. **fixed shadow rejection / liquidity divergence cases（本轮完成）**
   - fixed shadow cases 现已从 6 个扩到 8 个，新增 open-only `partial_fill_volume_cap` 与 zero-volume `no_volume` 两个 intentional-divergence case
   - 这轮新增 case 继续保持 single-symbol / legacy next-open long-only frame，不引入 multi-symbol shadow harness 重构
   - `shadow_suite_manifest.json` 现已直接汇总新增 `intentional_divergence_reason_code`：
     - `open_only_volume_cap`
     - `zero_volume_rejection`
   - current fixed suite 现不再只覆盖 orderbook spread/depth divergence，也覆盖 open-only bar 的 rejection / liquidity divergence

---

28. **fixed shadow sell-side liquidity / rejection divergence cases（本轮完成）**
   - fixed shadow cases 现已从 8 个扩到 10 个，新增 sell-side `partial_fill_volume_cap` 与 sell-side `no_volume` 两个 round-trip intentional-divergence case
   - 这轮新增 case 继续保持 single-symbol / legacy next-open long-only frame，不引入 forced-closeout / margin closeout 状态空间
   - `shadow_suite_manifest.json` 现已直接汇总新增 `intentional_divergence_reason_code`：
     - `sell_open_only_volume_cap`
     - `sell_zero_volume_rejection`
   - current fixed suite 现不再只在 buy side 覆盖 open-only liquidity / rejection divergence，sell side 也已有最小固定证据

---

29. **fixed shadow sell-side bid-depth VWAP + replace-gate assessment（本轮完成）**
   - fixed shadow cases 现已从 10 个扩到 11 个，新增 sell-side `bid_depth` VWAP round-trip intentional-divergence case
   - 新 case 会冻结 sell leg 的 `liquidity_pool = bid_depth`、`reference_price_source = bid_price_1`、`depth_level_count_consumed >= 2` 与 VWAP 价格证据
   - 本轮同时新增 `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`，把当前 fixed shadow 能证明什么、还不能证明什么，以及为什么当前仍不能替换 V1 主链单点写清
   - current fixed suite 现不再只在 buy side 覆盖 depth-driven orderbook divergence，sell side 也已有最小固定证据

---

30. **fixed shadow minimal multi-symbol proceeds parity（本轮完成）**
   - fixed shadow cases 现已从 11 个扩到 12 个，新增 1 个 minimal multi-symbol same-day proceeds round-trip parity case
   - `ShadowCase.frame` 现不再被 CLI adapter 强制压成单 symbol，V2 request 会从 combined frame 派生 `RunSpec.universe` / `PricePanel.frames` / shared trading calendar
   - repo-local V1 bridge 对 multi-symbol fixed case 现不再复用 single-stock `backtest_results()`，而是切到最小 `run_broker_portfolio()` bridge
   - current fixed suite 因此已不再是绝对意义上的 single-symbol；replace-gate 里最明确的一个 portfolio blind spot 已开始被固定切片收口

---

31. **fixed shadow portfolio blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 12 个扩到 14 个，新增：
     - `legacy_next_open_multi_order_cash_chain_partial_fill_parity`
     - `legacy_next_open_multi_symbol_rank_competition_round_trip_parity`
   - repo-local fixed-order V1 bridge 现补到 same-day multi-order cash-chain partial-fill parity，对 `baseline_multi_order_cash_chain_partial_fill` 已有 shadow 对照证据
   - top_n broker bridge 现补到 multi-symbol rank competition parity，对“同日多个 buy candidates 竞争有限 slot”已有最小 fixed-slice 对照证据
   - current fixed suite 因此已不再只靠 1 个 portfolio parity slice 支撑 replace-gate，而是最少补到了 same-day proceeds / cash-chain partial fill / rank competition 三类 portfolio blind spot

---

32. **fixed shadow execution guardrails follow-up（本轮完成）**
   - fixed shadow cases 现已从 14 个扩到 16 个，新增：
     - `legacy_next_open_shared_bar_liquidity_queue_parity`
     - `legacy_next_open_sell_position_limit_round_trip_parity`
   - repo-local fixed-order V1 bridge 现补最小 volume-cap aware helper，对 `baseline_shared_bar_liquidity_queue` 已有 fixed shadow parity evidence
   - repo-local fixed-order V1 bridge 对 sell-side position-limit partial fill 现已有 fixed shadow parity evidence，对 `baseline_partial_fill_position_limit` 的最小 broker-fact 对照也已补齐
   - current fixed suite 因此已不再只补 portfolio blind spot，也开始把 shared liquidity queue 与 sell-side position-limit 这两类 execution guardrail 收口成固定 parity evidence

---
33. **fixed shadow control-order blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 16 个扩到 18 个，新增：
     - `legacy_next_open_gtc_resting_priority_queue_parity`
     - `legacy_next_open_gtc_replace_priority_reset_parity`
   - repo-local fixed-order V1 bridge 现补最小 pending GTC + replace helper，对 older resting GTC vs later day order 的 shared-liquidity queue 已有 fixed shadow parity evidence
   - repo-local fixed-order V1 bridge 现也能对 replacement leaf priority reset 产出最小 `orders/fills/rejections/ledger` parity facts，对 control-order replace-gate blind spot 开始形成固定证据
   - current fixed suite 因此已不再只补 portfolio blind spot 与 execution guardrail blind spot，也开始把 GTC resting priority 与 replacement-leaf priority reset 这两类 control-order blind spot 收口成固定 parity evidence

---
34. **fixed shadow control-event blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 18 个扩到 20 个，新增：
     - `legacy_next_open_gtc_cancel_acknowledged_parity`
     - `legacy_next_open_gtc_modify_in_place_parity`
   - repo-local fixed-order V1 bridge 现补最小 synthetic `events` helper，对 pending GTC cancel / modify 已能产出最小 `cancel_acknowledged` / `modify_acknowledged` parity evidence
   - `shadow_diff` 现已把 `events` 纳入最小固定对照面，当前会冻结 `event_type`、`order_id`、`metadata.target_order_id`、`metadata.new_requested_quantity`、`metadata.new_limit_price` 与 `metadata.modify_priority_preserved`
   - current fixed suite 因此已不再只补 portfolio blind spot、execution guardrail blind spot 与 control-order queue blind spot，也开始把最基础的 cancel / modify control-event blind spot 收口成固定 parity evidence

---
35. **fixed shadow control-runtime blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 20 个扩到 22 个，新增：
     - `legacy_next_open_gtc_replace_then_cancel_new_leaf_parity`
     - `legacy_next_open_gtc_multi_modify_then_cancel_parity`
   - repo-local fixed-order V1 bridge 的 same-day control timing 现已修正为 post-attempt runtime：先执行当日 next-open pending attempt，再按同日 `order_sequence` 处理 `modify` / `replace` / `cancel` / new submission
   - `replace` 现会立刻激活新 leaf，允许更晚 sequence 的同日 `cancel` 正确 target 新 leaf；`modify` 只影响后续 attempts，不回写已经发生的当日 fill
   - `shadow_diff` 对 `rejections` 现采用 canonical sorted compare，因此 `replace -> cancel(new leaf)` 不再因 V1/V2 rejection 原始顺序不同而制造假 diff
   - current fixed suite 因此已不再只补 control-event blind spot，也开始把最小 multi-step control-runtime blind spot 收口成固定 parity evidence

---
36. **fixed shadow stale-lineage blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 22 个扩到 24 个，新增：
     - `legacy_next_open_gtc_stale_cancel_ignored_parity`
     - `legacy_next_open_gtc_stale_competing_replace_ignored_parity`
   - repo-local fixed-order V1 bridge 现补最小 lineage-root / active-leaf helper，能区分“target truly inactive”与“target stale but lineage still active”
   - stale ancestor `cancel` request 现会在 active leaf 仍存在时被 ignore，不会错误产出 `cancel_acknowledged` / `order_cancelled`
   - competing stale `replace` request 现会被 ignore，不会错误变成 active / executable competing leaf
   - current fixed suite 因此已不再只补 multi-step control-runtime blind spot，也开始把最小 stale-lineage ignore blind spot 收口成固定 parity evidence

---
37. **fixed shadow lineage-runtime blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 24 个扩到 26 个，新增：
     - `legacy_next_open_gtc_stale_modify_ignored_parity`
     - `legacy_next_open_gtc_multi_replace_chain_parity`
   - stale ancestor `modify` request 现会在 active leaf 仍存在时被 ignore，不会错误产出 `modify_acknowledged`
   - two-step replacement lineage chain 现会稳定只保留最后一个 active leaf，earlier root / mid leaf 会被固定为 `order_replaced`
   - repo-local fixed shadow runtime 这轮没有继续扩写新的通用 lineage helper，说明现有 lineage-root / active-leaf tracking 已足以承载 stale modify ignore 与 minimal multi-replace continuation
   - current fixed suite 因此已不再只补 stale-lineage ignore blind spot，也开始把最小 lineage-runtime continuation blind spot 收口成固定 parity evidence

---
38. **fixed shadow mixed-lineage runtime blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 26 个扩到 28 个，新增：
     - `legacy_next_open_gtc_modify_then_replace_same_day_parity`
     - `legacy_next_open_gtc_replace_modify_residual_parity`
   - same-day `modify -> replace` crossover 现会稳定冻结 `modify_acknowledged -> replace_acknowledged` 顺序，later fill 只来自 replacement leaf
   - `replace -> modify(active leaf)` 现会继续按 lineage-total residual 推进，later fill 不会把 modified leaf 当成 reopen size
   - repo-local fixed-order V1 bridge 这轮只补了 active leaf modify 的 lineage-total filled-quantity helper，使 replacement leaf modify 不再退化成 leaf-local residual 计算
   - current fixed suite 因此已不再只补 lineage-runtime continuation blind spot，也开始把最小 mixed replace+modify runtime blind spot 收口成固定 parity evidence

---
39. **fixed shadow mixed cancel-runtime blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 28 个扩到 30 个，新增：
     - `legacy_next_open_gtc_modify_replace_cancel_same_day_parity`
     - `legacy_next_open_gtc_replace_modify_cancel_residual_parity`
   - same-day `modify -> replace -> cancel(new leaf)` 现会稳定冻结 `modify_acknowledged -> replace_acknowledged -> cancel_acknowledged` 顺序，cancel target 会始终落在 replacement leaf，而不会回退到 root
   - `replace -> modify(active leaf) -> cancel` 现会把 cancel terminal branch 也继续约束在 lineage-total residual 口径，不会把 modified leaf 当成 leaf-local reopen quantity
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明现有 active-leaf tracking、canonical rejection compare 与 lineage-total residual 合同已足以承载 mixed cancel terminal branch
   - current fixed suite 因此已不再只补 mixed replace+modify runtime blind spot，也开始把 mixed replace+modify+cancel cancel-terminal blind spot 收口成固定 parity evidence

---
40. **fixed shadow post-cancel target-resolution blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 30 个扩到 32 个，新增：
     - `legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity`
     - `legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity`
   - `replace -> cancel(new leaf)` 之后，更晚再来的 stale-root `cancel` request 现会稳定转为 `invalid_control_target`，不再被误当作 stale-lineage ignore
   - `replace -> modify(active leaf) -> cancel` 之后，更晚再来的 leaf-target `modify` request 现会稳定产出 inactive-target rejection，不会 silent no-op，也不会错误 ack
   - repo-local fixed-order V1 bridge 这轮补了最小 invalid-control rejection helper，使 post-cancel inactive target 能落成结构化 `invalid_control_target`，而不再在 fixed shadow 中退化成 `ValueError`
   - current fixed suite 因此已不再只补 mixed cancel terminal branch blind spot，也开始把 post-cancel stale/inactive target-resolution blind spot 收口成固定 parity evidence

---
41. **fixed shadow terminal target-boundary blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 32 个扩到 34 个，新增：
     - `legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity`
     - `legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity`
   - `replace -> cancel(new leaf)` 之后，更晚再来的 stale-root `replace` request 现会稳定转为 `invalid_control_target`，不再退回 stale-lineage ignore
   - `replace -> modify(active leaf) -> cancel` 之后，更晚再来的 leaf-target `replace` request 现会稳定产出 inactive-target rejection，不会只在 `modify` action 上成立
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明上一轮补的 invalid-control rejection helper 已足以跨 `cancel / modify / replace` action 复用
   - current fixed suite 因此已不再让 terminal inactive-target boundary 停留在 action-centric 局部证据，而是开始按 target state 收口成固定 parity evidence

---
42. **fixed shadow terminal target-precedence blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 34 个扩到 36 个，新增：
     - `legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity`
     - `legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity`
   - `replace -> cancel(new leaf)` 之后，更晚再来的 stale-root wrong-side `replace` request 现会稳定优先落成 `incompatible_control_target`，不再被压扁成 `inactive_target`
   - post-cancel terminal branch 之后，更晚再来的 future-order `cancel` request 现会稳定优先落成 `future_target`，不再被误归因成 `inactive_target`
   - repo-local fixed-order V1 bridge 这轮补了最小 target classification helper，使 `missing / unsupported / future / incompatible / inactive` 的分流顺序与当前 V2 simulator 合同对齐
   - current fixed suite 因此已不再只在 terminal branch 后冻结“有没有 rejection”，也开始冻结“为什么是这个 target status，而不是另一个 status”的 precedence evidence

---
43. **fixed shadow terminal target-kind blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 36 个扩到 38 个，新增：
     - `legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity`
     - `legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity`
   - post-cancel terminal branch 之后，更晚再来的 missing-target `cancel` request 现会稳定优先落成 `missing_target`，不再 silent no-op，也不再退化成 bridge-specific 异常
   - post-cancel terminal branch 之后，更晚再来的 unsupported-target `cancel` request 现会稳定优先落成 `unsupported_target`，不再被压成 `inactive_target` 或漏掉 target-kind 证据
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明上一轮的最小 target classification helper 已足以覆盖 `missing / unsupported / future / incompatible / inactive`
   - current fixed suite 因此已不再只在 terminal branch 后冻结 precedence evidence，也开始把 target-kind coverage 本身收口成固定 parity evidence

---
44. **fixed shadow terminal target-crossover blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 38 个扩到 40 个，新增：
     - `legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity`
     - `legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity`
   - post-cancel terminal branch 之后，更晚再来的 future+unsupported `cancel` request 现会稳定优先落成 `unsupported_target`，不再只在分类函数里隐式成立
   - post-cancel terminal branch 之后，更晚再来的 future+incompatible `replace` request 现会稳定优先落成 `future_target`，不再只在 precedence 代码里隐式成立
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明当前最小 target classification helper 已足以覆盖两两 crossover precedence
   - current fixed suite 因此已不再只在 terminal branch 后冻结单点 target kind 与单点 precedence，也开始把 crossover precedence 本身收口成固定 parity evidence

---
45. **fixed shadow terminal target-multibranch blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 40 个扩到 42 个，新增：
     - `legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity`
     - `legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity`
   - post-cancel terminal branch 之后，更晚再来的 future+incompatible `modify` request 现会稳定优先落成 `future_target`，不再只在 `replace/cancel` action 上成立
   - post-cancel terminal branch 之后，更晚再来的 future+unsupported+incompatible `replace` request 现会稳定优先落成 `unsupported_target`，不再只在两两 precedence 上隐式成立
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明当前最小 target classification helper 已足以覆盖三段式 multi-branch crossover 与 modify-action precedence
   - current fixed suite 因此已不再只在 terminal branch 后冻结单点 kind 与两两 precedence，也开始把三段式 multi-branch + action crossover 收口成固定 parity evidence

---
46. **fixed shadow terminal target-action-matrix blind spots follow-up（本轮完成）**
   - fixed shadow cases 现已从 42 个扩到 44 个，新增：
     - `legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity`
     - `legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity`
   - post-cancel terminal branch 之后，更晚再来的 missing-target `replace` request 现会稳定优先落成 `missing_target`，不再只在 `cancel` action 上成立
   - post-cancel terminal branch 之后，更晚再来的 unsupported-target `modify` request 现会稳定优先落成 `unsupported_target`，不再只在 `cancel` action 或 crossover precedence 上隐式成立
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明当前最小 target classification helper 已足以覆盖 pure target-kind action invariance
   - current fixed suite 因此已不再只在 terminal branch 后冻结 target kind 本身与 multi-branch precedence，也开始把 pure target-kind × action matrix 收口成固定 parity evidence

---
47. **fixed shadow terminal target-action-matrix closure follow-up（本轮完成）**
   - fixed shadow cases 现已从 44 个扩到 46 个，新增：
     - `legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity`
     - `legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity`
   - post-cancel terminal branch 之后，更晚再来的 missing-target `modify` request 现会稳定优先落成 `missing_target`，不再只在 `cancel / replace` action 上成立
   - post-cancel terminal branch 之后，更晚再来的 unsupported-target `replace` request 现会稳定优先落成 `unsupported_target`，不再只在 `cancel / modify` action 或 crossover precedence 上隐式成立
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明当前最小 target classification helper 已足以覆盖 pure `missing / unsupported` target-kind × action 闭环
   - current fixed suite 因此已不再只在 terminal branch 后冻结局部 action invariance，也开始把 pure `missing / unsupported` target-kind × action matrix 收口成固定 parity 闭环证据

---
48. **fixed shadow terminal future-target action-matrix follow-up（本轮完成）**
   - fixed shadow cases 现已从 46 个扩到 48 个，新增：
     - `legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity`
     - `legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity`
   - post-cancel terminal branch 之后，更晚再来的 pure future-target `replace` request 现会稳定优先落成 `future_target`，不再只在 `cancel` action 或 future+incompatible crossover 上成立
   - post-cancel terminal branch 之后，更晚再来的 pure future-target `modify` request 现会稳定优先落成 `future_target`，不再只在 `cancel` action 或 future+incompatible crossover 上成立
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明当前最小 target classification helper 已足以覆盖 pure `future_target` action invariance
   - current fixed suite 因此已不再只在 terminal branch 后冻结 pure `future_target` 的局部 action invariance，也开始把 pure `future_target` 的 `cancel / replace / modify` action matrix 收口成固定 parity 闭环证据

---
49. **fixed shadow terminal higher-order multi-branch action-matrix follow-up（本轮完成）**
   - fixed shadow cases 现已从 48 个扩到 50 个，新增：
     - `legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity`
     - `legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity`
   - post-cancel terminal branch 之后，更晚再来的 future+unsupported+incompatible `cancel` request 现会稳定优先落成 `unsupported_target`，不再只在 `replace` action 或 pure `unsupported_target` 上隐式成立
   - post-cancel terminal branch 之后，更晚再来的 future+unsupported+incompatible `modify` request 现会稳定优先落成 `unsupported_target`，不再只在 `replace` action 或 pure `unsupported_target` 上隐式成立
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明当前最小 target classification helper 已足以覆盖更高阶 `unsupported > future > incompatible` action invariance
   - current fixed suite 因此已不再只在 terminal branch 后冻结三段式 multi-branch precedence 的单一 action 证据，也开始把更高阶 `future + unsupported + incompatible` 的 `cancel / replace / modify` action matrix 收口成固定 parity 闭环证据

---
50. **fixed shadow order-type / TIF runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 50 个扩到 52 个，新增：
     - `legacy_next_open_fok_insufficient_depth_divergence`
     - `legacy_next_open_limit_gtc_later_bar_cross_divergence`
   - `FOK` insufficient-depth case 现会稳定冻结 `fok_expired`、`time_in_force=fok` 与 `max_fillable_quantity=4.0`，并显式证明即使 `summary/curve` 仍 match，execution runtime contract 也可能已经分叉
   - later-bar `GTC` limit-cross case 现会稳定冻结 `2024-01-04` later-bar fill、`is_resting_order=True`、`execution_attempt_count=2` 与 `price=9.5`，不再把 resting-order contract 差异压缩成“是否最终有成交”
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明当前 fixed shadow runner 已足以承载 order-type / TIF runtime divergence 的结构化对照
   - current fixed suite 因此已不再只覆盖 price/depth/volume/rejection divergence，也开始把核心 `FOK` / later-bar `GTC` execution contract 收口成固定 intentional-divergence evidence

---
51. **fixed shadow IOC runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 52 个扩到 54 个，新增：
     - `legacy_next_open_limit_ioc_buy_not_marketable_divergence`
     - `legacy_next_open_limit_ioc_sell_not_marketable_divergence`
   - buy-side `IOC` case 现会稳定冻结 `ioc_expired`、`reference_price_source=ask_price` 与 `observed_price=10.5`，并显式证明 legacy open-price fill path 会与 ask-side marketability contract 分叉
   - sell-side `IOC` case 现会稳定冻结 `ioc_expired`、`reference_price_source=bid_price` 与 `observed_price=9.5`，并显式证明 legacy open-price exit path 会与 bid-side marketability contract 分叉
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明当前 fixed shadow runner 已足以承载 buy/sell 两侧 `IOC` runtime divergence 的结构化对照
   - current fixed suite 因此已不再只覆盖 `FOK` / later-bar `GTC` order-type runtime，也开始把 buy/sell `IOC` immediate expiry contract 收口成固定 intentional-divergence evidence

---
52. **fixed shadow DAY runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 54 个扩到 56 个，新增：
     - `legacy_next_open_limit_day_buy_not_marketable_divergence`
     - `legacy_next_open_limit_day_sell_not_marketable_divergence`
   - buy-side `DAY` case 现会稳定冻结 `limit_not_reached`、`reference_price_source=ask_price` 与 `observed_price=10.5`，并显式证明 legacy open-price fill path 会与 ask-side marketability contract 分叉
   - sell-side `DAY` case 现会稳定冻结 `limit_not_reached`、`reference_price_source=bid_price` 与 `observed_price=9.5`，并显式证明 legacy open-price exit path 会与 bid-side marketability contract 分叉
   - repo-local fixed-order V1 bridge 这轮未再新增 helper，说明当前 fixed shadow runner 已足以承载 buy/sell 两侧 `DAY` runtime divergence 的结构化对照
   - current fixed suite 因此已不再只覆盖 `IOC` / `FOK` / later-bar `GTC` order-type runtime，也开始把 buy/sell `DAY` single-bar expiry contract 收口成固定 intentional-divergence evidence

---
53. **fixed shadow cash-runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 56 个扩到 57 个，新增：
     - `legacy_next_open_pending_proceeds_carry_at_run_end_divergence`
   - run-end `pending_proceeds` carry case 现会稳定冻结 `ledger[2].cash=0.0`、`ledger[2].pending_proceeds=120.0`、`ledger[2].available_cash=0.0` 与 `ledger[2].buying_power=120.0`，并显式证明即使 `summary/curve/fills` 仍 match，run-end cash state 也可能已经与 V1 settled-cash 口径分叉
   - repo-local fixed shadow runner 这轮未再新增 helper，说明当前 structured ledger + evidence-check 合同已足以承载最小 cash-runtime divergence
   - current fixed suite 因此已不再只覆盖 buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` order-type runtime，也开始把 run-end `pending_proceeds` carry 这类更一般的 cash-runtime blind spot 收口成固定 intentional-divergence evidence
   - 本轮 assessment 同时确认：suite-wide `ledger.cash` parity 暂不宜直接提升为固定合同，因为多条 current round-trip parity slice 仍会在 run-end proceeds carry 上分叉

---
54. **fixed shadow portfolio cash-runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 57 个扩到 58 个，新增：
     - `legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence`
   - multi-symbol same-day proceeds run-end carry case 现会稳定冻结 `fills[2].metadata.pending_proceeds_before=1000.0`、`fills[2].metadata.buying_power_before=1000.0`、`fills[3].metadata.pending_proceeds_after=1200.0`，以及 `ledger[3].cash=0.0`、`ledger[3].pending_proceeds=1200.0`、`ledger[3].available_cash=0.0` 与 `ledger[3].buying_power=1200.0`
   - 同一 portfolio slice 现能显式证明：`legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity` 仍保持 execution parity，但 complementary cash-runtime case 会在相同 rotation 上冻结 run-end settled-cash vs pending-proceeds split
   - repo-local fixed shadow runner 这轮未再新增 helper，说明当前 structured ledger + evidence-check 合同已足以承载 portfolio-level same-day proceeds cash-runtime divergence
   - current fixed suite 因此已不再只把 same-day proceeds blind spot 冻结为“rotation parity”，也开始把该 slice 内部的 run-end cash-state split 收口成固定 intentional-divergence evidence

---
55. **fixed shadow settlement-lag ledger-runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 58 个扩到 59 个，新增：
     - `legacy_next_open_settlement_lag_two_day_carry_divergence`
   - settlement-lag two-day carry case 现会稳定冻结 `fills[1].metadata.pending_proceeds_after=120.0`，以及 `ledger[2].cash=0.0`、`ledger[2].pending_proceeds=120.0`、`ledger[2].available_cash=0.0`、`ledger[2].buying_power=120.0`、`ledger[3].pending_proceeds=120.0`、`ledger[4].cash=120.0` 与 `ledger[4].pending_proceeds=0.0`
   - 同一 round-trip slice 现能显式证明：即使 `summary / curve / orders / fills` 仍保持 parity，V2 也会在多个中间 ledger row 上持续表现为 pending-proceeds carry，并在更晚 settlement 日重新收敛回 settled-cash 口径
   - repo-local fixed shadow runner 这轮未新增 V1 bridge helper，只补了最小 `ShadowCase.sell_cash_settlement_lag` 透传，说明当前 structured ledger + evidence-check 合同已足以承载 carry + convergence 这条更一般的 ledger-runtime blind spot
   - current fixed suite 因此已不再只冻结 run-end cash split，也开始把 settlement-lag carry + later settlement convergence 收口成固定 intentional-divergence evidence

---
56. **fixed shadow portfolio settlement-lag runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 59 个扩到 60 个，新增：
     - `legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence`
   - multi-symbol same-day proceeds settlement-lag runtime case 现会稳定冻结 `fills[2].metadata.pending_proceeds_before=1000.0`、`fills[2].metadata.buying_power_before=1000.0`、`fills[3].metadata.pending_proceeds_after=1200.0`，以及 `ledger[3].cash=0.0`、`ledger[3].pending_proceeds=1200.0`、`ledger[4].pending_proceeds=1200.0`、`ledger[4].available_cash=0.0`、`ledger[4].buying_power=1200.0`、`ledger[5].cash=1200.0` 与 `ledger[5].pending_proceeds=0.0`
   - 同一 portfolio rotation slice 现能显式证明：即使 `summary / curve / orders / fills` 与 final end-state 也都重新对齐，V2 仍会在中间多个 ledger row 上表现为 settlement-lag carry，而 V1 仍保持 immediate settled cash
   - repo-local fixed shadow runner 这轮未新增 bridge helper，继续沿用 `ShadowCase.sell_cash_settlement_lag` 与 current structured ledger + evidence-check 合同，说明现有 shadow contract 已足以承载 portfolio-level intermediate divergence + final convergence
   - current fixed suite 因此已不再只冻结 run-end cash split 或 single-symbol carry，也开始把 portfolio same-day proceeds settlement-lag runtime divergence + final convergence 收口成固定 intentional-divergence evidence

---
57. **fixed shadow portfolio settlement-mix runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 60 个扩到 61 个，新增：
     - `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence`
   - multi-symbol same-day proceeds partial-reuse settlement-mix case 现会稳定冻结 `fills[2].metadata.pending_proceeds_before=1000.0`、`fills[2].metadata.buying_power_before=1000.0`、`fills[2].metadata.pending_proceeds_after=100.0`、`fills[3].metadata.pending_proceeds_before=100.0`、`fills[3].metadata.pending_proceeds_after=1090.0`，以及 `ledger[4].cash=100.0`、`ledger[4].pending_proceeds=990.0`、`ledger[4].available_cash=100.0`、`ledger[4].buying_power=1090.0`、`ledger[5].cash=1090.0` 与 `ledger[5].pending_proceeds=0.0`
   - 同一 portfolio rotation slice 现能显式证明：即使 `summary / curve / orders / fills` 与 final end-state 也都重新对齐，V2 仍会在 staggered settlement 的中间 row 上表现为 mixed `cash + pending_proceeds` split，而 V1 仍保持 immediate settled cash
   - repo-local fixed shadow runner 这轮未新增 bridge helper，继续沿用 `ShadowCase.sell_cash_settlement_lag` 与 current structured ledger + evidence-check 合同，说明现有 shadow contract 已足以承载 portfolio-level mixed settled-cash + pending-proceeds divergence
   - current fixed suite 因此已不再只冻结 pure pending carry，也开始把 portfolio partial-reuse settlement-mix divergence + final convergence 收口成固定 intentional-divergence evidence

---
58. **fixed shadow portfolio mixed-source reentry runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 61 个扩到 62 个，新增：
     - `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
   - multi-symbol same-day proceeds partial-reuse mixed-source reentry case 现会稳定冻结 `fills[2].metadata.pending_proceeds_after=100.0`、`fills[3].metadata.pending_proceeds_after=1090.0`、`fills[4].metadata.settled_cash_before=100.0`、`fills[4].metadata.available_cash_before=100.0`、`fills[4].metadata.pending_proceeds_before=990.0`、`fills[4].metadata.buying_power_before=1090.0`、`fills[4].metadata.settled_cash_after=0.0`、`fills[4].metadata.pending_proceeds_after=0.0`、`fills[5].metadata.pending_proceeds_after=1090.0`，以及 `ledger[7].cash=1090.0` 与 `ledger[7].pending_proceeds=0.0`
   - 同一 portfolio rotation slice 现能显式证明：即使 `summary / curve / orders / fills` 与 post-fill end-state 重新看起来也和 V1 对齐，V2 仍会在更晚的 re-entry 买单前暴露 mixed `settled_cash + pending_proceeds` funding path，而 V1 不会显式暴露这条路径
   - repo-local fixed shadow runner 这轮未新增 bridge helper，继续沿用 `ShadowCase.sell_cash_settlement_lag` 与 current structured fill/ledger + evidence-check 合同，说明现有 shadow contract 已足以承载 portfolio-level mixed-source funding-path divergence
   - current fixed suite 因此已不再只冻结 portfolio cash row split，也开始把 later buy consumes mixed funding source + final convergence 收口成固定 intentional-divergence evidence

---
59. **fixed shadow portfolio pending-bucket-order runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 62 个扩到 63 个，新增：
     - `legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence`
   - multi-symbol same-day proceeds pending-bucket-order case 现会稳定冻结 `fills[2].metadata.pending_proceeds_before=1000.0`、`fills[2].metadata.pending_proceeds_after=100.0`、`fills[3].metadata.pending_proceeds_before=100.0`、`fills[3].metadata.pending_proceeds_after=1090.0`、`fills[4].metadata.settled_cash_before=0.0`、`fills[4].metadata.pending_proceeds_before=1090.0`、`fills[4].metadata.buying_power_before=1090.0`、`fills[4].metadata.pending_proceeds_after=90.0`、`ledger[4].cash=0.0`、`ledger[4].pending_proceeds=90.0`、`fills[5].metadata.settled_cash_before=90.0`、`fills[5].metadata.pending_proceeds_before=0.0`、`fills[5].metadata.pending_proceeds_after=1000.0`，以及 `ledger[7].cash=1090.0` 与 `ledger[7].pending_proceeds=0.0`
   - 同一 portfolio partial-reuse rotation slice 现能显式证明：即使 later buy 前的 aggregate `buying_power` 与 total `pending_proceeds` 看起来没有问题，V2 仍必须先消费更早 release 的 pending bucket，否则后续 settlement-day `cash` timing 就会分叉
   - repo-local fixed shadow runner 这轮未新增 bridge helper，继续沿用 `ShadowCase.sell_cash_settlement_lag` 与 current structured fill/ledger + evidence-check 合同，说明现有 shadow contract 已足以把“bucket order 影响 later cash timing”也收口成固定 intentional-divergence evidence

---
60. **fixed shadow portfolio settled-cash-precedence runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 63 个扩到 64 个，新增：
     - `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
   - multi-symbol same-day proceeds partial-reuse settled-cash-precedence case 现会稳定冻结 `fills[2].metadata.pending_proceeds_after=100.0`、`fills[3].metadata.pending_proceeds_after=1090.0`、`fills[4].metadata.settled_cash_before=100.0`、`fills[4].metadata.available_cash_before=100.0`、`fills[4].metadata.pending_proceeds_before=990.0`、`fills[4].metadata.buying_power_before=1090.0`、`fills[4].metadata.settled_cash_after=0.0`、`fills[4].metadata.pending_proceeds_after=490.0`、`ledger[4].cash=0.0`、`ledger[4].pending_proceeds=490.0`、`fills[5].metadata.settled_cash_before=490.0`、`fills[5].metadata.pending_proceeds_before=0.0`、`fills[5].metadata.pending_proceeds_after=600.0`、`ledger[5].cash=490.0`、`ledger[5].pending_proceeds=600.0`，以及 `ledger[7].cash=1090.0` 与 `ledger[7].pending_proceeds=0.0`
   - 同一 portfolio partial-reuse rotation slice 现能显式证明：即使 later buy 前的 aggregate `buying_power` 与 final end-state 重新看起来都和 V1 对齐，V2 仍必须先消费 `settled_cash`、再保留较新的 `pending_proceeds`，否则后续 funding shape 与 settlement path 都会分叉
   - repo-local fixed shadow runner 这轮未新增 bridge helper，继续沿用 `ShadowCase.sell_cash_settlement_lag` 与 current structured fill/ledger + evidence-check 合同，说明现有 shadow contract 已足以把“partial mixed-source consumption precedence”也收口成固定 intentional-divergence evidence

---
61. **fixed shadow same-day multi-order funding-chain runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 64 个扩到 65 个，新增：
     - `legacy_next_open_multi_order_same_day_funding_chain_divergence`
   - same-day multi-order funding-chain case 现会稳定冻结 `fills[2].metadata.pending_proceeds_before=1000.0`、`fills[2].metadata.pending_proceeds_after=100.0`、`fills[3].metadata.pending_proceeds_before=100.0`、`fills[3].metadata.pending_proceeds_after=1090.0`、`fills[4].metadata.settled_cash_before=100.0`、`fills[4].metadata.pending_proceeds_before=990.0`、`fills[4].metadata.buying_power_before=1090.0`、`fills[4].metadata.settled_cash_after=0.0`、`fills[4].metadata.pending_proceeds_after=490.0`、`fills[5].metadata.settled_cash_before=0.0`、`fills[5].metadata.pending_proceeds_before=490.0`、`fills[5].metadata.buying_power_before=490.0`、`fills[5].metadata.pending_proceeds_after=90.0`、`ledger[4].cash=0.0`、`ledger[4].pending_proceeds=90.0`、`fills[6].metadata.settled_cash_before=90.0`、`fills[6].metadata.pending_proceeds_after=600.0`、`fills[7].metadata.pending_proceeds_before=600.0`、`fills[7].metadata.buying_power_before=690.0`、`fills[7].metadata.pending_proceeds_after=1000.0`，以及 `ledger[7].cash=1090.0` 与 `ledger[7].pending_proceeds=0.0`
   - 同一 fixed slice 现能显式证明：第一笔 later buy 已按 `settled_cash -> pending_proceeds` 改写 funding state 后，第二笔同日更晚 buy 也必须继承这个中间态；只看 aggregate `buying_power` 或最终 end-state 仍不足以判断 funding chain continuity 是否正确
   - repo-local fixed shadow runner 这轮未新增 bridge helper，继续沿用 `ShadowCase.sell_cash_settlement_lag` 与 current structured fill/ledger + evidence-check 合同，说明现有 shadow contract 已足以把“same-day chain continuity”也收口成固定 intentional-divergence evidence

---


## 7. 建议的后续顺序

1. 继续保持 `Phase 4` deferred，只有当 CLI shadow 明确暴露 forced-closeout / house-rule 差异时再重开更复杂状态空间
2. 当前 fixed shadow cases 已扩到 79 个，并已补 `reason/evidence` / coverage-suite manifest / suite-status reason summary / repo-local structured V1 bridge / minimal `events` diff / single-symbol run-end `pending_proceeds` carry cash-runtime divergence / multi-symbol same-day proceeds run-end cash split / legacy `trade_function(df)` adapter-generated multi-symbol same-day proceeds run-end cash split / single-symbol settlement-lag two-day carry + later settlement convergence / portfolio same-day proceeds settlement-lag runtime divergence + final convergence / portfolio partial-reuse settlement-mix divergence + final convergence / portfolio partial-reuse mixed-source reentry divergence + final convergence / portfolio partial-reuse settled-cash-precedence divergence + final convergence / same-day multi-order funding-chain divergence + final convergence / multi-symbol top_n same-day funding-chain divergence + final convergence / legacy `trade_function(df)` adapter-generated top_n same-day funding-chain divergence + final convergence / portfolio partial-reuse pending-bucket-order divergence + final convergence / legacy `trade_function(df)` adapter-generated same-day proceeds pending-bucket-order divergence + final convergence / legacy `trade_function(df)` adapter-generated same-day proceeds partial-reuse settled-cash-precedence divergence + final convergence / legacy `trade_function(df)` adapter-generated same-day proceeds settlement-lag runtime divergence + final convergence / legacy `trade_function(df)` adapter-generated same-day proceeds partial-reuse settlement-mix runtime divergence + final convergence / legacy `trade_function(df)` adapter-generated same-day proceeds partial-reuse mixed-source reentry divergence + final convergence / legacy `trade_function(df)` adapter-generated ask-spread cash-limit partial-fill hold divergence / legacy `trade_function(df)` adapter-generated buy open-only volume-cap partial-fill hold divergence / legacy `trade_function(df)` adapter-generated buy zero-volume hold divergence / legacy `trade_function(df)` adapter-generated sell bid-depth VWAP round-trip divergence / legacy `trade_function(df)` adapter-generated sell open-only volume-cap partial-exit divergence / legacy `trade_function(df)` adapter-generated sell zero-volume round-trip divergence / buy-sell open-only rejection-liquidity divergence / buy-sell depth-driven orderbook divergence / buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` order-type runtime divergence / 39 类 minimal parity blind-spot slice 合同；后续只在真实证据不足时再继续补新增 blind spot case，优先转向更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 contract gap，而不是重复已相对密集的 pure kind 与 higher-order multi-branch action 组合
3. 继续保持主项目接入 gate 关闭，不把 CLI shadow 滑向 `app/ / web/ / ai/` 主链接入
4. 如后续仍有解释盲区，再按 diff 继续补最小 replay / broker_report payload，而不是先扩通用报表
5. 最后再评估主项目 adapter gate 文档


---
62. **fixed shadow portfolio top_n funding-chain runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 65 个扩到 66 个，新增：
     - `legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence`
   - multi-symbol top_n same-day funding-chain case 现会稳定冻结 `fills[2].metadata.pending_proceeds_before=1000.0`、`fills[2].metadata.pending_proceeds_after=100.0`、`fills[3].metadata.pending_proceeds_after=1090.0`、`fills[4].metadata.settled_cash_before=100.0`、`fills[4].metadata.pending_proceeds_before=990.0`、`fills[4].metadata.pending_proceeds_after=590.0`、`fills[5].metadata.settled_cash_before=0.0`、`fills[5].metadata.pending_proceeds_before=590.0`、`fills[5].metadata.buying_power_before=590.0`、`fills[5].metadata.pending_proceeds_after=90.0`、`ledger[4].cash=0.0`、`ledger[4].pending_proceeds=90.0`，以及 `ledger[7].cash=1090.0` 与 `ledger[7].pending_proceeds=0.0`
   - 同一 policy-generated slice 现能显式证明：fixed-order same-day chain continuity 已成立，不代表真实 `TopNEqualWeightPortfolioPolicy` 生成路径也天然等价成立；第二笔 policy-generated later buy 仍必须继承前序 buy 已改写后的 funding state，否则 aggregate `buying_power` 看似合理时仍会丢失中间 funding-path evidence
   - repo-local fixed shadow runner 这轮未新增 bridge helper，继续沿用 `ShadowCase.sell_cash_settlement_lag` 与 current structured fill/ledger + intentional-divergence evidence contract，说明现有 shadow harness 已足以把这条 portfolio runtime blind spot 冻成稳定对照

63. **fixed shadow legacy trade_function adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 66 个扩到 67 个，新增：
     - `legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 8`
     - `fills[4].metadata.settled_cash_before = 100.0`
     - `fills[4].metadata.pending_proceeds_before = 990.0`
     - `fills[4].metadata.pending_proceeds_after = 590.0`
     - `fills[5].metadata.settled_cash_before = 0.0`
     - `fills[5].metadata.pending_proceeds_before = 590.0`
     - `fills[5].metadata.buying_power_before = 590.0`
     - `fills[5].metadata.pending_proceeds_after = 90.0`
     - `ledger[4].cash = 0.0`
     - `ledger[4].pending_proceeds = 90.0`
     - `ledger[7].cash = 1090.0`
     - `ledger[7].pending_proceeds = 0.0`
   - repo-local V1 broker bridge 这轮补了最小 adapter-aware overlay helper：broker 侧不再依赖 raw frame 预写 `direction/score`，而是回投 adapter-generated effective signals 进 broker price frames，因此同一 funding-chain blind spot 现也能在真实 legacy `trade_function(df)` 输入路径下稳定暴露
   - 这轮同时说明：只冻结 annotated frame signal rows 还不够；如果 replace-gate 不把 legacy `trade_function(df)` -> `LegacySignalAdapter` 这条共享输入链也冻结下来，就会把“adapter 输入路径正确”误当成已经覆盖


64. **fixed shadow legacy trade_function pending-bucket-order adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 67 个扩到 68 个，新增：
     - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 6`
     - `fills[2].metadata.pending_proceeds_before = 1000.0`
     - `fills[2].metadata.pending_proceeds_after = 100.0`
     - `fills[3].metadata.pending_proceeds_before = 100.0`
     - `fills[3].metadata.pending_proceeds_after = 1090.0`
     - `fills[4].metadata.settled_cash_before = 0.0`
     - `fills[4].metadata.pending_proceeds_before = 1090.0`
     - `fills[4].metadata.buying_power_before = 1090.0`
     - `fills[4].metadata.pending_proceeds_after = 90.0`
     - `ledger[4].cash = 0.0`
     - `ledger[4].pending_proceeds = 90.0`
     - `fills[5].metadata.settled_cash_before = 90.0`
     - `fills[5].metadata.pending_proceeds_before = 0.0`
     - `fills[5].metadata.pending_proceeds_after = 1000.0`
     - `ledger[7].cash = 1090.0`
     - `ledger[7].pending_proceeds = 0.0`
   - repo-local fixed shadow harness 这轮把 legacy trade_function input clone path 收口成 `_shadow_legacy_trade_function_from_hints` / `_build_legacy_trade_function_shadow_frame` / `_clone_shadow_case_with_legacy_trade_function_input` 三个共享 helper，因此 top_n funding-chain 与 pending-bucket-order 两条 legacy adapter-generated blind spot 现都走同一条 adapter 输入构造路径
   - 这轮进一步说明：只冻结 legacy adapter 输入下的一条 same-day funding-chain blind spot 仍然不够；如果 replace-gate 不把更一般的 stacked pending-bucket release-order blind spot 也冻结下来，就会把“adapter 输入路径对复杂 cash-runtime 也正确”误当成已经覆盖


65. **fixed shadow legacy trade_function settled-cash-precedence adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 68 个扩到 69 个，新增：
     - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 6`
     - `fills[2].metadata.pending_proceeds_after = 100.0`
     - `fills[3].metadata.pending_proceeds_after = 1090.0`
     - `fills[4].metadata.settled_cash_before = 100.0`
     - `fills[4].metadata.available_cash_before = 100.0`
     - `fills[4].metadata.pending_proceeds_before = 990.0`
     - `fills[4].metadata.buying_power_before = 1090.0`
     - `fills[4].metadata.settled_cash_after = 0.0`
     - `fills[4].metadata.pending_proceeds_after = 490.0`
     - `ledger[4].cash = 0.0`
     - `ledger[4].pending_proceeds = 490.0`
     - `fills[5].metadata.settled_cash_before = 490.0`
     - `fills[5].metadata.pending_proceeds_before = 0.0`
     - `fills[5].metadata.pending_proceeds_after = 600.0`
     - `ledger[5].cash = 490.0`
     - `ledger[5].pending_proceeds = 600.0`
     - `ledger[7].cash = 1090.0`
     - `ledger[7].pending_proceeds = 0.0`
   - repo-local fixed shadow harness 这轮未再新增 broker overlay helper，继续复用 `_clone_shadow_case_with_legacy_trade_function_input(...)` 与当前 structured fill/ledger + intentional-divergence evidence contract，因此 legacy adapter-generated pending-bucket-order 与 legacy adapter-generated settled-cash-precedence 两条 blind spot 现已共用同一条 adapter 输入构造路径
   - 这轮进一步说明：只冻结 legacy adapter 输入下 stacked pending buckets 的 release-order 仍然不够；如果 replace-gate 不把 partial mixed-source consumption 下的 `settled_cash -> pending_proceeds` source precedence 也冻结下来，就会把“adapter 输入路径对更一般 mixed-source funding state 也正确”误当成已经覆盖

66. **fixed shadow legacy trade_function settlement-lag-runtime adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 69 个扩到 70 个，新增：
     - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 4`
     - `fills[2].metadata.pending_proceeds_before = 1000.0`
     - `fills[2].metadata.buying_power_before = 1000.0`
     - `fills[3].metadata.pending_proceeds_after = 1200.0`
     - `ledger[3].cash = 0.0`
     - `ledger[3].pending_proceeds = 1200.0`
     - `ledger[4].cash = 0.0`
     - `ledger[4].pending_proceeds = 1200.0`
     - `ledger[4].available_cash = 0.0`
     - `ledger[4].buying_power = 1200.0`
     - `ledger[5].cash = 1200.0`
     - `ledger[5].pending_proceeds = 0.0`
   - repo-local fixed shadow harness 这轮未再新增 broker overlay helper，继续复用 `_clone_shadow_case_with_legacy_trade_function_input(...)` 与当前 structured fill/ledger + intentional-divergence evidence contract，因此 legacy adapter-generated top_n funding-chain / pending-bucket-order / settled-cash-precedence / settlement-lag-runtime 四条 blind spot 现已共用同一条 adapter 输入构造路径
   - 这轮进一步说明：只冻结 legacy adapter 输入下 later buy 如何消费资金仍然不够；如果 replace-gate 不把 final sell proceeds 的 intermediate `pending_proceeds carry -> buying_power carry -> later settlement convergence` 也冻结下来，就会把“adapter 输入路径对更一般 portfolio cash-runtime 也正确”误当成已经覆盖


67. **fixed shadow legacy trade_function settlement-mix-runtime adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 70 个扩到 71 个，新增：
     - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 4`
     - `fills[2].metadata.pending_proceeds_before = 1000.0`
     - `fills[2].metadata.buying_power_before = 1000.0`
     - `fills[2].metadata.pending_proceeds_after = 100.0`
     - `fills[3].metadata.pending_proceeds_before = 100.0`
     - `fills[3].metadata.pending_proceeds_after = 1090.0`
     - `ledger[4].cash = 100.0`
     - `ledger[4].pending_proceeds = 990.0`
     - `ledger[4].available_cash = 100.0`
     - `ledger[4].buying_power = 1090.0`
     - `ledger[5].cash = 1090.0`
     - `ledger[5].pending_proceeds = 0.0`
   - repo-local fixed shadow harness 这轮未再新增 broker overlay helper，继续复用 `_clone_shadow_case_with_legacy_trade_function_input(...)` 与当前 structured fill/ledger + intentional-divergence evidence contract，因此 legacy adapter-generated top_n funding-chain / pending-bucket-order / settled-cash-precedence / settlement-lag-runtime / settlement-mix-runtime 五条 blind spot 现已共用同一条 adapter 输入构造路径
   - 这轮进一步说明：只冻结 legacy adapter 输入下 final sell proceeds 的 carry / convergence 仍然不够；如果 replace-gate 不把 partial-reuse 之后的 intermediate mixed `cash + pending_proceeds` row 也冻结下来，就会把“adapter 输入路径对更一般 settlement-mix runtime 也正确”误当成已经覆盖


68. **fixed shadow legacy trade_function mixed-source-reentry adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 71 个扩到 72 个，新增：
     - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 6`
     - `fills[2].metadata.pending_proceeds_after = 100.0`
     - `fills[3].metadata.pending_proceeds_after = 1090.0`
     - `fills[4].metadata.settled_cash_before = 100.0`
     - `fills[4].metadata.available_cash_before = 100.0`
     - `fills[4].metadata.pending_proceeds_before = 990.0`
     - `fills[4].metadata.buying_power_before = 1090.0`
     - `fills[4].metadata.settled_cash_after = 0.0`
     - `fills[4].metadata.pending_proceeds_after = 0.0`
     - `fills[5].metadata.pending_proceeds_after = 1090.0`
     - `ledger[7].cash = 1090.0`
     - `ledger[7].pending_proceeds = 0.0`
   - repo-local fixed shadow harness 这轮未再新增 broker overlay helper，继续复用 `_case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence()`、`_clone_shadow_case_with_legacy_trade_function_input(...)` 与当前 structured fill/ledger + intentional-divergence evidence contract，因此 legacy adapter-generated top_n funding-chain / pending-bucket-order / settled-cash-precedence / settlement-lag-runtime / settlement-mix-runtime / mixed-source-reentry 六条 blind spot 现已共用同一条 adapter 输入构造路径
   - 这轮进一步说明：只冻结 legacy adapter 输入下的 intermediate mixed `cash + pending_proceeds` row 仍然不够；如果 replace-gate 不把更晚 CCC buy 如何真实消费 `settled_cash + pending_proceeds` 也冻结下来，就会把“adapter 输入路径对更一般 fill-time funding path 也正确”误当成已经覆盖


69. **fixed shadow legacy trade_function ask-spread cash-limit adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 72 个扩到 73 个，新增：
     - `legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 1`
     - `v1_result.fills[0] = buy 5 @ 1.0`
     - `v1_result.summary.end_equity = 6.0`
     - `v2_result.fills[0].quantity = 4.0`
     - `v2_result.fills[0].price = 1.1`
     - `v2_result.fills[0].metadata.reference_price_source = ask_price_1`
     - `v2_result.fills[0].metadata.liquidity_pool = ask_depth`
     - `v2_result.fills[0].metadata.available_cash_before = 5.0`
     - `v2_result.fills[0].metadata.settled_cash_before = 5.0`
     - `v2_result.fills[0].metadata.pending_proceeds_before = 0.0`
     - `v2_result.fills[0].metadata.buying_power_before = 5.0`
     - `v2_result.fills[0].metadata.unfilled_quantity = 1.0`
     - `v2_result.rejections[0].reason_code = partial_fill_cash_limit`
     - `v2_result.rejections[0].metadata.filled_quantity = 4.0`
     - `v2_result.rejections[0].metadata.unfilled_quantity = 1.0`
   - repo-local fixed shadow harness 这轮继续复用 `_case_legacy_next_open_ask_spread_cash_limit_hold_divergence()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，而后续 sell bid-depth follow-up 又把这条 bridge 边界正式细化为：single-symbol legacy trade_function 走“effective signal rebuild + old single-stock bridge”，multi-symbol legacy trade_function 才继续走 broker bridge
   - 这轮进一步说明：只冻结 legacy adapter 输入下的 funding-path / settlement-path blind spot 仍然不够；如果 replace-gate 不把 single-symbol execution-runtime ask-side reference-price drift、cash-limit partial fill 与 structured rejection 也冻结下来，就会把“adapter 输入路径对 execution surface 也正确”误当成已经覆盖

70. **fixed shadow legacy trade_function sell bid-depth adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 73 个扩到 74 个，新增：
     - `legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 2`
     - `v1_result.fills[0] = buy 10 @ 1.0`
     - `v1_result.fills[1] = sell 10 @ 1.5`
     - `v1_result.summary.end_equity = 15.0`
     - `v2_result.fills[1].price = 1.88`
     - `v2_result.fills[1].metadata.reference_price_source = bid_price_1`
     - `v2_result.fills[1].metadata.liquidity_pool = bid_depth`
     - `v2_result.fills[1].metadata.depth_level_count_consumed >= 2`
     - `v2_result.summary.end_equity = 18.8`
   - repo-local fixed shadow harness 这轮继续复用 `_case_legacy_next_open_sell_bid_depth_round_trip_divergence()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，但同时正式收口了 single-symbol legacy trade_function 的 bridge 语义边界：只重建 effective signal，不把旧单标的 `signal_close` 卖出语义整体替换成 broker `next_open` 语义
   - 这轮进一步说明：只冻结 legacy adapter 输入下的 buy-side execution blind spot 仍然不够；如果 replace-gate 不把 sell-side bid reference、bid-depth walking 与 VWAP exit 也冻结下来，就会把“adapter 输入路径对更一般 execution surface 也正确”误当成已经覆盖

71. **fixed shadow legacy trade_function sell volume-cap adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 74 个扩到 75 个，新增：
     - `legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 2`
     - `v1_result.fills[0] = buy 10 @ 1.0`
     - `v1_result.fills[1] = sell 10 @ 1.5`
     - `v1_result.summary.end_equity = 15.0`
     - `v2_result.fills[1] = sell 5 @ 2.0`
     - `v2_result.fills[1].metadata.reference_price_source = open`
     - `v2_result.fills[1].metadata.liquidity_pool = volume`
     - `v2_result.fills[1].metadata.bar_liquidity_before = 5.0`
     - `v2_result.rejections[0].reason_code = partial_fill_volume_cap`
     - `v2_result.rejections[0].metadata.filled_quantity = 5.0`
     - `v2_result.rejections[0].metadata.unfilled_quantity = 5.0`
     - `v2_result.summary.end_equity = 20.0`
   - repo-local fixed shadow harness 这轮继续复用 `_case_legacy_next_open_sell_volume_cap_round_trip_divergence()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，且不再需要新增 bridge helper，说明 single-symbol legacy trade_function 的 V1 路由边界在上一轮 sell bid-depth follow-up 收口后已经足以承载相邻 sell-side liquidity-cap blind spot
   - 这轮进一步说明：只冻结 legacy adapter 输入下的 sell-side bid-depth VWAP blind spot 仍然不够；如果 replace-gate 不把 sell-side open reference、volume-cap partial exit 与 `partial_fill_volume_cap` structured rejection 也冻结下来，就会把“adapter 输入路径对 sell-side execution-runtime surface 也正确”误当成已经覆盖

72. **fixed shadow legacy trade_function sell zero-volume adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 75 个扩到 76 个，新增：
     - `legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 2`
     - `v1_result.fills[0] = buy 10 @ 1.0`
     - `v1_result.fills[1] = sell 10 @ 1.5`
     - `v1_result.summary.end_equity = 15.0`
     - `v2_result.fills = [buy 10 @ 1.0]`
     - `v2_result.rejections[0].reason_code = no_volume`
     - `v2_result.rejections[0].metadata.reference_price_source = open`
     - `v2_result.rejections[0].metadata.next_bar_trade_date = 2024-01-05`
     - `v2_result.rejections[0].metadata.blocking_reason_code = no_volume`
     - `v2_result.rejections[0].metadata.lineage_remaining_quantity_before = 10.0`
     - `v2_result.summary.end_equity = 20.0`
   - repo-local fixed shadow harness 这轮继续复用 `_case_legacy_next_open_sell_zero_volume_round_trip_divergence()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，且不再需要新增 bridge helper，说明 single-symbol legacy trade_function 的 V1 路由边界在前两轮 sell-side follow-up 收口后已经足以承载相邻 sell-side hard-rejection blind spot
   - 这轮进一步说明：只冻结 legacy adapter 输入下的 sell-side open-only volume-cap partial-exit blind spot 仍然不够；如果 replace-gate 不把 sell-side zero-volume no-fill rejection、buy-leg retention 与 `no_volume` structured evidence 也冻结下来，就会把“adapter 输入路径对 sell-side hard-rejection surface 也正确”误当成已经覆盖

73. **fixed shadow legacy trade_function buy volume-cap adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 76 个扩到 77 个，新增：
     - `legacy_next_open_trade_function_volume_cap_hold_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 1`
     - `v1_result.fills[0] = buy 10 @ 1.0`
     - `v1_result.summary.end_equity = 20.0`
     - `v2_result.fills[0] = buy 5 @ 1.0`
     - `v2_result.fills[0].metadata.reference_price_source = open`
     - `v2_result.fills[0].metadata.liquidity_pool = volume`
     - `v2_result.fills[0].metadata.bar_liquidity_before = 5.0`
     - `v2_result.rejections[0].reason_code = partial_fill_volume_cap`
     - `v2_result.rejections[0].metadata.filled_quantity = 5.0`
     - `v2_result.rejections[0].metadata.unfilled_quantity = 5.0`
     - `v2_result.summary.end_equity = 15.0`
   - repo-local fixed shadow harness 这轮继续复用 `_case_legacy_next_open_volume_cap_hold_divergence()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，且不再需要新增 bridge helper，说明 single-symbol legacy trade_function 的 V1 路由边界在 ask-spread / sell-side execution follow-up 收口后已经足以承载相邻 buy-side liquidity-cap blind spot
   - 这轮进一步说明：只冻结 legacy adapter 输入下的 buy-side ask-spread cash-limit blind spot 仍然不够；如果 replace-gate 不把 buy-side open reference、volume-cap partial fill 与 `partial_fill_volume_cap` structured rejection 也冻结下来，就会把“adapter 输入路径对 buy-side open-only execution surface 也正确”误当成已经覆盖

74. **fixed shadow legacy trade_function buy zero-volume adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 77 个扩到 78 个，新增：
     - `legacy_next_open_trade_function_zero_volume_hold_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 1`
     - `v1_result.fills[0] = buy 1 @ 1.0`
     - `v1_result.summary.end_equity = 1.0`
     - `v2_result.fills = []`
     - `v2_result.rejections[0].reason_code = no_volume`
     - `v2_result.rejections[0].metadata.reference_price_source = open`
     - `v2_result.rejections[0].metadata.next_bar_trade_date = 2024-01-03`
     - `v2_result.rejections[0].metadata.blocking_reason_code = no_volume`
     - `v2_result.rejections[0].metadata.lineage_remaining_quantity_before = 1.0`
     - `v2_result.summary.end_equity = 1.0`
   - repo-local fixed shadow harness 这轮继续复用 `_case_legacy_next_open_zero_volume_hold_divergence()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，且不再需要新增 bridge helper，说明 single-symbol legacy trade_function 的 V1 路由边界在 buy-side volume-cap follow-up 收口后已经足以承载相邻 buy-side hard-rejection blind spot
   - 这轮进一步说明：只冻结 legacy adapter 输入下的 buy-side open-only volume-cap partial-fill blind spot 仍然不够；如果 replace-gate 不把 buy-side zero-volume no-fill rejection、`no_volume` structured evidence 与 `reference_price_source = open` / `next_bar_trade_date = 2024-01-03` 也冻结下来，就会把“adapter 输入路径对 buy-side hard-rejection surface 也正确”误当成已经覆盖

75. **fixed shadow legacy trade_function run-end carry adapter-input follow-up（本轮完成）**
   - fixed shadow cases 现已从 78 个扩到 79 个，新增：
     - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence`
   - 新 case 现会稳定冻结：
     - `input_summary.signal_input_mode = legacy_trade_function`
     - `input_summary.raw_signal_count = 0`
     - `input_summary.signal_count = 4`
     - `v1_result.fills = [AAA buy 10 @ 100.0, AAA sell 10 @ 100.0, BBB buy 10 @ 100.0, BBB sell 10 @ 120.0]`
     - `v2_result.fills = [AAA buy 10 @ 100.0, AAA sell 10 @ 100.0, BBB buy 10 @ 100.0, BBB sell 10 @ 120.0]`
     - `v2_result.fills[2].metadata.pending_proceeds_before = 1000.0`
     - `v2_result.fills[2].metadata.buying_power_before = 1000.0`
     - `v2_result.fills[3].metadata.pending_proceeds_after = 1200.0`
     - `v1_result.summary.end_equity = 1200.0`
     - `v2_result.summary.end_equity = 1200.0`
     - `v1_result.ledger[-1].cash = 1200.0`
     - `v2_result.ledger[-1].cash = 0.0`
     - `v2_result.ledger[-1].pending_proceeds = 1200.0`
     - `v2_result.ledger[-1].available_cash = 0.0`
     - `v2_result.ledger[-1].buying_power = 1200.0`
   - repo-local fixed shadow harness 这轮继续复用 `_case_legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，且不再需要新增 broker overlay helper，说明 multi-symbol legacy trade_function 的 broker bridge 边界在 top_n funding-chain / pending-bucket-order / settled-cash-precedence / settlement-lag-runtime / settlement-mix-runtime / mixed-source-reentry follow-up 收口后已经足以承载相邻 run-end cash split blind spot
   - 这轮进一步说明：只冻结 legacy adapter 输入下中间 ledger carry / convergence 或 single-symbol execution blind spot 仍然不够；如果 replace-gate 不把 multi-symbol final run-end `cash = 0.0 + pending_proceeds = 1200.0 + buying_power = 1200.0` 这条更一般 portfolio cash-runtime split 也冻结下来，就会把“adapter 输入路径对更一般 final cash-state contract 也正确”误当成已经覆盖


76. **fixed shadow legacy trade_function pure orderbook price-path follow-up（本轮完成）**
   - fixed shadow cases 现已从 79 个扩到 81 个，新增：
     - `legacy_next_open_trade_function_depth_vwap_hold_divergence`
     - `legacy_next_open_trade_function_bid_ask_round_trip_divergence`
   - 新 case 现会稳定冻结：
     - depth-VWAP hold: `input_summary.signal_input_mode = legacy_trade_function`
     - depth-VWAP hold: `input_summary.raw_signal_count = 0`
     - depth-VWAP hold: `input_summary.signal_count = 1`
     - depth-VWAP hold: `v1_result.fills[0] = buy 6.4 @ 1.0`
     - depth-VWAP hold: `v2_result.fills[0] = buy 6.0 @ 1.0666666666666667`
     - depth-VWAP hold: `v2_result.fills[0].metadata.reference_price_source = ask_price_1`
     - depth-VWAP hold: `v2_result.fills[0].metadata.liquidity_pool = ask_depth`
     - depth-VWAP hold: `v2_result.fills[0].metadata.depth_level_count_consumed = 2`
     - depth-VWAP hold: `v2_result.summary.end_equity = 7.2`
     - bid/ask round-trip: `input_summary.signal_input_mode = legacy_trade_function`
     - bid/ask round-trip: `input_summary.raw_signal_count = 0`
     - bid/ask round-trip: `input_summary.signal_count = 2`
     - bid/ask round-trip: `v1_result.fills = [buy 5.25 @ 1.0, sell 5.25 @ 1.2]`
     - bid/ask round-trip: `v2_result.fills = [buy 5.0 @ 1.05, sell 5.0 @ 1.15]`
     - bid/ask round-trip: `v2_result.fills[0].metadata.reference_price_source = ask_price_1`
     - bid/ask round-trip: `v2_result.fills[1].metadata.reference_price_source = bid_price_1`
     - bid/ask round-trip: `v2_result.fills[0].metadata.liquidity_pool = ask_depth`
     - bid/ask round-trip: `v2_result.fills[1].metadata.liquidity_pool = bid_depth`
     - bid/ask round-trip: `v2_result.summary.end_equity = 5.75`
   - repo-local fixed shadow harness 这轮继续复用 `_case_legacy_next_open_depth_vwap_hold_divergence()`、`_case_legacy_next_open_bid_ask_round_trip_divergence()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，且不再需要新增 bridge helper，说明 single-symbol legacy trade_function 的 V1 路由边界在 ask-spread / sell-side / buy-side liquidity follow-up 收口后已经足以承载剩余 pure orderbook price-path blind spot
   - 这轮进一步说明：只冻结 legacy adapter 输入下 ask-spread / volume-cap / zero-volume / sell bid-depth blind spot 仍然不够；如果 replace-gate 不把 buy-side pure ask-depth walking 与 symmetric `ask_price_1 -> bid_price_1` reference-price split 也冻结下来，就会把“adapter 输入路径对 pure orderbook execution surface 也正确”误当成已经覆盖



77. **fixed shadow legacy trade_function parity surface follow-up（本轮完成）**
   - fixed shadow cases 现已从 81 个扩到 84 个，新增：
     - `legacy_next_open_trade_function_hold_parity`
     - `legacy_next_open_trade_function_neutral_orderbook_round_trip_parity`
     - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity`
   - 新 case 现会稳定冻结：
     - hold parity: `input_summary.signal_input_mode = legacy_trade_function`
     - hold parity: `input_summary.raw_signal_count = 0`
     - hold parity: `input_summary.signal_count = 1`
     - hold parity: `v1_result.summary.end_equity = 1.3`
     - hold parity: `v2_result.summary.end_equity = 1.3`
     - neutral bid/ask round-trip parity: `input_summary.signal_input_mode = legacy_trade_function`
     - neutral bid/ask round-trip parity: `input_summary.raw_signal_count = 0`
     - neutral bid/ask round-trip parity: `input_summary.signal_count = 2`
     - neutral bid/ask round-trip parity: `v2_result.fills[0].metadata.reference_price_source = ask_price_1`
     - neutral bid/ask round-trip parity: `v2_result.fills[1].metadata.reference_price_source = bid_price_1`
     - neutral bid/ask round-trip parity: `v1_result.summary.end_equity = 6.0`
     - neutral bid/ask round-trip parity: `v2_result.summary.end_equity = 6.0`
     - multi-symbol same-day proceeds parity: `input_summary.signal_input_mode = legacy_trade_function`
     - multi-symbol same-day proceeds parity: `input_summary.raw_signal_count = 0`
     - multi-symbol same-day proceeds parity: `input_summary.signal_count = 4`
     - multi-symbol same-day proceeds parity: `v2_result.fills[2].metadata.pending_proceeds_before = 1000.0`
     - multi-symbol same-day proceeds parity: `v2_result.fills[2].metadata.buying_power_before = 1000.0`
     - multi-symbol same-day proceeds parity: `v1_result.summary.end_equity = 1200.0`
     - multi-symbol same-day proceeds parity: `v2_result.summary.end_equity = 1200.0`
   - repo-local fixed shadow harness 这轮继续复用 `_case_legacy_next_open_hold()`、`_case_legacy_next_open_neutral_orderbook_round_trip_parity()`、`_case_legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，并把 helper 最小放宽到也可承接 `expectation is None` 的 parity base case，说明 shared legacy adapter clone path 已不再只适合 blind-spot divergence，也能承接 benign parity surface
   - 这轮进一步说明：只冻结 legacy adapter 输入下 ask-spread / volume-cap / zero-volume / sell bid-depth / pure orderbook blind spot 仍然不够；如果 replace-gate 不把 single-symbol hold、neutral bid/ask round-trip 与 multi-symbol same-day proceeds round-trip 这组 benign surface 也冻结下来，就会把“adapter 输入路径本身不会制造伪 diff”误当成已经覆盖



78. **fixed shadow legacy trade_function open-only parity closure follow-up（本轮完成）**
   - fixed shadow cases 现已从 84 个扩到 86 个，新增：
     - `legacy_next_open_trade_function_round_trip_parity`
     - `legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity`
   - 新 case 现会稳定冻结：
     - round-trip parity: `input_summary.signal_input_mode = legacy_trade_function`
     - round-trip parity: `input_summary.raw_signal_count = 0`
     - round-trip parity: `input_summary.signal_count = 2`
     - round-trip parity: `v1_result.summary.end_equity = 1.2`
     - round-trip parity: `v2_result.summary.end_equity = 1.2`
     - rank-competition parity: `input_summary.signal_input_mode = legacy_trade_function`
     - rank-competition parity: `input_summary.raw_signal_count = 0`
     - rank-competition parity: `input_summary.signal_count = 3`
     - rank-competition parity: `v1_result.fills = [AAA buy, AAA sell]`
     - rank-competition parity: `v2_result.fills = [AAA buy, AAA sell]`
     - rank-competition parity: `v1_result.summary.end_equity = 1200.0`
     - rank-competition parity: `v2_result.summary.end_equity = 1200.0`
   - repo-local fixed shadow harness 这轮继续复用 `_case_legacy_next_open_round_trip()`、`_case_legacy_next_open_multi_symbol_rank_competition_round_trip_parity()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，说明 shared legacy adapter clone path 现已把 remaining non-fixed open-only parity base case 一起收口到 fixed evidence
   - 这轮进一步说明：只冻结 hold / neutral bid-ask / same-day proceeds 这组 adapter-generated benign surface 仍然不够；如果 replace-gate 不把 single-symbol open-only round-trip 与 multi-symbol rank-competition round-trip 也冻结下来，就会把“remaining non-fixed open-only parity base case 都稳定”误当成已经覆盖



79. **fixed shadow legacy trade_function order-intent runtime bridge follow-up（本轮完成）**
   - fixed shadow cases 现已从 86 个扩到 88 个，新增：
     - `legacy_next_open_trade_function_fok_insufficient_depth_divergence`
     - `legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence`
   - signal-driven shared path 这轮已补最小 order intent bridge：
     - `SignalIntent.metadata["requested_order_type"]`
     - `SignalIntent.metadata["requested_time_in_force"]`
     - `SignalIntent.metadata["requested_limit_price"]`
   - 新 case 现会稳定冻结：
     - trade-function FOK: `input_summary.signal_input_mode = legacy_trade_function`
     - trade-function FOK: `input_summary.raw_signal_count = 0`
     - trade-function FOK: `input_summary.signal_count = 1`
     - trade-function FOK: `input_summary.requested_order_type_counts = {"market": 1}`
     - trade-function FOK: `input_summary.requested_time_in_force_counts = {"fok": 1}`
     - trade-function FOK: `v2_result.rejections[0].reason_code = fok_expired`
     - trade-function GTC: `input_summary.signal_input_mode = legacy_trade_function`
     - trade-function GTC: `input_summary.raw_signal_count = 0`
     - trade-function GTC: `input_summary.signal_count = 1`
     - trade-function GTC: `input_summary.requested_order_type_counts = {"limit": 1}`
     - trade-function GTC: `input_summary.requested_time_in_force_counts = {"gtc": 1}`
     - trade-function GTC: `input_summary.requested_limit_price_count = 1`
   - trade-function GTC: `v2_result.fills[0].trade_date = 2024-01-04`
   - trade-function GTC: `v2_result.fills[0].metadata.is_resting_order = True`
   - repo-local fixed shadow harness 这轮进一步说明：如果 shared adapter path 只能重建 `direction/score`，那 FOK / resting GTC 这类 runtime branch 仍只能退回 `fixed_orders`；只有把最小 order-intent bridge 接通，replace-gate 才开始具备“adapter-generated 输入是否也能稳定携带 `order_type / time_in_force / limit_price`”这层证据



80. **fixed shadow legacy trade_function limit marketability runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 88 个扩到 90 个，新增：
     - `legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence`
     - `legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence`
   - 新 case 现会稳定冻结：
     - trade-function IOC buy: `input_summary.signal_input_mode = legacy_trade_function`
     - trade-function IOC buy: `input_summary.raw_signal_count = 0`
     - trade-function IOC buy: `input_summary.signal_count = 1`
     - trade-function IOC buy: `input_summary.requested_order_type_counts = {"limit": 1}`
     - trade-function IOC buy: `input_summary.requested_time_in_force_counts = {"ioc": 1}`
     - trade-function IOC buy: `input_summary.requested_limit_price_count = 1`
     - trade-function IOC buy: `v2_result.rejections[0].reason_code = ioc_expired`
     - trade-function DAY sell: `input_summary.signal_input_mode = legacy_trade_function`
     - trade-function DAY sell: `input_summary.raw_signal_count = 0`
     - trade-function DAY sell: `input_summary.signal_count = 2`
     - trade-function DAY sell: `input_summary.requested_order_type_counts = {"limit": 1, "market": 1}`
     - trade-function DAY sell: `input_summary.requested_time_in_force_counts = {"day": 2}`
     - trade-function DAY sell: `input_summary.requested_limit_price_count = 1`
     - trade-function DAY sell: `v2_result.rejections[0].reason_code = limit_not_reached`
   - repo-local fixed shadow harness 这轮进一步说明：只冻结 adapter-generated FOK / resting GTC 仍然不够；如果 replace-gate 不把 buy-side ask-side immediate expiry 与 sell-side bid-side single-bar expiry 也冻结下来，就会把“shared adapter path 已具备代表性 limit marketability runtime evidence”误当成已经覆盖


### 2026-04-15 - legacy trade_function exact-order V1 bridge note

- repo-local shadow V1 bridge 现新增一条最小 signal-hint -> fixed-order materialization 路径，用于 legacy trade_function exact-order runtime case。
- 这不是把 V1 broker path 改成新的 portfolio 语义，而是继续把 V1 对照固定在 repo-local exact-order baseline 上。
- 目前这条桥已用于：
  - `legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity`
  - `legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence`
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence`
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence`
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence`
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence`
- 因此 V1/V2 的对照边界现更清楚：
  - V2 侧验证 real legacy adapter-generated exact-order runtime bridge；
  - V1 侧继续提供稳定 fixed-order baseline，而不把 legacy broker equal-weight sizing 噪声重新引入 multi-order runtime diff。
- 这轮进一步把 V1 bridge 的角色固定清楚：
  - exact-order funding-source blind spot 仍由 V2 侧 real legacy adapter path 暴露
  - V1 侧只根据 signal hints materialize fixed orders，不重新引入 `top_n` sizing
  - 因此 pending-bucket release order 与 settled-cash precedence 这两类 blind spot 现在也可以在“不依赖 `top_n` policy”的 exact-order 对照边界上稳定比较
- 同样的边界现也继续延伸到了 settlement runtime：
  - exact-order settlement-mix 与 settlement-lag-runtime blind spot 仍由 V2 侧 real legacy adapter path 投影到 ledger row
  - V1 侧仍只提供 fixed-order baseline，不重新引入 policy-generated 资金路径噪声
- 同样的边界现在也继续延伸到了 mixed-source reentry：
  - exact-order partial-reuse mixed-source reentry blind spot 仍由 V2 侧 real legacy adapter path 暴露 later CCC buy 对 `settled_cash + pending_proceeds` 的联合消费
  - V1 侧仍只根据 signal hints materialize fixed orders，因此不会把 `top_n` sizing 或 policy-generated 资金路径噪声重新带回 exact-order 对照
- 同样的边界现在也继续延伸到了 terminal run-end carry：
  - exact-order same-day proceeds run-end carry blind spot 仍由 V2 侧 real legacy adapter path 暴露 final BBB sell 之后的 `cash = 0 + pending_proceeds > 0 + buying_power > 0`
  - V1 侧仍只根据 signal hints materialize fixed orders，因此 terminal row 不会重新掺入 `top_n` sizing 或 policy-generated 资金路径噪声
- 同样的边界现在也继续延伸到了 exact-order benign parity surface：
  - exact-order same-day proceeds round-trip parity 仍由 V2 侧 real legacy adapter path 验证 `requested_quantity / requested_order_sequence` 注入后的 same-day proceeds reuse base case 不会漂移
  - V1 侧仍只根据 signal hints materialize fixed orders，因此 benign exact-order slice 也不会重新掺入 `top_n` sizing 或 policy-generated funding noise
- 同样的边界现在也继续延伸到了 exact-order rank-competition candidate filtering：
  - exact-order rank-competition round-trip parity 仍由 V2 侧 real legacy adapter path 验证 raw frame 即使保留 loser candidate rows，也只会 materialize winner AAA order stream
  - V1 侧仍只根据 signal hints materialize fixed orders，而不会把 BBB 之类未选中 candidate 重新带回 runtime，因此 benign candidate-filter slice 也不会重新掺入 raw-frame signal leakage noise


81. **fixed shadow legacy trade_function exact-order parity surface follow-up（本轮完成）**
   - fixed shadow cases 现已从 98 个扩到 99 个，新增：
     - `legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity`
   - 新 case 现会稳定冻结：
     - exact-order same-day proceeds parity: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order same-day proceeds parity: `input_summary.raw_signal_count = 0`
     - exact-order same-day proceeds parity: `input_summary.signal_count = 4`
     - exact-order same-day proceeds parity: `input_summary.requested_quantity_count = 4`
     - exact-order same-day proceeds parity: `input_summary.requested_order_sequence_count = 4`
     - exact-order same-day proceeds parity: `v2_result.fills[2].metadata.pending_proceeds_before = 1000.0`
     - exact-order same-day proceeds parity: `v2_result.fills[2].metadata.buying_power_before = 1000.0`
     - exact-order same-day proceeds parity: `v1_result.summary.end_equity = 1200.0`
     - exact-order same-day proceeds parity: `v2_result.summary.end_equity = 1200.0`
   - repo-local fixed shadow harness 这轮继续复用 policy-generated materialize -> legacy hint injection helper 与 `fixed_orders_from_signal_hints` V1 bridge，说明现有 exact-order hint bridge 已不再只适合 pending-bucket-order / settled-cash-precedence / settlement-runtime / mixed-source reentry / run-end carry 这类 divergence，也能承接更贴近同一家族的 benign parity base case
   - 这轮进一步说明：只冻结 exact-order blind spot 仍然不够；如果 replace-gate 不把 exact-order same-day proceeds round-trip 这条 benign surface 也冻结下来，就会把“exact-order bridge 本身不会制造伪 diff”误当成已经覆盖


82. **fixed shadow legacy trade_function exact-order rank-competition parity follow-up（本轮完成）**
   - fixed shadow cases 现已从 99 个扩到 100 个，新增：
     - `legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity`
   - 新 case 现会稳定冻结：
     - exact-order rank-competition parity: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order rank-competition parity: `input_summary.raw_signal_count = 0`
     - exact-order rank-competition parity: `input_summary.signal_count = 2`
     - exact-order rank-competition parity: `input_summary.requested_quantity_count = 2`
     - exact-order rank-competition parity: `input_summary.requested_order_sequence_count = 2`
     - exact-order rank-competition parity: `input_summary.portfolio_policy_mode = signal_passthrough`
     - exact-order rank-competition parity: `input_summary.v1_bridge_mode = fixed_orders_from_signal_hints`
     - exact-order rank-competition parity: `v1_result.fills = [AAA buy, AAA sell]`
     - exact-order rank-competition parity: `v2_result.fills = [AAA buy, AAA sell]`
     - exact-order rank-competition parity: `comparison_type = expected_parity`
   - repo-local fixed shadow harness 这轮对 exact-order hint bridge 做了一个最小但关键的边界收口：
     - policy-generated exact-order path 现在会先清空 raw frame 原始 signal hints，再只注入 materialized winner order stream
     - 因此 rank-competition 场景里即使 raw frame 仍残留 BBB candidate rows，也不会再被 shared hint bridge 误泄漏回 runtime
   - 这轮进一步说明：只冻结 exact-order same-day proceeds benign parity 仍然不够；如果 replace-gate 不把 exact-order rank-competition 这条 candidate-filter benign surface 也冻结下来，就会把“exact-order bridge 不会误泄漏未选中候选行”误当成已经覆盖


83. **fixed shadow legacy trade_function exact-order order-intent runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 100 个扩到 102 个，新增：
     - `legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence`
     - `legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence`
   - 新 case 现会稳定冻结：
     - exact-order `FOK` runtime: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order `FOK` runtime: `input_summary.portfolio_policy_mode = signal_passthrough`
     - exact-order `FOK` runtime: `input_summary.v1_bridge_mode = fixed_orders_from_signal_hints`
     - exact-order `FOK` runtime: `input_summary.requested_order_type_counts = {market: 1}`
     - exact-order `FOK` runtime: `input_summary.requested_time_in_force_counts = {fok: 1}`
     - exact-order `FOK` runtime: `rejections[0].reason_code = fok_expired`
     - exact-order `FOK` runtime: `rejections[0].metadata.max_fillable_quantity = 4.0`
     - exact-order limit `GTC` runtime: `input_summary.requested_order_type_counts = {limit: 1}`
     - exact-order limit `GTC` runtime: `input_summary.requested_time_in_force_counts = {gtc: 1}`
     - exact-order limit `GTC` runtime: `input_summary.requested_limit_price_count = 1`
     - exact-order limit `GTC` runtime: `fills[0].trade_date = 2024-01-04`
     - exact-order limit `GTC` runtime: `fills[0].metadata.is_resting_order = True`
     - exact-order limit `GTC` runtime: `fills[0].metadata.execution_attempt_count = 2`
   - repo-local fixed shadow harness 这轮进一步证明：
     - policy-generated exact-order path 现在不只会把 `requested_quantity / requested_order_sequence` 回灌给 legacy hint frame，也会把 `requested_order_type / requested_time_in_force / requested_limit_price` 一起保留下来
     - V1 侧仍继续通过 `fixed_orders_from_signal_hints` materialize 同一条 exact-order baseline，因此对照边界仍锁定在“同一条 exact order stream + 同一组 order-intent hints”
   - 这轮进一步说明：只冻结 exact-order stream continuity 仍然不够；如果 replace-gate 不把 exact-order order-intent runtime 也冻结下来，就会把“exact-order bridge 只是 quantity/sequence 半桥”误当成已经覆盖


84. **fixed shadow legacy trade_function exact-order limit-marketability runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 102 个扩到 104 个，新增：
     - `legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence`
     - `legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence`
   - 新 case 现会稳定冻结：
     - exact-order IOC buy runtime: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order IOC buy runtime: `input_summary.portfolio_policy_mode = signal_passthrough`
     - exact-order IOC buy runtime: `input_summary.v1_bridge_mode = fixed_orders_from_signal_hints`
     - exact-order IOC buy runtime: `input_summary.requested_order_type_counts = {limit: 1}`
     - exact-order IOC buy runtime: `input_summary.requested_time_in_force_counts = {ioc: 1}`
     - exact-order IOC buy runtime: `input_summary.requested_limit_price_count = 1`
     - exact-order IOC buy runtime: `rejections[0].reason_code = ioc_expired`
     - exact-order IOC buy runtime: `rejections[0].metadata.reference_price_source = ask_price`
     - exact-order DAY sell runtime: `input_summary.requested_order_type_counts = {limit: 1, market: 1}`
     - exact-order DAY sell runtime: `input_summary.requested_time_in_force_counts = {day: 2}`
     - exact-order DAY sell runtime: `input_summary.requested_limit_price_count = 1`
     - exact-order DAY sell runtime: `rejections[0].reason_code = limit_not_reached`
     - exact-order DAY sell runtime: `rejections[0].metadata.reference_price_source = bid_price`
   - repo-local fixed shadow harness 这轮进一步证明：
     - policy-generated exact-order path 现在不只会把 `requested_order_type / requested_time_in_force / requested_limit_price` 回灌给 legacy hint frame，也会把 buy/sell 两侧 ask/bid marketability branch 一起保留下来
     - V1 侧仍继续通过 `fixed_orders_from_signal_hints` materialize 同一条 exact-order baseline，因此对照边界仍锁定在“同一条 exact order stream + 同一组 order-intent hints + 同一条 legacy fill 基线”
   - 这轮进一步说明：只冻结 exact-order minimum order-intent runtime fidelity 仍然不够；如果 replace-gate 不把 exact-order side-specific ask/bid marketability runtime 也冻结下来，就会把“exact-order hint bridge 只是 keyword fidelity、不是 runtime fidelity”误当成已经覆盖

85. **fixed shadow legacy trade_function exact-order orderbook price-path runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 104 个扩到 106 个，新增：
     - `legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence`
     - `legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence`
   - 新 case 现会稳定冻结：
     - exact-order ask-spread runtime: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order ask-spread runtime: `input_summary.portfolio_policy_mode = signal_passthrough`
     - exact-order ask-spread runtime: `input_summary.v1_bridge_mode = fixed_orders_from_signal_hints`
     - exact-order ask-spread runtime: `input_summary.requested_order_type_counts = {market: 1}`
     - exact-order ask-spread runtime: `input_summary.requested_time_in_force_counts = {day: 1}`
     - exact-order ask-spread runtime: `fills[0].metadata.reference_price_source = ask_price_1`
     - exact-order ask-spread runtime: `fills[0].metadata.liquidity_pool = ask_depth`
     - exact-order ask-spread runtime: `rejections[0].reason_code = partial_fill_cash_limit`
     - exact-order sell bid-depth runtime: `input_summary.requested_order_type_counts = {market: 2}`
     - exact-order sell bid-depth runtime: `input_summary.requested_time_in_force_counts = {day: 2}`
     - exact-order sell bid-depth runtime: `fills[1].metadata.reference_price_source = bid_price_1`
     - exact-order sell bid-depth runtime: `fills[1].metadata.liquidity_pool = bid_depth`
     - exact-order sell bid-depth runtime: `fills[1].metadata.depth_level_count_consumed = 2`
     - exact-order sell bid-depth runtime: `fills[1].price = 1.88`
   - repo-local fixed shadow harness 这轮进一步证明：
     - policy-generated exact-order path 现在不只会把 `requested_order_type / requested_time_in_force / requested_limit_price` 与 ask/bid marketability branch 回灌给 legacy hint frame，也会把更纯的 ask-depth / bid-depth execution path 一起保留下来
     - V1 侧仍继续通过 `fixed_orders_from_signal_hints` materialize 同一条 exact-order baseline，因此对照边界仍锁定在“同一条 exact order stream + 同一组 order-intent hints + 同一条 legacy fill 基线”
   - 这轮进一步说明：只冻结 exact-order side-specific limit-marketability runtime fidelity 仍然不够；如果 replace-gate 不把 exact-order pure orderbook price-path runtime 也冻结下来，就会把“exact-order hint bridge 只保留 keyword intent 与 marketability 分支、不会保留更纯 execution path”误当成已经覆盖

86. **fixed shadow legacy trade_function exact-order open-only liquidity runtime follow-up（本轮完成）**
   - fixed shadow cases 现已从 106 个扩到 108 个，新增：
     - `legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence`
     - `legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity`
   - 新 case 现会稳定冻结：
     - exact-order zero-volume runtime: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order zero-volume runtime: `input_summary.portfolio_policy_mode = signal_passthrough`
     - exact-order zero-volume runtime: `input_summary.v1_bridge_mode = fixed_orders_from_signal_hints`
     - exact-order zero-volume runtime: `input_summary.requested_order_type_counts = {market: 1}`
     - exact-order zero-volume runtime: `input_summary.requested_time_in_force_counts = {day: 1}`
     - exact-order zero-volume runtime: `rejections[0].reason_code = no_volume`
     - exact-order zero-volume runtime: `rejections[0].metadata.reference_price_source = open`
     - exact-order zero-volume runtime: `rejections[0].metadata.next_bar_trade_date = 2024-01-03`
     - exact-order zero-volume runtime: `shadow_diff.sections.rejections.checks[1].v1 = partial_fill_volume_cap`
     - exact-order zero-volume runtime: `shadow_diff.sections.rejections.checks[1].v2 = no_volume`
     - exact-order sell volume-cap runtime: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order sell volume-cap runtime: `input_summary.portfolio_policy_mode = signal_passthrough`
     - exact-order sell volume-cap runtime: `input_summary.v1_bridge_mode = fixed_orders_from_signal_hints`
     - exact-order sell volume-cap runtime: `input_summary.requested_order_type_counts = {market: 2}`
     - exact-order sell volume-cap runtime: `input_summary.requested_time_in_force_counts = {day: 2}`
     - exact-order sell volume-cap runtime: `fills[1].metadata.reference_price_source = open`
     - exact-order sell volume-cap runtime: `fills[1].metadata.liquidity_pool = volume`
     - exact-order sell volume-cap runtime: `rejections[0].reason_code = partial_fill_volume_cap`
     - exact-order sell volume-cap runtime: `summary.end_equity = 20.0`
     - exact-order sell volume-cap runtime: `comparison_type = expected_parity`
   - repo-local fixed shadow harness 这轮进一步证明：
     - policy-generated exact-order path 现在不只会把 `requested_order_type / requested_time_in_force / requested_limit_price`、ask/bid marketability branch 与 pure orderbook price path 回灌给 legacy hint frame，也会把 open-only liquidity guardrail 一起保留下来
     - V1 侧仍继续通过 `fixed_orders_from_signal_hints` materialize 同一条 exact-order baseline，因此对照边界仍锁定在“同一条 exact order stream + 同一组 order-intent hints + 同一条 legacy fill 基线”
   - 这轮进一步说明：只冻结 exact-order pure orderbook price-path runtime fidelity 仍然不够；如果 replace-gate 不把 exact-order buy-side zero-volume hard rejection 与相邻 sell-side volume-cap benign parity surface 一起冻结下来，就会把“exact-order hint bridge 只会保留 execution path、不一定保留 open-only guardrail，或者会把 benign guardrail 误伤成伪 diff”误当成已经覆盖

87. **fixed shadow legacy trade_function exact-order open-only liquidity closure follow-up（本轮完成）**
   - fixed shadow cases 现已从 108 个扩到 110 个，新增：
     - `legacy_next_open_trade_function_exact_order_volume_cap_hold_parity`
     - `legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence`
   - 新 case 现会稳定冻结：
     - exact-order buy volume-cap runtime: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order buy volume-cap runtime: `input_summary.portfolio_policy_mode = signal_passthrough`
     - exact-order buy volume-cap runtime: `input_summary.v1_bridge_mode = fixed_orders_from_signal_hints`
     - exact-order buy volume-cap runtime: `input_summary.requested_order_type_counts = {market: 1}`
     - exact-order buy volume-cap runtime: `input_summary.requested_time_in_force_counts = {day: 1}`
     - exact-order buy volume-cap runtime: `fills[0].metadata.reference_price_source = open`
     - exact-order buy volume-cap runtime: `fills[0].metadata.liquidity_pool = volume`
     - exact-order buy volume-cap runtime: `rejections[0].reason_code = partial_fill_volume_cap`
     - exact-order buy volume-cap runtime: `comparison_type = expected_parity`
     - exact-order sell zero-volume runtime: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order sell zero-volume runtime: `input_summary.portfolio_policy_mode = signal_passthrough`
     - exact-order sell zero-volume runtime: `input_summary.v1_bridge_mode = fixed_orders_from_signal_hints`
     - exact-order sell zero-volume runtime: `input_summary.requested_order_type_counts = {market: 2}`
     - exact-order sell zero-volume runtime: `input_summary.requested_time_in_force_counts = {day: 2}`
     - exact-order sell zero-volume runtime: `rejections[0].reason_code = no_volume`
     - exact-order sell zero-volume runtime: `rejections[0].metadata.reference_price_source = open`
     - exact-order sell zero-volume runtime: `rejections[0].metadata.next_bar_trade_date = 2024-01-05`
     - exact-order sell zero-volume runtime: `summary.end_equity = 20.0`
   - repo-local fixed shadow harness 这轮进一步证明：
     - policy-generated exact-order path 现在不只会把 `requested_order_type / requested_time_in_force / requested_limit_price`、ask/bid marketability branch、pure orderbook price path 与一组 representative open-only guardrail pair 回灌给 legacy hint frame，也已把 open-only liquidity 的剩余两象限一起补成最小闭环
     - V1 侧仍继续通过 `fixed_orders_from_signal_hints` materialize 同一条 exact-order baseline，因此对照边界仍锁定在“同一条 exact order stream + 同一组 order-intent hints + 同一条 legacy fill / rejection 基线”
   - 这轮进一步说明：只冻结 exact-order open-only liquidity runtime pair 仍然不够；如果 replace-gate 不把 buy-side volume-cap benign parity 与 sell-side zero-volume structured-rejection divergence 也一起冻结下来，就会把“exact-order hint bridge 已覆盖 open-only liquidity contract”误当成已经闭环

88. **fixed shadow legacy trade_function exact-order limit-marketability closure follow-up（本轮完成）**
   - fixed shadow cases 现已从 110 个扩到 112 个，新增：
     - `legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence`
     - `legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence`
   - 新 case 现会稳定冻结：
     - exact-order DAY buy runtime: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order DAY buy runtime: `input_summary.portfolio_policy_mode = signal_passthrough`
     - exact-order DAY buy runtime: `input_summary.v1_bridge_mode = fixed_orders_from_signal_hints`
     - exact-order DAY buy runtime: `input_summary.requested_order_type_counts = {limit: 1}`
     - exact-order DAY buy runtime: `input_summary.requested_time_in_force_counts = {day: 1}`
     - exact-order DAY buy runtime: `input_summary.requested_limit_price_count = 1`
     - exact-order DAY buy runtime: `rejections[0].reason_code = limit_not_reached`
     - exact-order DAY buy runtime: `rejections[0].metadata.reference_price_source = ask_price`
     - exact-order IOC sell runtime: `input_summary.signal_input_mode = legacy_trade_function`
     - exact-order IOC sell runtime: `input_summary.portfolio_policy_mode = signal_passthrough`
     - exact-order IOC sell runtime: `input_summary.v1_bridge_mode = fixed_orders_from_signal_hints`
     - exact-order IOC sell runtime: `input_summary.requested_order_type_counts = {limit: 1, market: 1}`
     - exact-order IOC sell runtime: `input_summary.requested_time_in_force_counts = {day: 1, ioc: 1}`
     - exact-order IOC sell runtime: `input_summary.requested_limit_price_count = 1`
     - exact-order IOC sell runtime: `rejections[0].reason_code = ioc_expired`
     - exact-order IOC sell runtime: `rejections[0].metadata.reference_price_source = bid_price`
   - repo-local fixed shadow harness 这轮进一步证明：
     - policy-generated exact-order path 现在不只会把 `requested_order_type / requested_time_in_force / requested_limit_price`、代表性 ask/bid marketability branch、pure orderbook price path 与 open-only liquidity guardrail 回灌给 legacy hint frame，也已把 remaining buy-side `DAY` / sell-side `IOC` marketability branch 一起保留下来
     - V1 侧仍继续通过 `fixed_orders_from_signal_hints` materialize 同一条 exact-order baseline，因此对照边界仍锁定在“同一条 exact order stream + 同一组 order-intent hints + 同一条 legacy fill / rejection 基线”
   - 这轮进一步说明：只冻结 exact-order side-specific limit-marketability representative pair 仍然不够；如果 replace-gate 不把 buy-side `DAY` ask-side single-bar expiry 与 sell-side `IOC` bid-side immediate expiry 也一起冻结下来，就会把“exact-order hint bridge 已覆盖 marketability contract”误当成已经闭环
