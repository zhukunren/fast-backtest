# Engine V2 Shadow Legacy Trade-Function Exact-Order Order-Intent Runtime Plan

**文档状态**: completed
**创建日期**: 2026-04-17
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `exact-order rank-competition parity` 已把 exact-order supporting line 从“same-day proceeds benign parity”继续推进到了“policy-resolved candidate filtering benign parity”：

- exact-order policy-generated hint bridge 现在已经不只证明 funding-source / settlement-runtime / mixed-source reentry / terminal carry 这类 blind spot 能稳定投影；
- 也已证明 same-day proceeds reuse 这条 benign surface 不会被误伤；
- 进一步还证明了 raw frame 即使残留 loser candidate rows，exact-order bridge 也不会把未选中的 BBB candidate 误泄漏回 runtime。

但当前 exact-order line 仍有一个高 ROI 的 runtime contract 缺口：

- 它现在主要证明的是 `requested_quantity / requested_order_sequence` 驱动的 exact-order stream 不漂移；
- 却还没有证明同一条 exact-order hint bridge 也会稳定携带 `requested_order_type / requested_time_in_force / requested_limit_price`；
- 换句话说，当前 exact-order bridge 还没有冻结“exact-order 不只保留选中的 order stream，还保留 order-intent runtime 语义”这条 supporting boundary。

---

## 2. 为什么现有边界本身就不对

当前边界的问题，不是 exact-order line 没有 benign/runtime 证据，而是它还没有回答 exact-order hint bridge 会不会把 order-intent runtime 语义降级回默认 market/DAY 路径。

### 2.1 quantity / sequence parity 不能替代 order-intent runtime

当前 exact-order line 已经证明：

- funding-source blind spot 可以稳定暴露；
- settlement / mixed-source / terminal carry blind spot 可以稳定暴露；
- same-day proceeds 与 rank-competition 这两条 benign surface 不会漂移；
- raw frame 残留 loser candidate rows 不会误重新发射。

但这些证据主要回答的是：

- 选中的 order stream 有没有被保留下来；
- 现金路径和候选过滤有没有被保留下来。

它们还没有回答：

- exact-order hint bridge 会不会把 `FOK` 退化成普通 `DAY` 尝试；
- 会不会把 resting `GTC` 退化成 same-bar fill 或直接丢失 `limit_price`；
- `fixed_orders_from_signal_hints` 与 `signal_passthrough` 会不会在 quantity / sequence 上一致，却在 order-intent runtime 上重新分叉。

如果只冻结 quantity / sequence，而不冻结 order-intent runtime，就仍然没有证明 exact-order bridge 对 runtime intent 也是稳定无害的。

### 2.2 当前 order-intent runtime 证据仍偏向 non-exact-order adapter path

现在已经有的 order-intent runtime supporting line，主要是：

- legacy `trade_function(df)` adapter-generated `FOK` insufficient-depth divergence；
- legacy `trade_function(df)` adapter-generated limit `GTC` later-bar cross divergence；
- 以及后续 `IOC/DAY` side-specific marketability evidence。

但它们回答的仍是：

- shared adapter-generated signal path 能不能把 `direction/score + order_intent` 带入 runtime。

它们还没有回答：

- 当 runtime 订单不是直接由 signal path 发射，而是先被 policy materialize 成 exact orders、再通过 hint bridge 回灌 legacy `trade_function(df)` frame 时，`order_type / time_in_force / limit_price` 是否仍能稳定落回 runtime。

也就是说，当前还缺一条更贴近 exact-order hint injection 本身的 order-intent runtime evidence。

### 2.3 如果现在停下，exact-order supporting line 仍过于 quantity/sequence-specific

如果现在停下，边界会变成：

- exact-order bridge 已证明 quantity / sequence 不漂移；
- 已证明 cash/runtime blind spot 可以一路投影；
- 已证明 benign same-day proceeds 与 rank-competition candidate filtering 不会被误伤；
- 但仍不能回答 exact-order path 会不会把 runtime intent 退化成默认 market/DAY。

这会留下一个真实 replace-gate 问题：

- exact-order bridge 到底是“完整携带 fixed order contract 的桥”，
- 还是“只携带 quantity / sequence 的半桥”。

所以本轮收益最高的动作，是给 exact-order line 补上一条最小但高信号的 order-intent runtime supporting evidence。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order runtime，从 only-size-and-sequence fidelity，推进到 minimum order-intent runtime fidelity。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增 2 个 adapter-generated exact-order runtime divergence case：
   - `FOK` insufficient-depth divergence；
   - limit `GTC` later-bar cross divergence。
2. 继续复用现有 exact-order hint helper，不重写新的 signal DSL。
3. 继续让 repo-local V1 bridge 走 `fixed_orders_from_signal_hints`，保持 V1 exact-order baseline 稳定。
4. 更新 tests、suite summary、assessment 与索引文档。

### 4.2 明确不做

- 不顺手扩到 exact-order `IOC/DAY` marketability matrix；
- 不重开 `Phase 4`；
- 不改默认 `TopNEqualWeightPortfolioPolicy`；
- 不把 passthrough policy 推到主项目默认入口。

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 exact-order order-intent runtime shadow case。
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 2 个 case test；
   - 更新 registry / suite summary / coverage 断言。

### 5.2 文档

