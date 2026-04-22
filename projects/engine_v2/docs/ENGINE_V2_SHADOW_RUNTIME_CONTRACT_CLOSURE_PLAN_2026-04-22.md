# Engine V2 Shadow Runtime Contract Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-22
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（broader runtime contract closure）

---

## 1. 背景

截至当前 `117-case` replace-gate 阶段，repo-local CLI shadow 已经把以下相邻 surface 收口成 machine-readable contract surface：

1. `ledger_runtime_contract`
2. `execution_runtime_contract`
3. `control_runtime_contract`
4. `exact_order_bridge_contract`

其中：

- `ledger_runtime_contract` 已直接覆盖 carry / settlement / mixed-source / funding-chain 这组 broader ledger evidence；
- `execution_runtime_contract` 已直接覆盖 order-intent / limit-marketability / pure orderbook / open-only liquidity 这组 broader execution evidence；
- `control_runtime_contract` 已直接覆盖 queue priority / control event / lineage runtime / post-cancel target resolution / terminal target 这组 broader control evidence；
- `exact_order_bridge_contract` 已直接覆盖 exact-order hint bridge 这条 cross-cutting bridge axis。

但 replace-gate 仍然不能 direct-read 回答：

- **broader runtime family 本身，是否已经具备 minimal closure。**

当前实际状态是：

- `ledger / execution / control` 这三块 broader runtime evidence 都已经 machine-readable；
- 它们彼此之间当前也没有 overlap；
- 但 replace-gate 仍然需要跨三个 selector 人工拼接，才能判断 broader runtime family 本身的成熟度。

---

## 2. 为什么现有边界本身就不对

问题不在于没有 evidence，而在于 **runtime 这一层真正服务 replace-gate 的 higher-level boundary 还没有被单独冻结出来。**

### 2.1 当前已经能 direct-read 三块 runtime 子面，但仍不能 direct-read runtime 总体

当前 replace-gate 已经能直接读取：

- `ledger_runtime_contract`
- `execution_runtime_contract`
- `control_runtime_contract`

但这三个 selector 回答的仍是三个相邻子面：

- 一个偏 ledger / funding state
- 一个偏 execution path
- 一个偏 control / lineage semantics

它们并不直接回答：

- broader runtime family 本身是否已经闭环

### 2.2 当前 runtime 高层 union 实际已具备非重叠结构，却还停在手工拼接

本轮开始前已复核：

- `ledger_runtime_contract ∩ execution_runtime_contract = 0`
- `ledger_runtime_contract ∩ control_runtime_contract = 0`
- `execution_runtime_contract ∩ control_runtime_contract = 0`

这说明当前更高层 runtime boundary 不是“还没成形”，而是已经自然存在，但尚未被 machine-readably 显式命名。

### 2.3 `exact_order_bridge_contract` 不应该被误当成 runtime union 的第四块

`exact_order_bridge_contract` 当然也很重要，但它回答的是：

- exact-order hint bridge 这条输入桥是否闭环

它并不是与 `ledger / execution / control` 同层的第四块 runtime 子面，而是一条 **跨 runtime family 的 bridge axis**。

如果把它混进 broader runtime union：

- 会把“runtime 语义边界”与“bridge provenance 边界”混成一层
- 反而让 higher-level runtime boundary 再次失真

所以本轮应明确：

- `runtime_contract` 只由 `ledger_runtime_contract + execution_runtime_contract + control_runtime_contract` 组成
- `exact_order_bridge_contract` 继续保持为 orthogonal overlay，不并入本轮 union

### 2.4 剩余 6 条 base parity case 不属于 runtime blind spot，本轮不应强行塞进 union

当前 `117` 个 case 中，有 `111` 条已自然落入 broader runtime family；剩余 `6` 条是：

1. `legacy_next_open_hold`
2. `legacy_next_open_neutral_orderbook_round_trip_parity`
3. `legacy_next_open_round_trip`
4. `legacy_next_open_trade_function_hold_parity`
5. `legacy_next_open_trade_function_neutral_orderbook_round_trip_parity`
6. `legacy_next_open_trade_function_round_trip_parity`

这 6 条更接近：

- baseline parity floor
- harness sanity surface

而不是当前 `runtime blind spot` family 本身。

如果现在把它们也硬塞进 broader runtime union：

- 会把 runtime blind spot boundary 与 baseline sanity boundary 再次混层

