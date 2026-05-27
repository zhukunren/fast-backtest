# Engine V2 shadow legacy trade_function sell zero-volume blind spot 实施计划

**文档状态**: completed record
**创建日期**: 2026-04-14
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 sell-side bid-depth VWAP blind spot 与 sell-side open-only volume-cap partial-exit blind spot 之后，继续把 replace-gate 从“adapter-generated 输入下 sell-side partial exit 是否稳定成立”推进到“adapter-generated 输入下 sell-side hard rejection / no-fill path 是否也稳定成立”这一条相邻 execution-runtime blind spot

---

## 1. 75-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SELL_VOLUME_CAP_PLAN_2026-04-13.md` 完成后，fixed shadow suite 已有：

- `case_count = 75`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 33`

当前 replace-gate 已冻结的真实 legacy adapter 输入 evidence，已经覆盖：

1. top_n same-day funding-chain continuity
2. pending-bucket release-order blind spot
3. settled-cash source-precedence blind spot
4. settlement-lag carry / convergence blind spot
5. settlement-mix intermediate-row blind spot
6. mixed-source reentry fill-time funding-path blind spot
7. single-symbol buy-side ask-spread cash-limit partial-fill blind spot
8. single-symbol sell-side bid-depth VWAP exit blind spot
9. single-symbol sell-side open-only volume-cap partial-exit blind spot

但这 75 个 case 之后，adapter-generated sell-side execution surface 仍留下一条相邻、低成本、且高价值的缺口：

- **当前 suite 虽然已经冻结了真实 legacy adapter 输入下的 sell-side open-only volume-cap partial exit，但还没有单独冻结“同样的 adapter-generated 输入在 sell-side zero-volume next-open bar 上是否仍会稳定表现为 hard rejection、无卖出成交、且只保留 buy leg”这条 execution-runtime blind spot。**

也就是说，当前 suite 已能回答：

- adapter-generated 输入下，sell-side bid reference / bid-depth walking / VWAP exit 会不会仍稳定成立
- adapter-generated 输入下，sell-side open-only liquidity cap / partial exit / `partial_fill_volume_cap` 会不会仍稳定成立

但还不能回答：

- **如果 blind spot 不落在 sell-side price/depth drift，也不落在 sell-side partial exit，而是落在 sell-side zero-volume no-fill rejection：raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成 buy/sell signals 后，经 `LegacySignalAdapter` 重建 effective signal；此时 sell leg 的完全拒绝、买入保留、以及 `no_volume` structured rejection 是否仍稳定暴露。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 adapter-generated sell-side execution 线上的最高 ROI 缺口

1. `legacy trade_function adapter-generated sell zero-volume hard rejection`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，single-symbol round-trip slice 是否仍稳定暴露：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - `signal_count = 2`
     - V1 `buy @ 1.0 x 10`
     - V1 `sell @ 1.5 x 10`
     - V2 只保留 `buy @ 1.0 x 10`
     - V2 `rejections[0].reason_code = no_volume`
     - `reference_price_source = open`
     - `next_bar_trade_date = 2024-01-05`
     - `lineage_remaining_quantity_before = 10.0`
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. margin / short / borrow / locate / house-rule
2. `Phase 4 forced-closeout / house-rule`
3. 主项目 `app/ / web/ / ai/` 接入
4. production IO / artifact surface

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + sell-side hard rejection structured evidence”这条线上，**收益最高的下一轮**就是：
  - `legacy trade_function adapter-generated sell_zero_volume round_trip_divergence`

原因：

1. 它直接把 adapter-generated sell-side fixed evidence 从“partial exit + structured rejection”推进到“hard rejection + no fill + buy-leg retention”
2. 它仍完全停留在 repo-local `v2_shadow` 内，不会把 V2 滑向主项目接入或 `Phase 4`
3. 现有 `_case_legacy_next_open_sell_zero_volume_round_trip_divergence()` 是现成 base case
4. 现有 `_clone_shadow_case_with_legacy_trade_function_input(...)` 可直接复用，且 single-symbol legacy trade_function 的 V1 bridge 语义边界已在前两轮 sell-side follow-up 收口完毕，增量成本很低

---

## 3. 为什么现有边界仍然不对

当前边界的问题，不是“已经有 adapter-generated sell-side execution case”，而是：

1. **已经冻结 adapter-generated sell-side bid-depth VWAP blind spot，加上 adapter-generated sell-side open-only volume-cap partial exit blind spot，也不等于已经冻结 adapter-generated sell-side zero-volume hard rejection blind spot。**
2. 如果 replace-gate 只看到：
   - legacy adapter 输入下的 funding path
   - legacy adapter 输入下的 mixed-source runtime
   - legacy adapter 输入下的 buy-side ask reference / cash-limit partial fill
   - legacy adapter 输入下的 sell-side bid reference / bid-depth walking / VWAP exit
   - legacy adapter 输入下的 sell-side open-only liquidity cap / partial exit
   - 就把它误当成
   - legacy adapter 输入对 sell-side zero-volume full rejection、no-fill、position retention 也已经正确
   - 这条推断本身就是错的
3. sell-side execution blind spot 的另一半高价值部分，本来就不是 partial exit，而是：
   - sell leg 是否会在 next-bar `volume = 0` 时被完全拒绝
   - V2 是否仍只留下 buy leg
   - `no_volume` 是否仍结构化落盘
   - V1/V2 end-equity / curve drift 会不会仍保持原本 intentional divergence
4. 因此，如果本轮不补这条 adapter-generated sell-zero-volume case，当前边界仍会把：
   - “legacy adapter 输入下 sell-side volume-cap partial exit blind spot 已冻结”
   - 错当成
   - “legacy adapter 输入下 sell-side zero-volume hard rejection blind spot 也已经冻结”

所以当前边界仍然不对，缺的不是更多 sell-side partial-exit 变体，而是**把 adapter-generated fixed evidence 正式推进到 sell-side zero-volume no-fill rejection divergence**。

---

## 4. 本轮实施对象

### 4.1 目标 case

- 计划新增：
  - `legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence`

### 4.2 复用基座

- 直接复用现有 base case：
  - `_case_legacy_next_open_sell_zero_volume_round_trip_divergence()`
- 直接复用现有 helper：
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`

