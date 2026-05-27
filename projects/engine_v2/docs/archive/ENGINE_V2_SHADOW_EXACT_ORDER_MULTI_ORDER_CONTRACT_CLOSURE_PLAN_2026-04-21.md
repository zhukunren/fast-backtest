# Engine V2 Shadow Exact-Order Multi-Order Contract Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-21
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（exact-order generic multi-order cash/runtime closure）

---

## 1. 背景

此前两轮已经先后完成：

1. `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
2. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`

这两轮分别把：

- cash-runtime family
- 更一般 runtime / portfolio family

都收口成了 machine-readable contract surface。

但 `projects/engine_v2/docs/ENGINE_V2_SHADOW_NEXT_HIGH_ROI_BLIND_SPOT_SELECTION_PLAN_2026-04-20.md` 里排第 2 的那条主线：

- `exact-order generic multi-order cash/runtime closure`

到当前仍未被正式收口成独立合同边界。

当前已经存在的 exact-order generic multi-order supporting evidence 是：

1. `legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity`
2. `legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence`

它们已经证明：

- legacy `trade_function(df)` exact-order bridge 可以把 generic multi-order cash-chain partial-fill parity 接回 runtime
- legacy `trade_function(df)` exact-order bridge 也可以把 same-day funding-chain divergence 接回 runtime

但这些证据当前仍主要散落在：

- case id
- `portfolio_policy_mode = signal_passthrough`
- `requested_quantity_count / requested_order_sequence_count`
- tests / docs 文字

而不是 manifest 可直接消费的 exact-order multi-order contract family。

---

## 2. 本轮目标

本轮目标不是新增 engine 行为，而是把**已有 exact-order generic multi-order evidence**收口成 machine-readable contract surface：

1. 新增 `exact_order_multi_order_contract` selector
2. 在 case manifest 中显式暴露 `exact_order_multi_order_contract`
3. 在 suite manifest 中汇总 exact-order multi-order contract family
4. 固定当前最小 closure：
   - `exact_order_multi_order_contract_case_count = 2`
   - `benign_parity = 1`
   - `divergence_then_convergence = 1`

对应 focus：

1. `same_day_cash_chain_partial_fill = 1`
2. `same_day_multi_order_funding_chain = 1`

---

## 3. 为什么这轮值得单独做

### 3.1 为什么现有边界本身就不对

当前边界不对，不是因为这两条 case 不存在，而是因为它们仍然“埋”在更大的 portfolio-runtime family 里：

1. `portfolio_runtime_contract` 已经覆盖了它们
2. 但 `portfolio_runtime_contract` 关注的是更一般 portfolio family
3. 它不能直接回答：
   - exact-order generic multi-order bridge 自己是否已有 benign parity + divergence 最小闭环
   - exact-order bridge 在 generic multi-order cash/runtime 上到底已经冻结了哪些合同

因此，如果不把这两条 supporting evidence 单独收口，replace-gate 仍很难直接读出：

- “exact-order generic multi-order”这条 supporting line 是否已经具备最小 closure

### 3.2 为什么这轮不是重复 portfolio runtime contract

因为本轮强调的不是一般 portfolio family，而是**exact-order bridge 的 generic multi-order contract**：

- 这条线的核心不是 cash-chain / funding-chain 本身
- 而是 `legacy trade_function -> signal hints -> exact-order passthrough -> runtime` 这条桥

换句话说：

- 上一轮回答的是“更一般 portfolio family 已被 machine-readable 收口了吗？”
- 本轮回答的是“exact-order generic multi-order bridge 本身，是否也已经有最小 closure 了？”

---

## 4. 本轮范围

### 4.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `exact_order_multi_order_contract` selector
   - 新增 per-case exact-order multi-order contract manifest
   - 新增 suite-level exact-order multi-order contract summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative contract checks
   - 新增 suite summary checks
   - 新增 selector smoke
3. 文档回写
   - 本轮计划文档
   - README / assessment / next-step / standalone plan

### 4.2 不做

