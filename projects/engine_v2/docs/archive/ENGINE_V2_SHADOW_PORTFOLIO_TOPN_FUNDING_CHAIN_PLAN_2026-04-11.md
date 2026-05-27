# Engine V2 shadow portfolio top_n funding-chain blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-11
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 same-day multi-order funding-chain 之后，继续把 replace-gate 从“fixed-order chain continuity 正确”推进到“真实 `TopNEqualWeightPortfolioPolicy` 生成的同日多买单链也会继承前序 order 改写后的 funding state”这一条更一般的 portfolio runtime blind spot

---

## 1. 65-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_SAME_DAY_MULTI_ORDER_FUNDING_CHAIN_PLAN_2026-04-11.md` 完成后，fixed shadow suite 已有：

- `case_count = 65`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 23`

当前 replace-gate 已能稳定冻结的 cash / funding-path evidence 已包括：

1. single-symbol run-end `pending_proceeds` carry
2. multi-symbol same-day proceeds run-end cash split
3. single-symbol settlement-lag carry + later settlement convergence
4. portfolio same-day proceeds settlement-lag carry + final convergence
5. portfolio partial-reuse settlement-mix row：`cash > 0` 且 `pending_proceeds > 0`
6. portfolio partial-reuse mixed-source reentry：后续买单会真实消费 `settled_cash + pending_proceeds`
7. portfolio partial-reuse settled-cash precedence：later buy 若只消费部分 mixed source，会先吃 `settled_cash`
8. portfolio partial-reuse pending-bucket-order：多个 pending buckets 会按 `release_date` 正确被消费
9. fixed-order same-day multi-order funding chain：同一 execution day 上第二个更晚 order 会继承前一个 order 改写后的 funding state

基于这 65-case 审计，当前最高 ROI 的剩余缺口已经不再是：

- fixed-order fill/runtime 是否还能继续补一条局部 chain

而是：

- **更一般的 portfolio runtime matrix：当同样的 funding chain 不是由 `fixed_orders` 直接硬编码，而是由 `TopNEqualWeightPortfolioPolicy` 真实生成同日多买单时，后续 buy 是否仍会继承前序 buy 改写后的 funding state**

也就是说，当前 suite 虽然已经能回答：

- fixed-order later buy 会不会先消费 `settled_cash`
- fixed-order second same-day buy 会不会继承前一个 buy 改写后的中间态

但还不能回答：

- **如果同样的 order chain 来自真实 `top_n` 选股、equal-weight sizing、同日 exits + entries 预算链，那么第二个 later buy 会不会仍看到前一个 buy 留下的 mutated funding state，而不是只在 fixed-order harness 下成立**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. fixed-shadow 内，仍值得继续补的高收益 blind spots

1. `portfolio top_n funding chain`
   - 当前状态：**未冻结**
   - 问题：真实 `TopNEqualWeightPortfolioPolicy` 生成的同日多买单链，第二个 buy 是否继承第一个 buy 改写后的 funding state
   - 本轮动作：**直接补**
2. 更一般的 portfolio / execution runtime matrix
   - 当前状态：未冻结
   - 问题：当前仍主要是 repo-local deterministic slices，不是更宽 runtime surface
3. 更一般的 broker / adapter 真实 shadow input
   - 当前状态：未冻结
   - 问题：replace-gate 仍主要依赖 repo-local synthetic slices

### B. 暂不宜本轮重开的更大状态空间

1. margin / short / borrow / locate runtime
2. forced-closeout / maintenance / house-buffer 组合
3. corporate action / calendar / production IO

### C. 当前最高 ROI 结论

- 在 fixed-shadow 继续演进这条线上，**收益最高的下一轮**就是：
  - `portfolio top_n funding chain`

原因：

1. 它正好位于“fixed-order funding chain 已冻结”与“更一般 portfolio runtime matrix”之间
2. 它能继续证明：正确性不能只在 `fixed_orders` harness 下成立，也必须在真实 portfolio policy 生成 order 的路径上成立
3. 实现成本仍低，不需要直接重开更大的 runtime matrix

---

## 3. 为什么现有边界仍然不对

即使我们现在已经知道：

- fixed-order later buy 会真实消费 `settled_cash + pending_proceeds`
- fixed-order second same-day buy 会继承前一个 buy 改写后的 funding state

如果边界仍画成：

- “只要 fixed-order harness 下 chain continuity 正确就够了”
- “只要 execution/accounting 层自己没问题，portfolio runtime 就等价成立”

这个边界还是不对，因为：

1. **portfolio builder 本身也会改变 runtime shape**
   - `TopNEqualWeightPortfolioPolicy` 会先处理 exits，再按 `top_n` 和 equal-weight 预算生成多个 buys
   - 这条 path 不是 `fixed_orders` 的纯 replay；它多了一层真实 portfolio order-generation 语义
2. **same chain 在 portfolio runtime 下仍可能分叉**
   - 第一个 later buy 即使在 execution/accounting 层会正确改写 funding state
   - 第二个 buy 若来自 policy-generated order chain，仍可能因为 order order、budget split、signal selection 而暴露新的 blind spot
3. **这已经不是单纯 execution blind spot，而是 portfolio-runtime blind spot**
   - fixed-order path 正确，不代表 top_n-generated path 一定也正确
   - 如果 replace-gate 只冻结 fixed-order evidence，就会把“真实 portfolio 生成 order 的 runtime”误当成已覆盖

所以当前更合理的边界应该是：

- 不只冻结 fixed-order funding-chain continuity；
- 还要冻结 **真实 `TopNEqualWeightPortfolioPolicy` 生成的同日多买单链，是否也会继承前序 order 已改写后的 funding state**。

---

## 4. 目标

**新增 1 个 portfolio top_n funding-chain intentional-divergence case，把“真实 `top_n` 生成的两笔同日 later buys 中，第二笔会继续看到第一笔 buy 改写后的 funding state”这条更一般的 portfolio-runtime evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - `legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence`
2. fixed shadow suite 从 `65` 个 case 扩到 `66` 个 case
3. `intentional_divergence_verified` 从 `23` 增到 `24`
4. replace-gate 能同时回答：
   - fixed-order same-day funding chain 是否正确
   - top_n-generated same-day multi-buy funding chain 是否也正确
5. 同时继续把 replace-gate assessment 压成更清楚的 gap checklist

---

## 5. 本轮范围

### 5.1 要做

1. 新增 1 个 signal-driven `top_n=2` portfolio funding-chain intentional-divergence case
2. 冻结 machine-checkable V2 evidence checks，至少覆盖：
   - first later buy 前后的 `settled_cash / pending_proceeds / buying_power`
   - second same-day later buy 前后的 `settled_cash / pending_proceeds / buying_power`
   - 当日 ledger row 的 `cash / pending_proceeds / buying_power`
   - 最终 settlement convergence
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
- 不直接扩成更一般 runtime matrix；本轮只补 top_n-generated funding-chain 这条最小 portfolio slice

---

## 6. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_TOPN_FUNDING_CHAIN_PLAN_2026-04-11.md`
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

