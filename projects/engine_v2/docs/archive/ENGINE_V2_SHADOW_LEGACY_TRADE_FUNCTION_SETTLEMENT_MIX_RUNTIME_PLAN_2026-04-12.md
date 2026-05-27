# Engine V2 shadow legacy trade_function settlement-mix-runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-12
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 legacy `trade_function(df)` adapter-generated settled-cash source-precedence blind spot 与 settlement-lag carry / convergence blind spot 之后，继续把 replace-gate 从“真实 legacy adapter 输入下，later buy 会不会按正确 source precedence 消费资金”与“final sell proceeds 会不会跨中间 rows 留在 `pending_proceeds`”推进到“真实 legacy adapter 输入下，partial-reuse 后的 mixed `cash + pending_proceeds` runtime row 是否也仍稳定暴露”这一条更一般的 portfolio cash-runtime blind spot

---

## 1. 70-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-12.md` 完成后，fixed shadow suite 已有：

- `case_count = 70`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 28`

当前 replace-gate 已能稳定冻结的高价值 evidence 已包括：

1. fixed-order same-day funding-chain continuity
2. real `TopNEqualWeightPortfolioPolicy` 生成路径上的 same-day funding-chain continuity
3. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 top_n same-day funding-chain continuity
4. pending-bucket release-order / settled-cash source-precedence
5. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 pending-bucket release-order blind spot
6. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 settled-cash source-precedence blind spot
7. run-end `pending_proceeds` carry、settlement-lag carry + later convergence
8. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 settlement-lag runtime carry / convergence blind spot
9. buy/sell-side open-only liquidity / rejection、depth-driven orderbook divergence
10. buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` runtime divergence

但这 70 个 case 仍有一个相邻、低成本、且仍属于更一般 portfolio cash-runtime surface 的 adapter-generated 缺口：

- **当前 legacy `trade_function(df)` adapter-generated 输入虽然已经冻结了“mixed source 会不会被 later buy 正确消费”与“final sell proceeds 会不会跨中间 rows 留在 `pending_proceeds`”，但还没有单独冻结“partial-reuse 之后的 intermediate mixed row，是否仍稳定表现为 `cash>0 + pending_proceeds>0`”这条 settlement-mix runtime blind spot。**

也就是说，当前 suite 已经能回答：

- 真实 legacy adapter 输入下，later buy 会不会按正确 source precedence 消费 mixed funding source
- 真实 legacy adapter 输入下，final sell proceeds 会不会先以纯 `pending_proceeds` 形式 carry，再在更晚 settlement 日 convergence

但还不能回答：

- **如果 blind spot 正好落在两者之间：older bucket 已先 settle 成 cash，而 newer bucket 仍留在 `pending_proceeds`，信号仍来自真实 legacy `trade_function(df)` 输出并经 `LegacySignalAdapter` 转换，这条 mixed settlement-mix runtime blind spot 会不会也稳定暴露。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 legacy adapter 输入线上的最高 ROI 缺口

1. `legacy trade_function adapter-generated settlement-mix runtime`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，partial-reuse 后的 intermediate ledger row 是否仍稳定表现为 `cash=100.0 / pending_proceeds=990.0 / buying_power=1090.0`
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. app / web / ai 主项目 adapter 接入
2. 真实生产 IO / artifact surface
3. 更广义的 broker / adapter integration matrix
4. margin / short / borrow / house-rule 组合
5. `Phase 4 forced-closeout / house-rule`

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + mixed `cash + pending_proceeds` intermediate runtime row”这条线上，**收益最高的下一轮**就是：
  - `legacy trade_function adapter-generated same_day_proceeds partial_reuse settlement_mix_runtime`

原因：

1. 它直接补齐当前 adapter 输入线里仍缺的一块中间态 runtime 证据
2. 它继续停留在 `projects/engine_v2/` 内，不会把 V2 滑向主项目接入
3. 现有 `_case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence()` 是现成 clone 基座
4. 现有 `_clone_shadow_case_with_legacy_trade_function_input(...)` 已到位，增量成本最低

