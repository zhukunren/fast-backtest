# Engine V2 Shadow Legacy Trade-Function Exact-Order TopN Funding-Chain Plan

**文档状态**: completed
**创建日期**: 2026-04-21
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

截至当前 `116-case` 阶段：

- `case_count = 116`
- `expected_parity = 52`
- `intentional_divergence = 64`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

并且当前已完成的相邻 supporting line，已经分别证明了：

1. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
   - portfolio-runtime family 已能 machine-readably 区分 `same_day_cash_chain_partial_fill / rank_competition_candidate_filter / topn_same_day_multi_order_funding_chain`
2. `projects/engine_v2/docs/ENGINE_V2_SHADOW_EXACT_ORDER_MULTI_ORDER_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
   - exact-order generic multi-order bridge 已具备最小 `benign_parity + divergence_then_convergence` closure
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_SINGLE_SYMBOL_CASH_RUNTIME_PLAN_2026-04-21.md`
   - exact-order cash-runtime supporting line 已不再只偏向复杂 multi-symbol family，也开始覆盖 single-symbol base carry / settlement-lag family
4. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_RANK_COMPETITION_PARITY_PLAN_2026-04-17.md`
   - exact-order hint bridge 已证明 policy-resolved rank competition 这条 benign candidate-filter surface 不会被 raw frame 里的 loser rows 污染

但在这些已完成证据之间，仍有一条真正新的 blind spot 还没被补上：

- `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence`

它对应的问题不是 generic multi-order cash continuity，也不是 pure candidate filtering，而是：

- **当 exact-order hint bridge 面对真实 `TopNEqualWeightPortfolioPolicy` 生成的 top_n later-buy chain 时，是否还能同时保持**
  - policy-resolved loser candidate filtering 不回流；
  - 第二笔更晚 buy 继承第一笔 buy 已改写后的 funding state；
  - 最后 end-state 继续 convergence。

这正是当前 `116-case` replace-gate 之后收益最高的 remaining exact-order portfolio blind spot。

---

## 2. 为什么现有边界本身就不对

问题不在于“exact-order line 完全没有 top_n / funding-chain 证据”，而在于现有证据把本来应该一起证明的一条边界，拆成了两个彼此相邻却没有真正接上的面。

### 2.1 现在只分别证明了 benign candidate filtering 与 generic funding continuity

当前 exact-order line 已有：

1. `legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity`
   - 证明 exact-order hint bridge 不会把 loser candidate rows 泄漏回 runtime
2. `legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence`
   - 证明 exact-order hint bridge 能让更晚 buy 继承前序 buy 改写后的 funding state

但这两条证据回答的是两个拆开的子问题：

- candidate filtering 是否 benign；
- generic multi-order funding continuity 是否稳定。

它们没有回答第三个更贴近真实 policy-generated top_n 路径的问题：

- **当 later-buy continuity 与 policy-resolved top_n candidate filtering 叠加到同一条真实 exact-order path 上时，hint bridge 还是否稳定。**

也就是说，当前边界仍停留在“这两个局部面各自成立”，而不是“它们在真实 top_n runtime 上已经接通”。

### 2.2 non-exact-order top_n family 已经有 pair，但 exact-order top_n family 仍断了一截

当前 non-exact-order 已有：

1. `legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence`
2. `legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence`

这两条已经把：

- policy-generated top_n path
- legacy adapter-generated top_n path

都冻结成了 `topn_same_day_multi_order_funding_chain` 这条 blind spot family。

但 exact-order line 现在只有：

- `legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity`
- `legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence`

却没有 exact-order top_n funding-chain case。

这就造成一个明显的边界错位：

- non-exact-order top_n family 已闭环到真实 top_n path；
- exact-order line 却还停在“generic multi-order continuity + adjacent benign parity”两个分离切片。

因此当前边界不能被准确表述成“exact-order top_n path 已覆盖”，只能表述成：

- “exact-order 已覆盖 top_n 邻近 benign surface”
- “exact-order 已覆盖 generic multi-order funding-chain continuity”

这两句话并不等价于：

- “exact-order 已覆盖真实 top_n funding-chain blind spot”。

### 2.3 当前 machine-readable contract surface 会让人误以为 top_n family 已经足够

现在 `portfolio_runtime_contract` 已经 machine-readable，并且其中：

- `portfolio_runtime_contract_focus_counts.topn_same_day_multi_order_funding_chain = 2`

但这两个 case 目前都不是 exact-order top_n path。

这会带来一个误导：

- manifest 已经能告诉你 top_n funding-chain family 存在 2 条证据；
- 但它还不能告诉你 exact-order hint bridge 是否也已经接上了这条 family。

也就是说，当前 contract surface 里：

- `topn_same_day_multi_order_funding_chain` 看起来像“已覆盖 family”
- 实际却仍缺 exact-order 这条高信号输入边界

所以现有边界本身就不对，不是因为缺 case 数量，而是因为 **family-level 统计与 exact-order bridge-level 判断发生了错位**。

---

## 3. 本轮目标

本轮只做一件事：

**把 exact-order supporting line 从“rank competition benign parity + generic multi-order funding continuity 已分别存在”推进到“真实 legacy trade_function exact-order top_n same-day funding-chain blind spot 也已冻结”。**

更具体地说：

1. 新增 1 条 exact-order top_n funding-chain case：
   - `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence`
2. 复用：
   - `_case_legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence()`
   - `_clone_policy_generated_case_with_exact_order_legacy_trade_function_input(...)`
3. 不新开 selector，而是让它继续进入既有：
   - `portfolio_runtime_contract`
4. 让 replace-gate 最终能够直接回答：
   - exact-order hint bridge 是否已经把真实 top_n later-buy funding continuity 也接通

---

## 4. 为什么这轮只需要 1 条新 case

这轮不需要再补一个 exact-order top_n parity companion，原因是相邻 benign surface 已经存在：

- `legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity`

它已经证明：

- raw frame 保留 loser candidate rows 时，exact-order hint bridge 不会把未中选候选泄漏回 runtime。

因此当前剩下的新增 blind spot，不是“exact-order top_n 是否还需要一条 benign parity 样本”，而是：

- **exact-order top_n later-buy funding continuity 这条 divergence-then-convergence blind spot 是否真实成立。**

换句话说，本轮新增的 1 条 case，与已存在的 rank-competition parity 共同构成这个 surface 的最小证据组合：

1. benign candidate filtering 已有；
2. true top_n funding continuity 仍缺。

---

## 5. 本轮范围

### 5.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence`
   - 复用现有 policy-generated exact-order clone helper
   - 让 case 进入既有 `portfolio_runtime_contract` family
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 direct case assertion
   - 更新 registry / suite summary / `portfolio_runtime_contract` summary contract
   - 补 `portfolio_runtime_contract` selector smoke 的计数断言
