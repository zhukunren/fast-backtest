# Engine V2 Shadow Legacy Trade-Function Exact-Order Open-Only Liquidity Runtime Plan

**文档状态**: completed
**创建日期**: 2026-04-20
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `exact-order orderbook price-path runtime` 已把 exact-order supporting line 从“side-specific limit-marketability runtime fidelity”继续推进到了“pure orderbook price-path runtime fidelity”：

- policy-generated exact-order hint bridge 现在已经不只保留 `requested_order_type / requested_time_in_force / requested_limit_price`；
- 也已证明 ask-side cash-limit partial fill 与 sell-side bid-depth VWAP exit，不会在 exact-order path 上退化成默认 open-price / shallow-price fill；
- 并且 exact-order funding-source / settlement-runtime / mixed-source reentry / run-end carry、same-day proceeds benign parity 与 rank-competition benign parity 也都已冻结。

但当前 exact-order line 仍残留一个高 ROI 的 contract 缺口：

- 它现在证明的是 exact-order path 会保留 order-intent、marketability 与 pure price-path execution；
- 却还没有证明 exact-order path 也会稳定保留 **open-only liquidity-guardrail / structured rejection runtime**；
- 更重要的是，它也还没有证明 exact-order hint bridge 不会把相邻的 benign open-only liquidity surface 误伤成伪 diff。

换句话说，当前 still missing 的不是“再多两条 liquidity case”，而是：

- 一条 remaining divergence：exact-order buy-side zero-volume hard rejection；
- 一条 benign parity：exact-order sell-side open-only volume-cap partial exit。

---

## 2. 为什么现有边界本身就不对

当前边界的问题，不是 exact-order line 没有 execution/runtime 证据，而是这些证据仍偏向：

- marketability expiry；
- pure orderbook price walking；
- funding / settlement / carry runtime；
- benign candidate filtering / proceeds reuse；

而不是 open-only liquidity guardrail。

### 2.1 pure orderbook price-path fidelity 不能替代 open-only liquidity-guardrail fidelity

当前 exact-order line 已经证明：

- `market + FOK` insufficient-depth 会稳定走到 `fok_expired`；
- `limit + IOC / DAY / GTC` 会稳定保留 side-specific marketability 与 resting-order branch；
- buy-side ask-spread cash-limit partial fill 与 sell-side bid-depth VWAP exit 会稳定保留 pure execution path；
- funding-source / settlement-runtime / mixed-source / terminal carry blind spot 与 benign parity surface 也都能一路投影。

但这些证据主要回答的是：

- order-intent keyword 有没有被带进 runtime；
- ask/bid marketability 分支有没有被保留下来；
- price reference / depth walking / VWAP execution 有没有被保留下来；
- cash-runtime blind spot 与 benign exact-order surface 有没有被保留下来。

它们还没有回答：

- exact-order buy-side hold slice 会不会在桥上丢失 zero-volume hard rejection；
- exact-order sell-side exit slice 会不会在桥上把 benign open-only volume-cap partial exit 误伤成伪 diff；
- exact-order path 在 `reference_price_source = open`、`liquidity_pool = volume`、`partial_fill_volume_cap`、`no_volume` 这些 open-only liquidity fact 上，会不会退化回默认 legacy baseline，或者被桥额外制造差异。

如果只冻结 pure orderbook price-path fidelity，而不冻结 open-only liquidity-guardrail fidelity，就仍没有证明 exact-order bridge 对 execution runtime 的保留是完整的。

### 2.2 当前 open-only liquidity 证据仍停在 non-exact-order adapter path

现在已经有的 open-only liquidity / rejection evidence，主要是：

- legacy `trade_function(df)` adapter-generated buy-side open-only volume-cap partial-fill hold divergence；
- legacy `trade_function(df)` adapter-generated buy-side zero-volume hard-rejection hold divergence；
- legacy `trade_function(df)` adapter-generated sell-side open-only volume-cap partial-exit round-trip divergence；
- legacy `trade_function(df)` adapter-generated sell-side zero-volume hard-rejection round-trip divergence。

它们回答的是：

- shared adapter-generated signal path 能不能把 open-only liquidity-guardrail contract 带入 runtime。

但它们还没有回答：

- 当 legacy 输入不是直接发单，而是先由 policy materialize 成 exact orders，再由 hint bridge 回灌 legacy frame 时，buy-side zero-volume no-fill rejection 是否仍稳定；
- 当同一条 exact-order hint bridge 已经能保留 sell-side bid-depth VWAP exit 这类 execution-runtime 后，面对相邻的 sell-side open-only volume-cap partial exit，它会不会继续保持 benign parity；
- 也就是说，当前 still missing 的是 **exact-order hint injection 本身** 对 open-only liquidity / rejection branch 的 fidelity evidence。

### 2.3 如果现在停下，exact-order supporting line 仍偏向 price-path/runtime，不够 guardrail/runtime

