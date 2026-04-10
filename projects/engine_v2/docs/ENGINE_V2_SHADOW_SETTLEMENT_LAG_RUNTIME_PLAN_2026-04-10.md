# Engine V2 shadow settlement-lag ledger runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-10
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 single-symbol run-end carry 与 portfolio same-day proceeds run-end cash split 后，继续把 replace-gate 从“run-end cash-state divergence”推进到“跨交易日 pending_proceeds carry + 后续 settlement convergence”的更一般 ledger-runtime blind spot

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_CASH_RUNTIME_PLAN_2026-04-10.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 58`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 16`

当前 fixed shadow 已经明确冻结：

- single-symbol run-end `pending_proceeds` carry intentional divergence
- multi-symbol same-day proceeds rotation 在 execution parity 仍成立时的 run-end cash-state split

这说明 replace-gate 已经能回答：

- run end 那一刻，V2 是否会把 proceeds 保留在 `pending_proceeds`
- 同一 portfolio rotation slice 是否会同时表现为 execution parity 与 cash-runtime divergence

但这里仍剩一个更一般、且收益更高的 ledger-runtime blind spot：

- **现在冻结的 cash-runtime evidence 仍主要集中在 run end；还没有把“跨多个交易日继续 carry pending_proceeds，随后再 settlement 回 settled cash”的路径冻成 fixed shadow evidence**

这意味着 current replace-gate 仍缺一块：

- 如果 execution parity、summary parity、最终 equity parity 都成立，V2 与 V1 的 ledger-runtime 是否仍可能在中间数个交易日持续分叉，然后又在后续 settlement 日重新收敛？

这条盲区的价值高于继续机械扩 terminal target-resolution 组合，因为：

1. 它直接承接上一轮 portfolio cash-runtime blind spot  
   上一轮已经证明“execution parity 不等于 run-end cash parity”；这一轮继续证明“即使最终又收敛，过程中 ledger-runtime 仍会真实分叉”。
2. 它比 run-end carry 更一般  
   run-end carry 只冻结最终截面；settlement-lag runtime 会冻结 carry 过程、持续时间与后续 settlement convergence。
3. 它更接近真实 broker-level 现金语义  
   replace-gate 不应只知道“最后一行不一样”，还应知道“什么时候开始不同、不同持续多久、何时重新对齐”。
4. 它仍能在当前 fixed shadow 基础设施内小步推进  
   只需要为 shadow case 增加最小 `sell_cash_settlement_lag` 配置，并新增 1 个 intentional-divergence case，无需重开 `Phase 4`。

---

## 2. 为什么这轮优先做它

这轮优先补 settlement-lag ledger-runtime blind spot，原因是：

1. **收益高于继续扩局部 target-resolution 组合**  
   当前 terminal `missing / unsupported / future / incompatible` action matrix 已相对密集；再继续机械加 case，边际收益明显下降。
2. **它补的是 assessment 明确点名的 cash-runtime matrix 缺口**  
   当前 assessment 已经写明，suite-wide `ledger.cash` parity 仍不能提升为全局合同；下一步更合理的方向是继续补更一般 portfolio / ledger runtime evidence。
3. **它能把 divergence 与 convergence 一起冻结**  
   这比单纯再加一条 run-end carry 更强，因为它同时冻结：
   - carry 开始出现的时点
   - carry 在中间交易日继续存在
   - 后续 settlement 日重新回到 `cash>0, pending_proceeds=0`
4. **它实现成本可控**  
   当前 V2 已公开支持 `RunSpec.sell_cash_settlement_lag`，shadow 只缺最小 case-level 参数透传与 evidence checks。

---

## 3. 目标

**新增 1 个 settlement-lag ledger-runtime intentional-divergence case，把“execution parity 仍成立，但中间交易日 cash/pending_proceeds 已分叉，且后续 settlement 日重新收敛”的最小 fixed evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - `legacy_next_open_settlement_lag_two_day_carry_divergence`
2. fixed shadow suite 从 `58` 个 case 扩到 `59` 个 case
3. `intentional_divergence_verified` 从 `16` 增到 `17`
4. replace-gate 现能同时回答：
   - run-end carry 是否存在
   - portfolio same-day proceeds rotation 是否会在 run end split
   - two-day settlement lag 下，pending proceeds 是否会跨多个 ledger row 持续 carry，并在更晚 settlement 日重新并回 cash
5. shadow case manifest / suite manifest 现显式暴露：
   - `sell_cash_settlement_lag = 2`
   - settlement-lag coverage axis / reason summary

---

## 4. 本轮范围

### 4.1 要做

1. 为 `ShadowCase` 增加最小 `sell_cash_settlement_lag` 配置，并把它透传到 V2 `RunSpec`
2. 在 case manifest `input_summary` 中记录 settlement lag
3. 新增 `legacy_next_open_settlement_lag_two_day_carry_divergence`
4. 为该 divergence 冻结 machine-checkable evidence，至少覆盖：
   - sell fill 后 `pending_proceeds_after`
   - 中间两个 ledger row 上的 `cash / pending_proceeds / available_cash / buying_power`
   - settlement 日 ledger row 上的 `cash / pending_proceeds`
