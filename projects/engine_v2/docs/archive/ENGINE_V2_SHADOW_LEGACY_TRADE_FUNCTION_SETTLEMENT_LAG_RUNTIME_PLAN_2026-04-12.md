# Engine V2 shadow legacy trade_function settlement-lag-runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-12
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 legacy `trade_function(df)` adapter-generated pending-bucket release-order blind spot 与 settled-cash source-precedence blind spot 之后，继续把 replace-gate 从“真实 legacy adapter 输入下，later buy 会不会沿正确 source / bucket precedence 消费资金”推进到“真实 legacy adapter 输入下，portfolio cash-runtime 的 settlement-lag carry / convergence 路径是否也仍稳定暴露”这一条更一般的 portfolio runtime blind spot

---

## 1. 69-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLED_CASH_PRECEDENCE_PLAN_2026-04-12.md` 完成后，fixed shadow suite 已有：

- `case_count = 69`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 27`

当前 replace-gate 已能稳定冻结的高价值 evidence 已包括：

1. fixed-order same-day funding-chain continuity
2. real `TopNEqualWeightPortfolioPolicy` 生成路径上的 same-day funding-chain continuity
3. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 top_n same-day funding-chain continuity
4. partial-reuse settlement mix / mixed-source reentry / pending-bucket order / settled-cash precedence
5. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 pending-bucket release-order blind spot
6. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 settled-cash source-precedence blind spot
7. run-end `pending_proceeds` carry、settlement-lag carry + later convergence
8. buy/sell-side open-only liquidity / rejection、depth-driven orderbook divergence
9. buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` runtime divergence

但这 69 个 case 仍有一个相邻、收益更高、且更接近 portfolio runtime surface 的 adapter-generated 缺口：

- **当前 legacy `trade_function(df)` adapter-generated 输入虽然已经冻结了“later buy 如何消费资金来源”的 source/bucket precedence blind spot，但还没有冻结“final sell proceeds 在真实 legacy adapter 输入下，是否仍会跨中间 ledger rows 留在 `pending_proceeds`，并在更晚 settlement 日重新 convergence”这条 portfolio cash-runtime blind spot。**

也就是说，当前 suite 已经能回答：

- 真实 legacy adapter 输入下，later buy 是否仍会正确继承和消费前序 order 已改写的 funding state

但还不能回答：

- **如果 blind spot 从“买单如何消费资金”推进到“组合运行时如何携带并释放 final sell proceeds”，信号仍来自真实 legacy `trade_function(df)` 输出并经 `LegacySignalAdapter` 转换，这条更一般的 settlement-lag runtime blind spot 会不会也稳定暴露。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 legacy adapter 输入线上的最高 ROI 缺口

1. `legacy trade_function adapter-generated settlement-lag runtime`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，AAA -> BBB rotation 的最终 BBB sell proceeds 是否仍先留在 `pending_proceeds`，并在 settlement lag 期间持续体现为 `cash=0 / pending_proceeds>0 / buying_power>0`
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. app / web / ai 主项目 adapter 接入
2. 真实生产 IO / artifact surface
3. 更广义的 broker / adapter integration matrix
4. margin / short / borrow / house-rule 组合
5. `Phase 4 forced-closeout / house-rule`

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + 更一般 portfolio cash-runtime carry / convergence blind spot”这条线上，**收益最高的下一轮**就是：
  - `legacy trade_function adapter-generated same_day_proceeds settlement_lag_runtime`

原因：

1. 它直接从“later buy 如何消费资金”推进到“portfolio runtime 如何携带并释放最终卖出 proceeds”
2. 它继续停留在 `projects/engine_v2/` 内，不会把 V2 滑向主项目接入
3. 现有 `_case_legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence()` 是现成 clone 基座
4. 现有 `_clone_shadow_case_with_legacy_trade_function_input(...)` 已到位，增量成本最低

---

## 3. 为什么现有边界仍然不对

即使我们现在已经知道：

- annotated frame 下的 settlement-lag runtime blind spot 已冻结
- legacy `trade_function(df)` adapter-generated path 下的 pending-bucket-order blind spot 已冻结
- legacy `trade_function(df)` adapter-generated path 下的 settled-cash-precedence blind spot 也已冻结

如果边界仍画成：

- “只要真实 legacy adapter 输入已经冻结过 funding source / bucket consumption precedence，就足够代表 portfolio-level cash-runtime carry / convergence matrix”

这个边界还是不对，因为：

1. **funding precedence 不能替代 runtime carry**
   - pending-bucket order / settled-cash precedence 证明的是“later buy 前，资金如何被消费”
   - settlement-lag runtime 证明的是“final sell 后，资金如何在多个后续 ledger rows 中继续以 `pending_proceeds` 形式存在并最终 convergence”
2. **later buy 证据正确，不代表 terminal sell carry 正确**
   - 前半段可以买对、买得动、买前 buying power 也对
   - 但 final sell 之后如果 proceeds 被直接沉到 `cash`，那 portfolio runtime shape 仍然错了
3. **aggregate end-state 正确，不代表 intermediate runtime 正确**
   - V1 / V2 最后都可能回到同一个 `end_equity`
   - 甚至最终 settlement 日也可能重新 convergence
   - 但 replace-gate 真正要冻结的是中间 rows 的 runtime contract，而不是最终结果碰巧一致
