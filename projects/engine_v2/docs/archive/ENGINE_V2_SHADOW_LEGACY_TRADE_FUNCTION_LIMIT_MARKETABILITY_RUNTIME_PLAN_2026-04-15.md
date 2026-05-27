# Engine V2 shadow legacy trade_function limit marketability runtime follow-up 实施计划

**文档状态**: completed
**创建日期**: 2026-04-15
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已把 legacy `trade_function(df)` -> `LegacySignalAdapter` 的最小 order-intent runtime bridge 接到 FOK / resting GTC 两条代表分支之后，继续把 replace-gate 从“adapter-generated 输入已能携带非 immediate runtime 语义”推进到“adapter-generated 输入也能稳定覆盖 side-specific limit marketability immediate-expiry 语义”，但仍避免机械补完整 IOC / DAY 四象限矩阵

---

## 1. 当前阶段判断

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ORDER_INTENT_RUNTIME_PLAN_2026-04-15.md` 完成后：

- fixed shadow suite = `88 / 47 / 41`
- adapter-generated shadow 已不再只能证明 `direction/score` rebuild
- shared signal-driven path 也已能最小承接：
  - `requested_order_type`
  - `requested_time_in_force`
  - `requested_limit_price`

并且两条代表性 runtime branch 已冻结：

1. adapter-generated `FOK` insufficient-depth
2. adapter-generated later-bar `limit GTC` resting cross

但当前边界仍留下一条明显缺口：

- **adapter-generated order-intent bridge 目前证明的是 buy-side non-immediate runtime branch，尚未证明 side-specific ask/bid marketability immediate-expiry branch 也能稳定传导。**

也就是说，当前 suite 现在已经能回答：

- shared adapter path 能不能把 `FOK` 带进 execution kill path
- shared adapter path 能不能把 `limit + GTC + limit_price` 带进 resting-order later-bar path

但还不能高信号回答：

- shared adapter path 能不能把 buy-side ask marketability immediate-expiry 语义稳定带进去
- shared adapter path 能不能把 sell-side bid marketability immediate-expiry 语义稳定带进去

这就是本轮选题。

---

## 2. 为什么现有边界本身仍不对

当前边界的问题，不是已经没有 order-intent runtime 证据，而是：

1. **现有 adapter-generated runtime 证据只覆盖了 `FOK` 与 resting `GTC`。**
2. 这两条确实重要，但它们偏向：
   - buy-side
   - non-immediate branch
   - quantity/depth 或 cross-later-bar 语义
3. 它们还没有证明：
   - buy-side limit order 在 ask-side 不可成交时，IOC immediate expiry 会不会被 shared path 正确携带
   - sell-side limit order 在 bid-side 不可成交时，DAY single-bar expiry 会不会被 shared path 正确携带
4. 如果本轮不补这一层，当前边界仍会把：
   - “adapter-generated 输入已能走 FOK / resting GTC”
   - 错当成
   - “adapter-generated 输入已能覆盖 side-specific limit marketability runtime surface”

这条推断仍然过早。

更关键的是：

- 当前 fixed-order shadow 已有完整 buy/sell × IOC/DAY limit-not-marketable runtime 证据
- 但 adapter-generated shared path 在这条 immediate-expiry 面上还是空白

所以这轮更高收益的动作不是机械补完整四象限，而是先选两条**正交代表 case**：

1. buy-side ask marketability + `IOC`
2. sell-side bid marketability + `DAY`

这样可以最小成本证明：

- immediate-expiry branch 能通
- ask/bid side-specific reference contract 能通
- buy/sell 两侧的 signal-driven order-intent bridge 不再只停留在 buy-side non-immediate branch

---

## 3. 本轮最高 ROI 选题

### 3.1 目标 case

本轮只新增两条 adapter-generated intentional-divergence case：

1. `legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence`
2. `legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence`

### 3.2 为什么只选这两条

这两条不是随机挑选，而是当前收益最高的两个代表点：

1. `limit IOC buy not marketable`
   - 覆盖 buy-side / ask-side / immediate cancel
   - 证明 adapter-generated 输入能把 `limit + IOC + ask-side marketability` 带进 V2 rejection path

2. `limit DAY sell not marketable`
   - 覆盖 sell-side / bid-side / single-bar expiry
   - 证明 adapter-generated 输入能把 `limit + DAY + bid-side marketability` 带进 V2 rejection path

两者组合后，当前 bridge 将从：

- “FOK + resting GTC 这两条特殊 runtime branch 已通”

推进到：

- “shared adapter path 对 side-specific limit marketability runtime 也已经有代表性 fixed evidence”

同时仍避免滑向机械补满：

- buy/sell × IOC/DAY 全矩阵

---

## 4. 本轮实施对象

### 4.1 代码范围

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增两条 adapter-generated limit marketability runtime case
   - 注册到 fixed shadow registry

2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 stable registry tuple
   - 更新 suite summary / reason counts / coverage counts
   - 新增两条 dedicated CLI assertions

### 4.2 文档范围

实施后同步回写：

1. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_LIMIT_MARKETABILITY_RUNTIME_PLAN_2026-04-15.md`
2. `projects/engine_v2/docs/README.md`
3. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
4. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
7. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
8. `docs/README.md`（只提交 V2 对应 hunk）

