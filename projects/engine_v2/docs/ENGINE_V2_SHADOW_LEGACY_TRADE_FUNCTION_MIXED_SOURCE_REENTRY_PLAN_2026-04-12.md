# Engine V2 shadow legacy trade_function mixed-source-reentry blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-12
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 legacy `trade_function(df)` adapter-generated settlement-lag runtime blind spot 与 settlement-mix intermediate-row blind spot 之后，继续把 replace-gate 从“真实 legacy adapter 输入下，中间 mixed `cash + pending_proceeds` row 会不会稳定暴露”推进到“真实 legacy adapter 输入下，更晚 reentry buy 会不会也继续真实消费这条 mixed funding path”这一条更一般的 fill-time funding-path blind spot

---

## 1. 71-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SETTLEMENT_MIX_RUNTIME_PLAN_2026-04-12.md` 完成后，fixed shadow suite 已有：

- `case_count = 71`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 29`

当前 replace-gate 已能稳定冻结的高价值 adapter-generated evidence 已包括：

1. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 top_n same-day funding-chain continuity
2. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 pending-bucket release-order blind spot
3. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 settled-cash source-precedence blind spot
4. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 settlement-lag carry / convergence blind spot
5. real legacy `trade_function(df)` -> `LegacySignalAdapter` 输入路径上的 settlement-mix intermediate-row blind spot

但这 71 个 case 仍有一个相邻、低成本、且仍属于更一般 fill-time funding-path surface 的 adapter-generated 缺口：

- **当前 legacy `trade_function(df)` adapter-generated 输入虽然已经冻结了“mixed row 会不会显式表现为 `cash>0 + pending_proceeds>0`”，但还没有单独冻结“更晚 CCC reentry buy 是否仍会真实消费这条 mixed source，并把 `settled_cash_before + pending_proceeds_before + buying_power_before` 一起稳定投影出来”这条 mixed-source reentry blind spot。**

也就是说，当前 suite 已经能回答：

- 真实 legacy adapter 输入下，中间 mixed settlement row 会不会仍稳定暴露
- 真实 legacy adapter 输入下，final sell proceeds 会不会仍先 carry 在 `pending_proceeds` 并在更晚 settlement 日 convergence

但还不能回答：

- **如果 blind spot 正好落在两者之间：older bucket 已先 settle 成 cash，newer bucket 仍留在 `pending_proceeds`，而更晚的 reentry buy 正好同时消费这两部分资金，这条更一般的 mixed-source funding path 在真实 legacy adapter 输入下会不会也稳定暴露。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 legacy adapter 输入线上的最高 ROI 缺口

1. `legacy trade_function adapter-generated mixed-source reentry`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，更晚 CCC buy 是否仍稳定暴露：
     - `settled_cash_before = 100.0`
     - `pending_proceeds_before = 990.0`
     - `buying_power_before = 1090.0`
     - 且买后 mixed source 被完整消费
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. app / web / ai 主项目 adapter 接入
2. 真实生产 IO / artifact surface
3. 更广义的 broker / adapter integration matrix
4. margin / short / borrow / house-rule 组合
5. `Phase 4 forced-closeout / house-rule`

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + mixed-source reentry funding path”这条线上，**收益最高的下一轮**就是：
  - `legacy trade_function adapter-generated same_day_proceeds partial_reuse mixed_source_reentry`

原因：

1. 它直接补齐当前 adapter 输入线里仍缺的 fill-time funding-path 证据
2. 它继续停留在 `projects/engine_v2/` 内，不会把 V2 滑向主项目接入
3. 现有 `_case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence()` 是现成 clone 基座
4. 现有 `_clone_shadow_case_with_legacy_trade_function_input(...)` 已到位，增量成本最低

---

## 3. 为什么现有边界仍然不对

当前边界的问题，不是“没有 portfolio cash-runtime 证据”，而是：

1. **已经冻结了 mixed row，不等于已经冻结了 mixed row 会不会真实驱动后续 buy。**
2. 如果 replace-gate 只看到中间 ledger row `cash=100.0 / pending_proceeds=990.0 / buying_power=1090.0`，却没有冻结更晚 CCC buy 的真实消费路径，就仍可能把：
   - “row 看起来对”
   - 误当成
   - “后续 funding path 也一定对”
3. 但 mixed-source blind spot 的真正高价值部分，本来就不只是静态 row，而是：
   - later buy 前是否同时暴露 `settled_cash_before`
   - 是否同时暴露 `pending_proceeds_before`
   - 是否把两者合成为正确的 `buying_power_before`
   - buy 后是否把 mixed source 正确消费到 `0 / 0`
4. 因此，如果本轮不补这条 adapter-generated mixed-source reentry case，当前边界仍会把：
   - “legacy adapter 输入下 intermediate row 已冻结”
   - 错当成
   - “legacy adapter 输入下 fill-time mixed-source funding path 也已经冻结”

所以当前边界仍然不对，缺的不是更多 row 数量，而是**从静态 mixed row 继续推进到动态 mixed-source consumption**。

---

## 4. 本轮实施对象

### 4.1 目标 case

- 计划新增：
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`

### 4.2 复用基座

- 直接复用现有 base case：
  - `_case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence()`
