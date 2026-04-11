# Engine V2 shadow portfolio settled-cash precedence blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-11
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 pending-bucket release-order 之后，继续把 replace-gate 从“多个 pending buckets 会按 release-date 被消费”推进到“mixed funding source 在部分消费时也有 settled-cash-first 语义”的更细资金优先级 blind spot

---

## 1. 63-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_PENDING_BUCKET_ORDER_PLAN_2026-04-11.md` 完成后，fixed shadow suite 已有：

- `case_count = 63`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 21`

当前 replace-gate 已能稳定冻结的 portfolio cash / funding-path evidence 已包括：

1. single-symbol run-end `pending_proceeds` carry
2. multi-symbol same-day proceeds run-end cash split
3. single-symbol settlement-lag carry + later settlement convergence
4. portfolio same-day proceeds settlement-lag carry + final convergence
5. portfolio partial-reuse settlement-mix row：`cash > 0` 且 `pending_proceeds > 0`
6. portfolio partial-reuse mixed-source reentry：后续买单会真实消费 `settled_cash + pending_proceeds`
7. portfolio partial-reuse pending-bucket-order：多个 pending buckets 会按 `release_date` 正确被消费

基于这 63-case 审计，当前最薄、但收益最高的缺口不是再补一条 terminal target-resolution 组合，也不是直接跳去 margin / short / house-rule 大状态空间，而是：

- **mixed funding source 在“部分消费”场景下，是否稳定遵守 `settled_cash -> pending_proceeds` 的资金优先级**

也就是说，当前 suite 虽然已经能回答：

- mixed funding source 会不会被后续买单真实消费
- 多个 pending buckets 会不会按 `release_date` 顺序被消费

但还不能回答：

- **当 later buy 只消费 `settled_cash + pending_proceeds` 总和中的一部分时，V2 会不会先吃掉 settled cash，再保留 pending buckets**

这就是本轮选题。

---

## 2. 压缩版差距清单

为了让 replace-gate 不再只是一大段叙述，本轮先把当前缺口压成 5 组：

### A. fixed-shadow 内，仍值得继续补的高收益 blind spots

1. `mixed-source partial-consumption precedence`
   - 当前状态：**未冻结**
   - 问题：later buy 若只消费部分资金，是否先消耗 `settled_cash`
   - 本轮动作：**直接补**
2. 更一般的 portfolio same-day multi-order funding chain
   - 当前状态：未冻结
   - 问题：partial mixed-source buy 之后，如果同日还有更晚 order，资金路径是否继续稳定
3. 更一般的 portfolio runtime surface
   - 当前状态：仍主要是 fixed deterministic slices
   - 问题：replace-gate 还不是 runtime matrix

### B. 暂不宜本轮重开的更大状态空间

1. margin / short / borrow / locate portfolio runtime
2. forced-closeout / maintenance / house-buffer 组合
3. corporate action / calendar / production IO

### C. 当前最高 ROI 结论

- 在 fixed-shadow 继续演进这条线上，**收益最高的下一轮**就是：
  - `same-day proceeds partial-reuse settled-cash precedence`

原因：

1. 它正好位于 mixed-source reentry 与 pending-bucket-order 之间的“缺失边”
2. 它能继续证明“只看 total buying power 还不够”
3. 实现成本低，不需要重开更大的 runtime matrix

---

## 3. 为什么现有边界仍然不对

即使我们现在已经知道：

- later buy 会真实消费 `settled_cash + pending_proceeds`
- pending buckets 自身会按 `release_date` 被消费

如果边界仍画成：

- “只要 mixed source 存在就够了”
- “只要 later buy 前 `buying_power` 总额对就够了”

这个边界还是不对，因为：

1. **部分消费会暴露 source precedence**
   - `settled_cash_before = 100.0`、`pending_proceeds_before = 990.0`
   - later buy 若只花 `600.0`
   - 并不等于“剩下什么都一样”
2. **剩余资金形态会影响同日后续路径**
   - 如果先吃 settled cash，later row 会表现为 `cash = 0`、`pending_proceeds = 490`
   - 如果先吃 pending，later row 会表现为 `cash = 100`、`pending_proceeds = 390`
   - 总 buying power 仍同为 `490`，但资金形态已分叉
3. **aggregate parity 会掩盖 runtime priority bug**
   - summary / fills 甚至 end equity 都可能重新看起来没问题
   - 但 broker-like cash state 已经不是同一条路径

所以当前更合理的边界应该是：

- 不只冻结 mixed-source 是否存在；
- 还要冻结 **mixed-source 在部分消费时的 source precedence**。

---

## 4. 目标

**新增 1 个 portfolio-level settled-cash-precedence intentional-divergence case，把“same-day proceeds partial reuse 形成 mixed funding source 后，later buy 若只部分消费这笔 buying power，V2 会先消费 settled cash，再保留 pending proceeds”这条 fixed evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
2. fixed shadow suite 从 `63` 个 case 扩到 `64` 个 case
3. `intentional_divergence_verified` 从 `21` 增到 `22`
4. replace-gate 能同时回答：
   - mixed funding source 会不会被 later buy 真实消费
   - multiple pending buckets 会不会按 `release_date` 被消费
   - partial mixed-source buy 会不会先消费 settled cash
5. 同时把 replace-gate assessment 压成更清楚的 gap checklist，而不是只保留长段落描述

---

## 5. 本轮范围

### 5.1 要做

1. 新增 portfolio settled-cash-precedence intentional-divergence case
2. 冻结 machine-checkable V2 evidence checks，至少覆盖：
   - `settled_cash_before`
   - `pending_proceeds_before`
   - `buying_power_before`
   - `settled_cash_after`
   - `pending_proceeds_after`
   - later ledger row 的 `cash / pending_proceeds`
3. 更新 registry、suite manifest summary、reason counts、coverage axis counts 与 CLI tests
4. 更新：
   - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
   - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
   - `projects/engine_v2/docs/README.md`
   - `projects/engine_v2/README.md`
   - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
   - `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
   - `docs/README.md`（仅 V2 hunk）

