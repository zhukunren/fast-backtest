# Engine V2 Shadow Ledger Runtime Contract Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-22
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（broader ledger / funding runtime contract closure）

---

## 1. 背景

截至当前 `117-case` replace-gate 阶段，repo-local CLI shadow 已经具备以下 machine-readable contract surface：

1. `cash_runtime_contract`
2. `portfolio_runtime_contract`
3. `execution_runtime_contract`
4. `control_runtime_contract`
5. `exact_order_cash_runtime_contract`
6. `exact_order_portfolio_runtime_contract`
7. `exact_order_execution_runtime_contract`
8. `exact_order_bridge_contract`
9. `exact_order_multi_order_contract`

其中：

- `cash_runtime_contract` 已覆盖：
  - run-end carry
  - settlement-lag carry / convergence
  - same-day proceeds reuse
  - mixed settlement split
  - mixed-source reentry
  - settled-cash precedence
  - pending-bucket release order
- `portfolio_runtime_contract` 已覆盖：
  - same-day cash-chain partial-fill parity
  - rank-competition candidate filtering
  - same-day multi-order funding chain
  - top-n same-day funding chain

但 replace-gate 仍然不能 direct-read 回答：

- **broader ledger / funding runtime family 本身，是否已经具备 minimal closure。**

当前真正剩下的结构性错位是：

- cash-side 已有 machine-readable family
- portfolio-side 已有 machine-readable family
- 但跨 carry / settlement / mixed-source / funding-chain 这条更高层 ledger/funding family 仍没有独立 boundary

这会导致 replace-gate 还要跨：

- `cash_runtime_contract`
- `portfolio_runtime_contract`
- 若干 supporting note

去人工拼接判断：

- 哪些 case 属于 broader ledger runtime family
- 哪些是 benign parity 邻近面
- 哪些是 divergence-only carry
- 哪些是 divergence-then-convergence 的 intermediate ledger path

---

## 2. 为什么现有边界本身就不对

问题不在于没有证据，而在于 **ledger / funding runtime 这一层还没有被单独 machine-readably 冻结出来。**

### 2.1 cash 和 portfolio 都已经能 direct-read，但更高层 ledger family 仍不能

当前 replace-gate 已经能直接读取：

- `cash_runtime_contract`
- `portfolio_runtime_contract`

但这两个 selector 回答的是两个相邻 surface：

- 一个偏 carry / settlement / pending proceeds
- 一个偏 funding continuity / candidate filtering / multi-order chain

它们并不直接回答：

- broader ledger runtime family 本身是否已经闭环

### 2.2 当前最大的剩余 gap 正是 intermediate ledger rows，而不是新的 control / execution surface

`projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md` 已经明确写出：

- 当前仍未冻结的核心之一，是 `suite-wide runtime parity matrix（尤其 ledger.cash 与更一般 intermediate ledger rows）`

这说明：

- 当前更高 ROI 的后续方向，不是继续补 control matrix
- 也不是继续补 execution matrix
- 而是把已有的 carry / settlement / mixed-source / funding-chain evidence 收口成更高层 ledger boundary

### 2.3 现在直接把 `ledger.cash` 提升成 suite-wide parity 是错层动作

当前已知有大量 intentional divergence / later convergence case：

- run-end pending proceeds carry
- settlement-lag carry
- mixed settlement split
- mixed-source consumption
- same-day later-buy funding continuity

如果此时直接把 `ledger.cash` 提升为 suite-wide parity：

- 会把 intentional divergence 错误升级成 bug

所以当前真正该修正的，不是“把字段全局拉平”，而是先把 **broader ledger runtime contract shape** 定义清楚。

---

## 3. 本轮目标

本轮只做一件事：

**把现有已经分散存在于 `cash_runtime_contract` + `portfolio_runtime_contract` 中的 ledger / funding runtime evidence，再向上收口成一个 machine-readable `ledger_runtime_contract` surface。**

更具体地说：

1. 新增 `ledger_runtime_contract` selector
2. 在 `case_manifest.json` 中新增：
   - `ledger_runtime_contract.kind`
   - `ledger_runtime_contract.focus`
   - `ledger_runtime_contract.summary`
3. 在 `shadow_suite_manifest.json` 中新增：
   - `summary.ledger_runtime_contract_case_count`
   - `summary.ledger_runtime_contract_counts`
   - `summary.ledger_runtime_contract_focus_counts`
   - `cases[*].ledger_runtime_contract`

---

## 4. 本轮范围

### 4.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 `ledger_runtime_contract` selector
   - 新增 per-case ledger-runtime contract manifest builder
   - 新增 suite-level ledger-runtime summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 representative ledger-runtime contract assertions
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
2. 不改 ledger / accounting / portfolio runtime 语义
3. 不把 `ledger.cash` 提升为 suite-wide expected-parity 合同
4. 不重开 `Phase 4`
5. 不处理非 V2 文件

---

## 5. 计划收口的 ledger-runtime family

本轮把当前 `cash_runtime_contract` 与 `portfolio_runtime_contract` 的 non-overlapping union，收口成更高层的 broader ledger / funding runtime family。

当前预期 family 总数：

- `35`

当前预期 kind 分布：

- `benign_parity = 8`
- `divergence_only = 5`
- `divergence_then_convergence = 22`

