# Engine V2 Shadow Legacy Trade-Function Exact-Order Single-Symbol Cash-Runtime Plan

**文档状态**: completed
**创建日期**: 2026-04-21
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

此前 exact-order supporting line 已先后完成：

1. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_FUNDING_SOURCE_RUNTIME_PLAN_2026-04-15.md`
2. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_SETTLEMENT_RUNTIME_PLAN_2026-04-15.md`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_MIXED_SOURCE_REENTRY_PLAN_2026-04-15.md`
4. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_RUN_END_CARRY_PLAN_2026-04-17.md`
5. `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
7. `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_MULTI_ORDER_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
8. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDERBOOK_PRICE_PATH_CLOSURE_PLAN_2026-04-21.md`

其中：

- exact-order runtime 已覆盖 `same_day_proceeds` 家族上的 funding-source / settlement-runtime / mixed-source reentry / run-end carry；
- `cash_runtime_contract` 已收口成 machine-readable selector；
- exact-order supporting line 也已在 order-intent / marketability / orderbook / open-only liquidity 上完成多轮闭环。

但当前 exact-order cash-runtime surface 仍有一个明显不对称：

- non-exact-order base family 已有 single-symbol fixed-order case：
  - `legacy_next_open_pending_proceeds_carry_at_run_end_divergence`
  - `legacy_next_open_settlement_lag_two_day_carry_divergence`
- exact-order family 目前只有 multi-symbol `same_day_proceeds` 分支：
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence`
  - `legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence`
- 也就是说，exact-order bridge 现在更像“已经能承接更复杂 multi-symbol cash-runtime family”，但还没有证明它同样能稳定承接更基础的 single-symbol carry / settlement-lag base case。

这正是当前更高 ROI 的 remaining blind spot。

---

## 2. 为什么现有边界本身就不对

问题不在于“exact-order line 没有 cash-runtime evidence”，而在于它现在的 evidence 分布本身是偏的。

### 2.1 现在 exact-order cash-runtime evidence 过度绑定 `same_day_proceeds` 家族

目前 exact-order cash-runtime 已有证据大多回答的是：

- 多标的 rotation 下的 proceeds reuse
- partial reuse 的 settled/pending source split
- later reentry 的 mixed-source consumption
- multi-day settlement carry 与最终 convergence

这些都很有价值，但它们都同时混入了：

- multi-symbol scheduling
- same-day proceeds reuse
- TopN / policy materialization 影响
- later reentry / convergence 链路

于是它们无法单独回答一个更基础的问题：

- 如果把复杂度全部拿掉，只保留 single-symbol fixed-order round-trip 的 terminal carry / settlement-lag blind spot，exact-order hint bridge 是否仍然稳定。

### 2.2 现在 exact-order line 跳过了 single-symbol base case，导致边界判断失真

当前 replace-gate 若只看已完成证据，很容易得出一个表面上很强、实际上边界错位的结论：

- “exact-order cash-runtime 已覆盖更复杂的 multi-symbol runtime family，所以基础 single-symbol family 当然也没问题。”

这个推断并不可靠，因为 single-symbol base case 验证的是另一层问题：

- policy-generated exact-order hint bridge 能否在**不依赖 multi-symbol ranking / reuse / mixed-source path** 的情况下，
- 仅靠 `requested_quantity + requested_order_sequence` 从 fixed-order round-trip 重建出 legacy `trade_function(df)` exact-order 输入，
- 并继续把最基础的 terminal pending-proceeds carry 与 two-day settlement carry 投影到 V2 ledger。

如果这一层没补上，那么当前边界其实不是“exact-order cash-runtime 已闭环”，而只是：

- “exact-order cash-runtime 在更复杂的 multi-symbol same-day proceeds family 上已拿到高信号证据”。

### 2.3 `cash_runtime_contract` 已收口，但 exact-order single-symbol base family 仍没接上

现在 `cash_runtime_contract` selector 已经 machine-readable，但 exact-order single-symbol base family 仍未进入这张 contract 图谱。

这会造成两个问题：

1. selector 会让人误以为 cash-runtime family 已经以多种输入边界都覆盖完成；
2. 实际上 exact-order bridge 仍缺 single-symbol `divergence_only` 与 `divergence_then_convergence` 这两条 base evidence。

因此当前边界本身就不对：

- 它把“cash-runtime contract selector 已收口”
- 错当成了“exact-order cash-runtime 的 single-symbol base family 也已完成最小闭环”。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order cash-runtime supporting line，从偏重 multi-symbol same-day proceeds family，推进到也覆盖 single-symbol base carry / settlement-lag family。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增 2 个 exact-order single-symbol cash-runtime case：
   - `legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence`
   - `legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence`
