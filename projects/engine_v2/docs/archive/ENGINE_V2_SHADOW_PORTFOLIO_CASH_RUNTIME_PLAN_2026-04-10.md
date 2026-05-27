# Engine V2 shadow portfolio cash runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-10
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结单-symbol run-end `pending_proceeds` carry cash-runtime divergence 后，继续把 replace-gate 从“单个 run-end cash split”推进到更一般的 portfolio cash surface，优先冻结 multi-symbol same-day proceeds rotation 在 execution parity 仍成立时的 run-end cash-state split

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_PLAN_2026-04-10.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 57`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 15`

同时，fixed shadow 已经明确冻结：

- single-symbol run-end `pending_proceeds` carry intentional divergence
- buy/sell `DAY / IOC / FOK / GTC` 最小 order-type / TIF runtime divergence
- multi-symbol same-day proceeds rotation parity

这意味着 replace-gate 已能分别回答：

- 单-symbol run-end cash state 是否会与 V1 settled-cash 口径分叉
- multi-symbol same-day proceeds rotation 在 execution/fills 层面是否还能 parity

但这两类证据之间仍有一个高价值 blind spot：

- **portfolio-level same-day proceeds rotation 目前只冻结了 execution parity，还没有把同一切片里的 run-end cash-state split 冻成固定 intentional divergence**

最典型的例子就是当前 fixed shadow 已存在的：

- `legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity`

这条 parity slice 已经证明：

- V2 会在中途卖出 `AAA` 后，把 `pending_proceeds` 复用于同 execution date 的 `BBB` 买入
- `summary / orders / fills` 仍能和 repo-local V1 bridge 对齐

但如果尝试把 `ledger.cash` 提升到 suite-wide parity diff，这条现有 parity slice 会暴露：

- V1 `ledger[3].cash = 1200.0`
- V2 `ledger[3].cash = 0.0`
- V2 `ledger[3].pending_proceeds = 1200.0`

也就是说：

- **同一个 multi-symbol same-day proceeds portfolio slice，可以同时表现为 execution parity 与 cash-runtime divergence**

如果 fixed shadow 还不显式冻结这条 split，那么 replace-gate 仍无法稳定回答：

- “same-day proceeds rotation 已经 parity 时，run-end cash state 会不会其实已经不同？”
- “portfolio-level same-day proceeds blind spot，到底哪些部分是 parity、哪些部分是 intentional divergence？”

---

## 2. 为什么这轮优先做它

这轮优先补 portfolio cash-runtime blind spot，收益高在于：

1. 它直接承接上一轮 single-symbol cash-runtime case  
   上一轮只证明了最小 run-end carry split 存在；这一轮要继续证明该 split 不是 isolated single-symbol artifact，而会真实出现在 portfolio-level same-day proceeds rotation 上。
2. 它比单-symbol run-end carry 更一般  
   该切片同时覆盖 multi-symbol rotation、same-day proceeds reuse 与 final run-end cash split，比纯单-symbol round-trip 更接近真实 portfolio surface。
3. 它能把“execution parity”和“cash-runtime divergence”在同一切片内显式拆开  
   这正是当前 assessment 里最需要澄清的点：不能因为 `summary / fills` 仍 match，就误判 cash parity 也已经成立。
4. 它仍然能在当前 fixed shadow 基础设施内小步推进  
   无需重开 `Phase 4`，也无需把 `ledger.cash` 直接推成 suite-wide 合同，只要新增 1 个 intentional-divergence case 即可把这条 blind spot 固化。

---

## 3. 目标

**把 fixed shadow 再推进一小步：在保留现有 same-day proceeds parity case 的同时，新增 1 个 portfolio-level same-day proceeds cash-runtime intentional-divergence case，显式冻结“execution parity 仍成立，但 run-end cash-state 已分叉”的最小 multi-symbol rotation 证据。**

本轮完成后应做到：

1. 新增 1 个 portfolio cash-runtime intentional-divergence case：
   - `legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence`
2. fixed shadow suite 从 `57` 个 case 扩到 `58` 个 case
3. `intentional_divergence_verified` 从 `15` 增到 `16`
4. replace-gate 现能同时回答：
   - same-day proceeds rotation 的 execution parity 是否成立
   - 同一切片在 run end 是否会仍然分叉为 `cash=0 + pending_proceeds>0`
5. 本轮同时明确：
   - 现有 `legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity` 保持不变
   - suite-wide `ledger.cash` parity 继续 deferred，不仓促提升为全局合同

---

## 4. 本轮范围

### 4.1 要做

