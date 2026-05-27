# Engine V2 shadow portfolio settlement-mix runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-11
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 portfolio same-day proceeds settlement-lag carry + final convergence 后，继续把 replace-gate 从“中间 row 全 pending_proceeds”推进到“同一 portfolio slice 在中间 row 同时出现 settled cash 与 pending_proceeds split”的更高价值 blind spot

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-11.md` 完成后，fixed shadow suite 已有：

- `case_count = 60`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 18`

当前 fixed shadow 已经明确冻结：

- single-symbol run-end `pending_proceeds` carry
- multi-symbol same-day proceeds rotation 在 run end 的 cash-state split
- single-symbol settlement-lag carry + later settlement convergence
- portfolio same-day proceeds settlement-lag carry + final convergence

但这里还缺一条更一般、也更容易被误判的 blind spot：

- **当前还没有把“partial same-day proceeds reuse 会留下 settled cash 与 pending_proceeds 并存”这一条 portfolio cash-runtime 路径冻结成 fixed evidence**

也就是说，当前 still missing 的问题是：

- 如果同一个 multi-symbol rotation slice：
  - execution parity 成立
  - final end-equity 仍与 V1 一致
  - final settlement row 也会重新收敛
- 那么 V2 与 V1 是否仍可能在中间 ledger row 上出现更复杂的 mixed split：
  - 一部分 proceeds 已 settlement 释放成 `cash`
  - 另一部分 proceeds 仍停留在 `pending_proceeds`
  - `buying_power` 仍能看到两者合计

上一轮 portfolio settlement-lag case 已证明“portfolio same-day proceeds 可以在 final convergence 前长期表现为 intermediate divergence”；  
但它冻结的是更纯粹的一种 carry 形态：

- 中间 row `cash = 0`
- 全部 proceeds 都在 `pending_proceeds`

这轮要补的是更一般的一步：

- **由于 same-day proceeds 只被部分复用，旧 carry 会更早 settlement，而新 carry 仍继续 pending，于是中间 row 会出现 `cash > 0` 且 `pending_proceeds > 0` 的混合状态**

这条 blind spot 的收益高在于：

1. 它比“全 pending carry”更贴近真实 portfolio runtime  
   因为实际 rotation 很可能不会整笔 proceeds 都被完全重用。
2. 它能直接反驳一种更隐蔽的误判  
   “既然同一天已经买进了新仓，那后面 cash 只要恢复为正就说明 runtime 没问题。”——答案并不一定。
3. 它继续沿着当前最值钱的 supporting line 前进  
   不是再去机械扩 terminal target-resolution，而是把 portfolio / ledger runtime blind spot 再推进一层。

---

## 2. 为什么这轮优先做它

这轮优先补 portfolio settlement-mix runtime blind spot，主要因为：

1. **它是上一轮 portfolio settlement-lag case 的自然下一跳**  
   上一轮回答“final convergence 前，中间 row 会不会全 pending carry”；这一轮回答“中间 row 会不会进入更复杂的 mixed cash + pending split”。
2. **它比单纯 run-end split 或全 pending carry 更接近真实 cash surface**  
   同时包含：
   - multi-symbol rotation
   - same-day proceeds reuse
   - partial reuse leftover
   - later secondary sell pending bucket
   - staggered settlement release
3. **它能冻结一种更隐蔽的 divergence**  
   不只是 `cash=0` 的纯 carry，而是：
   - `cash > 0`
   - `pending_proceeds > 0`
   - `available_cash > 0`
   - `buying_power = cash + pending_proceeds`
4. **实现成本仍可控**  
   现有 `ShadowCase.sell_cash_settlement_lag`、structured ledger diff 与 evidence-check 机制已经够用；这轮只需要新增 1 个 case 与对应 assertions。

---

## 3. 目标

