# Engine V2 shadow cash runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-10
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已补齐最小 `DAY / IOC / FOK / GTC` order-type / TIF runtime evidence 后，继续把 replace-gate 从“只看成交/拒单/净值”推进到更一般的 broker cash runtime surface，优先冻结 run-end `pending_proceeds` carry blind spot；若 suite-wide `ledger.cash` parity 还不稳定，则先以 case-local evidence 方式收口

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_DAY_LIMIT_RUNTIME_PLAN_2026-04-10.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 56`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 14`

同时，fixed shadow 已经把最小 order-type / TIF runtime evidence 补到：

- buy/sell `DAY` limit single-bar expiry
- buy/sell `IOC` immediate expiry
- `FOK` insufficient depth
- later-bar `GTC` limit cross

这意味着 replace-gate 现在已经能回答：

- 订单是否成交
- 是否拒单
- 成交/拒单背后的最小 side-specific runtime contract

但这条线仍有一个高价值 blind spot：

- **cash runtime 仍主要停留在 end_equity / curve 层，而没有把最小 cash trail 冻进 fixed shadow**

最典型的例子就是 V2 baseline 里的 `pending_proceeds_carry_at_run_end`：

- V1/legacy 视角往往把 run-end 卖出结果直接表现为 settled cash
- V2 会把这部分金额保留在 `pending_proceeds`，同时 `cash=0`、`available_cash=0`、`buying_power=120`
- 两边 `end_equity` 可以完全一致，但 broker cash runtime contract 已经分叉

如果 fixed shadow 还不显式冻结这类差异，那么 replace-gate 仍无法稳定回答：

- “净值一致时，V1/V2 的 run-end cash state 是否其实已经不同？”
- “same-day proceeds / run-end carry 这类 portfolio cash surface，到底是 parity、还是 intentional divergence？”

---

## 2. 为什么这轮优先做它

这轮优先补 cash runtime blind spot，收益高在于：

1. 它正好承接上一轮已经补齐的 order-type runtime closure  
   现在不应该再机械补更多局部 execution branch，而应开始回答“成交之后，现金语义是否一致”。
2. 它属于更一般的 runtime / portfolio surface  
   不是 forced-closeout / short / house-rule 的大状态空间，但已经明显超出单纯 order-type 是否成交。
3. 它仍然可以在当前 fixed shadow 基础设施内小步推进  
   即使 suite-wide `ledger.cash` parity 还不能直接提升为全局合同，也可以先通过 intentional-divergence evidence 把最小 cash runtime split 冻住。
4. 它能帮助确认“哪些 case 其实还不能安全提升为 cash parity”  
   如果一旦把 `ledger.cash` 推入全局 diff 就导致多条现有 parity slice 反复报 diff，那么说明 replace-gate 还应先冻结 cash divergence，而不是假设 cash parity 已成立。

---

## 3. 目标

**把 fixed shadow 再推进一小步：先新增 run-end pending-proceeds carry intentional-divergence case，并明确 cash runtime 目前以 case-local evidence 收口，而不是仓促提升为 suite-wide parity 合同。**

本轮完成后应做到：

1. 新增 1 个 cash runtime intentional-divergence case：
   - `legacy_next_open_pending_proceeds_carry_at_run_end_divergence`
2. fixed shadow suite 从 `56` 个 case 扩到 `57` 个 case
3. `intentional_divergence_verified` 从 `14` 增到 `15`
4. replace-gate 现能回答：
   - run-end sell proceeds 在 V2 是否会稳定保留为 `pending_proceeds`
   - 即使 `summary/curve` 仍 match，ledger cash state 是否已经 intentional divergence
5. 本轮同时明确：
   - suite-wide `ledger.cash` parity 先不提升为固定合同
   - 因为 current shadow assessment 已显示多条现有 round-trip parity slice 会在 run-end proceeds carry 上分叉

---

## 4. 本轮范围

### 4.1 要做

1. 新增 run-end `pending_proceeds` carry intentional-divergence case
2. 为该 divergence 补 machine-checkable V2 evidence checks
3. 记录并落盘：suite-wide `ledger.cash` parity 当前仍 deferred
4. 更新 registry、suite manifest summary、reason counts、coverage axis counts 与 CLI tests
5. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 快照

