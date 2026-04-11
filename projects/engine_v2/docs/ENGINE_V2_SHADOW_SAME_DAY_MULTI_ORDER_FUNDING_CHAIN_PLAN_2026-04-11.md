# Engine V2 shadow same-day multi-order funding-chain blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-11
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 partial mixed-source settled-cash precedence 之后，继续把 replace-gate 从“单个 later buy 的资金优先级正确”推进到“同一 execution day 上更晚的第二个 order 也会继承前序 order 改写后的 funding state”这一条 same-day multi-order funding-chain blind spot

---

## 1. 64-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_SETTLED_CASH_PRECEDENCE_PLAN_2026-04-11.md` 完成后，fixed shadow suite 已有：

- `case_count = 64`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 22`

当前 replace-gate 已能稳定冻结的 portfolio cash / funding-path evidence 已包括：

1. single-symbol run-end `pending_proceeds` carry
2. multi-symbol same-day proceeds run-end cash split
3. single-symbol settlement-lag carry + later settlement convergence
4. portfolio same-day proceeds settlement-lag carry + final convergence
5. portfolio partial-reuse settlement-mix row：`cash > 0` 且 `pending_proceeds > 0`
6. portfolio partial-reuse mixed-source reentry：后续买单会真实消费 `settled_cash + pending_proceeds`
7. portfolio partial-reuse settled-cash precedence：later buy 若只消费部分 mixed source，会先吃 `settled_cash`
8. portfolio partial-reuse pending-bucket-order：多个 pending buckets 会按 `release_date` 正确被消费

基于这 64-case 审计，当前最薄、但收益最高的缺口不再是“单个 later buy 的 source precedence”，而是：

- **same-day multi-order funding chain：当同一 execution day 上有第二个更晚 order 时，它是否会继承前一个 order 消费后的 funding state，而不是重新退化成 aggregate cash 视角**

也就是说，当前 suite 虽然已经能回答：

- mixed funding source 会不会被 later buy 真实消费
- partial mixed-source buy 会不会先消费 `settled_cash`
- pending buckets 会不会按 `release_date` 正确被消费

但还不能回答：

- **如果第一个 later buy 已经把 `settled_cash=100.0` 与一部分 `pending_proceeds` 吃掉，那么同一 execution day 上第二个更晚 buy 会不会看到 `settled_cash=0.0`、`pending_proceeds=490.0` 这样的链式中间态**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. fixed-shadow 内，仍值得继续补的高收益 blind spots

1. `same-day multi-order funding chain`
   - 当前状态：**未冻结**
   - 问题：同一 execution day 上第二个 later order，是否会继承前一个 order 已改写后的 funding state
   - 本轮动作：**直接补**
2. 更一般的 portfolio runtime matrix
   - 当前状态：未冻结
   - 问题：当前仍主要是单条 fixed path，不是更宽的 runtime surface
3. 更一般的 broker / adapter 真实 shadow input
   - 当前状态：未冻结
   - 问题：replace-gate 仍主要依赖 repo-local deterministic slices

### B. 暂不宜本轮重开的更大状态空间

1. margin / short / borrow / locate portfolio runtime
2. forced-closeout / maintenance / house-buffer 组合
3. corporate action / calendar / production IO

### C. 当前最高 ROI 结论

- 在 fixed-shadow 继续演进这条线上，**收益最高的下一轮**就是：
  - `same-day multi-order funding chain`

原因：

1. 它正好位于“单个 later buy 的 source precedence”与“更一般 runtime matrix”之间
2. 它能继续证明“只冻结某一单 fill 还不够，后续同日 order 也必须看到被改写后的 state”
3. 实现成本低，不需要重开更大的 runtime matrix

---

## 3. 为什么现有边界仍然不对

即使我们现在已经知道：

- later buy 会真实消费 `settled_cash + pending_proceeds`
- partial mixed-source buy 会先消费 `settled_cash`
- pending buckets 会按 `release_date` 被消费

如果边界仍画成：

- “只要第一个 later buy 的 fill metadata 正确就够了”
- “只要 later day 的 ledger row 看起来合理就够了”

这个边界还是不对，因为：

1. **同日第二个 order 会暴露 chain continuity**
   - 第一个 later buy 后若状态变成 `settled_cash=0.0`、`pending_proceeds=490.0`
   - 第二个 order 不应该再看见旧的 `settled_cash=100.0`
2. **aggregate parity 仍会掩盖同日链式错误**
   - 当日最终持仓、summary、甚至 final end equity 都可能继续对
   - 但中间 order 的 funding source 已不在同一条路径上
3. **这已经不是静态 row blind spot，而是 runtime chain blind spot**
   - 第一个 buy 的 precedence 正确，不代表第二个 buy 就一定继承了正确 state
   - 如果链条中途被重新聚合成“总 buying power”，同日后序 order 就会分叉

所以当前更合理的边界应该是：

- 不只冻结“某一单 later buy 的 source precedence”；
- 还要冻结 **同一 execution day 上更晚 order 能否继承前序 order 已改写后的 funding state**。

---

## 4. 目标

**新增 1 个 same-day multi-order funding-chain intentional-divergence case，把“partial mixed-source buy 之后，同一 execution day 上第二个更晚 buy 会继续看到被前序 order 改写后的 funding state”这条 fixed evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - `legacy_next_open_multi_order_same_day_funding_chain_divergence`
2. fixed shadow suite 从 `64` 个 case 扩到 `65` 个 case
3. `intentional_divergence_verified` 从 `22` 增到 `23`
4. replace-gate 能同时回答：
   - mixed funding source 会不会被 later buy 真实消费
   - partial mixed-source buy 会不会先消费 settled cash
   - 同一 execution day 上第二个更晚 order 会不会继承前一个 order 改写后的 funding state
5. 同时继续把 replace-gate assessment 压成更清楚的 gap checklist

---

## 5. 本轮范围

### 5.1 要做

1. 新增 same-day multi-order funding-chain intentional-divergence case
2. 冻结 machine-checkable V2 evidence checks，至少覆盖：
   - 第一个 later buy 前后的 `settled_cash / pending_proceeds / buying_power`
   - 第二个 same-day buy 前后的 `settled_cash / pending_proceeds / buying_power`
   - 当日 ledger row 的 `cash / pending_proceeds`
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
- 不扩 margin / short / borrow / locate 级 portfolio runtime matrix
- 不直接把 fixed shadow 扩成一般 runtime matrix；本轮只补最高 ROI 的 chain slice

---

## 6. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_SAME_DAY_MULTI_ORDER_FUNDING_CHAIN_PLAN_2026-04-11.md`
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

