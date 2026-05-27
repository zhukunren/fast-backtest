# Engine V2 Shadow Exact-Order Bridge Contract Closure Plan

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
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_EXECUTION_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
   - broader exact-order execution-runtime bridge family 收口成 machine-readable contract surface

但这也暴露出一个新的更高层 contract gap：

- cash-side 的 exact-order bridge 已 machine-readable；
- portfolio-side 的 exact-order bridge 已 machine-readable；
- execution-side 的 exact-order bridge 已 machine-readable；
- **manifest 还不能直接回答：exact-order hint bridge 本身，是否已经具备跨 cash / portfolio / execution 三面的 broader minimal closure。**

---

## 2. 为什么现有边界本身就不对

问题不在于“exact-order bridge 没有证据”，而在于 **当前 machine-readable 边界仍把 exact-order hint bridge 切成了三块相邻 surface。**

### 2.1 三个子 surface 各自成立，不等于 broader exact-order hint bridge 已能被 machine-readably 判断

当前机器已经可以直接回答：

- `exact_order_cash_runtime_contract`
- `exact_order_portfolio_runtime_contract`
- `exact_order_execution_runtime_contract`

但它回答的是：

- “cash-side 是否闭环”
- “portfolio-side 是否闭环”
- “execution-side 是否闭环”

却还不能直接回答：

- “exact-order hint bridge 作为一条完整 bridge，本身是否已具备更一般 minimal closure”。

### 2.2 replace-gate 现在仍需要跨多个 selector 人工拼接 exact-order bridge 成熟度

如果现在停下，replace-gate 的判断仍然需要人工做三段拼接：

1. cash-runtime bridge 看 `exact_order_cash_runtime_contract`
2. portfolio-runtime bridge 看 `exact_order_portfolio_runtime_contract`
3. execution-runtime bridge 看 `exact_order_execution_runtime_contract`

这意味着：

- 子面已经 machine-readable
- bridge 总体成熟度却还不是 machine-readable

所以它仍然缺一层真正服务于 replace-gate 的 contract surface。

### 2.3 `exact_order_multi_order_contract` 仍然是局部 bridge，不足以替代 broader exact-order bridge summary

当前 `exact_order_multi_order_contract` 虽然也是 machine-readable，
但它只回答：

- generic multi-order 这条 exact-order 子桥是否具备最小闭环

它不能替代更高层问题：

- exact-order hint bridge 全面跨过了 cash / portfolio / execution 三面没有

所以如果现在停下，就仍会出现一个错位：

- lower-level subfamily 与 specific bridge 已经能 direct-read
- broader exact-order hint bridge 却仍只能靠文档叙事来总括

这就是现有边界本身不对的地方。

---

## 3. 本轮目标

本轮只做一件事：

**把 exact-order cash / portfolio / execution 三个已 machine-readable 的相邻 surface，再向上收口成一个 broader exact-order hint bridge contract surface。**

更具体地说：

1. 新增 `exact_order_bridge_contract` selector
2. 在 `case_manifest.json` 中新增：
   - `exact_order_bridge_contract.kind`
   - `exact_order_bridge_contract.focus`
   - `exact_order_bridge_contract.summary`
3. 在 `shadow_suite_manifest.json` 中新增：
   - `summary.exact_order_bridge_contract_case_count`
   - `summary.exact_order_bridge_contract_counts`
   - `summary.exact_order_bridge_contract_focus_counts`
   - `cases[*].exact_order_bridge_contract`

---

## 4. 本轮范围

### 4.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `exact_order_bridge_contract` selector
   - 新增 exact-order broader bridge per-case manifest builder
   - 新增 suite-level exact-order broader bridge summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative exact-order bridge contract assertions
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
3. 不重写已有 `exact_order_cash_runtime_contract` / `exact_order_portfolio_runtime_contract` / `exact_order_execution_runtime_contract`
4. 不重开 `Phase 4`
5. 不处理非 V2 文件

---

## 5. 计划收口的 broader exact-order bridge family

本轮只把已经存在、且已经被 lower-level exact-order contract surface 收口过的 case，再向上收口成一层 broader exact-order bridge family。

范围为以下 union：

- `exact_order_cash_runtime_contract` 的 9 条 case
- `exact_order_portfolio_runtime_contract` 的 4 条 case
- `exact_order_execution_runtime_contract` 的 14 条 case

总 unique case 数预期为：

- `27`

本轮 `focus` 只分三类：

- `cash_runtime_bridge`
- `portfolio_runtime_bridge`
- `execution_runtime_bridge`

---

## 6. 预期产物

### 6.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `exact_order_bridge_contract` selector
   - 新增 per-case / suite-level contract summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 exact-order bridge contract family tests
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
- 锁定范围为 broader exact-order bridge contract closure

### Step 2 - 实现 selector 与 manifest contract

- 新增 `exact_order_bridge_contract` selector
- 新增 case-level exact-order bridge contract manifest
- 新增 suite-level exact-order bridge summary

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

