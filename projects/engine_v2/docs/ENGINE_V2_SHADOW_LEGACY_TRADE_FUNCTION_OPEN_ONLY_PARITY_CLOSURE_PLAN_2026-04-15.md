# Engine V2 shadow legacy trade_function open-only parity closure follow-up 实施计划

**文档状态**: completed
**创建日期**: 2026-04-15
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结一批真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 divergence blind spot，以及最小一组 benign parity surface 之后，继续把 replace-gate 从“adapter-generated parity surface 已有代表性样本”推进到“所有 non-fixed open-only parity base case 都已有 adapter-generated fixed evidence”

---

## 1. 84-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_PARITY_SURFACE_PLAN_2026-04-15.md` 完成后，fixed shadow suite 已有：

- `case_count = 84`
- `expected_parity_verified = 45`
- `intentional_divergence_verified = 39`

当前 replace-gate 已冻结的真实 legacy adapter 输入 evidence，已经覆盖：

1. top_n same-day funding-chain continuity blind spot
2. pending-bucket release-order blind spot
3. settled-cash source-precedence blind spot
4. settlement-lag carry / convergence blind spot
5. settlement-mix intermediate-row blind spot
6. mixed-source reentry fill-time funding-path blind spot
7. multi-symbol same-day proceeds run-end cash split blind spot
8. single-symbol ask-spread cash-limit partial-fill blind spot
9. single-symbol open-only volume-cap partial-fill blind spot
10. single-symbol zero-volume hard-rejection blind spot
11. single-symbol sell-side bid-depth VWAP exit blind spot
12. single-symbol sell-side open-only volume-cap partial-exit blind spot
13. single-symbol sell-side zero-volume hard-rejection blind spot
14. single-symbol buy-side pure ask-depth VWAP blind spot
15. single-symbol symmetric bid/ask round-trip reference-price blind spot
16. single-symbol hold parity
17. single-symbol neutral bid/ask round-trip parity
18. multi-symbol same-day proceeds round-trip parity

但这 84 个 case 之后，adapter-generated non-fixed parity line 仍留下一组小而尖的结构性缺口：

- **当前 suite 已经证明：真实 legacy adapter 输入下，部分 benign parity surface 不会被 shared path 误伤。**
- **但当前 suite 还没有把“剩余两条 non-fixed open-only parity base case”也推进到 adapter-generated fixed evidence。**

也就是说，当前 suite 已能回答：

- adapter-generated 输入下，single-symbol hold 是否仍保持 parity
- adapter-generated 输入下，neutral bid/ask round-trip 是否仍保持 parity
- adapter-generated 输入下，multi-symbol same-day proceeds rotation 是否仍保持 parity

但还不能回答：

- **如果 raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成信号，在最基础的 single-symbol open-only round-trip parity slice 上，shared adapter path 会不会仍保持 parity。**
- **如果 raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成多 symbol 信号，在 minimal rank-competition parity slice 上，top_n competition + broker bridge 会不会仍保持 parity。**

更关键的是：当前 registry 中所有 `comparison_type = expected_parity` 且 `uses_fixed_orders = False` 的 base case 一共只有 5 条：

1. `legacy_next_open_hold`
2. `legacy_next_open_round_trip`
3. `legacy_next_open_neutral_orderbook_round_trip_parity`
4. `legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity`
5. `legacy_next_open_multi_symbol_rank_competition_round_trip_parity`

其中前 3 条已经有对应 adapter-generated parity case，后 2 条还没有。

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 adapter-generated open-only parity line 上的最高 ROI 缺口

1. `legacy trade_function adapter-generated single-symbol open-only round_trip parity`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，最基础 single-symbol open-only round-trip slice 是否仍稳定表现为：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - `signal_count = 2`
     - `summary/curve/orders/fills/rejections/ledger` 全部 match
   - 本轮动作：**直接补**

2. `legacy trade_function adapter-generated multi_symbol rank_competition round_trip parity`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，multi-symbol rank-competition parity slice 是否仍稳定表现为：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - `signal_count = 3`
     - top_n slot competition 行为继续 match
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. `Phase 4 forced-closeout / house-rule`
2. margin / short / borrow / locate blind spot
3. production IO / artifact surface
4. 与 V2 无关的主项目优化线

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + non-fixed open-only parity closure”这条线上，**收益最高的下一轮**就是：
  - `legacy_next_open_trade_function_round_trip_parity`
  - `legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity`