- 直接复用现有 helper：
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`

### 4.3 本轮预期冻结的关键证据

至少冻结：

1. `signal_input_mode = legacy_trade_function`
2. `raw_signal_count = 0`
3. `signal_count = 6`
4. `fills[2].metadata.pending_proceeds_after = 100.0`
5. `fills[3].metadata.pending_proceeds_after = 1090.0`
6. `fills[4].metadata.settled_cash_before = 100.0`
7. `fills[4].metadata.available_cash_before = 100.0`
8. `fills[4].metadata.pending_proceeds_before = 990.0`
9. `fills[4].metadata.buying_power_before = 1090.0`
10. `fills[4].metadata.settled_cash_after = 0.0`
11. `fills[4].metadata.pending_proceeds_after = 0.0`
12. `fills[5].metadata.pending_proceeds_after = 1090.0`
13. `ledger[7].cash = 1090.0`
14. `ledger[7].pending_proceeds = 0.0`

---

## 5. 预期变更范围

### 必改

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 adapter-generated mixed-source reentry case factory
   - 把 case 注册到 fixed shadow registry

2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 stable registry tuple
   - 更新 suite summary / reason counts / coverage counts
   - 新增针对 adapter-generated mixed-source reentry blind spot 的固定断言

3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_MIXED_SOURCE_REENTRY_PLAN_2026-04-12.md`
   - 持续回写实施进度、验证结果与最终结论

### 实施后需同步回写

1. `projects/engine_v2/docs/README.md`
2. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
3. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
4. `projects/engine_v2/README.md`
5. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
6. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
7. `docs/README.md`（只提交 V2 对应 hunk）

---

## 6. 预期 suite 变化

本轮完成后，预期 fixed shadow suite 从：

- `71 / 42 / 29`

变为：

- `72 / 42 / 30`

并至少新增这些计数变化：

1. `intentional_divergence_reason_counts.same_day_proceeds_partial_reuse_mixed_source_reentry`
   - `1 -> 2`
2. `coverage_counts.cash_shape.same_day_proceeds_partial_reuse_mixed_source_reentry`
   - `1 -> 2`
3. `coverage_counts.trade_pattern.same_day_proceeds_partial_reuse_mixed_source_reentry`
   - `1 -> 2`
4. `coverage_counts.portfolio_shape.multi_symbol_topn_rotation`
   - `11 -> 12`
5. `coverage_counts.orderbook_shape.open_only`
   - `47 -> 48`

---

## 7. 执行步骤

### Step 1 - 落盘本轮计划

- 把 71-case 审计结论写进本文
- 明确为什么单一 mixed row blind spot 还不够
- 明确本轮选题是 legacy adapter-generated mixed-source reentry blind spot

### Step 2 - 新增 adapter-generated case

- 基于现有 mixed-source reentry case，新增 1 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 signal rows
- 冻结 adapter-generated 输入下的 mixed-source reentry funding path evidence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated mixed-source reentry evidence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：71-case 审计、当前 fill-time funding-path 缺口与本轮选题已落盘
- [x] Step 2 已完成：`projects/engine_v2/src/engine_v2/adapters/cli.py` 已新增 adapter-generated mixed-source reentry case factory，并注册到 fixed shadow registry
- [x] Step 3 已完成：`projects/engine_v2/tests/test_cli_shadow.py` 已更新 stable registry / suite contract / coverage counts，并新增 adapter-generated mixed-source reentry 固定断言
- [x] Step 4 已完成：验证、回写与提交材料已完成，本轮改动与本文一并提交保存

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or mixed_source_reentry or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_mixed_source_reentry
```

实际结果：

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or mixed_source_reentry or registry_is_stable or summarizes_coverage_contract"` -> `9 passed, 73 deselected, 164 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `82 passed, 164 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `244 passed, 488 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_mixed_source_reentry` -> `shadow_suite_manifest.json` 稳定落盘 `case_count=72`、`comparison_status_counts.verified=72`、`comparison_type_counts.intentional_divergence=30`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，临时输出目录已清理

---

## 10. 风险与遗留项

1. 即使 legacy trade_function adapter-generated mixed-source reentry 已冻结，也不代表更广义的 broker / adapter integration matrix 已闭环
2. 当前仍未覆盖真实生产 signal artifact / IO surface
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `72 / 42 / 30`
3. assessment 已明确 legacy trade_function adapter-generated mixed-source reentry blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`
- 是否复用已有 bridge helper：是；继续复用 `_case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence()` 与 `_clone_shadow_case_with_legacy_trade_function_input(...)`，未新增 broker overlay helper
- suite summary 实际更新为：`72 / 42 / 30`
- 实际验证结果：targeted shadow / 全量 `test_cli_shadow.py` / 全量 `projects/engine_v2/tests` / `tests/test_documentation_contracts.py` / 全量 CLI `v2_shadow` 均通过，且全 72 个 fixed shadow case `unexpected_diff_total=0`
- 关键冻结结果：`input_summary.signal_input_mode=legacy_trade_function`、`raw_signal_count=0`、`signal_count=6`、`fills[4].metadata.settled_cash_before=100.0`、`fills[4].metadata.pending_proceeds_before=990.0`、`fills[4].metadata.buying_power_before=1090.0`、`fills[4].metadata.settled_cash_after=0.0`、`fills[4].metadata.pending_proceeds_after=0.0`、`fills[5].metadata.pending_proceeds_after=1090.0`、`ledger[7].cash=1090.0`、`ledger[7].pending_proceeds=0.0`
- 下一步建议：继续保持 `Phase 4` deferred；若仍沿 fixed shadow 扩线，应优先处理更一般 portfolio / execution runtime blind spot 或真实 shadow diff 暴露的新 contract gap，而不是继续机械扩写同一族 adapter-generated 局部组合
