# Engine V2 shadow portfolio pending-bucket order blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-11
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 portfolio partial-reuse mixed-source reentry 之后，继续把 replace-gate 从“能看到 mixed funding source”推进到“stacked pending buckets 会按正确 release-order 被消费”的更深资金路径 blind spot

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_MIXED_SOURCE_REENTRY_PLAN_2026-04-11.md` 完成后，fixed shadow suite 已有：

- `case_count = 62`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 20`

当前 fixed shadow 已冻结的 cash / funding-path evidence 包括：

- single-symbol run-end `pending_proceeds` carry
- multi-symbol same-day proceeds run-end cash split
- single-symbol settlement-lag carry + later settlement convergence
- portfolio same-day proceeds settlement-lag carry + final convergence
- portfolio partial-reuse settlement-mix row：`cash > 0` 且 `pending_proceeds > 0`
- portfolio partial-reuse mixed-source reentry：后续买单会真实消费 `settled_cash + pending_proceeds`

但这里仍有一条更深、也更容易被“aggregate total 看起来没问题”掩盖的 blind spot：

- **当前还没有把“多个 pending proceeds bucket 被后续买单按 release-order 正确消费”这一条路径冻成 fixed evidence**

也就是说，当前 still missing 的问题是：

- 如果某个 multi-symbol rotation slice 里：
  - older sell proceeds 先形成一个较早 release 的 pending bucket；
  - later sell 又叠加一个较晚 release 的 pending bucket；
  - 再后面一笔买单只部分消费这两个 bucket 的总和；
- 那么 V2 是否会：
  - 先消费更早 release 的 bucket；
  - 从而改变后续某一天究竟有多少 proceeds 会真正 settle 成 `cash`；
  - 并把这个 bucket-ordering 影响稳定投影到后续 ledger row 上

这条 blind spot 的价值高在于：

1. 它直接检验“`pending_proceeds` 只是一个总数”这个边界假设是否错误  
   实际上，只看总额不够；bucket 的 release ordering 会影响未来哪一天出现 settled cash。
2. 它比 mixed-source reentry 更深入一层  
   mixed-source reentry 证明了后续买单会消费 `settled_cash + pending_proceeds`；  
   本轮要证明的是：**pending 部分也不是无结构总额，而是有 release-order 语义。**
3. 它能冻结一种更隐蔽的 runtime divergence  
   某一天的 `buying_power` 总额可能一样，但后续 `cash / pending_proceeds` 的拆分日期会不同；  
   如果 bucket 消费顺序错了，后续 settlement timing 也会错。

---

## 2. 为什么现有边界本身就不对

如果把边界画成：

- “只要 `pending_proceeds` 总数对”
- “只要买单前 `buying_power` 总数对”

这个边界本身就是不对的，因为：

1. **future cash availability 依赖 bucket release_date，而不只依赖总额**  
   两个 `pending_proceeds` bucket 都是 560.0，不代表下一天 settle 成 `cash` 的数额相同。
2. **后续订单是否能用 settled cash，取决于 earlier bucket 是否已被先消费**  
   如果 earlier bucket 没先被吃掉，就会在更早的 settlement 日重新释放成 `cash`，改变后续 `available_cash` 路径。
3. **aggregate parity 可能掩盖 timing bug**  
   `pending_proceeds_before` 和 `buying_power_before` 可能都相同，  
   但如果 remaining bucket 的 release-order 错了，后续 ledger runtime 就会在未来日期上分叉。

所以当前更合理的边界应该是：

- 不只冻结 `pending_proceeds` total；
- 还要冻结“部分消费 stacked pending buckets 后，后续 settlement row 的 cash release timing”。

---

## 3. 目标

**新增 1 个 portfolio-level pending-bucket-order intentional-divergence case，把“same-day proceeds partial reuse 叠出两个不同 release-date 的 pending bucket，后续买单再部分消费时，V2 会优先消费更早 bucket，并把剩余 bucket 的 settlement timing 正确投影到后续 ledger row”这一条 fixed evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - `legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence`
2. fixed shadow suite 从 `62` 个 case 扩到 `63` 个 case
3. `intentional_divergence_verified` 从 `20` 增到 `21`
4. replace-gate 现能继续同时回答：
   - same-day proceeds partial reuse 会不会形成 stacked pending buckets
   - later buy 会不会真实消费 mixed funding source
   - later buy 部分消费多个 pending buckets 时，会不会保留正确的 release-order 语义
5. 本轮同时明确：
   - suite-wide `ledger.cash` parity 继续 deferred
   - 这轮优先冻结 pending bucket consumption order，而不是把 `pending_proceeds` 当作无结构总额

---

## 4. 本轮范围

### 4.1 要做