---

## 3. 为什么现有边界仍然不对

即使我们现在已经知道：

- annotated frame 下的 settlement-mix runtime blind spot 已冻结
- legacy `trade_function(df)` adapter-generated path 下的 settled-cash-precedence blind spot 已冻结
- legacy `trade_function(df)` adapter-generated path 下的 settlement-lag-runtime blind spot 也已冻结

如果边界仍画成：

- “只要真实 legacy adapter 输入已经冻结过 mixed-source consumption precedence 和 pure pending carry / convergence，就足够代表 mixed settlement-mix runtime row”

这个边界还是不对，因为：

1. **source precedence 不能替代 runtime row**
   - settled-cash precedence 证明的是“later buy 时先吃什么”
   - settlement-mix runtime 证明的是“在 later buy 之前或另一路径里，mixed row 本身是否仍稳定存在”
2. **pure pending carry 不能替代 mixed carry**
   - settlement-lag runtime 证明的是 `cash=0 + pending_proceeds>0`
   - settlement-mix runtime 证明的是 `cash>0 + pending_proceeds>0`
   - 两者是不同 portfolio state，不应互相替代
3. **aggregate buying power 正确，不代表 row shape 正确**
   - `buying_power=1090.0` 可能仍然对
   - 但如果 `cash` 与 `pending_proceeds` 的 split 不对，后续 runtime 解释边界就仍然是错的
4. **真实 legacy adapter 输入仍可能改变 mixed row 形成路径**
   - `LegacySignalAdapter` 不只负责 symbol fallback，还会改变 shared shadow signal 的生成路径
   - 如果不把 mixed runtime row 也冻结，就会把“adapter 输入路径对更一般 mixed row 也正确”误当成已覆盖

所以当前更合理的边界应该是：

- 不只冻结 legacy adapter 输入下的 source-precedence blind spot 与 pure pending carry blind spot；
- 还要冻结 **真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转成共享 shadow input 后，partial-reuse 形成的 intermediate mixed `cash + pending_proceeds` row 是否仍稳定存在，并最终在更晚 settlement 日重新 convergence。**

---

## 4. 目标

**新增 1 个 legacy `trade_function(df)` adapter-generated intentional-divergence case，把“raw frame 本身不写 `direction/score`，而是由真实 legacy trade_function 输出再驱动 partial-reuse settlement-mix runtime divergence”这条更一般 portfolio cash-runtime evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - 暂定 `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence`
2. fixed shadow suite 从 `70` 个 case 扩到 `71` 个 case
3. `intentional_divergence_verified` 从 `28` 增到 `29`
4. replace-gate 能同时回答：
   - annotated signal rows 下 settlement-mix runtime blind spot 是否正确暴露
   - legacy `trade_function(df)` adapter-generated input 下，同一 blind spot 是否也正确暴露
5. manifest 继续显式区分：
   - `signal_input_mode`
   - raw frame signal rows
   - adapter-generated effective signals
6. 新 case 预期冻结：
   - `signal_input_mode = legacy_trade_function`
   - `raw_signal_count = 0`
   - `signal_count = 4`
   - intermediate `ledger[4].cash = 100.0`
   - intermediate `ledger[4].pending_proceeds = 990.0`
   - intermediate `ledger[4].buying_power = 1090.0`

---

## 5. 本轮范围

### 5.1 要做

1. 新增 1 个 legacy trade_function-driven same-day proceeds partial-reuse settlement-mix intentional-divergence case
2. 复用现有 shared adapter-generated signal path，不新增主项目接入
3. 在 manifest/CLI tests 里显式冻结：
   - `signal_input_mode = legacy_trade_function`
   - `raw_signal_count = 0`
   - effective `signal_count`
   - mixed `cash + pending_proceeds` intermediate row
