# Engine V2 Shadow Legacy Trade-Function Exact-Order Orderbook Price-Path Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-21
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

此前 exact-order supporting line 已先后完成：

1. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDER_INTENT_RUNTIME_PLAN_2026-04-17.md`
2. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_LIMIT_MARKETABILITY_RUNTIME_PLAN_2026-04-17.md`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDERBOOK_PRICE_PATH_PLAN_2026-04-20.md`
4. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_OPEN_ONLY_LIQUIDITY_RUNTIME_PLAN_2026-04-20.md`
5. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_OPEN_ONLY_LIQUIDITY_CLOSURE_PLAN_2026-04-20.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_LIMIT_MARKETABILITY_CLOSURE_PLAN_2026-04-20.md`
7. `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_MULTI_ORDER_CONTRACT_CLOSURE_PLAN_2026-04-21.md`

其中：

- `exact-order orderbook price-path runtime` 已补上两条代表性 exact-order execution evidence：
  - `legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence`
  - `legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence`
- `exact-order open-only liquidity` 与 `exact-order limit-marketability` 之后又都继续推进到了最小 closure
- `cash_runtime_contract` / `portfolio_runtime_contract` / `exact_order_multi_order_contract` 也都已收口成 machine-readable contract surface

但这也进一步暴露出当前 remaining exact-order blind spot：

- exact-order price-path 现在只有一条 buy-side `ask_spread + cash_limit` case；
- 只有一条 sell-side `bid_depth VWAP` round-trip case；
- 更纯的 buy-side `multi-level ask-depth VWAP` 与 symmetric `bid/ask round-trip spread` 仍只存在于 non-exact-order adapter path。

因此，当前更高 ROI 的下一步，不再是继续做 contract surface 收口，而是把 exact-order supporting line 上仍缺的 pure orderbook price-path branches 补成最小 closure。

---

## 2. 为什么现有边界本身就不对

问题不在于“exact-order line 没有 execution evidence”，而在于它现在还只是一个 **representative pair**，不是 **pure orderbook price-path minimal closure**。

### 2.1 `ask_spread + cash_limit` 不能替代 pure depth-walk fidelity

`legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence` 已经证明：

- exact-order hint bridge 不会把 ask-side reference-price path 压回 legacy open-price fill；
- ask-depth liquidity pool 仍能稳定进入 runtime；
- cash-limit partial fill 仍会稳定暴露。

但它同时混入了：

- ask spread
- cash-limit sizing
- partial-fill rejection

所以它回答不了：

- 如果 blind spot 不落在 `cash_limit`，而只落在更纯的 `ask_depth` 多档行走本身，exact-order bridge 还会不会稳定保留 `depth_level_count_consumed >= 2` 的 execution evidence。

### 2.2 sell-side `bid_depth VWAP` 也不能替代 symmetric bid/ask spread fidelity

`legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence` 已经证明：

- exact-order round-trip path 不会把 sell-side exit 压回 legacy shallow/open-price path；
- bid-depth VWAP exit 仍会稳定保留。

但它仍主要是：

- sell-side exit price-path
- 多档 bid-depth 消耗

它回答不了：

- 当 blind spot 变成更对称的 buy-leg `ask_price_1` + sell-leg `bid_price_1` reference split 时，exact-order bridge 会不会也继续稳定保留这组 symmetric bid/ask round-trip spread evidence。

### 2.3 现在 exact-order line 还不能说自己已具备 pure orderbook price-path closure

当前如果停下，replace-gate 只能说：

- exact-order bridge 已覆盖 representative price-path pair；
- exact-order bridge 已覆盖 open-only liquidity closure；
- exact-order bridge 已覆盖 side-specific limit-marketability closure；
- exact-order bridge 已覆盖 generic multi-order contract minimal closure。

但还不能更直接地说：

- exact-order bridge 在 pure orderbook price-path surface 上也已经具备最小 closure。

这就是当前边界本身不对的地方：

- 它把“已经有两条代表 case”误当成“整个 exact-order orderbook price-path surface 已经闭环”。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order orderbook price-path supporting line，从 representative pair 推进到最小 closure。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增 2 个 adapter-generated exact-order pure orderbook price-path case：
   - `legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence`
   - `legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence`
2. 继续复用现有 exact-order hint bridge，不引入新的 order DSL
3. 更新 `projects/engine_v2/tests/test_cli_shadow.py` 中的 registry / suite summary / case assertions
4. 回写 README / assessment / next-step / standalone plan / docs index

### 4.2 不做

1. 不新增新的 contract selector
2. 不继续扩 `exact_order_multi_order_contract`
3. 不改 execution / accounting 语义
4. 不处理非 V2 文件
5. 不重开 `Phase 4`

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 exact-order pure orderbook price-path case
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 2 个 case test
   - 更新 registry / suite summary / coverage contract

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
- 锁定范围为 exact-order orderbook price-path closure

### Step 2 - 新增 exact-order pure orderbook price-path case

- 新增 `legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence`
- 新增 `legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence`
- 保持 exact-order bridge 继续走 `fixed_orders_from_signal_hints`

### Step 3 - 固化测试与 coverage contract

- registry 稳定断言更新
- suite summary / coverage counts 更新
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

本轮若完成，预期从当前 `112-case` 阶段推进到：

- `case_count = 114`
- `expected_parity = 52`
- `intentional_divergence = 62`
- `intentional_divergence_reason_counts.bid_ask_round_trip_spread = 3`
- `intentional_divergence_reason_counts.orderbook_depth_vwap = 3`
- `coverage_counts.orderbook_shape.bid_ask_spread = 3`
- `coverage_counts.orderbook_shape.multi_level_ask_depth_vwap = 3`
- `coverage_counts.portfolio_shape.single_symbol = 30`
- `coverage_counts.trade_pattern.hold = 17`
- `coverage_counts.trade_pattern.round_trip = 23`
- `coverage_counts.cash_shape.full_fill = 69`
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

1. `legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence`
2. `legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence`
3. 全量 `run_shadow_suite(engine_mode="v2_shadow")` summary contract

---

## 9. 完成判定

本轮完成必须同时满足：

1. 2 条 exact-order pure orderbook price-path case 已加入 fixed shadow registry
2. 两条 case 都稳定为 `intentional_divergence + verified`
3. suite summary / coverage contract 已更新到 `114-case` 阶段
4. 文档已回写
5. 本轮 V2 变更已单独提交

---

## 10. 进度记录

- [x] Step 1 已完成：本轮实施文档已落盘
- [x] Step 2 已完成：exact-order pure orderbook price-path closure pair 已落地
- [x] Step 3 已完成：registry / suite summary / coverage contract 已更新到 `114-case` 阶段
- [x] Step 4 已完成：已完成 `py_compile + docs contracts + manual harness` 验证，并已回写文档
- [ ] Step 5 未完成：等待本轮 V2 变更统一提交

---

## 11. 完成后回填区

- 实际实现文件：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
  - `projects/engine_v2/tests/test_cli_shadow.py`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDERBOOK_PRICE_PATH_CLOSURE_PLAN_2026-04-21.md`
  - `projects/engine_v2/docs/README.md`
  - `projects/engine_v2/README.md`
  - `docs/README.md`
  - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- 实际新增 case：
  - `legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence`
  - `legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence`
