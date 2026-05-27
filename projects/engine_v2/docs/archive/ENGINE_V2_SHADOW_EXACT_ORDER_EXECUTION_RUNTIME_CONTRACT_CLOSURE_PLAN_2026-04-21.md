# Engine V2 Shadow Exact-Order Execution-Runtime Contract Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-21
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

截至当前 `117-case` 阶段：

- `case_count = 117`
- `expected_parity = 52`
- `intentional_divergence = 65`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

并且当前已完成的相邻主线，已经分别把：

1. `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
   - broader exact-order cash-runtime bridge family 收口成 machine-readable contract surface
2. `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
   - broader exact-order portfolio-runtime bridge family 收口成 machine-readable contract surface
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_LIMIT_MARKETABILITY_CLOSURE_PLAN_2026-04-20.md`
   - exact-order side-specific limit-marketability 已推进到最小 closure
4. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_ORDERBOOK_PRICE_PATH_CLOSURE_PLAN_2026-04-21.md`
   - exact-order pure orderbook price-path 已推进到最小 closure
5. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_OPEN_ONLY_LIQUIDITY_CLOSURE_PLAN_2026-04-20.md`
   - exact-order open-only liquidity 已推进到最小 closure

但这也暴露出一个新的 contract gap：

- cash-side 与 portfolio-side 的 exact-order bridge 已 machine-readable；
- exact-order execution-side bridge 仍然只散落在 order-intent / limit-marketability / orderbook / open-only liquidity 这几组 individual closure 里；
- manifest 还不能直接回答：**exact-order hint bridge 本身是否也已具备 broader execution-runtime minimal closure。**

---

## 2. 为什么现有边界本身就不对

问题不在于“exact-order execution line 没有证据”，而在于 **当前 machine-readable 边界仍把 exact-order execution bridge 切裂了**。

### 2.1 individual closure 各自成立，不等于 broader exact-order execution bridge 已能被 machine-readably 判断

当前文档叙事已经分别知道：

- exact-order minimum order-intent runtime fidelity 已成立；
- exact-order side-specific limit-marketability closure 已成立；
- exact-order pure orderbook price-path closure 已成立；
- exact-order open-only liquidity closure 已成立。

但这些都还是“各自一份 supporting note”。

所以它们回答的是：

- “某一个局部 execution surface 是否已闭环”

却还不能直接回答：

- “exact-order hint bridge 本身是否已经具备更一般的 execution-runtime closure”。

### 2.2 `exact_order_cash_runtime_contract` 与 `exact_order_portfolio_runtime_contract` 都不能替代 execution-side closure

当前 machine-readable contract 已能直接给出：

- `exact_order_cash_runtime_contract_*`
- `exact_order_portfolio_runtime_contract_*`

但它们回答的是：

- funding source / pending proceeds / settlement carry / portfolio funding continuity

而不是：

- requested order-intent 是否保真；
- ask/bid marketability 是否仍按 side-specific branch 走；
- depth walking / bid-ask reference split 是否仍成立；
- open-only volume / no-volume guardrail 是否仍保持 parity / divergence 边界。

所以如果现在停下，replace-gate 仍会出现一个明显空档：

- cash/runtime 与 portfolio/runtime 两侧都能 direct-read
- execution/runtime 却仍只能靠多份 note 间接拼接

### 2.3 当前 manifest 还不能区分“exact-order execution bridge 已闭环”与“execution 下几组局部 closure 分别成立”

现在 manifest 能直接给出的，还是：

- `cash_runtime_contract_*`
- `portfolio_runtime_contract_*`
- `exact_order_cash_runtime_contract_*`
- `exact_order_portfolio_runtime_contract_*`
- `exact_order_multi_order_contract_*`

但还不能直接给出：

- `exact_order_execution_runtime_contract_*`

这会造成一个明显错位：

- 文档已经知道 exact-order execution path 在四组 execution family 上都已补成 closure；
- 机器可读 contract 却还不能把这条 bridge 自己的 broader execution-runtime 边界单独拉出来。

所以现有边界本身就不对，不是因为 case 数量不够，而是因为：

- **cash / portfolio family 已有 contract surface**
- **execution-side exact-order bridge 仍只有分散的 local closure note**

这两者之间，仍缺一个 **broader exact-order execution-runtime bridge family** 的 machine-readable contract surface。

---

## 3. 本轮目标

本轮只做一件事：

**把 exact-order execution-side supporting evidence，从“分散在多个 local closure note 里”，推进到“exact-order execution bridge 本身也已具备 machine-readable minimal closure”。**

更具体地说：

1. 新增 `exact_order_execution_runtime_contract` selector
2. 在 `case_manifest.json` 中新增：
   - `exact_order_execution_runtime_contract.kind`
   - `exact_order_execution_runtime_contract.focus`
   - `exact_order_execution_runtime_contract.summary`
3. 在 `shadow_suite_manifest.json` 中新增：
   - `summary.exact_order_execution_runtime_contract_case_count`
   - `summary.exact_order_execution_runtime_contract_counts`
   - `summary.exact_order_execution_runtime_contract_focus_counts`
   - `cases[*].exact_order_execution_runtime_contract`

---

## 4. 本轮范围

### 4.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `exact_order_execution_runtime_contract` selector
   - 新增 exact-order execution-runtime per-case manifest builder
   - 新增 suite-level exact-order execution-runtime summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative exact-order execution-runtime contract assertions
   - 更新 suite summary contract
   - 新增 selector smoke
3. 文档回写
   - 本计划文档
   - `projects/engine_v2/docs/README.md`
   - `projects/engine_v2/README.md`
   - `docs/README.md`
   - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
   - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
   - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`

