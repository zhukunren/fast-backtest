# Engine V2 shadow legacy trade_function pending-bucket-order blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-12
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 legacy `trade_function(df)` adapter-generated top_n same-day funding-chain blind spot 之后，继续把 replace-gate 从“真实 legacy adapter 输入能否暴露单一 same-day funding-chain blind spot”推进到“真实 legacy adapter 输入下，stacked pending buckets 的 release-date consumption order 是否也能稳定暴露”这一条更一般的 cash-runtime blind spot

---

## 1. 67-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_INPUT_PLAN_2026-04-12.md` 完成后，fixed shadow suite 已有：

- `case_count = 67`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 25`

当前 replace-gate 已能稳定冻结的高价值 evidence 已包括：

1. fixed-order same-day funding-chain continuity
2. real `TopNEqualWeightPortfolioPolicy` 生成路径上的 same-day funding-chain continuity
3. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 top_n same-day funding-chain continuity
4. partial-reuse settlement mix / mixed-source reentry / settled-cash precedence / pending-bucket order
5. run-end `pending_proceeds` carry、settlement-lag carry + later convergence
6. buy/sell-side open-only liquidity / rejection、depth-driven orderbook divergence
7. buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` runtime divergence

但这 67 个 case 仍有一个更一般 cash-runtime 边界缺口：

- **当前 legacy `trade_function(df)` adapter-generated 输入虽然已经冻结了一条 top_n same-day funding-chain blind spot，但还没有冻结“stacked pending buckets 在真实 legacy adapter 输入下，是否仍会按 release-date 正确先后被消费”这条更一般的 cash-runtime blind spot。**

也就是说，当前 suite 已经能回答：

- 真实 legacy adapter 输入下，单一 same-day funding-chain blind spot 是否成立

但还不能回答：

- **如果同一 blind spot 升级为 stacked pending buckets 的 release-date consumption-order 问题，信号仍来自真实 legacy `trade_function(df)` 输出并经 `LegacySignalAdapter` 转换，这条更一般的 cash-runtime blind spot 会不会仍稳定暴露。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 legacy adapter 输入线上的最高 ROI 缺口

1. `legacy trade_function adapter-generated pending-bucket order`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，stacked pending buckets 的 release-date consumption order 是否仍稳定成立
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. app / web / ai 主项目 adapter 接入
2. 真实生产 IO / artifact surface
3. 更广义的 broker / adapter integration matrix
4. forced-closeout / house-rule 组合

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + 更一般 cash-runtime blind spot”这条线上，**收益最高的下一轮**就是：
  - `legacy trade_function adapter-generated same_day_proceeds pending_bucket_order`

原因：

1. 它直接从单一 funding-chain blind spot 推进到更一般的 stacked pending-bucket consumption-order blind spot
2. 它继续停留在 `projects/engine_v2/` 内，不会把 V2 滑向主项目接入
3. 它能以最低增量成本验证：真实 legacy adapter 输入不只会暴露单一资金链 continuity 问题，也会暴露更一般的 bucket ordering 问题

---

## 3. 为什么现有边界仍然不对

即使我们现在已经知道：

- annotated frame 下的 pending-bucket order blind spot 已冻结
- policy-generated path 下的 top_n funding-chain blind spot 已冻结
- legacy `trade_function(df)` adapter-generated path 下的 top_n funding-chain blind spot 也已冻结

如果边界仍画成：

- “只要真实 legacy adapter 输入已经冻结过一条 funding-chain case，就足够代表更一般 cash-runtime matrix”

这个边界还是不对，因为：

1. **single funding-chain blind spot 不能替代 stacked bucket ordering blind spot**
   - funding-chain continuity 证明的是“更晚 buy 会不会继承前序 buy 改写后的 funding state”
   - pending-bucket order 证明的是“多个 pending buckets 会不会按 release-date 顺序先后被消费”
2. **更一般的 cash-runtime blind spot 需要跨 bucket 时序**
   - 这里不只是 aggregate `buying_power` 对不对
   - 而是 older bucket / newer bucket 的先后消费顺序，会不会投影到后续 settlement-day `cash / pending_proceeds` 释放时间
3. **真实 legacy adapter 输入仍可能改变 runtime shape**
   - `LegacySignalAdapter` 会在 per-symbol frame 上排序、fallback symbol 注入、规整信号
   - 如果 replace-gate 不把更一般的 pending-bucket order blind spot 也冻结，就会把“adapter 输入路径对复杂 cash-runtime 仍正确”误当成已覆盖

所以当前更合理的边界应该是：