## 11. 完成状态

- [x] 已新增 `exact_order_bridge_contract` selector
- [x] 已在 `case_manifest.json` 中稳定输出 `exact_order_bridge_contract.kind / focus / summary`
- [x] 已在 `shadow_suite_manifest.json` 中稳定输出：
  - `summary.exact_order_bridge_contract_case_count`
  - `summary.exact_order_bridge_contract_counts`
  - `summary.exact_order_bridge_contract_focus_counts`
  - `cases[*].exact_order_bridge_contract`
- [x] 已补 representative case-level / suite-level / selector smoke 合同测试
- [x] 已同步回写索引、replace-gate assessment 与 standalone 规划文档
- [x] 已按本轮范围完成验证与提交准备

---

## 12. 实际产出与验证结果

### 12.1 代码产出

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `exact_order_bridge_contract` selector
   - 新增 `EXACT_ORDER_BRIDGE_SUMMARY_BY_FOCUS`
   - 新增 `_case_belongs_to_exact_order_bridge_contract(...)`
   - 新增 `_build_case_exact_order_bridge_contract_manifest(...)`
   - `case_manifest.json` 现可直接输出 broader exact-order bridge contract section
   - `shadow_suite_manifest.json` 现可直接输出 broader exact-order bridge summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative exact-order bridge contract family assertions
   - 更新 suite summary contract
   - 新增 `exact_order_bridge_contract` selector smoke

### 12.2 实际验证结果

- `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
- `python -m pytest tests/test_documentation_contracts.py -q` -> 通过（`3 passed`）
- manual harness / direct validation -> 通过，已覆盖：
  - representative per-case contract checks：
    - `legacy_next_open_hold` -> `not_applicable / not_applicable`
    - `legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity` -> `benign_parity / cash_runtime_bridge`
    - `legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity` -> `benign_parity / portfolio_runtime_bridge`
    - `legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence` -> `divergence_only / execution_runtime_bridge`
    - `legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence` -> `divergence_then_convergence / cash_runtime_bridge`
    - `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence` -> `divergence_then_convergence / portfolio_runtime_bridge`
  - 全量 `117-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证：
    - `expected_parity = 52`
    - `intentional_divergence = 65`
    - `unexpected_diff_total = 0`
    - `exact_order_bridge_contract_case_count = 27`
    - `exact_order_bridge_contract_counts = { benign_parity: 5, divergence_only: 14, divergence_then_convergence: 8 }`
    - `exact_order_bridge_contract_focus_counts = { cash_runtime_bridge: 9, execution_runtime_bridge: 14, portfolio_runtime_bridge: 4 }`
  - `main(["--case", "exact_order_bridge_contract", "--engine", "v1"])` selector smoke：
    - `case_count = 27`
    - `exact_order_bridge_contract_case_count = 27`
    - `exact_order_bridge_contract_counts = { benign_parity: 5, divergence_only: 14, divergence_then_convergence: 8 }`
- 当前 Windows 环境下 pytest `tmp_path` setup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据

---

## 13. 本轮结论

本轮完成后：

1. fixed shadow suite 总 case 数仍保持 `117`
2. `expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0` 维持不变
3. `exact_order_cash_runtime_contract`、`exact_order_portfolio_runtime_contract`、`exact_order_execution_runtime_contract` 三个相邻 surface 现已被进一步收口成更高层的 `exact_order_bridge_contract`
4. replace-gate 不再需要跨三个 exact-order selector 人工拼接 broader maturity judgment，而是可以直接 machine-readably 判断：exact-order hint bridge 本身是否已经具备 broader minimal closure
5. 这也再次说明现有边界之前之所以不对，不是因为 evidence 不存在，而是因为 contract surface 停在了三个相邻子面，没有把真正要服务 replace-gate 的 higher-level bridge boundary 独立冻结出来

---

## 8. 预期计数变化

本轮若完成，预期：

- fixed shadow suite 总 case 数保持 `117`
- `expected_parity = 52`
- `intentional_divergence = 65`
- 新增 `exact_order_bridge_contract_case_count = 27`
- 新增 `exact_order_bridge_contract_counts = { benign_parity: 5, divergence_only: 14, divergence_then_convergence: 8 }`

---

## 9. 验证计划

至少执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q
```

再用 manual harness 覆盖：

1. `run_shadow_suite(engine_mode="v2_shadow")` summary contract
2. `main(["--case", "exact_order_bridge_contract", "--engine", "v1"])` selector smoke

---

## 10. 完成判定

本轮完成必须同时满足：

1. `exact_order_bridge_contract` selector 可用
2. `case_manifest.json` 已稳定输出 exact-order bridge contract section
3. `shadow_suite_manifest.json` 已稳定输出 exact-order bridge summary
4. fixed shadow 全量 summary 仍保持 `117 / 52 / 65 / unexpected_diff_total = 0`
5. 只提交本轮 V2 相关变更