因此本轮的正确动作不是“让 selector 覆盖到 117 条”，而是先把 **111 条真正的 broader runtime family** 单独冻结出来。

---

## 3. 本轮目标

本轮只做一件事：

**把现有已经分散存在于 `ledger_runtime_contract` + `execution_runtime_contract` + `control_runtime_contract` 中的 broader runtime evidence，再向上收口成一个 machine-readable `runtime_contract` surface。**

更具体地说：

1. 新增 `runtime_contract` selector
2. 在 `case_manifest.json` 中新增：
   - `runtime_contract.kind`
   - `runtime_contract.focus`
   - `runtime_contract.summary`
3. 在 `shadow_suite_manifest.json` 中新增：
   - `summary.runtime_contract_case_count`
   - `summary.runtime_contract_counts`
   - `summary.runtime_contract_focus_counts`
   - `cases[*].runtime_contract`

---

## 4. 本轮范围

### 4.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `runtime_contract` selector
   - 新增 per-case runtime-contract manifest builder
   - 新增 suite-level runtime-contract summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative runtime-contract assertions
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
2. 不改 execution / ledger / control runtime 语义
3. 不把那 6 条 baseline parity case 强行并入 `runtime_contract`
4. 不改 `exact_order_bridge_contract` 的现有定位
5. 不重开 `Phase 4`
6. 不处理非 V2 文件

---

## 5. 计划收口的 runtime family

本轮把当前 `ledger_runtime_contract`、`execution_runtime_contract` 与 `control_runtime_contract` 的 non-overlapping union，收口成更高层的 broader runtime family。

当前预期 family 总数：

- `111`

当前预期 kind 分布：

- `benign_parity = 46`
- `divergence_only = 43`
- `divergence_then_convergence = 22`

当前预期 focus 分布：

1. `control_event_acknowledgement`：2 条
2. `minimum_order_intent_runtime`：6 条
3. `mixed_cancel_terminal_branch`：3 条
4. `mixed_lineage_runtime`：4 条
5. `open_only_liquidity_guardrail`：12 条
6. `post_cancel_target_resolution`：2 条
7. `pure_orderbook_price_path`：12 条
8. `queue_priority_lineage_semantics`：2 条
9. `rank_competition_candidate_filter`：3 条
10. `run_end_pending_proceeds_carry`：2 条
11. `same_day_cash_chain_partial_fill`：2 条
12. `same_day_multi_order_funding_chain`：2 条
13. `same_day_proceeds_partial_reuse_mixed_source_reentry`：3 条
14. `same_day_proceeds_partial_reuse_settled_cash_precedence`：3 条
15. `same_day_proceeds_partial_reuse_settlement_mix`：3 条
16. `same_day_proceeds_pending_bucket_order`：3 条
17. `same_day_proceeds_reuse`：3 条
18. `same_day_proceeds_run_end_carry`：3 条
19. `same_day_proceeds_settlement_lag_runtime`：3 条
20. `sell_side_position_limit_guardrail`：1 条
21. `settlement_lag_two_day_carry`：2 条
22. `shared_bar_liquidity_queue`：1 条
23. `side_specific_limit_marketability`：10 条
24. `stale_lineage_ignore`：3 条
25. `terminal_higher_order_multibranch`：6 条
26. `terminal_target_boundary`：2 条
27. `terminal_target_kind_action_matrix`：6 条
28. `terminal_target_precedence`：4 条
29. `topn_same_day_multi_order_funding_chain`：3 条

---

## 6. 设计约束

### 6.1 本轮冻结的是 higher-level runtime boundary，不是新的 engine domain object

`runtime_contract` 不是新的 runtime 模块，也不是新的 engine layer。

它只是把已经存在的：

- ledger-runtime evidence
- execution-runtime evidence
- control-runtime evidence

向上收口成 replace-gate 可直接消费的 contract surface。

### 6.2 本轮不允许与 `ledger / execution / control` 三侧发生 overlap 冲突

当前设计约束是：

- `runtime_contract` = `ledger_runtime_contract + execution_runtime_contract + control_runtime_contract`
- 当前预期 union 为 non-overlapping

如果后续有 case 同时落进两个 broader runtime 子面，则应在实现中显式暴露结构冲突，而不是静默覆盖。

### 6.3 本轮明确把 baseline parity floor 留在 union 外