1. 新增 multi-symbol same-day proceeds run-end carry intentional-divergence case
2. 为该 divergence 冻结 machine-checkable V2 evidence checks，至少覆盖：
   - same-day proceeds reuse evidence
   - run-end `cash / pending_proceeds / available_cash / buying_power` evidence
3. 保留原有 same-day proceeds parity case，不改语义
4. 更新 registry、suite manifest summary、reason counts、coverage axis counts 与 CLI tests
5. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 快照

### 4.2 不做

- 不把 `legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity` 改成 intentional divergence
- 不把 `ledger.cash` 推成 suite-wide expected-parity 合同
- 不扩 settlement-lag / intraday-credit / margin-buffer cash-runtime matrix
- 不重开 `Phase 4 forced-closeout / house-rule`
- 不扩 short / borrow / locate shadow surface

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_CASH_RUNTIME_PLAN_2026-04-10.md`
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
- 明确这轮从单-symbol run-end carry 继续推进到 portfolio-level same-day proceeds cash-runtime split
- 明确现有 same-day proceeds parity case 保持不变，本轮只新增 complementary intentional-divergence evidence

### Step 2 - 扩 shadow portfolio cash runtime contract

- 新增 `legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence`
- 让 case 同时冻结：
  - 中途 same-day proceeds reuse evidence
  - 终局 run-end `pending_proceeds` carry evidence
- 让 case 保持 “`summary / orders / fills` 仍 match，但 run-end cash state 已 intentional divergence” 的最小 multi-symbol portfolio 切片

### Step 3 - 收口测试合同

- 更新 registry、suite manifest summary、reason counts 与 coverage axis counts
- 为新 case 补 CLI-level assertions
- 固定 `summary / curve / orders / fills match + intentional_divergence_explanation verified`
- 固定 same-day proceeds reuse 与 run-end carry 的 evidence path / value assertions

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 7. 实施进度

- [x] Step 1 已完成：本轮 blind spot 已定义为 multi-symbol same-day proceeds portfolio cash-runtime split
- [x] Step 2 已完成：portfolio-level same-day proceeds cash-runtime divergence case 与 evidence 已落地
- [x] Step 3 已完成：suite manifest summary、reason counts、coverage axis counts 与 CLI assertions 已同步更新
- [x] Step 4 已完成：targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite 已验证通过，文档已回写并提交保存

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_cash_runtime
```

通过门槛：

- 新增 portfolio-level same-day proceeds cash-runtime divergence case 通过
- existing same-day proceeds parity case 保持通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过

---

## 9. 风险与遗留项

1. 本轮即使冻结 same-day proceeds rotation 的 run-end cash split，也不等于完整 portfolio cash-runtime matrix 已冻结
2. 即使 multi-symbol same-day proceeds cash-runtime split 已有 fixed evidence，也不代表 settlement-lag / intraday-credit / margin-buffer matrix 已收口
3. suite-wide `ledger.cash` parity 暂不成立，说明 current replace-gate 仍需继续区分“execution parity / equity parity / cash-runtime parity”
4. 本轮仍然是 replace-gate evidence 扩充，不是 production rollout gate

---

## 10. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `58 / 42 / 16`
3. replace-gate assessment 已明确写清：same-day proceeds parity case 仍不能直接推出 cash parity
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果、风险与下一步建议
6. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence`
- 是否新增 bridge helper：否；沿用现有 structured ledger + intentional-divergence evidence contract
- suite summary 实际更新为：`case_count = 58`、`expected_parity_verified = 42`、`intentional_divergence_verified = 16`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `5 passed, 63 deselected, 136 warnings`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `68 passed, 136 warnings`
  - `python -m pytest projects/engine_v2/tests -q` -> `230 passed, 460 warnings`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.11s`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_cash_runtime` -> 全 58 个 case `unexpected_diffs=0`
- 关键冻结结果：
  - 新 case 稳定冻结 `fills[2].metadata.pending_proceeds_before = 1000.0` 与 `fills[2].metadata.buying_power_before = 1000.0`，证明 same-day proceeds reuse 仍在 rotation 中成立
  - 同一切片同时稳定冻结 `fills[3].metadata.pending_proceeds_after = 1200.0`、`ledger[3].cash = 0.0`、`ledger[3].pending_proceeds = 1200.0`、`ledger[3].available_cash = 0.0` 与 `ledger[3].buying_power = 1200.0`
  - 现有 `legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity` 保持不变，说明 replace-gate 现在能在同一 portfolio slice 内明确区分 execution parity 与 cash-runtime divergence
- 下一步建议：优先继续补更一般的 portfolio cash-runtime / ledger-runtime blind spot，寻找“execution parity 仍成立但 cash state 已分叉”的下一条代表性切片；暂不把 `ledger.cash` 仓促提升为 suite-wide expected-parity 合同