1. 新增 multi-symbol same-day proceeds pending-bucket-order intentional-divergence case
2. 为该 divergence 冻结 machine-checkable V2 evidence checks，至少覆盖：
   - earlier bucket partial reuse 后的 leftover
   - later sell 叠加后的 combined pending bucket
   - later buy 前 `pending_proceeds_before`
   - later buy 后 `pending_proceeds_after`
   - older bucket 被优先消费后，older settlement 日不再释放 `cash`
   - remaining newer bucket 在更晚 settlement 日才释放 `cash`
3. 更新 registry、suite manifest summary、reason counts、coverage axis counts 与 CLI tests
4. 更新 V2 文档索引、replace-gate assessment、next-step sequence、standalone plan 与 baseline diff 快照

### 4.2 不做

- 不改现有 mixed-source reentry case
- 不重开 `Phase 4 forced-closeout / house-rule`
- 不把 `ledger.cash` / `pending_proceeds` 提升为 suite-wide parity 合同
- 不扩 intraday-credit / margin-buffer / margin-loan / short-side runtime matrix

---

## 5. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_PENDING_BUCKET_ORDER_PLAN_2026-04-11.md`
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
- 明确本轮补的是 pending bucket consumption order
- 明确为什么“只看 `pending_proceeds` 总额”这个边界本身不对

### Step 2 - 新增 pending-bucket-order shadow case

- 新增 `legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence`
- 让 case 同时冻结：
  - `AAA -> BBB -> CCC` 的 same-day proceeds partial reuse
  - stacked pending buckets 的组合与后续部分消费
  - older bucket 被优先消费后的 settlement timing
  - newer bucket 延后 settlement 的 runtime row

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts 与 coverage axis counts
- 新增 CLI assertions，固定：
  - `summary / curve / orders / fills` 仍 match
  - later buy 前后 pending total 已冻结
  - older settlement 日不提前释放 `cash`
  - newer settlement 日才发生 final convergence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 7. 实施进度

- [x] Step 1 已完成：blind spot 已锁定为 portfolio pending bucket consumption order runtime divergence
- [x] Step 2 已完成：新增 `legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence`
- [x] Step 3 已完成：registry / suite summary / CLI assertions 已更新到 `63 / 42 / 21`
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
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_pending_bucket_order
```

通过门槛：

- 新增 pending-bucket-order case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过

---

## 9. 风险与遗留项

1. 即使 pending bucket order 已冻结，也不代表完整 portfolio cash-runtime matrix 已闭环
2. 当前仍未冻结 intraday-credit / margin-buffer / margin-loan 在 portfolio multi-symbol surface 上的 runtime matrix
3. suite-wide `ledger.cash` parity 仍继续 deferred，因为 timing divergence 仍可能与总额 parity 同时存在
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 10. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `63 / 42 / 21`
3. assessment 已明确把 intentional-divergence cash-runtime evidence 扩展到 pending bucket order
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果、风险与下一步建议
6. 本轮改动已提交保存

---

## 11. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence`
- 是否新增 bridge helper：否；继续沿用现有 `ShadowCase.sell_cash_settlement_lag`、structured fill/ledger metadata 与 intentional-divergence evidence-check 合同
- suite summary 实际更新为：`case_count = 63`、`expected_parity = 42`、`intentional_divergence = 21`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `10 passed, 63 deselected, 146 warnings in 21.71s`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `73 passed, 146 warnings in 38.59s`
  - `python -m pytest projects/engine_v2/tests -q` -> `235 passed, 470 warnings in 45.38s`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.15s`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_pending_bucket_order` -> 全 63 个 case `unexpected_diffs=0`，临时输出目录已清理
- 关键冻结结果：
  - `fills[2].metadata.pending_proceeds_before = 1000.0`
  - `fills[2].metadata.pending_proceeds_after = 100.0`
  - `fills[3].metadata.pending_proceeds_before = 100.0`
  - `fills[3].metadata.pending_proceeds_after = 1090.0`
  - `fills[4].metadata.settled_cash_before = 0.0`
  - `fills[4].metadata.pending_proceeds_before = 1090.0`
  - `fills[4].metadata.buying_power_before = 1090.0`
  - `fills[4].metadata.pending_proceeds_after = 90.0`
  - `ledger[4].cash = 0.0`
  - `ledger[4].pending_proceeds = 90.0`
  - `fills[5].metadata.settled_cash_before = 90.0`
  - `fills[5].metadata.pending_proceeds_before = 0.0`
  - `fills[5].metadata.pending_proceeds_after = 1000.0`
  - `ledger[7].cash = 1090.0`
  - `ledger[7].pending_proceeds = 0.0`
- 下一步建议：继续保持 `Phase 4` deferred；后续如仍沿 fixed shadow 支持线推进，应优先选择“aggregate `pending_proceeds` / `buying_power` 看起来仍正确、但 runtime ordering 仍可能改变未来 ledger timing”的更一般 blind spot，或真实 shadow diff 暴露的新 contract gap，而不是回到低收益的机械 case 堆叠
