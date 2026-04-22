# Engine V2 Shadow Replace-Gate Contract Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-22
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（top-level replace-gate contract closure）

---

## 1. 背景

截至当前 `117-case` replace-gate 阶段，repo-local CLI shadow 已经具备以下 machine-readable contract surface：

1. `ledger_runtime_contract`
2. `execution_runtime_contract`
3. `control_runtime_contract`
4. `runtime_contract`
5. `exact_order_bridge_contract`

其中：

- `runtime_contract` 已覆盖 `111` 条 broader runtime family cases；
- 剩余 `6` 条 `hold / round_trip / neutral orderbook` parity cases 已明确保留为 baseline parity floor；
- `exact_order_bridge_contract` 继续作为 cross-cutting bridge overlay，回答 exact-order hint bridge 本身是否闭环。

但 replace-gate 仍然不能 direct-read 回答：

- **当前 fixed shadow suite 本身，是否已经构成一条被独立冻结的 top-level replace-gate contract boundary。**

当前真实状态是：

- `runtime_contract` 已能回答更高层 runtime blind-spot family 是否闭环；
- baseline parity floor 也已明确存在；
- 但 replace-gate 顶层边界仍只能靠：
  - `all`
  - `runtime_contract`
  - suite summary counters

去人工拼接。

---

## 2. 为什么现有边界本身就不对

问题不在于 evidence 不足，而在于 **真正服务 replace-gate 的 top-level boundary 还没有被单独 machine-readably 冻结出来。**

### 2.1 `all` 只是 CLI 便利 selector，不是 contract surface

当前 CLI 已支持：

- `--case all`

但 `all` 的职责只是：

- 把当前 registry 中的全部 case 跑一遍

它并不回答：

- 这些 case 为什么一起构成 replace-gate
- 哪些是 baseline parity floor
- 哪些属于 runtime blind spot family
- 哪些 divergence 只应冻结到中间态，哪些最终应 later convergence

也就是说：

- `all` 是执行入口
- 不是 contract boundary

### 2.2 `runtime_contract` 只回答 111 条 broader runtime family，不回答顶层 replace-gate 总体

上一轮已明确：

- `runtime_contract` = `ledger_runtime_contract + execution_runtime_contract + control_runtime_contract`
- 当前 `runtime_contract_case_count = 111`

这很好地回答了：

- broader runtime family 本身是否闭环

但它并不回答：

- 当前 replace-gate 顶层是否也已经闭环

因为当前 fixed shadow suite 还包含 6 条有意保留的 baseline parity floor。

### 2.3 baseline parity floor 不是 runtime blind spot，但仍是 replace-gate 顶层的一部分

这 6 条 case：

1. `legacy_next_open_hold`
2. `legacy_next_open_neutral_orderbook_round_trip_parity`
3. `legacy_next_open_round_trip`
4. `legacy_next_open_trade_function_hold_parity`
5. `legacy_next_open_trade_function_neutral_orderbook_round_trip_parity`
6. `legacy_next_open_trade_function_round_trip_parity`

并不属于当前 runtime blind spot family。

但它们确实属于当前 replace-gate 顶层的一部分，因为它们承担的是：

- baseline parity floor
- harness sanity floor
- fixed shadow 最小可信起点

如果没有把这 6 条 parity floor 与 111 条 runtime family 一起在顶层冻结出来，那么 replace-gate 仍缺最后一层 machine-readable boundary。

### 2.4 `exact_order_bridge_contract` 继续是 overlay，不应替代顶层 replace-gate contract

`exact_order_bridge_contract` 很重要，但它回答的是：

- exact-order hint bridge 这条 overlay 轴本身是否闭环

它不是：

- 顶层 replace-gate 全家桶

当前更高层动作不应该是把 exact-order bridge 再往上叠成另一个 bridge-only surface，而是先把 **当前 fixed shadow suite 自己** 冻成 replace-gate 顶层 contract。

---

## 3. 本轮目标

本轮只做一件事：

**把当前 `runtime_contract` 的 111 条 broader runtime cases，与 6 条 baseline parity floor，一起再向上收口成一个 machine-readable `replace_gate_contract` surface。**

更具体地说：

1. 新增 `replace_gate_contract` selector
2. 在 `case_manifest.json` 中新增：
   - `replace_gate_contract.kind`
   - `replace_gate_contract.focus`
   - `replace_gate_contract.summary`
3. 在 `shadow_suite_manifest.json` 中新增：
   - `summary.replace_gate_contract_case_count`
   - `summary.replace_gate_contract_counts`
   - `summary.replace_gate_contract_focus_counts`
   - `cases[*].replace_gate_contract`

---

## 4. 本轮范围

### 4.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `replace_gate_contract` selector
   - 新增 per-case replace-gate contract manifest builder
   - 新增 suite-level replace-gate summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative replace-gate contract assertions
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
2. 不改 runtime / bridge / accounting 语义
3. 不改 `runtime_contract` 与 `exact_order_bridge_contract` 的现有定位
4. 不把 `ledger.cash` 提升为 suite-wide expected-parity 合同
5. 不重开 `Phase 4`
6. 不处理非 V2 文件

---

## 5. 计划收口的 replace-gate family

本轮把：

- `runtime_contract` 的 `111` 条 broader runtime cases
- `baseline parity floor` 的 `6` 条 sanity/parity cases

收口成当前 fixed shadow 顶层 replace-gate family。

当前预期 family 总数：

- `117`

当前预期 kind 分布：

- `benign_parity = 52`
- `divergence_only = 43`
- `divergence_then_convergence = 22`

当前预期新增 focus：

1. `baseline_parity_floor`：6 条

其余 focus 继续沿用 `runtime_contract` 当前已冻结的 29 个 focus。

