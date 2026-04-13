# Engine V2 shadow legacy trade_function ask-spread cash-limit blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-13
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 funding-path / cash-runtime blind spot 之后，继续把 replace-gate 从“adapter-generated 输入下的资金路径是否正确”推进到“adapter-generated 输入下的 execution-runtime ask-spread + cash-limit partial-fill divergence 是否也稳定成立”这一条更一般 execution surface blind spot

---

## 1. 72-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_MIXED_SOURCE_REENTRY_PLAN_2026-04-12.md` 完成后，fixed shadow suite 已有：

- `case_count = 72`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 30`

当前 replace-gate 已冻结的真实 legacy adapter 输入 evidence，主要集中在：

1. top_n same-day funding-chain continuity
2. pending-bucket release-order blind spot
3. settled-cash source-precedence blind spot
4. settlement-lag carry / convergence blind spot
5. settlement-mix intermediate-row blind spot
6. mixed-source reentry fill-time funding-path blind spot

但这 72 个 case 仍留下一个相邻、低成本、且明显跨到 execution-runtime surface 的 adapter-generated 缺口：

- **当前 legacy `trade_function(df)` adapter-generated 输入虽然已经冻结了“资金如何进入 later buy / later settlement runtime”，但还没有单独冻结“同样的 adapter-generated 输入在 single-symbol ask-spread cash-limit partial-fill divergence 上是否仍会稳定表现为 ask-side reference-price drift + partial_fill_cash_limit rejection”这条 execution-runtime blind spot。**

也就是说，当前 suite 已能回答：

- adapter-generated 输入下，funding-path / carry-path / mixed-source consumption 会不会仍稳定成立

但还不能回答：

- **如果 blind spot 不在 portfolio funding path，而是在最小 single-symbol execution path：raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成信号后，经 `LegacySignalAdapter` 重建 effective signal；此时 ask-side spread 与 cash-limit partial fill 的 intentional divergence 是否仍稳定暴露。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 adapter-generated 输入线上的最高 ROI execution 缺口

1. `legacy trade_function adapter-generated ask-spread cash-limit partial fill`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，single-symbol hold slice 是否仍稳定暴露：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - V1 `buy @ 1.0 x 5`
     - V2 `buy @ 1.1 x 4`
     - `reference_price_source = ask_price_1`
     - `liquidity_pool = ask_depth`
     - `partial_fill_cash_limit`
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. margin / short / borrow / locate / house-rule
2. `Phase 4 forced-closeout / house-rule`
3. 主项目 `app/ / web/ / ai/` 接入
4. production IO / artifact surface

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + execution-runtime intentional divergence”这条线上，**收益最高的下一轮**就是：
  - `legacy trade_function adapter-generated ask_spread cash_limit hold_divergence`

原因：

1. 它直接把 adapter-generated fixed evidence 从 funding-path blind spot 推进到 execution-runtime blind spot
2. 它仍完全停留在 repo-local `v2_shadow` 内，不会把 V2 滑向主项目接入或 `Phase 4`
3. 现有 `_case_legacy_next_open_ask_spread_cash_limit_hold_divergence()` 是现成 base case
4. 现有 `_clone_shadow_case_with_legacy_trade_function_input(...)` 已可直接复用，增量成本最低

---

## 3. 为什么现有边界仍然不对

当前边界的问题，不是“已经有 enough intentional-divergence case”，而是：

1. **已经冻结 adapter-generated funding-path blind spot，不等于已经冻结 adapter-generated execution-runtime blind spot。**
2. 如果 replace-gate 只看到：
   - legacy adapter 输入下的 mixed row
   - legacy adapter 输入下的 later buy funding path
   - legacy adapter 输入下的 settlement carry / convergence
   - 就把它误当成
   - legacy adapter 输入对 ask/bid reference-price、partial fill sizing、cash-limit rejection 也已经正确
   - 这条推断本身就是错的
3. execution-runtime blind spot 的高价值部分，本来就不是资金路径，而是：
   - signal rebuild 后 ask-side reference price 还能不能稳定落在 `ask_price_1`
   - cash-limit partial fill 还能不能稳定表现为 `filled=4 / unfilled=1`
   - `partial_fill_cash_limit` rejection 会不会仍被结构化投影出来
   - V1/V2 end-equity / curve drift 会不会仍保持原本 intentional divergence
4. 因此，如果本轮不补这条 adapter-generated ask-spread cash-limit case，当前边界仍会把：
   - “legacy adapter 输入下 funding path 已冻结”
   - 错当成
   - “legacy adapter 输入下 execution-runtime divergence 也已经冻结”

所以当前边界仍然不对，缺的不是更多 funding-path row，而是**把 adapter-generated fixed evidence 正式推进到 execution-runtime ask-side divergence**。

---

## 4. 本轮实施对象

### 4.1 目标 case

- 计划新增：
  - `legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence`

### 4.2 复用基座

- 直接复用现有 base case：
  - `_case_legacy_next_open_ask_spread_cash_limit_hold_divergence()`
- 直接复用现有 helper：
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`

