# Engine V2 shadow legacy trade_function pure orderbook price-path blind spots 实施计划

**文档状态**: completed
**创建日期**: 2026-04-14
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 multi-symbol same-day proceeds run-end cash split blind spot 之后，继续把 replace-gate 从“adapter-generated 输入下 portfolio cash-runtime blind spot 是否稳定成立”推进到“adapter-generated 输入下剩余两条纯 orderbook price-path blind spot 是否也稳定成立”这一组更纯粹的 execution reference/liquidity blind spot

---

## 1. 79-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_RUN_END_CARRY_PLAN_2026-04-14.md` 完成后，fixed shadow suite 已有：

- `case_count = 79`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 37`

当前 replace-gate 已冻结的真实 legacy adapter 输入 evidence，已经覆盖：

1. top_n same-day funding-chain continuity
2. pending-bucket release-order blind spot
3. settled-cash source-precedence blind spot
4. settlement-lag carry / convergence blind spot
5. settlement-mix intermediate-row blind spot
6. mixed-source reentry fill-time funding-path blind spot
7. multi-symbol same-day proceeds run-end cash split blind spot
8. single-symbol buy-side ask-spread cash-limit partial-fill blind spot
9. single-symbol buy-side open-only volume-cap partial-fill blind spot
10. single-symbol buy-side zero-volume hard-rejection blind spot
11. single-symbol sell-side bid-depth VWAP exit blind spot
12. single-symbol sell-side open-only volume-cap partial-exit blind spot
13. single-symbol sell-side zero-volume hard-rejection blind spot

但这 79 个 case 之后，adapter-generated single-symbol orderbook price-path matrix 仍留下一组高价值、低成本、且边界更纯的缺口：

- **当前 suite 虽然已经冻结了 legacy trade_function adapter-generated ask-spread cash-limit blind spot，也冻结了 legacy trade_function adapter-generated sell bid-depth VWAP blind spot，但还没有单独冻结“同样的 adapter-generated 输入在 buy-side pure ask-depth VWAP hold path 上是否仍稳定表现为 multi-level ask-depth walking”以及“同样的 adapter-generated 输入在 symmetric bid/ask round-trip spread path 上是否仍稳定表现为 ask-side entry + bid-side exit 参考价分叉”这两条更纯粹的 orderbook price-path blind spot。**

也就是说，当前 suite 已能回答：

- adapter-generated 输入下，buy-side cash-limit / volume-cap / zero-volume blind spot 会不会仍稳定成立
- adapter-generated 输入下，sell-side bid-depth / volume-cap / zero-volume blind spot 会不会仍稳定成立
- adapter-generated 输入下，portfolio cash-runtime blind spot 会不会仍稳定成立

但还不能回答：

- **如果 blind spot 不落在 cash-limit、volume-cap、zero-volume 或 portfolio cash-runtime，而是落在更纯粹的 ask-depth VWAP 价格行走本身：raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成 buy signal 后，经 `LegacySignalAdapter` 重建 effective signal；此时 V2 的 `ask_depth` / `depth_level_count_consumed >= 2` 证据是否仍稳定暴露。**
- **如果 blind spot 落在更对称的 buy-then-sell bid/ask round-trip spread path：raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成 buy/sell signal 后，经 `LegacySignalAdapter` 重建 effective signal；此时 V2 的 `ask_price_1` entry / `bid_price_1` exit 分叉是否仍稳定暴露。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 adapter-generated pure orderbook price-path 线上的最高 ROI 缺口

1. `legacy trade_function adapter-generated depth_vwap hold divergence`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，single-symbol hold slice 是否仍稳定暴露：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - `signal_count = 1`
     - `reference_price_source = ask_price_1`
     - `liquidity_pool = ask_depth`
     - `depth_level_count_consumed >= 2`
   - 本轮动作：**直接补**

2. `legacy trade_function adapter-generated bid_ask round_trip spread divergence`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，single-symbol round-trip slice 是否仍稳定暴露：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - `signal_count = 2`
     - buy leg `reference_price_source = ask_price_1`
     - sell leg `reference_price_source = bid_price_1`
     - `liquidity_pool = ask_depth / bid_depth`
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. `Phase 4 forced-closeout / house-rule`
2. margin / short / borrow / locate blind spot
3. 主项目 `app/ / web/ / ai/` 接入
4. production IO / artifact surface

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + 纯 orderbook price-path divergence”这条线上，**收益最高的下一轮**就是：
  - `legacy_next_open_trade_function_depth_vwap_hold_divergence`
  - `legacy_next_open_trade_function_bid_ask_round_trip_divergence`

原因：

1. 它们是当前剩余少数仍可低成本补齐、且不需要新 bridge helper 的 real adapter-generated blind spot
2. 它们直接把 adapter-generated execution evidence 从 cash-limit / volume-cap / zero-volume / sell bid-depth 推进到更纯的 buy-side ask-depth 与 symmetric bid/ask reference-price path
3. 它们仍完全停留在 repo-local `v2_shadow` 内，不会把 V2 滑向主项目接入或 `Phase 4`
4. 现有 `_case_legacy_next_open_depth_vwap_hold_divergence()` 与 `_case_legacy_next_open_bid_ask_round_trip_divergence()` 已是现成 base case
5. 现有 `_clone_shadow_case_with_legacy_trade_function_input(...)` 可直接复用，无需再改 single-symbol legacy trade_function 的 V1 bridge 边界

---

## 3. 为什么现有边界仍然不对

当前边界的问题，不是“已经有多条 legacy adapter 输入 execution blind spot”，而是：

1. **已经冻结 adapter-generated ask-spread cash-limit / buy volume-cap / buy zero-volume / sell bid-depth / sell volume-cap / sell zero-volume blind spot，不等于已经冻结 adapter-generated pure orderbook price-path blind spot。**
2. 如果 replace-gate 只看到：
   - adapter-generated 输入下 ask-spread + cash-limit partial fill 已成立
   - adapter-generated 输入下 sell-side bid-depth VWAP 已成立
   - adapter-generated 输入下 volume-cap / zero-volume blind spot 已成立
   - 就把它误当成
   - adapter-generated 输入下 buy-side pure ask-depth walking 与 symmetric bid/ask round-trip spread 也已经正确
   - 这条推断本身就是错的
3. pure orderbook price-path blind spot 的关键，不只是“有没有 divergence”，而是：
   - divergence 是否真的来自 `ask_depth` 多档行走
   - divergence 是否真的来自 `ask_price_1` 买入 / `bid_price_1` 卖出的 reference-price split
   - 而不是被 cash-limit / volume-cap / rejection 或 bridge 噪声污染
4. 因此，如果本轮不补这两条 adapter-generated pure orderbook case，当前边界仍会把：
   - “legacy adapter 输入下若干 execution blind spot 已冻结”
   - 错当成
   - “legacy adapter 输入下纯 orderbook price-path 也已经冻结”

所以当前边界仍然不对，缺的不是继续扩张更大状态空间，而是**把 adapter-generated fixed evidence 正式推进到 pure orderbook price-path blind spot**。

---

## 4. 本轮实施对象

### 4.1 目标 case

- 计划新增：
  - `legacy_next_open_trade_function_depth_vwap_hold_divergence`
  - `legacy_next_open_trade_function_bid_ask_round_trip_divergence`

### 4.2 复用基座

- 直接复用现有 base case：
  - `_case_legacy_next_open_depth_vwap_hold_divergence()`
  - `_case_legacy_next_open_bid_ask_round_trip_divergence()`
- 直接复用现有 helper：
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`