如果现在停下，边界会变成：

- exact-order bridge 已证明 quantity / sequence continuity；
- 已证明 minimum order-intent keyword fidelity；
- 已证明 side-specific limit marketability fidelity；
- 已证明 pure orderbook price-path fidelity；
- 已证明 cash-runtime blind spot 与 benign parity surface；
- 但仍不能回答 exact-order path 会不会在 open-only zero-volume hard rejection 上退化，或会不会把 sell-side volume-cap benign surface 误伤成伪 diff。

这会留下一个真实 replace-gate 问题：

- exact-order bridge 到底是“完整保留 execution/runtime 与 guardrail/runtime 行为的桥”，
- 还是“只保留 intent/runtime 与 price-path/runtime，但 open-only liquidity guardrail 仍可能漂移，甚至把 benign surface 误伤成 diff 的桥”。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order runtime，从 pure orderbook price-path runtime fidelity，推进到 open-only liquidity-guardrail runtime surface。**

这里的“runtime surface”明确指一组 `remaining divergence + benign parity pair`：

- divergence 侧补 exact-order zero-volume hard rejection；
- parity 侧补 exact-order sell volume-cap partial exit。

---

## 4. 为什么这两条 case 收益最高

本轮不机械扩 4 条 open-only liquidity matrix，而只选 2 条最高 ROI case：

1. `legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence`
2. `legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity`

选择原因：

- buy-side 在 exact-order line 上已经有 ask-spread cash-limit partial fill，但还没有真正的 hard no-fill rejection，因此优先补 buy-side zero-volume；
- sell-side 在 exact-order line 上已经有 bid-depth full exit 与 `limit + DAY` no-fill expiry，但还没有证明 open-only volume-cap partial exit 在 exact-order hint bridge 下仍保持 benign parity；
- 这 2 条组合起来，正好覆盖：
  - buy/sell 两侧；
  - hard rejection / partial exit 两类 guardrail 结果；
  - divergence / parity 两类对照结论；
  - `hold` / `round_trip` 两类交易形态；
  - `reference_price_source = open` 与 `liquidity_pool = volume` 这组最小 open-only contract。

这比继续机械扩 buy volume-cap + sell zero-volume 更高收益，因为：

- buy-side partial fill 已被 ask-spread cash-limit case 代表，不缺“还能成交时的 partial fill”证据；
- sell-side no-fill 已被 `limit + DAY` bid-side expiry case 代表，不缺“卖侧也会 no-fill”证据；
- 当前更缺的是 buy-side hard rejection blind spot，以及 sell-side open-only liquidity 在 exact-order bridge 下不会被误伤成伪 diff 的 benign surface。

---

## 5. 本轮范围

### 5.1 要做

1. 新增 2 个 adapter-generated exact-order open-only liquidity runtime case：
   - buy-side zero-volume hold divergence；
   - sell-side volume-cap round-trip parity。
2. 继续复用现有 exact-order hint helper，不重写 signal DSL。
3. 继续让 repo-local V1 bridge 走 `fixed_orders_from_signal_hints`，保持 V1 exact-order baseline 稳定。
4. 更新 tests、suite summary、assessment 与索引文档。

### 5.2 明确不做

- 不机械扩 exact-order open-only liquidity 四象限矩阵；
- 不重开 `Phase 4`；
- 不改默认 `TopNEqualWeightPortfolioPolicy`；
- 不把 passthrough policy 推到主项目默认入口。

---

## 6. 预期产物

### 6.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 exact-order open-only liquidity runtime shadow case。
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 2 个 case test；
   - 更新 registry / suite summary / coverage 断言。

### 6.2 文档

1. 本计划文档回写进度与验证结果；
2. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
7. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
8. `docs/README.md`

---

## 7. 实施步骤

### Step 1. 新增 exact-order open-only liquidity runtime case

目标：把代表性的 buy-side zero-volume hard rejection 与 sell-side open-only volume-cap partial exit 接到 exact-order adapter path 上，并验证 hint bridge 既不会丢 guardrail，也不会把 benign liquidity surface 误伤成伪 diff。

完成标准：

- `legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence` 稳定 `intentional_divergence + verified`；
- `legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity` 稳定 `expected_parity + verified`；
- 两个 case 都显式冻结 `portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints`；
- 两个 case 都显式冻结 `requested_order_type_counts` / `requested_time_in_force_counts` / `requested_limit_price_count`；
- zero-volume case 明确证明 exact-order path 仍稳定落到 `reference_price_source = open`、`reason_code = no_volume` 与 hard no-fill runtime；
- sell volume-cap parity case 明确证明 exact-order path 继续稳定落到 `reference_price_source = open`、`liquidity_pool = volume`、`partial_fill_volume_cap` 与 `end_equity = 20.0`，且不会在 bridge 上制造伪 diff。

### Step 2. 更新验证与文档

目标：同步 suite summary、assessment 与索引。