- 实际验证结果：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python tests/test_documentation_contracts.py` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - `legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence` -> `intentional_divergence + unexpected_diff_count = 0`
    - `legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence` -> `intentional_divergence + unexpected_diff_count = 0`
    - 全量 `114-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证：
      - `case_count = 114`
      - `expected_parity = 52`
      - `intentional_divergence = 62`
      - `bid_ask_round_trip_spread = 3`
      - `orderbook_depth_vwap = 3`
      - `coverage_counts.portfolio_shape.single_symbol = 30`
      - `coverage_counts.trade_pattern.hold = 17`
      - `coverage_counts.trade_pattern.round_trip = 23`
      - `coverage_counts.cash_shape.full_fill = 69`
      - `coverage_counts.orderbook_shape.bid_ask_spread = 3`
      - `coverage_counts.orderbook_shape.multi_level_ask_depth_vwap = 3`
      - `unexpected_diff_case_count = 0`
      - `unexpected_diff_total = 0`
- 风险与遗留项：
  - 本轮只把 exact-order pure orderbook price-path 从 representative pair 推进到最小 closure，并未新增新的 selector 或更一般 runtime contract surface
  - 当前 replace-gate 仍不能因此直接推出 suite-wide `ledger.cash` parity，也不意味着 V2 已足够成熟替换 V1 主链
  - Windows 下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
