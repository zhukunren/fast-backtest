# Engine V2 shadow portfolio settlement-lag runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-11
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 single-symbol settlement-lag carry + convergence 与 multi-symbol same-day proceeds run-end cash split 后，继续把 replace-gate 从“single-symbol ledger-runtime divergence”推进到“portfolio-level same-day proceeds rotation 在最终 end-state 已重新收敛时，中间 ledger-runtime 仍然分叉”的更高价值 blind spot

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-10.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 59`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 17`

当前 fixed shadow 已经明确冻结：

- single-symbol run-end `pending_proceeds` carry
- multi-symbol same-day proceeds rotation 在 run end 的 cash-state split
- single-symbol settlement-lag two-day carry + later settlement convergence

这意味着 replace-gate 已经能分别回答：

1. 最小 run-end split 是否存在
2. portfolio same-day proceeds rotation 在 execution parity 仍成立时，run end 是否会 split
3. single-symbol settlement lag 下，中间多个 ledger row 是否会先分叉，再在更晚 settlement 日重新收敛

但这里仍剩一个更高收益的 blind spot：

- **目前还没有把“portfolio-level same-day proceeds rotation + settlement lag”这一条更一般 runtime path 冻成 fixed evidence**

也就是说，当前 still missing 的问题是：

- 如果同一个 multi-symbol rotation slice：
  - execution parity 成立
  - final end-equity 仍与 V1 一致
  - 甚至 run end 也已经因为额外 trading days 而重新收敛
- 那么 V2 与 V1 是否仍可能在中间多个 ledger row 上真实分叉，只是如果只看 final row 就会误以为两者 cash-runtime 已完全一致？

上一轮 single-symbol settlement-lag case 已经证明“最终会收敛，也不代表过程中没分叉”；但它仍然只是 single-symbol。  
当前 portfolio same-day proceeds run-end case 已经证明“portfolio rotation 也会分叉”；但它停在 run end，还没有证明 **同一个 portfolio slice 在补足 settlement dates 后，最终虽然收敛，中间 runtime 仍持续分叉**。

这条 blind spot 的收益高在于：

1. 它把前两轮 cash-runtime supporting line 合成到一个更一般的 portfolio slice  
   不再是单-symbol，也不再只停在 run-end snapshot。
2. 它直接回答 replace-gate 最容易被误判的一种情况  
   “final end state 都一样了，是不是就说明 runtime 也没问题？”——答案并不一定。
3. 它比继续机械扩 terminal target-resolution 组合更值钱  
   因为当前最核心剩余不确定性已经逐步转到 portfolio / ledger runtime surface，而不是继续给已相对密集的 target-kind × action matrix 堆相似 case。

---

## 2. 为什么这轮优先做它

这轮优先补 portfolio settlement-lag runtime blind spot，主要因为：

1. **它是上一轮 single-symbol settlement-lag case 的自然下一跳**  
   上一轮回答的是“single-symbol 会不会中间分叉、后续收敛”；这一轮回答的是“portfolio same-day proceeds rotation 会不会也出现同类路径”。
2. **它比单-symbol settlement-lag 更接近真实 portfolio surface**  
   同时包含：
   - multi-symbol rotation
   - same-day proceeds reuse
   - final sell pending-proceeds carry
   - later settlement convergence
3. **它能冻结一种更隐蔽的 divergence**  
   不只是 final row split，而是：
   - final row 可能已经重新 match
   - 但中间 row 仍然长期不 match
4. **实现成本可控**  
   上一轮已经把 `ShadowCase.sell_cash_settlement_lag` 落地，这轮只需要新增 1 个 portfolio case 与对应 evidence checks，无需再改核心 shadow contract。

---

## 3. 目标

**新增 1 个 portfolio-level settlement-lag intentional-divergence case，把“same-day proceeds rotation 的 execution parity 仍成立，但 final ledger 已重新收敛时，中间 ledger rows 仍因 settlement lag 持续分叉”的最小 fixed evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - `legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence`
2. fixed shadow suite 从 `59` 个 case 扩到 `60` 个 case
3. `intentional_divergence_verified` 从 `17` 增到 `18`
4. replace-gate 现能同时回答：
   - same-day proceeds rotation 的 execution parity 是否成立
   - same slice 在 run end 是否可能 split
   - same slice 在 run end 已补足 settlement dates 后，即使 final cash 重新 match，中间 ledger-runtime 是否仍会分叉
5. 本轮同时明确：
   - 现有 `legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity` 保持不变
   - 现有 `legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence` 保持不变
   - suite-wide `ledger.cash` parity 继续 deferred

---

## 4. 本轮范围

### 4.1 要做