### 4.3 本轮预期冻结的关键证据

至少冻结：

1. `signal_input_mode = legacy_trade_function`
2. `raw_signal_count = 0`
3. `signal_count = 1`
4. `v1_result.fills[0].quantity = 5.0`
5. `v1_result.fills[0].price = 1.0`
6. `v2_result.fills[0].quantity = 4.0`
7. `v2_result.fills[0].price = 1.1`
8. `v2_result.fills[0].metadata.reference_price_source = ask_price_1`
9. `v2_result.fills[0].metadata.liquidity_pool = ask_depth`
10. `v2_result.fills[0].metadata.available_cash_before = 5.0`
11. `v2_result.fills[0].metadata.settled_cash_before = 5.0`
12. `v2_result.fills[0].metadata.buying_power_before = 5.0`
13. `v2_result.fills[0].metadata.unfilled_quantity = 1.0`
14. `v2_result.rejections[0].reason_code = partial_fill_cash_limit`
15. `v2_result.rejections[0].metadata.filled_quantity = 4.0`
16. `v2_result.rejections[0].metadata.unfilled_quantity = 1.0`

### 4.4 初次实现时暴露出的 V1 bridge 缺口

在新增 case factory 与测试断言后，初次 targeted run 额外暴露出一个此前没有显式冻结的单标的 bridge 假设错误：

1. 当前 `_run_v1_case()` 路由规则是：
   - `fixed_orders -> _run_v1_fixed_order_case(...)`
   - `multi_symbol -> _run_v1_broker_case(...)`
   - 其余 single-symbol signal case -> `backtest_results(...)` 单标的 bridge
2. 这条路由对普通 annotated-frame single-symbol case 没问题，但对本轮新增的真实 legacy `trade_function(df)` adapter-generated case 不成立。
3. 原因是该类 case 的 raw shadow frame 会刻意清空：
   - `direction = ""`
   - `score = 0.0`
   - 真正有效信号要靠 legacy `trade_function(df)` + `LegacySignalAdapter` 重建
4. 如果仍走旧 single-stock bridge，V1 会直接消费 raw frame，于是变成 no-op，错误地产生：
   - `v1_result["fills"] == []`
5. 已直接验证：
   - 对同一个 case 调用 `_run_v1_broker_case(case=case)` 时，V1 可以正确恢复为：
   - `2024-01-03 buy 5 @ 1.0`
   - `2024-01-04 sell 5 @ 1.2`
   - `end_equity = 6.0`

因此，本轮最小且必要的修复不是修改 case 本身，而是修正 V1 路由边界：

- **只要是 `uses_legacy_trade_function` 且非 `fixed_orders` 的 shadow case，就必须走 `_run_v1_broker_case(...)`，而不能再走旧 single-stock raw-frame bridge。**

这也进一步说明当前旧边界为什么不对：

- 它把“single-symbol”错误地近似成“可以直接使用 raw annotated frame 的 V1 bridge”；
- 但对真实 legacy adapter 输入来说，single-symbol 与 multi-symbol 的关键分界从来不是 symbol count，而是**V1 是否必须先经过 legacy signal rebuild 才能得到有效订单路径**。

---

## 5. 预期变更范围

### 必改

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 adapter-generated ask-spread cash-limit case factory
   - 把 case 注册到 fixed shadow registry
   - 修正 `_run_v1_case()`：`uses_legacy_trade_function` 的 single-symbol case 走 `_run_v1_broker_case(...)`

2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 stable registry tuple
   - 更新 suite summary / reason counts / coverage counts
   - 新增针对 adapter-generated ask-spread cash-limit blind spot 的固定断言