### 4.2 不做

1. 不新增新的 shadow case
2. 不改 execution / accounting 语义
3. 不把 `exact_order_cash_runtime_contract` 或 `exact_order_portfolio_runtime_contract` 改写成 execution-side family
4. 不重开 `Phase 4`
5. 不处理非 V2 文件

---

## 5. 计划收口的 execution family

本轮只把已经存在、且已经在 individual supporting notes 中闭环过的 14 条 case，收口成一层 broader exact-order execution-runtime contract family：

1. `legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence`
2. `legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence`
3. `legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence`
4. `legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence`
5. `legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence`
6. `legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence`
7. `legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence`
8. `legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence`
9. `legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence`
10. `legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence`
11. `legacy_next_open_trade_function_exact_order_volume_cap_hold_parity`
12. `legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence`
13. `legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity`
14. `legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence`

对应 focus 只分四类：

- `minimum_order_intent_runtime`
- `side_specific_limit_marketability`
- `pure_orderbook_price_path`
- `open_only_liquidity_guardrail`

---

## 6. 预期产物

### 6.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `exact_order_execution_runtime_contract` selector
   - 新增 per-case / suite-level contract summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 exact-order execution-runtime contract family tests
   - 新增 selector smoke

### 6.2 文档

1. 本计划文档
2. `projects/engine_v2/docs/README.md`
3. `projects/engine_v2/README.md`
4. `docs/README.md`
5. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`

---

## 7. 实施步骤

### Step 1 - 文档落盘与 contract gap 冻结

- 新建本轮计划文档
- 锁定范围为 exact-order execution-runtime contract closure

### Step 2 - 实现 selector 与 manifest contract

- 新增 `exact_order_execution_runtime_contract` selector
- 新增 case-level exact-order execution-runtime contract manifest
- 新增 suite-level exact-order execution-runtime summary

### Step 3 - 固化测试合同

- 补 representative per-case contract assertion
- 更新 suite summary contract
- 新增 selector smoke

### Step 4 - 验证与文档回写

- `py_compile`
- `tests/test_documentation_contracts.py`
- manual harness full-suite summary check
- manual selector smoke

### Step 5 - 单独提交

- 只提交本轮 V2 相关变更

---

## 8. 预期计数变化

本轮若完成，预期：

- fixed shadow suite 总 case 数保持 `117`
- `expected_parity = 52`
- `intentional_divergence = 65`
- 新增 `exact_order_execution_runtime_contract_case_count = 14`
- 新增 `exact_order_execution_runtime_contract_counts = { benign_parity: 2, divergence_only: 12 }`

---

## 9. 验证计划

至少执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q
```

再用 manual harness 覆盖：

1. `run_shadow_suite(engine_mode="v2_shadow")` summary contract
2. `main(["--case", "exact_order_execution_runtime_contract", "--engine", "v1"])` selector smoke

---

## 10. 完成判定

本轮完成必须同时满足：

