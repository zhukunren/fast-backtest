# Engine V2 shadow legacy trade_function sell bid-depth blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-13
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 funding-path blind spot，以及单标的 buy-side ask-spread cash-limit execution blind spot 之后，继续把 replace-gate 从“adapter-generated 输入下 buy-side ask reference / cash-limit partial fill 是否成立”推进到“adapter-generated 输入下 sell-side bid-depth VWAP exit 是否也稳定成立”这一条更一般 execution-runtime blind spot

---

## 1. 73-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ASK_SPREAD_CASH_LIMIT_PLAN_2026-04-13.md` 完成后，fixed shadow suite 已有：

- `case_count = 73`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 31`

当前 replace-gate 已冻结的真实 legacy adapter 输入 evidence，已经覆盖：

1. top_n same-day funding-chain continuity
2. pending-bucket release-order blind spot
3. settled-cash source-precedence blind spot
4. settlement-lag carry / convergence blind spot
5. settlement-mix intermediate-row blind spot
6. mixed-source reentry fill-time funding-path blind spot
7. single-symbol ask-spread cash-limit partial-fill blind spot

但这 73 个 case 之后，adapter-generated execution-runtime surface 仍留下一条相邻、低成本、且高价值的 sell-side 缺口：

- **当前 suite 虽然已经冻结了真实 legacy adapter 输入下的 buy-side ask-spread cash-limit partial fill，但还没有单独冻结“同样的 adapter-generated 输入在 sell-side bid-depth VWAP exit 上是否仍会稳定表现为 bid-side reference-price drift + multi-level depth consumption”这条 execution-runtime blind spot。**

也就是说，当前 suite 已能回答：

- adapter-generated 输入下，buy-side ask reference / cash-limit partial fill 会不会仍稳定成立

但还不能回答：

- **如果 blind spot 不在 buy-side entry，而在 sell-side exit：raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成 buy/sell signals 后，经 `LegacySignalAdapter` 重建 effective signal；此时 bid-side depth walking 与 VWAP exit 的 intentional divergence 是否仍稳定暴露。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 adapter-generated 输入线上的最高 ROI sell-side execution 缺口

1. `legacy trade_function adapter-generated sell bid-depth VWAP round trip`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，single-symbol round-trip slice 是否仍稳定暴露：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - `signal_count = 2`
     - V1 `buy @ 1.0 x 10`
     - V1 `sell @ 1.5 x 10`
     - V2 `sell @ 1.88 x 10`
     - `reference_price_source = bid_price_1`
     - `liquidity_pool = bid_depth`
     - `depth_level_count_consumed >= 2`
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. margin / short / borrow / locate / house-rule
2. `Phase 4 forced-closeout / house-rule`
3. 主项目 `app/ / web/ / ai/` 接入
4. production IO / artifact surface

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + sell-side execution-runtime intentional divergence”这条线上，**收益最高的下一轮**就是：
  - `legacy trade_function adapter-generated sell_bid_depth_vwap round_trip_divergence`

原因：

1. 它直接把 adapter-generated fixed evidence 从 buy-side execution blind spot 推进到 sell-side execution blind spot
2. 它仍完全停留在 repo-local `v2_shadow` 内，不会把 V2 滑向主项目接入或 `Phase 4`
3. 现有 `_case_legacy_next_open_sell_bid_depth_round_trip_divergence()` 是现成 base case
4. 现有 `_clone_shadow_case_with_legacy_trade_function_input(...)` 可直接复用，而本轮唯一额外复杂点也已收口：single-symbol legacy trade_function 的 V1 bridge 只需重建 effective signal，不必整体切换到 broker 语义

---

## 3. 为什么现有边界仍然不对

当前边界的问题，不是“已经有 adapter-generated execution-runtime case”，而是：

1. **已经冻结 adapter-generated buy-side ask-spread cash-limit blind spot，不等于已经冻结 adapter-generated sell-side bid-depth VWAP blind spot。**
2. 如果 replace-gate 只看到：
   - legacy adapter 输入下的 funding path
   - legacy adapter 输入下的 mixed-source runtime
   - legacy adapter 输入下的 buy-side ask reference / cash-limit partial fill
   - 就把它误当成
   - legacy adapter 输入对 sell-side bid reference、bid-depth walking、VWAP exit pricing 也已经正确
   - 这条推断本身就是错的
3. sell-side execution blind spot 的高价值部分，本来就不是入场，而是：
   - exit leg 是否仍稳定落在 `bid_price_1`
   - sell leg 是否真的消费了多档 `bid_depth`
   - `depth_level_count_consumed` 是否仍至少为 `2`
   - V1/V2 end-equity / curve drift 会不会仍保持原本 intentional divergence
4. 因此，如果本轮不补这条 adapter-generated sell-bid-depth case，当前边界仍会把：
   - “legacy adapter 输入下 buy-side execution blind spot 已冻结”
   - 错当成
   - “legacy adapter 输入下 sell-side execution blind spot 也已经冻结”

所以当前边界仍然不对，缺的不是更多 buy-side case，而是**把 adapter-generated fixed evidence 正式推进到 sell-side bid-depth VWAP divergence**。

### 3.1 本轮实施中暴露出的更深一层边界错误

在把新 case 接到 fixed shadow registry 并补上初版测试后，当前实现又暴露出一个更深层的 V1 bridge 语义问题：

1. 上一轮为了修复 single-symbol legacy `trade_function(df)` case 走原始单标的桥接时的 no-op 问题，把
   - `uses_legacy_trade_function and not fixed_orders`
   - 统一路由到了
   - `_run_v1_broker_case(...)`
2. 这对 hold-style case 足够，因为它至少能把 adapter-generated buy signal 真正变成成交
3. 但对本轮的 single-symbol round-trip case，这条统一路由会把 V1 的卖出语义从旧单标的 `backtest_results(..., sell_timing=\"signal_close\")`
   - 变成 broker bridge 的 `sell_timing=\"next_open\"`
4. 结果就是：
   - base 单标的 case 的 V1 卖出仍是 `2024-01-04 @ 1.5`
   - 新增 trade_function case 走 broker bridge 后，V1 卖出变成 `2024-01-05 @ 2.0`
5. 这说明当前错误不只是“旧单标的桥接吃不到 adapter-generated signal”，更是：
   - **把“single-symbol legacy trade_function 需要有效信号重建”误当成“single-symbol legacy trade_function 必须整体改走 broker 语义”。**

正确边界应该是：

1. `fixed_orders`
   - 继续走 `_run_v1_fixed_order_case(...)`
2. `uses_legacy_trade_function and is_multi_symbol`
   - 继续走 `_run_v1_broker_case(...)`
3. `uses_legacy_trade_function and single_symbol`
   - 先用真实 legacy `trade_function(df)` 生成 effective signal
   - 再把该 signal 作为 `signal_df` 喂给旧单标的 `backtest_results(...)`
   - 保留 `buy_timing=next_open / sell_timing=signal_close`
4. 纯 annotated single-symbol frame
   - 继续走原有旧单标的桥接

也就是说，本轮真正要修的不是“再补一个 case 就够了”，而是**把 single-symbol legacy trade_function 的 V1 bridge 从“整体切到 broker 语义”改成“只重建信号，不改旧单标的成交语义”**。

---

## 4. 本轮实施对象

### 4.1 目标 case

- 实际新增：
  - `legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence`

### 4.2 复用基座

- 直接复用现有 base case：
  - `_case_legacy_next_open_sell_bid_depth_round_trip_divergence()`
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
10. `v2_result.fills[1].side = sell`
11. `v2_result.fills[1].price = 1.88`
12. `v2_result.fills[1].quantity = 10.0`
13. `v2_result.fills[1].metadata.reference_price_source = bid_price_1`
14. `v2_result.fills[1].metadata.liquidity_pool = bid_depth`
15. `v2_result.fills[1].metadata.depth_level_count_consumed >= 2`
16. `v1_result.summary.end_equity = 15.0`
17. `v2_result.summary.end_equity = 18.8`

---

## 5. 预期变更范围

### 必改

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 adapter-generated sell bid-depth case factory
   - 把 case 注册到 fixed shadow registry

2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 stable registry tuple
   - 更新 suite summary / reason counts / coverage counts
   - 新增针对 adapter-generated sell-side bid-depth blind spot 的固定断言

3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_SELL_BID_DEPTH_PLAN_2026-04-13.md`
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

- `73 / 42 / 31`

变为：

- `74 / 42 / 32`

并至少新增这些计数变化：

1. `intentional_divergence_reason_counts.sell_bid_depth_vwap`
   - `1 -> 2`
2. `coverage_counts.trade_pattern.round_trip`
   - `9 -> 10`
3. `coverage_counts.cash_shape.full_fill`
   - `48 -> 49`
4. `coverage_counts.portfolio_shape.single_symbol`
   - `12 -> 13`
5. `coverage_counts.orderbook_shape.sell_bid_depth_vwap`
   - `1 -> 2`

---

## 7. 执行步骤

### Step 1 - 落盘本轮计划

- 把 73-case 审计结论写进本文
- 明确为什么 adapter-generated buy-side execution blind spot 已冻结仍不够
- 明确本轮选题是 adapter-generated sell-side bid-depth VWAP blind spot

### Step 2 - 新增 adapter-generated case

- 基于现有 sell-side bid-depth round-trip divergence case，新增 1 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 buy/sell signal rows
- 冻结 adapter-generated 输入下的 bid-side reference-price + multi-level depth consumption evidence
- 同时修正 single-symbol legacy `trade_function` 的 V1 bridge：
  - 不再把所有 single-symbol legacy `trade_function` case 统一切到 broker bridge
  - 改为“effective signal rebuild + old single-stock `backtest_results(...)`”路径

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated sell-side bid-depth execution evidence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：73-case 审计、当前 sell-side execution-runtime 缺口与本轮选题已落盘
- [x] Step 2 已完成：adapter-generated sell-side bid-depth case 已落地，single-symbol legacy `trade_function` 的 V1 bridge 也已改成“effective signal rebuild + old single-stock bridge”
- [x] Step 3 已完成：suite contract、stable registry 与专用断言已按 `74 / 42 / 32` 收口
- [x] Step 4 已完成：targeted / full-suite / doc-contract / CLI shadow 验证均通过，文档已回写并准备提交保存

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or sell_bid_depth or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_sell_bid_depth
```

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or sell_bid_depth or registry_is_stable or summarizes_coverage_contract"` -> `11 passed, 73 deselected, 168 warnings`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `84 passed, 168 warnings`
- `python -m pytest projects/engine_v2/tests -q` -> `246 passed, 492 warnings`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_sell_bid_depth` -> `shadow_suite_manifest.json` 稳定落 `case_count=74`、`comparison_status_counts.verified=74`、`comparison_type_counts.intentional_divergence=32`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，临时输出目录已清理

---

## 10. 风险与遗留项

1. 即使 legacy trade_function adapter-generated sell-side bid-depth divergence 已冻结，也不代表更广义的 orderbook / TIF / broker integration matrix 已闭环
2. 当前仍未覆盖真实生产 signal artifact / IO surface
3. single-symbol legacy `trade_function` 的 V1 bridge 不能再按“是否需要 adapter-generated signal”粗暴分流；否则会把旧单标的 `signal_close` 卖出语义错误地替换成 broker `next_open` 语义
4. suite-wide `ledger.cash` parity 仍继续 deferred
5. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `74 / 42 / 32`
3. assessment 已明确 legacy trade_function adapter-generated sell-side bid-depth blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：
  - `legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence`
- single-symbol legacy trade_function bridge 是否改为 effective-signal single-stock path：
  - 是
  - `_run_v1_case()` 现分流为：`fixed_orders -> _run_v1_fixed_order_case(...)`、`multi_symbol -> _run_v1_broker_case(...)`、`single_symbol legacy trade_function -> _run_v1_single_symbol_case(..., signal_df=effective_signal_df)`、纯 annotated single-symbol -> `_run_v1_single_symbol_case(...)`
  - 这让 single-symbol legacy `trade_function(df)` case 既不会退回 raw-frame no-op，也不会错误改成 broker `sell_timing=next_open`
- suite summary 实际更新为：
  - `case_count = 74`
  - `expected_parity_verified = 42`
  - `intentional_divergence_verified = 32`
  - `intentional_divergence_reason_counts.sell_bid_depth_vwap = 2`
  - `coverage_counts.trade_pattern.round_trip = 10`
  - `coverage_counts.cash_shape.full_fill = 49`
  - `coverage_counts.portfolio_shape.single_symbol = 13`
  - `coverage_counts.orderbook_shape.sell_bid_depth_vwap = 2`
- 实际验证结果：
  - targeted shadow、full `test_cli_shadow.py`、full `projects/engine_v2/tests`、`tests/test_documentation_contracts.py` 与 CLI all-case shadow suite 均通过
- 关键冻结结果：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 2`
  - V1 现稳定保留旧单标的成交语义：
    - `2024-01-03 buy 10 @ 1.0`
    - `2024-01-04 sell 10 @ 1.5`
    - `summary.end_equity = 15.0`
  - V2 仍稳定暴露 sell-side bid-depth intentional divergence：
    - `2024-01-05 sell 10 @ 1.88`
    - `metadata.reference_price_source = bid_price_1`
    - `metadata.liquidity_pool = bid_depth`
    - `metadata.depth_level_count_consumed >= 2`
    - `summary.end_equity = 18.8`
- 下一步建议：
  - 若继续沿 legacy adapter-generated 线补 replace-gate blind spot，应优先找尚未冻结的更一般 execution / portfolio runtime surface，而不是重复 buy-side / funding-path 已相对密集的局部变体