### 4.3 本轮预期冻结的关键证据

至少冻结：

1. `signal_input_mode = legacy_trade_function`
2. `raw_signal_count = 0`
3. `signal_count = 1 / 2`
4. depth VWAP hold：
   - `fills[0].metadata.reference_price_source = ask_price_1`
   - `fills[0].metadata.liquidity_pool = ask_depth`
   - `fills[0].metadata.depth_level_count_consumed >= 2`
5. bid/ask round-trip：
   - `fills[0].metadata.reference_price_source = ask_price_1`
   - `fills[1].metadata.reference_price_source = bid_price_1`
   - `fills[0].metadata.liquidity_pool = ask_depth`
   - `fills[1].metadata.liquidity_pool = bid_depth`

---

## 5. 预期变更范围

### 必改

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 adapter-generated pure orderbook case factory
   - 把 case 注册到 fixed shadow registry

2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 stable registry tuple
   - 更新 suite summary / reason counts / coverage counts
   - 新增针对 adapter-generated depth VWAP 与 bid/ask round-trip blind spot 的固定断言

3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ORDERBOOK_PRICE_PATH_PLAN_2026-04-14.md`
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

- `79 / 42 / 37`

变为：

- `81 / 42 / 39`

并至少新增这些计数变化：

1. `intentional_divergence_reason_counts.bid_ask_round_trip_spread`
   - `1 -> 2`
2. `intentional_divergence_reason_counts.orderbook_depth_vwap`
   - `1 -> 2`
3. `coverage_counts.orderbook_shape.bid_ask_spread`
   - `1 -> 2`
4. `coverage_counts.orderbook_shape.multi_level_ask_depth_vwap`
   - `1 -> 2`
5. `coverage_counts.trade_pattern.hold`
   - `10 -> 11`
6. `coverage_counts.trade_pattern.round_trip`
   - `12 -> 13`
7. `coverage_counts.cash_shape.full_fill`
   - `53 -> 55`
8. `coverage_counts.portfolio_shape.single_symbol`
   - `17 -> 19`

---

## 7. 执行步骤

### Step 1 - 落盘本轮计划

- 把 79-case 审计结论写进本文
- 明确为什么 adapter-generated cash-limit / sell bid-depth / volume-cap / zero-volume blind spot 已冻结仍不够
- 明确本轮选题是 adapter-generated pure orderbook price-path blind spots

### Step 2 - 新增 adapter-generated case

- 基于现有 non-fixed base case，新增 2 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 buy/sell signal rows
- 冻结 adapter-generated 输入下的 pure ask-depth VWAP hold 与 symmetric bid/ask round-trip evidence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated orderbook price-path evidence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：79-case 审计、当前 pure orderbook price-path 缺口与本轮选题已落盘
- [x] Step 2 已完成：`projects/engine_v2/src/engine_v2/adapters/cli.py` 已新增 `legacy_next_open_trade_function_depth_vwap_hold_divergence` 与 `legacy_next_open_trade_function_bid_ask_round_trip_divergence`，并注册到 fixed shadow registry
- [x] Step 3 已完成：`projects/engine_v2/tests/test_cli_shadow.py` 已更新 stable registry tuple、suite summary、reason counts、coverage axis counts，并新增两条 dedicated CLI assertions
- [x] Step 4 已完成：targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite 已跑通，相关 V2 文档已同步回写

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or depth_vwap or bid_ask or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_orderbook_price_path
```