---

## 5. 预期 contract

### 5.1 buy-side IOC immediate-expiry contract

`legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence` 至少冻结：

1. `signal_input_mode = legacy_trade_function`
2. `raw_signal_count = 0`
3. `signal_count = 1`
4. `requested_order_type_counts = {"limit": 1}`
5. `requested_time_in_force_counts = {"ioc": 1}`
6. `requested_limit_price_count = 1`
7. V1 保留 legacy buy fill
8. V2 `fills = []`
9. `rejections[0].reason_code = ioc_expired`
10. `rejections[0].metadata.reference_price_source = ask_price`

### 5.2 sell-side DAY single-bar-expiry contract

`legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence` 至少冻结：

1. `signal_input_mode = legacy_trade_function`
2. `raw_signal_count = 0`
3. `signal_count = 2`
4. `requested_order_type_counts = {"market": 1, "limit": 1}`
5. `requested_time_in_force_counts = {"day": 2}`
6. `requested_limit_price_count = 1`
7. V1 仍完成 seed buy + later sell
8. V2 只保留 seed buy
9. `rejections[0].reason_code = limit_not_reached`
10. `rejections[0].metadata.reference_price_source = bid_price`

---

## 6. 预期 suite 变化

本轮完成后，fixed shadow suite 预期从：

- `88 / 47 / 41`

变为：

- `90 / 47 / 43`

至少包含这些计数变化：

1. `comparison_type_counts.intentional_divergence`
   - `41 -> 43`
2. `intentional_divergence_reason_counts.ioc_buy_limit_not_marketable`
   - `1 -> 2`
3. `intentional_divergence_reason_counts.day_sell_limit_not_marketable`
   - `1 -> 2`
4. `coverage_counts.portfolio_shape.single_symbol_limit_ioc_buy_not_marketable`
   - `1 -> 2`
5. `coverage_counts.portfolio_shape.single_symbol_limit_day_sell_not_marketable`
   - `1 -> 2`
6. `coverage_counts.trade_pattern.limit_ioc_buy_not_marketable`
   - `1 -> 2`
7. `coverage_counts.trade_pattern.limit_day_sell_not_marketable`
   - `1 -> 2`
8. `coverage_counts.cash_shape.ioc_immediate_cancel`
   - `2 -> 3`
9. `coverage_counts.cash_shape.day_single_bar_expiry`
   - `2 -> 3`
10. `coverage_counts.orderbook_shape.ioc_ask_above_limit`
    - `1 -> 2`
11. `coverage_counts.orderbook_shape.day_bid_below_limit`
    - `1 -> 2`

---

## 7. 执行步骤

### Step 1 - 落盘本轮计划

- 写清为什么 FOK / GTC 还不足以代表 order-intent runtime bridge
- 明确本轮选题是 two-point representative closure，而不是补满 IOC / DAY 四象限

### Step 2 - 新增两条 adapter-generated limit marketability case

- 通过 legacy trade_function hint path 生成：
  - buy-side `limit + IOC`
  - sell-side `limit + DAY`
- 保持 shared signal-driven path，不退回 `fixed_orders`

### Step 3 - 收口测试与 suite contract

- 更新 registry、suite summary、reason counts、coverage counts
- 新增 dedicated CLI assertions

### Step 4 - 验证、回写与提交

- 跑 targeted validation、docs contract 与 full CLI shadow suite
- 回写文档进度与结果
- 提交保存

---

## 8. 风险与边界

### 当前风险

1. sell-side DAY case 需要 seed buy + later sell，signal_count 与 order-intent counts 必须写清，避免误把 seed long 构造看成 bridge 失败
2. 新 case 必须仍局限在 signal-driven shared path，不能退回 `fixed_orders`
3. 不应借这轮把范围滑向 IOC / DAY 全矩阵机械扩张

