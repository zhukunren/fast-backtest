# Engine V2 Shadow Legacy Trade-Function Exact-Order Orderbook Price-Path Plan

**文档状态**: historical runtime plan
**创建日期**: 2026-04-20
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `exact-order limit-marketability runtime` 已把 exact-order supporting line 从“minimum order-intent runtime fidelity”继续推进到了“buy/sell 两侧 side-specific limit-marketability runtime fidelity”：

- policy-generated exact-order hint bridge 现在已经不只保留 `requested_order_type / requested_time_in_force / requested_limit_price` 这组 keyword-level intent；
- 也已证明 buy-side `limit + IOC` ask-side expiry 与 sell-side `limit + DAY` bid-side expiry，不会在 exact-order path 上退化成默认 open-price fill；
- 并且 exact-order funding-source / settlement-runtime / mixed-source reentry / run-end carry、same-day proceeds benign parity 与 rank-competition benign parity 也都已冻结。

但当前 exact-order line 仍残留一个高 ROI 的 contract 缺口：

- 它现在证明的是 exact-order path 不会把 marketability branch 退化回 open-price fill；
- 却还没有证明 exact-order path 也会稳定保留 **pure orderbook price-path / liquidity-path execution semantics**；
- 换句话说，当前 exact-order bridge 还没有冻结“exact-order 不只保留 order-intent 与 marketability keyword，本身也保留 ask-depth cash-limit partial fill 与 bid-depth VWAP exit 这类 execution price-path runtime”这条 supporting boundary。

---

## 2. 为什么现有边界本身就不对

当前边界的问题，不是 exact-order line 没有 execution/runtime 证据，而是这些证据仍偏向 order-intent / funding / marketability，而不是 pure orderbook execution path。

### 2.1 marketability fidelity 不能替代 orderbook price-path fidelity

当前 exact-order line 已经证明：

- `market + FOK` insufficient-depth 会稳定走到 `fok_expired`；
- `limit + GTC + limit_price` 会稳定走到 later-bar resting fill；
- `limit + IOC` buy / `limit + DAY` sell 会稳定看 ask / bid marketability，而不是回退到 legacy open-price fill；
- funding-source / settlement-runtime / mixed-source / terminal carry blind spot 也能一路投影。

但这些证据主要回答的是：

- order-intent keyword 有没有被带进 runtime；
- immediate / single-bar / resting-order marketability 分支有没有被保留下来；
- cash-runtime blind spot 与 benign exact-order surface 有没有被保留下来。

它们还没有回答：

- exact-order buy-side hold slice 会不会在桥上丢失 ask-depth / ask-spread / cash-limit partial-fill execution 语义；
- exact-order sell-side exit slice 会不会在桥上丢失 bid-depth VWAP execution 语义；
- `requested_quantity / requested_order_sequence` 即使还在，shared runtime 会不会仍把 ask/bid depth walking、liquidity_pool 与 fill-price path 用错。

如果只冻结 order-intent / marketability fidelity，而不冻结 pure orderbook price-path fidelity，就仍没有证明 exact-order bridge 对 execution runtime 的保留是完整的。

### 2.2 当前 pure orderbook price-path 证据仍停在 non-exact-order adapter path

现在已经有的 pure execution/runtime evidence，主要是：

- legacy `trade_function(df)` adapter-generated ask-spread cash-limit partial-fill hold divergence；
- legacy `trade_function(df)` adapter-generated sell-side bid-depth VWAP round-trip divergence；
- 以及更早的 neutral bid/ask parity、buy-side ask-depth VWAP hold divergence 等 adapter-generated 价格路径证据。

它们回答的是：

- shared adapter-generated signal path 能不能把 pure orderbook price-path contract 带入 runtime。

但它们还没有回答：

- 当 legacy 输入不是直接发单，而是先由 policy materialize 成 exact orders，再由 hint bridge 回灌 legacy frame 时，ask-depth cash-limit partial-fill 与 bid-depth VWAP execution 是否仍稳定；
- 也就是说，当前 still missing 的是 **exact-order hint injection 本身** 对 pure execution price-path / liquidity-path branch 的 fidelity evidence。

### 2.3 如果现在停下，exact-order supporting line 仍偏向 intent/runtime，不够 execution/runtime

如果现在停下，边界会变成：

- exact-order bridge 已证明 quantity / sequence continuity；
- 已证明 minimum order-intent keyword fidelity；
- 已证明 side-specific limit marketability fidelity；
- 已证明 cash-runtime blind spot 与 benign parity surface；
- 但仍不能回答 exact-order path 会不会在 buy-side ask-depth cash-limit partial fill 与 sell-side bid-depth VWAP exit 上退化。

这会留下一个真实 replace-gate 问题：

- exact-order bridge 到底是“完整保留 execution/runtime 行为的桥”，
- 还是“只保留 intent/runtime，但 pure orderbook execution path 仍可能漂移的桥”。

所以本轮收益最高的动作，是继续沿同一条 exact-order supporting line，补最小但高信号的 pure orderbook price-path runtime evidence。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order runtime，从 side-specific limit-marketability fidelity，推进到 pure orderbook price-path runtime fidelity。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增 2 个 adapter-generated exact-order orderbook price-path runtime divergence case：
   - buy-side ask-spread cash-limit partial-fill hold divergence；
   - sell-side bid-depth VWAP round-trip divergence。
2. 继续复用现有 exact-order hint helper，不重写 signal DSL。
3. 继续让 repo-local V1 bridge 走 `fixed_orders_from_signal_hints`，保持 V1 exact-order baseline 稳定。
4. 更新 tests、suite summary、assessment 与索引文档。

