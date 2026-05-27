# Engine V2 Shadow Exact-Order Portfolio-Runtime Contract Closure Plan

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

1. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
   - 更一般 portfolio-runtime family 收口成 machine-readable contract surface
2. `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_MULTI_ORDER_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
   - exact-order generic multi-order bridge 收口成最小 machine-readable closure
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_RANK_COMPETITION_PARITY_PLAN_2026-04-17.md`
   - exact-order candidate-filter benign parity 已冻结
4. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_TOPN_FUNDING_CHAIN_PLAN_2026-04-21.md`
   - exact-order top_n later-buy funding continuity 已冻结
5. `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
   - broader exact-order cash-runtime bridge family 也已收口成 machine-readable contract surface

但这也暴露出一个新的 portfolio-side contract gap：

- broad `portfolio_runtime_contract` 已 machine-readable；
- narrow `exact_order_multi_order_contract` 已 machine-readable；
- **可 exact-order hint bridge 更一般的 portfolio-runtime family 仍然只散落在 individual cases 里，manifest 还不能直接回答这条桥本身是否已经具备 portfolio-runtime minimal closure。**

---

## 2. 为什么现有边界本身就不对

问题不在于“exact-order line 没有 portfolio-runtime evidence”，而在于 **当前 machine-readable 边界仍把 exact-order portfolio-runtime bridge 切裂了**。

### 2.1 broad `portfolio_runtime_contract` 会把 exact-order bridge 判断淹没在 mixed input family 里

当前 `portfolio_runtime_contract` selector 已能回答：

- multi-order cash-chain partial-fill 是否 benign parity；
- rank-competition candidate filtering 是否 benign parity；
- same-day funding-chain continuity 是否 divergence-then-convergence；
- top_n same-day funding-chain continuity 是否 divergence-then-convergence。

但它混合了：

- fixed-order base family；
- non-exact legacy trade-function adapter path；
- exact-order hint bridge family。

所以它回答的是：

- “更一般 portfolio-runtime family 是否已被 machine-readably 收口”

却还不能直接回答：

- “exact-order hint bridge 本身是否也已具备同等级的 portfolio-runtime closure”。

### 2.2 `exact_order_multi_order_contract` 只覆盖 generic multi-order，不能代表 broader exact-order portfolio-runtime family

当前 `exact_order_multi_order_contract` 只覆盖：

1. `legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity`
2. `legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence`

它回答的是：

- exact-order generic multi-order bridge 是否具备 `1 条 benign parity + 1 条 divergence_then_convergence` 的最小闭环。

但它并不覆盖：

- exact-order rank-competition candidate filtering；
- exact-order top_n same-day funding-chain continuity。

因此如果现在停下，replace-gate 很容易给出一个过强判断：

- “既然 exact-order generic multi-order 已闭环，那 exact-order broader portfolio-runtime family 也差不多闭环了。”

这其实是不成立的，因为后者明显更广。

### 2.3 当前 manifest 还不能直接区分“exact-order portfolio-runtime 已闭环”与“只是在 broader family 与局部 case 上各自成立”

现在 manifest 能直接给出：

- `portfolio_runtime_contract_*`
- `exact_order_multi_order_contract_*`

但还不能直接给出：

- `exact_order_portfolio_runtime_contract_*`

这会造成一个明显错位：

- 文档叙事已经知道 exact-order line 既有 generic multi-order evidence，也有 rank/top_n supporting evidence；
- 机器可读 contract 却还不能把这条 bridge 自己的 broader portfolio-runtime 边界单独拉出来。

所以现有边界本身就不对，不是因为 case 数量不够，而是因为：

- **broad portfolio-runtime family**
- **exact-order generic multi-order bridge**

这两层之间，仍缺一个 **exact-order broader portfolio-runtime bridge family** 的 machine-readable contract surface。

---

## 3. 本轮目标

本轮只做一件事：

**把 exact-order portfolio-runtime supporting evidence，从“散落在 broader portfolio-runtime family 与 exact-order individual cases 里”，推进到“exact-order portfolio-runtime bridge 本身也已具备 machine-readable minimal closure”。**

更具体地说：

1. 新增 `exact_order_portfolio_runtime_contract` selector
2. 在 `case_manifest.json` 中新增：
   - `exact_order_portfolio_runtime_contract.kind`
   - `exact_order_portfolio_runtime_contract.focus`
   - `exact_order_portfolio_runtime_contract.summary`
3. 在 `shadow_suite_manifest.json` 中新增：
   - `summary.exact_order_portfolio_runtime_contract_case_count`
   - `summary.exact_order_portfolio_runtime_contract_counts`
   - `summary.exact_order_portfolio_runtime_contract_focus_counts`
   - `cases[*].exact_order_portfolio_runtime_contract`

---

## 4. 本轮范围