1. 不新增 exact-order case
2. 不调整 runtime / accounting 语义
3. 不把 exact-order family 再扩到更大 contract map
4. 不处理非 V2 文件
5. 不重开 `Phase 4`

---

## 5. 实施步骤

### Step 1 - 文档落盘

- 新建本轮实施文档
- 锁定范围为 exact-order generic multi-order contract closure

### Step 2 - 实现 contract surface

- 新增 `--case exact_order_multi_order_contract`
- `case_manifest.json` 增加 `exact_order_multi_order_contract`
- `shadow_suite_manifest.json` 增加 `exact_order_multi_order_contract_*`

### Step 3 - 固化测试合同

- representative case checks
- suite summary checks
- selector smoke

### Step 4 - 验证与回写

- `py_compile`
- 文档合同测试
- manual harness
- 回填结果

### Step 5 - 单独提交

- 仅提交本轮 V2 变更

---

## 6. 验证计划

至少执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python tests/test_documentation_contracts.py
```

再用 manual harness 覆盖：

1. representative case-manifest checks
2. full `112-case` suite summary checks
3. `main(["--case", "exact_order_multi_order_contract", ...])` selector smoke

---

## 7. 完成判定

本轮完成必须同时满足：

1. `exact_order_multi_order_contract` selector 可用
2. case manifest 已显式冻结 `exact_order_multi_order_contract`
3. suite manifest 已显式冻结 exact-order multi-order contract summary
4. 文档已回写
5. 本轮 V2 变更已单独提交

---

## 8. 实施进度

- [x] Step 1 已完成：本轮实施文档已落盘
- [x] Step 2 已完成：exact-order multi-order contract selector 与 case/suite manifest 汇总已落地
- [x] Step 3 已完成：contract closure tests / manual harness 合同已补齐
- [x] Step 4 已完成：已完成 `py_compile + docs contracts + manual harness` 验证，并已回写文档
- [ ] Step 5 未完成：等待本轮 V2 变更统一提交

---

## 9. 完成后回填区

- 实际实现文件：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
  - `projects/engine_v2/tests/test_cli_shadow.py`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_MULTI_ORDER_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
  - `projects/engine_v2/docs/README.md`
  - `projects/engine_v2/README.md`
  - `docs/README.md`
  - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- 实际新增 selector：
  - `exact_order_multi_order_contract`
- 实际新增 manifest 字段：
  - `case_manifest.json -> exact_order_multi_order_contract.kind / focus / summary`
  - `shadow_suite_manifest.json -> summary.exact_order_multi_order_contract_case_count`
  - `shadow_suite_manifest.json -> summary.exact_order_multi_order_contract_counts`
  - `shadow_suite_manifest.json -> summary.exact_order_multi_order_contract_focus_counts`
  - `shadow_suite_manifest.json -> cases[*].exact_order_multi_order_contract`
- 实际 contract summary：
  - `exact_order_multi_order_contract_case_count = 2`
  - `benign_parity = 1`
  - `divergence_then_convergence = 1`
  - focus counts：
    - `same_day_cash_chain_partial_fill = 1`
    - `same_day_multi_order_funding_chain = 1`
- 实际验证结果：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python tests/test_documentation_contracts.py` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - representative case-manifest checks（`not_applicable / benign_parity / divergence_then_convergence`）
    - 全量 `112-case` `run_shadow_suite(engine_mode="v2_shadow")` exact-order multi-order summary 验证
    - `main(["--case", "exact_order_multi_order_contract", "--engine", "v1"])` selector smoke
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
- 风险与遗留项：
  - 本轮只把已有 exact-order generic multi-order supporting evidence 收口成 machine-readable contract surface，并未新增新的 exact-order blind spot case
  - `exact_order_multi_order_contract` selector 当前只覆盖 2 条 generic multi-order exact-order cases，不包含 broader exact-order same-day proceeds / settlement / liquidity family
  - Windows 下 pytest 临时目录清理问题仍未处理；当前不影响 repo-local shadow contract 正确性，但会继续影响常规 pytest 收尾体验