3. 文档回写
   - 本计划文档
   - `projects/engine_v2/docs/README.md`
   - `projects/engine_v2/README.md`
   - `docs/README.md`
   - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
   - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`

### 5.2 不做

1. 不新增新的 selector
2. 不把 `exact_order_multi_order_contract` 扩写成 broader exact-order top_n family
3. 不重开 `Phase 4`
4. 不提升 `ledger.cash` 为 suite-wide parity contract
5. 不处理非 V2 文件

---

## 6. 预期产物

### 6.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 1 条 exact-order top_n funding-chain case
   - 让现有 manifest summary 吸收这条新 case
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 1 条 case test
   - 更新 `116-case -> 117-case` suite summary contract

### 6.2 文档

1. 本计划文档
2. `projects/engine_v2/docs/README.md`
3. `projects/engine_v2/README.md`
4. `docs/README.md`
5. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
6. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`

---

## 7. 实施步骤

### Step 1 - 文档落盘与选线冻结

- 新建本轮计划文档
- 明确下一轮主线是 exact-order top_n funding-chain blind spot

### Step 2 - 新增 exact-order top_n funding-chain case

- 基于 `_case_legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence()`
- 通过 `_clone_policy_generated_case_with_exact_order_legacy_trade_function_input(...)`
- 新增 `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence`