1. 新增 multi-symbol same-day proceeds + settlement-lag runtime intentional-divergence case
2. 为该 divergence 冻结 machine-checkable V2 evidence checks，至少覆盖：
   - same-day proceeds reuse evidence
   - final BBB sell 后的 `pending_proceeds_after`
   - 中间 carry row 的 `cash / pending_proceeds / available_cash / buying_power`
   - 最后 settlement convergence row 的 `cash / pending_proceeds`
3. 更新 registry、suite manifest summary、reason counts、coverage axis counts 与 CLI tests
4. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 快照

### 4.2 不做

- 不改现有 same-day proceeds parity case
- 不改现有 run-end cash split case
- 不扩 intraday-credit / margin-buffer / margin-loan portfolio runtime matrix
- 不重开 `Phase 4 forced-closeout / house-rule`
- 不把 `ledger.cash` 推成 suite-wide expected-parity 合同

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-11.md`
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
- 明确这轮补的是 portfolio-level same-day proceeds + settlement-lag runtime
- 明确这轮要冻结的是“intermediate divergence + final convergence”，而不只是再加一条 final-row split

### Step 2 - 新增 portfolio settlement-lag shadow case

- 新增 `legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence`
- 让 case 同时冻结：
  - `AAA -> BBB` same-day proceeds reuse
  - BBB sell 之后的 pending-proceeds carry
  - 下一 ledger row 上的 carry continuation
  - 最后 settlement row 的 convergence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts 与 coverage axis counts
- 新增 CLI assertions，固定：
  - `summary / curve / orders / fills` 仍 match
  - 中间 ledger rows intentional divergence verified
  - final ledger row 重新 convergence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 7. 实施进度

- [x] Step 1 已完成：blind spot 已锁定为 portfolio same-day proceeds + settlement-lag runtime divergence + final convergence
- [x] Step 2 已完成：portfolio settlement-lag intentional-divergence case 已新增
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
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settlement_lag_runtime
```

通过门槛：

- 新增 portfolio settlement-lag case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过

---

## 9. 风险与遗留项

1. 即使 portfolio-level settlement-lag runtime 已冻结，也不代表完整 portfolio cash-runtime matrix 已闭环
2. 当前仍未冻结 intraday-credit / margin-buffer / margin-loan 在 portfolio multi-symbol surface 上的 runtime matrix
3. suite-wide `ledger.cash` parity 仍继续 deferred，因为 execution parity / intermediate ledger divergence / later settlement convergence 仍可同时存在
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 10. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `60 / 42 / 18`
3. assessment 已明确把 intentional-divergence cash-runtime evidence 扩展为：
   - single-symbol run-end carry
   - multi-symbol run-end cash split
   - single-symbol settlement-lag carry + convergence
   - portfolio same-day proceeds settlement-lag runtime divergence + final convergence
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果、风险与下一步建议
6. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence`
- 是否新增 bridge helper：否；沿用上一轮已落地的 `ShadowCase.sell_cash_settlement_lag` 合同与现有 structured ledger evidence-check 机制
- suite summary 实际更新为：`case_count = 60`、`expected_parity_verified = 42`、`intentional_divergence_verified = 18`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `7 passed, 63 deselected, 140 warnings`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `70 passed, 140 warnings`
  - `python -m pytest projects/engine_v2/tests -q` -> `232 passed, 464 warnings`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.16s`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settlement_lag_runtime` -> 全 60 个 case `unexpected_diffs=0`
- 关键冻结结果：
  - 新 case 稳定冻结 `fills[2].metadata.pending_proceeds_before = 1000.0` 与 `fills[2].metadata.buying_power_before = 1000.0`，证明 AAA -> BBB rotation 的 same-day proceeds reuse 仍成立
  - V2 `fills[3].metadata.pending_proceeds_after = 1200.0`，说明 BBB exit 后 proceeds 先进入 pending-proceeds 路径
  - V2 `ledger[3].cash = 0.0`、`ledger[3].pending_proceeds = 1200.0`
  - V2 `ledger[4].pending_proceeds = 1200.0`、`ledger[4].available_cash = 0.0`、`ledger[4].buying_power = 1200.0`
  - V2 `ledger[5].cash = 1200.0`、`ledger[5].pending_proceeds = 0.0`，说明最后 settlement row 会重新 convergence
  - 同一切片下 `summary / curve / orders / fills` 与 final cash 都能重新 match，因此 replace-gate 现在能显式区分 execution parity、intermediate portfolio ledger divergence 与 final settlement convergence
- 下一步建议：继续优先补更一般的 portfolio / ledger runtime blind spot 或真实 shadow diff 暴露的新 contract gap，尤其寻找“final end-state 已收敛但中间 runtime 仍明显分叉”的下一条代表性切片；暂不把 `ledger.cash` 仓促提升为 suite-wide expected-parity 合同