1. 本计划文档回写进度与验证结果；
2. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
7. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
8. `docs/README.md`

---

## 6. 实施步骤

### Step 1. 新增 exact-order order-intent runtime case

目标：把代表性的 `FOK` 与 resting `GTC` runtime 分叉接到 exact-order adapter path 上，并验证 hint bridge 不会在 order-intent 维度退化成 market/DAY 默认路径。

完成标准：

- `legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence` 稳定 `intentional_divergence + verified`；
- `legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence` 稳定 `intentional_divergence + verified`；
- 两个 case 都显式冻结 `portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints`；
- 两个 case 都显式冻结 `requested_order_type_counts` / `requested_time_in_force_counts`，并证明 exact-order bridge 没有丢失 `FOK` 或 `GTC + limit_price` 语义。

### Step 2. 更新验证与文档

目标：同步 suite summary、assessment 与索引。

完成标准：

- suite count 从 100 提升到 102；
- expected-parity 继续保持 50；
- intentional-divergence 从 50 提升到 52；
- `intentional_divergence_reason_counts.fok_insufficient_depth = 3`；
- `intentional_divergence_reason_counts.later_bar_gtc_limit_cross = 3`；
- `coverage_counts.trade_pattern.fok_insufficient_depth = 3`；
- `coverage_counts.trade_pattern.limit_gtc_later_bar_cross = 3`；
- `unexpected_diff_case_count = 0`。

---

## 7. 验证计划

### 7.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "exact_order or fok or gtc or registry_is_stable or summarizes_coverage_contract" --basetemp projects/engine_v2/manual_pytest_exact_order_order_intent_runtime -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_order_intent_runtime -p no:cacheprovider
```

### 7.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_order_intent_runtime');
for case_id in ('legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence', 'legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence'):
    artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id)
    print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 7.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_order_intent_runtime
```

目标结果：

- `case_count = 102`
- `expected_parity = 50`
- `intentional_divergence = 52`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 8. 风险与约束

1. 本轮应继续复用现有 exact-order hint bridge，而不是引入新的 order DSL。
2. 新 case 必须证明 exact-order bridge 保留的是完整 order-intent runtime，而不是只再补两条 quantity 一样的表面 divergence。
3. 仍然只推进 V2 supporting line；忽略主项目其它修改与优化线。
4. 当前 Windows 环境下 targeted pytest 仍可能在 session finish 阶段触发 `WinError 5`，因此验收仍应以 `py_compile + direct smoke + full suite + docs contracts` 为主。

---

## 9. 进度记录

- [x] 2026-04-17：制定本轮实施计划，明确 exact-order line 当前虽已覆盖 quantity/sequence fidelity 与 candidate-filter benign parity，但仍未证明 order-intent runtime 也不会在 hint bridge 上退化。
- [x] 2026-04-17：完成 `legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence` 与 `legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence` 两条 exact-order order-intent runtime case，实现 policy-generated exact-order hint bridge 对 `requested_order_type / requested_time_in_force / requested_limit_price` 的最小 runtime fidelity 冻结。
- [x] 2026-04-17：完成 suite summary / coverage / assessment / README 索引回写，fixed shadow suite 从 100 个 case 扩到 102 个，其中 expected-parity 保持 50，intentional-divergence 提升到 52。
- [x] Step 1. 新增 exact-order order-intent runtime case
- [x] Step 2. 更新验证与文档
- [x] Step 3. 提交保存

## 10. 实际验证结果

- `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过。
- direct case smoke：`legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence` / `legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence` 均稳定返回 `comparison_type = intentional_divergence`、`unexpected_diff_count = 0`，且 `requested_order_type_counts`、`requested_time_in_force_counts`、`requested_limit_price_count` 与预期一致。
- direct assertion smoke：新增两条 case 均确认 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`，并验证 V2 order metadata 继续保留 `requested_order_type / requested_time_in_force / requested_limit_price`。
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_order_intent_runtime` -> `case_count = 102`、`expected_parity = 50`、`intentional_divergence = 52`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`。
- suite summary 同步确认：
  - `intentional_divergence_reason_counts.fok_insufficient_depth = 3`
  - `intentional_divergence_reason_counts.later_bar_gtc_limit_cross = 3`
  - `coverage_counts.trade_pattern.fok_insufficient_depth = 3`
  - `coverage_counts.trade_pattern.limit_gtc_later_bar_cross = 3`
  - `coverage_counts.portfolio_shape.single_symbol_fok_insufficient_depth = 3`
  - `coverage_counts.portfolio_shape.single_symbol_limit_gtc_later_bar_cross = 3`
  - `coverage_counts.orderbook_shape.fok_multi_level_ask_depth = 3`
  - `coverage_counts.orderbook_shape.later_bar_limit_cross = 3`
  - `coverage_counts.cash_shape.fok_full_or_kill = 3`
  - `coverage_counts.cash_shape.full_fill = 62`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp C:\Users\11705\.codex\memories\engine_v2_manual_pytest_docs_exact_order_order_intent_runtime -p no:cacheprovider` -> `3 passed`。
- `projects/engine_v2/tests/test_cli_shadow.py` 的 targeted pytest 子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `PermissionError [WinError 5]`；本轮继续以 `py_compile + direct smoke + full suite + docs contracts` 作为主验收依据。