---

## 6. 设计约束

### 6.1 `replace_gate_contract` 是顶层诊断边界，不是新的 engine domain layer

`replace_gate_contract` 不是新的 runtime 模块，也不是新的 bridge 模块。

它只是把：

- broader runtime family
- baseline parity floor

在顶层合并成 replace-gate 可直接消费的 machine-readable contract surface。

### 6.2 本轮要显式区分 `baseline parity floor` 与 `runtime blind spot family`

本轮的关键不是把 case 数量机械汇总，而是要继续保住分层：

- runtime blind spot -> 仍由 `runtime_contract` 回答
- baseline sanity floor -> 在 `replace_gate_contract` 中以 `baseline_parity_floor` 独立显式冻结

不能为了得到 `117 = 全量`，把这 6 条 floor 回塞进 `runtime_contract`。

### 6.3 本轮要显式保住顶层 closure

当前设计约束是：

- `replace_gate_contract` 应覆盖当前 fixed shadow suite 全部 `117` 条 case

如果后续新增 case 却没有被归入：

- `runtime_contract`
- 或 `baseline_parity_floor`

则应在实现中显式暴露 closure 漏洞，而不是静默降级成模糊边界。

---

## 7. 实施步骤

### Step 1 - 文档落盘与边界锁定

- 新建本轮计划文档
- 锁定范围为 top-level replace-gate contract closure

### Step 2 - 实现 selector 与 manifest contract

- 新增 `replace_gate_contract` selector
- 新增 case-level replace-gate contract manifest
- 新增 suite-level replace-gate summary

### Step 3 - 固化测试合同

- 补 representative per-case contract assertion
- 更新 suite summary contract
- 新增 selector smoke

### Step 4 - 验证与文档回写

- `py_compile`
- `tests/test_documentation_contracts.py`
- manual harness / direct selector validation
- 回写索引、assessment、sequence、standalone plan

### Step 5 - 单独提交

- 只提交本轮 V2 相关变更

---

## 8. 验证结果

已执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider
```

并补 direct validation：

1. `main(["--case", "replace_gate_contract", "--engine", "v1"])`
2. full-suite summary 中 `replace_gate_contract_*` 计数验证
3. `replace_gate_contract_case_count = 117` 闭环验证

结果：

1. `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
2. `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> `4 passed`
3. replace-gate selector validation -> 通过：
   - `replace_gate_contract_case_count = 117`
   - `replace_gate_contract_counts = { benign_parity: 52, divergence_only: 43, divergence_then_convergence: 22 }`
4. manual selector smoke -> 通过：
   - `main(["--case", "replace_gate_contract", "--engine", "v1"])`
   - `case_count = 117`
   - `replace_gate_contract_focus_counts = { baseline_parity_floor: 6, control_event_acknowledgement: 2, minimum_order_intent_runtime: 6, mixed_cancel_terminal_branch: 3, mixed_lineage_runtime: 4, open_only_liquidity_guardrail: 12, post_cancel_target_resolution: 2, pure_orderbook_price_path: 12, queue_priority_lineage_semantics: 2, rank_competition_candidate_filter: 3, run_end_pending_proceeds_carry: 2, same_day_cash_chain_partial_fill: 2, same_day_multi_order_funding_chain: 2, same_day_proceeds_partial_reuse_mixed_source_reentry: 3, same_day_proceeds_partial_reuse_settled_cash_precedence: 3, same_day_proceeds_partial_reuse_settlement_mix: 3, same_day_proceeds_pending_bucket_order: 3, same_day_proceeds_reuse: 3, same_day_proceeds_run_end_carry: 3, same_day_proceeds_settlement_lag_runtime: 3, sell_side_position_limit_guardrail: 1, settlement_lag_two_day_carry: 2, shared_bar_liquidity_queue: 1, side_specific_limit_marketability: 10, stale_lineage_ignore: 3, terminal_higher_order_multibranch: 6, terminal_target_boundary: 2, terminal_target_kind_action_matrix: 6, terminal_target_precedence: 4, topn_same_day_multi_order_funding_chain: 3 }`
5. full-suite direct harness -> 通过：
   - `case_count = 117`
   - `comparison_type_counts = { expected_parity: 52, intentional_divergence: 65 }`
   - `unexpected_diff_total = 0`
   - `replace_gate_contract_case_count = 117`

补充说明：

- 当前 Windows 环境下，`projects/engine_v2/tests/test_cli_shadow.py` 的 `tmp_path` setup 仍可能触发 `PermissionError [WinError 5]`
- 因此本轮继续以 `py_compile + docs contracts + direct harness` 作为主验收依据

---

## 9. 完成判定

本轮完成必须同时满足：

1. `replace_gate_contract` selector 可用
2. `case_manifest.json` 已稳定输出 `replace_gate_contract`
3. `shadow_suite_manifest.json` 已稳定输出 `replace_gate_contract_*`
4. full-suite summary 仍保持 `117 / 52 / 65 / unexpected_diff_total = 0`
5. `replace_gate_contract_case_count = 117`
6. 文档已回写
7. 只提交本轮 V2 相关变更

---

## 10. 完成状态

- [x] Step 1 已完成：本轮实施文档已先落盘，并锁定为 top-level replace-gate contract closure
- [x] Step 2 已完成：`replace_gate_contract` selector 与 case/suite manifest contract 已落地
- [x] Step 3 已完成：representative replace-gate tests、suite summary contract 与 selector smoke 已固化
- [x] Step 4 已完成：`py_compile`、docs contracts 与 direct harness 已复核，并已回写文档
- [x] Step 5 已完成：已按 `feat(engine_v2): freeze replace gate contract closure`（`35345ab`）单独提交本轮 V2 相关文件
