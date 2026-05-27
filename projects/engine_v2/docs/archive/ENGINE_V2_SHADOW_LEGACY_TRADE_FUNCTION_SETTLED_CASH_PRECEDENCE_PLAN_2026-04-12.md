# Engine V2 shadow legacy trade_function settled-cash-precedence blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-12
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 legacy `trade_function(df)` adapter-generated pending-bucket release-order blind spot 之后，继续把 replace-gate 从“真实 legacy adapter 输入下，stacked pending buckets 是否会按 `release_date` 顺序被 later buy 正确消费”推进到“真实 legacy adapter 输入下，partial mixed-source buy 是否仍会先消费 `settled_cash`、再保留较新的 `pending_proceeds`”这一条更一般的 source-precedence blind spot

---

## 1. 68-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_PENDING_BUCKET_ORDER_PLAN_2026-04-12.md` 完成后，fixed shadow suite 已有：

- `case_count = 68`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 26`

当前 replace-gate 已能稳定冻结的高价值 evidence 已包括：

1. fixed-order same-day funding-chain continuity
2. real `TopNEqualWeightPortfolioPolicy` 生成路径上的 same-day funding-chain continuity
3. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 top_n same-day funding-chain continuity
4. partial-reuse settlement mix / mixed-source reentry / pending-bucket order / settled-cash precedence
5. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 pending-bucket release-order blind spot
6. run-end `pending_proceeds` carry、settlement-lag carry + later convergence
7. buy/sell-side open-only liquidity / rejection、depth-driven orderbook divergence
8. buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` runtime divergence

但这 68 个 case 仍有一个相邻且更一般的 adapter-generated cash-runtime 缺口：

- **当前 legacy `trade_function(df)` adapter-generated 输入虽然已经冻结了 stacked pending-bucket release-order blind spot，但还没有冻结“partial mixed-source buy 在真实 legacy adapter 输入下，是否仍会先消费 `settled_cash`、再保留较新的 `pending_proceeds`”这条 source-precedence blind spot。**

也就是说，当前 suite 已经能回答：

- 真实 legacy adapter 输入下，多个 pending buckets 会不会按 `release_date` 先后被消费

但还不能回答：

- **如果 blind spot 进一步升级为 partial mixed-source consumption precedence 问题，信号仍来自真实 legacy `trade_function(df)` 输出并经 `LegacySignalAdapter` 转换，这条更一般的 source-precedence blind spot 会不会仍稳定暴露。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 legacy adapter 输入线上的最高 ROI 缺口

1. `legacy trade_function adapter-generated settled-cash precedence`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，later partial buy 面对 mixed `settled_cash + pending_proceeds` 时，是否仍稳定先消费 settled cash
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. app / web / ai 主项目 adapter 接入
2. 真实生产 IO / artifact surface
3. 更广义的 broker / adapter integration matrix
4. forced-closeout / house-rule 组合

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + 更一般 mixed-source source-precedence blind spot”这条线上，**收益最高的下一轮**就是：
  - `legacy trade_function adapter-generated same_day_proceeds partial_reuse settled_cash_precedence`

原因：

1. 它直接从“older bucket vs newer bucket 的 release-order”推进到“settled cash vs pending proceeds 的 source precedence”
2. 它继续停留在 `projects/engine_v2/` 内，不会把 V2 滑向主项目接入
3. 现有 `_clone_shadow_case_with_legacy_trade_function_input(...)` 已到位，增量成本最低

---

## 3. 为什么现有边界仍然不对

即使我们现在已经知道：

- annotated frame 下的 settled-cash-precedence blind spot 已冻结
- annotated frame 下的 pending-bucket-order blind spot 已冻结
- legacy `trade_function(df)` adapter-generated path 下的 pending-bucket-order blind spot 也已冻结

如果边界仍画成：

- “只要真实 legacy adapter 输入已经冻结过 pending-bucket-order，就足够代表 mixed-source source-precedence matrix”

这个边界还是不对，因为：

1. **bucket ordering 不能替代 source precedence**
   - pending-bucket order 证明的是“older pending bucket / newer pending bucket 会不会按 `release_date` 顺序被消费”
   - settled-cash precedence 证明的是“当 funding source 同时包含 `settled_cash + pending_proceeds` 时，会不会先消费 settled cash”
2. **aggregate `buying_power` 正确，不代表 source precedence 正确**
   - 两条路径在 later buy 前可能都看到同一个 `buying_power`
   - 但如果 settled cash 没有先被消费，后续 `ledger.cash / pending_proceeds` shape 与 settlement path 仍会分叉
3. **真实 legacy adapter 输入仍可能改变 runtime shape**
   - `LegacySignalAdapter` 会在 per-symbol frame 上做排序、fallback symbol 注入与信号规整
   - 如果 replace-gate 不把更一般的 settled-cash-precedence blind spot 也冻结，就会把“adapter 输入路径对复杂 source precedence 也正确”误当成已覆盖

所以当前更合理的边界应该是：