- 把 65-case fixed-shadow 审计结论写进本文
- 把 gap 压成清晰 checklist
- 明确本轮选题是 portfolio top_n funding chain

### Step 2 - 先做 probe 并锁定 case shape

- 用最小 signal-driven `top_n=2` slice 验证真实 portfolio policy 也能生成同日两笔 later buys
- 锁定实际 case id、coverage axis、价格路径与 evidence 数值

### Step 3 - 新增 portfolio top_n funding-chain case

- 新增 signal-driven intentional-divergence case
- 让第一笔 later buy 改写 funding state，第二笔同日 later buy 继续消费剩余 state
- 冻结“fixed-order 已成立的 chain continuity，也在真实 top_n-generated path 上成立”的证据

### Step 4 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts 与 coverage axis counts
- 新增 CLI assertions，固定：
  - first later buy 的 mixed-source precedence
  - second same-day buy 的 chain-continuity funding state
  - final settlement convergence

### Step 5 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：65-case 审计、gap checklist 与本轮选题已落盘
- [x] Step 2 已完成：已用最小 signal-driven `top_n=2` probe 锁定真实 policy-generated case shape、成交顺序与关键 evidence 数值
- [x] Step 3 已完成：已新增 `legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence`
- [x] Step 4 已完成：registry / summary / reason counts / coverage axis counts / CLI assertions 已更新到 `66 / 42 / 24`
- [x] Step 5 已完成：验证、回写与提交素材已完成，本轮改动已具备提交保存条件

