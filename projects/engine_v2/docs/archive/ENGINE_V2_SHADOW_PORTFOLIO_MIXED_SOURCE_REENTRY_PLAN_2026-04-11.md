# Engine V2 shadow portfolio mixed-source reentry blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-11
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 portfolio partial-reuse settlement-mix row 后，继续把 replace-gate 从“能看到 mixed `cash + pending_proceeds` row”推进到“后续买单会真实消费 mixed funding source”的更隐蔽 blind spot

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLEMENT_MIX_RUNTIME_PLAN_2026-04-11.md` 完成后，fixed shadow suite 已有：

- `case_count = 61`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 19`

当前 fixed shadow 已经明确冻结：

- single-symbol run-end `pending_proceeds` carry
- multi-symbol same-day proceeds rotation 在 run end 的 cash-state split
- single-symbol settlement-lag carry + later settlement convergence
- portfolio same-day proceeds settlement-lag carry + final convergence
- portfolio partial-reuse settlement-mix row：`cash > 0` 且 `pending_proceeds > 0`

但这里还缺一条更隐蔽、也更高价值的 blind spot：

- **当前还没有把“后续 re-entry 买单会真实消费 mixed funding source”这一条 runtime path 冻成 fixed evidence**

也就是说，当前 still missing 的问题是：

- 如果同一个 multi-symbol rotation slice：
  - earlier sell proceeds 先部分被复用；
  - 某个中间 runtime row 已经形成 `cash > 0` 与 `pending_proceeds > 0` 的 mixed split；
  - 后面又出现一笔新的 buy order；
- 那么 V2 是否会：
  - 在 fill metadata 里真实暴露 `settled_cash_before > 0`
  - 同时又暴露 `pending_proceeds_before > 0`
  - 并且用两者合并后的 `buying_power` 完成买入

上一轮 portfolio settlement-mix case 已证明：
在 staggered settlement 下，V2 会出现 mixed `cash + pending_proceeds` row。

但它仍然只是“状态可见性”证据，还没有回答更关键的问题：

- **这个 mixed row 只是静态 ledger snapshot，还是会真实影响后续买单的资金来源路径？**

这条 blind spot 的收益高在于：

1. 它比单纯 ledger snapshot 更接近真实 execution runtime
   因为它冻结的是“买单如何被资金路径驱动”，不是只看 row 上长什么样。
2. 它能直接反驳更常见的误判
   “既然后续买单最终也成交了，那资金路径应该和 V1 一样。”——答案并不一定。
3. 它比继续堆更多 static settlement row 更值钱
   因为现在更缺的是 runtime funding path 证据，而不是再多一条相似的 ledger carry row。

---

## 2. 为什么这轮优先做它

这轮优先补 portfolio mixed-source reentry blind spot，主要因为：

1. **它是上一轮 settlement-mix case 的自然下一跳**
   上一轮回答“mixed row 会不会存在”；这一轮回答“mixed row 会不会继续驱动后续买单”。
2. **它把 portfolio cash-runtime blind spot 从 ledger row 推进到 fill-time funding path**
   同时包含：
   - multi-symbol rotation
   - same-day proceeds reuse
   - partial reuse leftover
   - staggered settlement release
   - later buy funded by both settled cash and pending proceeds
3. **它能冻结一种更隐蔽的 divergence**
   后续 re-entry 在 post-fill end-of-day ledger 上可能重新看起来和 V1 很像，
   但 pre-fill funding path 已经不同。
4. **实现成本仍可控**
   现有 `ShadowCase.sell_cash_settlement_lag`、structured fill metadata 与 evidence-check 机制已经足以承载这条 case，无需新增 bridge helper。

---

## 3. 目标

**新增 1 个 portfolio-level mixed-source reentry intentional-divergence case，把“same-day proceeds partial reuse 形成 mixed funding source 后，后续 buy 会真实消费 `settled_cash + pending_proceeds` 的组合路径，最终仍可再次收敛”的 fixed evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
2. fixed shadow suite 从 `61` 个 case 扩到 `62` 个 case
3. `intentional_divergence_verified` 从 `19` 增到 `20`
4. replace-gate 现能继续同时回答：
   - same-day proceeds rotation 的 execution parity 是否成立
   - same slice 在 settlement-lag 下是否会出现 mixed `cash + pending_proceeds` row
   - same slice 的后续买单是否会真实消费 mixed funding source
5. 本轮同时明确：
   - 现有 `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence` 保持不变
   - suite-wide `ledger.cash` parity 继续 deferred
   - 这轮优先冻结 fill-time funding path，而不是再机械扩 static cash-runtime row

---

## 4. 本轮范围

### 4.1 要做