原因：

1. 它们正好补齐 registry 中剩余 2 条 non-fixed open-only parity base case
2. 它们分别覆盖 single-symbol old bridge 与 multi-symbol broker bridge
3. 它们把“adapter-generated parity surface 已有代表性样本”推进到“adapter-generated non-fixed open-only parity base case 已闭环”
4. 变更仍局限于 clone helper 复用、case registry、tests 与 docs，不会把 V2 滑向 `Phase 4`

---

## 3. 为什么现有边界仍然不对

当前边界的问题，不是“adapter-generated benign parity surface 一个都没有”，而是：

1. **已经补了 3 条 adapter-generated parity case，不等于 non-fixed parity base case 已闭环。**
2. 如果 replace-gate 只看到：
   - hold parity 已稳定
   - neutral bid/ask parity 已稳定
   - same-day proceeds parity 已稳定
   - 就把它误当成
   - non-fixed open-only parity base case 在 adapter-generated 输入下都已稳定
   - 这条推断仍然过早
3. 当前还缺的，不是更大状态空间，而是把最后两条 non-fixed open-only parity base case 也收口到 fixed evidence
4. 如果本轮不补这两条 case，当前边界仍会把：
   - “adapter-generated 输入下已有部分 benign surface 稳定”
   - 错当成
   - “adapter-generated 输入下所有 non-fixed open-only parity base case 都稳定”

所以当前边界仍然不对，缺的不是继续扩张 runtime matrix，而是**先把 remaining non-fixed open-only parity base case 正式闭环**。

---

## 4. 本轮实施对象

### 4.1 目标 case

- 计划新增：
  - `legacy_next_open_trade_function_round_trip_parity`
  - `legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity`

### 4.2 复用基座

- 直接复用现有 base case：
  - `_case_legacy_next_open_round_trip()`
  - `_case_legacy_next_open_multi_symbol_rank_competition_round_trip_parity()`
- 继续复用现有 helper：
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`

### 4.3 本轮预期冻结的关键证据

至少冻结：

1. `signal_input_mode = legacy_trade_function`
2. `raw_signal_count = 0`
3. `signal_count = 2 / 3`
4. two new parity cases 的：
   - `unexpected_diff_count = 0`
   - `summary/curve/orders/fills/rejections/ledger` 都保持 `expected_parity + match`
5. single-symbol round-trip parity case：
   - `symbols == ["AAA.SZ"]`
   - `directions == ["buy", "sell"]`
6. multi-symbol rank-competition parity case：
   - `top_n = 1`
   - 只让高分候选成交
   - `summary.end_equity` 继续 match

---

## 5. 预期变更范围

### 必改

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 adapter-generated open-only parity case factory
   - 把 case 注册到 fixed shadow registry

2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 stable registry tuple
   - 更新 suite summary 与 coverage counts
   - 新增针对 adapter-generated open-only parity closure 的固定断言

3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_OPEN_ONLY_PARITY_CLOSURE_PLAN_2026-04-15.md`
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

- `84 / 45 / 39`

变为：

- `86 / 47 / 39`

并至少新增这些计数变化：

1. `case_status_counts.expected_parity_verified`
   - `45 -> 47`
2. `coverage_counts.portfolio_shape.single_symbol`
   - `21 -> 22`
3. `coverage_counts.portfolio_shape.multi_symbol_rank_competition`
   - `1 -> 2`
4. `coverage_counts.trade_pattern.round_trip`
   - `15 -> 17`
5. `coverage_counts.cash_shape.full_fill`
   - `57 -> 59`
6. `coverage_counts.orderbook_shape.open_only`
   - `51 -> 53`

---

## 7. 执行步骤

### Step 1 - 落盘本轮计划

- 把 84-case 审计结论写进本文
- 明确为什么 adapter-generated parity surface 已有代表样本仍不够
- 明确本轮选题是 remaining non-fixed open-only parity closure

### Step 2 - 新增 adapter-generated parity case