### 5.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不把 `ledger.cash` 或 `pending_proceeds` 提升为 suite-wide parity 合同
- 不扩 margin / short / borrow / locate 级 portfolio runtime matrix

---

## 6. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLED_CASH_PRECEDENCE_PLAN_2026-04-11.md`
4. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
5. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
6. `projects/engine_v2/docs/README.md`
7. `projects/engine_v2/README.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
9. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
10. `docs/README.md`

---

## 7. 分步计划

### Step 1 - 审计与选题落盘

- 把 63-case fixed-shadow 审计结论写进本文
- 把 replace-gate 的差距压成清晰 checklist
- 明确本轮选题是 partial mixed-source settled-cash precedence

### Step 2 - 新增 settled-cash-precedence case

- 新增 `legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
- 让 later CCC buy 在 `settled_cash=100.0`、`pending_proceeds=990.0` 时只部分消费 buying power
- 冻结“先吃 settled cash、后保留 pending proceeds”的证据

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts 与 coverage axis counts
- 新增 CLI assertions，固定：
  - partial mixed-source buy 前后的 cash / pending state
  - final settlement convergence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：63-case 审计、压缩 gap checklist 与本轮选题已落盘
- [x] Step 2 已完成：settled-cash-precedence case 与 evidence checks 已新增
- [x] Step 3 已完成：registry / suite summary / CLI assertions 已更新到 `64 / 42 / 22`
- [x] Step 4 已完成：验证、回写已完成，待提交保存

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settled_cash_precedence
```

---

## 10. 风险与遗留项

1. 即使 settled-cash precedence 已冻结，也不代表完整 portfolio funding-path matrix 已闭环
2. 当前仍未覆盖更一般的 same-day multi-order mixed-source chain
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `64 / 42 / 22`
3. assessment 已新增压缩版 gap checklist，并明确 settled-cash precedence blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
- 是否新增 bridge helper：否；继续沿用现有 `ShadowCase.sell_cash_settlement_lag` 与 structured fill/ledger evidence contract
- suite summary 实际更新为：`case_count = 64`、`expected_parity = 42`、`intentional_divergence = 22`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `11 passed, 63 deselected, 148 warnings in 24.01s`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `74 passed, 148 warnings in 38.96s`
  - `python -m pytest projects/engine_v2/tests -q` -> `236 passed, 472 warnings in 40.39s`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.12s`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_settled_cash_precedence` -> 全 64 个 case `unexpected_diffs=0`，临时输出目录已清理
- 关键冻结结果：
  - V2 `fills[4].metadata.settled_cash_before = 100.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 990.0`
  - V2 `fills[4].metadata.settled_cash_after = 0.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 490.0`
  - V2 `ledger[4].cash = 0.0`
  - V2 `ledger[4].pending_proceeds = 490.0`
  - V2 `fills[5].metadata.settled_cash_before = 490.0`
  - V2 `fills[5].metadata.pending_proceeds_before = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 600.0`
  - 该 case 现显式冻结：later buy 只部分消费 mixed funding source 时，V2 会先消费 `settled_cash`，再保留较新的 `pending_proceeds`
- 下一步建议：继续把 fixed shadow 的高收益缺口转向更一般的 same-day multi-order funding chain / broader portfolio runtime matrix，而不是重复已被冻结的 source-precedence 细边界
