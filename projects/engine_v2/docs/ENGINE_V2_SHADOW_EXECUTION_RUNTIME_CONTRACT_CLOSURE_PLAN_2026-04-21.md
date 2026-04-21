# Engine V2 Shadow Execution-Runtime Contract Closure Plan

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

并且当前相邻的 machine-readable contract surface 已经包括：

1. `cash_runtime_contract`
2. `portfolio_runtime_contract`
3. `exact_order_cash_runtime_contract`
4. `exact_order_portfolio_runtime_contract`
5. `exact_order_execution_runtime_contract`
6. `exact_order_bridge_contract`
7. `exact_order_multi_order_contract`

但 broader execution-side 仍缺一层直接可读的 contract surface。

当前 execution evidence 虽然已经大量存在，并且已经覆盖：

- execution guardrails
- order-type / TIF runtime
- side-specific limit marketability
- pure orderbook price path
- open-only liquidity guardrail

但 manifest 还不能直接回答：

- **broader execution-runtime family 本身，是否已经具备 minimal closure。**

---

## 2. 为什么现有边界本身就不对

问题不在于 execution evidence 不足，而在于 **execution-side 的 machine-readable 边界仍停留在碎片化状态。**

### 2.1 cash / portfolio 已有 broad contract，execution 却还停在 scattered evidence

当前 replace-gate 已能直接读取：

- `cash_runtime_contract`
- `portfolio_runtime_contract`

这意味着：

- cash-side 的 broader runtime family 已经有统一边界
- portfolio-side 的 broader runtime family 已经有统一边界

但 execution-side 仍没有对应的 `execution_runtime_contract`。

这会形成结构性不对称：

- cash / portfolio 可以 direct-read
- execution 仍要靠多份 supporting note 和局部 selector 人工拼接

### 2.2 `exact_order_execution_runtime_contract` 已存在，反而更暴露 broader execution boundary 的缺口

当前机器已经可以直接回答：

- `exact_order_execution_runtime_contract`

但这层回答的是：

- exact-order hint bridge 在 execution-side 是否闭环

它并不回答：

- broader execution runtime family 本身是否闭环

也就是说：

- narrower exact-order execution surface 已 machine-readable
- broader execution runtime family 却仍不是 machine-readable

这说明当前边界停错了层级。

### 2.3 execution evidence 实际已经横跨多个 family，但现在仍只能靠文档叙事来总括

当前 execution-side evidence 实际已经横跨：

1. execution guardrails
2. minimum order-intent runtime
3. side-specific limit marketability
4. pure orderbook price path
5. open-only liquidity guardrail

如果此时停下，replace-gate 仍需要人工记忆：

- 哪些 execution cases 属于 benign parity
- 哪些属于 intentional divergence
- 哪些 focus 已有最小 closure

所以现有边界不对的根因，不是没有证据，而是 **还没有把 broader execution runtime 这层 boundary 单独冻结出来。**

---

## 3. 本轮目标

本轮只做一件事：

**把当前已存在的 broader execution-side evidence，收口成一个 machine-readable `execution_runtime_contract` surface。**

更具体地说：

1. 新增 `execution_runtime_contract` selector
2. 在 `case_manifest.json` 中新增：
   - `execution_runtime_contract.kind`
   - `execution_runtime_contract.focus`
   - `execution_runtime_contract.summary`
3. 在 `shadow_suite_manifest.json` 中新增：
   - `summary.execution_runtime_contract_case_count`
   - `summary.execution_runtime_contract_counts`
   - `summary.execution_runtime_contract_focus_counts`
   - `cases[*].execution_runtime_contract`

---

## 4. 本轮范围

### 4.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `execution_runtime_contract` selector
   - 新增 broader execution per-case manifest builder
   - 新增 suite-level broader execution summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative execution-runtime contract assertions
   - 更新 suite summary contract
   - 新增 selector smoke
3. 文档回写
   - 本计划文档
   - `projects/engine_v2/docs/README.md`
   - `projects/engine_v2/README.md`
   - `docs/README.md`
   - `docs/validation/pydantic.md`
   - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
   - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
   - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`

### 4.2 不做

1. 不新增新的 shadow case
2. 不改 execution / accounting / queue 语义
3. 不重开 `Phase 4`
4. 不把 `ledger.cash` 提升为 suite-wide expected-parity 合同
5. 不处理非 V2 文件

---

## 5. 计划收口的 broader execution-runtime family

本轮只把已经存在、且已经分散冻结在多条 supporting line 中的 execution-side evidence，收口成一层 broader execution-runtime family。

本轮 focus 暂定为六类：

1. `shared_bar_liquidity_queue`
2. `sell_side_position_limit_guardrail`
3. `minimum_order_intent_runtime`
4. `side_specific_limit_marketability`
5. `pure_orderbook_price_path`
6. `open_only_liquidity_guardrail`

当前预期收口范围：

- `shared_bar_liquidity_queue`：1 条 case
- `sell_side_position_limit_guardrail`：1 条 case
- `minimum_order_intent_runtime`：6 条 case
- `side_specific_limit_marketability`：10 条 case
- `pure_orderbook_price_path`：12 条 case
- `open_only_liquidity_guardrail`：12 条 case

总 unique case 数预期为：

- `42`

预期 kind 分布为：

- `benign_parity = 4`
- `divergence_only = 38`

---

## 6. 预期产物

### 6.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `execution_runtime_contract` selector
   - 新增 per-case / suite-level contract summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 execution-runtime contract family tests
   - 新增 selector smoke

### 6.2 文档

1. 本计划文档
2. `projects/engine_v2/docs/README.md`
3. `projects/engine_v2/README.md`
4. `docs/README.md`
5. `docs/validation/pydantic.md`
6. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`