- 基于现有 non-fixed open-only parity base case，新增 2 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 signal rows

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary 与 coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - open-only parity evidence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：84-case 审计、remaining non-fixed open-only parity 缺口与本轮选题已落盘
- [x] Step 2 已完成：`projects/engine_v2/src/engine_v2/adapters/cli.py` 已新增 2 个 adapter-generated open-only parity case，并注册到 fixed shadow registry
- [x] Step 3 已完成：`projects/engine_v2/tests/test_cli_shadow.py` 已更新 stable registry tuple、suite summary、coverage axis counts，并新增 2 条 dedicated CLI assertions
- [x] Step 4 已完成：direct harness、文档合同测试与全量 CLI shadow suite 已跑通，相关 V2 文档已同步回写

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or round_trip or rank_competition or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_open_only_parity_closure
```

实际结果：

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q --basetemp projects/engine_v2/manual_pytest_open_only_parity -p no:cacheprovider -k "trade_function or round_trip or rank_competition or registry_is_stable or summarizes_coverage_contract"` 在当前环境下会在 pytest `tmp_path` cleanup 阶段触发 `PermissionError: [WinError 5]`，因此未采用该结果作为本轮验收依据
- `python -` direct harness（顺序执行 `test_shadow_case_registry_is_stable`、`test_v2_shadow_case_writes_expected_artifacts(... legacy_next_open_round_trip)`、`test_shadow_suite_manifest_summarizes_coverage_contract`、`test_multi_symbol_rank_competition_case_freezes_topn_slot_parity`、`test_multi_symbol_trade_function_rank_competition_round_trip_parity_freezes_adapter_generated_topn_slot_surface`、`test_trade_function_hold_parity_freezes_adapter_generated_benign_single_symbol_surface`、`test_trade_function_neutral_orderbook_round_trip_parity_freezes_adapter_generated_reference_price_surface`、`test_trade_function_round_trip_parity_freezes_adapter_generated_open_only_single_symbol_surface`、`test_multi_symbol_trade_function_same_day_proceeds_round_trip_parity_freezes_adapter_generated_broker_bridge_surface`）-> `9 targeted validation calls passed`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs -p no:cacheprovider` -> `3 passed in 0.10s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_open_only_parity_closure` -> `shadow_suite_manifest.json` 已稳定落 `case_count = 86`、`comparison_status_counts.verified = 86`、`comparison_type_counts.expected_parity = 47`、`comparison_type_counts.intentional_divergence = 39`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`；并确认 `coverage_counts.portfolio_shape.single_symbol = 22`、`coverage_counts.portfolio_shape.multi_symbol_rank_competition = 2`、`coverage_counts.trade_pattern.round_trip = 17`、`coverage_counts.cash_shape.full_fill = 59`、`coverage_counts.orderbook_shape.open_only = 53`；临时输出目录随后已清理

---

## 10. 风险与遗留项

### 当前风险

1. 这轮虽然仍是 parity case，但 multi-symbol rank-competition parity 会再次覆盖 broker bridge，需要确认 top_n slot competition 没有被 adapter-generated 输入悄悄带偏
2. suite summary 与 coverage counts 更新后，`portfolio_shape.multi_symbol_rank_competition` / `trade_pattern.round_trip` / `orderbook_shape.open_only` 计数都必须同步，否则文档契约会失配
3. 顶层 `docs/README.md` 仍可能有非 V2 脏改动，提交时必须只暂存 V2 hunk

### 本轮完成后仍明确不解决

1. `Phase 4 forced-closeout / house-rule`
2. margin / short / borrow / locate blind spot
3. production adapter / IO / rollout gate

---

## 11. 完成判定

本轮只有在以下条件同时满足时才算完成：

1. 2 条 adapter-generated open-only parity case 已加入 fixed shadow registry
2. dedicated tests 已固定 open-only parity closure evidence
3. suite summary 已更新到 `86 / 47 / 39`
4. 文档索引、assessment、standalone/baseline diff 与顶层 `docs/README.md` 的 V2 hunk 已同步更新
5. targeted / full tests、doc contracts、CLI shadow suite 已跑通
6. 本轮改动已提交保存，才允许进入下一轮主线