### 本轮明确不做

1. `limit_ioc_sell_not_marketable` adapter-generated closure
2. `limit_day_buy_not_marketable` adapter-generated closure
3. 更大 portfolio / execution runtime matrix
4. `Phase 4 forced-closeout / house-rule`

---

## 9. 完成判定

本轮只有在以下条件同时满足时才算完成：

1. 两条 adapter-generated limit marketability runtime case 已进入 fixed shadow registry
2. suite summary 已更新到 `90 / 47 / 43`
3. 文档索引、assessment、standalone/baseline diff 与顶层 `docs/README.md` 的 V2 hunk 已同步更新
4. targeted validation、docs contract 与 full CLI shadow suite 已跑通
5. 本轮改动已提交保存

---

## 10. 实施进度

- [x] Step 1 已完成：本轮 limit marketability runtime 计划已落盘
- [x] Step 2 已完成：`projects/engine_v2/src/engine_v2/adapters/cli.py` 已新增两条 adapter-generated limit marketability case，并注册到 fixed shadow registry
- [x] Step 3 已完成：`projects/engine_v2/tests/test_cli_shadow.py` 已更新 registry、suite summary、reason counts、coverage counts，并新增两条 dedicated CLI assertions
- [x] Step 4 已完成：direct case smoke、direct harness、docs contract 与 full CLI shadow suite 已完成，相关 V2 文档已同步回写

---

## 11. 验证结果

实际执行：

```powershell
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_limit_marketability -p no:cacheprovider
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_limit_marketability_runtime
python -  # direct case smoke
python -  # direct harness，顺序执行 registry / 新增两条 case / suite manifest 断言
```

- direct case smoke 已确认：
  - `legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence`：`signal_count = 1`、`requested_order_type_counts = {"limit": 1}`、`requested_time_in_force_counts = {"ioc": 1}`、`requested_limit_price_count = 1`、V1 保留 `2024-01-03 buy @ 10.0`、V2 `fills = []` 且 `rejections[0].reason_code = ioc_expired`
  - `legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence`：`signal_count = 2`、`requested_order_type_counts = {"limit": 1, "market": 1}`、`requested_time_in_force_counts = {"day": 2}`、`requested_limit_price_count = 1`、V1 保留 `buy -> sell`、V2 只保留 seed buy 且 `rejections[0].reason_code = limit_not_reached`
- `python -` direct harness（顺序执行 `test_shadow_case_registry_is_stable`、`test_trade_function_limit_ioc_buy_not_marketable_divergence_freezes_adapter_generated_ask_side_expiry`、`test_trade_function_limit_day_sell_not_marketable_divergence_freezes_adapter_generated_bid_side_expiry`、`test_shadow_suite_manifest_summarizes_coverage_contract`）-> `4 targeted validation calls passed`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_limit_marketability -p no:cacheprovider` -> `3 passed in 0.11s`
- `$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path; python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_limit_marketability_runtime` -> `shadow_suite_manifest.json` 已稳定落 `case_count = 90`、`comparison_status_counts.verified = 90`、`comparison_type_counts.expected_parity = 47`、`comparison_type_counts.intentional_divergence = 43`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`；并确认 `intentional_divergence_reason_counts.ioc_buy_limit_not_marketable = 2`、`intentional_divergence_reason_counts.day_sell_limit_not_marketable = 2`、`coverage_counts.portfolio_shape.single_symbol_limit_ioc_buy_not_marketable = 2`、`coverage_counts.portfolio_shape.single_symbol_limit_day_sell_not_marketable = 2`、`coverage_counts.trade_pattern.limit_ioc_buy_not_marketable = 2`、`coverage_counts.trade_pattern.limit_day_sell_not_marketable = 2`、`coverage_counts.cash_shape.ioc_immediate_cancel = 3`、`coverage_counts.cash_shape.day_single_bar_expiry = 3`、`coverage_counts.orderbook_shape.ioc_ask_above_limit = 2`、`coverage_counts.orderbook_shape.day_bid_below_limit = 2`

---

## 12. 当前判断

- fixed shadow 现已不再只是“adapter-generated 输入已能覆盖 FOK / resting GTC 这类非 immediate runtime branch”，也开始冻结“adapter-generated 输入是否能稳定携带 side-specific immediate-expiry marketability 语义”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；在 representative limit marketability runtime evidence 已补通后，后续如继续补 fixed shadow，应回到更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 contract gap，而不是机械补齐 IOC / DAY 全矩阵