2. 复用 `_clone_fixed_order_case_with_exact_order_legacy_trade_function_input(...)`
3. 让两条 case 继续落入既有 `cash_runtime_contract` family，不新增 selector
4. 更新 `projects/engine_v2/tests/test_cli_shadow.py` 中的 registry / suite summary / selector contract / case assertions
5. 回写 README / assessment / next-step / standalone plan / docs index

### 4.2 不做

1. 不新增新的 cash-runtime selector
2. 不重开 `exact_order_multi_order_contract`
3. 不改 execution / accounting 语义
4. 不处理非 V2 文件
5. 不重开 `Phase 4`

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 exact-order single-symbol cash-runtime case
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 2 个 case test
   - 更新 registry / suite summary / `cash_runtime_contract` selector contract

### 5.2 文档

1. 本计划文档
2. `projects/engine_v2/docs/README.md`
3. `projects/engine_v2/README.md`
4. `docs/README.md`
5. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`

---

## 6. 实施步骤

### Step 1 - 文档落盘

- 新建本轮实施文档
- 锁定范围为 exact-order single-symbol cash-runtime blind spot

### Step 2 - 新增 exact-order single-symbol cash-runtime case

- 新增 `legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence`
- 新增 `legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence`
- 保持 exact-order bridge 继续走 `fixed_orders_from_signal_hints`

### Step 3 - 固化测试与 contract

- registry 稳定断言更新
- suite summary / coverage counts 更新
- `cash_runtime_contract` selector contract 更新
- 新增 2 条 case contract assertions

### Step 4 - 验证与文档回写

- `py_compile`
- `tests/test_documentation_contracts.py`
- manual harness direct case checks
- full-suite summary checks

### Step 5 - 单独提交

- 只提交本轮 V2 变更

---

## 7. 预期计数变化

本轮若完成，预期从当前 `114-case` 阶段推进到：

- `case_count = 116`
- `expected_parity = 52`
- `intentional_divergence = 64`
- `intentional_divergence_reason_counts.run_end_pending_proceeds_carry = 2`
- `intentional_divergence_reason_counts.settlement_lag_two_day_carry = 2`
- `cash_runtime_contract_case_count = 25`
- `cash_runtime_contract_counts.benign_parity = 3`
- `cash_runtime_contract_counts.divergence_only = 5`
- `cash_runtime_contract_counts.divergence_then_convergence = 17`
- `cash_runtime_contract_focus_counts.run_end_pending_proceeds_carry = 2`
- `cash_runtime_contract_focus_counts.settlement_lag_two_day_carry = 2`
- `coverage_counts.portfolio_shape.single_symbol = 32`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 8. 验证计划

至少执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python tests/test_documentation_contracts.py
```

再用 manual harness 覆盖：

1. `legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence`
2. `legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence`
3. 全量 `run_shadow_suite(engine_mode="v2_shadow")` summary contract

---

## 9. 完成判定

本轮完成必须同时满足：

1. 2 条 exact-order single-symbol cash-runtime case 已加入 fixed shadow registry
2. 两条 case 都稳定为 `intentional_divergence + verified`
3. suite summary / `cash_runtime_contract` selector contract 已更新到 `116-case` 阶段
4. 文档已回写
5. 本轮 V2 变更已单独提交

---

## 10. 进度记录

- [x] Step 1 已完成：本轮实施文档已落盘
- [x] Step 2 已完成：exact-order single-symbol cash-runtime pair 已落地
- [x] Step 3 已完成：registry / suite summary / selector contract / case assertions 已更新到 `116-case` 阶段
- [x] Step 4 已完成：已完成 `py_compile + docs contracts + manual harness` 验证，并已回写文档
- [x] Step 5 已完成：本轮 V2 变更已单独提交保存

---

## 11. 完成后回填区

- 实际实现文件：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
  - `projects/engine_v2/tests/test_cli_shadow.py`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_SINGLE_SYMBOL_CASH_RUNTIME_PLAN_2026-04-21.md`
  - `projects/engine_v2/docs/README.md`
  - `projects/engine_v2/README.md`
  - `docs/README.md`
  - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- 实际新增 case：
  - `legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence`
  - `legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence`
- 实际验证结果：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python tests/test_documentation_contracts.py` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - `legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence` -> `intentional_divergence + unexpected_diff_count = 0`
    - `legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence` -> `intentional_divergence + unexpected_diff_count = 0`
    - 全量 `116-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证：`expected_parity = 52`、`intentional_divergence = 64`、`unexpected_diff_total = 0`
  - `git commit -m "feat(engine_v2): close exact-order single-symbol cash runtime"` -> `8619512`