### 4.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `exact_order_portfolio_runtime_contract` selector
   - 新增 exact-order portfolio-runtime per-case manifest builder
   - 新增 suite-level exact-order portfolio-runtime summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative exact-order portfolio-runtime contract assertions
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
3. 不把 `portfolio_runtime_contract` 改写为 exact-order-only family
4. 不扩大 `exact_order_multi_order_contract` 到 broader exact-order portfolio contract
5. 不处理非 V2 文件
6. 不重开 `Phase 4`

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `exact_order_portfolio_runtime_contract` selector
   - 新增 per-case / suite-level contract summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 exact-order portfolio-runtime contract family tests
   - 新增 selector smoke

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

### Step 1 - 文档落盘与 contract gap 冻结

- 新建本轮计划文档
- 锁定范围为 exact-order portfolio-runtime contract closure

### Step 2 - 实现 selector 与 manifest contract

- 新增 `exact_order_portfolio_runtime_contract` selector
- 新增 case-level exact-order portfolio-runtime contract manifest
- 新增 suite-level exact-order portfolio-runtime summary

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

## 7. 预期计数变化

本轮若完成，预期：

- fixed shadow suite 总 case 数保持 `117`
- `expected_parity = 52`
- `intentional_divergence = 65`
- 新增 `exact_order_portfolio_runtime_contract_case_count = 4`
- 新增 `exact_order_portfolio_runtime_contract_counts = { benign_parity: 2, divergence_then_convergence: 2 }`

---

## 8. 验证计划

至少执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q
```

再用 manual harness 覆盖：

1. `run_shadow_suite(engine_mode="v2_shadow")` summary contract
2. `main(["--case", "exact_order_portfolio_runtime_contract", "--engine", "v1"])` selector smoke

---

## 9. 完成判定

本轮完成必须同时满足：

1. `exact_order_portfolio_runtime_contract` selector 可用
2. `case_manifest.json` 已稳定输出 exact-order portfolio-runtime contract section
3. `shadow_suite_manifest.json` 已稳定输出 exact-order portfolio-runtime summary
4. fixed shadow 全量 summary 仍保持 `117 / 52 / 65 / unexpected_diff_total = 0`
5. 只提交本轮 V2 相关变更

---

## 10. 完成状态

- [x] Step 1 已完成：本轮实施文档已先落盘，并锁定为 exact-order portfolio-runtime contract closure
- [x] Step 2 已完成：`exact_order_portfolio_runtime_contract` selector 与 case/suite manifest contract 已落地
- [x] Step 3 已完成：representative per-case contract、suite summary contract 与 selector smoke 测试合同已补齐
- [x] Step 4 已完成：`py_compile`、`tests/test_documentation_contracts.py`、full-suite summary 与 selector smoke 均已验证
- [x] Step 5 已完成：仅提交本轮 V2 相关文件

---

## 11. 实际产出与验证结果

### 11.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `exact_order_portfolio_runtime_contract` selector
   - 新增 per-case `exact_order_portfolio_runtime_contract.kind / focus / summary`
   - 新增 suite-level：
     - `summary.exact_order_portfolio_runtime_contract_case_count`
     - `summary.exact_order_portfolio_runtime_contract_counts`
     - `summary.exact_order_portfolio_runtime_contract_focus_counts`
     - `cases[*].exact_order_portfolio_runtime_contract`
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative exact-order portfolio-runtime contract family assertion
   - 更新 `test_shadow_suite_manifest_summarizes_coverage_contract`
   - 新增 `test_cli_selector_supports_exact_order_portfolio_runtime_contract_group`

### 11.2 实际计数

本轮完成后，fixed shadow suite 计数保持：

- `case_count = 117`
- `expected_parity = 52`
- `intentional_divergence = 65`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

并且新增：

- `exact_order_portfolio_runtime_contract_case_count = 4`
- `exact_order_portfolio_runtime_contract_counts = { benign_parity: 2, divergence_then_convergence: 2 }`

### 11.3 实际验证

已执行并通过：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q
```

manual harness 验证已通过：

1. 全量 `run_shadow_suite(engine_mode="v2_shadow")`
   - `case_count = 117`
   - `expected_parity = 52`
   - `intentional_divergence = 65`
   - `unexpected_diff_total = 0`
   - `exact_order_portfolio_runtime_contract_case_count = 4`
   - `exact_order_portfolio_runtime_contract_counts = { benign_parity: 2, divergence_then_convergence: 2 }`
2. `main(["--case", "exact_order_portfolio_runtime_contract", "--engine", "v1"])`
   - `case_count = 4`
   - `exact_order_portfolio_runtime_contract_case_count = 4`
   - `exact_order_portfolio_runtime_contract_counts = { benign_parity: 2, divergence_then_convergence: 2 }`

---

## 12. 本轮结论

本轮完成后，replace-gate 已不再只能在：

- broad `portfolio_runtime_contract`
- narrow `exact_order_multi_order_contract`

这两个相邻 surface 之间做间接推断，而是能直接 machine-readably 判断：

- **exact-order hint bridge 本身是否也具备 broader portfolio-runtime minimal closure。**

这轮没有继续机械增加 case 数量，也没有改 engine runtime；它收口的是 broad portfolio family 与 narrow multi-order family 之间真实存在的一层 exact-order bridge contract gap，而不是表面上的 selector 命名补丁。