- 不只冻结 legacy adapter 输入下的 same-day funding-chain blind spot；
- 还要冻结 **真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转成共享 shadow input 后，stacked pending buckets 的 release-date consumption-order blind spot 是否仍稳定成立。**

---

## 4. 目标

**新增 1 个 legacy `trade_function(df)` adapter-generated intentional-divergence case，把“raw frame 本身不写 `direction/score`，而是由真实 legacy trade_function 输出再驱动 stacked pending-bucket release-order divergence”这条更一般 cash-runtime evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - 暂定 `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence`
2. fixed shadow suite 从 `67` 个 case 扩到 `68` 个 case
3. `intentional_divergence_verified` 从 `25` 增到 `26`
4. replace-gate 能同时回答：
   - annotated signal rows 下 pending-bucket order blind spot 是否正确暴露
   - legacy `trade_function(df)` adapter-generated input 下，同一 blind spot 是否也正确暴露
5. manifest 继续显式区分：
   - `signal_input_mode`
   - raw frame signal rows
   - adapter-generated effective signals

---

## 5. 本轮范围

### 5.1 要做

1. 新增 1 个 legacy trade_function-driven same-day proceeds pending-bucket-order intentional-divergence case
2. 复用现有 shared adapter-generated signal path，不新增主项目接入
3. 在 manifest/CLI tests 里显式冻结：
   - `signal_input_mode = legacy_trade_function`
   - `raw_signal_count = 0`
   - effective `signal_count`
4. 更新 registry、suite summary、reason counts、coverage axis counts 与 CLI tests
5. 更新：
   - `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_PENDING_BUCKET_ORDER_PLAN_2026-04-12.md`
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
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_PENDING_BUCKET_ORDER_PLAN_2026-04-12.md`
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

- 把 67-case 审计结论写进本文
- 明确为什么单一 legacy adapter-generated funding-chain blind spot 还不够
- 明确本轮选题是 legacy adapter-generated pending-bucket-order blind spot

### Step 2 - 新增 adapter-generated case

- 基于现有 same-day proceeds pending-bucket-order case，新增 1 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 signal rows
- 冻结 adapter-generated input 下的 pending-bucket release-order evidence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated pending-bucket-order evidence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：67-case 审计、当前更一般 cash-runtime 缺口与本轮选题已落盘
- [x] Step 2 已完成：legacy trade_function-driven pending-bucket-order case 已新增，并把 legacy trade_function 输入 clone path 收口成共享 helper
- [x] Step 3 已完成：registry / suite summary / reason counts / coverage axis / CLI assertions 已更新到 `68 / 42 / 26`
- [x] Step 4 已完成：CLI shadow / V2 tests / doc-contract tests 已通过，结果已回写，本轮可提交保存

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or pending_bucket_order or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_pending_bucket_order
```

---

## 10. 风险与遗留项

1. 即使 legacy trade_function adapter-generated pending-bucket order 已冻结，也不代表更广义的 broker / adapter integration matrix 已闭环
2. 当前仍未覆盖真实生产 signal artifact / IO surface
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `68 / 42 / 26`
3. assessment 已明确 legacy trade_function adapter-generated pending-bucket-order blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence`
- 是否复用已有 bridge helper：复用既有 structured fill/ledger + intentional-divergence evidence 合同，并把 legacy trade_function 输入 clone path 收口成 `_shadow_legacy_trade_function_from_hints` / `_build_legacy_trade_function_shadow_frame` / `_clone_shadow_case_with_legacy_trade_function_input` 三个共享 helper；既有 legacy trade_function top_n case 也已改为复用同一路径
- suite summary 实际更新为：`case_count = 68`、`expected_parity = 42`、`intentional_divergence = 26`，且 `intentional_divergence_reason_counts.same_day_proceeds_pending_bucket_order = 2`
- 实际验证结果：`python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `78 passed, 156 warnings in 59.85s`；`python -m pytest projects/engine_v2/tests -q` -> `240 passed, 480 warnings in 54.09s`；`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.13s`；`python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_pending_bucket_order` -> 全 68 个 case `unexpected_diffs=0`，临时输出目录已清理
- 关键冻结结果：新 case 现显式冻结 `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 6`，并证明在真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径下，later CCC buy 仍会先消费更早 release 的 pending bucket；对应 evidence 已固定到 `fills[2:5].metadata` 与 `ledger[4] / ledger[7]`
- 下一步建议：继续沿 fixed shadow replace-gate 这条 supporting 线，只优先补“真实 adapter-generated 输入下仍未冻结的更一般 runtime blind spot”或真实 shadow diff 暴露的新 contract gap，不把边界滑向主项目 adapter / IO / forced-closeout 主线