### 4.3 本轮预期冻结的关键证据

至少冻结：

1. `signal_input_mode = legacy_trade_function`
2. `raw_signal_count = 0`
3. `signal_count = 2`
4. `v1_result.fills[0].side = buy`
5. `v1_result.fills[0].price = 1.0`
6. `v1_result.fills[0].quantity = 10.0`
7. `v1_result.fills[1].side = sell`
8. `v1_result.fills[1].price = 1.5`
9. `v1_result.fills[1].quantity = 10.0`
10. `v2_result.fills` 只保留 buy leg
11. `v2_result.fills[0].side = buy`
12. `v2_result.rejections[0].reason_code = no_volume`
13. `v2_result.rejections[0].metadata.reference_price_source = open`
14. `v2_result.rejections[0].metadata.next_bar_trade_date = 2024-01-05`
15. `v2_result.rejections[0].metadata.blocking_reason_code = no_volume`
16. `v2_result.rejections[0].metadata.lineage_remaining_quantity_before = 10.0`
17. `v1_result.summary.end_equity = 15.0`
18. `v2_result.summary.end_equity = 20.0`

---

## 5. 预期变更范围

### 必改

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 adapter-generated sell zero-volume case factory
   - 把 case 注册到 fixed shadow registry

2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 stable registry tuple
   - 更新 suite summary / reason counts / coverage counts
   - 新增针对 adapter-generated sell-side zero-volume hard rejection 的固定断言