- 不只冻结 legacy adapter 输入下的 pending-bucket release-order blind spot；
- 还要冻结 **真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转成共享 shadow input 后，partial mixed-source buy 是否仍稳定按 `settled_cash -> pending_proceeds` 顺序消费 funding source。**

---

## 4. 目标

**新增 1 个 legacy `trade_function(df)` adapter-generated intentional-divergence case，把“raw frame 本身不写 `direction/score`，而是由真实 legacy trade_function 输出再驱动 partial mixed-source settled-cash-precedence divergence”这条更一般 source-precedence evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - 暂定 `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
2. fixed shadow suite 从 `68` 个 case 扩到 `69` 个 case
3. `intentional_divergence_verified` 从 `26` 增到 `27`
4. replace-gate 能同时回答：
   - annotated signal rows 下 settled-cash-precedence blind spot 是否正确暴露
   - legacy `trade_function(df)` adapter-generated input 下，同一 blind spot 是否也正确暴露
5. manifest 继续显式区分：
   - `signal_input_mode`
   - raw frame signal rows
   - adapter-generated effective signals

---

## 5. 本轮范围

### 5.1 要做

1. 新增 1 个 legacy trade_function-driven same-day proceeds partial-reuse settled-cash-precedence intentional-divergence case
2. 复用现有 shared adapter-generated signal path，不新增主项目接入
3. 在 manifest/CLI tests 里显式冻结：
   - `signal_input_mode = legacy_trade_function`
   - `raw_signal_count = 0`
   - effective `signal_count`
4. 更新 registry、suite summary、reason counts、coverage axis counts 与 CLI tests
5. 更新：
   - `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLED_CASH_PRECEDENCE_PLAN_2026-04-12.md`
   - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
   - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
   - `projects/engine_v2/docs/README.md`
   - `projects/engine_v2/README.md`
   - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
   - `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
   - `docs/README.md`（仅 V2 hunk）

### 5.2 不做

- 不把 CLI shadow 扩成主项目 adapter
- 不接 app / web / ai
- 不直接引入真实生产 signal artifact / DB / IO
- 不重开 `Phase 4 forced-closeout / house-rule`

---

## 6. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLED_CASH_PRECEDENCE_PLAN_2026-04-12.md`
4. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
5. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
6. `projects/engine_v2/docs/README.md`
7. `projects/engine_v2/README.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
9. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
10. `docs/README.md`

---

## 7. 分步计划

### Step 1 - 选题落盘

- 把 68-case 审计结论写进本文
- 明确为什么单一 legacy adapter-generated pending-bucket-order blind spot 还不够
- 明确本轮选题是 legacy adapter-generated settled-cash-precedence blind spot

### Step 2 - 新增 adapter-generated case

- 基于现有 same-day proceeds partial-reuse settled-cash-precedence case，新增 1 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 signal rows
- 冻结 adapter-generated input 下的 partial mixed-source source-precedence evidence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated settled-cash-precedence evidence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：68-case 审计、当前更一般 source-precedence 缺口与本轮选题已落盘
- [x] Step 2 已完成：legacy trade_function-driven settled-cash-precedence case 已新增
- [x] Step 3 已完成：registry / summary / CLI assertions 已更新
- [x] Step 4 已完成：验证、回写与提交已完成

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or settled_cash_precedence or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_settled_cash_precedence
```

---

## 10. 风险与遗留项

1. 即使 legacy trade_function adapter-generated settled-cash precedence 已冻结，也不代表更广义的 broker / adapter integration matrix 已闭环
2. 当前仍未覆盖真实生产 signal artifact / IO surface
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `69 / 42 / 27`
3. assessment 已明确 legacy trade_function adapter-generated settled-cash-precedence blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`
- 是否复用已有 bridge helper：是；继续复用 `_clone_shadow_case_with_legacy_trade_function_input(...)`，且这轮未再新增 broker overlay helper
- suite summary 实际更新为：`case_count = 69`、`expected_parity_verified = 42`、`intentional_divergence_verified = 27`
- 实际验证结果：targeted shadow tests `6 passed, 73 deselected`；`projects/engine_v2/tests/test_cli_shadow.py -q` 为 `79 passed`；`projects/engine_v2/tests -q` 为 `241 passed`；`tests/test_documentation_contracts.py -q` 为 `3 passed in 0.70s`；`python -m engine_v2.adapters.cli --case all --engine v2_shadow` 全 69 个 case `unexpected_diffs=0`
- 关键冻结结果：`signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 6`；later partial buy 现稳定冻结 `fills[4].metadata.settled_cash_before = 100.0`、`fills[4].metadata.pending_proceeds_before = 990.0`、`fills[4].metadata.pending_proceeds_after = 490.0`、`ledger[4].cash = 0.0`、`ledger[4].pending_proceeds = 490.0`、`fills[5].metadata.settled_cash_before = 490.0`、`fills[5].metadata.pending_proceeds_after = 600.0`，以及 `ledger[7].cash = 1090.0` / `ledger[7].pending_proceeds = 0.0`
- 下一步建议：继续优先补真实 adapter-generated 输入下尚未冻结的更一般 runtime / portfolio blind spot，而不是滑向主项目接入或重新打开 `Phase 4`