1. 新增 multi-symbol same-day proceeds partial-reuse mixed-source reentry intentional-divergence case
2. 为该 divergence 冻结 machine-checkable V2 evidence checks，至少覆盖：
   - BBB partial reuse 之后 leftover `pending_proceeds_after = 100.0`
   - BBB exit 之后 combined `pending_proceeds_after = 1090.0`
   - later CCC buy 前：
     - `settled_cash_before = 100.0`
     - `available_cash_before = 100.0`
     - `pending_proceeds_before = 990.0`
     - `buying_power_before = 1090.0`
   - CCC buy 后：
     - `pending_proceeds_after = 0.0`
     - `settled_cash_after = 0.0`
   - final settlement convergence row 的 `cash / pending_proceeds`
3. 更新 registry、suite manifest summary、reason counts、coverage axis counts 与 CLI tests
4. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 快照

### 4.2 不做

- 不改现有 same-day proceeds parity / run-end carry / settlement-lag carry / settlement-mix case
- 不扩 intraday-credit / margin-buffer / margin-loan portfolio runtime matrix
- 不重开 `Phase 4 forced-closeout / house-rule`
- 不把 `ledger.cash` 推成 suite-wide expected-parity 合同

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_MIXED_SOURCE_REENTRY_PLAN_2026-04-11.md`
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
- 明确这轮补的是 portfolio partial-reuse mixed-source reentry
- 明确这轮要冻结的是“后续买单真实消费 mixed funding source”，而不只是再加一条 static ledger row

### Step 2 - 新增 portfolio mixed-source reentry shadow case

- 新增 `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
- 让 case 同时冻结：
  - `AAA -> BBB` same-day proceeds reuse
  - BBB partial reuse leftover 与 BBB exit combined pending bucket
  - later CCC buy 前的 `settled_cash=100 + pending_proceeds=990`
  - CCC buy 对 mixed funding source 的真实消费
  - 最后 settlement convergence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts 与 coverage axis counts
- 新增 CLI assertions，固定：
  - `summary / curve / orders / fills` 仍 match
  - CCC buy 前 mixed-source funding metadata 已冻结
  - final settlement row 重新 convergence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 7. 实施进度

- [x] Step 1 已完成：blind spot 已锁定为 portfolio partial-reuse mixed-source reentry runtime divergence
- [x] Step 2 已完成：新增 `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
- [x] Step 3 已完成：registry / suite summary / CLI assertions 已更新到 `62 / 42 / 20`
- [x] Step 4 已完成：验证、回写与提交已完成（提交见本文第 11 节回填）

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_mixed_source_reentry
```

通过门槛：

- 新增 portfolio mixed-source reentry case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过

---

## 9. 风险与遗留项

1. 即使 portfolio mixed-source reentry 已冻结，也不代表完整 portfolio cash-runtime matrix 已闭环
2. 当前仍未冻结 intraday-credit / margin-buffer / margin-loan 在 portfolio multi-symbol surface 上的 runtime matrix
3. suite-wide `ledger.cash` parity 仍继续 deferred，因为 execution parity / funding-path divergence / later settlement convergence 仍可同时存在
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 10. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `62 / 42 / 20`
3. assessment 已明确把 intentional-divergence cash-runtime evidence 扩展为：
   - single-symbol run-end carry
   - multi-symbol run-end cash split
   - single-symbol settlement-lag carry + convergence
   - portfolio same-day proceeds settlement-lag carry + final convergence
   - portfolio partial-reuse settlement-mix divergence + final convergence
   - portfolio partial-reuse mixed-source reentry divergence + final convergence
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果、风险与下一步建议
6. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
- 是否新增 bridge helper：否；继续沿用现有 `ShadowCase.sell_cash_settlement_lag` 与 structured fill metadata / evidence-check 合同
- suite summary 实际更新为：`case_count = 62`、`expected_parity = 42`、`intentional_divergence = 20`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `9 passed, 63 deselected, 144 warnings in 24.56s`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `72 passed, 144 warnings in 60.30s`
  - `python -m pytest projects/engine_v2/tests -q` -> `234 passed, 468 warnings in 62.70s`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.21s`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_mixed_source_reentry` -> 全 62 个 case `unexpected_diffs=0`，临时输出目录已清理
- 关键冻结结果：
  - `fills[2].metadata.pending_proceeds_after = 100.0`
  - `fills[3].metadata.pending_proceeds_after = 1090.0`
  - `fills[4].metadata.settled_cash_before = 100.0`
  - `fills[4].metadata.available_cash_before = 100.0`
  - `fills[4].metadata.pending_proceeds_before = 990.0`
  - `fills[4].metadata.buying_power_before = 1090.0`
  - `fills[4].metadata.settled_cash_after = 0.0`
  - `fills[4].metadata.pending_proceeds_after = 0.0`
  - `fills[5].metadata.pending_proceeds_after = 1090.0`
  - `ledger[7].cash = 1090.0`
  - `ledger[7].pending_proceeds = 0.0`
- 下一步建议：继续保持 `Phase 4` deferred，后续如仍沿 fixed shadow 支持线推进，应优先选择更一般的 portfolio cash-runtime / funding-path blind spot，或真实 shadow diff 暴露的新 contract gap，而不是回到低收益的机械 case 堆叠