1. `exact_order_execution_runtime_contract` selector 可用
2. `case_manifest.json` 已稳定输出 exact-order execution-runtime contract section
3. `shadow_suite_manifest.json` 已稳定输出 exact-order execution-runtime summary
4. fixed shadow 全量 summary 仍保持 `117 / 52 / 65 / unexpected_diff_total = 0`
5. 只提交本轮 V2 相关变更

---

## 11. 完成状态

- [x] Step 1 已完成：本轮实施文档已先落盘，并锁定为 exact-order execution-runtime contract closure
- [x] Step 2 已完成：`exact_order_execution_runtime_contract` selector 与 case/suite manifest contract 已落地
- [x] Step 3 已完成：representative per-case contract、suite summary contract 与 selector smoke 测试合同已补齐
- [x] Step 4 已完成：`py_compile`、`tests/test_documentation_contracts.py`、representative per-case manual checks、full-suite summary 与 selector smoke 均已验证
- [x] Step 5 已完成：仅提交本轮 V2 相关文件

---

## 12. 实际产出与验证结果

### 12.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `exact_order_execution_runtime_contract` selector
   - 新增 per-case `exact_order_execution_runtime_contract.kind / focus / summary`
   - 新增 suite-level：
     - `summary.exact_order_execution_runtime_contract_case_count`
     - `summary.exact_order_execution_runtime_contract_counts`
     - `summary.exact_order_execution_runtime_contract_focus_counts`
     - `cases[*].exact_order_execution_runtime_contract`
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative exact-order execution-runtime contract family assertion
   - 更新 `test_shadow_suite_manifest_summarizes_coverage_contract`
   - 新增 `test_cli_selector_supports_exact_order_execution_runtime_contract_group`

### 12.2 实际计数

本轮完成后，fixed shadow suite 计数保持：

- `case_count = 117`
- `expected_parity = 52`
- `intentional_divergence = 65`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

并且新增：

- `exact_order_execution_runtime_contract_case_count = 14`
- `exact_order_execution_runtime_contract_counts = { benign_parity: 2, divergence_only: 12 }`

### 12.3 实际验证

已执行并通过：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q
```

manual harness / direct script 验证已通过：

1. representative per-case contract checks
   - `legacy_next_open_hold` -> `not_applicable`
   - `legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence` -> `divergence_only / minimum_order_intent_runtime`
   - `legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence` -> `divergence_only / side_specific_limit_marketability`
   - `legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence` -> `divergence_only / pure_orderbook_price_path`
   - `legacy_next_open_trade_function_exact_order_volume_cap_hold_parity` -> `benign_parity / open_only_liquidity_guardrail`
   - `legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence` -> `divergence_only / open_only_liquidity_guardrail`
2. 全量 `run_shadow_suite(engine_mode="v2_shadow")`
   - `case_count = 117`
   - `expected_parity = 52`
   - `intentional_divergence = 65`
   - `unexpected_diff_total = 0`
   - `exact_order_execution_runtime_contract_case_count = 14`
   - `exact_order_execution_runtime_contract_counts = { benign_parity: 2, divergence_only: 12 }`
   - `exact_order_execution_runtime_contract_focus_counts = { minimum_order_intent_runtime: 2, side_specific_limit_marketability: 4, pure_orderbook_price_path: 4, open_only_liquidity_guardrail: 4 }`
3. `main(["--case", "exact_order_execution_runtime_contract", "--engine", "v1"])`
   - `case_count = 14`
   - `exact_order_execution_runtime_contract_case_count = 14`
   - `exact_order_execution_runtime_contract_counts = { benign_parity: 2, divergence_only: 12 }`

说明：

- 当前 Windows 环境下 pytest `tmp_path` setup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据。

---

## 13. 本轮结论

本轮完成后，replace-gate 已不再只能在以下四组 local closure note 之间做人工拼接：

- exact-order minimum order-intent runtime
- exact-order side-specific limit-marketability
- exact-order pure orderbook price-path
- exact-order open-only liquidity guardrail

而是能直接 machine-readably 判断：

- **exact-order hint bridge 本身是否也具备 broader execution-runtime minimal closure。**

这轮没有继续机械增加 case 数量，也没有改 engine runtime；它收口的是 execution-side 真实存在的一层 contract gap，而不是把四份旧 supporting note 简单换个总标题。