完成标准：

- suite count 从 106 提升到 108；
- expected-parity 从 50 提升到 51；
- intentional-divergence 从 56 提升到 57；
- `intentional_divergence_reason_counts.zero_volume_rejection = 3`；
- `intentional_divergence_reason_counts.sell_open_only_volume_cap = 2`；
- `coverage_counts.portfolio_shape.single_symbol = 26`；
- `coverage_counts.trade_pattern.hold = 15`；
- `coverage_counts.trade_pattern.round_trip = 21`；
- `coverage_counts.cash_shape.full_fill = 65`；
- `coverage_counts.orderbook_shape.zero_volume_open_only = 3`；
- `coverage_counts.orderbook_shape.sell_open_only_volume_cap = 3`；
- `unexpected_diff_case_count = 0`。

---

## 8. 验证计划

### 8.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "exact_order and (zero_volume or sell_volume_cap or registry_is_stable or summarizes_coverage_contract)" --basetemp projects/engine_v2/manual_pytest_exact_order_open_only_liquidity_runtime -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_open_only_liquidity_runtime -p no:cacheprovider
```

### 8.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_open_only_liquidity_runtime');
for case_id in ('legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence', 'legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity'):
    artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id)
    print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 8.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_open_only_liquidity_runtime_20260420
```

目标结果：

- `case_count = 108`
- `expected_parity = 51`
- `intentional_divergence = 57`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 9. 风险与约束

1. 本轮应继续复用现有 exact-order hint bridge，而不是引入新的 order DSL。
2. 新 case 必须证明 exact-order bridge 保留的是 open-only liquidity-guardrail runtime，而不是只再补两条表面上“成交数量不同”的 case。
3. 仍然只推进 V2 supporting line；忽略主项目其它修改与优化线。
4. 当前 Windows 环境下 targeted pytest 仍可能在 session finish 阶段触发 `WinError 5`，因此验收仍应以 `py_compile + direct smoke + manual assertion smoke + full suite + docs contracts` 为主。

---

## 10. 进度记录

- [x] 2026-04-20：制定本轮实施计划，明确 exact-order line 当前虽已覆盖 order-intent、marketability 与 pure orderbook price-path fidelity，但仍未证明 open-only liquidity-guardrail runtime 也不会在 hint bridge 上退化。
- [x] Step 1. 新增 exact-order open-only liquidity runtime case
- [x] Step 2. 更新验证与文档
- [x] Step 3. 提交保存

## 11. 实际验证结果

- full shadow suite：`python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_open_only_liquidity_runtime_20260420` 已通过，结果为 `case_count = 108`、`expected_parity = 51`、`intentional_divergence = 57`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`。
- suite coverage / reason summary 已同步验证：`intentional_divergence_reason_counts.zero_volume_rejection = 3`、`intentional_divergence_reason_counts.sell_open_only_volume_cap = 2`、`coverage_counts.portfolio_shape.single_symbol = 26`、`coverage_counts.trade_pattern.hold = 15`、`coverage_counts.trade_pattern.round_trip = 21`、`coverage_counts.cash_shape.full_fill = 65`、`coverage_counts.orderbook_shape.zero_volume_open_only = 3`、`coverage_counts.orderbook_shape.sell_open_only_volume_cap = 3`。
- `legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence` 已验证为 `intentional_divergence + verified`：
  - `summary / curve / orders / fills / events / ledger` 都无 unexpected diff；
  - 真实差异只落在 `rejections[0].reason_code`：V1 fixed-order bridge 当前仍给出 `partial_fill_volume_cap`，而 V2 正确保留 `no_volume`；
  - V2 rejection metadata 已稳定冻结 `reference_price_source = open`、`next_bar_trade_date = 2024-01-03` 与 `lineage_remaining_quantity_before = 1.0`。
- `legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity` 已验证为 `expected_parity + match`：
  - V1 / V2 都稳定表现为 `buy 10 @ 1.0 -> sell 5 @ 2.0`；
  - `rejections[0].reason_code` 两侧都为 `partial_fill_volume_cap`；
  - `summary.end_equity = 20.0`，且 `summary / curve / orders / fills / events / rejections / ledger` 全部 match。
- manual assertion smoke 已通过：`test_shadow_case_registry_is_stable()`、`test_shadow_suite_manifest_summarizes_coverage_contract(...)`、`test_trade_function_exact_order_zero_volume_hold_divergence_freezes_exact_order_hard_rejection_path(...)`、`test_trade_function_exact_order_sell_volume_cap_round_trip_parity_freezes_exact_order_partial_exit_surface(...)` 均已通过。
- manual documentation-contract invocation 已通过：`test_docs_indexes_keep_current_source_of_truth_links()`、`test_quick_regression_blocks_stay_in_sync_across_docs()` 与 `test_claude_md_tracks_current_strategy_and_result_paths()` 均已通过。