### 4.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不扩 settlement-lag matrix
- 不扩 intraday credit / margin buffer / maintenance margin shadow matrix
- 不扩 short / borrow / locate shadow surface
- 不把 ledger diff 一次性扩成全部 cash fields 全比较
- 不把 `ledger.cash` 直接提升成 suite-wide expected-parity 合同

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_PLAN_2026-04-10.md`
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
- 明确这轮不再追加 order-type / TIF 局部组合，而是转向 cash runtime blind spot
- 明确本轮核心对象是 run-end `pending_proceeds` carry 与最小 `ledger.cash` 对照

### Step 2 - 扩 shadow cash runtime contract

- 新增 `legacy_next_open_pending_proceeds_carry_at_run_end_divergence`
- 为 V2 run-end `pending_proceeds / cash / available_cash / buying_power` 冻结 case-local evidence
- 让 case 保持 “`summary/curve/fills` 仍 match，但 cash runtime state 已 intentional divergence” 的最小切片
- 如果 suite-wide `ledger.cash` parity 仍不稳定，就在本轮明确保持 deferred

### Step 3 - 收口测试合同

- 更新 registry、suite manifest summary、reason counts 与 coverage axis counts
- 为新 case 补 CLI-level assertions
- 固定 `summary/curve/fills match + intentional_divergence_explanation verified` 这一类断言
- 固定 run-end `pending_proceeds` evidence 路径与数值断言

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 7. 实施进度

- [x] Step 1 已完成：本轮 blind spot 已定义为 cash runtime / run-end `pending_proceeds` carry coverage
- [x] Step 2 已完成：run-end pending-proceeds divergence case 与 case-local cash-runtime evidence 已落地
- [x] Step 3 已完成：suite manifest summary、reason counts、coverage axis counts 与 CLI assertions 已同步更新
- [x] Step 4 已完成：targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite 已验证通过，文档已回写并提交保存

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "pending_proceeds or ledger or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_cash_runtime
```

通过门槛：

- 新增 run-end pending-proceeds cash-runtime divergence case 通过
- existing same-day proceeds parity 保持通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过

---

## 9. 风险与遗留项

1. 本轮即使把 run-end `pending_proceeds` carry 冻结为 intentional divergence，也不等于完整 cash surface 已冻结
2. 即使 run-end `pending_proceeds` 已有 fixed evidence，也不代表 settlement-lag / intraday-credit / margin-buffer matrix 已收口
3. suite-wide `ledger.cash` parity 暂不成立，说明 current replace-gate 还需要继续区分“equity parity”和“cash runtime parity”
4. 本轮仍然是 replace-gate evidence 扩充，不是 production rollout gate

---

## 10. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `57 / 42 / 15`
3. replace-gate assessment 已明确写清 suite-wide `ledger.cash` parity 继续 deferred 的原因
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果、风险与下一步建议
6. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：`legacy_next_open_pending_proceeds_carry_at_run_end_divergence`
- 是否新增 bridge helper：否；沿用现有 structured ledger + intentional-divergence evidence contract
- suite summary 实际更新为：`case_count = 57`、`expected_parity_verified = 42`、`intentional_divergence_verified = 15`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "pending_proceeds or ledger or registry_is_stable or summarizes_coverage_contract"` -> `4 passed, 63 deselected, 134 warnings`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `67 passed, 134 warnings`
  - `python -m pytest projects/engine_v2/tests -q` -> `229 passed, 458 warnings`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.10s`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_cash_runtime` -> 全 57 个 case `unexpected_diffs=0`
- 关键冻结结果：
  - 新 case 稳定冻结 `ledger[2].cash = 0.0`、`ledger[2].pending_proceeds = 120.0`、`ledger[2].available_cash = 0.0`、`ledger[2].buying_power = 120.0`
  - assessment 已同步确认 suite-wide `ledger.cash` parity 继续 deferred，因为多条 current round-trip parity slice 仍会在 run-end proceeds carry 上与 V2 cash state 分叉
- 下一步建议：优先继续补更一般的 cash-runtime / portfolio surface blind spot，先区分 equity parity 与 cash-runtime parity；暂不把 `ledger.cash` 仓促提升为 suite-wide expected-parity 合同