### 4.2 明确不做

- 不机械扩 exact-order execution matrix；
- 不重开 `Phase 4`；
- 不改默认 `TopNEqualWeightPortfolioPolicy`；
- 不把 passthrough policy 推到主项目默认入口。

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 exact-order orderbook price-path runtime shadow case。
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

### Step 1. 新增 exact-order orderbook price-path runtime case

目标：把代表性的 buy-side ask-spread cash-limit partial-fill 与 sell-side bid-depth VWAP exit 分叉接到 exact-order adapter path 上，并验证 hint bridge 不会在 pure execution price-path 维度退化成默认 open-price fill / shallow-price fill。

完成标准：

- `legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence` 稳定 `intentional_divergence + verified`；
- `legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence` 稳定 `intentional_divergence + verified`；
- 两个 case 都显式冻结 `portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints`；
- 两个 case 都显式冻结 `requested_order_type_counts` / `requested_time_in_force_counts` / `requested_limit_price_count`；
- ask-spread cash-limit case 明确证明 ask-side reference price、ask-depth liquidity pool 与 `partial_fill_cash_limit` 仍稳定落到 exact-order runtime；
- sell bid-depth case 明确证明 bid-side reference price、bid-depth liquidity pool 与多档 VWAP exit 仍稳定落到 exact-order runtime。

### Step 2. 更新验证与文档

目标：同步 suite summary、assessment 与索引。

完成标准：

- suite count 从 104 提升到 106；
- expected-parity 继续保持 50；
- intentional-divergence 从 54 提升到 56；
- `intentional_divergence_reason_counts.ask_spread_cash_limit = 3`；
- `intentional_divergence_reason_counts.sell_bid_depth_vwap = 3`；
- `coverage_counts.orderbook_shape.ask_spread = 3`；
- `coverage_counts.orderbook_shape.sell_bid_depth_vwap = 3`；
- `unexpected_diff_case_count = 0`。

---

## 7. 验证计划

### 7.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "exact_order and (ask_spread or sell_bid_depth or registry_is_stable or summarizes_coverage_contract)" --basetemp projects/engine_v2/manual_pytest_exact_order_orderbook_price_path -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_orderbook_price_path -p no:cacheprovider
```

### 7.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_orderbook_price_path');
for case_id in ('legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence', 'legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence'):
    artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id)
    print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 7.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_orderbook_price_path
```

目标结果：

- `case_count = 106`
- `expected_parity = 50`
- `intentional_divergence = 56`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 8. 风险与约束

1. 本轮应继续复用现有 exact-order hint bridge，而不是引入新的 order DSL。
2. 新 case 必须证明 exact-order bridge 保留的是 pure orderbook price-path runtime，而不是只再补两条 quantity 一样的表面 divergence。
3. 仍然只推进 V2 supporting line；忽略主项目其它修改与优化线。
4. 当前 Windows 环境下 targeted pytest 仍可能在 session finish 阶段触发 `WinError 5`，因此验收仍应以 `py_compile + direct smoke + full suite + docs contracts` 为主。

---

## 9. 进度记录

- [x] 2026-04-20：制定本轮实施计划，明确 exact-order line 当前虽已覆盖 minimum order-intent runtime fidelity 与 side-specific limit-marketability fidelity，但仍未证明 pure orderbook execution price-path 也不会在 hint bridge 上退化。
- [x] Step 1. 新增 exact-order orderbook price-path runtime case
- [x] Step 2. 更新验证与文档
- [x] Step 3. 提交保存

## 10. 实际验证结果

- `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过。
- direct case smoke：`legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence` 与 `legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence` 均稳定返回 `comparison_type = intentional_divergence`、`unexpected_diff_count = 0`。
- direct ask-spread case 现稳定冻结：`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_order_type_counts = {market: 1}`、`requested_time_in_force_counts = {day: 1}`、`reference_price_source = ask_price_1`、`liquidity_pool = ask_depth`、`filled_quantity = 4.0`、`unfilled_quantity = 1.0` 与 `partial_fill_cash_limit`。
- direct sell bid-depth case 现稳定冻结：`portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_order_type_counts = {market: 2}`、`requested_time_in_force_counts = {day: 2}`、`reference_price_source = bid_price_1`、`liquidity_pool = bid_depth`、`depth_level_count_consumed = 2` 与 VWAP exit `price = 1.88`。
- manual assertion smoke：手工调用 `test_shadow_case_registry_is_stable()`、`test_shadow_suite_manifest_summarizes_coverage_contract(...)` 与两条新增 case test，全部通过。
- full suite：`python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_orderbook_price_path_20260420` -> `case_count = 106`、`expected_parity = 50`、`intentional_divergence = 56`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`，并确认 `intentional_divergence_reason_counts.ask_spread_cash_limit = 3`、`intentional_divergence_reason_counts.sell_bid_depth_vwap = 3`、`coverage_counts.orderbook_shape.ask_spread = 3`、`coverage_counts.orderbook_shape.sell_bid_depth_vwap = 3`。
- manual docs contracts：手工调用 `tests/test_documentation_contracts.py` 中 3 个合同测试函数，全部通过。
- 当前 Windows 环境下 targeted pytest 子集仍可能在 session finish 阶段触发 `PermissionError [WinError 5]`；因此本轮继续以 `py_compile + direct smoke + manual assertion smoke + full suite + docs contracts` 作为主验收依据。