4. **真实 legacy adapter 输入仍可能改变 carry/convergence path**
   - `LegacySignalAdapter` 不只负责 symbol fallback，还会改变 shared shadow signal 的生成路径
   - 如果不把 settlement-lag runtime 也冻结，就会把“adapter 输入路径对更一般 portfolio cash-runtime 也正确”误当成已覆盖

所以当前更合理的边界应该是：

- 不只冻结 legacy adapter 输入下的 funding precedence blind spot；
- 还要冻结 **真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转成共享 shadow input 后，portfolio final sell proceeds 是否仍稳定经历 `pending_proceeds carry -> buying_power carry -> later settlement convergence` 这一整条 runtime 路径。**

---

## 4. 目标

**新增 1 个 legacy `trade_function(df)` adapter-generated intentional-divergence case，把“raw frame 本身不写 `direction/score`，而是由真实 legacy trade_function 输出再驱动 portfolio settlement-lag runtime divergence”这条更一般 portfolio cash-runtime evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - 暂定 `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence`
2. fixed shadow suite 从 `69` 个 case 扩到 `70` 个 case
3. `intentional_divergence_verified` 从 `27` 增到 `28`
4. replace-gate 能同时回答：
   - annotated signal rows 下 settlement-lag runtime blind spot 是否正确暴露
   - legacy `trade_function(df)` adapter-generated input 下，同一 blind spot 是否也正确暴露
5. manifest 继续显式区分：
   - `signal_input_mode`
   - raw frame signal rows
   - adapter-generated effective signals
6. 新 case 预期冻结：
   - `signal_input_mode = legacy_trade_function`
   - `raw_signal_count = 0`
   - `signal_count = 4`
   - final BBB sell 之后的 `pending_proceeds` carry / `buying_power` carry / later settlement convergence

---

## 5. 本轮范围

### 5.1 要做

1. 新增 1 个 legacy trade_function-driven same-day proceeds settlement-lag-runtime intentional-divergence case
2. 复用现有 shared adapter-generated signal path，不新增主项目接入
3. 在 manifest/CLI tests 里显式冻结：
   - `signal_input_mode = legacy_trade_function`
   - `raw_signal_count = 0`
   - effective `signal_count`
   - intermediate `ledger` carry / final convergence evidence
4. 更新 registry、suite summary、reason counts、coverage axis counts 与 CLI tests
5. 更新：
   - `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-12.md`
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
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLEMENT_LAG_RUNTIME_PLAN_2026-04-12.md`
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

- 把 69-case 审计结论写进本文
- 明确为什么单一 legacy adapter-generated funding precedence blind spot 还不够
- 明确本轮选题是 legacy adapter-generated settlement-lag runtime blind spot

### Step 2 - 新增 adapter-generated case

- 基于现有 same-day proceeds settlement-lag runtime case，新增 1 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 signal rows
- 冻结 adapter-generated input 下的 portfolio cash-runtime carry / convergence evidence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated settlement-lag runtime evidence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：69-case 审计、当前更一般 portfolio cash-runtime 缺口与本轮选题已落盘
- [x] Step 2 已完成：adapter-generated settlement-lag runtime case 已实现
- [x] Step 3 已完成：registry / summary / CLI assertions 已更新
- [x] Step 4 已完成：验证、回写与提交已完成

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or settlement_lag_runtime or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_settlement_lag_runtime
```

---

## 10. 风险与遗留项

1. 即使 legacy trade_function adapter-generated settlement-lag runtime 已冻结，也不代表更广义的 broker / adapter integration matrix 已闭环
2. 当前仍未覆盖真实生产 signal artifact / IO surface
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `70 / 42 / 28`
3. assessment 已明确 legacy trade_function adapter-generated settlement-lag runtime blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence`
- 是否复用已有 bridge helper：是；继续复用 `_clone_shadow_case_with_legacy_trade_function_input(...)`，且这轮未再新增 broker overlay helper
- suite summary 实际更新为：`case_count = 70`、`expected_parity_verified = 42`、`intentional_divergence_verified = 28`
- 实际验证结果：targeted shadow tests `7 passed, 73 deselected`；`projects/engine_v2/tests/test_cli_shadow.py -q` 为 `80 passed`；`projects/engine_v2/tests -q` 为 `242 passed`；`tests/test_documentation_contracts.py -q` 为 `3 passed in 0.11s`；`python -m engine_v2.adapters.cli --case all --engine v2_shadow` 全 70 个 case `unexpected_diffs=0`
- 关键冻结结果：`signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 4`；BBB entry 现稳定冻结 `fills[2].metadata.pending_proceeds_before = 1000.0` 与 `fills[2].metadata.buying_power_before = 1000.0`；final BBB sell 现稳定冻结 `fills[3].metadata.pending_proceeds_after = 1200.0`、`ledger[3].cash = 0.0`、`ledger[3].pending_proceeds = 1200.0`、`ledger[4].cash = 0.0`、`ledger[4].pending_proceeds = 1200.0`、`ledger[4].buying_power = 1200.0`，以及 `ledger[5].cash = 1200.0` / `ledger[5].pending_proceeds = 0.0`
- 下一步建议：继续优先补真实 adapter-generated 输入下尚未冻结的更一般 runtime / portfolio blind spot，或真实 shadow diff 暴露的新 contract gap，而不是滑向主项目接入或重新打开 `Phase 4`