3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ASK_SPREAD_CASH_LIMIT_PLAN_2026-04-13.md`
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

- `72 / 42 / 30`

变为：

- `73 / 42 / 31`

并至少新增这些计数变化：

1. `intentional_divergence_reason_counts.ask_spread_cash_limit`
   - `1 -> 2`
2. `coverage_counts.trade_pattern.hold`
   - `7 -> 8`
3. `coverage_counts.cash_shape.cash_limit_partial_fill`
   - `1 -> 2`
4. `coverage_counts.portfolio_shape.single_symbol`
   - `11 -> 12`
5. `coverage_counts.orderbook_shape.ask_spread`
   - `1 -> 2`

---

## 7. 执行步骤

### Step 1 - 落盘本轮计划

- 把 72-case 审计结论写进本文
- 明确为什么 adapter-generated funding-path blind spot 已冻结仍不够
- 明确本轮选题是 adapter-generated ask-spread cash-limit execution blind spot

### Step 2 - 新增 adapter-generated case

- 基于现有 ask-spread cash-limit hold divergence case，新增 1 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 signal rows
- 冻结 adapter-generated 输入下的 ask-side reference-price + cash-limit partial-fill evidence
- 修正 single-symbol legacy trade_function case 的 V1 bridge：禁止继续走 raw-frame single-stock bridge，但也不整体切到 broker 语义；改为“effective signal rebuild + old single-stock `backtest_results(...)`”路径，multi-symbol legacy trade_function 继续走 broker bridge

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated ask-spread cash-limit execution evidence
- 确认 routed V1 bridge 能给出预期基线：
  - `buy 5 @ 1.0`
  - `end_equity = 6.0`
  - 且不再因 raw frame 已清空 `direction/score` 而退化成 no-op

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：72-case 审计、当前 execution-runtime 缺口与本轮选题已落盘
- [x] Step 2 已完成：case factory / registry 已落盘；后续 sell bid-depth follow-up 又进一步把 single-symbol legacy trade_function 的 V1 bridge 细化为“effective signal rebuild + old single-stock bridge”，multi-symbol legacy trade_function 继续走 broker bridge
- [x] Step 3 已完成：registry / suite contract / dedicated test 已写入并通过 targeted 收口验证
- [x] Step 4 已完成：全量验证、文档回写与提交准备已完成

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or ask_spread or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_ask_spread_cash_limit
```

---

## 10. 风险与遗留项

1. 即使 legacy trade_function adapter-generated ask-spread cash-limit divergence 已冻结，也不代表更广义的 orderbook / TIF / broker integration matrix 已闭环
2. 当前仍未覆盖真实生产 signal artifact / IO surface
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `73 / 42 / 31`
3. assessment 已明确 legacy trade_function adapter-generated ask-spread cash-limit blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：
  - `legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence`
- 是否复用已有 bridge helper：
  - 复用 `_case_legacy_next_open_ask_spread_cash_limit_hold_divergence()`
  - 复用 `_clone_shadow_case_with_legacy_trade_function_input(...)`
  - 后续又把 `_run_v1_case()` 细化为：single-symbol legacy trade_function 走 `_run_v1_single_symbol_case(..., signal_df=effective_signal_df)`，multi-symbol legacy trade_function 才继续走 `_run_v1_broker_case(...)`
- suite summary 实际更新为：
  - `case_count = 73`
  - `expected_parity_verified = 42`
  - `intentional_divergence_verified = 31`
  - `intentional_divergence_reason_counts.ask_spread_cash_limit = 2`
  - `coverage_counts.trade_pattern.hold = 8`
  - `coverage_counts.cash_shape.cash_limit_partial_fill = 2`
  - `coverage_counts.portfolio_shape.single_symbol = 12`
  - `coverage_counts.orderbook_shape.ask_spread = 2`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or ask_spread or registry_is_stable or summarizes_coverage_contract"` -> `10 passed, 73 deselected, 166 warnings`
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `83 passed, 166 warnings`
  - `python -m pytest projects/engine_v2/tests -q` -> `245 passed, 490 warnings`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_ask_spread_cash_limit` -> `shadow_suite_manifest.json` 稳定落 `case_count=73`、`comparison_status_counts.verified=73`、`comparison_type_counts.intentional_divergence=31`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
- 关键冻结结果：
  - `signal_input_mode = legacy_trade_function`
  - `raw_signal_count = 0`
  - `signal_count = 1`
  - V1 现经 effective-signal single-stock bridge 稳定恢复：
    - `2024-01-03 buy 5 @ 1.0`
    - `end_equity = 6.0`
    - `structured fills` 保持旧单标的 bridge 合同，不再强行改成 broker-style next-open 卖出
  - V2 仍稳定暴露 execution-runtime intentional divergence：
    - `buy 4 @ 1.1`
    - `reference_price_source = ask_price_1`
    - `liquidity_pool = ask_depth`
    - `available_cash_before = settled_cash_before = buying_power_before = 5.0`
    - `unfilled_quantity = 1.0`
    - `partial_fill_cash_limit`
    - `end_equity = 5.4`
- 下一步建议：
  - 下一轮若继续沿 legacy adapter-generated 线补 blind spot，应优先找尚未冻结的更一般 execution / runtime surface，而不是重复已经相对密集的 funding-path-only 证据