5. 更新 registry、suite manifest summary、reason counts、coverage axis counts 与 CLI tests
6. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 快照

### 4.2 不做

- 不把 `ledger.cash` 提升为 suite-wide expected-parity 合同
- 不顺手扩 intraday-credit / margin-buffer / margin-loan cash-runtime matrix
- 不重开 `Phase 4 forced-closeout / house-rule`
- 不扩 short / borrow / locate shadow surface
- 不把当前 supporting mainline 改造成主项目接入工作

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-10.md`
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
- 明确这轮主线是 settlement-lag ledger-runtime blind spot
- 明确这轮补的是“carry + convergence”路径，而不只是再加一条 run-end split

### Step 2 - 扩 shadow settlement-lag contract

- 为 `ShadowCase` 增加最小 `sell_cash_settlement_lag` 参数
- 在 `_build_v2_request()` 中透传到 `RunSpec`
- 在 case manifest `input_summary` 中显式写出 lag 值

### Step 3 - 新增 fixed shadow case

- 新增 `legacy_next_open_settlement_lag_two_day_carry_divergence`
- 让 case 保持：
  - `summary / curve / orders / fills` 仍 match
  - V1 仍表现为 immediate settled cash
  - V2 在中间 ledger row 上表现为 `cash=0 + pending_proceeds>0`
  - V2 在 settlement 日 ledger row 上重新回到 `cash>0 + pending_proceeds=0`

### Step 4 - 收口测试合同

- 更新 stable registry tuple、suite manifest summary、reason counts 与 coverage axis counts
- 为新 case 补 CLI-level assertions
- 固定 settlement-lag carry 与 later settlement convergence 的 evidence path / value assertions

### Step 5 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 7. 实施进度

- [x] Step 1 已完成：blind spot 已锁定为 settlement-lag ledger-runtime divergence + later settlement convergence
- [x] Step 2 已完成：shadow case-level `sell_cash_settlement_lag` 配置已落地并透传到 `RunSpec`
- [x] Step 3 已完成：settlement-lag intentional-divergence case 已新增
- [x] Step 4 已完成：registry / suite summary / CLI assertions 已更新
- [x] Step 5 已完成：验证、回写与提交已完成

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_settlement_lag_runtime
```

通过门槛：

- 新增 settlement-lag case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过

---

## 9. 风险与遗留项

1. 即使 settlement-lag carry + convergence 已冻结，也不代表完整 cash-runtime matrix 已闭环
2. 当前仍未冻结 intraday-credit / margin-buffer / margin-loan 的多日 ledger-runtime matrix
3. suite-wide `ledger.cash` parity 仍继续 deferred，因为已知 fixed evidence 仍显示 execution parity / equity parity / cash-runtime parity 可以脱钩
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 10. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `59 / 42 / 17`
3. assessment 已明确把 intentional-divergence cash-runtime evidence 扩展为：
   - run-end carry
   - portfolio same-day proceeds run-end split
   - settlement-lag multi-day carry + later settlement convergence
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果、风险与下一步建议
6. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：`legacy_next_open_settlement_lag_two_day_carry_divergence`
- 是否新增 bridge helper：否；repo-local V1 fixed bridge 继续保持 immediate-settled cash，对应 divergence 由新增的 `ShadowCase.sell_cash_settlement_lag` 透传与 evidence checks 承载
- suite summary 实际更新为：`case_count = 59`、`expected_parity_verified = 42`、`intentional_divergence_verified = 17`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `5 passed, 64 deselected, 138 warnings`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `69 passed, 138 warnings`
  - `python -m pytest projects/engine_v2/tests -q` -> `231 passed, 462 warnings`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.13s`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_settlement_lag_runtime` -> 全 59 个 case `unexpected_diffs=0`
- 关键冻结结果：
  - 新 case 稳定冻结 `fills[1].metadata.pending_proceeds_after = 120.0`，说明 sell fill 后 proceeds 会先进入 `pending_proceeds`
  - V2 `ledger[2].cash = 0.0`、`ledger[2].pending_proceeds = 120.0`、`ledger[2].available_cash = 0.0`、`ledger[2].buying_power = 120.0`
  - V2 `ledger[3].pending_proceeds = 120.0` 继续稳定，说明 carry 不是仅 run-end 截面，而会跨多个 ledger row 持续存在
  - V2 `ledger[4].cash = 120.0`、`ledger[4].pending_proceeds = 0.0`，说明后续 settlement 日会重新收敛回 settled-cash 口径
  - 同一切片下 `summary / curve / orders / fills` 仍 match，说明 replace-gate 现在能显式区分 execution parity、intermediate ledger divergence 与 later settlement convergence
- 下一步建议：继续优先补更一般的 portfolio / ledger runtime blind spot 或真实 shadow diff 暴露的新 contract gap；暂不把 `ledger.cash` 仓促提升为 suite-wide expected-parity 合同