---

## 7. 实施步骤

### Step 1 - 文档落盘与 gap 冻结

- 新建本轮计划文档
- 锁定范围为 broader execution-runtime contract closure

### Step 2 - 实现 selector 与 manifest contract

- 新增 `execution_runtime_contract` selector
- 新增 case-level execution-runtime contract manifest
- 新增 suite-level execution-runtime contract summary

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

- [x] 已新增 `execution_runtime_contract` selector
- [x] 已在 `case_manifest.json` 中稳定输出 `execution_runtime_contract.kind / focus / summary`
- [x] 已在 `shadow_suite_manifest.json` 中稳定输出：
  - `summary.execution_runtime_contract_case_count`
  - `summary.execution_runtime_contract_counts`
  - `summary.execution_runtime_contract_focus_counts`
  - `cases[*].execution_runtime_contract`
- [x] 已补 representative case-level / suite-level / selector smoke 合同测试
- [x] 已同步回写索引、replace-gate assessment 与 standalone 规划文档
- [x] 已按本轮范围完成验证并完成单独提交落盘

---

## 12. 实际产出与验证结果

### 12.1 代码产出

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `execution_runtime_contract` selector
   - 新增 `EXECUTION_RUNTIME_CONTRACT_FOCUS_BY_CASE_ID`
   - 新增 `EXECUTION_RUNTIME_CONTRACT_SUMMARY_BY_FOCUS`
   - 新增 `_case_belongs_to_execution_runtime_contract(...)`
   - 新增 `_build_case_execution_runtime_contract_manifest(...)`
   - `case_manifest.json` 现可直接输出 broader execution-runtime contract section
   - `shadow_suite_manifest.json` 现可直接输出 broader execution-runtime summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative execution-runtime contract family assertions
   - 更新 suite summary contract
   - 新增 `execution_runtime_contract` selector smoke

### 12.2 实际验证结果

- `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
- `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> 通过（`3 passed`）
- manual harness / direct validation -> 通过，已覆盖：
  - 全量 `117-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证：
    - `expected_parity = 52`
    - `intentional_divergence = 65`
    - `unexpected_diff_total = 0`
    - `execution_runtime_contract_case_count = 42`
    - `execution_runtime_contract_counts = { benign_parity: 4, divergence_only: 38 }`
    - `execution_runtime_contract_focus_counts = { minimum_order_intent_runtime: 6, open_only_liquidity_guardrail: 12, pure_orderbook_price_path: 12, sell_side_position_limit_guardrail: 1, shared_bar_liquidity_queue: 1, side_specific_limit_marketability: 10 }`
  - `main(["--case", "execution_runtime_contract", "--engine", "v1"])` selector smoke：
    - `case_count = 42`
    - `execution_runtime_contract_case_count = 42`
    - `execution_runtime_contract_counts = { benign_parity: 4, divergence_only: 38 }`
- 当前 Windows 环境下 pytest `tmp_path` setup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据

---

## 13. 本轮结论

本轮完成后：

1. fixed shadow suite 总 case 数仍保持 `117`
2. `expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0` 维持不变
3. execution guardrails、order-type / TIF、side-specific limit-marketability、pure orderbook price-path 与 open-only liquidity 现已被统一收口成更高层的 `execution_runtime_contract`
4. replace-gate 不再需要跨多条 execution local note 人工拼接 broader maturity judgment，而是可以直接 machine-readably 判断：broader execution-runtime family 本身是否已经具备 minimal closure
5. 这也再次说明现有边界之前之所以不对，不是因为 execution evidence 不存在，而是因为 contract surface 只停在多条 supporting line 与 narrower exact-order execution surface，没有把真正服务 replace-gate 的 higher-level execution boundary 独立冻结出来

---

## 8. 预期计数变化

本轮若完成，预期：

- fixed shadow suite 总 case 数保持 `117`
- `expected_parity = 52`
- `intentional_divergence = 65`
- 新增 `execution_runtime_contract_case_count = 42`
- 新增 `execution_runtime_contract_counts = { benign_parity: 4, divergence_only: 38 }`
- 新增 `execution_runtime_contract_focus_counts = { minimum_order_intent_runtime: 6, open_only_liquidity_guardrail: 12, pure_orderbook_price_path: 12, sell_side_position_limit_guardrail: 1, shared_bar_liquidity_queue: 1, side_specific_limit_marketability: 10 }`

---

## 9. 验证计划

至少执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q
```

再用 manual harness 覆盖：

1. `run_shadow_suite(engine_mode="v2_shadow")` summary contract
2. `main(["--case", "execution_runtime_contract", "--engine", "v1"])` selector smoke

---

## 10. 完成判定

本轮完成必须同时满足：

1. `execution_runtime_contract` selector 可用
2. `case_manifest.json` 已稳定输出 execution-runtime contract section
3. `shadow_suite_manifest.json` 已稳定输出 execution-runtime summary
4. fixed shadow 全量 summary 仍保持 `117 / 52 / 65 / unexpected_diff_total = 0`
5. 只提交本轮 V2 相关变更