3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SELL_ZERO_VOLUME_PLAN_2026-04-14.md`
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

- `75 / 42 / 33`

变为：

- `76 / 42 / 34`

并至少新增这些计数变化：

1. `intentional_divergence_reason_counts.sell_zero_volume_rejection`
   - `1 -> 2`
2. `coverage_counts.trade_pattern.round_trip`
   - `11 -> 12`
3. `coverage_counts.cash_shape.full_fill`
   - `50 -> 51`
4. `coverage_counts.portfolio_shape.single_symbol`
   - `14 -> 15`
5. `coverage_counts.orderbook_shape.sell_zero_volume_open_only`
   - `1 -> 2`

---

## 7. 执行步骤

### Step 1 - 落盘本轮计划

- 把 75-case 审计结论写进本文
- 明确为什么 adapter-generated sell-side volume-cap blind spot 已冻结仍不够
- 明确本轮选题是 adapter-generated sell-side zero-volume hard rejection blind spot

### Step 2 - 新增 adapter-generated case

- 基于现有 sell-side zero-volume round-trip divergence case，新增 1 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 buy/sell signal rows
- 冻结 adapter-generated 输入下的 sell-side no-fill rejection + buy-leg retention evidence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated sell-side zero-volume rejection evidence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：75-case 审计、当前 sell-side zero-volume execution 缺口与本轮选题已落盘
- [x] Step 2 已完成：`legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence` 已实现并注册到 fixed shadow registry
- [x] Step 3 已完成：stable registry、suite summary、reason counts、coverage axis counts 与 dedicated CLI assertions 已同步更新
- [x] Step 4 已完成：targeted / full shadow tests、全量 V2 tests、doc-contract tests 与全量 CLI shadow suite 已验证通过

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or sell_zero_volume or zero_volume or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_sell_zero_volume
```

---

## 10. 风险与遗留项

1. 即使 legacy trade_function adapter-generated sell-side zero-volume divergence 已冻结，也不代表更广义的 orderbook / TIF / broker integration matrix 已闭环
2. 当前仍未覆盖真实生产 signal artifact / IO surface
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `76 / 42 / 34`
3. assessment 已明确 legacy trade_function adapter-generated sell-side zero-volume blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：
  - `legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence`
- 是否复用已有 bridge helper：
  - 是；继续复用 `_clone_shadow_case_with_legacy_trade_function_input(...)` 与 `_case_legacy_next_open_sell_zero_volume_round_trip_divergence()`
- suite summary 实际更新为：
  - `case_count = 76`
  - `expected_parity_verified = 42`
  - `intentional_divergence_verified = 34`
  - `intentional_divergence_reason_counts.sell_zero_volume_rejection = 2`
  - `coverage_counts.trade_pattern.round_trip = 12`
  - `coverage_counts.cash_shape.full_fill = 51`
  - `coverage_counts.portfolio_shape.single_symbol = 15`
  - `coverage_counts.orderbook_shape.sell_zero_volume_open_only = 2`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or sell_zero_volume or zero_volume or registry_is_stable or summarizes_coverage_contract"` -> `16 passed, 71 deselected, 174 warnings`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `87 passed, 174 warnings`
  - `python -m pytest projects/engine_v2/tests -q` -> `249 passed, 498 warnings`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_sell_zero_volume` -> `case_count=76`、`comparison_status_counts.verified=76`、`comparison_type_counts.intentional_divergence=34`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
- 关键冻结结果：
  - `input_summary.signal_input_mode = legacy_trade_function`
  - `input_summary.raw_signal_count = 0`
  - `input_summary.signal_count = 2`
  - V1 `fills = [buy 10 @ 1.0, sell 10 @ 1.5]`
  - V2 `fills = [buy 10 @ 1.0]`
  - V2 `rejections[0].reason_code = no_volume`
  - V2 `rejections[0].metadata.reference_price_source = open`
  - V2 `rejections[0].metadata.next_bar_trade_date = 2024-01-05`
  - V2 `rejections[0].metadata.blocking_reason_code = no_volume`
  - V2 `rejections[0].metadata.lineage_remaining_quantity_before = 10.0`
  - `v1_result.summary.end_equity = 15.0`
  - `v2_result.summary.end_equity = 20.0`
- 下一步建议：
  - 当前 fixed shadow 已不再只冻结真实 legacy adapter 输入下的 sell-side partial-exit divergence，也开始冻结 sell-side zero-volume no-fill rejection；后续如继续沿这条 supporting line 推进，应优先转向更一般 runtime / portfolio surface 或新的真实 shadow diff contract gap，而不是重复已相对密集的单标 execution 局部变体