4. 更新 registry、suite summary、reason counts、coverage axis counts 与 CLI tests
5. 更新：
   - `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLEMENT_MIX_RUNTIME_PLAN_2026-04-12.md`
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
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLEMENT_MIX_RUNTIME_PLAN_2026-04-12.md`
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

- 把 70-case 审计结论写进本文
- 明确为什么单一 legacy adapter-generated source-precedence blind spot 与 pure pending carry blind spot 还不够
- 明确本轮选题是 legacy adapter-generated settlement-mix runtime blind spot

### Step 2 - 新增 adapter-generated case

- 基于现有 same-day proceeds partial-reuse settlement-mix case，新增 1 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 signal rows
- 冻结 adapter-generated input 下的 mixed `cash + pending_proceeds` intermediate runtime evidence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated settlement-mix runtime evidence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：70-case 审计、当前更一般 mixed runtime row 缺口与本轮选题已落盘
- [x] Step 2 已完成：adapter-generated settlement-mix runtime case 已实现并接入 fixed shadow registry
- [x] Step 3 已完成：stable registry tuple、suite summary、reason counts、coverage axis counts 与 CLI assertions 已同步更新
- [x] Step 4 已完成：验证、回写与提交准备已完成

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or settlement_mix or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_settlement_mix_runtime
```

---

## 10. 风险与遗留项

1. 即使 legacy trade_function adapter-generated settlement-mix runtime 已冻结，也不代表更广义的 broker / adapter integration matrix 已闭环
2. 当前仍未覆盖真实生产 signal artifact / IO surface
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `71 / 42 / 29`
3. assessment 已明确 legacy trade_function adapter-generated settlement-mix runtime blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence`
- 是否复用已有 bridge helper：
  - 是
  - 继续复用 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中的 `_clone_shadow_case_with_legacy_trade_function_input(...)`
- suite summary 实际更新为：
  - `case_count = 71`
  - `expected_parity_verified = 42`
  - `intentional_divergence_verified = 29`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or settlement_mix or registry_is_stable or summarizes_coverage_contract"` -> `8 passed, 73 deselected, 162 warnings in 37.24s`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `81 passed, 162 warnings in 45.66s`
  - `python -m pytest projects/engine_v2/tests -q` -> `243 passed, 486 warnings in 69.23s (0:01:09)`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.13s`
  - 全量 CLI shadow run 已实际生成 `shadow_suite_manifest.json`，其中 `case_count = 71`、`comparison_status_counts.verified = 71`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`；临时输出目录已清理
- 关键冻结结果：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 4`
  - `fills[2].metadata.pending_proceeds_before = 1000.0`
  - `fills[2].metadata.buying_power_before = 1000.0`
  - `fills[2].metadata.pending_proceeds_after = 100.0`
  - `fills[3].metadata.pending_proceeds_before = 100.0`
  - `fills[3].metadata.pending_proceeds_after = 1090.0`
  - `ledger[4].cash = 100.0`
  - `ledger[4].pending_proceeds = 990.0`
  - `ledger[4].available_cash = 100.0`
  - `ledger[4].buying_power = 1090.0`
  - `ledger[5].cash = 1090.0`
  - `ledger[5].pending_proceeds = 0.0`
  - 该 case 现显式证明：即使 raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 经 `LegacySignalAdapter` 重建 effective signals，V2 仍会在 partial-reuse 之后稳定暴露 intermediate mixed `cash + pending_proceeds` row，而不是在 adapter-generated 输入下退化为看似 fully settled cash
- 下一步建议：
  - 继续保持 `Phase 4` deferred
  - 如 fixed shadow 仍沿 legacy adapter 输入继续推进，后续只应再补真正新增的 runtime blind spot 或真实 shadow diff 暴露的新 contract gap，而不是机械扩写已相邻的 case 数量