---

## 9. 实际验证结果

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "registry_is_stable or summarizes_coverage_contract or topn_same_day_funding_chain or same_day_multi_order_funding_chain"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_topn_funding_chain
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "registry_is_stable or summarizes_coverage_contract or topn_same_day_funding_chain or same_day_multi_order_funding_chain"` -> `3 passed, 73 deselected, 152 warnings in 20.99s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `76 passed, 152 warnings in 40.73s`
- `python -m pytest projects/engine_v2/tests -q` -> `238 passed, 476 warnings in 41.16s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.10s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_portfolio_topn_funding_chain` -> 全 66 个 case `unexpected_diffs=0`，临时输出目录已清理

---

## 10. 风险与遗留项

1. 即使 portfolio top_n funding chain 已冻结，也不代表完整 portfolio runtime matrix 已闭环
2. 当前仍未覆盖更一般的 broker / adapter 真实 shadow input
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `66 / 42 / 24`
3. assessment 已明确 top_n-generated funding-chain blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence`
- 是否新增 bridge helper：否；继续沿用现有 `ShadowCase.sell_cash_settlement_lag`、structured fill/ledger、intentional-divergence evidence contract
- suite summary 实际更新为：`case_count = 66`、`expected_parity_verified = 42`、`intentional_divergence_verified = 24`
- 实际验证结果：`test_cli_shadow=76 passed`、`projects/engine_v2/tests=238 passed`、全量 CLI shadow `66` 个 case `unexpected_diffs=0`
- 关键冻结结果：
  - `portfolio_shape = multi_symbol_topn_same_day_funding_chain`
  - `trade_pattern = topn_same_day_multi_order_funding_chain`
  - `cash_shape = topn_same_day_multi_order_funding_chain`
  - V2 `fills[4].metadata.settled_cash_before = 100.0`
  - V2 `fills[4].metadata.pending_proceeds_before = 990.0`
  - V2 `fills[4].metadata.pending_proceeds_after = 590.0`
  - V2 `fills[5].metadata.settled_cash_before = 0.0`
  - V2 `fills[5].metadata.pending_proceeds_before = 590.0`
  - V2 `fills[5].metadata.buying_power_before = 590.0`
  - V2 `fills[5].metadata.pending_proceeds_after = 90.0`
  - V2 `ledger[4].cash = 0.0`
  - V2 `ledger[4].pending_proceeds = 90.0`
  - V2 `ledger[4].buying_power = 90.0`
  - V2 `ledger[7].cash = 1090.0`
  - V2 `ledger[7].pending_proceeds = 0.0`
  - 该 case 现显式证明：真实 `TopNEqualWeightPortfolioPolicy` 生成的两笔同日 later buys 中，第二笔也必须继承第一笔 buy 已改写后的 funding state；fixed-order chain continuity 成立并不自动等价于 policy-generated runtime 也已冻结
- 下一步建议：优先继续补更一般的 portfolio / execution runtime matrix，或真实 shadow diff 暴露的 broker / adapter contract gap，而不是继续机械扩写已相对密集的 fixed-order 局部组合