当前预期 focus 分布：

1. `run_end_pending_proceeds_carry`：2 条
2. `same_day_proceeds_reuse`：3 条
3. `same_day_proceeds_run_end_carry`：3 条
4. `settlement_lag_two_day_carry`：2 条
5. `same_day_proceeds_settlement_lag_runtime`：3 条
6. `same_day_proceeds_partial_reuse_settlement_mix`：3 条
7. `same_day_proceeds_partial_reuse_mixed_source_reentry`：3 条
8. `same_day_proceeds_partial_reuse_settled_cash_precedence`：3 条
9. `same_day_proceeds_pending_bucket_order`：3 条
10. `same_day_cash_chain_partial_fill`：2 条
11. `rank_competition_candidate_filter`：3 条
12. `same_day_multi_order_funding_chain`：2 条
13. `topn_same_day_multi_order_funding_chain`：3 条

---

## 6. 设计约束

### 6.1 本轮要冻结的是 higher-level family，不是再造一个新的语义层

`ledger_runtime_contract` 不是新的 engine domain object，也不是新的 runtime 语义。

它只是把已经存在的：

- carry / settlement / mixed-source
- same-day cash chain / top-n funding chain

这些 ledger / funding evidence 收口成 replace-gate 可直接消费的 contract surface。

### 6.2 本轮不允许和 `cash_runtime_contract` / `portfolio_runtime_contract` 发生重叠冲突

当前设计约束是：

- `ledger_runtime_contract` = `cash_runtime_contract` 与 `portfolio_runtime_contract` 的 higher-level union
- 当前预期 union 为 non-overlapping

如果后续有 case 同时落进 cash 与 portfolio 两侧，则应在实现中显式暴露这个结构冲突，而不是静默覆盖。

---

## 7. 实施步骤

### Step 1 - 文档落盘与边界锁定

- 新建本轮计划文档
- 锁定范围为 broader ledger-runtime contract closure

### Step 2 - 实现 selector 与 manifest contract

- 新增 `ledger_runtime_contract` selector
- 新增 case-level ledger-runtime contract manifest
- 新增 suite-level ledger-runtime contract summary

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

结果：

1. `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
2. `python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider` -> `4 passed`
3. direct union validation -> 通过：
   - `cash_runtime_contract` 与 `portfolio_runtime_contract` 当前 union 无重叠
   - `ledger_runtime_contract_case_count = 35`
   - `ledger_runtime_contract_counts = { benign_parity: 8, divergence_only: 5, divergence_then_convergence: 22 }`
4. manual selector smoke -> 通过：
   - `main(["--case", "ledger_runtime_contract", "--engine", "v1"])`
   - `case_count = 35`
   - `ledger_runtime_contract_focus_counts = { rank_competition_candidate_filter: 3, run_end_pending_proceeds_carry: 2, same_day_cash_chain_partial_fill: 2, same_day_multi_order_funding_chain: 2, same_day_proceeds_partial_reuse_mixed_source_reentry: 3, same_day_proceeds_partial_reuse_settled_cash_precedence: 3, same_day_proceeds_partial_reuse_settlement_mix: 3, same_day_proceeds_pending_bucket_order: 3, same_day_proceeds_reuse: 3, same_day_proceeds_run_end_carry: 3, same_day_proceeds_settlement_lag_runtime: 3, settlement_lag_two_day_carry: 2, topn_same_day_multi_order_funding_chain: 3 }`
5. full-suite direct harness -> 通过：
   - `case_count = 117`
   - `comparison_type_counts = { expected_parity: 52, intentional_divergence: 65 }`
   - `unexpected_diff_total = 0`
   - `ledger_runtime_contract_case_count = 35`

补充说明：

- 当前 Windows 环境下，`projects/engine_v2/tests/test_cli_shadow.py` 的 `tmp_path` setup 仍可能触发 `PermissionError [WinError 5]`
- 因此本轮继续以 `py_compile + docs contracts + direct harness` 作为主验收依据

仍建议用 manual harness 覆盖：

1. `main(["--case", "ledger_runtime_contract", "--engine", "v1"])` selector smoke
2. suite summary 中 `ledger_runtime_contract_*` 计数验证

---

## 9. 完成判定

本轮完成必须同时满足：

1. `ledger_runtime_contract` selector 可用
2. `case_manifest.json` 已稳定输出 `ledger_runtime_contract`
3. `shadow_suite_manifest.json` 已稳定输出 `ledger_runtime_contract_*`
4. fixed shadow 全量 summary 仍保持 `117 / 52 / 65 / unexpected_diff_total = 0`
5. 文档已回写
6. 只提交本轮 V2 相关变更

---

## 10. 完成状态

- [x] Step 1 已完成：本轮实施文档已先落盘，并锁定为 broader ledger-runtime contract closure
- [x] Step 2 已完成：`ledger_runtime_contract` selector 与 case/suite manifest contract 已落地
- [x] Step 3 已完成：representative ledger-runtime contract tests、suite summary contract 与 selector smoke 已固化
- [x] Step 4 已完成：`py_compile`、docs contracts 与 direct harness 已复核，并已回写文档
- [ ] Step 5 待执行：仅提交本轮 V2 相关文件