### Step 3 - 固化 registry / contract / suite summary

- 更新 case registry 稳定断言
- 更新 `intentional_divergence_reason_counts`
- 更新 `portfolio_runtime_contract_case_count / counts / focus_counts`
- 更新 `coverage_counts.trade_pattern / cash_shape`

### Step 4 - 验证与文档回写

- `py_compile`
- `tests/test_documentation_contracts.py`
- manual harness direct case check
- full-suite summary check

### Step 5 - 单独提交

- 只提交本轮 V2 相关变更

---

## 8. 预期计数变化

本轮若完成，预期从当前 `116-case` 阶段推进到：

- `case_count = 117`
- `expected_parity = 52`
- `intentional_divergence = 65`
- `intentional_divergence_reason_counts.topn_same_day_multi_order_funding_chain = 3`
- `coverage_counts.trade_pattern.topn_same_day_multi_order_funding_chain = 3`
- `coverage_counts.cash_shape.topn_same_day_multi_order_funding_chain = 3`
- `portfolio_runtime_contract_case_count = 10`
- `portfolio_runtime_contract_counts.benign_parity = 5`
- `portfolio_runtime_contract_counts.divergence_then_convergence = 5`
- `portfolio_runtime_contract_focus_counts.topn_same_day_multi_order_funding_chain = 3`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

注：

- 是否同时引入单独的 `portfolio_shape = multi_symbol_exact_order_topn_same_day_funding_chain` 轴，属于本轮实现细节；
- 但无论命名细节如何，核心合同都应显式回答：**exact-order top_n funding continuity 已进入 suite。**

---

## 9. 验证计划

至少执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q
```

再用 manual harness 覆盖：

1. `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence`
2. 全量 `run_shadow_suite(engine_mode="v2_shadow")` summary contract
3. `main(["--case", "portfolio_runtime_contract", "--engine", "v1"])` selector smoke

---

## 10. 完成判定

本轮完成必须同时满足：

1. `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence` 已加入 fixed shadow registry
2. 该 case 稳定为 `intentional_divergence + verified`
3. suite summary / `portfolio_runtime_contract` contract 已更新到 `117-case` 阶段
4. 文档已回写
5. 本轮 V2 变更已单独提交

---

## 11. 进度记录

- [x] Step 1 已完成：本轮选线与计划文档已落盘
- [x] Step 2 已完成：exact-order top_n funding-chain case 已落地
- [x] Step 3 已完成：registry / suite summary / `portfolio_runtime_contract` contract 已更新到 `117-case` 阶段
- [x] Step 4 已完成：已完成 `py_compile + docs contracts + manual harness` 验证，并已回写文档
- [x] Step 5 已完成：本轮 V2 变更已单独提交

## 12. 完成后回填区

- 实际实现文件：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
  - `projects/engine_v2/tests/test_cli_shadow.py`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_EXACT_ORDER_TOPN_FUNDING_CHAIN_PLAN_2026-04-21.md`
  - `projects/engine_v2/docs/README.md`
  - `projects/engine_v2/README.md`
  - `docs/README.md`
  - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- 实际新增 case：
  - `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence`
- 实际验证结果：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python -m pytest tests/test_documentation_contracts.py -q` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - `legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence` -> `intentional_divergence + unexpected_diff_count = 0`
    - 全量 `117-case` `run_shadow_suite(engine_mode="v2_shadow")` summary 验证：`expected_parity = 52`、`intentional_divergence = 65`、`unexpected_diff_total = 0`
    - `main(["--case", "portfolio_runtime_contract", "--engine", "v1"])` selector smoke -> `case_count = 10`
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