- 把 64-case fixed-shadow 审计结论写进本文
- 把差距压成清晰 checklist
- 明确本轮选题是 same-day multi-order funding chain

### Step 2 - 新增 same-day multi-order funding-chain case

- 新增 `legacy_next_open_multi_order_same_day_funding_chain_divergence`
- 让 partial mixed-source buy 之后，同一 execution day 上第二个更晚 buy 继续消费剩余 funding state
- 冻结“第一个 later buy 改写 state，第二个 same-day buy 继承该 state”的证据

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts 与 coverage axis counts
- 新增 CLI assertions，固定：
  - 第一单 later buy 的 mixed-source precedence
  - 第二单 same-day buy 的 chain-continuity funding state
  - final settlement convergence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：64-case 审计、压缩 gap checklist 与本轮选题已落盘
- [x] Step 2 已完成：`legacy_next_open_multi_order_same_day_funding_chain_divergence` 已新增到 fixed shadow registry
- [x] Step 3 已完成：registry / summary / reason counts / coverage axis counts / CLI assertions 已更新到 `65 / 42 / 23`
- [x] Step 4 已完成：targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite 已通过，相关文档已回写

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_same_day_multi_order_funding_chain
```

---

## 10. 风险与遗留项

1. 即使 same-day multi-order funding chain 已冻结，也不代表完整 portfolio runtime matrix 已闭环
2. 当前仍未覆盖更一般的 top_n portfolio runtime surface
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `65 / 42 / 23`
3. assessment 已明确 same-day multi-order funding-chain blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：
  - `legacy_next_open_multi_order_same_day_funding_chain_divergence`
- 是否新增 bridge helper：
  - 否；继续沿用现有 `ShadowCase.sell_cash_settlement_lag` 透传与 current structured fill/ledger + evidence-check contract
- suite summary 实际更新为：
  - `case_count = 65`
  - `expected_parity_verified = 42`
  - `intentional_divergence_verified = 23`
  - `intentional_divergence_reason_counts.same_day_multi_order_funding_chain = 1`
  - `coverage_counts.portfolio_shape.multi_order_same_day_funding_chain = 1`
  - `coverage_counts.trade_pattern.same_day_multi_order_funding_chain = 1`
  - `coverage_counts.cash_shape.same_day_multi_order_funding_chain = 1`
  - `coverage_counts.orderbook_shape.open_only = 41`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "same_day_proceeds or settlement_lag or pending_proceeds or registry_is_stable or summarizes_coverage_contract"` -> `11 passed, 64 deselected, 150 warnings in 25.36s`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `75 passed, 150 warnings in 42.53s`
  - `python -m pytest projects/engine_v2/tests -q` -> `237 passed, 474 warnings in 40.67s`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.10s`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_same_day_multi_order_funding_chain` -> 全 65 个 case `unexpected_diffs=0`，临时输出目录已清理
- 关键冻结结果：
  - 第一笔 later CCC buy 会把 mixed funding source 从 `settled_cash=100.0 + pending_proceeds=990.0` 改写成 `settled_cash=0.0 + pending_proceeds=490.0`
  - 第二笔同日更晚 DDD buy 不会重新看见旧的 `settled_cash=100.0`；它会继承前序 buy 改写后的中间态：`settled_cash_before=0.0`、`pending_proceeds_before=490.0`、`buying_power_before=490.0`
  - 2024-01-08 ledger row 会稳定冻结为 `cash=0.0`、`pending_proceeds=90.0`、`buying_power=90.0`
  - 后续 2024-01-09 / 2024-01-11 ledger rows 会继续证明 funding chain 在中间态分叉后仍能重新收敛到 `cash=1090.0`、`pending_proceeds=0.0`
- 下一步建议：
  - fixed shadow 不再优先补 same-day multi-order funding chain；后续应优先转向更一般 portfolio / execution runtime matrix blind spot，或真实 shadow diff 暴露的新 contract gap
