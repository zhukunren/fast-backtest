# Engine V2 Shadow Legacy Trade-Function Exact-Order Limit-Marketability Runtime Plan

**文档状态**: completed
**创建日期**: 2026-04-17
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `exact-order order-intent runtime` 已经把 exact-order supporting line 从“只证明 `requested_quantity / requested_order_sequence` continuity”继续推进到了“也证明 minimum order-intent runtime fidelity”：

- policy-generated exact-order hint bridge 现在已经不只保留 selected order stream；
- 也已证明 `requested_order_type / requested_time_in_force / requested_limit_price` 不会在 exact-order path 上直接丢失；
- 并且已通过 exact-order `FOK` insufficient-depth 与 exact-order limit `GTC` later-bar cross 两条 runtime divergence，冻结了 non-immediate / resting-order branch。

但当前 exact-order line 仍残留一个高 ROI 的 contract 缺口：

- 它现在证明的是 exact-order path 不会把 `FOK` 退化成 `DAY`，也不会把 resting `GTC` 退化成 same-bar market fill；
- 却还没有证明 exact-order path 也会稳定保留 **side-specific immediate-expiry / single-bar-expiry marketability semantics**；
- 换句话说，当前 exact-order bridge 还没有冻结“exact-order 不只保留 order-intent keyword，本身也保留 buy/sell 两侧 ask/bid marketability runtime”这条 supporting boundary。

---

## 2. 为什么现有边界本身就不对

当前边界的问题，不是 exact-order line 没有 order-intent runtime 证据，而是这些证据仍然偏向 non-immediate branch。

### 2.1 non-immediate fidelity 不能替代 side-specific marketability fidelity

当前 exact-order line 已经证明：

- `market + FOK` insufficient-depth 会稳定走到 `fok_expired`；
- `limit + GTC + limit_price` 会稳定走到 later-bar resting fill；
- same-day proceeds benign parity 与 rank-competition candidate filtering benign parity 不会被误伤；
- funding-source / settlement-runtime / mixed-source / terminal carry blind spot 也能一路投影。

但这些证据主要回答的是：

- order-intent keyword 有没有被带进 runtime；
- exact-order selected stream 有没有被保留下来；
- non-immediate / resting-order branch 有没有被保留下来。

它们还没有回答：

- exact-order `limit + IOC` buy 会不会在桥上丢失 ask-side marketability，退化成普通 open-price fill；
- exact-order `limit + DAY` sell 会不会在桥上丢失 bid-side marketability，退化成错误的 same-bar exit；
- `requested_order_type / requested_time_in_force / requested_limit_price` 即使还在，shared runtime 会不会仍把 ask/bid reference-price branch 用错。

如果只冻结 non-immediate fidelity，而不冻结 side-specific marketability fidelity，就仍没有证明 exact-order bridge 对 order-intent runtime 的保留是完整的。

### 2.2 当前 side-specific marketability 证据仍停在 non-exact-order adapter path

现在已经有的 side-specific marketability evidence，主要是：

- legacy `trade_function(df)` adapter-generated `limit + IOC` buy ask-side expiry；
- legacy `trade_function(df)` adapter-generated `limit + DAY` sell bid-side expiry。

它们回答的是：

- shared adapter-generated signal path 能不能把 side-specific marketability contract 带入 runtime。

但它们还没有回答：

- 当 legacy 输入不是直接发单，而是先由 policy materialize 成 exact orders，再由 hint bridge 回灌 legacy frame 时，ask-side buy / bid-side sell marketability 语义是否仍稳定；
- 也就是说，当前 still missing 的是 **exact-order hint injection 本身** 对 immediate / single-bar marketability branch 的 fidelity evidence。

### 2.3 如果现在停下，exact-order order-intent line 仍偏向 keyword fidelity

如果现在停下，边界会变成：

- exact-order bridge 已证明 quantity / sequence continuity；
- 已证明 minimum order-intent keyword fidelity；
- 已证明 non-immediate `FOK / GTC` runtime branch；
- 但仍不能回答 exact-order path 会不会在 buy/sell 两侧 immediate / single-bar marketability branch 上退化。

这会留下一个真实 replace-gate 问题：

- exact-order bridge 到底是“完整保留 order-intent runtime 行为的桥”，
- 还是“只保留 keyword，但 side-specific ask/bid marketability 仍可能漂移的桥”。

所以本轮收益最高的动作，是继续沿同一条 exact-order order-intent line，补最小但高信号的 side-specific marketability runtime evidence。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order order-intent runtime，从 minimum keyword fidelity，推进到 side-specific limit-marketability runtime fidelity。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增 2 个 adapter-generated exact-order limit-marketability runtime divergence case：
   - buy-side `limit + IOC` ask-side immediate-expiry divergence；
   - sell-side `limit + DAY` bid-side single-bar-expiry divergence。
2. 继续复用现有 exact-order hint helper，不重写 signal DSL。
3. 继续让 repo-local V1 bridge 走 `fixed_orders_from_signal_hints`，保持 V1 exact-order baseline 稳定。
4. 更新 tests、suite summary、assessment 与索引文档。

### 4.2 明确不做

- 不顺手扩到更多 exact-order order-intent matrix；
- 不重开 `Phase 4`；
- 不改默认 `TopNEqualWeightPortfolioPolicy`；
- 不把 passthrough policy 推到主项目默认入口。

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 exact-order limit-marketability runtime shadow case。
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

### Step 1. 新增 exact-order limit-marketability runtime case

目标：把代表性的 buy-side `IOC` ask-expiry 与 sell-side `DAY` bid-expiry runtime 分叉接到 exact-order adapter path 上，并验证 hint bridge 不会在 side-specific marketability 维度退化成默认 open-price fill。