实际结果：

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or depth_vwap or bid_ask or registry_is_stable or summarizes_coverage_contract"` -> `22 passed, 72 deselected, 188 warnings in 36.19s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `94 passed, 188 warnings in 55.50s`
- `python -m pytest projects/engine_v2/tests -q` -> `256 passed, 512 warnings in 62.53s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.11s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_orderbook_price_path` -> `shadow_suite_manifest.json` 已稳定落 `case_count = 81`、`comparison_status_counts.verified = 81`、`comparison_type_counts.intentional_divergence = 39`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`；并确认 `bid_ask_round_trip_spread = 2`、`orderbook_depth_vwap = 2`、`coverage_counts.trade_pattern.hold = 11`、`coverage_counts.trade_pattern.round_trip = 13`；临时输出目录随后已清理

---

## 10. 风险与遗留项

### 当前风险

1. 这两条 case 虽然走的是 shared shadow signal path，但仍需确认新增 blind spot 确实来自 adapter-generated orderbook price-path divergence，而不是 doc count 或 manifest 误配
2. suite summary / coverage counts 更新后，`bid_ask_round_trip_spread` 与 `orderbook_depth_vwap` 相关 reason 和 axis 计数都需要同步，否则文档契约和 coverage contract 会失配
3. 顶层 `docs/README.md` 仍有非 V2 脏改动，提交时必须只暂存 V2 hunk

### 本轮完成后仍明确不解决

1. `Phase 4 forced-closeout / house-rule`
2. margin / short / borrow / locate blind spot
3. production adapter / IO / rollout gate

---

## 11. 完成判定

本轮只有在以下条件同时满足时才算完成：

1. `legacy_next_open_trade_function_depth_vwap_hold_divergence` 与 `legacy_next_open_trade_function_bid_ask_round_trip_divergence` 已加入 fixed shadow registry
2. dedicated tests 已固定 adapter-generated pure orderbook price-path evidence
3. suite summary 已更新到 `81 / 42 / 39`
4. 文档索引、assessment、standalone/baseline diff 与顶层 `docs/README.md` 的 V2 hunk 已同步更新
5. targeted / full tests、doc contracts、CLI shadow suite 已跑通
6. 本轮改动已提交保存，才允许进入下一轮主线