**新增 1 个 portfolio-level partial-reuse settlement-mix intentional-divergence case，把“same-day proceeds rotation 的 execution parity 仍成立，但中间 ledger row 会同时出现 settled cash 与 pending_proceeds split，最后仍会重新 settlement convergence”的 fixed evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence`
2. fixed shadow suite 从 `60` 个 case 扩到 `61` 个 case
3. `intentional_divergence_verified` 从 `18` 增到 `19`
4. replace-gate 现能继续同时回答：
   - same-day proceeds rotation 的 execution parity 是否成立
   - same slice 在 run end 是否可能 split
   - same slice 在 final row 重新收敛前，是否会出现纯 `pending_proceeds` carry
   - same slice 在 staggered settlement 过程中，是否还会出现 mixed `cash + pending_proceeds` split
5. 本轮同时明确：
   - 现有 `legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity` 保持不变
   - 现有 `legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence` 保持不变
   - 现有 `legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence` 保持不变
   - suite-wide `ledger.cash` parity 继续 deferred

---

## 4. 本轮范围

### 4.1 要做

1. 新增 multi-symbol same-day proceeds partial-reuse + settlement-mix intentional-divergence case
2. 为该 divergence 冻结 machine-checkable V2 evidence checks，至少覆盖：
   - BBB entry 前 `pending_proceeds_before = 1000.0`
   - BBB entry 后 leftover `pending_proceeds_after = 100.0`
   - BBB exit 前 `pending_proceeds_before = 100.0`
   - BBB exit 后 `pending_proceeds_after = 1090.0`
   - mixed carry row 的 `cash / pending_proceeds / available_cash / buying_power`
   - 最后 settlement convergence row 的 `cash / pending_proceeds`
3. 更新 registry、suite manifest summary、reason counts、coverage axis counts 与 CLI tests
4. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 快照

### 4.2 不做

- 不改现有 same-day proceeds parity case
- 不改现有 run-end carry divergence case
- 不改现有 portfolio settlement-lag carry + convergence case
- 不扩 intraday-credit / margin-buffer / margin-loan portfolio runtime matrix
- 不重开 `Phase 4 forced-closeout / house-rule`
- 不把 `ledger.cash` 推成 suite-wide expected-parity 合同

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLEMENT_MIX_RUNTIME_PLAN_2026-04-11.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
9. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
10. `docs/README.md`

---

## 6. 分步计划

### Step 1 - 文档落盘并锁定 blind spot

- 新建本实施文档
- 明确这轮补的是 portfolio same-day proceeds partial-reuse + settlement-mix runtime
- 明确这轮要冻结的是“mixed cash + pending split + final convergence”，而不是只再加一条纯 pending carry

### Step 2 - 新增 portfolio settlement-mix shadow case

- 新增 `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence`
- 让 case 同时冻结：
  - `AAA -> BBB` same-day proceeds reuse
  - BBB buy 只部分复用 proceeds，留下 `100.0` carry
  - BBB exit 后 pending bucket 扩到 `1090.0`
  - 后续 ledger row 上出现 `cash = 100.0` 且 `pending_proceeds = 990.0`
  - 最后 settlement row 的 convergence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts 与 coverage axis counts
- 新增 CLI assertions，固定：
  - `summary / curve / orders / fills` 仍 match
  - 中间 mixed ledger row intentional divergence verified
  - final ledger row 重新 convergence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 7. 实施进度

- [x] Step 1 已完成：blind spot 已锁定为 portfolio same-day proceeds partial reuse + settlement-mix runtime divergence
- [x] Step 2 已完成：portfolio settlement-mix intentional-divergence case 已新增
- [x] Step 3 已完成：registry / suite summary / CLI assertions 已更新
- [x] Step 4 已完成：验证、回写与提交已完成

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settlement_mix_runtime
```

通过门槛：

- 新增 portfolio settlement-mix case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过

---

## 9. 风险与遗留项

1. 即使 portfolio settlement-mix runtime 已冻结，也不代表完整 portfolio cash-runtime matrix 已闭环
2. 当前仍未冻结 intraday-credit / margin-buffer / margin-loan 在 portfolio multi-symbol surface 上的 runtime matrix
3. suite-wide `ledger.cash` parity 仍继续 deferred，因为 execution parity / mixed ledger divergence / later settlement convergence 仍可同时存在
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 10. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `61 / 42 / 19`
3. assessment 已明确把 intentional-divergence cash-runtime evidence 扩展为：
   - single-symbol run-end carry
   - multi-symbol run-end cash split
   - single-symbol settlement-lag carry + convergence
   - portfolio same-day proceeds settlement-lag carry + final convergence
   - portfolio same-day proceeds partial-reuse settlement-mix divergence + final convergence
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果、风险与下一步建议
6. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence`
- 是否新增 bridge helper：否；沿用现有 `ShadowCase.sell_cash_settlement_lag` 合同与 current structured ledger evidence-check 机制
- suite summary 实际更新为：`case_count = 61`、`expected_parity_verified = 42`、`intentional_divergence_verified = 19`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `8 passed, 63 deselected, 142 warnings`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `71 passed, 142 warnings`
  - `python -m pytest projects/engine_v2/tests -q` -> `233 passed, 466 warnings`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.27s`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settlement_mix_runtime` -> 全 61 个 case `unexpected_diffs=0`
- 关键冻结结果：
  - 新 case 稳定冻结 `fills[2].metadata.pending_proceeds_before = 1000.0` 与 `fills[2].metadata.buying_power_before = 1000.0`，证明 AAA -> BBB rotation 的 same-day proceeds reuse 仍成立
  - V2 `fills[2].metadata.pending_proceeds_after = 100.0`，说明 BBB entry 只部分复用 AAA sell proceeds，留下 100.0 pending bucket
  - V2 `fills[3].metadata.pending_proceeds_before = 100.0` 与 `fills[3].metadata.pending_proceeds_after = 1090.0`，说明 BBB exit 会在 leftover bucket 之上叠加新的 990.0 pending proceeds
  - V2 `ledger[4].cash = 100.0`、`ledger[4].pending_proceeds = 990.0`、`ledger[4].available_cash = 100.0`、`ledger[4].buying_power = 1090.0`，显式冻结 staggered settlement 下的 mixed `cash + pending_proceeds` row
  - V2 `ledger[5].cash = 1090.0`、`ledger[5].pending_proceeds = 0.0`，说明最后 settlement row 会重新 convergence
  - 同一切片下 `summary / curve / orders / fills` 与 final cash 都能重新 match，因此 replace-gate 现在能继续区分 execution parity、portfolio-level mixed cash-runtime divergence 与 final settlement convergence
- 下一步建议：继续优先补更一般的 portfolio / ledger runtime blind spot 或真实 shadow diff 暴露的新 contract gap，尤其寻找“final end-state 已收敛，但中间 runtime row 会出现更复杂组合状态”的下一条代表性切片；暂不把 `ledger.cash` 仓促提升为 suite-wide expected-parity 合同