完成标准：

- `legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence` 稳定 `intentional_divergence + verified`；
- `legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence` 稳定 `intentional_divergence + verified`；
- 两个 case 都显式冻结 `portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints`；
- 两个 case 都显式冻结 `requested_order_type_counts` / `requested_time_in_force_counts` / `requested_limit_price_count`；
- buy-side `IOC` case 明确证明 ask-side marketability 仍稳定落到 `reference_price_source = ask_price`；
- sell-side `DAY` case 明确证明 bid-side marketability 仍稳定落到 `reference_price_source = bid_price`。

### Step 2. 更新验证与文档

目标：同步 suite summary、assessment 与索引。

完成标准：

- suite count 从 102 提升到 104；
- expected-parity 继续保持 50；
- intentional-divergence 从 52 提升到 54；
- `intentional_divergence_reason_counts.ioc_buy_limit_not_marketable = 3`；
- `intentional_divergence_reason_counts.day_sell_limit_not_marketable = 3`；
- `coverage_counts.trade_pattern.limit_ioc_buy_not_marketable = 3`；
- `coverage_counts.trade_pattern.limit_day_sell_not_marketable = 3`；
- `unexpected_diff_case_count = 0`。

---

## 7. 验证计划

### 7.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "exact_order and (ioc or day or registry_is_stable or summarizes_coverage_contract)" --basetemp projects/engine_v2/manual_pytest_exact_order_limit_marketability_runtime -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_limit_marketability_runtime -p no:cacheprovider
```

### 7.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_limit_marketability_runtime');
for case_id in ('legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence', 'legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence'):
    artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id)
    print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 7.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_limit_marketability_runtime
```

目标结果：

- `case_count = 104`
- `expected_parity = 50`
- `intentional_divergence = 54`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 8. 风险与约束

1. 本轮应继续复用现有 exact-order hint bridge，而不是引入新的 order DSL。
2. 新 case 必须证明 exact-order bridge 保留的是 side-specific ask/bid marketability runtime，而不是只再补两条 keyword 一样的表面 divergence。
3. 仍然只推进 V2 supporting line；忽略主项目其它修改与优化线。
4. 当前 Windows 环境下 targeted pytest 仍可能在 session finish 阶段触发 `WinError 5`，因此验收仍应以 `py_compile + direct smoke + full suite + docs contracts` 为主。

---

## 9. 进度记录

- [x] 2026-04-17：制定本轮实施计划，明确 exact-order line 当前虽已覆盖 minimum order-intent keyword fidelity，但仍未证明 buy/sell 两侧 side-specific limit-marketability runtime 也不会在 hint bridge 上退化。
- [x] 2026-04-17：完成 `legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence` 与 `legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence` 两条 exact-order limit-marketability runtime case，实现 policy-generated exact-order hint bridge 对 buy/sell 两侧 ask/bid marketability runtime 的最小 side-specific fidelity 冻结。
- [x] 2026-04-17：完成 suite summary / coverage / assessment / README 索引回写，fixed shadow suite 从 102 个 case 扩到 104 个，其中 expected-parity 保持 50，intentional-divergence 提升到 54。
- [x] Step 1. 新增 exact-order limit-marketability runtime case
- [x] Step 2. 更新验证与文档
- [x] Step 3. 提交保存

## 10. 实际验证结果

- `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过。
- direct case smoke：`legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence` / `legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence` 均稳定返回 `comparison_type = intentional_divergence`、`unexpected_diff_count = 0`，并确认 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_order_type_counts`、`requested_time_in_force_counts` 与 `requested_limit_price_count` 符合预期。
- manual assertion smoke：手工调用 `projects/engine_v2/tests/test_cli_shadow.py` 中的 registry / suite / 两条新增 case 断言，已确认：
  - exact-order `limit + IOC` buy case 稳定落到 `rejections[0].reason_code = ioc_expired`、`reference_price_source = ask_price`、`observed_price = 10.5`；
  - exact-order `limit + DAY` sell case 稳定落到 `rejections[0].reason_code = limit_not_reached`、`reference_price_source = bid_price`、`observed_price = 9.5`。
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_limit_marketability_runtime` -> `case_count = 104`、`expected_parity = 50`、`intentional_divergence = 54`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`。
- suite summary 同步确认：
  - `intentional_divergence_reason_counts.ioc_buy_limit_not_marketable = 3`
  - `intentional_divergence_reason_counts.day_sell_limit_not_marketable = 3`
  - `coverage_counts.trade_pattern.limit_ioc_buy_not_marketable = 3`
  - `coverage_counts.trade_pattern.limit_day_sell_not_marketable = 3`
  - `coverage_counts.portfolio_shape.single_symbol_limit_ioc_buy_not_marketable = 3`
  - `coverage_counts.portfolio_shape.single_symbol_limit_day_sell_not_marketable = 3`
  - `coverage_counts.cash_shape.ioc_immediate_cancel = 4`
  - `coverage_counts.cash_shape.day_single_bar_expiry = 4`
  - `coverage_counts.orderbook_shape.ioc_ask_above_limit = 3`
  - `coverage_counts.orderbook_shape.day_bid_below_limit = 3`
- manual documentation-contract invocation：手工调用 `tests/test_documentation_contracts.py` 中的 3 个合同测试函数，全部通过。
- `projects/engine_v2/tests/test_cli_shadow.py` 的 targeted pytest 子集与 `tests/test_documentation_contracts.py` 在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `PermissionError [WinError 5]`；本轮继续以 `py_compile + direct smoke + full suite + manual assertion/docs contracts` 作为主验收依据。