这 6 条 base parity case 仍有价值，但它们的职责是：

- 保底 sanity
- 提供最小 parity floor

而不是参与当前 runtime blind spot classification。

所以本轮完成后，仍应保持：

- `runtime_contract_case_count = 111`
- 而不是人为追求与 `case_count = 117` 相等

---

## 7. 实施步骤

### Step 1 - 文档落盘与边界锁定

- 新建本轮计划文档
- 锁定范围为 broader runtime contract closure

### Step 2 - 实现 selector 与 manifest contract

- 新增 `runtime_contract` selector
- 新增 case-level runtime-contract manifest
- 新增 suite-level runtime-contract summary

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

1. `main(["--case", "runtime_contract", "--engine", "v1"])`
2. full-suite summary 中 `runtime_contract_*` 计数验证
3. broader runtime union overlap 校验

结果：

1. `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
2. `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> `4 passed`
3. broader runtime union validation -> 通过：
   - `ledger_runtime_contract`、`execution_runtime_contract` 与 `control_runtime_contract` 当前 union 无重叠
   - `runtime_contract_case_count = 111`
   - `runtime_contract_counts = { benign_parity: 46, divergence_only: 43, divergence_then_convergence: 22 }`
4. manual selector smoke -> 通过：
   - `main(["--case", "runtime_contract", "--engine", "v1"])`
   - `case_count = 111`
   - `runtime_contract_focus_counts = { control_event_acknowledgement: 2, minimum_order_intent_runtime: 6, mixed_cancel_terminal_branch: 3, mixed_lineage_runtime: 4, open_only_liquidity_guardrail: 12, post_cancel_target_resolution: 2, pure_orderbook_price_path: 12, queue_priority_lineage_semantics: 2, rank_competition_candidate_filter: 3, run_end_pending_proceeds_carry: 2, same_day_cash_chain_partial_fill: 2, same_day_multi_order_funding_chain: 2, same_day_proceeds_partial_reuse_mixed_source_reentry: 3, same_day_proceeds_partial_reuse_settled_cash_precedence: 3, same_day_proceeds_partial_reuse_settlement_mix: 3, same_day_proceeds_pending_bucket_order: 3, same_day_proceeds_reuse: 3, same_day_proceeds_run_end_carry: 3, same_day_proceeds_settlement_lag_runtime: 3, sell_side_position_limit_guardrail: 1, settlement_lag_two_day_carry: 2, shared_bar_liquidity_queue: 1, side_specific_limit_marketability: 10, stale_lineage_ignore: 3, terminal_higher_order_multibranch: 6, terminal_target_boundary: 2, terminal_target_kind_action_matrix: 6, terminal_target_precedence: 4, topn_same_day_multi_order_funding_chain: 3 }`
5. full-suite direct harness -> 通过：
   - `case_count = 117`
   - `comparison_type_counts = { expected_parity: 52, intentional_divergence: 65 }`
   - `unexpected_diff_total = 0`
   - `runtime_contract_case_count = 111`

补充说明：

- 当前 Windows 环境下，`projects/engine_v2/tests/test_cli_shadow.py` 的 `tmp_path` setup 仍可能触发 `PermissionError [WinError 5]`
- 因此本轮继续以 `py_compile + docs contracts + direct harness` 作为主验收依据

---

## 9. 完成判定

本轮完成必须同时满足：

1. `runtime_contract` selector 可用
2. `case_manifest.json` 已稳定输出 `runtime_contract`
3. `shadow_suite_manifest.json` 已稳定输出 `runtime_contract_*`
4. full-suite summary 仍保持 `117 / 52 / 65 / unexpected_diff_total = 0`
5. 文档已回写
6. 只提交本轮 V2 相关变更

---

## 10. 完成状态

- [x] Step 1 已完成：本轮实施文档已先落盘，并锁定为 broader runtime contract closure
- [x] Step 2 已完成：`runtime_contract` selector 与 case/suite manifest contract 已落地
- [x] Step 3 已完成：representative runtime-contract tests、suite summary contract 与 selector smoke 已固化
- [x] Step 4 已完成：`py_compile`、docs contracts 与 direct harness 已复核，并已回写文档
- [x] Step 5 已完成：已按 `feat(engine_v2): freeze broader runtime contract closure`（`86e2fa9`）单独提交本轮 V2 相关文件
